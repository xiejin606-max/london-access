"""Verify lossless transfer and actual bytes sent by the Firestore SDK."""
import asyncio
from datetime import datetime, timezone
import json
import base64
import zlib

import google.auth
from google.auth.credentials import AnonymousCredentials
from google.cloud.firestore_v1 import AsyncClient
from google.cloud.firestore_v1.services.firestore.transports import grpc_asyncio
from google.cloud.firestore_v1.types import firestore as messages
from google.cloud.firestore_v1.types import write as writes
import grpc
import pytest
from fastapi.testclient import TestClient

from london_nav.app import create_app
from london_nav.config import Settings
from london_nav.storage import FirestoreStore, make_store


def test_firestore_sends_fewer_bytes_and_reads_legacy_and_compressed_documents(monkeypatch):
    async def run():
        documents, upstream_bytes, sessions = {}, [0], set()
        abort_first_commit, commits = [False], [0]

        async def begin(request, context):
            return messages.BeginTransactionResponse(transaction=b'transfer-test')

        async def read(request, context):
            for name in request.documents:
                fields = {'found': documents[name]} if name in documents else {'missing': name}
                yield messages.BatchGetDocumentsResponse(**fields, read_time=datetime.now(timezone.utc))

        async def commit(request, context):
            commits[0] += 1
            if abort_first_commit[0]:
                abort_first_commit[0] = False
                await context.abort(grpc.StatusCode.ABORTED, 'Retry transaction')
            for write in request.writes:
                documents[write.update.name] = write.update
            return messages.CommitResponse(commit_time=datetime.now(timezone.utc), write_results=[
                writes.WriteResult(update_time=datetime.now(timezone.utc)) for _ in request.writes])

        async def query(request, context):
            kind = request.structured_query.where.field_filter.value.string_value
            for document in documents.values():
                if document.fields['kind'].string_value == kind:
                    yield messages.RunQueryResponse(document=document, read_time=datetime.now(timezone.utc))

        def unary(fn, request, response):
            return grpc.unary_unary_rpc_method_handler(fn, request_deserializer=request.deserialize,
                                                       response_serializer=response.serialize)

        server = grpc.aio.server()
        server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler('google.firestore.v1.Firestore', {
            'BeginTransaction': unary(begin, messages.BeginTransactionRequest, messages.BeginTransactionResponse),
            'BatchGetDocuments': grpc.unary_stream_rpc_method_handler(read,
                request_deserializer=messages.BatchGetDocumentsRequest.deserialize,
                response_serializer=messages.BatchGetDocumentsResponse.serialize),
            'Commit': unary(commit, messages.CommitRequest, messages.CommitResponse),
            'RunQuery': grpc.unary_stream_rpc_method_handler(query,
                request_deserializer=messages.RunQueryRequest.deserialize,
                response_serializer=messages.RunQueryResponse.serialize),
        }),))
        server_port = server.add_insecure_port('127.0.0.1:0')
        await server.start()

        async def proxy(reader, writer):
            task = asyncio.current_task()
            sessions.add(task)
            remote_reader, remote_writer = await asyncio.open_connection('127.0.0.1', server_port)

            async def copy(source, destination, count=False):
                while chunk := await source.read(65536):
                    if count:
                        upstream_bytes[0] += len(chunk)
                    destination.write(chunk)
                    await destination.drain()
                destination.close()

            try:
                await asyncio.gather(copy(reader, remote_writer, True), copy(remote_reader, writer))
            finally:
                writer.close()
                remote_writer.close()
                sessions.discard(task)

        proxy_server = await asyncio.start_server(proxy, '127.0.0.1', 0)
        proxy_port = proxy_server.sockets[0].getsockname()[1]

        # Redirect only the remote transport boundary; SDK serialization,
        # transactions, storage encoding and server decoding are all real.
        def channel(target, **kwargs):
            return grpc.aio.insecure_channel(f'127.0.0.1:{proxy_port}',
                options=kwargs.get('options'), compression=kwargs.get('compression'))

        monkeypatch.delenv('FIRESTORE_EMULATOR_HOST', raising=False)
        monkeypatch.setattr(google.auth, 'default', lambda **kwargs: (AnonymousCredentials(), 'test-project'))
        monkeypatch.setattr(grpc_asyncio.grpc_helpers_async, 'create_channel', channel)
        payload = {'items': {str(i): {'street': f'伦敦示例道路 {i}', 'kind': 'permit',
            'footway': 'yes_provide_alternative_route', 'updated_at': '2026-11-10T09:30:00+00:00',
            'geometry': {'type': 'Point', 'coordinates': [-0.12 + i / 100000, 51.51]},
            'active': True, 'ended': False} for i in range(700)}, 'truncated': False}

        async def measure(optimized):
            documents.clear()
            abort_first_commit[0], commits[0] = True, 0
            before_bytes = upstream_bytes[0]
            options = {'firestore_compress_payloads': True} if optimized else {}
            store = make_store(Settings(_env_file=None, storage_backend='firestore',
                google_cloud_project='test-project', **options))
            key = ('roadworks_v2', '0')
            try:
                await store.transact([key], lambda before: (None, {key: payload}))
                assert await store.get(*key) == payload
                # A new store instance reads old plain JSON and new encoded data.
                second_reader = FirestoreStore('test-project', client=AsyncClient(
                    project='test-project', credentials=AnonymousCredentials()))
                try:
                    assert await second_reader.get(*key) == payload
                finally:
                    await second_reader.close()
                stored = next(iter(documents.values()))
                stored_json = json.loads(stored.fields['payload'].string_value)
                if optimized:
                    assert stored_json['format'] == 'london-access:zlib-json:v1'
                    assert json.loads(zlib.decompress(base64.b64decode(stored_json['data']))) == payload
                else:
                    assert stored_json == payload
                await store.transact([key], lambda before: (None, {key: {**before[key], 'truncated': True}}))
                assert (await store.get(*key))['truncated'] is True
                assert await store.scan('roadworks_v2') == [{**payload, 'truncated': True}]
                assert commits[0] == 3
            finally:
                await store.close()
            return upstream_bytes[0] - before_bytes

        try:
            original = await measure(False)
            optimized = await measure(True)
            print(json.dumps({'firestore_tcp_bytes_before': original, 'firestore_tcp_bytes_after': optimized,
                              'reduction_pct': round(100 * (1 - optimized / original), 2)}))
            assert optimized < original * 0.30
        finally:
            proxy_server.close()
            pending = list(sessions)
            for session in pending:
                session.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            await proxy_server.wait_closed()
            await server.stop(0)

    asyncio.run(run())


def test_document_codec_is_bounded_lossless_and_backwards_compatible():
    from london_nav.storage import encode_payload, decode_payload
    small = {'received_events': 3, 'street': '无障碍道路', 'active': True}
    assert json.loads(encode_payload(small)) == small
    assert decode_payload(json.dumps(small)) == small
    large = {'items': [{'name': '伦敦', 'value': i} for i in range(1000)]}
    assert decode_payload(encode_payload(large)) == large
    assert len(encode_payload(large).encode()) < len(json.dumps(large).encode()) * 0.4
    assert json.loads(encode_payload(large, compress=False)) == large
    for broken in [
        {'format': 'london-access:zlib-json:v1', 'data': 'invalid-base64'},
        {'format': 'london-access:zlib-json:v2', 'data': 'unknown'},
        {'format': 'london-access:zlib-json:v1', 'data': base64.b64encode(zlib.compress(b'x' * 1048577)).decode()},
        {'format': 'london-access:zlib-json:v1', 'data': base64.b64encode(zlib.compress(b'{}')[:-1]).decode()},
    ]:
        with pytest.raises(ValueError):
            decode_payload(json.dumps(broken))


def test_http_negotiates_compression_without_losing_content_or_security(tmp_path):
    settings = Settings(_env_file=None, app_environment='beta', beta_username='tester',
        beta_password='test-password-long-enough', data_path=tmp_path / 'test.db',
        public_base_url='https://beta.example.test', street_manager_enabled=True)
    with TestClient(create_app(settings)) as client:
        auth = ('tester', 'test-password-long-enough')
        fixture = {'type': 'FeatureCollection', 'status': 'ok', 'features': [
            {'type': 'Feature', 'properties': {'street': f'测试道路 {i}', 'footway': 'Temporary walkway'}}
            for i in range(300)]}

        async def map_data(bounds=None):
            return fixture

        client.app.state.roadworks.map_data = map_data
        for path in ['/static/app.js', '/api/roadworks']:
            plain = client.get(path, auth=auth, headers={'Accept-Encoding': 'identity'})
            compressed = client.get(path, auth=auth, headers={'Accept-Encoding': 'gzip'})
            assert plain.status_code == compressed.status_code == 200
            assert compressed.content == plain.content
            assert compressed.headers.get('Content-Encoding') == 'gzip'
            assert 'accept-encoding' in compressed.headers.get('Vary', '').lower()
            assert int(compressed.headers['Content-Length']) < len(plain.content) * 0.4
            assert compressed.headers['Cache-Control'] == 'no-store'
            assert compressed.headers['X-Content-Type-Options'] == 'nosniff'
            print(json.dumps({'path': path, 'http_body_before': len(plain.content),
                              'http_body_after': int(compressed.headers['Content-Length'])}))
        assert client.get('/api/roadworks').status_code == 401
        health = client.get('/health', headers={'Accept-Encoding': 'gzip'})
        assert health.status_code == 200 and 'Content-Encoding' not in health.headers
        assert client.post('/api/street-manager/notifications', json={}).status_code == 403


@pytest.mark.parametrize('accept', ['identity', 'gzip;q=0, identity', 'br, gzip;q=0',
                                  '*;q=1, gzip;q=0', 'gzip;q=invalid', 'gzip;q=NaN'])
def test_client_rejecting_gzip_receives_uncompressed_content(accept):
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get('/static/app.js', headers={'Accept-Encoding': accept})
        assert response.status_code == 200
        assert 'Content-Encoding' not in response.headers
        assert int(response.headers['Content-Length']) == len(response.content)
