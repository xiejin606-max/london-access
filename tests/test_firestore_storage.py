"""Exercise the real Firestore SDK against a local gRPC transport fixture."""
import asyncio
from datetime import datetime, timezone

import grpc
from google.auth.credentials import AnonymousCredentials
from google.cloud.firestore_v1 import AsyncClient
from google.cloud.firestore_v1.types import firestore as messages
from google.cloud.firestore_v1.types import write as writes
from google.protobuf import empty_pb2

from london_nav.deployment import consume_quota
from london_nav.storage import FirestoreStore


def test_firestore_wire_protocol_transaction_retry_and_persistence(monkeypatch):
    async def run():
        documents, calls = {}, []
        failures = [True]
        async def begin(request, context):
            calls.append('begin')
            return messages.BeginTransactionResponse(transaction=b'test-transaction')
        async def read(request, context):
            calls.append('read')
            for name in request.documents:
                if name in documents:
                    yield messages.BatchGetDocumentsResponse(found=documents[name], read_time=datetime.now(timezone.utc))
                else:
                    yield messages.BatchGetDocumentsResponse(missing=name, read_time=datetime.now(timezone.utc))
        async def commit(request, context):
            calls.append('commit')
            if failures:
                failures.pop()
                await context.abort(grpc.StatusCode.ABORTED, 'Retry transaction')
            for write in request.writes:
                documents[write.update.name] = write.update
            return messages.CommitResponse(commit_time=datetime.now(timezone.utc), write_results=[
                writes.WriteResult(update_time=datetime.now(timezone.utc)) for _ in request.writes])
        async def rollback(request, context):
            return empty_pb2.Empty()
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
            'Rollback': grpc.unary_unary_rpc_method_handler(rollback,
                request_deserializer=messages.RollbackRequest.deserialize,
                response_serializer=empty_pb2.Empty.SerializeToString),
        }),))
        port = server.add_insecure_port('127.0.0.1:0')
        await server.start()
        monkeypatch.setenv('FIRESTORE_EMULATOR_HOST', f'127.0.0.1:{port}')
        store = FirestoreStore('test-project', client=AsyncClient(project='test-project', credentials=AnonymousCredentials()))
        try:
            assert await store.get('limits', 'chat') is None
            assert await consume_quota(store, 'chat', 10, 1, now=100000)
            assert calls.count('commit') == 2
            assert (await store.get('limits', 'chat'))['day_count'] == 1
            second = FirestoreStore('test-project', client=AsyncClient(project='test-project', credentials=AnonymousCredentials()))
            try:
                assert not await consume_quota(second, 'chat', 10, 1, now=100001)
                assert (await second.get('limits', 'chat'))['day_count'] == 1
            finally:
                await second.close()
        finally:
            await store.close()
            await server.stop(0)
    asyncio.run(run())
