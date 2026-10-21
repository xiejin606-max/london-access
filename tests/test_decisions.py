import asyncio
from copy import deepcopy

import httpx
import pytest
from london_nav.schemas import RouteRequest, Preferences
from london_nav.journey_analysis import summarize, compare
from london_nav.ors import ProviderError
from test_routes import REQUEST


def route(mode):
    return {'travel_mode': mode, 'duration_s': 600, 'distance_m': 1000,
            'walking_distance_m': 200, 'transfers': 0, 'station_checks_complete': True,
            'applied_constraints': {'step_free_to_vehicle': True}, 'legs': [], 'station_checks': []}


def test_cross_mode_partial_failure_preserves_metadata_and_profile():
    from london_nav.multimodal import compare_modes
    seen=[]
    class Planner:
        async def directions(self, request):
            seen.append(request)
            if request.travel_mode == 'transit':
                raise ProviderError('unavailable', '公交暂不可用', 502)
            return {'routes':[route(request.travel_mode)], 'source':{'name':request.travel_mode},
                    'queried_at':'2026-10-18T12:00:00+00:00','limitations':['mode-specific']}
    result=asyncio.run(compare_modes(Planner(), RouteRequest(**REQUEST)))
    assert len(seen)==3 and all(r.profile.max_incline_pct==6 for r in seen)
    assert len(result['routes'])==2
    assert result['routes'][0]['source']['name']=='wheelchair'
    assert result['routes'][1]['limitations']==['mode-specific']
    assert result['mode_failures'][0]['mode']=='transit'
    assert result['query_scope']=='all'


def test_cross_mode_all_failures_is_not_an_empty_success():
    from london_nav.multimodal import compare_modes
    class Planner:
        async def directions(self, request):
            raise ProviderError('unavailable','暂不可用',502)
    with pytest.raises(ProviderError):
        asyncio.run(compare_modes(Planner(), RouteRequest(**REQUEST)))


def test_fastest_across_modes_includes_wait_and_excludes_taxi_estimate():
    rows=[route('wheelchair'), route('transit'), route('taxi')]
    rows[0].update(duration_s=1500, comparison_duration_s=1500)
    rows[1].update(duration_s=300, comparison_duration_s=1800)
    rows[2]['duration_s']=60
    for r in rows: r['query_scope']='all'
    result=compare(summarize(rows), Preferences(priority='fastest'))
    assert result['recommended_index']==0
    assert any('候车' in x for x in result['exclusions'])


def test_cross_mode_no_known_wait_is_unknown_not_zero():
    rows=[route('transit'),route('taxi')]
    for r in rows: r['query_scope']='all'
    assert compare(summarize(rows),Preferences(priority='fastest'))['recommended_index'] is None


def test_history_is_bounded_and_passed_to_model_as_context_only():
    import json
    from test_dialogue import chat_app, model_response, INTENT
    def model(request):
        data=json.loads(request.content)
        payload=json.loads(data['input'])
        assert payload['history']==[{'role':'user','content':'刚才说过想少换乘'}]
        return httpx.Response(200,json=model_response(INTENT))
    with chat_app(model,configured=True) as client:
        assert client.post('/api/chat',json={'message':'帮我看看去那个地方的方式','history':[{'role':'user','content':'刚才说过想少换乘'}]}).status_code==200
        assert client.post('/api/chat',json={'message':'你好','history':[{'role':'user','content':'x'}]*9}).status_code==422


def test_model_decision_uses_validated_evidence_and_keeps_hard_limits():
    from london_nav.decision_support import Decision, render_decision, evidence_catalog
    from london_nav.dialogue import ChatRequest
    facts=summarize([route('transit'), {**route('transit'),'walking_distance_m':800}])
    context={'routes':facts}
    request=ChatRequest(message='我累了，帮我综合分析', preferences={'max_walking_m':500})
    catalog=evidence_catalog(context)
    decision=Decision(needs=['effort'],priority='least_walking',evidence_ids=[catalog[0]['id']],question=None)
    result=render_decision(request,context,decision)
    assert result['analysis']['recommended_index']==0
    assert result['preferences']['max_walking_m']==500
    assert result['route_index'] is None
    assert '200' in result['reply'] and '体力' in result['reply']
    with pytest.raises(ValueError):
        render_decision(request,context,decision.model_copy(update={'evidence_ids':['made-up']}))


def test_ambiguous_tradeoff_asks_instead_of_switching_route():
    from london_nav.decision_support import Decision, render_decision
    from london_nav.dialogue import ChatRequest
    result=render_decision(ChatRequest(message='我累但也不想换来换去', draft={'origin_query':'Waterloo','destination_query':'British Museum'}),None,
        Decision(needs=['effort','fewer_changes'],priority=None,evidence_ids=[],question='effort_or_changes'))
    assert result['action']=='decision' and result['route_index'] is None
    assert len(result['followups'])==2
    assert '更在意' in result['reply']


def test_comparison_command_does_not_silently_switch_to_taxi():
    from test_dialogue import chat_app
    with chat_app() as client:
        r=client.post('/api/chat',json={'message':'帮我比较公交和打车','draft':{'origin_query':'A','destination_query':'B'}}).json()
        assert r['action']=='compare_modes'
        assert r['draft']['travel_mode']=='wheelchair'
        r=client.post('/api/chat',json={'message':'不要比较公交和打车'}).json()
        assert r['action']!='compare_modes'


def test_decision_model_failure_retains_usable_factual_answer():
    from test_dialogue import chat_app
    with chat_app(lambda r:httpx.Response(429),configured=True) as client:
        r=client.post('/api/chat',json={'message':'我今天累了，帮我综合分析'}).json()
        assert r['action']=='decision'
        assert r['mode']=='local_fallback'
        assert '确认' in r['reply']


def test_model_decision_schema_receives_history_and_rejects_fabricated_evidence():
    import json
    from london_nav.dialogue import ChatRequest, DialogueService
    from london_nav.config import Settings
    from test_dialogue import model_response
    def upstream(req):
        payload=json.loads(json.loads(req.content)['input'])
        assert payload['history'][0]['content']=='少走还是少换乘？'
        assert payload['evidence'][0]['text'].startswith('方案 1')
        assert 'geometry' not in str(payload)
        return httpx.Response(200,json=model_response({'needs':['effort'],'priority':'least_walking','evidence_ids':['0:summary','0:access'],'question':None}))
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            service=DialogueService(Settings(_env_file=None,openai_api_key='test',llm_model='test'),client)
            req=ChatRequest(message='前者',history=[{'role':'assistant','content':'少走还是少换乘？'}])
            result=await service.respond(req,{'routes':summarize([route('transit')])})
            assert result['mode']=='model' and result['analysis']['criterion']=='least_walking'
            assert result['route_index'] is None
    asyncio.run(run())


def test_combined_comparison_respects_new_limits_and_refresh_negation_scope():
    from test_dialogue import chat_app
    with chat_app() as client:
        result=client.post('/api/chat',json={'message':'不要换乘，比较公交和打车'}).json()
        assert result['action']=='compare_modes'
        assert result['preferences']['max_transfers']==0
        result=client.post('/api/chat',json={'message':'我今天累了，接驳最多500米，帮我综合分析'}).json()
        assert result['preferences']['max_walking_m']==500


def test_actual_compare_endpoint_has_context_and_partial_provider_failure():
    from test_routes import application
    with application() as client:
        result=client.post('/api/routes/compare',json=REQUEST)
        assert result.status_code==200
        data=result.json()
        assert data['context_id'] and data['context_expires_at']
        assert len(data['routes'])==2
        answer=client.post('/api/chat',json={'message':'帮我综合分析当前方案','route_context_id':data['context_id']}).json()
        assert answer['action']=='decision'


@pytest.mark.parametrize('message,field,value',[
    ('我很累，改坐公交','travel_mode','transit'),
    ('我很累，我在Waterloo Station','origin_query','Waterloo Station'),
    ('我很累，想去British Museum','destination_query','British Museum'),
])
def test_decision_assistance_never_swallows_navigation_changes(message,field,value):
    from test_dialogue import chat_app
    with chat_app() as client:
        result=client.post('/api/chat',json={'message':message}).json()
        assert result['action']!='decision'
        assert result['draft'][field]==value


def test_unfamiliar_wording_can_enter_decision_flow_through_model_intent():
    from test_dialogue import chat_app, model_response, INTENT
    def upstream(req):
        return httpx.Response(200,json=model_response({**INTENT,'origin_query':None,'destination_query':None,
            'decision':{'needs':['effort','fewer_changes'],'priority':None,'evidence_ids':[],'question':'effort_or_changes'}}))
    with chat_app(upstream,configured=True) as client:
        result=client.post('/api/chat',json={'message':'路上别让我太辛苦，也别频繁倒车，你看怎么办', 'draft':{'origin_query':'Waterloo','destination_query':'British Museum'}}).json()
        assert result['action']=='decision' and result['mode']=='model'
        assert result['followups']


def test_consultation_respects_question_only_limit_without_persisting_it():
    from london_nav.dialogue import ChatRequest,DialogueService
    from london_nav.config import Settings
    from test_dialogue import model_response
    def upstream(req):
        return httpx.Response(200,json=model_response({'needs':['effort'],'priority':'fastest','evidence_ids':[],'question':None}))
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            service=DialogueService(Settings(_env_file=None,openai_api_key='test',llm_model='test'),client)
            facts=summarize([{**route('transit'),'duration_s':900},{**route('transit'),'duration_s':300,'walking_distance_m':800}])
            result=await service.respond(ChatRequest(message='我比较累，哪个方案接驳不超过500米？'),{'routes':facts})
            assert result['analysis']['recommended_index']==0
            assert result['preferences']['max_walking_m'] is None
    asyncio.run(run())


def test_endpoint_followup_is_distinct_from_explicit_mode_request():
    from test_dialogue import chat_app
    with chat_app() as client:
        assert client.post('/api/chat',json={'message':'我在Waterloo Station'}).json()['mode_requested'] is False
        assert client.post('/api/chat',json={'message':'改坐公交'}).json()['mode_requested'] is True


@pytest.mark.parametrize('message',['比较出行方式按钮在哪里','综合分析按钮在哪里','怎么使用跨方式比较'])
def test_new_action_help_does_not_execute_the_action(message):
    from test_dialogue import chat_app
    with chat_app() as client:
        result=client.post('/api/chat',json={'message':message}).json()
        assert result['action']=='help' and result['help_topic']=='decision'
        assert '输入框' in result['reply']
