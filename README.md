# London Access

**Conversational accessibility navigation for London.**

Plan a journey around the way you travel. London Access helps wheelchair users and people with reduced mobility describe their needs, compare current routes, understand access information and refine their choices through conversation.

> 中文简介：面向轮椅使用者与行动不便人群的伦敦出行助手，支持对话规划、路线比较与官方道路动态。

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![Status](https://img.shields.io/badge/Status-Live_beta-64748b)

[Live beta](https://london-access-beta.onrender.com/) · [Local setup](#run-locally) · [Configuration](api/README.md) · [Deployment](docs/DEPLOYMENT.md) · [Product plan](docs/PRODUCT_PLAN.md)

The live beta requires a shared test account. Access credentials are provided separately by the maintainer.

![London Access conversation interface in English](docs/interface.png)

*The English conversation interface. Users can also choose Chinese in the language selector.*

## Why London Access

A useful journey recommendation needs more than a start point and a destination. A traveller may want fewer changes today, a shorter connection after leaving a station, or a clear explanation of which access details remain unconfirmed.

London Access keeps the conversation, route form and map connected. The assistant can ask for missing information, carry preferences across messages and explain the options returned by the routing services. Recommendations use the current route evidence, with missing information kept visible.

## Current capabilities

| Capability | What the beta does |
| --- | --- |
| Four travel modes | Wheelchair, walking, public transport, and taxi / ride-hail driving references |
| Place confirmation | London place search, map selection and the browser's current-location control |
| Conversational planning | Understand journey requests, ask follow-up questions and retain session preferences |
| Preference changes | Prioritise fewer transfers, less connecting travel or shorter time; apply explicit distance and transfer limits |
| Route explanations | Compare current journey time, connections, transfers and reported access risks |
| Route selection | Apply a candidate to the page and map when the user explicitly selects or accepts it |
| Public transport | TfL step-free journey requests, station facility records and disruption checks |
| Model selection | DeepSeek, Gemini and a basic assistant; an optional OpenAI adapter when configured |
| Road updates | Verify and store official Street Manager notifications; show current events and the next seven days |
| Roadworks analysis | Check events within 40 m of relevant route segments, account for event timing and include findings in comparisons |
| English and Chinese | Switch interface language while retaining places, preferences and the current journey |
| Beta access controls | Shared access credentials, persistent request limits and a separately verified notification endpoint |

Taxi mode provides a driving reference. It does not book a vehicle, quote a fare or confirm an available wheelchair space. Nearby roadworks indicate a possible concern; the beta does not guarantee a passable diversion.

## How the assistant helps

An illustrative conversation:

```text
You: I want to go from Waterloo to the British Museum.
     Pushing my wheelchair feels tiring today.
Assistant: Clarifies the travel mode and connection preferences,
           then helps confirm the exact places.

You: Prioritise fewer changes and keep connecting travel below 500 metres.
Assistant: Updates the preferences and compares the returned candidates.
           Missing distance information remains unconfirmed.

You: Why is the second option better for me?
Assistant: Explains the current options using their connections,
           transfers, journey times and available station information.

You: Choose the option with the fewest transfers.
Assistant: Selects the corresponding candidate and updates the map.
```

This describes the interaction rather than a recorded journey. The model interprets needs and helps select relevant evidence. Route geometry, measurements and candidate eligibility come from navigation services and backend validation.

```mermaid
flowchart LR
    Need[Describe your needs] --> Clarify[Confirm places and preferences]
    Clarify --> Search[Query navigation services]
    Search --> Check[Check current route evidence]
    Check --> Explain[Compare and explain options]
    Explain --> Choose[Choose a route]
    Choose --> Refresh[Recheck before travelling]
    Explain -->|Refine preferences| Clarify
```

## Near-real-time road information

Street Manager publishes notifications when relevant records change, including work starts, work stops, permit changes and traffic-management updates. London Access subscribes to the official Permit, Activity and Section 58 topics. See the [DfT open-data documentation](https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/).

The **Road updates** layer shows event geometry, timing, source information and available footway details. Route results also provide a textual impact summary. Section 58 records describe restrictions on future excavation; they are not treated as road closures.

```mermaid
flowchart LR
    Source[Street Manager record update] --> SNS[AWS SNS notification]
    SNS --> Verify[Verify signature and topic]
    Verify --> Store[Persist event and latest object]
    Store --> Index[Update London event directory]
    Index --> Map[Map layer]
    Index --> Routes[Route proximity checks]
    Routes --> Advice[Evidence for the assistant]
```

- The visible map checks for updates every **60 seconds**; the server caches its event directory for up to **120 seconds**.
- New notifications do not silently change the selected route. Use **Reanalyse route** or request a fresh journey to update the analysis.
- Wheelchair and walking routes are checked along their geometry. Transit checks cover walking and bus legs; taxi checks also include the chosen start and destination.
- Coverage is limited to received events since subscription. No matching event does not establish that a road has been checked on site.
- Missing geometry, unavailable storage, incomplete subscriptions and more than 24 hours without a notification are represented as coverage limitations.

> 中文说明：这是官方记录更新后的近实时推送。地图刷新、缓存、上报时间与服务重试都会产生延迟；数据不能证明现场通行宽度或完整无障碍条件。

## English and Chinese

Use the language selector at the top of the page. The browser remembers the choice. Controls, route explanations and new assistant replies use the selected language; changing language preserves places, routes, preferences and conversation history.

Existing messages, place names, map labels and original transport announcements retain their source text. Switching language does not trigger an additional model call or route query.

## Architecture and technology

```mermaid
flowchart LR
    Browser[Browser: conversation, form and map] --> API[FastAPI application]
    Browser --> Tiles[OpenStreetMap tiles]
    API --> ORS[openrouteservice]
    API --> TfL[TfL Journey and StopPoint]
    API --> Model[Selected language model]
    API --> Storage[SQLite locally / Firestore in the cloud]
    SNS[Street Manager via AWS SNS] --> Receiver[Verified HTTPS receiver]
    Receiver --> Storage
```

| Layer | Technology and responsibility |
| --- | --- |
| Interface | HTML, CSS and vanilla JavaScript; no Node.js build step for the website |
| Map | Leaflet 1.9.4 with OpenStreetMap tiles |
| Backend | Python 3.12, FastAPI and Uvicorn |
| Navigation | httpx, openrouteservice routing/geocoding, TfL Journey and StopPoint |
| Conversation | DeepSeek, Gemini, optional OpenAI, structured outputs and a local fallback |
| Configuration | Pydantic, pydantic-settings and environment variables |
| Notification verification | cryptography and AWS SNS RSA signatures |
| Persistence | SQLite locally; Firestore Standard in the deployed beta |
| Spatial analysis | pyproj for coordinate conversion; Shapely for geometry and proximity checks |
| Delivery | uv, pytest, frontend DOM tests, Docker and Render |

The page entry point is [`src/london_nav/static/index.html`](src/london_nav/static/index.html). FastAPI serves the page, static assets and API from one service.

## Run locally

Install Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root:

```sh
uv sync --frozen
cp .env.example api/.env
```

Edit `api/.env` with your own credentials, then start the server:

```sh
uv run --frozen uvicorn london_nav.app:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On macOS, `start.command` is also available. Restart the server after changing configuration.

| Variable | Purpose |
| --- | --- |
| `ORS_API_KEY` | Place search and wheelchair, walking and driving routes |
| `TFL_APP_KEY` | Public transport journeys and station information |
| `DEEPSEEK_API_KEY` / `GEMINI_API_KEY` | Enable the corresponding conversational model |
| `LLM_PROVIDER` | Default provider; `local` selects the basic assistant |
| `STREET_MANAGER_ENABLED` | Enable the notification receiver; defaults to `false` |
| `STORAGE_BACKEND` | `sqlite` or `firestore` |
| `FIRESTORE_COMPRESS_PAYLOADS` | Opt into compressed cloud writes after compatible readers are deployed |

The basic assistant works without a model key. Real routes require the relevant navigation credentials. See the [configuration guide](api/README.md) for all supported settings.

> 中文提示：将 `.env.example` 复制为 `api/.env` 后填写自己的密钥。真实密钥和服务账号文件不随 Git 仓库分发。

## Street Manager integration

| Endpoint | Purpose |
| --- | --- |
| `POST /api/street-manager/notifications` | Receive and verify official SNS messages |
| `GET /api/street-manager/status` | Inspect receipt and subscription status; beta authentication is required in the cloud |
| `GET /api/roadworks?bbox=west,south,east,north` | Read the map layer for a bounding box |

Only allowlisted official production topics are accepted. Subscription confirmations and notifications are processed after signature verification. Duplicate delivery does not increment the event count twice. Objects are updated by `event_time`; the source `version` is retained as schema metadata.

Unparsed notifications retain their original message for inspection. Temporary storage failures return retryable errors. Receipt, route matching and verified physical accessibility are separate kinds of evidence.

Register through [Street Manager Open Data onboarding](https://www.manage-roadworks.service.gov.uk/open-data-onboarding) after deploying a reachable HTTPS receiver. A local `127.0.0.1` address cannot receive the official feed.

## Deployment and transfer efficiency

The beta runs on **Render**, with **Firestore** for persistent data. As of **11 November 2026**, the deployed application is live, all three Street Manager subscriptions are confirmed, and HTTP gzip plus compressed Firestore writes are enabled. Render remains on a **Hobby workspace with a Free compute instance**, with a payment method for usage beyond included allowances.

Recent production checks covered a Westminster–London Eye wheelchair route, Westminster–Stratford transit options, DeepSeek analysis and map events. Measured samples reduced the main script transfer by about **67%**, the map response by about **85%**, and updated Firestore directory payloads by about **74%**. These are payload measurements, not a promise of the same reduction in a monthly bill.

Free compute still sleeps when idle. Recovery checks observed some notification retries and a temporary map-read timeout; a later check succeeded. See the [deployment guide](docs/DEPLOYMENT.md) for activation order, rollback compatibility, access controls and validation, and [hosting options](docs/HOSTING_OPTIONS.md) for alternatives.

## Development and testing

```sh
uv sync --frozen --extra dev
uv run --frozen --extra dev pytest -q
```

Backend tests cover routing, conversation state, model failures and retries, route selection, real RSA signatures, duplicate/out-of-order notifications, spatial checks, access controls and transfer compression. Firestore tests use the real Python SDK with a local gRPC test service; separate cloud checks are still needed.

Frontend tests require Node.js 24+ and pnpm. These tools are only needed for development tests, not for serving the site.

```sh
pnpm install --frozen-lockfile
pnpm test
```

The last full application regression run for the transfer-optimization release passed **344 backend tests and 14 frontend tests**. Documentation updates are checked separately for links, diagrams and screenshots.

## Repository layout

```text
src/london_nav/
├── app.py                 # Page and API entry points
├── dialogue.py            # Model adapters and conversational planning
├── decision_support.py    # Current route comparisons and choices
├── transport.py           # TfL journeys and station checks
├── ors.py                 # ORS places and road routes
├── roadworks.py           # Event geometry, lifecycle and route impacts
├── street_manager.py      # Notification ingestion and deduplication
├── sns.py                 # Signature checks and subscription confirmation
├── storage.py             # SQLite / Firestore transactions
├── storage_codec.py       # Versioned cloud payload compression
├── compression.py         # Negotiated HTTP gzip
├── deployment.py          # Beta authentication and request limits
└── static/                # Page, styles, interaction and map assets
tests/                     # Backend and frontend tests
deploy/                    # Cloud startup and database configuration
docs/                      # Product plan, deployment and illustrations
api/                       # Configuration guide; real keys stay untracked
Dockerfile
render.yaml
.env.example
pyproject.toml
uv.lock
```

## Data and privacy

Credentials are read by the server. Environment files, service-account JSON, local databases, logs and runtime folders are excluded from publication. The beta uses shared HTTP Basic credentials and request limits; it is not a full user-account system.

Place queries and route coordinates are sent to the relevant navigation provider. When a model is selected, conversation content and necessary route summaries are sent to that provider. The browser requests map tiles directly from OpenStreetMap. Journey context is cached briefly in the application instance; a refresh or restart may require a new query.

## Roadmap and current limits

- [x] Four travel modes with linked conversation, form and map state.
- [x] Continuing preferences, current-route explanations and explicit route selection.
- [x] Verified Street Manager ingestion and persistent storage.
- [x] Render beta deployment and confirmed official subscriptions.
- [x] London event filtering, lifecycle handling and route proximity analysis.
- [x] English / Chinese interface and transfer compression.
- [ ] Historical coverage reconciliation and more reliable event delivery under load.
- [ ] Better evidence for entrances, lift locations and suitable drop-off connections.
- [ ] Field validation, accessibility testing and feedback from wheelchair users.

Step-free query conditions are not an on-site access inspection. Live crowding, precise usable footway width, the nearest working lift and available wheelchair vehicle spaces are not comprehensively covered. Missing evidence remains unknown. Detailed priorities and acceptance criteria are in the [product plan](docs/PRODUCT_PLAN.md).

## Data sources and acknowledgements

- [OpenStreetMap](https://www.openstreetmap.org/copyright): map data and tiles; © OpenStreetMap contributors.
- [Leaflet](https://leafletjs.com/): map interface; bundled third-party licence notices are retained.
- [openrouteservice](https://openrouteservice.org/): place search and road routes.
- [Transport for London](https://tfl.gov.uk/info-for/open-data-users/): journeys, station facilities and disruptions.
- [DfT Street Manager](https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/): official roadworks event notifications.
- [Accessipath](https://github.com/AdamTabakov/Accessipath): a reference for project presentation and communicating accessibility information; this repository documents its own implementation and scope.
