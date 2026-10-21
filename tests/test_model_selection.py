import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from london_nav.app import create_app
from london_nav.config import Settings
from london_nav.dialogue import DialogueService


class Answer(BaseModel):
    answer: str


def config(**kwargs):
    return Settings(_env_file=None, deepseek_api_key='private-deepseek',
                    gemini_api_key='private-gemini', gemini_model='gemini-test', **kwargs)


def test_catalog_defaults_to_deepseek_without_exposing_credentials():
    with TestClient(create_app(config())) as client:
        response = client.get('/api/status')
        data = response.json()
        assert data['default_chat_model'] == 'deepseek'
        assert {item['id'] for item in data['chat_models']} == {'deepseek', 'gemini', 'local'}
        assert 'private-' not in response.text


def test_switches_are_per_request_and_keep_draft_and_preferences():
    settings = config()
    with TestClient(create_app(settings)) as client:
        payload = {'message':'出行方式按钮在哪里',
                   'draft':{'origin_query':'Waterloo', 'destination_query':'British Museum'},
                   'preferences':{'max_walking_m':500}}
        for choice in ['gemini', 'local', 'deepseek']:
            response = client.post('/api/chat', json={**payload, 'model_id':choice})
            assert response.status_code == 200
            result = response.json()
            assert result['selected_model'] == choice
            assert result['draft']['destination_query'] == 'British Museum'
            assert result['preferences']['max_walking_m'] == 500
        assert client.get('/api/status').json()['default_chat_model'] == 'deepseek'
        assert client.post('/api/chat', json={**payload, 'model_id':'openai'}).status_code == 400
        assert client.post('/api/chat', json={**payload, 'model_id':'https://evil.example'}).status_code == 422


def test_deepseek_adapter_uses_json_non_thinking_and_validates_response():
    async def run():
        def handler(request):
            assert request.url == 'https://api.deepseek.com/chat/completions'
            assert request.headers['Authorization'] == 'Bearer private-deepseek'
            body = json.loads(request.content)
            assert body['model'] == 'deepseek-flash'
            assert body['thinking'] == {'type':'disabled'}
            assert body['response_format'] == {'type':'json_object'}
            assert 'json' in body['messages'][0]['content'].lower()
            assert json.loads(body['messages'][1]['content'])['message'] == 'hello'
            return httpx.Response(200, json={'choices':[{'finish_reason':'stop', 'message':{'content':'{"answer":"ok"}'}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            answer = await DialogueService(config(), http).structured(Answer, 'Answer briefly', {'message':'hello'})
            assert answer.answer == 'ok'
    asyncio.run(run())


@pytest.mark.parametrize('content,finish', [('', 'stop'), ('{"wrong":true}', 'stop'), ('{"answer":"ok"}', 'length')])
def test_deepseek_rejects_empty_invalid_or_truncated_output(content, finish):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
            'choices':[{'finish_reason':finish, 'message':{'content':content}}]}))) as http:
            with pytest.raises(ValueError):
                await DialogueService(config(), http).structured(Answer, 'Answer', {})
    asyncio.run(run())


def test_selected_gemini_and_deepseek_use_their_own_model_and_key():
    seen = []
    def handler(request):
        seen.append(request.url.host)
        intent = dict(decision=None, assistant_task=None, analysis=None, origin_query=None,
                      destination_query='British Museum', less_crowded=None, recognized=True,
                      travel_mode=None, route_choice=None, clarify_transport=False, help_topic=None)
        if request.url.host == 'generativelanguage.googleapis.com':
            assert '/gemini-test:' in request.url.path
            assert request.headers['x-goog-api-key'] == 'private-gemini'
            return httpx.Response(200, json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(intent)}]}}]})
        assert request.headers['Authorization'] == 'Bearer private-deepseek'
        return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(intent)}}]})
    settings = config()
    service = DialogueService(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with TestClient(create_app(settings, dialogue=service)) as client:
        for choice in ['gemini','deepseek','local']:
            result = client.post('/api/chat', json={'message':'我想去大英博物馆', 'model_id':choice}).json()
            assert result['mode'] == ('local' if choice == 'local' else 'model')
            assert result['selected_model'] == choice
    assert seen == ['generativelanguage.googleapis.com', 'api.deepseek.com']


def test_model_failure_uses_local_fallback_without_calling_another_provider():
    called = []
    def handler(request):
        called.append(request.url.host)
        return httpx.Response(503, json={'error': {'message': 'temporarily unavailable'}})
    settings = config()
    service = DialogueService(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with TestClient(create_app(settings, dialogue=service)) as client:
        result = client.post('/api/chat', json={'message':'我想去大英博物馆', 'model_id':'deepseek'}).json()
        assert result['mode'] == 'local_fallback'
        assert result['selected_model'] == 'deepseek'
        assert result['draft']['destination_query'] == '大英博物馆'
        assert result['warnings']
    assert called == ['api.deepseek.com']
