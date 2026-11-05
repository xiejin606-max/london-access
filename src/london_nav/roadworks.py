"""Current official road events, bounded map data and conservative route proximity."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import time
from zoneinfo import ZoneInfo

from pyproj import Transformer
from shapely import from_wkt, transform as transform_shape
from shapely.geometry import mapping, shape, box, Point

from .localization import t, join
from .schemas import LONDON_BOUNDS

TO_GPS = Transformer.from_crs(27700, 4326, always_xy=True)
TO_METRES = Transformer.from_crs(4326, 27700, always_xy=True)
REGION = box(*LONDON_BOUNDS)
SHARDS = 16
INDEX_META = ('meta', 'roadworks_index_v2')
INDEX_NAMESPACE = 'roadworks_v2'
SOURCE = 'https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/'
RADIUS_M = 40


def transform(function, geometry):
    return transform_shape(geometry, function, interleaved=False)


def normalized(value):
    return str(value or '').strip().lower().replace('-', '_').replace(' ', '_')


def timestamp(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date
    except (ValueError, OverflowError):
        return None


def boundary(data, date_key, time_key, end=False):
    date = timestamp(data.get(date_key))
    if date is None:
        return None
    london = ZoneInfo('Europe/London')
    local = datetime.combine(date.astimezone(london).date(), datetime.min.time(), london)
    clock = timestamp(data.get(time_key))
    if clock:
        clock = clock.astimezone(london)
        return local.replace(hour=clock.hour, minute=clock.minute, second=clock.second).isoformat()
    # A date without an explicit time covers that London calendar day, including DST.
    return (local + timedelta(days=int(end))).isoformat()


def identity(event):
    return str(event['object_type']) + ':' + str(event['object_reference'])


def work_identity(event):
    return str(event['object_type']) + ':' + str(event['object_data'].get('work_reference_number') or event['object_reference'])


def shard_key(event):
    return (INDEX_NAMESPACE, str(int(hashlib.sha256(work_identity(event).encode()).hexdigest()[:8], 16) % SHARDS))


def projection_issue(event):
    """Distinguish unavailable location from a valid geometry outside our search area."""
    kind = normalized(event.get('object_type'))
    field = {'permit':'works_location_coordinates', 'activity':'activity_coordinates',
             'section_58':'section_58_coordinates'}.get(kind)
    raw = event.get('object_data', {}).get(field)
    if not isinstance(raw, str) or len(raw)>100000:
        return True
    geometry = from_wkt(raw, on_invalid='ignore')
    if geometry is None or geometry.is_empty or not geometry.is_valid:
        return True
    west, south, east, north = geometry.bounds
    if not all(math.isfinite(x) for x in geometry.bounds) or not (0 < west <= east < 700000 and 0 < south <= north < 1300000):
        return True
    return REGION.intersects(transform(TO_GPS.transform, geometry))


def project_event(event):
    data = event.get('object_data', {})
    kind = normalized(event.get('object_type'))
    if kind not in ('permit', 'activity', 'section_58'):
        return None
    field = {'permit': 'works_location_coordinates', 'activity': 'activity_coordinates',
             'section_58': 'section_58_coordinates'}[kind]
    raw = data.get(field)
    if not isinstance(raw, str) or len(raw) > 100000:
        return None
    try:
        geometry = from_wkt(raw, on_invalid='ignore')
        if (geometry is None or geometry.is_empty or not geometry.is_valid or geometry.geom_type not in
                ('Point', 'MultiPoint', 'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon')):
            return None
        west, south, east, north = geometry.bounds
        if not all(math.isfinite(x) for x in geometry.bounds) or not (0 < west <= east < 700000 and 0 < south <= north < 1300000):
            return None
        geometry = transform(TO_GPS.transform, geometry.simplify(1, preserve_topology=True))
        if not REGION.intersects(geometry):
            return None
        geojson = json.loads(json.dumps(mapping(geometry), allow_nan=False))
        if len(json.dumps(geojson)) > 30000:
            return None
    except (ValueError, TypeError, OverflowError):
        return None
    end_actual = timestamp(data.get('actual_end_date_time'))
    started = timestamp(data.get('actual_start_date_time'))
    event_type = normalized(event.get('event_type'))
    state = normalized(data.get('work_status_ref') or data.get('work_status'))
    permit = normalized(data.get('permit_status'))
    ended = bool(end_actual or state in ('completed', 'works_completed', 'cancelled', 'closed') or
                 permit in ('cancelled', 'revoked', 'refused', 'closed', 'permit_cancelled', 'permit_revoked', 'permit_refused') or
                 normalized(data.get('cancelled')) in ('yes', 'true') or
                 event_type in ('work_stop', 'permit_cancelled', 'permit_revoked', 'permit_refused', 'activity_cancelled', 'section_58_cancelled', 'section_58_closed'))
    if event_type == 'work_stop_reverted' and not end_actual:
        ended = False
    active = bool(started or state in ('in_progress', 'works_in_progress')) and event_type != 'work_start_reverted'
    start = started.isoformat() if started else boundary(data, 'proposed_start_date' if kind == 'permit' else 'start_date',
                                                        'proposed_start_time' if kind == 'permit' else 'start_time')
    end = end_actual.isoformat() if end_actual else boundary(data, 'proposed_end_date' if kind == 'permit' else 'end_date',
                                                            'proposed_end_time' if kind == 'permit' else 'end_time', True)
    current = data.get('current_traffic_management_type_ref') or data.get('current_traffic_management_type')
    traffic = current or data.get('traffic_management_type_ref') or data.get('traffic_management_type')
    footway = data.get('close_footway_ref') or data.get('close_footway')
    precision = {}
    for edge, actual in [('start', started), ('end', end_actual)]:
        date_key = ('proposed_' if kind == 'permit' else '') + edge + '_date'
        time_key = ('proposed_' if kind == 'permit' else '') + edge + '_time'
        date = timestamp(data.get(date_key))
        precision[edge + '_date_only'] = date.astimezone(ZoneInfo('Europe/London')).date().isoformat() if date and not actual and not timestamp(data.get(time_key)) else None
    return {'id': hashlib.sha256(work_identity(event).encode()).hexdigest()[:24], **precision,
            'reference': str(event['object_reference'])[:300], 'kind': kind,
            'work_reference': str(data.get('work_reference_number') or event['object_reference'])[:300],
            'street': str(data.get('street_name') or data.get('activity_name') or 'Street Manager')[:200],
            'authority': str(data.get('highway_authority') or '')[:200],
            'geometry': geojson, 'updated_at': event['event_time'], 'start': start, 'end': end,
            'ended': ended, 'active': active, 'traffic': str(traffic or '')[:200],
            'footway': str(footway or '')[:200],
            'location_type': str(data.get('works_location_type') or data.get('activity_location_type') or '')[:200]}


def update_shard(before, event):
    result = deepcopy(before or {'items': {}, 'truncated': False})
    item = project_event(event)
    item_id = hashlib.sha256(work_identity(event).encode()).hexdigest()[:24]
    old = result['items'].get(item_id)
    if old and timestamp(old['updated_at']) >= timestamp(event['event_time']):
        return result
    issue = item is None and projection_issue(event)
    if item or issue or old:
        result['items'][item_id] = item or {'id':item_id, 'kind':normalized(event['object_type']),
            'work_reference':str(event['object_data'].get('work_reference_number') or event['object_reference']),
            'updated_at':event['event_time'], 'projection_error':issue, 'ended':not issue}
    # Keep latest lifecycle tombstones so delayed older permit revisions cannot resurrect works.
    for key, value in list(result['items'].items()):
        if value.get('ended'):
            result['items'][key] = {k:value[k] for k in ('id','kind','work_reference','updated_at','ended')}
    # Never silently drop state to fit a document. The receiver returns 503 for a full shard.
    if len(json.dumps(result).encode()) > 700000:
        raise ValueError('Roadworks directory shard capacity reached')
    return result


async def backfill(store):
    """Idempotent upgrade: read current objects again inside each shard transaction."""
    values = await store.scan('objects')
    count = 0
    for value in values:
        if project_event(value) is None and not projection_issue(value):
            continue
        object_key, index_key = ('objects', identity(value)), shard_key(value)
        def change(before):
            current = before[object_key]
            return None, {index_key: update_shard(before[index_key], current)} if current else {}
        await store.transact([object_key, index_key], change)
        count += 1
    await store.transact([INDEX_META], lambda _: (None, {INDEX_META: {
        'complete': True, 'version': 2, 'built_at': datetime.now(timezone.utc).isoformat()}}))
    return count


def display_event(item, now):
    if item.get('ended') or item.get('projection_error'):
        return None
    start, end = timestamp(item['start']), timestamp(item['end'])
    if item['ended'] or (end and end <= now and not item['active']):
        return None
    if start and start > now + timedelta(days=7):
        return None
    phase = ('planned' if start and start > now else 'overdue' if end and end <= now
             else 'active' if item['active'] or (start and item['kind'] != 'permit')
             else 'scheduled' if start else 'unknown')
    footway, traffic = normalized(item['footway']), normalized(item['traffic'])
    closure = 'road_closure' in traffic
    if item['kind'] == 'section_58':
        severity, label = 'info', t('道路开挖限制')
        detail = t('Section 58 限制后续道路开挖，不代表道路或人行道封闭。')
    elif footway.startswith('yes') and ('alternative' in footway or footway == 'yes'):
        severity, label = 'high', t('人行道封闭 / 改道')
        detail = t('官方报告人行道封闭或需改道；替代路线的轮椅通行条件待确认。')
    elif footway.startswith('yes'):
        severity, label = 'medium', t('临时人行通道')
        detail = t('官方报告设置临时人行通道；宽度、坡板及路缘条件待确认。')
    elif closure:
        severity, label = 'medium', t('道路封闭')
        detail = t('官方报告车行道封闭；不能据此判断人行道是否可通行。')
    else:
        severity, label = 'medium', t('道路施工 / 活动')
        detail = t('附近有道路施工或活动记录，具体通行影响待确认。')
    return {**item, 'phase': phase, 'severity': severity, 'label': label, 'detail': detail,
            'source': 'Street Manager · DfT', 'source_url': SOURCE, 'road_closure': closure}


def coverage_note(status):
    if status == 'disabled':
        return t('道路动态尚未启用。')
    if status == 'initializing':
        return t('道路动态正在准备，暂未完成路线核对。')
    if status == 'unavailable':
        return t('道路动态暂时无法更新，请重新检查后再出发。')
    if status == 'partial':
        return t('部分道路动态或地面路段资料不完整，请结合现场情况确认。')
    if status == 'stale':
        return t('超过 24 小时未收到道路更新，当前记录可能过期，请重新确认。')
    return t('已核对订阅以来收到的道路事件，不代表覆盖全部施工。')


class Roadworks:
    def __init__(self, store, now=lambda: datetime.now(timezone.utc), clock=time.monotonic):
        self.store, self.now, self.clock = store, now, clock
        self.cached, self.expires, self.lock = None, 0, asyncio.Lock()

    async def snapshot(self):
        if self.cached is not None and self.clock() < self.expires:
            return self.cached
        async with self.lock:
            if self.cached is not None and self.clock() < self.expires:
                return self.cached
            now = self.now()
            base = {'checked_at': now.isoformat(), 'status': 'unavailable', 'items': [],
                    'first_received_at': None, 'last_received_at': None, 'coverage': 'events_since_subscription', 'unlocated_events':0}
            try:
                async with asyncio.timeout(8):
                    ready = await self.store.get(*INDEX_META)
                    if not ready or not ready.get('complete'):
                        base['status'] = 'initializing'
                    else:
                        meta, *shards = await asyncio.gather(self.store.get('meta', 'street_manager'),
                            *(self.store.get(INDEX_NAMESPACE, str(i)) for i in range(SHARDS)))
                        meta = meta or {}
                        unique = {}
                        for shard in shards:
                            for item in (shard or {}).get('items', {}).values():
                                key = (item['kind'], item['work_reference'])
                                if key not in unique or timestamp(item['updated_at']) > timestamp(unique[key]['updated_at']):
                                    unique[key] = item
                        base.update(items=list(unique.values()), first_received_at=meta.get('first_received_at'),
                                    last_received_at=meta.get('last_received_at'), status='ok')
                        base['unlocated_events'] = sum(bool(item.get('projection_error')) for item in unique.values())
                        subscriptions = meta.get('subscriptions', {})
                        if (any((s or {}).get('truncated') for s in shards) or
                            len(subscriptions) < 3 or any(s.get('status') != 'confirmed' for s in subscriptions.values()) or
                            meta.get('unparsed_events', 0) or base['unlocated_events']):
                            base['status'] = 'partial'
                        received = timestamp(meta.get('last_received_at'))
                        if received and now-received > timedelta(hours=24):
                            base['status'] = 'stale'
            except Exception:
                # Do not expose database details or silently reuse old hazards after an outage.
                pass
            self.cached = base
            self.expires = self.clock() + (15 if base['status'] == 'unavailable' else 120)
            return base

    async def map_data(self, bounds=None):
        snapshot = await self.snapshot()
        area, now = box(*(bounds or LONDON_BOUNDS)), self.now()
        items = [view for item in snapshot['items'] if (view := display_event(item, now)) and area.intersects(shape(item['geometry']))]
        items.sort(key=lambda item: (item['phase'] == 'planned', {'high':0,'medium':1,'info':2}[item['severity']], item['id']))
        return {**{k:v for k,v in snapshot.items() if k != 'items'}, 'type':'FeatureCollection',
                'features': [{'type':'Feature', 'geometry':item['geometry'],
                    'properties':{k:v for k,v in item.items() if k not in ('geometry', 'ended', 'active')}} for item in items[:300]],
                'total':len(items), 'truncated':len(items)>300, 'note':coverage_note(snapshot['status'])}

    async def assess(self, routes):
        snapshot, now = await self.snapshot(), self.now()
        events = [(view, transform(TO_METRES.transform, shape(item['geometry'])))
                  for item in snapshot['items'] if (view := display_event(item, now))]
        for route in routes:
            mode = route.get('travel_mode', 'wheelchair')
            segments, missing = [], False
            raw_segments = ([(leg.get('mode'), leg.get('geometry')) for leg in route.get('legs', []) if leg.get('mode') in ('walking', 'bus')]
                            if mode == 'transit' else [(mode, route.get('geometry'))])
            if mode == 'taxi':
                raw_segments += [('access_point', point) for point in route.get('access_points', [])]
            if mode == 'transit' and not route.get('legs'):
                missing = True
            for segment_mode, geometry in raw_segments:
                try:
                    if geometry is None:
                        missing = True
                        continue
                    segments.append((segment_mode, transform(TO_METRES.transform, shape(geometry))))
                except (ValueError, TypeError):
                    missing = True
            impacts = []
            arrival = timestamp(route.get('arrival_time')) or now + timedelta(seconds=min(route.get('duration_s') or 0, 86400))
            for item, geometry in events:
                matches = [(segment_mode, line.distance(geometry)) for segment_mode, line in segments if line.distance(geometry) <= RADIUS_M]
                if not matches:
                    continue
                def severity_for(segment):
                    return 'high' if item['road_closure'] and segment in ('taxi','bus') else item['severity']
                segment_mode, distance = min(matches, key=lambda match:({'high':0,'medium':1,'info':2}[severity_for(match[0])],match[1]))
                start = timestamp(item['start'])
                relevant = item['phase'] != 'planned' or bool(start and start <= arrival)
                severity = severity_for(segment_mode)
                impacts.append({**{k:v for k,v in item.items() if k not in ('geometry','ended','active')},
                    'severity':severity, 'distance_m':round(distance), 'segment_mode':segment_mode, 'during_journey':relevant})
            impacts.sort(key=lambda item:(not item['during_journey'], {'high':0,'medium':1,'info':2}[item['severity']],item['distance_m']))
            high = sum(i['during_journey'] and i['severity']=='high' for i in impacts)
            medium = sum(i['during_journey'] and i['severity']=='medium' for i in impacts)
            status = 'partial' if missing and snapshot['status']=='ok' else snapshot['status']
            route['roadworks'] = {**{k:v for k,v in snapshot.items() if k != 'items'}, 'status':status,
                'impacts':impacts[:12], 'total':len(impacts), 'high_count':high, 'medium_count':medium,
                'risk_score':high*3+medium, 'radius_m':RADIUS_M, 'note':coverage_note(status),
                'scope':'ground_legs' if mode == 'transit' else 'driving_route' if mode == 'taxi' else 'route',
                'summary':t('路线附近有 {p0} 处道路事件，其中 {p1} 处需重点确认。', p0=len(impacts),p1=high)
                    if impacts else t('当前收到的记录中，未发现路线附近的道路事件。') if status=='ok' else coverage_note(status)}
        return snapshot


def advice_lines(report):
    if not report:
        return []
    lines = [t(report['summary']), t(report['note'])]
    for item in report.get('impacts', [])[:4]:
        phase = {'planned':t('计划'), 'active':t('进行中'), 'scheduled':t('计划时段 · 未确认开工'), 'overdue':t('结束时间待更新'), 'unknown':t('时间待确认')}[item['phase']]
        lines.append(t('{p0}：{p1}（{p2}，距路线约 {p3} 米）。{p4}', p0=item['street'], p1=t(item['label']),
                       p2=phase, p3=item['distance_m'], p4=t(item['detail'])))
        if item.get('segment_mode') == 'access_point':
            lines.append(t('所选上下车地点附近 · 实际停靠点和接驳通道待确认'))
    if report.get('impacts'):
        lines.append(t('位置邻近不等于路线被阻断；请确认具体人行道、临时通道和入口。'))
    return lines
