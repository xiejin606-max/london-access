"""Combine provider journeys with explicit, independently checked station evidence."""
from .localization import t, LocalizedLabels
import asyncio
import json
import math
import re
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from .ors import ProviderError, malformed
from .schemas import LineGeometry, Place

MODE_NAMES = LocalizedLabels({'walking': '步行接驳', 'bus': '公交', 'tube': '地铁', 'dlr': 'DLR', 'overground': '地上铁', 'elizabeth-line': 'Elizabeth line'})
FACILITIES = LocalizedLabels({'AccessViaLift': '电梯通道', 'LimitedCapacityLift': '电梯容量受限', 'SpecificEntranceRequired': '须使用指定入口', 'TaxiRankOutsideStation': '站外出租车站', 'Lifts': '电梯数量', 'AccessibleToilet': '无障碍卫生间'})
BLOCKED = re.compile(r'(?:step[ -]?free|lift|elevator|wheelchair|access).{0,120}(?:not available|unavailable|not possible|out of service|out of order|not working|faulty|closed|no access)|(?:no|without)\s+(?:step[ -]?free(?:\s+access)?|lift(?:\s+access)?)\b|(?:faulty|broken).{0,25}(?:lift|elevator)|(?:station|stop).{0,50}(?:closed|not in use|not served)|not serving.{0,50}(?:station|stop)', re.I)


def stop_id(point):
    group = point.get('naptanId')
    if isinstance(group, str) and group.startswith('490G') and point.get('individualStopId'):
        return point['individualStopId']
    return group or point.get('individualStopId')


def point_name(point):
    name = point.get('commonName', t('站点'))
    letter = point.get('stopLetter')
    return name + (t('（{p0} 站牌）', p0=letter) if letter else '')


def number(value):
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError('Invalid measurement')
    return result


def descriptions(items):
    if not isinstance(items, list):
        raise ValueError('Invalid disruptions')
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Invalid disruption entry')
        text = item.get('description') or item.get('summary')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Missing disruption description')
        result.append(text[:3000])
    return result


class TransportPlanner:
    def __init__(self, settings, client, ors):
        self.settings, self.client, self.ors = settings, client, ors
        self.limit = asyncio.Semaphore(4)

    async def tfl(self, path, **params):
        if not self.settings.tfl_configured:
            raise ProviderError('missing_tfl_key', t('请在 api/.env 填写 TFL_APP_KEY 并重启，才能查询公共交通。'), 503)
        try:
            async with self.limit:
                r = await self.client.get('https://api.tfl.gov.uk' + path, params={**params, 'app_key': self.settings.tfl_app_key.get_secret_value().strip()}, timeout=20, follow_redirects=False)
            if r.status_code == 404:
                raise ProviderError('no_accessible_journey', t('TfL 没有找到从所选位置出发的全程免台阶行程。如从车站出发，请搜索并选择标有「TfL 车站」的地点，或确认具体无障碍入口后重新选点。'), 404)
            if r.status_code == 429:
                raise ProviderError('tfl_rate_limit', t('TfL 请求频率受限，请稍后再试。'), 429)
            if r.status_code != 200:
                raise ProviderError('tfl_unavailable', t('TfL 暂未返回可用行程或站点数据，请稍后重试。'), 502)
            return r.json()
        except (httpx.HTTPError, ValueError):
            raise ProviderError('tfl_unavailable', t('无法读取 TfL 数据，请稍后重试。'), 502) from None

    async def station(self, stop_id, name):
        result = {'id': stop_id, 'name': name, 'checked': False, 'facilities': [], 'disruptions': [], 'blocked': False}
        base = '/StopPoint/' + quote(stop_id, safe='')
        info, disruptions = await asyncio.gather(self.tfl(base), self.tfl(base + '/Disruption'), return_exceptions=True)
        if isinstance(info, dict):
            source = (str(info.get('commonName') or info['id']) + t(' 站区 · ')
                      if info.get('id') and info['id'] != stop_id else '')
            for prop in info.get('additionalProperties', []) or []:
                if isinstance(prop, dict) and prop.get('key') in FACILITIES:
                    value = str(prop.get('value', t('未知')))
                    result['facilities'].append(source + t('静态记录 · ') + FACILITIES[prop['key']] + '：' + {'yes':t('有'),'no':t('无')}.get(value.lower(),value))
        if isinstance(disruptions, list):
            result['checked'] = True
            for item in disruptions:
                try:
                    notes = descriptions([item])
                    result['disruptions'].extend(notes)
                    result['blocked'] = result['blocked'] or str(item.get('type', '')).lower() == 'closure' or any(BLOCKED.search(text) for text in notes)
                except ValueError:
                    result['checked'] = False
        return result

    async def search_stations(self, query):
        # TfL indexes "Waterloo", while a map search often supplies "Waterloo Station".
        name = re.sub(r'\s*,?\s+London\s*$', '', query.strip(), flags=re.I)
        name = re.sub(r'\s+(?:(?:underground|railway|rail|train|tube|DLR)\s+)?station\s*$', '', name, flags=re.I)
        data = await self.tfl('/StopPoint/Search', query=name,
                              modes='tube,dlr,overground,elizabeth-line,national-rail', maxResults=6)
        if not isinstance(data, dict) or not isinstance(data.get('matches'), list):
            raise malformed()
        matches = [m for m in data['matches'][:6] if isinstance(m, dict)]
        hubs = [m for m in matches if re.fullmatch(r'HUB[A-Za-z0-9]{1,70}', str(m.get('id', '')))]
        details = await asyncio.gather(*(self.tfl('/StopPoint/' + m['id']) for m in hubs), return_exceptions=True)
        resolved = dict(zip((m['id'] for m in hubs), details))
        candidates = []
        failed_hub = False
        for item in matches:
            if item.get('id') in resolved:
                detail = resolved[item['id']]
                # HUB identifiers describe interchanges, not journey endpoints. Use concrete stations.
                children = detail.get('children', []) if isinstance(detail, dict) else []
                stations = [child for child in children if isinstance(child, dict) and child.get('stopType') in
                            {'NaptanMetroStation', 'NaptanRailStation', 'NaptanFerryPort'}]
                stations.sort(key=lambda child: child.get('stopType') != 'NaptanMetroStation')
                candidates.extend({**child, 'name': child.get('commonName')} for child in stations)
                failed_hub = failed_hub or not stations
            else:
                candidates.append(item)
        places = []
        seen = set()
        for item in candidates:
            try:
                place = Place(id='tfl:' + item['id'], label=item['name'] + t(' · TfL 车站'),
                              lat=item['lat'], lon=item['lon'], source='tfl')
            except (KeyError, TypeError, ValueError):
                continue
            if place.id not in seen:
                places.append(place)
                seen.add(place.id)
        if not places and failed_hub:
            raise ProviderError('tfl_station_unavailable', t('暂时无法读取具体车站，请稍后重新搜索。'), 502)
        return places[:6]

    async def directions(self, request):
        if request.travel_mode != 'transit':
            data = await self.ors.directions(request)
            if request.travel_mode == 'taxi':
                for route in data['routes']:
                    route['recommendation'] = t('请预约适合轮椅的车辆，并与司机确认上下车位置。')
                    route['legs'] = [
                        {'title': t('预约无障碍车辆'), 'detail': t('向运营商确认轮椅尺寸、坡板和固定装置，以及起点可停靠位置。')},
                        {'title': t('乘车到目的地附近'), 'detail': t('行车约 ') + str(round(route['duration_s']/60)) + t(' 分钟；不含等车和实时拥堵。')},
                        {'title': t('确认下车点与入口'), 'detail': t('车辆路网终点距所选目的地直线约 {p0} 米。此段尚未核实为可通行轮椅道路；请与司机确认可停靠位置、路缘及无障碍入口。', p0=round(route['end_offset_m']))}]
                data['limitations'] = [t('当前提供行车方案，不包含叫车、车辆可用性或费用。'), t('上下车点的合法停靠、坡板空间、路缘和入口均待确认。'), t('未核验实时施工、封路和拥堵；时间不含候车。')]
            elif request.travel_mode == 'walking':
                data['limitations'].insert(0, t('步行模式避开已标注台阶，但不应用轮椅坡度、宽度和路缘限制；轮椅出行请选择轮椅模式。'))
            return data
        def endpoint(place):
            return place.id.removeprefix('tfl:') if place.source == 'tfl' else f'{place.lat},{place.lon}'
        path = f'/Journey/JourneyResults/{endpoint(request.origin)}/to/{endpoint(request.destination)}'
        data = await self.tfl(path, accessibilityPreference='stepFreeToVehicle', journeyPreference='leastwalking', walkingSpeed='slow', mode='bus,tube,dlr,overground,elizabeth-line', timeIs='Departing')
        try:
            journeys = data['journeys'][:3]
            if not journeys:
                raise ProviderError('no_accessible_journey', t('TfL 没有返回全程免台阶方案，请调整地点或选择其他模式。'), 404)
            stops = {}
            for journey in journeys:
                for leg in journey['legs']:
                    for key in ('departurePoint', 'arrivalPoint'):
                        point = leg[key]
                        if stop_id(point):
                            stops[stop_id(point)] = point_name(point)
            checks = dict(zip(stops, await asyncio.gather(*(self.station(k,v) for k,v in stops.items()))))
            routes = []
            excluded = 0
            for index, journey in enumerate(journeys):
                legs, lines, station_ids, warnings = [], [], [], []
                walk_m = last_m = 0
                rides = 0
                missing_stop = False
                for leg in journey['legs']:
                    mode = leg['mode']['id']
                    coords = json.loads(leg['path']['lineString'])
                    geometry = LineGeometry(type='LineString',coordinates=[[p[1],p[0]] for p in coords])
                    lines.append(geometry.coordinates)
                    start, end = leg['departurePoint'], leg['arrivalPoint']
                    for point in (start,end):
                        if stop_id(point) and stop_id(point) not in station_ids:
                            station_ids.append(stop_id(point))
                        if mode != 'walking' and not stop_id(point):
                            missing_stop = True
                    is_walk = mode == 'walking'
                    metres = number(leg['distance']) if is_walk else None
                    if is_walk:
                        walk_m += metres
                        last_m = metres
                    else:
                        rides += 1
                        last_m = 0
                    warnings.extend(descriptions(leg.get('disruptions',[])))
                    title = (t('沿接驳路线前往 ') + end.get('commonName',t('目的地'))) if is_walk else ((t('换乘 ') if rides > 1 else t('乘 ')) + MODE_NAMES.get(mode,mode) + ' · ' + ' / '.join(str(x.get('name','')) for x in leg.get('routeOptions',[])))
                    detail = str(leg.get('instruction',{}).get('summary',''))[:2000]
                    if not is_walk and legs and legs[-1]['mode'] != 'walking':
                        detail = t('换乘：从 {p0} 前往 {p1}。换乘通道待确认。 ', p0=legs[-1]['arrival'], p1=point_name(start)) + detail
                    legs.append({'title':title, 'detail':detail, 'mode':mode,
                                 'geometry':geometry.model_dump(),
                                 'departure':point_name(start),'arrival':point_name(end),
                                 'duration_s':number(leg['duration'])*60, 'distance_m':metres,
                                 'departure_time':leg.get('departureTime'), 'arrival_time':leg.get('arrivalTime')})
                station_checks = [checks[k] for k in station_ids]
                if any(c['blocked'] for c in station_checks) or any(BLOCKED.search(s) for s in warnings):
                    excluded += 1
                    continue
                if not legs or not rides:
                    continue
                complete = not missing_stop and bool(station_checks) and all(c['checked'] for c in station_checks)
                routes.append({'id':f'tfl-{index}','travel_mode':'transit', 'geometry':{'type':'MultiLineString','coordinates':lines},
                               'distance_m':None,'duration_s':number(journey['duration'])*60, 'instructions':[], 'applied_constraints':{'step_free_to_vehicle':True},
                               'start_offset_m':None,'end_offset_m':None,'legs':legs,'station_checks':station_checks,
                               'walking_distance_m':walk_m,'last_mile_m':last_m,'transfers':max(0,rides-1),'station_checks_complete':complete,
                               'disruptions':warnings,'departure_time':journey.get('startDateTime'), 'arrival_time':journey.get('arrivalDateTime'),
                               'recommendation':''})
            if not routes:
                raise ProviderError('no_accessible_journey', t('没有可推荐的公共交通方案：返回行程可能受电梯、无障碍通道故障或站点关闭影响，或未提供乘车方案。请尝试其他站点或无障碍车辆。'),404)
            routes.sort(key=lambda r:(not r['station_checks_complete'],r['walking_distance_m'],r['transfers'],r['duration_s']))
            return {'routes':routes,'queried_at':datetime.now(timezone.utc).isoformat(),
                    'dynamic_data_checked':all(r['station_checks_complete'] for r in routes),
                    'source':{'name':'TfL Journey Planner / StopPoint','url':'https://tfl.gov.uk/transport-accessibility/plan-an-accessible-journey'},
                    'excluded_journeys':excluded,'limitations':[t('按全程免台阶、少步行查询；接驳段由 TfL 提供，未按自定义坡度、宽度或路缘值逐段核实。'),
                    t('设施记录不代表电梯当前可用；无故障公告也不等于现场已核实。最近电梯坐标、站内无障碍通道和精确入口尚未提供。'),
                    t('尚未接入 Street Manager 施工数据及实时人流；附近道路可通行比例未知。'),
                    t('时间来自 TfL 行程，包含换乘安排；个人通行速度和等候可能不同。')]}
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            raise malformed() from None
