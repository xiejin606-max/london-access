"""Language selection affects presentation while navigation evidence stays intact."""
import re

import httpx
import pytest
from test_dialogue import chat_app, INTENT, model_response
from test_routes import application, REQUEST


def english(text):
    assert not re.search(r'[\u4e00-\u9fff]', text), text


def test_language_is_request_scoped_and_places_are_preserved():
    with chat_app() as client:
        response = client.post('/api/chat', headers={'X-Language': 'en'}, json={'message': 'from Waterloo to British Museum'})
        assert response.headers.get('Content-Language') == 'en'
        data = response.json()
        english(data['reply'] + ''.join(data['warnings']))
        assert data['draft']['origin_query'] == 'Waterloo'
        assert data['draft']['destination_query'] == 'British Museum'
        chinese = client.post('/api/chat', json={'message': 'from Waterloo to British Museum'})
        assert chinese.headers.get('Content-Language') == 'zh-CN'
        assert '行程草稿' in chinese.json()['reply']
        preserved = client.post('/api/chat', headers={'X-Language':'en'}, json={'message':'我想去大英博物馆'}).json()
        assert '大英博物馆' in preserved['reply']
        english(preserved['reply'].replace('大英博物馆', ''))


@pytest.mark.parametrize('message,action,field,value', [
    ('select the second route', 'select_route', 'route_index', 1),
    ('switch to wheelchair', 'update', 'travel_mode', 'wheelchair'),
    ('prefer less walking', 'advice', 'priority', 'least_walking'),
    ('walking at most 500 m', 'advice', 'max_walking_m', 500),
])
def test_english_controls_change_the_same_canonical_fields(message, action, field, value):
    with chat_app() as client:
        data = client.post('/api/chat', headers={'X-Language':'en'}, json={'message':message, 'route_count':3,
            'draft':{'origin_query':'Waterloo', 'destination_query':'British Museum', 'travel_mode':'transit'}}).json()
        assert data['action'] == action
        assert data.get(field, data['draft'].get(field, data.get('preferences', {}).get(field))) == value
        english(data['reply'] + ''.join(data['warnings']))


@pytest.mark.parametrize('configured,upstream', [(False,None), (True,httpx.Response(503)), (True,httpx.Response(200,json=model_response(INTENT)))])
def test_local_model_and_fallback_replies_follow_language(configured, upstream):
    with chat_app(lambda r: upstream, configured=configured) as client:
        data = client.post('/api/chat', headers={'X-Language':'en'}, json={'message':'from Waterloo to British Museum, less crowded'}).json()
        english(data['reply'] + ''.join(data['warnings']))
        assert data['crowding_verified'] is False


def test_validation_and_provider_errors_are_localized_without_changing_codes():
    with application(key='') as client:
        invalid = client.post('/api/chat', headers={'X-Language':'en'}, json={'message':''})
        assert invalid.status_code == 422
        english(invalid.json()['error']['message'])
        missing = client.post('/api/routes', headers={'X-Language':'en'}, json=REQUEST)
        assert missing.status_code == 503
        assert missing.json()['error']['code'] == 'missing_key'
        english(missing.json()['error']['message'])


@pytest.mark.parametrize('mode',['wheelchair', 'walking', 'taxi'])
def test_route_evidence_and_decision_survive_language_switch(mode):
    with application() as client:
        response = client.post('/api/routes', headers={'X-Language':'en'}, json={**REQUEST,'travel_mode':mode})
        assert response.status_code == 200
        data=response.json()
        english(''.join(data['limitations']) + data['analysis']['reply'])
        for leg in data['routes'][0].get('legs',[]):
            english(leg.get('title','') + leg.get('detail',''))
        assert data['routes'][0]['distance_m'] == 1560.4
        assert data['routes'][0]['geometry']['coordinates'][0] == [-0.1281, 51.508]
        answer=client.post('/api/chat',headers={'X-Language':'en'},json={'message':'help me weigh the options','route_context_id':data['context_id']}).json()
        assert answer['action']=='decision'
        english(answer['reply'] + ''.join(answer.get('followups',[])))
        chinese=client.post('/api/chat',json={'message':'为什么推荐这条路线','route_context_id':data['context_id']}).json()
        assert '方案' in chinese['reply']


def test_status_model_labels_and_unknown_language_fallback():
    with chat_app() as client:
        en = client.get('/api/status', headers={'X-Language':'en'})
        english(''.join(model['label'] for model in en.json()['chat_models']))
        unsupported = client.get('/api/status', headers={'X-Language':'fr'})
        assert unsupported.headers['Content-Language'] == 'zh-CN'


def test_transit_titles_provider_notices_and_itinerary_language_switch():
    from fastapi.testclient import TestClient
    from london_nav.app import create_app
    from london_nav.config import Settings
    from london_nav.ors import OrsGateway
    from london_nav.transport import TransportPlanner
    from test_transport import transport_handler
    announcement = 'Station notice: 请使用东侧入口.'
    def handler(request):
        if request.url.path.endswith('/Disruption'):
            return httpx.Response(200, json=[{'description':announcement}])
        return transport_handler(request)
    settings = Settings(_env_file=None, ors_api_key='test', tfl_app_key='test')
    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ors = OrsGateway(settings, upstream)
    with TestClient(create_app(settings, gateway=ors, transport=TransportPlanner(settings, upstream, ors))) as client:
        data = client.post('/api/routes', headers={'X-Language':'en'}, json={**REQUEST,'travel_mode':'transit'}).json()
        english(data['analysis']['reply'] + ''.join(data['limitations']))
        for leg in data['routes'][0]['legs']:
            english(leg['title'])
            assert leg['title'] in data['translations'].values()
        assert announcement in data['routes'][0]['station_checks'][0]['disruptions']
        english(''.join(data['routes'][0]['station_checks'][0]['facilities']))
        reply=client.post('/api/chat', headers={'X-Language':'en'}, json={'message':'option 1 itinerary', 'selected_index':0, 'route_context_id':data['context_id']}).json()
        assert reply['action']=='information'
        english(reply['reply'].replace(announcement,''))
        zh=client.post('/api/chat', json={'message':'第一个方案怎么走','route_context_id':data['context_id']}).json()
        assert '沿接驳路线前往' in zh['reply']


def test_decision_explains_exclusions_in_english():
    with application() as client:
        data=client.post('/api/routes',json=REQUEST).json()
        result=client.post('/api/chat',headers={'X-Language':'en'},json={'message':'help me weigh the options',
            'preferences':{'max_walking_m':10},'route_context_id':data['context_id']})
        assert result.status_code==200
        english(result.json()['reply'])
        assert result.json()['analysis']['recommended_index'] is None


@pytest.mark.parametrize('message,action', [('Compare travel modes','compare_modes'),('Reset preferences','advice'),('How do I switch to wheelchair?','help'),("Don't switch to wheelchair",'update')])
def test_english_commands_respect_help_and_negation(message,action):
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={'message':message,
            'draft':{'origin_query':'Waterloo','destination_query':'British Museum','travel_mode':'transit'}}).json()
        assert data['action']==action
        if action=='help' or message.startswith("Don't"):
            assert data['draft']['travel_mode']=='transit'
        english(data['reply'])


@pytest.mark.parametrize('message,action,field,value', [
    ('no transfers', 'advice', 'max_transfers', 0),
    ('at most 2 transfers', 'advice', 'max_transfers', 2),
    ('remove walking limit', 'advice', 'max_walking_m', None),
    ('what are my preferences?', 'information', 'max_walking_m', 500),
    ('is there live crowd data?', 'information', 'max_walking_m', 500),
    ('compare bus and taxi', 'compare_modes', 'max_walking_m', 500),
])
def test_english_preference_and_information_tools(message, action, field, value):
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={'message':message,
            'preferences':{'max_walking_m':500}}).json()
        assert data['action']==action
        assert data['preferences'][field]==value
        english(data['reply'])


def test_english_explicit_itinerary_number_overrides_selection():
    from london_nav.assistant_actions import parse_assistant_task
    task=parse_assistant_task('option 2 itinerary')
    assert task.kind=='itinerary'
    assert task.route_number==2


@pytest.mark.parametrize('message,criterion,priority', [
    ('Which option is best for a wheelchair?', 'wheelchair', 'balanced'),
    ('Prefer fewer transfers', 'fewest_transfers', 'fewest_transfers'),
    ('Why do you recommend this route?', 'balanced', 'balanced'),
])
def test_frontend_english_quick_prompts_use_current_route_evidence(message, criterion, priority):
    with application() as client:
        routes=client.post('/api/routes',json=REQUEST).json()
        data=client.post('/api/chat',headers={'X-Language':'en'},json={
            'message':message,'route_context_id':routes['context_id']}).json()
        assert data['action']=='advice'
        assert data['analysis']['criterion']==criterion
        assert data['analysis']['recommended_index']==0
        assert data['preferences']['priority']==priority
        assert data['route_index'] is None
        english(data['reply'])


def test_initial_html_language_header_matches_chinese_document():
    with chat_app() as client:
        response=client.get('/', headers={'X-Language':'en'})
        assert response.headers['Content-Language']=='zh-CN'
        assert '<html lang="zh-CN">' in response.text


def test_welcome_distance_example_updates_limit_without_changing_destination():
    draft={'origin_query':'Waterloo','destination_query':'British Museum','travel_mode':'transit'}
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={
            'message':'Limit connecting distance to 500 metres.','draft':draft}).json()
        assert data['preferences']['max_walking_m']==500
        assert data['draft']=={**draft,'less_crowded':False}
        assert data['action']=='advice'


@pytest.mark.parametrize('message', ["Don't reset preferences", 'Do not reset preferences',
    "Don't compare travel modes", 'Do not compare travel modes'])
def test_negated_english_reset_or_comparison_keeps_limits_and_journey(message):
    draft={'origin_query':'Waterloo','destination_query':'British Museum','travel_mode':'transit'}
    preferences={'priority':'fewest_transfers','max_walking_m':500,'max_transfers':1,'avoid_steps':True}
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={
            'message':message,'draft':draft,'preferences':preferences}).json()
        assert data['preferences']==preferences
        assert data['draft']=={**draft,'less_crowded':False}
        assert data['action']!='compare_modes'


@pytest.mark.parametrize('punctuation',['.', '!'])
def test_punctuated_wheelchair_command_changes_mode_not_destination(punctuation):
    draft={'origin_query':'Waterloo','destination_query':'British Museum','travel_mode':'transit'}
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={
            'message':'switch to wheelchair'+punctuation,'draft':draft}).json()
        assert data['draft']=={**draft,'travel_mode':'wheelchair','less_crowded':False}
        assert data['action']=='update'


def test_negated_distance_example_does_not_apply_limit_or_change_places():
    draft={'origin_query':'Waterloo','destination_query':'British Museum','travel_mode':'transit'}
    with chat_app() as client:
        data=client.post('/api/chat',headers={'X-Language':'en'},json={
            'message':"Don't limit connecting distance to 500 metres.",'draft':draft,
            'preferences':{'max_walking_m':800}}).json()
        assert data['preferences']['max_walking_m']==800
        assert data['draft']=={**draft,'less_crowded':False}
