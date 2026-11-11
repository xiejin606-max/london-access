# Deploy the Render beta

## Current deployment

**11 November 2026:** the beta is live on Render. The workspace remains **Hobby**, the web service uses **Free compute**, and a payment method covers usage beyond included allowances. A previous outbound-bandwidth suspension has been resolved. Permit, Activity and Section 58 subscriptions are confirmed, and real notifications feed the map and route analysis.

The transfer-optimization release is `997eb12`. It was deployed before compressed writes were enabled. The live service now has `FIRESTORE_COMPRESS_PAYLOADS=true`. Production checks covered wheelchair and transit routes, DeepSeek analysis, compressed responses and newly compressed event-directory records. Some notification attempts timed out during recovery, and a map refresh briefly became unavailable before a later check succeeded; these checks do not establish uninterrupted delivery or complete historical coverage.

For future releases, validate locally, push the intended commit to GitHub, then deploy that verified commit manually. The current GitHub documentation update does not change application behaviour or the website's language preference.

> 中文说明：当前服务已恢复并上线，保留 Hobby 与 Free 实例。流量压缩已启用；免费实例休眠、数据库配额和部分请求重试仍需关注。

## Compression activation and rollback

HTTP responses are compressed automatically when the client supports gzip. Firestore compression is an explicit setting, **disabled by default in new installations**:

1. Deploy a version containing `storage_codec.py` to **every reader** of the database, initially keeping `FIRESTORE_COMPRESS_PAYLOADS=false`.
2. Confirm older processes have stopped and health, data reads and routes work. Then set `FIRESTORE_COMPRESS_PAYLOADS=true` and restart the compatible version. Payloads of at least 2,048 bytes are compressed only when encoding saves at least 10%; no bulk rewrite is required.
3. To stop new compressed writes, set the flag to `false`. The new reader still decodes previously compressed records. **Do not roll back to a release without the decoder after compressed records have been written.** When migrating hosts, account for old services that may automatically resume.

Original event content, lifecycle state and signature verification are preserved. Compression does not reduce Firestore operation counts or guarantee that usage stays within free allowances. Retain the index exemption on `payload`.

```sh
uv run --frozen --extra dev pytest tests/test_bandwidth.py -q -s
```

Production samples on 11 November showed approximately 67% less transfer for the main script, 85% for one map response and 74% for five updated directory shards. These are sample payload reductions; inspect **Metrics → Outbound Bandwidth** and workspace **Billing** to assess actual usage. See [hosting options](HOSTING_OPTIONS.md).

## 1. Prepare Firestore

The application and HTTPS receiver share one Render web service. Firestore Standard stores notifications, subscription state and beta request limits. A custom domain is optional.

In the [Firebase console](https://console.firebase.google.com/):

1. Create a project and record its ID.
2. Create a **Firestore Standard** database with ID `(default)`. This deployment uses `europe-west2` (London).
3. Use production-mode client rules: `allow read, write: if false;`. The backend accesses the database through service-account IAM, not public client rules.
4. Keep optional paid features disabled unless they are needed and authorised.

Under **Indexes → Single field → Add exemption**, disable indexing for field `payload` in collection group `nav_documents`. The application addresses documents by ID and does not query the raw payload. The configuration is also recorded in `deploy/firestore.indexes.json` and `firebase.json` for a configured Firebase CLI.

## 2. Configure the server identity

Create a dedicated account in the project's [Google Cloud service-account settings](https://console.cloud.google.com/iam-admin/serviceaccounts), for example `render-navigation`. Grant **Cloud Datastore User** (`roles/datastore.user`), rather than project Owner or Editor.

For the current secret-file deployment, save its JSON key locally as `api/firestore-service-account.json`. This file is ignored by Git. Do not paste it into a README, frontend, issue or chat. If organisation policy prohibits long-lived keys, use a supported workload-identity approach instead of weakening that policy.

## 3. Create the Render service

Use **New → Web Service**, connect the repository and grant Render access only to the intended repository.

| Setting | Value |
| --- | --- |
| Runtime | Docker |
| Region | Frankfurt for the existing service |
| Compute | Free for the current beta |
| Dockerfile | `./Dockerfile` |
| Root directory | Empty; the published repository root is the application root |
| Health-check path | `/health` |
| Automatic deployment | Off for the current manually verified release workflow |

`render.yaml` is an alternative Blueprint configuration and contains no real keys. Startup validates storage; the first deployment cannot succeed until its secret file and database settings are available. Add the missing configuration and redeploy rather than bypassing access controls or using ephemeral SQLite in the cloud.

Set these environment variables:

| Variable | Value |
| --- | --- |
| `APP_ENVIRONMENT` | `beta` |
| `STORAGE_BACKEND` | `firestore` |
| `GOOGLE_CLOUD_PROJECT` | Your Firebase / Google Cloud project ID |
| `FIRESTORE_DATABASE` | `(default)`; optional when using that default |
| `GOOGLE_APPLICATION_CREDENTIALS` | `/etc/secrets/firestore-service-account.json` |
| `STREET_MANAGER_ENABLED` | `true` |
| `BETA_USERNAME` | A test username without a colon |
| `BETA_PASSWORD` | A random password of at least 20 characters |
| `ORS_API_KEY` / `TFL_APP_KEY` | Your navigation credentials |
| `DEEPSEEK_API_KEY` / `GEMINI_API_KEY` | Credentials for the providers you enable |
| `LLM_PROVIDER` | `deepseek`, or another configured provider |
| `DEEPSEEK_MODEL` | This deployment uses `deepseek-flash` |
| `GEMINI_MODEL` | This deployment uses `gemini-3.1-flash-lite` |
| `FIRESTORE_COMPRESS_PAYLOADS` | `false` initially; follow the activation sequence above |

In **Environment → Secret Files**, add `firestore-service-account.json`. Render mounts it under `/etc/secrets/`. Local secrets are excluded from the Docker build context.

`PUBLIC_BASE_URL` defaults to Render's `RENDER_EXTERNAL_URL`. For a custom domain, set the actual HTTPS origin, such as `https://example.com`, without a path, query string or credentials.

## 4. Verify the release

1. Check `/health`. Startup verifies database access and refuses to start with invalid cloud configuration.
2. Confirm the home page requires beta credentials, then check the map, form and model selector after sign-in.
3. Test real place searches, a wheelchair route, a transit journey and a configured model's explanation of current results.
4. Read `/api/street-manager/status` with beta authentication. Check enabled state, subscription confirmations, receipt count and timestamps. A new subscription starts without historical records.
5. Send an unsigned request to the notification endpoint and confirm rejection. Keep signature verification and topic restrictions enabled.
6. Verify persisted data and request limits survive a restart.
7. Observe normal cold-start and SNS retry behaviour if using Free compute. Do not use artificial keepalive traffic to bypass idle sleep.
8. After enabling compression, confirm actual new records use the encoded format and the deployed map/route readers still decode them.

The beta uses HTTP Basic shared credentials rather than individual user accounts. Do not embed the password in a URL.

## 5. Subscribe to Street Manager

Use the [official onboarding form](https://www.manage-roadworks.service.gov.uk/open-data-onboarding), supplying accurate contact details and the public endpoint:

```text
https://your-service.onrender.com/api/street-manager/notifications
```

The default allowlist includes official production Permit, Activity and Section 58 topics. A valid SNS confirmation is automatically confirmed after signature and URL checks. Invalid messages cannot trigger arbitrary confirmation URLs. Verify confirmed subscription states and actual event delivery.

The receiver accepts bodies up to **512 KiB** and acknowledges only after saving. Temporary network/storage failures return **503** for retry. An unparseable inner message is retained. Object ordering uses the event time, not the JSON schema version.

Coverage begins with received notifications. Raw messages retain the subscribed topics' events, while the map and route directory filter to the London query bounds. Nationwide notification volume can consume database quotas even when the website has few users.

## Request limits and provider allowances

Default application limits apply across all beta users:

| Group | Per minute | Per UTC day |
| --- | ---: | ---: |
| Conversation | 4 | 150 |
| Place and route requests combined | 30 | 500 |

Configure these through `BETA_CHAT_PER_MINUTE`, `BETA_CHAT_PER_DAY`, `BETA_NAVIGATION_PER_MINUTE` and `BETA_NAVIGATION_PER_DAY`. They limit application requests, not model tokens, upstream retries or total cost.

Render Free compute sleeps after approximately 15 minutes without inbound traffic and can take around a minute to wake. The local filesystem is ephemeral, and the workspace shares 750 Free-instance hours per month. Workspace upgrades do not remove Free-compute restrictions. See [Render Free-instance documentation](https://render.com/docs/free).

Firestore Standard's documented free allowances include 1 GiB stored data, 50,000 reads/day and 20,000 writes/day for one eligible database per project. An event can generate multiple operations; retries, status reads and usage limits also count. Check [Firestore quotas](https://firebase.google.com/docs/firestore/quotas) before relying on a free tier.

SNS retry exhaustion can cause lost notifications. Higher delivery reliability requires a durable buffer or a consistently available receiver. See [SNS delivery retries](https://docs.aws.amazon.com/sns/latest/dg/sns-message-delivery-retries.html).

## Troubleshooting

| Symptom | What to inspect |
| --- | --- |
| Startup or health failure | Project ID, database existence, secret filename, IAM role and beta-password length |
| Browser works but notifications fail | Correct notification path, database access, upstream connectivity and subscription confirmation |
| 403 | Origin, topic, signature or confirmation-URL validation; retain the checks |
| 503 | Storage failure, disabled receiver or temporary provider unavailability; inspect error-type logs without message bodies |
| 429 | Application allowance or provider quota, according to the response source |
| Map reports unavailable | Check the response's coverage status as well as its HTTP code; verify database reads and retry after recovery |
| Service suspended for bandwidth | Review workspace Billing and the actual suspension notice; compression alone does not lift a suspension |

Receipt, proximity and physical passability are distinct. The site reports nearby recorded concerns and does not claim complete on-site verification or a guaranteed diversion.

## Initialise or backfill the road-event directory

For an existing database containing verified objects, run the administrative backfill with the same cloud project, credentials and database settings:

```sh
uv run --frozen python deploy/backfill_roadworks.py
```

It reads verified `objects`, re-reads the latest object inside each transaction and builds `roadworks_v2` plus the `meta/roadworks_index_v2` completion marker. It is repeatable; older records do not overwrite newer lifecycle state. New notifications maintain the directory automatically, so routine requests do not scan all historical messages.

For a local snapshot test with a separate SQLite database:

```sh
STORAGE_BACKEND=sqlite DATA_PATH=.runtime/roadworks-local.db uv run --frozen python deploy/backfill_roadworks.py --snapshot .runtime/street-manager-snapshot.json
APP_ENVIRONMENT=local STORAGE_BACKEND=sqlite PUBLIC_BASE_URL=http://127.0.0.1:8001 STREET_MANAGER_ENABLED=true DATA_PATH=.runtime/roadworks-local.db uv run --frozen uvicorn london_nav.app:app --host 127.0.0.1 --port 8001
```

Snapshots stay outside Git. `/api/roadworks?bbox=west,south,east,north` returns at most 300 features; `truncated` asks the client to narrow the view. Route analysis checks the directory and reports coverage status, proximity, risk categories and receipt time. Unlocated events, missing ground-leg geometry, read failures and prolonged source silence cannot become an all-clear result.

The directory preserves end-state tombstones to prevent an old permit from reactivating completed work. Each of its 16 shards has a 700 KB logical limit; overflow rejects the notification with a retryable error until capacity is addressed. A directory refresh reads the shards and metadata, normally cached for 120 seconds. Each process has its own cache and operation usage.
