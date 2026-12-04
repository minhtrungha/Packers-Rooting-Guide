# Attribution

## Data

**nflverse** — schedule, final scores, ties, overtime flags, moneylines and point spreads, from the
`games.csv` release asset of [nflverse-data](https://github.com/nflverse/nflverse-data)
(`https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv`). The schedule
data was started by Lee Sharpe as [nfldata](https://github.com/nflverse/nfldata) and is maintained by
the nflverse community. This project credits that work and is not connected with it. Consult the
nflverse repositories for the terms that apply to the data; this file does not restate or grant any
licence for it.

The site reproduces numbers only (scores, lines, records) and never text or editorial content from
any source. Its odds are its own simulation; no third-party probability is shown.

## Trademarks

Team names, city names and abbreviations are used only to identify the teams. All trademarks are the
property of their respective owners. The site uses no logos, wordmarks or images; team identity is a
plain colour block and the abbreviation.

## Methods

[nflseedR](https://github.com/nflverse/nflseedR) is the community reference for NFL season simulation
with tiebreakers. This project stops after strength of schedule, which the project handoff records as
nflseedR's default. The half-weight treatment of ties in strength of victory is this project's own
reading of the rule and has not yet been checked against nflseedR (see `docs/RUNBOOK.md`).

## Code

No third-party code is vendored. Runtime dependencies are listed in `requirements.txt` with their own
licences.
