"""Durable receipt of Street Manager open-data events, independent of routing."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import zlib

from .sns import OFFICIAL_TOPICS, SnsVerifier, utc_timestamp
from .roadworks import shard_key, update_shard, INDEX_META

META = ('meta', 'street_manager')


def initial_status():
    return {'received_events': 0, 'unparsed_events': 0, 'last_received_at': None,
            'first_received_at': None, 'subscriptions': {}}


def parse_event(raw):
    try:
        event = json.loads(raw)
        if not isinstance(event, dict) or not isinstance(event.get('object_data'), dict):
            return None
        if any(not isinstance(event.get(k), str) or not event[k] or len(event[k]) > 300
               for k in ('object_type', 'object_reference', 'event_type', 'event_time')):
            return None
        event_time = utc_timestamp(event['event_time'])
        if event_time > datetime.now(timezone.utc):
            return None
        # Validate finite JSON values and keep materialized documents below Firestore's 1 MiB limit.
        # The original signed content is retained separately when projection is not possible.
        if len(json.dumps(event, ensure_ascii=False, allow_nan=False).encode()) > 750 * 1024:
            return None
        return {**event, 'event_time': event_time.isoformat()}
    except (ValueError, TypeError, OverflowError, RecursionError):
        return None


class StreetManager:
    def __init__(self, store, client, allowed_topics=OFFICIAL_TOPICS):
        self.store = store
        self.verifier = SnsVerifier(client, allowed_topics)

    async def status(self):
        index = await self.store.get(*INDEX_META)
        return {**(await self.store.get(*META) or initial_status()), 'enabled': True,
                'route_matching_enabled': bool(index and index.get('complete')), 'coverage': 'events_since_subscription',
                'allowed_topics': sorted(self.verifier.allowed_topics)}

    async def receive(self, envelope):
        await self.verifier.verify(envelope)
        topic, kind = envelope['TopicArn'], envelope['Type']
        received = datetime.now(timezone.utc).isoformat()
        if kind != 'Notification':
            previous = ((await self.store.get(*META) or initial_status())['subscriptions']).get(topic)
            if previous and utc_timestamp(previous['message_time']) >= utc_timestamp(envelope['Timestamp']):
                return {'status': 'subscription_' + previous['status']}
            if kind == 'SubscriptionConfirmation':
                await self.verifier.confirm(envelope)
            state = 'confirmed' if kind == 'SubscriptionConfirmation' else 'unsubscribed'
            def subscription(before):
                meta = before[META] or initial_status()
                previous = meta['subscriptions'].get(topic)
                if previous and utc_timestamp(previous['message_time']) >= utc_timestamp(envelope['Timestamp']):
                    return {'status': 'subscription_' + previous['status']}, {}
                meta['subscriptions'][topic] = {'status': state, 'updated_at': received,
                                                'message_time': envelope['Timestamp']}
                return {'status': 'subscription_' + state}, {META: meta}
            return await self.store.transact([META], subscription)

        raw = envelope['Message']
        event = parse_event(raw)
        event_key = ('events', topic + ':' + envelope['MessageId'])
        object_key = ('objects', event['object_type'] + ':' + event['object_reference']) if event else None
        index_key = shard_key(event) if event else None
        keys = [META, event_key] + ([object_key, index_key] if object_key else [])
        record = {'message_id': envelope['MessageId'], 'topic': topic,
                  'published_at': envelope['Timestamp'], 'received_at': received,
                  'parsed': bool(event), 'encoding': 'zlib+base64',
                  'payload': base64.b64encode(zlib.compress(raw.encode())).decode(),
                  'sha256': hashlib.sha256(raw.encode()).hexdigest()}

        def ingest(before):
            if before[event_key] is not None:
                return {'status': 'duplicate'}, {}
            meta = before[META] or initial_status()
            meta['received_events'] += 1
            meta['unparsed_events'] += int(event is None)
            meta['first_received_at'] = meta['first_received_at'] or received
            meta['last_received_at'] = max(meta['last_received_at'] or received, received)
            updates = {META: meta, event_key: record}
            if object_key:
                old = before[object_key]
                # DfT's version is a JSON schema version, not a work revision.
                # Equal timestamps are retained in the inbox without arbitrarily replacing state.
                if old is None or utc_timestamp(event['event_time']) > utc_timestamp(old['event_time']):
                    updates[object_key] = event
                    updated = update_shard(before[index_key], event)
                    if updated != before[index_key] and (updated['items'] or before[index_key]):
                        updates[index_key] = updated
            return {'status': 'stored', 'parsed': bool(event)}, updates

        return await self.store.transact(keys, ingest)
