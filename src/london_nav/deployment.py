"""Small-beta access controls and durable limits shared across cloud revisions."""
from .localization import t
import asyncio
import base64
import binascii
import secrets
import time

from fastapi.responses import JSONResponse

MAX_REQUEST_BYTES = 512 * 1024


def error(code, message, status, headers=None):
    return JSONResponse({'error': {'code': code, 'message': message}}, status_code=status,
                        headers={'Cache-Control': 'no-store', **(headers or {})})


async def consume_quota(store, group, per_minute, per_day, now=None):
    now = time.time() if now is None else now
    minute, day = int(now // 60), int(now // 86400)
    key = ('limits', group)
    def consume(before):
        saved = before[key] or {}
        minute_count = saved.get('minute_count', 0) if saved.get('minute') == minute else 0
        day_count = saved.get('day_count', 0) if saved.get('day') == day else 0
        if minute_count >= per_minute or day_count >= per_day:
            return False, {}
        return True, {key: {'minute': minute, 'minute_count': minute_count + 1,
                           'day': day, 'day_count': day_count + 1}}
    return await store.transact([key], consume)


async def protect_beta(request, settings):
    if settings.app_environment != 'beta':
        return None
    path = request.url.path
    if ((path == '/health' and request.method in ('GET', 'HEAD'))
            or (path == '/api/street-manager/notifications' and request.method == 'POST')):
        return None
    valid = False
    try:
        scheme, token = request.headers.get('Authorization', '').split(' ', 1)
        if scheme.lower() == 'basic' and len(token) <= 4096:
            user, password = base64.b64decode(token, validate=True).decode('utf-8').split(':', 1)
            user_ok = secrets.compare_digest(user.encode(), settings.beta_username.encode())
            password_ok = secrets.compare_digest(password.encode(), settings.beta_password.get_secret_value().encode())
            valid = user_ok and password_ok
    except (ValueError, UnicodeError, binascii.Error):
        pass
    if not valid:
        return error('beta_auth_required', t('请输入测试版访问账号和密码。'), 401,
                     {'WWW-Authenticate': 'Basic realm="London Access Beta", charset="UTF-8"'})
    expected_origin = (settings.public_base_url or str(request.base_url)).rstrip('/')
    origin = request.headers.get('Origin')
    if (origin and origin != expected_origin) or request.headers.get('Sec-Fetch-Site') == 'cross-site':
        return error('origin_rejected', t('请从本网站发起请求。'), 403)
    group = 'chat' if path == '/api/chat' else 'navigation' if path in (
        '/api/places', '/api/routes', '/api/routes/compare') else None
    if group:
        try:
            async with asyncio.timeout(10):
                allowed = await consume_quota(request.app.state.store, group,
                    getattr(settings, f'beta_{group}_per_minute'), getattr(settings, f'beta_{group}_per_day'))
        except Exception:
            return error('usage_store_unavailable', t('暂时无法核对调用额度，请稍后重试。'), 503)
        if not allowed:
            return error('beta_usage_limit', t('测试版请求较多或今日额度已用完，请稍后再试。'), 429,
                         {'Retry-After': '60'})
    return None


class RequestSizeLimit:
    """Bound streamed bodies even when Content-Length is absent or dishonest."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH'):
            return await self.app(scope, receive, send)
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message['type'] == 'http.disconnect':
                        return
                    body.extend(message.get('body', b''))
                    if len(body) > MAX_REQUEST_BYTES:
                        return await error('body_too_large', t('请求过大。'), 413)(scope, receive, send)
                    if not message.get('more_body', False):
                        break
        except TimeoutError:
            return await error('request_timeout', t('请求接收超时。'), 408)(scope, receive, send)
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
            return await receive()
        await self.app(scope, replay, send)
