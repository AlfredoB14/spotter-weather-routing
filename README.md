# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver pick the safest route based on **weather, load weight and travel time**.

Given an origin, a destination, a departure time and a load weight, the app:

- generates **3 truck route options** (TomTom Routing, truck mode);
- samples the weather every **10 / 25 / 50 miles** at the truck's **estimated arrival time** at each checkpoint (Open-Meteo);
- classifies each checkpoint with the wind / rain / snow and load-weight risk rules;
- **recommends** the best route (fewest No-Travel, Severe and High miles, then lowest average risk, then shortest time) and explains why;
- shows routes, checkpoints, risk levels, ETAs and summaries on a map, plus a **weather heatmap** along the corridor with a **0–48 h forecast slider**.

> 🚧 Work in progress. Setup, architecture, risk-rule decisions and deployment notes will be documented here as the project lands.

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
