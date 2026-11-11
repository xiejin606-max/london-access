# Street Manager road-event integration

**Design date:** 5 November 2026. The feature described here has since shipped; see the [deployment guide](../../DEPLOYMENT.md) for current operating status.

## Goal

Show real official road events in the existing London accessibility navigator and analyse their relevance to current routes and user preferences. Validate locally before updating GitHub and Render. Retain FastAPI, Leaflet, SQLite/Firestore and English/Chinese switching without adding a paid service for this feature.

## Approach

Use a server-maintained event directory, spatial matching and a frontend map layer. The verified receiver projects the latest objects within the London query bounds into directory shards. Queries use a cached directory, filter event lifecycle and time, then assess proximity to routes. Map markers alone do not provide route analysis; querying the entire nationwide history on each request would consume unnecessary database operations.

- Convert British National Grid coordinates to WGS84 and preserve point, line and polygon geometry. Display current events and the next seven days. Treat Section 58 separately as an excavation restriction, not a road closure.
- Do not show completed, cancelled, revoked or expired planned works as currently active. Mark missing timing/status explicitly. Work that started but passed its expected end remains awaiting an update rather than presumed passable.
- Use a 40 m proximity radius. Proximity identifies a concern; it does not establish that the same footway is blocked. Check full walking/wheelchair geometry, walking/bus transit legs and taxi endpoints without claiming a verified stopping place.
- Balanced and wheelchair priorities consider reported route risks before the existing comparison metrics. Preserve an explicitly selected transfers/distance/time priority, using risk as a secondary factor. Supply the evidence to the assistant without claiming a successful diversion from proximity alone.
- Provide a layer toggle, legend, update time, event details and a route-impact summary. Check the visible map every 60 seconds and cache the server directory for at most 120 seconds. Layer updates do not call paid models/routing providers or silently change the selected route; offer reanalysis when appropriate.
- Coverage is limited to received events since subscription. Read failures, unconfirmed subscriptions, incomplete initialisation and truncation must remain coverage limitations, not empty-road assurances.
- Keep original notifications, secrets and subscription tokens out of maps and model context. Treat event text as untrusted data, render it through `textContent`, and restrict model decisions to server-held facts.

## Acceptance

Validate a real cloud snapshot in an independent local SQLite database. Cover temporal/spatial behaviour, lifecycle changes, underground versus ground segments, failure states and both interface languages. Check markers, option switching, popups and conversational analysis before publishing the intended files and deploying the same commit.

Backfill previously received objects into the spatial directory once. Subsequent verified notifications maintain the directory transactionally.
