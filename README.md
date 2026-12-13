# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver pick the safest route based on **weather, load weight and travel time**.

Given an origin, a destination, a departure time and a load weight, the app:

- generates **3 truck route options** (TomTom Routing, truck mode);
- samples the weather every **10 / 25 / 50 miles** at the truck's **estimated arrival time** at each checkpoint (Open-Meteo);
- classifies each checkpoint with the wind / rain / snow and load-weight risk rules;
- **recommends** the best route (fewest No-Travel, Severe and High miles, then lowest average risk, then shortest time) and explains why;
- shows routes, checkpoints, risk levels, ETAs and summaries on a map, plus a **weather heatmap** along the corridor with a **0–48 h forecast slider**.

<!-- The live app and the video walkthrough are linked here with the v1.0.0 release. -->

## Contents

- [How it works](#how-it-works) · [Project structure](#project-structure)
- [Risk rules and boundary decisions](#risk-rules-and-boundary-decisions)
- [Routes, checkpoints and timing](#routes-checkpoints-and-timing) · [Weather, scoring and recommendation](#weather-scoring-and-recommendation) · [API](#api)
- [Map](#map) · [Route panel](#route-panel) · [Demo storm](#demo-storm) · [Performance](#performance)
- [Tests and CI](#tests-and-ci) · [Local setup](#local-setup) · [Deployment](#deployment)
- [Limitations and trade-offs](#limitations-and-trade-offs) · [Development workflow](#development-workflow) · [AI assistance](#ai-assistance)

## How it works

```mermaid
flowchart LR
    UI["React app<br/>form, route panel, map"] -- "POST /api/trips/plan<br/>GET /api/geocode" --> API["Django API<br/>planner"]
    API -- "truck routes, places" --> TT[("TomTom")]
    API -- "hourly forecasts" --> OM[("Open-Meteo")]
    API -- "forecasts, searches,<br/>rate-limit counts" --> C[("Redis or memory")]
```

One `POST /api/trips/plan` does all the work on the server:

1. **Routes.** TomTom returns up to three truck routes for the gross weight and the departure time.
2. **Timeline.** Each route gets TomTom's traffic-aware travel time along the road. Hours-of-service stops are added on top.
3. **Checkpoints** every 10, 25 and 50 miles, each with the time the truck gets there.
4. **Weather.** Open-Meteo's hourly forecast is read for every checkpoint at its ETA, and for a grid around the routes for the next 48 hours.
5. **Risk.** Every checkpoint gets a level and its reasons, and every route gets its miles per level, for each spacing.
6. **Recommendation.** For each spacing, the API ranks the routes and explains the pick.

The browser gets all of it in one response. Switching the spacing, moving the time slider, placing the trucks and drawing the weather grid all happen locally, with no further requests.

## Project structure

```
backend/
  config/            settings from environment variables, URLs, WSGI
  trips/
    domain/          pure logic, no I/O: risk rules, geometry, checkpoints, ETA and HOS,
                     weather lookup, corridor grid, ranking and explanation
    providers/       TomTom (routing, search) and Open-Meteo clients: batching, caching, errors;
                     a synthetic storm for demos
    planner.py       turns a trip request into the plan response
    api/             DRF views, request validation, URLs, per-client rate limits
  tests/             pytest: domain, providers (HTTP mocked with respx), planner, API
frontend/
  src/api/           typed client and response types
  src/lib/           pure helpers for map data, timeline, risk colors, panel text and form rules
  src/components/    trip form, route panel, map (MapLibre) and time slider
Dockerfile           Node build stage + Python runtime; Django serves the built app
render.yaml          Render Blueprint: the web service, its health check and variables
.github/workflows/   CI: backend, frontend, secret scan, Docker build and smoke test
```

## Risk rules and boundary decisions

The brief's table leaves some edges open to interpretation. These are the decisions, all covered by tests in `backend/tests/domain/test_risk.py`:

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | [0, 25) | [25, 35) | [35, 45) | [45, 55) | ≥ 55 |
| Rain (in/hr) | [0, 0.10) | [0.10, 0.25) | [0.25, 0.50) | [0.50, 1.00] | > 1.00 |
| Snow (in/hr) | [0, 0.5) | [0.5, 1.0) | [1.0, 2.0) | [2.0, 3.0] | > 3.0 |

- **Bands are half-open, `[lower, upper)`.** The brief lists 0.25 in/hr under both Moderate and High, and gives wind in whole mph while forecasts are decimals. Making every lower bound inclusive gives each value exactly one level:
  - 0.25 in/hr of rain is **High**;
  - 34.9 mph is **Moderate** and 35.0 mph is **High**.
- **The top of Severe is closed for rain and snow.** No Travel is written as strictly greater (`>1.00`, `>3.0`), so exactly 1.00 in/hr of rain or 3.0 in/hr of snow is **Severe**.
- **Load rules use strict comparisons.**
  - 45–54 mph with **more than** 30,000 lb is No Travel.
  - 35–44 mph with **more than** 40,000 lb is Severe.
  - Exactly 30,000 or 40,000 lb does not escalate.
  - Wind ≥ 55 mph is No Travel for any load.
- **Wind means sustained wind** (10 m). Gusts are shown for context but do not change the level.
- **A checkpoint's level is the worst of its factors:** load-adjusted wind, rain and snow. The API returns readable reasons for every factor that drives the level, e.g. `Wind 47 mph with a 35,000 lb load (over 30,000 lb) → No Travel`.
- **Float noise does not cross a boundary.** Values are rounded to 6 decimals before comparing, and reason texts never round a value across a threshold (34.96 mph is not shown as "35").
- **Each checkpoint also gets a continuous 0–4 risk index:** its level plus its position inside the band. The heatmap blends this index smoothly between forecast hours, and `floor(index)` always equals the level.

## Routes, checkpoints and timing

How a trip becomes a timeline before any weather is looked up. Tests live in `backend/tests/domain/` and `backend/tests/providers/`.

- **Truck routing (TomTom).** Requests use `travelMode=truck` and `vehicleCommercial=true`, with live and historical traffic for the departure time. `vehicleWeight` is the gross weight: the cargo from the form plus a 33,000 lb empty tractor-trailer.
- **Three routes.** One request asks for the fastest route plus two alternatives. If fewer than three distinct routes come back, `eco` and `shortest` routes are requested in parallel to fill the gap.
  - Two routes count as the same when more than 90% of each lies within 300 m of the other. A variant that differs on less than a tenth of its length sees nearly the same weather.
  - Short trips can still end with fewer than three routes; the app shows what exists.
- **Checkpoints every 10, 25 or 50 miles.** They start at mile 0 and the destination always gets one.
  - Each mile of road belongs to its nearest checkpoint, from midpoint to midpoint, so the covered miles add up exactly to the route length.
  - These covered miles weight the route metrics (e.g. "miles in Severe").
- **ETAs follow TomTom's own timing, not a constant speed.** TomTom returns cumulative distance and traffic-aware travel time for points along the polyline. Points in between are interpolated linearly by distance, as the TomTom docs allow.
- **Hours of Service (on by default).** A simplified version of the FMCSA property-carrier rules:
  - a 30-minute break after 8 hours of driving;
  - a 10-hour rest after 11 hours of driving, which also resets the break clock.
  - A stop is only added if driving continues after it, so an 8-hour trip has no break.
  - The 14-hour duty window and the 70-hour/8-day limit are left out: they depend on the driver's prior hours, which the form does not ask for.
  - While stopped, the truck does not move and adds no miles to any risk level. A checkpoint right at a stop uses the time the truck arrives there.

## Weather, scoring and recommendation

- **Weather at the ETA (Open-Meteo).** Each checkpoint reads the hourly forecast at the time the truck gets there.
  - Wind (`wind_speed_10m`) is a value at each hour, so it is interpolated between the two hours around the ETA.
  - Rain (`rain + showers`), snow (`snowfall`, inches of snow) and gusts are totals or maxima over the *preceding* hour, so the ETA uses the hour that contains it.
- **A call budget.** Open-Meteo counts one call per location (600 per minute and 10,000 per day per IP), so one plan asks for at most 400 locations:
  - Checkpoints share forecasts on a 0.1° grid (about 7 × 5 mi). Very long trips get a coarser grid, and the app says so.
  - The heatmap uses a 0.3° grid within 30 mi of the routes, which grows until it fits what is left of the budget.
  - Forecasts are cached per location for 30 minutes: in Redis when `REDIS_URL` is set, otherwise in memory. Re-planning the same corridor costs no calls.
- **Route metrics, per interval:**
  - miles at each risk level (each checkpoint stands for the miles it covers);
  - average risk (level score 0–4 weighted by miles);
  - the worst level on the way;
  - the first No Travel checkpoint;
  - total time including HOS stops.
- **Ranking.** Routes are compared criterion by criterion. A later criterion only counts when every earlier one ties:
  1. No Travel miles;
  2. Severe miles;
  3. High miles;
  4. average risk;
  5. total time.

  Miles are compared at 0.1 mi and the average at 0.01, so float noise never decides.
- **No Travel is never recommended.** If every route has No Travel miles, the API recommends none. It names the least bad route and where its first No Travel checkpoint is.
- **"Why this route"** is generated from the same data:
  - the criterion that beat the runner-up, e.g. `Fewest Severe miles: 0 vs 38.2 on Route B (same No Travel miles)`;
  - the trade-off against the fastest route, e.g. `22 min slower than the fastest route (Route A), but avoids 38.2 Severe miles`.

## API

`POST /api/trips/plan` takes:

```json
{
  "origin": {"lat": 32.78, "lon": -96.80, "label": "Dallas, TX"},
  "destination": {"lat": 41.88, "lon": -87.63, "label": "Chicago, IL"},
  "departure_at": "2026-12-11T14:00:00Z",
  "load_lb": 35000,
  "hos": true
}
```

**Validation:**
- the load is 0–80,000 lb;
- departure is from 1 hour ago up to 7 days ahead;
- origin and destination must be different places.

**The response holds everything the UI needs**, so switching the 10/25/50 mi interval or moving the 0–48 h slider never calls the API again:
- up to three routes, each with:
  - simplified GeoJSON geometry, with the mile of every vertex;
  - HOS stops;
  - an `(elapsed seconds, mile)` timeline for the truck;
  - checkpoints and metrics for each interval;
- the recommendation for each interval;
- a heatmap: one risk index per grid point for each hour from departure.

`GET /api/geocode?q=dallas` returns up to 5 US places for the origin and destination fields:
- it uses TomTom Fuzzy Search in typeahead mode;
- results are cached for a day per query, since the free plan allows 2,500 searches a month;
- the form only searches after 3 characters and 350 ms without typing.

**Errors from the external services:**
- `422` when no truck route exists;
- `503` with `Retry-After` for rate limits and timeouts;
- `502` for anything else.

**Limits per client (IP).** They protect the free TomTom and Open-Meteo quotas:
- `/api/geocode`: 60 requests a minute (`API_RATE_GEOCODE`);
- `/api/trips/plan`: 10 a minute (`API_RATE_PLAN`).

Past a limit the API answers `429` with `Retry-After`, and the UI says how long to wait. The counts live in the cache, so several workers share them only with Redis. Behind a reverse proxy, set `DJANGO_NUM_PROXIES` to the number of proxies so the client IP is read from `X-Forwarded-For`.

## Map

- **Base map:** MapLibre GL with [OpenFreeMap](https://openfreemap.org) vector tiles (OpenStreetMap data). It needs no API key. The map code loads as its own chunk, in parallel with the form.
- **Routes:** each route is cut into stretches colored by risk level. Every checkpoint colors the miles it stands for, midpoint to midpoint, and neighbouring checkpoints with the same level are merged into one line.
- **Selection:** the selected route is drawn on top, thicker, with its checkpoints and HOS stops. The others are dimmed.
  - A new plan starts on the recommended route (or the least bad one).
  - Click a route on the map or in the list to select it.
- **Popups:** a checkpoint shows its ETA, wind, gusts, rain, snow and the reason for its level. A stop shows when the break or rest starts and ends.
- **Checkpoint spacing:** 10, 25 or 50 mi, switched from the panel. The plan already holds all three, so the route colors, checkpoints and recommendation change at once with no new request.
- **Time slider and Play:** they cover 0 to 48 h from departure, labelled in local time. Play runs the 48 hours in 24 seconds. Moving the slider never calls the API.
- **Trucks:** each route's truck sits where its timeline puts it at the slider time, colored by the risk of the stretch it is on. It shows when it is on a break, resting or arrived.
- **Weather grid:** it shows the risk of the weather at the slider time on the grid the API returns (one index per hour per cell).
  - Between two hours, the value blends the two linearly, so it changes smoothly. Only the layer's paint expression changes; the data is uploaded once.
  - Each cell is a soft circle rather than a MapLibre `heatmap` layer, because a heatmap adds up overlapping points: a dense patch of calm cells would look risky. Circles show each cell's own value, in the same color bands as the routes.
- **All map layers run on the GPU** (line and circle layers over GeoJSON sources), not one React component per point. Only the two endpoints and the trucks (one per route) are DOM markers.

## Route panel

- **Route cards, best first,** in the ranking for the chosen spacing. Each card shows:
  - distance, total time with HOS stops, and arrival in local time;
  - a bar of miles per risk level, and the risky miles, worst first;
  - driving time, the HOS stops, and the time difference with the top route.

  Clicking a card selects that route on the map; clicking a route or truck on the map selects its card.
- **"Why Route X"** shows the API's explanation. "Compare all routes" opens the table it comes from: the five criteria in ranking order, one column per route, with a ✓ on the criterion that decided.
- **No Travel:**
  - A card whose route crosses No Travel says from which mile, at what time and why.
  - If every route does, the panel says that no route is safe to drive and marks the least bad one. It also says when that route's truck would reach the first No Travel stretch.
- **Small screens:**
  - The panel and the map stack, and the whole page scrolls.
  - The map takes most of the screen and moves with two fingers, so one finger still scrolls the page.
  - "Show map" jumps to it.
- **Guidance:**
  - Before the first plan, and while a plan is being computed, the map says so.
  - When a plan arrives, the panel scrolls to its results.

## Demo storm

Real forecasts are often calm, and then every route is Low. For demos, `WEATHER_SCENARIO=winter_storm` replaces Open-Meteo with a made-up winter storm (`backend/trips/providers/scenario.py`):
- **The front.** It starts over the southern Plains (101°W) when the plan is made and moves east at about 25 mph. Its northern end runs ahead.
- **Snow and rain.** Snow falls north of 37°N and rain south of it, in three bands that step down from Severe at the front to Moderate.
- **Wind.** A gale blows in the core between 35.5°N and 38.5°N: Severe, or No Travel above 30,000 lb. Right on the front near 37°N it is No Travel for any load.

Routes, ETAs, risk rules and the ranking run unchanged. The plan says `"synthetic": true` next to the source, and the panel shows a "Demo mode" warning above the recommendation. The setting is off by default, and production leaves it unset.

For example, with 35,000 lb leaving 6 hours after the plan:
- Dallas → Chicago recommends a route 40 minutes slower that avoids 100 Severe miles.
- On Amarillo → St. Louis every route crosses No Travel, so the panel recommends none.

## Performance

- **One request per plan.** The response carries three routes, each with checkpoints and metrics for all three spacings, plus 49 hours of the weather grid. Moving the slider or switching the spacing sends nothing; the network tab stays quiet.
- **Measured** with the real providers on Dallas → Chicago (three routes of 990 to 1,110 mi, 382 forecast locations):
  - The plan is 337 KB of JSON, and 73 KB with gzip.
  - It takes about 5 s once the forecasts are cached; most of that time is TomTom routing, which is never cached because it uses live traffic. Without cached forecasts it takes 6 to 7 s.
- **Provider calls run in parallel.** Open-Meteo is called in chunks a few at a time, and the extra TomTom route types (eco, shortest) are fetched at the same time.
- **Caching.** Forecasts are kept 30 minutes per location and searches 24 hours per query, in Redis when `REDIS_URL` is set and in memory otherwise.
- **Small payloads.** Route geometry is simplified on the server, and API responses are gzipped. WhiteNoise serves pre-compressed static files, and the hashed asset files are cached forever.
- **Front end:**
  - MapLibre (273 KB gzipped) is its own chunk, loaded in parallel with the form. The main chunk, mostly MUI and React, is 192 KB gzipped.
  - Every route, checkpoint, stop and grid cell is drawn by a GPU layer; only the endpoints and the trucks are DOM elements.
  - Each frame of Play changes only a paint expression and three marker positions. The clock state lives next to the map, so the form and the route cards do not re-render.

## Tests and CI

- **Backend: 369 pytest tests, 99% line coverage.** Every domain, provider, planner and API module is at 99 to 100%. The tests cover:
  - every threshold in the brief and its edge cases, in parametrized tables;
  - load escalation, ETA interpolation and HOS stop placement;
  - checkpoint miles adding up to the route length;
  - route filling and de-duplication;
  - weather at the ETA, the call budget, and the ranking with its explanation, including the case where every route is No Travel;
  - the API end to end, with TomTom and Open-Meteo mocked over HTTP.
- **Front end: 112 Vitest tests.** They cover the pure helpers behind the map, the slider, the trucks, the panel and the form, and the API client's error handling.
- **CI on every pull request:**
  - backend: ruff lint and format, then pytest with coverage;
  - frontend: eslint, prettier, `tsc`, Vitest and the production build;
  - a gitleaks secret scan;
  - a build of the production Docker image, which is started and smoke-tested on `/api/health` and `/`.

## Local setup

Requirements: Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 24.

```bash
cp .env.example .env          # then add your TomTom API key

# API on http://127.0.0.1:8000
cd backend && uv sync && uv run python manage.py runserver

# Web app on http://localhost:5173 (proxies /api to Django), in another terminal
cd frontend && npm ci && npm run dev
```

Tests and checks:

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run lint && npm run typecheck
```

Production runs as a single container (see `Dockerfile`): Django serves the API and the built React app.

## Deployment

The app runs on [Render](https://render.com) as one Docker web service, described in `render.yaml`:
- Render builds the `Dockerfile`. Gunicorn runs 2 workers with 4 threads each, and Django serves both the API and the built React app.
- Render checks `/api/health` before it switches traffic to a new deploy.
- Render deploys a commit on `main` only after its CI checks pass.

To set it up, create a Blueprint from this repository in the Render dashboard. Render generates `DJANGO_SECRET_KEY` and asks for `TOMTOM_API_KEY`.

| Variable | Required | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | yes | Django secret key; Render generates it |
| `TOMTOM_API_KEY` | yes | TomTom routing and search |
| `DJANGO_ALLOWED_HOSTS` | no | Host names to serve besides Render's own, e.g. a custom domain. Render's host name (`RENDER_EXTERNAL_HOSTNAME`) is added automatically. |
| `REDIS_URL` | no | Shared cache for forecasts, searches and rate-limit counts |
| `API_RATE_GEOCODE`, `API_RATE_PLAN` | no | Per-client limits; default `60/min` and `10/min` |
| `DJANGO_NUM_PROXIES` | no | Proxies in front of the app, to read the client IP from `X-Forwarded-For` |
| `WEATHER_SCENARIO` | no | Demo only: `winter_storm` replaces the forecast with a [synthetic storm](#demo-storm) |

HTTPS ends at Render's proxy, and Django trusts its `X-Forwarded-Proto` header.

**The free plan** gives 512 MB of RAM and 0.1 CPU:
- After 15 minutes without traffic the service spins down. The next visit waits about a minute while it starts again, and the in-memory cache starts empty.
- A plan uses about 0.3 s of CPU on a developer machine; the rest is waiting for TomTom and Open-Meteo. On 0.1 CPU it takes a few seconds longer than the times under [Performance](#performance).

A paid instance type avoids both; only `plan` in `render.yaml` changes.

## Limitations and trade-offs

- **The app chooses among TomTom's routes; it does not route around a storm.** If every route crosses No Travel, the panel says so and suggests a later departure.
- **Weather is a forecast.** It comes from Open-Meteo's best-match model at hourly resolution. One grid cell stands for its whole area: 0.1°, or 0.2° on long trips to stay within the call budget.
- **Hours of service are simplified:** a 30-minute break after 8 hours of driving and a 10-hour rest after 11. The 14-hour window and the weekly limits need the driver's prior hours, which the form does not ask for.
- **The truck is only described by its weight.** The 33,000 lb tare is a constant, and TomTom gets the gross weight but no height, length or hazmat class.
- **The weather grid covers the first 48 hours,** as the brief asks. On longer trips, checkpoints past 48 hours still get their own forecast at their ETA.
- **Open-Meteo limits calls per IP,** and a hosting provider's outgoing IP may be shared with other apps. The call budget and the cache keep usage low.
- **When a provider fails, the API says so.** While measuring, Open-Meteo once answered 502 from its own gateway, and the app returned "The weather service is unavailable." with a `503`.
- **The hosted app runs on Render's free plan.** After 15 idle minutes it spins down, and the first visit after that waits about a minute. See [Deployment](#deployment).
- **Rate-limit counts are per worker without Redis,** so with 2 workers a client can briefly get up to twice the limit.
- **Gusts are shown but do not change the level.** The brief's wind thresholds are read as sustained wind.

## Development workflow

- `main` is protected and always deployable; every change lands through a short-lived branch and a pull request with green CI (rebase-merge, linear history). Render deploys `main` once CI passes.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
- Git hooks run linters, formatters and a secret scan before each commit. Install them once:

  ```bash
  uv tool install pre-commit && pre-commit install
  ```

- Secrets live in `.env` (see `.env.example`) and are never committed; gitleaks checks every commit locally and in CI.

## AI assistance

This project was built with the help of [Claude Code](https://claude.com/claude-code) as a coding assistant. Design decisions, review and final responsibility for the code are my own.
