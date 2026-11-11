"""Small transactional document store for verified events and shared usage limits."""
import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from .storage_codec import encode_payload, decode_payload


class SQLiteStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS documents (namespace TEXT, key TEXT, payload TEXT NOT NULL, PRIMARY KEY(namespace,key))')
            db.commit()

    async def get(self, namespace, key):
        def read():
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                row = db.execute('SELECT payload FROM documents WHERE namespace=? AND key=?', (namespace, key)).fetchone()
                return json.loads(row[0]) if row else None
        return await asyncio.to_thread(read)

    async def scan(self, namespace):
        """Administrative backfill only; serving requests never scan raw history."""
        def read():
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                return [json.loads(row[0]) for row in db.execute(
                    'SELECT payload FROM documents WHERE namespace=? ORDER BY key', (namespace,))]
        return await asyncio.to_thread(read)

    async def transact(self, keys, change):
        def execute():
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    before = {}
                    for key in keys:
                        row = db.execute('SELECT payload FROM documents WHERE namespace=? AND key=?', key).fetchone()
                        before[key] = json.loads(row[0]) if row else None
                    result, updates = change(before)
                    for key, value in updates.items():
                        db.execute('INSERT INTO documents VALUES (?,?,?) ON CONFLICT(namespace,key) DO UPDATE SET payload=excluded.payload',
                                   (*key, json.dumps(value, ensure_ascii=False, allow_nan=False)))
                    return result
        return await asyncio.to_thread(execute)

    async def close(self):
        pass


class FirestoreStore:
    """ADC supports an attached cloud identity or a hosting provider's secret file."""
    def __init__(self, project, database='(default)', client=None, compress_payloads=False):
        from google.cloud.firestore_v1 import AsyncClient
        self.client = client or AsyncClient(project=project, database=database)
        self.compress_payloads = compress_payloads

    def reference(self, key):
        doc_id = hashlib.sha256(json.dumps(key, separators=(',', ':')).encode()).hexdigest()
        return self.client.collection('nav_documents').document(doc_id)

    async def get(self, namespace, key):
        snapshot = await self.reference((namespace, key)).get(retry=None, timeout=5)
        return decode_payload(snapshot.to_dict()['payload']) if snapshot.exists else None

    async def scan(self, namespace):
        from google.cloud.firestore_v1.base_query import FieldFilter
        collection = self.client.collection('nav_documents').where(filter=FieldFilter('kind', '==', namespace))
        values, cursor = [], None
        while True:
            query = collection.order_by('__name__').limit(250)
            if cursor is not None:
                query = query.start_after(cursor)
            page = [doc async for doc in query.stream(retry=None, timeout=10)]
            values.extend(decode_payload(doc.to_dict()['payload']) for doc in page)
            if len(page) < 250:
                return values
            cursor = page[-1]

    async def transact(self, keys, change):
        from google.cloud.firestore_v1.async_transaction import async_transactional
        references = {key: self.reference(key) for key in keys}
        lookup = {ref.id: key for key, ref in references.items()}

        @async_transactional
        async def execute(transaction):
            before = {key: None for key in keys}
            async for snapshot in self.client.get_all(list(references.values()), transaction=transaction, retry=None, timeout=5):
                if snapshot.exists:
                    before[lookup[snapshot.id]] = decode_payload(snapshot.to_dict()['payload'])
            result, updates = change(before)
            for key, value in updates.items():
                transaction.set(references[key], {
                    'kind': key[0], 'payload': encode_payload(value, compress=self.compress_payloads)})
            return result

        return await execute(self.client.transaction(max_attempts=3))

    async def close(self):
        await self.client._firestore_api.transport.close()


def make_store(settings):
    if settings.storage_backend == 'firestore':
        return FirestoreStore(settings.google_cloud_project, settings.firestore_database,
                              compress_payloads=settings.firestore_compress_payloads)
    return SQLiteStore(settings.data_path)
