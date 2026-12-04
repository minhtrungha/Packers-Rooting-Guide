# Scoreboard Watching — an unofficial Green Bay rooting guide

This is an independent fan project. It is not affiliated with, authorized, endorsed by, or in any way
officially connected with the National Football League, the Green Bay Packers, or any NFL club.

A static page that answers one question on a Sunday morning: **which results today help Green Bay make
the playoffs?** Every hour a GitHub Actions job downloads the season's schedule, scores and betting
lines from the nflverse `games.csv`, simulates every remaining game 25,000 times with the NFL
tiebreakers through strength of schedule, and rebuilds the page. A game gets a "root for" only when
its effect on Green Bay is larger than the simulation's own noise.

- **No secrets, no API keys.** Forks work as-is.
- **No analytics, no cookies, no ads, no images, no logos.**
- Odds are this project's own simulation. The page shows where each game's odds came from
  (betting market, point spread or Elo) and how many games use each.

## Run it locally

Needs Python 3.12 or newer.

```bash
make dev      # create .venv and install the pinned dependencies
make build    # fetch games.csv, simulate, write data/latest.json and _site/
make serve    # http://localhost:8000
```

`make offline` rebuilds from the committed copy of the data without touching the network.
`make check` runs the linter and the test suite (the tests never use the network).

## Layout

| Path | What it is |
|---|---|
| `pipeline/` | Python package: fetch, parse, Elo, simulation, tiebreakers, leverage, payload, site render |
| `schemas/` | JSON Schema for `data/latest.json` and `version.json` — the data contract and deploy gate |
| `site/` | Jinja2 templates and static assets (CSS, ~3 KB of JS, an SVG favicon) |
| `data/` | Committed output and the cached input, updated by the hourly job only when the content changes |
| `tests/` | Unit, fixture and end-to-end tests against a committed Week 13 snapshot |
| `docs/` | `RUNBOOK.md` (owner checklist), `ARCHITECTURE.md`, the original specs and handoff |

## Licence and credits

Code is MIT-licensed (see `LICENSE`). Schedule, scores and betting lines come from
[nflverse](https://github.com/nflverse); see `ATTRIBUTION.md`.
