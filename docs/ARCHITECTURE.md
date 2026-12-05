# Architecture

```
nflverse games.csv ──fetch (ETag, retries)──▶ data/source/games_<season>.csv   (last good copy)
                                                      │
                     parse + validate (league.py) ────┤  InputError → keep last good, status=stale
                                                      ▼
          Elo replay ─▶ per-game probabilities (market ▸ spread ▸ Elo, source recorded)
                                                      │
          Monte Carlo, N = 25,000 (sim/) ─▶ seeds 1-7 per simulated season, tiebreakers to step 6
                                                      │
     clinch/elimination proofs (analysis/clinch.py)   │   leverage by filtering + paired GB games
                                                      ▼
               payload (build/payload.py) ─▶ JSON Schema gate ─▶ data/latest.json
                                                      │
               Jinja2 render (build/site.py) ─▶ _site/ ─▶ GitHub Pages
```

One command does all of it: `python -m pipeline`. It never exits non-zero because an upstream source
failed; it exits non-zero for bugs and for the spread-orientation assertion.

## Modules

| Module | Responsibility |
|---|---|
| `pipeline/config.py` | Every constant, with the spec section it comes from |
| `pipeline/fetch.py` | The only network code: conditional GET, redirects, retries with full jitter, never raises |
| `pipeline/league.py` | `games.csv` → validated `League`. Unplayed (empty result) and tie (`result == 0`) are never conflated; REG filter; Eastern → UTC; flex-week detection |
| `pipeline/records.py` | Win-loss-tie records as integer half-wins, compared by cross-multiplication |
| `pipeline/model/` | Devig (multiplicative), Elo (fixed HFA 48, K 20, margin multiplier, 10-season prior), the three-tier game probability, the tie model, the orientation check |
| `pipeline/sim/rng.py` | One Philox stream per game, keyed by a hash of (season seed, game id) |
| `pipeline/sim/standings.py` | Schedule constants and vectorized per-simulation records, SOV, SOS |
| `pipeline/sim/tiebreakers.py` | Division and wild-card procedures through strength of schedule, restart rules, deterministic coin toss, step histogram |
| `pipeline/sim/seeding.py` | Division order, division winners, wild cards, seeds |
| `pipeline/sim/simulate.py` | Base pass, then forced win/loss/tie passes for Green Bay's games only |
| `pipeline/analysis/` | Display rules (never 0%/100%), proofs, leverage labels |
| `pipeline/build/` | Payload assembly, schema validation, contrast for team chips, site render |

## Contracts

- `schemas/payload.schema.json` is the single data contract, written before the code. Units are in the
  field names (`*_fraction` 0-1, `*_pp` percentage points, `*_points`). `additionalProperties: false`
  everywhere, so a renamed field fails the build instead of rendering blank.
- `data_version` is a hash of the payload without fetch metadata. Same input, same bytes: floats are
  rounded to fixed places and keys sorted.
- `version.json` is a small pointer for the watchdog and for the page's "newer numbers" notice.

## Decisions that differ from the specs

| Decision | Spec said | Why |
|---|---|---|
| Philox key = hash of the game id | Key from the game's rank in the schedule | Both satisfy HANDOFF C2 (vary the key, never the counter). The hash also survives a game being renamed or moved, which would shift every rank after it |
| No 0.4 pp display deadband on the headline | Modeling M1.4 item 4 | With per-game streams the number moves only when an input changes, so there is no hourly noise to suppress. A deadband would also need the previous displayed value carried between runs, which the stateless build does not keep |
| `robots.txt` disallows all, `noindex` | Not specified (HANDOFF gap 7) | A link shared with friends; no reason to be in search results |
| System font stacks | Two self-hosted families | Cut from v1 by the audit |
| Commit on content change, deploy every run | Commit on any diff | `fetched_at` changes hourly. Committing only when `data_version` or the upstream file identity changes keeps history small, while every deploy keeps the "Updated … ago" text truthful |
| Push retry = fetch the new tip, reset, re-apply `data/` | `git pull --rebase` | The checkout is shallow; rebasing a depth-1 clone fails |
| Tiebreak steps 7-11 not implemented | Full procedure | HANDOFF C7: `games.csv` has no net touchdowns; a counted coin toss stands in |

## Hardening options not taken

- Pin actions by full commit SHA (Dependabot can bump them). Major-tag pins on first-party `actions/*`
  were chosen for a low-maintenance personal project.
- Subresource integrity is unnecessary: every asset is same-origin and versioned by content hash.
