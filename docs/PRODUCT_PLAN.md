# London Access product plan

**Scope:** London accessibility navigation. **Current review:** 11 November 2026. This document preserves the original October product requirements and separates delivered capabilities from future work.

> 中文说明：本规划以英文为主，区分已交付功能与后续路线图。已上线不等于现场通行条件已全部核实。

## 1. Product goal

Help wheelchair users and people with reduced mobility move from a natural-language request to a considered journey choice: confirm places, query real routes, understand connections and access evidence, adjust preferences and recheck before departure.

Success means completing the following flow in one connected interface:

```mermaid
flowchart LR
    A[Describe needs] --> B[Confirm places]
    B --> C[Review real options]
    C --> D[Adjust constraints]
    D --> E[Understand trade-offs]
    E --> F[Select a journey]
    F --> G[Recheck before departure]
```

The interface should stay simple and professional. Facts should be traceable, unknown information explicit, and model inferences should never serve as proof of physical access.

## 2. User requirements

- **Area and sources:** London; prioritise official and open data without requiring users to collect their own road dataset.
- **Travel modes:** separate wheelchair, walking, public transport and taxi / ride-hail choices. Transit combines connections and vehicle legs.
- **Access concerns:** steps, gradients, width, kerbs, station lift disruptions, interchanges and the final connection after alighting, with clear evidence coverage.
- **Conversation:** change endpoints, modes and preferences; compare current options; explain recommendations; select a journey; guide users to actual page controls.
- **Interface:** a restrained chat-first layout with a map and form. Keep technical implementation detail out of the main travel flow.
- **Credentials:** read provider keys on the server and keep them out of the frontend and repository.
- **Actions:** route references do not authorise booking a vehicle or making a payment. The deployed beta uses shared access credentials.

## 3. Delivered scope

| Area | Current implementation | Remaining boundary |
| --- | --- | --- |
| Journey planning | Four modes, exact-place confirmation and map/form/chat synchronisation | Provider coverage and physical access need validation |
| Continuing preferences | Priorities, explicit connection-distance and transfer limits, individual clearing | No implicit relaxation of a user's hard constraint |
| Current-route advice | Itinerary, risks, comparisons, explanations and explicit selection | Explanations use the current server-held route context |
| Model assistance | Structured need analysis, clarification and evidence selection; basic fallback | Models cannot invent route geometry, distances or facility status |
| Cross-mode comparison | Wheelchair, transit and taxi references, with partial-success handling | No live vehicle supply, booking or taxi fare |
| Road events | Verified Street Manager subscriptions, London filtering, lifecycle and proximity checks, map layer | Incomplete historical coverage; no guaranteed automatic diversion |
| Languages | English and Chinese controls, new responses and preserved session state | Source names, announcements and existing messages retain their text |
| Deployment | Password-protected Render beta with Firestore | Free-compute sleep and intermittent recovery-time delays |
| Transfer efficiency | Negotiated HTTP gzip and versioned Firestore compression | Database operations and provider quotas remain separate |

## 4. Original assistant upgrade: requirements and acceptance

The 15 October baseline had 127 passing tests and already supported place search, four modes, station-disruption checks, route selection and basic continuing preferences. The next upgrade addressed six gaps:

| ID | Priority | Feature | Acceptance criteria |
| --- | --- | --- | --- |
| F01 | P0 | Interpret preferences correctly | “I would prefer fewer changes” sets a soft priority, not a zero-transfer limit. Cancelling an inactive priority does not change other settings. Recognised negations do not execute the negated action. |
| F02 | P1 | Explain an itinerary and its concerns | Use only current legs, times, announcements and missing evidence. Questions about an option do not select it. Invalid option numbers receive no invented answer. |
| F03 | P1 | Recheck before departure | Preserve confirmed places, mode and preferences while querying routes and station information again. Distinguish a failed refresh from current results. |
| F04 | P1 | View and edit preferences | Conversation and the collapsed editor agree. Limits can be removed separately. No solution does not silently relax constraints. New journey resets the state. |
| F05 | P1 | Explain capabilities and missing data | Describe implemented controls and available evidence. For crowding, roadworks or lift questions, offer a valid next action and keep missing data unknown. |
| F06 | P0 | Keep freshness and selection consistent | Route context expires after 15 minutes. Expired advice cannot be accepted; offer a refresh. Clear previous candidates on a new query and reject out-of-order responses. Expiry does not trigger continuous provider calls. |

All six were delivered in the original upgrade. Historical acceptance recorded 150 passing tests, actual TfL/Gemini checks and a 390 px mobile layout without horizontal overflow. These are dated milestones rather than claims that every later provider request succeeds.

## 5. Interaction rules

Keep the conversation input, four mode controls, current options and map as the primary flow. Show itinerary, concerns and refresh actions only when relevant. Keep preference editing collapsed until requested.

A question explains an option. An explicit selection or acceptance changes the chosen option. A refresh is a user-requested query, not continuous journey monitoring. Ambiguous places still require choosing an exact result.

When no option is eligible, explain the available evidence: a distance limit, missing measurements, an unavailable service or no returned journey. Offer preference editing or a new query without silently switching mode or weakening a limit.

## 6. Agent architecture

Use **interpret → validate → query tools → explain evidence → update the interface**. The language model handles nuanced language and selects permitted criteria, evidence and useful follow-up questions. The backend owns candidate indices, measurements, eligibility and route facts. Common controls and the basic assistant remain usable when a model is unavailable.

The route-context store holds up to 100 short-lived contexts, each with a random identifier and a 15-minute lifetime. Summaries have bounded legs, notices and query timestamps. The model receives relevant summaries rather than secrets or full route geometry. Both browser and server check expiry; the browser also checks request ordering.

The implementation keeps FastAPI and vanilla JavaScript, with separate assistant-action and decision-support modules. This keeps the logic close to the existing validated route state.

## 7. Decision-support increment: 18 October 2026

| Capability | Implementation | Boundary |
| --- | --- | --- |
| Cross-mode comparison | Query wheelchair, transit and taxi references; retain up to three candidates per mode and show successful modes if another fails | No booking, live vehicle supply, fare or precise accessible stopping point |
| Need analysis | Interpret fatigue, reluctance to board repeatedly and time pressure; ask when goals conflict | The model selects criteria and evidence, not new route facts |
| Continuing references | Carry the last eight messages, bounded to 1,000 characters each, to interpret references such as “the former” | Current places, preferences and valid routes take precedence over history |
| Evidence explanations | Explain benefits, drawbacks and unknowns using server-provided evidence identifiers | No invented distances, facilities or option numbers |
| Actionable suggestions | Apply a priority or chosen recommendation when accepted | A temporary comparison does not silently alter preferences or the route |
| Comparable time | Include pre-departure waiting for transit; identify driving-only taxi times | Missing departure or vehicle-wait evidence prevents an unsupported fastest-mode claim |

A cross-mode request starts at most three mode groups, with additional TfL station checks as needed. Model analysis is bounded per conversational turn; ordinary controls remain local. Failures preserve the form, retry action and basic analysis.

The 18 October integration attempt encountered DNS/connection timeouts before TfL, ORS and Gemini could connect. Its local acceptance therefore did not establish live connectivity. Later release checks are recorded separately below. Simulated routes are not presented as live production results.

## 8. Roadmap and dependencies

| Milestone | Progress | Next dependency or acceptance gate |
| --- | --- | --- |
| R2: Dynamic road events | Official ingestion, London filtering, map display and route proximity delivered | Reconcile historical gaps, improve delivery under load and validate footway impact before claiming a diversion |
| R3: Final-connection accuracy | Partial station/facility evidence available | Licensed, located entrances, lifts, kerbs and stopping points; traversable connections rather than straight-line distance |
| R4: Cross-mode decisions | Basic comparisons and conversational trade-offs delivered | Better comparable waiting times, vehicle availability and costs before making stronger claims |
| R5: Arrivals and personal settings | Future work | Fresh arrival predictions, explicit profile save/delete controls, browser permission and fallback for voice |
| R6: Public beta | Render, HTTPS, shared access, limits, secrets and health checks delivered | More reliable receipt, accessibility testing, feedback and a sustainable operating budget |

## 9. Data sources

- **openrouteservice:** place search and wheelchair, walking and driving routes.
- [TfL Unified API](https://tfl.gov.uk/info-for/open-data-users/unified-api): journeys, stops, facilities and disruptions; interpret results with their query time.
- [Street Manager](https://department-for-transport-streetmanager.github.io/street-manager-docs/open-data/): near-real-time notifications of reported changes. The live beta has confirmed subscriptions; a new deployment must onboard its own receiver.
- **Still incomplete:** precise working-lift locations, accessible entrances, live crowding, available wheelchair spaces and usable footway width. These are not advertised as verified capabilities.

## 10. Validation and release criteria

Use behaviour-focused regression cases for commands versus questions, negation, soft/hard preferences, unknown values, invalid option numbers, expired contexts, model failures and out-of-order responses. Validate representative public landmarks with real providers and check the conversation → map → preference editing → refresh flow in a browser, including keyboard and mobile behaviour.

Release criteria are passing relevant checks, resolved material findings, no credentials in commits, matching documentation and UI capabilities, and a usable recovery path when a provider fails. Software tests do not validate physical road conditions.

Important regression details from the original review:

- Apply combined preference changes before a requested refresh; preserve other edits when one preference is cancelled.
- Reject out-of-range option numbers rather than truncating them into an existing option.
- Preserve individual stop IDs and distinguish station-level static facilities from a specific stop/platform.
- Prioritise journey and stop-diversion notices in summaries so static facilities do not hide them.

## 11. Release evidence

| Date | Milestone | Evidence and limits |
| --- | --- | --- |
| 15 October 2026 | Initial audit | 127 baseline tests passed |
| October assistant upgrade | F01–F06 complete | 150 tests, independent review fixes and browser/mobile acceptance recorded |
| 18 October 2026 | Basic cross-mode decision support | Local checks completed; that day's live-provider attempt was blocked by connection failures |
| 5 November 2026 | Live roadworks release | 335 backend and 14 frontend tests; actual roadworks matched to a route and cited by DeepSeek; deployed with official subscriptions |
| 11 November 2026 | Transfer optimization and service recovery | 344 backend and 14 frontend tests for the release; real wheelchair/transit/model checks; compressed writes enabled after compatible readers were deployed |

The latest deployment observed approximately 74% smaller payloads in five updated Firestore directory shards and approximately 85% less transfer for a sampled map response. Some notifications retried and a map read briefly timed out during recovery. Continue treating delivery continuity and complete historical coverage as work to verify, not completed guarantees.
