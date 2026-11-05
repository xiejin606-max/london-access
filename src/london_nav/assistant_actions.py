"""Small, validated assistant tools whose answers use current journey evidence."""
from .localization import t, join, LocalizedLabels
import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field
from .schemas import Model
from .journey_analysis import LABELS, describe


class AssistantTask(Model):
    kind: Literal['itinerary', 'risks', 'preferences', 'capabilities', 'data_limits', 'refresh', 'no_change']
    route_number: int | None = Field(ge=0, le=10)
    topic: Literal['crowding', 'roadworks', 'lifts', 'general'] | None


def make_task(kind, route_number=None, topic=None):
    return AssistantTask(kind=kind, route_number=route_number, topic=topic)


def parse_assistant_task(message):
    # Mixed navigation changes are handled by the main intent interpreter.
    if re.search(r'从.+(?:到|去)|\bfrom .+ to\b|改去|起点改|终点改|改成|切换成', message, re.I):
        return None
    refresh = r'刷新|重新(?:查询|规划|检查|查)|再查(?:一下|一次)|出发前.*(?:查|检查)|更新(?:路线|行程|电梯)|refresh|recheck'
    if re.search(refresh, message, re.I) and not re.search(r'按钮|怎么|如何|哪里', message):
        if re.search(r'(?:不需要|不想|不要|不用|不必|别|取消|do not|don.t)\s*(?:(?:再|帮我|替我)\s*)*(?:' + refresh + ')', message, re.I):
            return make_task('no_change')
        return make_task('refresh')
    if re.search(r'你(?:能|可以|会)(?:做|帮)|有哪些功能|功能介绍|what can you', message, re.I):
        return make_task('capabilities')
    if not re.search(r'调整|修改|设置|取消|清除|重置|优先', message) and re.search(r'(?:我的|当前|查看|记住了什么|what are my).*(?:偏好|要求|条件|preferences)|我的偏好', message, re.I):
        return make_task('preferences')
    question = bool(re.search(r'哪|吗|有没有|是否|多少|能不能|数据|\?|？', message))
    if question:
        for pattern, topic in [('人少|人流|拥挤|客流|crowd', 'crowding'), ('施工|封路|道路关闭|roadworks|closures', 'roadworks'), ('最近.*电梯|电梯.*最近|电梯.*位置|电梯在哪|nearest lift|lift location', 'lifts')]:
            if re.search(pattern, message, re.I):
                return make_task('data_limits', topic=topic)
    if re.search(r'按钮|怎么选|如何选|怎么切换|怎么使用', message):
        return None
    match = re.search(r'第\s*([0-9零〇一二两三四五六七八九十百千万]+)\s*(?:个|条)?(?:方案|路线)?|(?:方案|路线)\s*([0-9零〇一二两三四五六七八九十百千万]+)', message)
    match = match or re.search(r'(?:option|route)\s*(\d+)', message, re.I)
    route_number = None
    if match:
        token = match[1] or match[2]
        if token.isascii() and token.isdigit():
            value = int(token)
        elif token in '一二三四五六七八九十' and len(token) == 1:
            value = '一二三四五六七八九十'.index(token) + 1
        elif token == '两':
            value = 2
        else:
            value = 0
        route_number = value if 1 <= value <= 10 else 0
    if re.search(r'注意事项|有什么风险|风险|有台阶|无障碍设施|电梯.*(?:坏|故障|正常|可用)|站点公告|入口.*(?:确认|能走)', message):
        return make_task('risks', route_number)
    if re.search(r'怎么走|行程(?:说明|总结|摘要)|总结.*行程|分几段|先.*再.*怎么|在哪下车|哪里下车|几点(?:出发|到)|接下来.*(?:走|做)|itinerary', message, re.I):
        return make_task('itinerary', route_number)
    return None


def london_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo('Europe/London'))
        return parsed.astimezone(ZoneInfo('Europe/London')).strftime('%H:%M')
    except (ValueError, OverflowError):
        return None


def preference_text(preferences):
    parts = [t('当前偏好：{p0}。', p0=LABELS[preferences.priority])]
    if preferences.max_walking_m is not None:
        parts.append(t('接驳 / 路程不超过 {p0:g} 米。', p0=preferences.max_walking_m))
    if preferences.max_transfers is not None:
        parts.append(t('最多换乘 {p0} 次。', p0=preferences.max_transfers))
    parts.append(t('轮椅和公共交通查询保留避开台阶要求。可在“调整偏好”中修改，也可以继续告诉我。'))
    return join('\n', parts)


LIMITS = LocalizedLabels({
    'crowding': '目前没有实时人流数据，无法判断哪条路线更少人。可以先比较换乘次数和接驳距离；不会用道路等级或路线长短猜测拥挤程度。',
    'roadworks': '目前尚未接入道路施工和封路事件，无法确认某条道路是否受临时施工影响。现有公共交通会查询站点故障与公告；出发前可以重新查询。',
    'lifts': '目前没有完整的电梯与入口坐标，无法判断哪个下车点离可用电梯最近。可查看当前方案的站点设施和公告，并向站务人员确认具体入口。',
    'general': '可以比较已查到的路线、接驳、换乘和站点公告；实时人流、道路施工、最近电梯位置和车辆轮椅位仍缺少数据。',
})


def answer_task(task, request, context):
    from .roadworks import advice_lines
    action, next_action = 'information', None
    if task.kind == 'no_change':
        reply = t('保持当前行程，没有重新查询或切换方案。')
    elif task.kind == 'refresh':
        if request.draft.origin_query and request.draft.destination_query:
            action, next_action = 'refresh', 'refresh'
            reply = t('将按当前起终点、出行方式和偏好重新查询路线；公共交通同时更新站点故障信息。')
        else:
            next_action = 'planning'
            reply = t('请先补充并确认起点和终点，再重新查询路线。')
    elif task.kind == 'preferences':
        reply = preference_text(request.preferences)
        next_action = 'preferences'
    elif task.kind == 'capabilities':
        reply = t('我可以确认起终点，规划轮椅、步行、公交 / 地铁和打车行程，比较不同出行方式、结合最近对话分析取舍、解释分段路线与注意事项，按你的偏好调整，并在出发前刷新。\n例如：“第二个方案怎么走”“少换乘优先”“接驳最多500米”“重新检查路线”。')
    elif task.kind == 'data_limits':
        reply = LIMITS[task.topic or 'general']
        if task.topic in ('roadworks', 'general') and context and any(f.get('roadworks') for f in context.get('routes', [])):
            facts = context['routes']
            index = request.selected_index if request.selected_index is not None else context.get('recommended_index')
            fact = next((f for f in facts if f['index'] == index), facts[0])
            reply = join('\n', [describe(fact), *advice_lines(fact.get('roadworks'))])
            if task.topic == 'general':
                reply += t('\n实时人流、最近电梯位置和车辆轮椅位仍缺少完整数据。')
        next_action = 'refresh' if task.topic == 'roadworks' else None
    else:
        facts = (context or {}).get('routes', [])
        index = task.route_number - 1 if task.route_number is not None else request.selected_index
        if index is None:
            index = (context or {}).get('recommended_index')
        fact = next((f for f in facts if f['index'] == index), None)
        if not facts:
            reply = t('当前没有有效的路线资料，请先查询；如果已查过，请重新查询后再查看行程说明。')
            next_action = 'refresh'
        elif fact is None:
            reply = t('当前没有这个编号的方案，请从现有方案中选择要查看的行程。')
        else:
            lines = [describe(fact) + t('。')]
            lines.extend(advice_lines(fact.get('roadworks')))
            if task.kind == 'itinerary':
                for position, leg in enumerate(fact.get('legs', []), 1):
                    detail = t(leg['title']) if leg.get('title') else t('行程段')
                    if leg.get('departure') and leg.get('arrival'):
                        detail += f"：{leg['departure']} → {leg['arrival']}"
                    depart, arrive = london_time(leg.get('departure_time')), london_time(leg.get('arrival_time'))
                    if depart:
                        detail += f'，{depart}' + (f'–{arrive}' if arrive else t(' 出发')) + t('（伦敦时间）')
                    lines.append(f'{position}. {detail}')
                if not fact.get('legs'):
                    lines.append(t('沿地图标出的路线前往目的地，详细转向请查看路线指引。'))
                if fact.get('last_mile_m') is not None:
                    lines.append(t('下车后接驳约 {p0:.0f} 米。', p0=fact['last_mile_m']))
            if fact['mode'] == 'transit':
                lines.append(t('站点故障查询已完成；没有公告不代表现场已核实。') if fact['checks_complete'] else t('部分站点故障状态待确认，出发前建议重新查询。'))
                if not fact['walking_complete']:
                    lines.append(t('部分换乘通道距离未提供，实际接驳可能更长。'))
                for notice in fact.get('notices', []):
                    lines.append(t('站点资料：') + t(notice))
                lines.append(t('入口、站内无障碍通道和接驳路面的路宽、路缘仍待确认。'))
            elif fact['mode'] == 'taxi':
                lines.append(t('需要另行预约无障碍车辆，并确认坡板空间、可停靠位置、路缘及目的地入口；接驳距离尚未核实。'))
            else:
                lines.append(t('已应用轮椅通行条件；路网连接段和入口待确认。') if fact['step_free'] else t('步行模式未应用轮椅坡度、宽度和路缘限制。'))
            checked = london_time((context or {}).get('queried_at'))
            if checked:
                lines.append(t('路线资料查询于 {p0}（伦敦时间）。', p0=checked))
            reply = join('\n', lines)
    return {'action': action, 'reply': reply, 'next_action': next_action, 'route_index': None,
            'preferences': request.preferences.model_dump(), 'draft': request.draft.model_dump(),
            'help_topic': None, 'mode': 'local', 'provider': None, 'warnings': [],
            'recognized': True, 'requires_confirmation': False, 'crowding_verified': False}
