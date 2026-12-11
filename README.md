# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver pick the safest route based on **weather, load weight and travel time**.

Given an origin, a destination, a departure time and a load weight, the app:

- generates **3 truck route options** (TomTom Routing, truck mode);
- samples the weather every **10 / 25 / 50 miles** at the truck's **estimated arrival time** at each checkpoint (Open-Meteo);
- classifies each checkpoint with the wind / rain / snow and load-weight risk rules;
- **recommends** the best route (fewest No-Travel, Severe and High miles, then lowest average risk, then shortest time) and explains why;
- shows routes, checkpoints, risk levels, ETAs and summaries on a map, plus a **weather heatmap** along the corridor with a **0–48 h forecast slider**.

> 🚧 Work in progress. Setup, architecture and deployment notes will be documented here as the project lands.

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

## Development workflow

- `main` is protected and always deployable; every change lands through a short-lived branch and a pull request with green CI (rebase-merge, linear history). Railway deploys `main`.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
- Git hooks run linters, formatters and a secret scan before each commit. Install them once:

  ```bash
  uv tool install pre-commit && pre-commit install
  ```

- Secrets live in `.env` (see `.env.example`) and are never committed; gitleaks checks every commit locally and in CI.

## AI assistance

This project was built with the help of [Claude Code](https://claude.com/claude-code) as a coding assistant. Design decisions, review and final responsibility for the code are my own.
