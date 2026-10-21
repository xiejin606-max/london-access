import asyncio
import base64
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from london_nav.sns import SnsVerifier, VerificationError, SnsUnavailable

HOST = 'sns.eu-west-2.amazonaws.com'
TOPIC = 'arn:aws:sns:eu-west-2:287813576808:prod-permit-topic'
CERT_URL = f'https://{HOST}/SimpleNotificationService-' + 'a' * 32 + '.pem'


def test_cached_certificate_is_not_blocked_by_unrelated_fetch(signing):
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()
        other = CERT_URL.replace('a' * 32, 'b' * 32)
        async def handler(request):
            if str(request.url) == other:
                started.set()
                await release.wait()
                return httpx.Response(404)
            return httpx.Response(200, content=signing[1])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            verifier = SnsVerifier(client, {TOPIC})
            good = signed(signing[0])
            await verifier.verify(good)
            pending = asyncio.create_task(verifier.verify(signed(signing[0], SigningCertURL=other)))
            try:
                await asyncio.wait_for(started.wait(), 1)
                await asyncio.wait_for(verifier.verify(good), 0.2)
            finally:
                release.set()
                with pytest.raises(SnsUnavailable):
                    await pending
    asyncio.run(run())


def test_invalid_base64_rejected_without_certificate_request(signing):
    calls = []
    message = signed(signing[0])
    message['Signature'] = 'invalid!'
    with pytest.raises(VerificationError):
        run_verify(message, signing[1], calls)
    assert calls == []


def test_certificate_fetches_are_bounded_and_shared_per_url(signing):
    async def run():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def handler(request):
            calls.append(str(request.url))
            if len(calls) == 4:
                started.set()
            await release.wait()
            return httpx.Response(200, content=signing[1])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            verifier = SnsVerifier(client, {TOPIC})
            urls = [CERT_URL.replace('a' * 32, char * 32) for char in 'bcdef']
            tasks = [asyncio.create_task(verifier.verify(signed(signing[0], SigningCertURL=url))) for url in urls[:4]]
            try:
                await asyncio.wait_for(started.wait(), 1)
                with pytest.raises(SnsUnavailable):
                    await verifier.verify(signed(signing[0], SigningCertURL=urls[4]))
                tasks.append(asyncio.create_task(verifier.verify(signed(signing[0], SigningCertURL=urls[0]))))
                release.set()
                await asyncio.gather(*tasks)
                assert len(calls) == 4
            finally:
                release.set()
                await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


@pytest.fixture(scope='module')
def signing():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
            .sign(key, hashes.SHA256())).public_bytes(serialization.Encoding.PEM)
    return key, cert


def signed(key, kind='Notification', version='2', **changes):
    message = {'Type': kind, 'MessageId': str(uuid4()), 'Message': '{"event_type":"WORK_START"}',
               'Timestamp': datetime.now(timezone.utc).isoformat(), 'TopicArn': TOPIC,
               'SignatureVersion': version, 'SigningCertURL': CERT_URL}
    if kind != 'Notification':
        message['Token'] = 'subscription-token'
        message['SubscribeURL'] = f'https://{HOST}/?' + urlencode({
            'Action': 'ConfirmSubscription', 'TopicArn': TOPIC, 'Token': message['Token']})
    message.update(changes)
    # Build the AWS canonical form independently from the implementation.
    fields = (['Message', 'MessageId'] + (['Subject'] if 'Subject' in message else []) +
              ['Timestamp', 'TopicArn', 'Type']) if kind == 'Notification' else [
                  'Message', 'MessageId', 'SubscribeURL', 'Timestamp', 'Token', 'TopicArn', 'Type']
    content = ''.join(f'{field}\n{message[field]}\n' for field in fields).encode()
    algorithm = hashes.SHA1() if version == '1' else hashes.SHA256()
    message['Signature'] = base64.b64encode(key.sign(content, padding.PKCS1v15(), algorithm)).decode()
    return message


def run_verify(message, cert, calls=None):
    calls = [] if calls is None else calls
    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=cert)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            verifier = SnsVerifier(client, {TOPIC})
            await verifier.verify(message)
            return verifier
    return asyncio.run(run())


@pytest.mark.parametrize('version', ['1', '2'])
@pytest.mark.parametrize('kind', ['Notification', 'SubscriptionConfirmation', 'UnsubscribeConfirmation'])
def test_valid_aws_signature_forms(signing, version, kind):
    key, cert = signing
    run_verify(signed(key, kind, version), cert)


def test_subject_unicode_and_embedded_newline(signing):
    key, cert = signing
    run_verify(signed(key, Subject='道路\n施工', Message='{"street":"道路"}\n'), cert)


@pytest.mark.parametrize('field,value', [('Message', '{}'), ('Signature', 'invalid!'),
                                       ('SignatureVersion', '3'), ('Timestamp', 'not a time')])
def test_tampering_is_rejected(signing, field, value):
    key, cert = signing
    message = signed(key)
    message[field] = value
    with pytest.raises(VerificationError):
        run_verify(message, cert)


@pytest.mark.parametrize('url', [
    'http://' + HOST + '/SimpleNotificationService-' + 'a' * 32 + '.pem',
    'https://127.0.0.1/cert.pem', 'https://' + HOST + '.evil.test/cert.pem',
    'https://' + HOST + '@evil.test/cert.pem', CERT_URL + '?next=evil',
    CERT_URL + '#fragment', CERT_URL.replace('/Simple', '/other/Simple'),
])
def test_certificate_ssrf_rejected_before_network(signing, url):
    key, cert = signing
    calls = []
    with pytest.raises(VerificationError):
        run_verify(signed(key, SigningCertURL=url), cert, calls)
    assert calls == []


def test_foreign_topic_rejected_before_network(signing):
    key, cert = signing
    calls = []
    with pytest.raises(VerificationError):
        run_verify(signed(key, TopicArn=TOPIC.replace('287813576808', '111111111111')), cert, calls)
    assert calls == []


def test_certificate_cached_but_each_message_verified(signing):
    key, cert = signing
    calls = []
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: (calls.append(r) or httpx.Response(200, content=cert)))) as client:
            verifier = SnsVerifier(client, {TOPIC})
            await verifier.verify(signed(key))
            await verifier.verify(signed(key))
            corrupt = signed(key)
            corrupt['Message'] = 'tampered'
            with pytest.raises(VerificationError):
                await verifier.verify(corrupt)
    asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize('response', [httpx.Response(302, headers={'Location': 'https://evil.test'}),
                                    httpx.Response(200, content=b'x' * 20000),
                                    httpx.Response(200, content=b'invalid certificate')])
def test_redirect_or_invalid_certificate_never_accepted(signing, response):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: response)) as client:
            with pytest.raises((VerificationError, SnsUnavailable)):
                await SnsVerifier(client, {TOPIC}).verify(signed(signing[0]))
    asyncio.run(run())


def test_temporary_certificate_failure_can_be_retried(signing):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as client:
            with pytest.raises(SnsUnavailable):
                await SnsVerifier(client, {TOPIC}).verify(signed(signing[0]))
    asyncio.run(run())


@pytest.mark.parametrize('change', ['host', 'topic', 'token', 'action', 'duplicate', 'fragment'])
def test_signed_confirmation_url_must_match_expected_operation(signing, change):
    key, cert = signing
    message = signed(key, 'SubscriptionConfirmation')
    url = message['SubscribeURL']
    if change == 'host': url = url.replace(HOST, 'evil.test')
    if change == 'topic': url = url.replace('prod-permit-topic', 'other-topic')
    if change == 'token': url = url.replace('subscription-token', 'different-token')
    if change == 'action': url = url.replace('ConfirmSubscription', 'Unsubscribe')
    if change == 'duplicate': url += '&Action=Unsubscribe'
    if change == 'fragment': url += '#extra'
    message = signed(key, 'SubscriptionConfirmation', SubscribeURL=url)
    with pytest.raises(VerificationError):
        run_verify(message, cert)
