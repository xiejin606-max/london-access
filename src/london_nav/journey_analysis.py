"""Compare provider facts without asking a language model to invent measurements."""
from .localization import t, join, LocalizedLabels, canonical
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import re
import secrets
import time

from pydantic import Field
from typing import Literal
from .schemas import Model, Preferences, Priority


class AnalysisTask(Model):
    action: Literal['compare', 'explain', 'select', 'preferences', 'accept']
    priority: Priority | None
    max_walking_m: float | None = Field(ge=0, le=50000)
    max_transfers: int | None = Field(ge=0, le=10)
    clear_walking: bool
    clear_transfers: bool
    reset: bool


def task(action='compare', priority=None, **changes):
    return AnalysisTask(action=action, priority=priority, max_walking_m=None,
                        max_transfers=None, clear_walking=False, clear_transfers=False,
                        reset=False).model_copy(update=changes)


ENGLISH_DISTANCE_LIMIT = re.compile(r'\blimit\s+(?:connecting distance|walking(?: distance)?)\s+to\s+(\d+(?:\.\d+)?)\s*(kilometres?|kilometers?|km|metres?|meters?|m)\b', re.I)


def parse_analysis(message, current_preferences=None):
    if re.search(r"\b(?:do not|don.t)\s+limit\s+(?:connecting distance|walking(?: distance)?)", message, re.I):
        return task('compare')
    if re.search(r'(?:不要|不用|不需要|不想|别)(?:帮我)?(?:重置|清除|取消所有)偏好|\b(?:do not|don.t)\s+(?:reset|clear)\s+(?:(?:my|the)\s+)?preferences', message, re.I):
        return task('compare')
    if message.lower() in ('应用这些出行偏好', 'apply these travel preferences'):
        return task('preferences')
    # Endpoint changes and UI help belong to their own tools.
    if re.search(r'按钮|在哪里|怎么使用|如何使用', message, re.I):
        return None
    if re.search(r'(?:不要|别|不用|不必|不想)(?:帮我|替我)?(?:选|选择|采用)|(?:don.t|do not).*select', message, re.I):
        return task('compare')
    if re.search(r'(?:取消|不再|不用).*?(?:少换乘|少走路|最快|优先)', message) and '限制' not in message:
        target = next((priority for phrase, priority in [('少换乘', 'fewest_transfers'), ('少走路', 'least_walking'), ('最快', 'fastest')] if phrase in message), None)
        keep = current_preferences is not None and target is not None and current_preferences.priority != target
        result = task('preferences', None if keep else 'balanced')
        clauses = re.split(r'[，,；;]', message, maxsplit=1)
        if len(clauses) > 1:
            following = parse_analysis(clauses[1], current_preferences)
            if following:
                if following.priority is None:
                    following.priority = result.priority
                return following
        return result
    if re.fullmatch(r'(?:就|那就)?(?:选|选择|采用|用)(?:你)?推荐的(?:方案|路线)?[吧。！!\s]*', message):
        return task('accept')
    if re.search(r'重置偏好|清除偏好|取消所有偏好|reset preferences', message, re.I):
        return task('preferences', reset=True)
    if re.search(r'为什么|推荐理由|解释.*(?:方案|路线)|why.*(?:route|recommend)', message, re.I):
        return task('explain')
    priority = None
    if re.search(r'少换乘|换乘(?:最)?少|不(?:想|要)?换乘|fewer transfers|fewest transfers|no transfers', message, re.I):
        priority = 'fewest_transfers'
    elif re.search(r'少走(?:路|一点)?|少步行|少接驳|(?:步行|接驳)(?:距离)?(?:最)?(?:少|短)|less walking|least walking', message, re.I):
        priority = 'least_walking'
    elif re.search(r'最快|更快|用时(?:最)?短|省时间|fastest', message, re.I):
        priority = 'fastest'
    elif re.search(r'(?:适合|方便).*轮椅|轮椅.*(?:适合|方便)|无障碍优先|prefer wheelchair access|(?:best|suitable|better) for (?:a )?wheelchair', message, re.I):
        priority = 'wheelchair'
    clear_walking = bool(re.search(r'(?:取消|不用|不再).*?(?:步行|走路|接驳).*?限制|(?:remove|clear) (?:the )?walking limit', message, re.I))
    clear_transfers = bool(re.search(r'(?:取消|不用|不再).*?换乘.*?限制|(?:remove|clear) (?:the )?transfer limit', message, re.I))
    distance = re.search(r'(?:最多|不超过|至多|上限|不能超过|at most|no more than|maximum)\s*(\d+(?:\.\d+)?)\s*(公里|千米|米|km|m)', message, re.I)
    distance = distance or ENGLISH_DISTANCE_LIMIT.search(message)
    transfers = re.search(r'(?:最多|不超过|至多|上限)\s*([零一二三四五六七八九十\d]+)\s*次(?:换乘)?', message)
    transfers = transfers or re.search(r'(?:at most|no more than|maximum)\s*(\d+)\s*transfers?', message, re.I)
    steps = bool(re.search(r'避开台阶|不要台阶|免台阶|avoid steps|step.free', message, re.I))
    if not any((priority, clear_walking, clear_transfers, distance, transfers, steps)):
        return None
    # Negated preferences are not silently converted into the opposite preference.
    if re.search(r'不要少|不用少|不想少|不需要少|不用考虑|不要考虑', message):
        return None
    question = bool(re.search(r'哪个|哪条|哪个方案|哪一个|which|\?|？', message, re.I))
    select = bool(re.search(r'帮我选|替我选|就选|选择.*(?:最少|最短|最快)', message))
    result = task('select' if select else ('compare' if question else 'preferences'), priority,
                  clear_walking=clear_walking, clear_transfers=clear_transfers)
    if distance and re.search(r'步行|走|接驳|walking|connecting distance', message, re.I):
        value = float(distance[1]) * (1000 if distance[2].lower() in ('公里', '千米', 'km', 'kilometre', 'kilometres', 'kilometer', 'kilometers') else 1)
        if value > 50000:
            return None
        result.max_walking_m = value
    if transfers:
        value = int(transfers[1]) if transfers[1].isdigit() else '零一二三四五六七八九十'.find(transfers[1])
        if not 0 <= value <= 10:
            return None
        result.max_transfers = value
    if re.search(r'不(?:想|要)?换乘|不要换乘|no transfers', message, re.I) and not re.search(r'换乘(?:次数)?(?:太多|那么多|过多)', message):
        result.max_transfers = 0
    return result


def update_preferences(current, intent):
    if intent.reset:
        return Preferences()
    if intent.action not in ('preferences', 'select'):
        return current
    changes = {}
    if intent.priority is not None:
        changes['priority'] = intent.priority
    for field, clear in [('max_walking_m', intent.clear_walking), ('max_transfers', intent.clear_transfers)]:
        value = getattr(intent, field)
        if clear or value is not None:
            changes[field] = None if clear else value
    return Preferences.model_validate({**current.model_dump(), **changes})


def number(value):
    return value if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 else None


def summarize(routes):
    facts = []
    for index, route in enumerate(routes[:10]):
        mode = route.get('travel_mode', 'wheelchair')
        checks = route.get('station_checks', [])
        legs = route.get('legs', [])
        notices = [str(note)[:500] for note in route.get('disruptions', [])[:12]]
        for field in ('disruptions', 'facilities'):
            notices.extend(canonical(str(check.get('name', t('站点'))) + t('：') + (t(str(note)) if field == 'facilities' else str(note)))[:500]
                           for check in checks[:12] for note in check.get(field, [])[:12])
        walking_complete = not any(a.get('mode') != 'walking' and b.get('mode') != 'walking'
                                   for a, b in zip(legs, legs[1:]))
        if mode == 'transit':
            walking = number(route.get('walking_distance_m'))
            walking_complete = walking_complete and all(number(leg.get('distance_m')) is not None for leg in legs if leg.get('mode') == 'walking')
        else:
            walking = number(route.get('distance_m')) if mode != 'taxi' else None
        facts.append({'index': index, 'mode': mode, 'duration_s': number(route.get('duration_s')),
                      'query_scope': route.get('query_scope'),
                      'comparison_duration_s': number(route.get('comparison_duration_s')),
                      'time_basis': route.get('time_basis'),
                      'uses_total_time': route.get('query_scope') == 'all' or (mode == 'transit' and bool(route.get('time_basis'))),
                      'departure_time': route.get('departure_time') if isinstance(route.get('departure_time'), str) else None,
                      'arrival_time': route.get('arrival_time') if isinstance(route.get('arrival_time'), str) else None,
                      'walking_m': walking, 'walking_complete': walking_complete and walking is not None,
                      'transfers': number(route.get('transfers')) if mode == 'transit' else 0,
                      'step_free': mode == 'wheelchair' or (mode == 'transit' and route.get('applied_constraints', {}).get('step_free_to_vehicle') is True),
                      'checks_complete': route.get('station_checks_complete') is True,
                      'blocked': any(c.get('blocked') for c in checks),
                      'announcements': sum(len(c.get('disruptions', [])) for c in checks),
                      'last_mile_m': number(route.get('last_mile_m')),
                      'legs': [{key: value[:500] for key in ('title', 'detail', 'departure', 'arrival', 'departure_time', 'arrival_time')
                                if isinstance(value := leg.get(key), str)} for leg in legs[:20]],
                      'notices': notices[:12]})
        if route.get('roadworks'):
            facts[-1]['roadworks'] = deepcopy(route['roadworks'])
    return facts


class ContextStore:
    def __init__(self, ttl=900, capacity=100, clock=time.monotonic):
        self.ttl, self.capacity, self.clock = ttl, capacity, clock
        self.items = OrderedDict()

    def put(self, facts, recommended_index=None, queried_at=None):
        self._prune()
        token = secrets.token_urlsafe(24)
        self.items[token] = {'expires': self.clock() + self.ttl, 'routes': deepcopy(facts), 'recommended_index': recommended_index,
                             'queried_at': queried_at,
                             'expires_at': (datetime.now(timezone.utc) + timedelta(seconds=self.ttl)).isoformat()}
        while len(self.items) > self.capacity:
            self.items.popitem(last=False)
        return token

    def _prune(self):
        now = self.clock()
        for token in list(self.items):
            if self.items[token]['expires'] <= now:
                del self.items[token]

    def get(self, token):
        self._prune()
        return self.items.get(token)


LABELS = LocalizedLabels({'balanced': '综合比较', 'fewest_transfers': '少换乘', 'least_walking': '少走路', 'fastest': '用时短', 'wheelchair': '轮椅出行'})


def describe(fact):
    parts = [t('方案 {p0}', p0=fact['index'] + 1)]
    if fact.get('query_scope') == 'all':
        parts.append({'wheelchair':t('轮椅直达'),'transit':t('公交 / 地铁'),'taxi':t('打车参考'),'walking':t('步行')}[fact['mode']])
    if fact['duration_s'] is not None:
        parts.append((t('行程') if fact['mode'] == 'transit' else '') + t('约 {p0} 分钟', p0=max(1, round(fact['duration_s'] / 60))))
    if fact.get('time_basis'):
        if fact['mode'] == 'transit' and fact.get('comparison_duration_s') is not None:
            parts.append(t('含出发等待共约 {p0} 分钟', p0=max(1, round(fact['comparison_duration_s'] / 60))))
        else:
            parts.append(t(fact['time_basis']))
    if fact['mode'] == 'transit' and fact['transfers'] is not None:
        parts.append(t('{p0:g} 次换乘', p0=fact['transfers']))
    if fact['walking_m'] is not None:
        noun = t('已记录接驳') if fact['mode'] == 'transit' else t('路程')
        parts.append(t('{p0} {p1:.0f} 米', p0=noun, p1=fact['walking_m']))
    elif fact['mode'] == 'taxi':
        parts.append(t('上下车接驳距离待确认'))
    return join('，', parts)


def compare(facts, preferences, criterion=None, selected_index=None):
    priority = criterion or preferences.priority
    candidates, exclusions = [], []
    unverified = False
    for fact in facts:
        reasons = []
        if fact['blocked']:
            reasons.append(t('有通行故障'))
        if priority == 'wheelchair' and not fact['step_free']:
            reasons.append(t('缺少轮椅通行依据'))
        if preferences.max_walking_m is not None:
            if fact['walking_m'] is None or not fact['walking_complete']:
                reasons.append(t('接驳距离不完整'))
            elif fact['walking_m'] > preferences.max_walking_m:
                reasons.append(t('超过 {p0:g} 米限制', p0=preferences.max_walking_m))
        if preferences.max_transfers is not None:
            if fact['transfers'] is None:
                reasons.append(t('换乘次数未知，无法核对上限'))
            elif fact['transfers'] > preferences.max_transfers:
                reasons.append(t('不满足最多 {p0} 次换乘', p0=preferences.max_transfers))
        metric = {'fewest_transfers': 'transfers', 'least_walking': 'walking_m', 'fastest': 'duration_s'}.get(priority)
        if metric and fact[metric] is None:
            reasons.append(t('缺少比较数据'))
        if priority == 'fastest' and fact.get('uses_total_time') and fact.get('comparison_duration_s') is None:
            reasons.append(t('缺少候车或出发等待时间，无法比较总用时'))
        if priority == 'least_walking' and not fact['walking_complete']:
            reasons.append(t('接驳距离不完整'))
        if reasons:
            exclusions.append(t('方案 {p0}：', p0=fact['index'] + 1) + join('、', reasons))
            known_failure = fact['blocked'] or (
                preferences.max_walking_m is not None and fact['walking_complete'] and fact['walking_m'] is not None and fact['walking_m'] > preferences.max_walking_m
            ) or (preferences.max_transfers is not None and fact['transfers'] is not None and fact['transfers'] > preferences.max_transfers)
            unverified = unverified or not known_failure
        else:
            candidates.append(fact)
    def key(fact):
        def metric(name):
            value = fact.get('comparison_duration_s') if name == 'duration_s' and fact.get('uses_total_time') else fact[name]
            return value if value is not None else math.inf
        walking = metric('walking_m') if fact['walking_complete'] else math.inf
        road = fact.get('roadworks')
        risk = (road.get('status') != 'ok', road.get('risk_score', 0)) if road else (False, 0)
        values = {'fewest_transfers': (metric('transfers'), walking, metric('duration_s')),
                  'least_walking': (walking, metric('transfers'), metric('duration_s')),
                  'fastest': (metric('duration_s'), walking, metric('transfers'))}
        if priority in values:
            original = values[priority]
            return (original[0], *risk, *original[1:])
        return (*risk, not fact['checks_complete'] if fact['mode'] == 'transit' else False, walking, metric('transfers'), metric('duration_s'))
    candidates.sort(key=key)
    best = candidates[0] if candidates else None
    result = {'recommended_index': best['index'] if best else None, 'criterion': priority,
              'status': 'ready' if best else 'empty' if not facts else 'unverified' if unverified else 'no_match',
              'options': [describe(f) for f in facts], 'exclusions': exclusions}
    if not facts:
        result['reply'] = t('当前没有可比较的有效方案，请先查询路线；如果已经查过，请重新查询。')
        return result
    lines = []
    if selected_index is not None:
        selected = next((f for f in facts if f['index'] == selected_index), None)
        if selected:
            lines.append(t('当前选择：') + describe(selected) + t('。'))
    if best:
        lines.append(t('按「{p0}」比较，当前方案中建议选择方案 {p1}。', p0=LABELS[priority], p1=best['index'] + 1))
        if best.get('roadworks'):
            from .roadworks import advice_lines
            lines.extend(advice_lines(best['roadworks']))
            if priority in ('balanced','wheelchair') and any(f.get('roadworks',{}).get('risk_score',0) > best['roadworks']['risk_score'] for f in candidates):
                lines.append(t('这条方案附近已报告的道路影响较少；未进行自动绕行验证。'))
        primary = {'fewest_transfers': 'transfers', 'least_walking': 'walking_m', 'fastest': 'comparison_duration_s' if best.get('uses_total_time') else 'duration_s'}.get(priority)
        if primary:
            tied = [f for f in candidates if f[primary] == best[primary]]
            if len(tied) > 1:
                lines.append(t('多个方案的首要指标相同，再结合接驳距离、换乘和用时选择。'))
            else:
                lines.append({'fewest_transfers': t('它的换乘次数最少。'), 'least_walking': t('它的已记录接驳或路程最短。'), 'fastest': t('它的预计总用时最短。') if best.get('uses_total_time') else t('它的预计行程用时最短。')}[priority])
        elif best['mode'] == 'transit':
            others = [f for f in candidates if f['index'] != best['index']]
            if best['walking_complete'] and any(not f['walking_complete'] for f in others):
                lines.append(t('它的接驳距离记录完整；其他部分方案缺少换乘通道距离，暂不能直接比较总距离。'))
            if best['checks_complete'] and any(not f['checks_complete'] for f in others):
                lines.append(t('它涉及的站点已完成故障查询，其他部分方案的站点状态仍待确认。'))
            if best['transfers'] == 0:
                lines.append(t('这条方案无需换乘。'))
            if best['last_mile_m'] is not None:
                lines.append(t('下车后仍需约 {p0:.0f} 米接驳，请结合体力判断。', p0=best['last_mile_m']))
        lines.extend(describe(f) + t('。') for f in facts)
        if len(candidates) == 1:
            lines.append(t('当前只有一个可推荐方案，无法证明它优于其他未查到的路线。'))
        if best['mode'] == 'transit':
            lines.append(t('按免台阶条件查询；') + (t('站点故障查询已完成') if best['checks_complete'] else t('部分站点故障状态待确认')) + t('，入口和站内通道仍待确认。'))
            if not best['walking_complete']:
                lines.append(t('部分换乘通道距离未提供，接驳总距离可能更长。'))
            if best['announcements']:
                lines.append(t('有 {p0} 条站点公告，请查看行程详情。', p0=best['announcements']))
        elif best['mode'] == 'wheelchair':
            lines.append(t('已应用轮椅路线条件；入口及路网连接段待确认。'))
        elif best['mode'] == 'walking':
            lines.append(t('步行方案未应用轮椅通行限制。'))
        else:
            lines.append(t('无障碍车辆需另行预约，上下车点及接驳通行情况待确认。'))
    else:
        lines.append(t('当前数据不足，暂时无法确认哪些路线符合条件。') if unverified else t('当前方案没有满足这些条件的可推荐路线。可以调整条件或重新查询。'))
    if exclusions:
        lines.append(join('；', exclusions) + t('。'))
    result['reply'] = join('\n', lines)
    return result
