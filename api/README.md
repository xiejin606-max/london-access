# API and environment configuration

Create `api/.env` by copying the repository's `.env.example`, then enter your own credentials. On macOS, **Command + Shift + .** reveals hidden files in Finder. Save changes and restart the server.

Real credentials are excluded from Git. Environment variables take precedence over files. If both a root `.env` and `api/.env` exist, `api/.env` takes precedence over the root file.

> 中文提示：这里说明配置方法，真实密钥保存在隐藏的 `api/.env` 中，不会上传 GitHub。

## Configuration reference

| Variable | Purpose | Notes |
| --- | --- | --- |
| `ORS_API_KEY` | openrouteservice geocoding and wheelchair, walking and driving routes | Required for those navigation requests |
| `TFL_APP_KEY` | TfL Unified API | Used for journeys, facilities and disruptions |
| `DEEPSEEK_API_KEY` | DeepSeek conversation and route analysis | Enables the DeepSeek choice |
| `DEEPSEEK_MODEL` | DeepSeek API model identifier | This deployment uses `deepseek-flash` |
| `GEMINI_API_KEY` | Google Gemini conversation and analysis | Enables Gemini when a model is configured |
| `GEMINI_MODEL` | Gemini API model identifier | This deployment uses `gemini-3.1-flash-lite` |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | Optional OpenAI adapter | Configure both to enable it |
| `LLM_PROVIDER` | Default provider | `deepseek`, `gemini`, `openai`, `auto` or `local` |
| `LLM_MODEL` | Compatibility setting for earlier single-model configurations | Prefer the provider-specific model fields |
| `STORAGE_BACKEND` | Storage implementation | `sqlite` locally; `firestore` for cloud deployment |
| `DATA_PATH` | Local SQLite file | Defaults to `.runtime/navigation.db` |
| `PUBLIC_BASE_URL` | Public HTTPS origin | Render can supply this through `RENDER_EXTERNAL_URL` |
| `STREET_MANAGER_ENABLED` | Enable the SNS receiver and road-event analysis | Defaults to `false` |
| `STREET_MANAGER_ALLOWED_TOPICS` | Optional comma-separated subset of official DfT production topics | Arbitrary third-party topics are rejected |
| `GOOGLE_CLOUD_PROJECT` | Project containing Firestore | Required with Firestore storage |
| `FIRESTORE_DATABASE` | Firestore database ID | Defaults to `(default)` |
| `GOOGLE_APPLICATION_CREDENTIALS` | Service-account JSON path | Use the hosting platform's secret-file path |
| `FIRESTORE_COMPRESS_PAYLOADS` | Compress eligible Firestore payloads | Defaults to `false`; upgrade every reader before enabling |
| `APP_ENVIRONMENT` | Application environment | `local` or `beta`; cloud deployment requires `beta` |
| `BETA_USERNAME` / `BETA_PASSWORD` | Shared beta access credentials | Password must contain at least 20 characters |
| `BETA_CHAT_PER_MINUTE` / `BETA_CHAT_PER_DAY` | Shared chat request allowance | Defaults: 4 per minute and 150 per UTC day |
| `BETA_NAVIGATION_PER_MINUTE` / `BETA_NAVIGATION_PER_DAY` | Shared place and route request allowance | Defaults: 30 per minute and 500 per UTC day |

The reference values above describe this application's configuration. Model availability and prices can change; check the provider's current model catalogue before using a different identifier. See the [DeepSeek API documentation](https://api-docs.deepseek.com/) and [Gemini API documentation](https://ai.google.dev/gemini-api/docs).

`TFL_APP_ID` is not currently consumed by this application. Its TfL requests use `TFL_APP_KEY`.

## Selecting a conversational model

The compact model menu beneath the chat input offers the configured providers and the basic assistant. The browser saves the model choice. Conversation history remains in the current page; switching models preserves places, routes and preferences and cancels an in-progress reply.

Subsequent messages use the selected model. A provider failure falls back to the basic assistant with a notice; it does not silently switch to another paid provider. The DeepSeek adapter uses non-thinking mode for structured intent extraction. Navigation services and backend validation remain the sources of route facts.

## Public transport data

Register or manage access in the [TfL API Portal](https://api-portal.tfl.gov.uk/). The application uses Journey and StopPoint with the configured key; it does not require a separate bus-only key for these calls.

Transit requests use step-free and reduced-walking parameters and check disruptions at boarding, interchange and alighting stops. Static facility descriptions are kept distinct from live disruption evidence. A lift listed at a station is not proof that a specific entrance-to-platform path is currently usable.

## Street Manager data

Street Manager uses **AWS SNS event subscriptions**, rather than a generic API key entered into this file.

1. Deploy a public HTTPS receiver and validate its storage and signature checks.
2. Use the [official onboarding form](https://www.manage-roadworks.service.gov.uk/open-data-onboarding) to register the endpoint with your accurate contact details.
3. Set `STREET_MANAGER_ENABLED=true`. Use the default official topics or configure a supported subset.
4. Confirm the subscriptions. The receiver automatically follows a valid confirmation URL after checking its topic, signature and destination.
5. Inspect `/api/street-manager/status` and verify real notifications and map updates.

The endpoint is `POST /api/street-manager/notifications`. Do not submit `127.0.0.1` as the public endpoint. All three official subscriptions are confirmed for the deployed project, and route/map integration is implemented. A new deployment still needs its own onboarding and verification.

See the [official event specification](https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/) and the [deployment guide](../docs/DEPLOYMENT.md). Events describe reported location, timing, lifecycle and traffic management. They do not establish the usable width of a footway. The current implementation checks proximity; verified automatic diversions remain future work.

## Entrances, lifts and drop-off information

The [TfL open-data catalogue](https://tfl.gov.uk/info-for/open-data-users/our-open-data) and [accessible journey guidance](https://tfl.gov.uk/transport-accessibility/plan-an-accessible-journey) are starting points for additional sources.

Some StopPoint responses contain facility and entrance information. These records alone cannot identify the nearest working lift, a legal accessible stopping point or the proportion of nearby streets that a wheelchair user can traverse. Those features need coordinates, platform/direction associations and reliable information about ramps, kerbs and widths.

Taxi mode currently offers a driving reference and prompts for pickup/drop-off confirmation. It does not book a trip, retrieve fares or verify vehicle availability.
