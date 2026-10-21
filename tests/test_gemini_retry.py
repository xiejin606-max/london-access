"""Retries must recover transient failures without hiding permanent failures or hanging."""
import asyncio
import json
import time

import httpx
import pytest

from london_nav import dialogue
from london_nav.config import Settings
from london_nav.dialogue import ChatRequest, DialogueService
from test_dialogue import INTENT, gemini_app


def success():
    return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(INTENT)}]}}]})


@pytest.fixture
def delays(monkeypatch):
    observed=[]
    async def wait(seconds):
        observed.append(seconds)
    monkeypatch.setattr(dialogue,'retry_sleep',wait,raising=False)
    return observed


@pytest.mark.parametrize('failure',[408,429,500,502,503,504,'timeout','network'])
def test_transient_error_recovers_with_same_request_and_key(failure,delays):
    requests=[]
    def handler(request):
        requests.append(request)
        if len(requests)==1:
            if failure=='timeout': raise httpx.ReadTimeout('temporary',request=request)
            if failure=='network': raise httpx.ConnectError('temporary',request=request)
            return httpx.Response(failure,json={'error':{'message':'temporary'}})
        return success()
    with gemini_app(handler) as client:
        data=client.post('/api/chat',json={'message':'我想去大英博物馆'}).json()
    assert data['mode']=='model' and data['provider']=='gemini'
    assert len(requests)==2
    assert requests[0].content==requests[1].content
    assert requests[1].headers['x-goog-api-key']=='private-google-key'
    assert 1 <= delays[0] <= 1.5


def test_persistent_failure_stops_after_two_retries_and_preserves_draft(delays):
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(503,json={'error':{'message':'private-google-key'}})
    with gemini_app(handler) as client:
        response=client.post('/api/chat',json={'message':'我想去大英博物馆'})
    assert response.json()['mode']=='local_fallback'
    assert response.json()['draft']['destination_query']=='大英博物馆'
    assert 'private-google-key' not in response.text
    assert len(requests)==3
    assert len(delays)==2 and 1<=delays[0]<=1.5 and 2<=delays[1]<=2.5


@pytest.mark.parametrize('status',[400,401,402,403,404])
def test_permanent_client_errors_are_not_retried(status,delays):
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(status,json={'error':{'message':'bad request'}})
    with gemini_app(handler) as client:
        data=client.post('/api/chat',json={'message':'我想去大英博物馆'}).json()
    assert data['mode']=='local_fallback'
    assert len(requests)==1 and delays==[]


@pytest.mark.parametrize('retry_after,expected_attempts',[('4',2),('3600',1)])
def test_server_retry_delay_is_respected_without_exceeding_budget(retry_after,expected_attempts,delays):
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(429,headers={'Retry-After':retry_after}) if len(requests)==1 else success()
    with gemini_app(handler) as client:
        data=client.post('/api/chat',json={'message':'我想去大英博物馆'}).json()
    assert len(requests)==expected_attempts
    if expected_attempts==2:
        assert data['mode']=='model' and delays[0]>=4
    else:
        assert data['mode']=='local_fallback' and delays==[]


def test_total_deadline_cancels_slow_request_and_falls_back(monkeypatch):
    monkeypatch.setattr(dialogue,'GEMINI_RETRY_BUDGET_S',0.03,raising=False)
    cancelled=[]
    async def handler(request):
        try:
            await asyncio.sleep(0.2)
            return success()
        finally:
            cancelled.append(True)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service=DialogueService(Settings(_env_file=None,llm_provider='gemini',gemini_api_key='test',gemini_model='test-model'),client)
            start=time.monotonic()
            data=await service.respond(ChatRequest(message='我想去大英博物馆'))
            assert data['mode']=='local_fallback'
            assert time.monotonic()-start<0.15
            assert cancelled==[True]
    asyncio.run(run())


def test_cancellation_during_backoff_stops_further_attempts(monkeypatch):
    async def run():
        waiting=asyncio.Event();requests=[]
        async def wait(seconds):
            waiting.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(dialogue,'retry_sleep',wait,raising=False)
        def handler(request):
            requests.append(request)
            return httpx.Response(503)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service=DialogueService(Settings(_env_file=None,llm_provider='gemini',gemini_api_key='test',gemini_model='test-model'),client)
            task=asyncio.create_task(service.respond(ChatRequest(message='我想去大英博物馆')))
            await asyncio.wait_for(waiting.wait(),0.2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
            assert len(requests)==1
    asyncio.run(run())


def test_deadline_includes_backoff_and_later_http_attempt(monkeypatch):
    monkeypatch.setattr(dialogue,'GEMINI_RETRY_BUDGET_S',1.1)
    monkeypatch.setattr(dialogue,'uniform',lambda a,b:0)
    requests=[]
    async def handler(request):
        requests.append(request)
        if len(requests)==1: return httpx.Response(503)
        await asyncio.sleep(0.3)
        return success()
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service=DialogueService(Settings(_env_file=None,llm_provider='gemini',gemini_api_key='test',gemini_model='test-model'),client)
            start=time.monotonic()
            data=await service.respond(ChatRequest(message='我想去大英博物馆'))
            assert data['mode']=='local_fallback' and len(requests)==2
            assert time.monotonic()-start<1.3
    asyncio.run(run())


@pytest.mark.parametrize('header',['invalid-date','NaN','-4','date'])
def test_retry_after_date_or_invalid_value_remains_bounded(header,delays):
    from datetime import datetime,timedelta,timezone
    from email.utils import format_datetime
    value=format_datetime(datetime.now(timezone.utc)+timedelta(seconds=6),usegmt=True) if header=='date' else header
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(503,headers={'Retry-After':value}) if len(requests)==1 else success()
    with gemini_app(handler) as client:
        data=client.post('/api/chat',json={'message':'我想去大英博物馆'}).json()
    assert data['mode']=='model' and len(requests)==2
    assert (4<=delays[0]<=6) if header=='date' else (1<=delays[0]<=1.5)


def test_successful_http_with_blocked_output_is_not_retried(delays):
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(200,json={'promptFeedback':{'blockReason':'SAFETY'}})
    with gemini_app(handler) as client:
        data=client.post('/api/chat',json={'message':'我想去大英博物馆'}).json()
    assert data['mode']=='local_fallback' and len(requests)==1 and delays==[]
