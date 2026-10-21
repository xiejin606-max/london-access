import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from london_nav.app import create_app
from london_nav.config import Settings
from london_nav.storage import SQLiteStore
from london_nav.street_manager import StreetManager
from test_sns import signed, signing, TOPIC


def event(version=1, kind='WORK_START', **changes):
    return {'event_reference': version, 'event_type': kind, 'object_type': 'PERMIT',
            'object_reference': 'WORK-123', 'version': version,
            'event_time': f'2026-10-20T12:00:{version:02d}Z',
            'object_data': {'street_name': 'CHURCH STREET', 'town': 'LONDON',
                            'works_location_coordinates': 'POINT(527155 182227)',
                            'work_status': 'Works in progress', **changes}}


def configured(tmp_path, **changes):
    return Settings(_env_file=None, street_manager_enabled=True,
                    data_path=tmp_path / 'events.db', **changes)


def test_signed_text_plain_event_is_persisted_once_and_status_is_honest(tmp_path, signing):
    key, cert = signing
    settings = configured(tmp_path)
    envelope = signed(key, Message=json.dumps(event()))
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=cert)))
    with TestClient(create_app(settings, street_client=http)) as app:
        first = app.post('/api/street-manager/notifications', content=json.dumps(envelope),
                         headers={'Content-Type': 'text/plain; charset=UTF-8'})
        assert first.status_code == 200
        assert first.json()['status'] == 'stored'
        assert app.post('/api/street-manager/notifications', json=envelope).json()['status'] == 'duplicate'
        status = app.get('/api/street-manager/status').json()
        assert status['received_events'] == 1
        assert status['route_matching_enabled'] is False
        assert status['last_received_at']
        assert 'Signature' not in json.dumps(status)
        assert app.get('/api/status').json()['dynamic_data_checked'] is False
    store = SQLiteStore(settings.data_path)
    assert asyncio.run(store.get('objects', 'PERMIT:WORK-123'))['version'] == 1


def test_old_and_duplicate_versions_do_not_resurrect_cancelled_work(tmp_path, signing):
    key, cert = signing
    async def run():
        store = SQLiteStore(tmp_path / 'test.db')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=cert))) as http:
            service = StreetManager(store, http)
            for payload in [event(3, 'PERMIT_CANCELLED', work_status='Cancelled'), event(1), event(3)]:
                await service.receive(signed(key, Message=json.dumps(payload)))
            current = await store.get('objects', 'PERMIT:WORK-123')
            assert current['version'] == 3
            assert current['event_type'] == 'PERMIT_CANCELLED'
            assert (await service.status())['received_events'] == 3
    asyncio.run(run())


def test_future_or_unparseable_events_are_retained_without_inventing_state(tmp_path, signing):
    key, cert = signing
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=cert))) as http:
            service = StreetManager(SQLiteStore(tmp_path / 'test.db'), http)
            for message in ['not-json-yet', json.dumps({'new_type': {'future': True}}), '[]', json.dumps(event(width=float('nan')))]:
                assert (await service.receive(signed(key, Message=message)))['status'] == 'stored'
            status = await service.status()
            assert status['unparsed_events'] == 4
            assert status['received_events'] == 4
    asyncio.run(run())


def test_confirmation_verified_before_request_and_not_saved_as_roadwork(tmp_path, signing):
    key, cert = signing
    calls = []
    def upstream(request):
        calls.append(request.url)
        return httpx.Response(200, content=cert if request.url.path.endswith('.pem') else b'<ConfirmSubscriptionResponse/>')
    with TestClient(create_app(configured(tmp_path), street_client=httpx.AsyncClient(
            transport=httpx.MockTransport(upstream)))) as app:
        message = signed(key, 'SubscriptionConfirmation')
        bad = {**message, 'Message': 'modified'}
        assert app.post('/api/street-manager/notifications', json=bad).status_code == 403
        assert all(u.path.endswith('.pem') for u in calls)
        response = app.post('/api/street-manager/notifications', json=message)
        assert response.json()['status'] == 'subscription_confirmed'
        assert app.post('/api/street-manager/notifications', json=message).status_code == 200
        assert len([u for u in calls if not u.path.endswith('.pem')]) == 1
        status = app.get('/api/street-manager/status').json()
        assert status['received_events'] == 0
        assert status['subscriptions'][TOPIC]['status'] == 'confirmed'
        assert 'subscription-token' not in json.dumps(status)


def test_storage_failure_does_not_acknowledge_event(tmp_path, signing, monkeypatch):
    async def broken(*args, **kwargs):
        raise OSError('private database path')
    with TestClient(create_app(configured(tmp_path), street_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, content=signing[1]))))) as app:
        monkeypatch.setattr(SQLiteStore, 'transact', broken)
        response = app.post('/api/street-manager/notifications', json=signed(signing[0], Message=json.dumps(event())))
        assert response.status_code == 503
        assert 'private database path' not in response.text


def test_schema_version_is_not_a_work_revision(tmp_path, signing):
    async def run():
        store = SQLiteStore(tmp_path / 'test.db')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=signing[1]))) as http:
            service = StreetManager(store, http)
            old = {**event(1), 'version': 99}
            newer = {**event(2, 'WORK_STOP'), 'version': 1}
            for value in [newer, old]:
                await service.receive(signed(signing[0], Message=json.dumps(value)))
            assert (await store.get('objects', 'PERMIT:WORK-123'))['event_type'] == 'WORK_STOP'
    asyncio.run(run())


def test_endpoint_disabled_by_default_and_bad_json_is_bounded(tmp_path):
    with TestClient(create_app(Settings(_env_file=None))) as app:
        assert app.post('/api/street-manager/notifications', json={}).status_code == 503
        assert app.get('/api/street-manager/status').json()['enabled'] is False
    with TestClient(create_app(configured(tmp_path))) as app:
        assert app.post('/api/street-manager/notifications', content='bad-json').status_code == 400
        assert app.post('/api/street-manager/notifications', content='x' * (1024 * 1024 + 1)).status_code == 413
        assert app.post('/api/street-manager/notifications', json=[]).status_code == 403


def test_subscription_failure_returns_retryable_error(tmp_path, signing):
    def upstream(request):
        return httpx.Response(200, content=signing[1]) if request.url.path.endswith('.pem') else httpx.Response(503)
    with TestClient(create_app(configured(tmp_path), street_client=httpx.AsyncClient(
            transport=httpx.MockTransport(upstream)))) as app:
        assert app.post('/api/street-manager/notifications', json=signed(signing[0], 'SubscriptionConfirmation')).status_code == 503
