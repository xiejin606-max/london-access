import asyncio
import base64

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from london_nav.app import create_app
from london_nav.config import Settings
from london_nav.deployment import consume_quota
from london_nav.storage import SQLiteStore
from test_sns import signed, signing
from test_street_manager import event
import json

PASSWORD = 'a-long-test-only-beta-password'
AUTH = {'Authorization': 'Basic ' + base64.b64encode(f'tester:{PASSWORD}'.encode()).decode()}


def settings(tmp_path, **changes):
    return Settings(_env_file=None, app_environment='beta', beta_password=PASSWORD,
                    public_base_url='https://beta.example.test', data_path=tmp_path / 'beta.db', **changes)


def test_beta_requires_credentials_but_health_and_signed_callback_remain_reachable(tmp_path, signing):
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=signing[1])))
    with TestClient(create_app(settings(tmp_path, street_manager_enabled=True), street_client=http)) as client:
        assert client.get('/').status_code == 401
        assert client.get('/api/status').status_code == 401
        assert client.get('/api/street-manager/status').status_code == 401
        assert client.get('/health').status_code == 200
        assert client.get('/', headers=AUTH).status_code == 200
        assert client.get('/api/status', headers=AUTH).status_code == 200
        assert client.get('/', auth=('tester', 'wrong')).status_code == 401
        result = client.post('/api/street-manager/notifications', json=signed(signing[0], Message=json.dumps(event())))
        assert result.status_code == 200
        assert client.get('/', headers=AUTH).headers['Cache-Control'] == 'no-store'


def test_public_origin_works_behind_proxy_and_foreign_origins_are_rejected(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        assert client.post('/api/chat', headers={**AUTH, 'Origin': 'https://foreign.test'}, json={}).status_code == 403
        assert client.post('/api/chat', headers={**AUTH, 'Origin': 'https://beta.example.test'}, json={}).status_code == 422
        assert client.get('/api/places?q=museum', headers={**AUTH, 'Sec-Fetch-Site': 'cross-site'}).status_code == 403


def test_daily_request_limit_survives_restart_and_is_atomic(tmp_path):
    path = tmp_path / 'limits.db'
    async def run():
        store = SQLiteStore(path)
        results = await asyncio.gather(*(consume_quota(store, 'chat', 100, 5, now=100000) for _ in range(12)))
        assert sum(results) == 5
        assert not await consume_quota(SQLiteStore(path), 'chat', 100, 5, now=100060)
        assert await consume_quota(store, 'chat', 100, 5, now=200000)
    asyncio.run(run())


def test_beta_limit_returns_429_without_spending_provider_quota(tmp_path):
    with TestClient(create_app(settings(tmp_path, beta_chat_per_minute=1))) as client:
        assert client.post('/api/chat', json={}, headers=AUTH).status_code == 422
        response = client.post('/api/chat', json={}, headers=AUTH)
        assert response.status_code == 429
        assert response.headers['Retry-After']


def test_malformed_auth_and_oversized_body_do_not_crash(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        assert client.get('/', headers={'Authorization': 'Basic !invalid!'}).status_code == 401
        response = client.post('/api/chat', content=b'x' * (1024 * 1024 + 1), headers=AUTH)
        assert response.status_code == 413


def test_cloud_run_cannot_start_in_local_mode_or_use_ephemeral_storage(monkeypatch):
    monkeypatch.setenv('K_SERVICE', 'navigation-beta')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_environment='beta', beta_password=PASSWORD)


def test_render_requires_durable_storage_and_uses_public_origin(monkeypatch):
    monkeypatch.setenv('RENDER', 'true')
    monkeypatch.setenv('RENDER_EXTERNAL_URL', 'https://navigation.example.onrender.com')
    secret = 'test-provider-key-must-never-appear-in-validation-errors'
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, ors_api_key=secret)
    assert secret not in str(exc.value)
    configured = Settings(_env_file=None, app_environment='beta', beta_password=PASSWORD,
                          storage_backend='firestore', google_cloud_project='test-project')
    assert configured.public_base_url == 'https://navigation.example.onrender.com'


@pytest.mark.parametrize('changes', [{'beta_password': 'short'}, {'public_base_url': 'http://example.test'},
                                    {'public_base_url': 'https://example.test/?key=secret'},
                                    {'street_manager_allowed_topics': 'arn:other'},
                                    {'storage_backend': 'firestore'}])
def test_bad_deployment_configuration_fails_closed(tmp_path, changes):
    base = dict(_env_file=None, app_environment='beta', beta_password=PASSWORD,
                public_base_url='https://beta.example.test', data_path=tmp_path / 'test.db')
    with pytest.raises(ValidationError):
        Settings(**(base | changes))
