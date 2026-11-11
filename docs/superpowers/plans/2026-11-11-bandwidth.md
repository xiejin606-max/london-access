# Network Transfer Optimization Plan

> Execute inline with the executing-plans and test-driven-development workflows.

**Goal:** Reduce database and browser transfer while preserving data and routing behavior.
**Architecture:** Versioned payload decoding with opt-in compressed writes; negotiated HTTP gzip; no bulk rewrite.
**Tech Stack:** Python 3.12, locked Firestore SDK/gRPC, FastAPI/Starlette, pytest.
**Spec:** ../specs/2026-11-11-bandwidth-design.md

## Constraints and review focus

- Preserve SDK credentials, TLS, retries and reading legacy plain-JSON documents.
- Small/incompressible payloads remain valid; corrupt or oversized encoded data fails safely.
- Signed notifications retain signature verification and retry/idempotency behavior.
- HTTP clients with/without gzip get identical decoded content.
- Keep authentication, no-store, language and request-size safeguards.

## Task 1: Firestore payload transfer

- [x] Add real SDK byte-counting tests with representative shards, retries, scan and readbacks; require >70% smaller client-to-server transfer.
- [x] Observe failing tests before implementation.
- [x] Implement encode_payload/decode_payload in storage_codec.py and connect every Firestore read/write/scan path.
- [x] Gate writes with FIRESTORE_COMPRESS_PAYLOADS=false until all readers are upgraded; verify the actual factory and default behavior.
- [x] Run storage, notification, roadworks and beta tests.

## Task 2: HTTP responses

- [x] Test static/map gzip negotiation, identical content, lower wire length, security headers, small health and unsigned callbacks.
- [x] Observe failure; implement middleware with threshold 1000 and level 5.
- [x] Run complete backend/frontend suites; final review adds a tested gzip quality-value guard.

## Task 3: Verify and publish

- [x] Verify real cloud legacy reads and compressed roundtrip using a temporary synthetic document, then remove it.
- [x] Review full change and document activation, rollback and hosting choices; address explicit gzip rejection before publishing.
- [x] Sync only task files into the existing isolated publication checkout on a codex branch; commit and push authorized main without force.
- [x] Report that suspended Render has not deployed these changes.

## Subsequent deployment

Commit `997eb12` was later deployed on 11 November 2026 after the user added a payment method. Hobby and Free compute were retained. Compatible readers were deployed before compressed writes were enabled. Real route, model, event and compression checks are recorded in [DEPLOYMENT.md](../../DEPLOYMENT.md). The suspension statement above describes the initial publication checkpoint.
