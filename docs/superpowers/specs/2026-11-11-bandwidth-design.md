# Reduce network transfer

**Design date:** 11 November 2026. This records the original optimization scope. Service recovery and compression activation were subsequently completed; see the [deployment guide](../../DEPLOYMENT.md).

The Render Hobby workspace exhausted its 5 GB outbound allowance. The user asked to optimize transfer before choosing another host. Preserve route results, signed receipt, complete stored events, idempotency, retries and bilingual UI.

## Approach

Use application-level zlib/base64 encoding for large Firestore JSON payloads and negotiated gzip for browser responses. Document keys, kind and payload fields remain in place. The payload string contains legacy JSON or a versioned JSON envelope (london-access:zlib-json:v1). Reads, scans and transactions decode both. Source data and route evidence remain identical after decoding.

Filtering non-London raw events changes retention and requires handling events moving out of the region. Individual index documents increase Firestore reads. Neither is necessary for this bounded change. Payload compression is the implementation choice for the requested optimization.

A gRPC gzip experiment passed locally but failed a real cloud read with a protobuf wire-type error. It was removed. The replacement uses the stock SDK, ADC, TLS and retry logic. Validate actual SDK bytes through a local TCP proxy and a disposable synthetic cloud record; leave existing business records untouched.

Encode only payloads of at least 2048 bytes when the encoded envelope is at least 10% smaller. Bound decoding to 1 MiB and reject malformed, truncated or unknown encodings. Small/incompressible data stays plain JSON. SQLite is unchanged.

FIRESTORE_COMPRESS_PAYLOADS defaults to false. First deploy compatible readers everywhere, then enable compressed writes. No historical bulk rewrite is required. Turning the flag off stops new compressed writes but keeps decoding existing records. After activation, rollback must use a codec-aware version: old releases cannot read encoded records. An old Render deployment must not automatically resume against a migrated active service.

HTTP gzip uses a 1000-byte threshold and level 5, preserving auth, no-store, origin checks, request limits, health and callback validation. No personal-route cache is introduced.

No paid service, account, domain or keepalive is created. Exhausted Render quota remains a separate blocker. Publish tested code to the authorized private GitHub repository; distinguish fixture savings from unknown billing savings.
