# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver pick the safest route based on **weather, load weight and travel time**.

Given an origin, a destination, a departure time and a load weight, the app:

- generates **3 truck route options** (TomTom Routing, truck mode);
- samples the weather every **10 / 25 / 50 miles** at the truck's **estimated arrival time** at each checkpoint (Open-Meteo);
- classifies each checkpoint with the wind / rain / snow and load-weight risk rules;
- **recommends** the best route (fewest No-Travel, Severe and High miles, then lowest average risk, then shortest time) and explains why;
- shows routes, checkpoints, risk levels, ETAs and summaries on a map, plus a **weather heatmap** along the corridor with a **0–48 h forecast slider**.

> 🚧 Work in progress. Setup, architecture, risk-rule decisions and deployment notes will be documented here as the project lands.

## Development workflow

- `main` is always deployable; every change lands through a short-lived branch and a pull request with green CI (rebase-merge, linear history).
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
- Secrets live in `.env` (see `.env.example`) and are never committed.

## AI assistance

This project was built with the help of [Claude Code](https://claude.com/claude-code) as a coding assistant. Design decisions, review and final responsibility for the code are my own.
