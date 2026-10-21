"""Dialogue boundaries: interpretation cannot invent routes or crowd evidence."""
import json
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient


@contextmanager
def chat_app(handler=None, configured=False):
    from london_nav.app import create_app
    from london_nav.config import Settings
    from london_nav.dialogue import DialogueService
    settings = Settings(_env_file=None, ors_api_key="", openai_api_key="private-model-key" if configured else "", llm_model="test-model" if configured else "")
    def forbidden(request):
        pytest.fail("Local sentence parsing must not make external requests")
    service = DialogueService(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler or forbidden)))
    with TestClient(create_app(settings, dialogue=service)) as client:
        yield client


@pytest.mark.parametrize("message,origin,destination", [
    ("我想从特拉法加广场到大英博物馆，帮我找无障碍道路", "特拉法加广场", "大英博物馆"),
    ("从 King's Cross 到 British Museum 帮我找一条不那么拥挤的道路", "King's Cross", "British Museum"),
    ("我在滑铁卢车站，想去伦敦眼", "滑铁卢车站", "伦敦眼"),
    ("from King's Cross to British Museum, wheelchair accessible please", "King's Cross", "British Museum"),
])
def test_extracts_explicit_endpoints_without_model(message, origin, destination):
    with chat_app() as app:
        response = app.post('/api/chat', json={'message':message})
        assert response.status_code == 200
        data = response.json()
        assert data['draft']['origin_query'] == origin
        assert data['draft']['destination_query'] == destination
        assert data['mode'] == 'local'
        assert 'routes' not in data and 'geometry' not in data
        assert data['requires_confirmation'] is True


def test_destination_only_then_origin_followup_retains_destination():
    with chat_app() as app:
        first = app.post('/api/chat', json={'message':'我想去大英博物馆'}).json()
        assert first['draft']['origin_query'] is None
        assert first['draft']['destination_query'] == '大英博物馆'
        assert '从哪里出发' in first['reply']
        second = app.post('/api/chat', json={'message':'我在特拉法加广场','draft':first['draft']}).json()
        assert second['draft']['origin_query'] == '特拉法加广场'
        assert second['draft']['destination_query'] == '大英博物馆'


def test_bare_place_answers_missing_origin():
    with chat_app() as app:
        data = app.post('/api/chat', json={'message':"King's Cross",'draft':{'destination_query':'British Museum'}}).json()
        assert data['draft']['origin_query'] == "King's Cross"


def test_crowding_is_recorded_but_never_claimed_verified():
    with chat_app() as app:
        first = app.post('/api/chat', json={'message':'帮我找一条不那么拥挤的无障碍道路'}).json()
        assert first['draft']['less_crowded'] is True
        assert first['draft']['origin_query'] is None
        assert first['draft']['destination_query'] is None
        assert first['crowding_verified'] is False
        assert any('人流' in warning and '无法' in warning for warning in first['warnings'])
        followup = app.post('/api/chat', json={'message':'我想去大英博物馆','draft':first['draft']}).json()
        assert followup['draft']['less_crowded'] is True


def test_cancel_crowding_preference():
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':'不用考虑拥挤了','draft':{'less_crowded':True}}).json()
        assert data['draft']['less_crowded'] is False


def test_generic_accessibility_does_not_invent_numeric_restrictions():
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':'帮我找无障碍道路，坡度小一点'}).json()
        assert data['draft']['origin_query'] is None
        assert data['draft']['destination_query'] is None
        assert '坡度' in ' '.join(data['warnings'])
        assert 'profile' not in data


def test_unknown_question_is_not_a_place():
    with chat_app() as app:
        data = app.post('/api/chat', json={'message':'现在天气好吗','draft':{'destination_query':'British Museum'}}).json()
        assert data['draft']['origin_query'] is None
        assert '句式' in data['reply']


@pytest.mark.parametrize('message',['', ' '*10, 'a'*1001])
def test_invalid_messages_do_not_call_provider(message):
    with chat_app() as app:
        assert app.post('/api/chat',json={'message':message}).status_code == 422


def model_response(intent):
    return {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(intent)}]}]}


INTENT = {'decision':None, 'assistant_task':None, 'analysis':None, 'origin_query':'Trafalgar Square','destination_query':'British Museum','less_crowded':True,'recognized':True,'travel_mode':None,'route_choice':None,'clarify_transport':False,'help_topic':None}


def test_model_extracts_only_validated_intent_and_does_not_provide_route():
    def model(request):
        assert str(request.url) == 'https://api.openai.com/v1/responses'
        assert request.headers['Authorization'] == 'Bearer private-model-key'
        body = json.loads(request.content)
        assert body['store'] is False
        assert body['text']['format']['strict'] is True
        assert body['model'] == 'test-model'
        return httpx.Response(200,json=model_response(INTENT))
    with chat_app(model,configured=True) as app:
        response = app.post('/api/chat',json={'message':'从特拉法加广场去大英博物馆，尽量人少'})
        data = response.json()
        assert data['mode'] == 'model'
        assert data['draft']['less_crowded'] is True
        assert data['crowding_verified'] is False
        assert 'private-model-key' not in response.text
        assert 'routes' not in data
        assert app.get('/api/status').json()['chat_mode'] == 'model'


@pytest.mark.parametrize('upstream', [
    httpx.Response(401,text='private-model-key'),
    httpx.Response(429,text='private-model-key'),
    httpx.Response(200,json=model_response({**INTENT,'distance_m':4,'verified':True})),
    httpx.Response(200,json={'status':'incomplete','output':[]}),
])
def test_model_failure_falls_back_without_leaking_or_losing_form(upstream):
    with chat_app(lambda r:upstream,configured=True) as app:
        response = app.post('/api/chat',json={'message':'我想去大英博物馆'})
        assert response.status_code == 200
        data = response.json()
        assert data['mode'] == 'local_fallback'
        assert data['draft']['destination_query'] == '大英博物馆'
        assert 'private-model-key' not in response.text
        assert any('模型' in warning for warning in data['warnings'])
        assert app.get('/').status_code == 200


def test_local_status_is_honest_about_model_availability():
    with chat_app() as app:
        data = app.get('/api/status').json()
        assert data['chat_available'] is True
        assert data['chat_mode'] == 'local'


@pytest.mark.parametrize('value', ['', '   '])
def test_blank_model_place_falls_back_to_explicit_local_request(value):
    upstream = model_response({**INTENT, 'origin_query': value})
    with chat_app(lambda r:httpx.Response(200,json=upstream),configured=True) as app:
        response = app.post('/api/chat',json={'message':'我想去大英博物馆'})
        assert response.status_code == 200
        assert response.json()['mode'] == 'local_fallback'
        assert response.json()['draft']['origin_query'] is None


def test_model_timeout_falls_back_and_keeps_existing_destination():
    def timeout(request):
        raise httpx.ReadTimeout('private-model-key')
    with chat_app(timeout,configured=True) as app:
        response = app.post('/api/chat',json={'message':'我在特拉法加广场','draft':{'destination_query':'British Museum'}})
        assert response.status_code == 200
        assert response.json()['draft']['origin_query'] == '特拉法加广场'
        assert response.json()['draft']['destination_query'] == 'British Museum'
        assert 'private-model-key' not in response.text


@pytest.mark.parametrize('message', [
    'from Trafalgar Square to British Museum wheelchair',
    'from Trafalgar Square to British Museum less crowded',
    '从特拉法加广场到British Museum人少一点',
    '从特拉法加广场到British Museum的无障碍道路',
])
def test_preference_suffix_is_not_part_of_destination(message):
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':message,'draft':{'destination_query':'London Eye'}}).json()
        assert data['draft']['destination_query'] == 'British Museum'


@pytest.mark.parametrize('message', ['我想去那里，人少一点', '从特拉法加广场到哪里都行，找无障碍道路'])
def test_unresolved_new_endpoint_never_reconfirms_old_destination(message):
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':message,'draft':{'origin_query':'Waterloo','destination_query':'London Eye'}}).json()
        assert data['recognized'] is False
        assert '请确认下方具体地点' not in data['reply']


def test_negated_destination_does_not_override_explicit_correction():
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':'我不想去大英博物馆，改去伦敦眼','draft':{'origin_query':'Waterloo'}}).json()
        assert data['draft']['destination_query'] == '伦敦眼'


def test_negated_destination_alone_is_not_used():
    with chat_app() as app:
        data = app.post('/api/chat',json={'message':'我不想去大英博物馆','draft':{'origin_query':'Waterloo'}}).json()
        assert data['draft']['destination_query'] is None
        assert data['recognized'] is False


@contextmanager
def gemini_app(handler):
    from london_nav.app import create_app
    from london_nav.config import Settings
    from london_nav.dialogue import DialogueService
    settings = Settings(_env_file=None, llm_provider='gemini', gemini_api_key='private-google-key', llm_model='gemini-2.5-flash-lite', tfl_app_key='private-tfl-key')
    service = DialogueService(settings,httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with TestClient(create_app(settings,dialogue=service)) as app:
        yield app


def test_gemini_structured_intent_uses_its_own_fixed_origin_and_key():
    def model(request):
        assert str(request.url) == 'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent'
        assert request.headers['x-goog-api-key'] == 'private-google-key'
        assert 'Authorization' not in request.headers
        body=json.loads(request.content)
        assert body['generationConfig']['responseMimeType'] == 'application/json'
        assert body['generationConfig']['responseJsonSchema']['additionalProperties'] is False
        return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(INTENT)}]}}]})
    with gemini_app(model) as app:
        response=app.post('/api/chat',json={'message':'从特拉法加广场去大英博物馆，尽量人少'})
        assert response.json()['mode']=='model'
        assert response.json()['provider']=='gemini'
        assert response.json()['crowding_verified'] is False
        status=app.get('/api/status')
        assert status.json()['tfl_configured'] is True
        assert status.json()['chat_provider']=='gemini'
        assert 'private-google-key' not in response.text+status.text
        assert 'private-tfl-key' not in response.text+status.text


@pytest.mark.parametrize('upstream',[
    httpx.Response(429,json={'error':{'message':'private-google-key'}}),
    httpx.Response(200,json={'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'{}'}]}}]}),
    httpx.Response(200,json={'promptFeedback':{'blockReason':'SAFETY'}}),
])
def test_gemini_quota_or_incomplete_result_falls_back(upstream):
    with gemini_app(lambda r:upstream) as app:
        response=app.post('/api/chat',json={'message':'我想去大英博物馆'})
        assert response.status_code==200
        assert response.json()['mode']=='local_fallback'
        assert response.json()['draft']['destination_query']=='大英博物馆'
        assert 'private-google-key' not in response.text
