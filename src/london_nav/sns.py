"""Verify DfT SNS envelopes before following a link or persisting an event."""
import asyncio
import base64
import binascii
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import re
import time
from urllib.parse import parse_qsl, urlsplit

import httpx
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

SNS_HOST = 'sns.eu-west-2.amazonaws.com'
OFFICIAL_TOPICS = frozenset(
    f'arn:aws:sns:eu-west-2:287813576808:prod-{name}-topic'
    for name in ('permit', 'activity', 'section-58'))
CERT_PATH = re.compile(r'/SimpleNotificationService-[a-fA-F0-9]{32,64}\.pem')


class VerificationError(Exception):
    """Untrusted or malformed envelope; never include envelope values in errors."""


class SnsUnavailable(Exception):
    """A temporary upstream failure that SNS may retry."""


def utc_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('A timezone is required')
    return parsed.astimezone(timezone.utc)


def sns_url(value: str):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != 'https' or parsed.netloc != SNS_HOST or parsed.fragment
                or any(ord(c) < 33 for c in value)):
            raise VerificationError()
        return parsed
    except (ValueError, TypeError):
        raise VerificationError() from None


class SnsVerifier:
    def __init__(self, client: httpx.AsyncClient, allowed_topics):
        self.client = client
        self.allowed_topics = frozenset(allowed_topics) & OFFICIAL_TOPICS
        self.certificates = OrderedDict()
        self.fetches = {}

    @staticmethod
    def confirmation_url(message):
        url = sns_url(message['SubscribeURL'])
        pairs = parse_qsl(url.query, keep_blank_values=True)
        params = dict(pairs)
        if (url.path != '/' or len(pairs) != len(params)
                or set(params) - {'Action', 'TopicArn', 'Token', 'Version'}
                or params.get('Action') != 'ConfirmSubscription'
                or params.get('TopicArn') != message['TopicArn']
                or params.get('Token') != message['Token']
                or params.get('Version', '2010-03-31') != '2010-03-31'):
            raise VerificationError()
        return message['SubscribeURL']

    async def certificate(self, url):
        cached = self.certificates.get(url)
        if cached and cached[0] > time.monotonic():
            self.certificates.move_to_end(url)
            return cached[1]
        task = self.fetches.get(url)
        if task is None:
            if len(self.fetches) >= 4:
                raise SnsUnavailable()
            task = asyncio.create_task(self.fetch_certificate(url))
            self.fetches[url] = task
            def finished(done):
                self.fetches.pop(url, None)
                if not done.cancelled():
                    done.exception()  # Retrieve errors even if the requesting connection closed.
            task.add_done_callback(finished)
        return await asyncio.shield(task)

    async def fetch_certificate(self, url):
        try:
            async with asyncio.timeout(5):
                async with self.client.stream('GET', url, timeout=5, follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise SnsUnavailable()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 16384:
                            raise VerificationError()
            cert = x509.load_pem_x509_certificate(bytes(data))
        except (httpx.HTTPError, TimeoutError):
            raise SnsUnavailable() from None
        except ValueError:
            raise VerificationError() from None
        self.certificates[url] = (time.monotonic() + 3600, cert)
        if len(self.certificates) > 8:
            self.certificates.popitem(last=False)
        return cert

    async def verify(self, message):
        if not isinstance(message, dict):
            raise VerificationError()
        kind = message.get('Type')
        if kind not in ('Notification', 'SubscriptionConfirmation', 'UnsubscribeConfirmation'):
            raise VerificationError()
        fields = ['Message', 'MessageId']
        if kind == 'Notification':
            if 'Subject' in message:
                fields.append('Subject')
        else:
            fields.append('SubscribeURL')
        fields.append('Timestamp')
        if kind != 'Notification':
            fields.append('Token')
        fields += ['TopicArn', 'Type']
        required = fields + ['SignatureVersion', 'Signature', 'SigningCertURL']
        if any(not isinstance(message.get(k), str) or not message[k] for k in required):
            raise VerificationError()
        if (message['TopicArn'] not in self.allowed_topics
                or message['SignatureVersion'] not in ('1', '2')
                or len(message['MessageId']) > 200 or len(message['Signature']) > 4096):
            raise VerificationError()
        cert_url = sns_url(message['SigningCertURL'])
        if cert_url.query or not CERT_PATH.fullmatch(cert_url.path):
            raise VerificationError()
        now = datetime.now(timezone.utc)
        try:
            sent_at = utc_timestamp(message['Timestamp'])
        except (ValueError, OverflowError):
            raise VerificationError() from None
        if sent_at > now + timedelta(minutes=5):
            raise VerificationError()
        if kind != 'Notification':
            if sent_at < now - timedelta(days=3):
                raise VerificationError()
            self.confirmation_url(message)
        try:
            signature = base64.b64decode(message['Signature'], validate=True)
        except (ValueError, binascii.Error):
            raise VerificationError() from None
        certificate = await self.certificate(message['SigningCertURL'])
        if not certificate.not_valid_before_utc <= now <= certificate.not_valid_after_utc:
            raise VerificationError()
        public_key = certificate.public_key()
        if not isinstance(public_key, rsa.RSAPublicKey):
            raise VerificationError()
        content = ''.join(f'{field}\n{message[field]}\n' for field in fields).encode()
        algorithm = hashes.SHA1() if message['SignatureVersion'] == '1' else hashes.SHA256()
        try:
            public_key.verify(signature, content, padding.PKCS1v15(), algorithm)
        except (InvalidSignature, ValueError, binascii.Error):
            raise VerificationError() from None

    async def confirm(self, message):
        # Call only after verify(); repeats are safe when a previous acknowledgement was lost.
        url = self.confirmation_url(message)
        try:
            async with self.client.stream('GET', url, timeout=5, follow_redirects=False) as response:
                if response.status_code != 200:
                    raise SnsUnavailable()
        except httpx.HTTPError:
            raise SnsUnavailable() from None
