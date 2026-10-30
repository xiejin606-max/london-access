"""Bounded comparison of independent provider journeys with explicit time bases."""
from .localization import t, LocalizedLabels
import asyncio
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .ors import ProviderError

MODES = LocalizedLabels({'wheelchair': '轮椅直达', 'transit': '公交 / 地铁', 'taxi': '出租车 / 网约车'})


def transit_elapsed(departure, duration, now):
    try:
        parsed = datetime.fromisoformat(departure.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo('Europe/London'))
        wait = (parsed - now).total_seconds()
        # A past departure cannot be used as an immediately boardable service.
        return wait + duration if wait >= 0 else None
    except (AttributeError, ValueError, TypeError):
        return None


async def compare_modes(planner, request):
    started = datetime.now(timezone.utc)
    async def one(mode):
        try:
            return await asyncio.wait_for(planner.directions(request.model_copy(update={'travel_mode': mode})), timeout=45)
        except (ProviderError, TimeoutError):
            return None
    results = await asyncio.gather(*(one(mode) for mode in MODES))
    routes, failures = [], []
    for mode, result in zip(MODES, results):
        if result is None:
            failures.append({'mode': mode, 'message': MODES[mode] + t('暂未取得可用方案，可稍后重新查询。')})
            continue
        for item in result['routes'][:3]:
            item = {**item, 'query_scope': 'all', 'source': result['source'],
                    'queried_at': result['queried_at'], 'limitations': result.get('limitations', [])}
            item['comparison_duration_s'] = (item['duration_s'] if mode == 'wheelchair' else
                transit_elapsed(item.get('departure_time'), item['duration_s'], started) if mode == 'transit' else None)
            item['time_basis'] = (t('轮椅路程估算') if mode == 'wheelchair' else
                t('含出发前等待的估算') if mode == 'transit' and item['comparison_duration_s'] is not None else
                t('行程时间；出发等待待确认') if mode == 'transit' else t('仅行车，不含候车和实时拥堵'))
            routes.append(item)
    if not routes:
        raise ProviderError('no_comparable_routes', t('各方式均未取得可用方案，请稍后重试，或分别选择一种出行方式查询。'), 502)
    return {'routes': routes, 'query_scope': 'all', 'queried_at': started.isoformat(),
            'source': {'name': 'openrouteservice / TfL', 'url': 'https://tfl.gov.uk/'},
            'mode_failures': failures, 'dynamic_data_checked': False,
            'limitations': [t('不同方式的用时为估算；打车尚缺候车时间、车辆供给和上下车接驳信息。')] + [f['message'] for f in failures]}
