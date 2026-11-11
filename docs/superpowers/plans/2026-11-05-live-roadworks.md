# Live Roadworks Implementation Plan

> Execute inline with superpowers:executing-plans and test-driven-development. User authorized local implementation, validation, GitHub update and Render deployment.

**Goal:** Integrate received Street Manager events into map, route comparison and conversational evidence.
**Architecture:** Transactionally maintain 16 bounded London directory shards from verified current objects. Cache a directory snapshot for 120 seconds, filter lifecycle/time, and perform geometric proximity checks before server-owned route summaries. The UI polls a read-only map endpoint without requesting new routes or model responses.
**Tech Stack:** Python 3.12, FastAPI, Shapely, pyproj, SQLite/Firestore, Leaflet, vanilla JavaScript.
**Spec:** ../specs/2026-11-05-live-roadworks-design.md

## Global Constraints
- Retain English/Chinese UI, free hosting, existing secrets and original development history.
- Only use verified received events; nearby does not prove a route is blocked.
- Radius 40 m; map horizon seven days; directory cache 120 s; visible-page polling 60 s.
- No fabricated route facts or added authorship labels; no credentials or local event snapshots in Git.

## Review Focus
- Old events, revoked permits, missing dates, reverted lifecycle events and expired proposed finish times.
- Geometry crossing a viewport without a vertex inside it; BNG axis order; unsupported coordinates.
- Underground routes beneath street works; missing ground-leg geometry stays unknown.
- Catalog failure or overflow must not become an all-clear or stale recommendation.
- Unsafe external text, language switching, overlapping asynchronous map/route responses and hidden tabs.

## Task 1: Event directory and spatial facts
Files: roadworks.py (new), street_manager.py, storage.py, tests/test_roadworks.py, tests/test_street_manager.py.
Interface: project_event(event), shard_key(event), update_shard(before, event); Roadworks.snapshot(), .map_data(bounds), .assess(routes); store.scan(namespace).
- [x] Write failing lifecycle, conversion, proximity, transaction ordering and outage tests; run pytest tests/test_roadworks.py.
- [x] Implement projections, bounded shards, cache, explicit coverage and map/route data, with pyproj/Shapely locked dependencies.
- [x] Test projections against real snapshot locally; preserve raw verified objects; add idempotent backfill command.
- [x] Run backend regression suite.

## Task 2: Navigation and assistant integration
Files: app.py, transport.py, journey_analysis.py, assistant_actions.py, decision_support.py, dialogue.py, locale_en.json; route/assistant tests.
Interface: route.roadworks contains status, impacts, counts, notes and source metadata; summaries preserve these facts for comparison and evidence_catalog.
- [x] Write failing tests for affecting recommendation, transit segment scope and roadworks conversation responses.
- [x] Enrich both single-mode and multimodal route responses before context creation; expose validated bbox map endpoint.
- [x] Update assistant evidence and data scope messages, preserving explicit priorities and unknown states.
- [x] Run complete backend suite.

## Task 3: Map and local acceptance
Files: static/roadworks.js (new), app.js, index.html, styles.css, i18n.js; tests/frontend/roadworks.test.cjs.
- [x] Write failing DOM tests for safe popups, language switching, toggling, failures and request races.
- [x] Add map layer, compact legend, popup, refresh status and route impact summary, with textual access independent of map tiles.
- [x] Run frontend and backend suites; browser-check desktop/mobile using actual received data and actual routing; verify assistant evidence.

## Task 4: Release
Files: docs/DEPLOYMENT.md, README.md, release checkout.
- [x] Independently review full feature; fix material findings with regression coverage.
- [x] Sync only intended release files; verify secrets excluded; commit/push to london-access main.
- [x] Deploy exact commit to Render, backfill preexisting received objects, verify health, data/map endpoint, route risk facts and chat on deployed site.
- [x] Record commit, deployment status, tests and residual data coverage limits.

## Local acceptance — 2026-11-05

335 backend and 14 frontend tests passed. Real ORS Hadley Street to Camden Town: 1,055.8 m; reported footway diversion 11 m from route. DeepSeek cited this current event. Browser verified route details, map popups and English switching. Firestore scan pagination verified with 487 real objects; local directory holds 33 visible current/seven-day events from the refreshed snapshot.

Independent review found seven material edge cases; regression tests reproduced and now cover unlocated geometry, completed-work resurrection, source silence, BST dates, multi-leg severity, taxi endpoints and reverted starts. Date-only display precision was also corrected. Latest-work tombstones are retained; directory capacity fails explicitly rather than dropping lifecycle state. No deferred review findings.

## Publication record

Released to GitHub and Render as `a689895` on 5 November 2026. The current deployment and subsequent transfer optimization are documented in [DEPLOYMENT.md](../../DEPLOYMENT.md).
