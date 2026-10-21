import asyncio
import json
import httpx

from london_nav.config import Settings
from london_nav.dialogue import ChatRequest, DialogueService
from london_nav.decision_support import Decision, render_decision
from london_nav.journey_analysis import summarize
from test_decisions import route
from test_dialogue import chat_app, model_response


def decision(**kwargs):
    return Decision(**{'needs':['effort'], 'priority':'least_walking', 'evidence_ids':[], 'question':None, **kwargs})


def ready_request(**kwargs):
    return ChatRequest(**{'message':'帮我分析', 'draft':{'origin_query':'Waterloo','destination_query':'British Museum'}, **kwargs})


def test_natural_comparison_uses_model_with_current_facts_and_selected_route():
    called=[]
    def handler(req):
        data=json.loads(req.content);payload=json.loads(data['input']);called.append(payload)
        schema=data['text']['format']['schema']
        assert set(schema['required']) == set(schema['properties'])
        assert 'default' not in schema['properties']['distance_limit']
        return httpx.Response(200,json=model_response(decision(needs=['fewer_changes'],priority='fewest_transfers').model_dump()))
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service=DialogueService(Settings(_env_file=None,openai_api_key='test',llm_model='test'),client)
            result=await service.respond(ready_request(message='哪个方案换乘少？',selected_index=1),{'routes':summarize([route('transit'),route('transit')])})
            assert result['mode']=='model'
            assert result['route_index'] is None
    asyncio.run(run())
    assert len(called)==1
    assert called[0]['selected_index']==1
    assert called[0]['evidence']


def test_missing_endpoints_are_asked_before_optional_preferences():
    result=render_decision(ChatRequest(message='今天很累，帮我想个省力的走法'),None,decision(question='maximum_distance'))
    assert '从哪里' in result['reply'] and '去哪里' in result['reply']
    assert '上限是多少' not in result['reply']
    assert result['coach_state']['pending_question']=='endpoints'


def test_only_missing_destination_is_asked():
    req=ChatRequest(message='帮我分析',draft={'origin_query':'Waterloo'})
    result=render_decision(req,None,decision(question='choose_mode'))
    assert '去哪里' in result['reply']
    assert result['coach_state']['pending_question']=='destination'


def test_known_limit_is_not_asked_again():
    request=ready_request(preferences={'max_walking_m':500})
    result=render_decision(request,{'routes':summarize([route('transit')])},decision(question='maximum_distance'))
    assert '上限是多少' not in result['reply']
    assert result['preferences']['max_walking_m']==500


def test_distance_declined_is_remembered_without_erasing_existing_hard_limit():
    request=ready_request(message='先不设距离上限',preferences={'max_walking_m':500})
    result=render_decision(request,{'routes':summarize([route('transit')])},decision(question='maximum_distance'))
    assert result['coach_state']['distance_declined'] is True
    assert result['preferences']['max_walking_m']==500
    followup=ready_request(message='继续分析',coach_state=result['coach_state'])
    again=render_decision(followup,{'routes':summarize([route('transit')])},decision(question='maximum_distance'))
    assert '上限是多少' not in again['reply']


def test_tradeoffs_use_measured_differences_and_do_not_select_automatically():
    facts=summarize([{**route('transit'),'walking_distance_m':200,'duration_s':1200,'transfers':1},
                     {**route('transit'),'walking_distance_m':800,'duration_s':600,'transfers':0}])
    result=render_decision(ready_request(),{'routes':facts},decision())
    assert '少 600 米' in result['reply']
    assert '多 1 次换乘' in result['reply']
    assert '多 10 分钟' in result['reply']
    assert result['route_index'] is None


def test_incomplete_distance_is_a_data_gap_not_a_claim_of_unsuitable_route():
    facts=summarize([route('transit')]);facts[0]['walking_complete']=False
    result=render_decision(ready_request(),{'routes':facts},decision(question='maximum_distance'))
    assert '数据不足' in result['reply']
    assert '没有满足这些条件' not in result['reply']
    assert '上限是多少' not in result['reply']
    assert result['followups']


def test_explicit_choice_stays_deterministic_even_with_model_configured():
    with chat_app(configured=True) as client:
        r=client.post('/api/chat',json={'message':'选择方案2','route_count':3}).json()
        assert r['action']=='select_route' and r['route_index']==1


def test_local_actions_preserve_coach_memory_and_reset_clears_it():
    with chat_app() as client:
        state={'needs':['effort'],'priority':'least_walking','pending_question':None,'distance_declined':True}
        r=client.post('/api/chat',json={'message':'切换公交','coach_state':state}).json()
        assert r['coach_state']['needs']==['effort']
        r=client.post('/api/chat',json={'message':'重置偏好','coach_state':state}).json()
        assert r['coach_state']['needs']==[]
        assert r['coach_state']['distance_declined'] is False


def test_personal_needs_are_not_mistaken_for_ui_help():
    from test_dialogue import INTENT
    from london_nav.dialogue import parse_controls
    message='我今天推轮椅比较吃力，也不想反复上下车，你先帮我想想怎么安排。'
    assert parse_controls(message)['pure'] is False
    def handler(req):
        return httpx.Response(200,json=model_response({**INTENT,'origin_query':None,'destination_query':None,
            'decision':decision(needs=['effort','fewer_changes'],priority=None,question='effort_or_changes').model_dump()}))
    with chat_app(handler,configured=True) as client:
        answer=client.post('/api/chat',json={'message':message}).json()
        assert answer['action']=='decision' and answer['mode']=='model'
        assert '从哪里' in answer['reply']
        assert answer['coach_state']['needs']==['effort','fewer_changes']


def test_transport_advice_does_not_become_a_fixed_mode_command():
    from london_nav.dialogue import parse_controls
    controls=parse_controls('如果坐公交会不会比打车更费劲？')
    assert controls['pure'] is False
    assert controls['mode'] is None


def test_comparison_distinguishes_missing_data_from_confirmed_limit_failure():
    from london_nav.journey_analysis import compare
    from london_nav.schemas import Preferences
    facts=summarize([route('transit')]);facts[0]['walking_complete']=False
    assert compare(facts,Preferences(max_walking_m=100))['status']=='unverified'
    facts[0]['walking_complete']=True;facts[0]['walking_m']=500
    assert compare(facts,Preferences(max_walking_m=100))['status']=='no_match'
    facts[0]['transfers']=None
    unknown=compare(facts,Preferences(max_transfers=0))
    assert unknown['status']=='unverified'
    assert '未知' in unknown['reply']


def test_transit_ranking_includes_departure_wait_and_excludes_unknown_wait():
    from london_nav.journey_analysis import compare
    from london_nav.schemas import Preferences
    facts=summarize([{**route('transit'),'duration_s':1200,'comparison_duration_s':4000,'time_basis':'含出发前等待的估算'},
                     {**route('transit'),'duration_s':1600,'comparison_duration_s':2000,'time_basis':'含出发前等待的估算'}])
    answer=compare(facts,Preferences(priority='fastest'))
    assert answer['recommended_index']==1
    assert '总用时' in answer['reply']
    facts[1]['comparison_duration_s']=None
    assert compare(facts,Preferences(priority='fastest'))['recommended_index']==0
    facts[0]['comparison_duration_s']=None
    assert compare(facts,Preferences(priority='fastest'))['status']=='unverified'


def test_unresolved_tradeoff_uses_current_options_before_asking():
    facts=summarize([{**route('transit'),'walking_distance_m':200,'duration_s':1200,'transfers':1},
                     {**route('transit'),'walking_distance_m':800,'duration_s':600,'transfers':0}])
    result=render_decision(ready_request(),{'routes':facts},decision(needs=['effort','fewer_changes'],priority=None,question='effort_or_changes'))
    assert '少 600 米' in result['reply'] and '多 1 次换乘' in result['reply']
    assert '更在意' in result['reply']
    assert result['analysis'] is None and result['route_index'] is None


def test_model_can_defer_and_reopen_limit_question_without_fixed_wording():
    context={'routes':summarize([route('transit')])}
    request=ready_request(message='这部分先放一边')
    deferred=render_decision(request,context,decision(question='maximum_distance',distance_limit='defer'))
    assert deferred['coach_state']['distance_declined'] is True
    assert '上限是多少' not in deferred['reply']
    reopened=render_decision(ready_request(message='我们再谈谈这个',coach_state=deferred['coach_state']),context,
                             decision(question='maximum_distance',distance_limit='reopen'))
    assert reopened['coach_state']['distance_declined'] is False
    assert '上限是多少' in reopened['reply']
