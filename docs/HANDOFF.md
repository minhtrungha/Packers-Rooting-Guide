# Scoreboard Watching — Packers Playoff Rooting Guide

**Handoff brief for Codex.** Read this file top to bottom before writing any code, then work from the
four specs in `docs/specs/`. They are normative: where this brief and a spec disagree, the spec wins
on detail and this brief wins on scope.

Written 2026-12-04. Owner: Minty (solo developer).

---

## 1. What this is

A public GitHub repo containing a static site that answers one question for a Packers fan, in under
three seconds, on a phone, on a Sunday morning:

> **What do I want to happen today?**

A Python pipeline runs **hourly in GitHub Actions**. It fetches NFL schedule, scores, standings and
betting lines; runs a Monte Carlo simulation of every remaining game in the league with the **full NFL
tiebreaker procedure**; computes, for every remaining game, how much each outcome moves Green Bay's
playoff probability; blends a headline probability from the sources that are actually obtainable;
writes JSON; and deploys a static site to GitHub Pages. The page shows when it last refreshed.

### The product surfaces
1. **Hero** — current record, consensus playoff probability with the disagreement range shown
   honestly, division-win probability, current seed, next three games, last-refreshed time.
2. **This week's rooting guide** — every remaining game that moves GB's odds, ranked by leverage, each
   showing which team to root for and the swing in percentage points. Games that do not matter are
   labeled as such rather than padded with a fake recommendation.
3. **Packers schedule and results** — full season, with win probability on the upcoming games.
4. **NFC playoff picture** — seeds 1-7 plus the teams in the hunt, showing where GB sits relative to
   the cut line.
5. **Methodology page** — how the number is computed, which sources were used, and when each was last
   fetched.

### The one product rule
**Never tell the user to root for noise.** A swing smaller than the simulation's own error bar is not
a recommendation, it is a rounding artifact. The spec defines a 3-sigma threshold with an absolute
floor for exactly this reason. Honesty about uncertainty is the product's main differentiator from
every other playoff-odds page; it is not a nice-to-have.

---

## 2. Ground truth as of 2026-12-04

Packers are **6-5**, the **No. 8 seed** in the NFC — first team out. Fourth in the NFC North.
Division record 1-3: beat Chicago, lost to Detroit, lost to Minnesota twice.
Points for 239 (23rd), points against 247 (15th).

**Week 13 is the current week.** Do not hardcode it — derive the week at runtime.

| Wk | Date | Opponent | H/A | Result |
|----|------|----------|-----|--------|
| 1 | Sun 09/13 | Vikings | A | L 22-39 |
| 2 | Sun 09/20 | Jets | A | W 20-17 (OT) |
| 3 | Thu 09/24 | Falcons | H | L 14-35 |
| 4 | Sun 10/04 | Buccaneers | A | W 17-14 |
| 5 | Sun 10/11 | Bears | H | W 31-7 |
| 6 | Sun 10/18 | Cowboys | H | W 23-13 |
| 7 | Sun 10/25 | Lions | A | L 17-20 |
| 8 | Thu 10/29 | Panthers | H | W 27-19 |
| 9 | Sun 11/08 | Patriots | A | W 45-27 |
| 10 | Sun 11/15 | Vikings | H | L 10-30 |
| 11 | — | BYE | — | — |
| 12 | Wed 11/25 | Rams | A | L 13-26 |
| 13 | Sun 12/06 | Saints | A | upcoming |
| 14 | Sun 12/13 | Bills | H | upcoming (SNF) |
| 15 | Sun 12/20 | Dolphins | H | upcoming |
| 16 | Fri 12/25 | Bears | A | upcoming |
| 17 | Mon 01/04 | Texans | H | upcoming |
| 18 | TBD | Lions | H | upcoming, **date and time not yet set** |

NFC entering Week 13 — seeds: 1 SF (10-1), 2 CHI (9-2), 3 NYG (7-3-1), 4 CAR (6-5), 5 DET (8-3),
6 MIN (8-3), 7 LAR (7-5). In the hunt: 8 GB (6-5), 9 SEA (6-5), 10 WAS (5-5-1), 11 DAL (5-7),
12 PHI (4-7), 13 TB (3-8), 14 ATL (3-8).

**Three facts that shape the code:**
- The Rams beat GB head-to-head in Week 12 and own that tiebreaker.
- **Two NFC teams carry ties** (Giants 7-3-1, Commanders 5-5-1). Tie arithmetic is live this season,
  not a theoretical edge case. A tie is half a win and half a loss in every record comparison.
- GB's Week 18 game has no date yet (flex). The pipeline must tolerate a null kickoff time.

For calibration: ESPN's FPI put GB at **51.9%** to make the playoffs and **6.7%** to win the division
when this brief was written. If your first run lands far from that, something is wrong — read the
disagreement diagnostics before shipping.

---

## 3. Corrections — apply these before building

Four specialists wrote the specs in `docs/specs/` independently, then an auditor reviewed the combined
set and found defects at the seams. **The specs have not been rewritten.** Where a spec says something
this section corrects, **this section wins.** Each item below would otherwise have put a confidently
wrong number on a public page with no test failing.

### C1. The spread sign is documented backwards 🔴
`modeling.md` M1.5/M2.1/M2.2 assume `spread_line` is **negative** when the home team is favored.
nflverse's actual convention is the opposite: **positive = home favored.** Verified against the
nflverse data dictionary and empirically — across the 180 completed 2026 games, `spread_line > 0`
matched a home win 122/180 (67.8%), exactly the favorite hit rate.

Define one canonical field, `home_margin_expectation` = points the home team is expected to win by,
set equal to `nflverse.spread_line`. Then:
```
p_home      = Phi(home_margin_expectation / 13.2)
margin_mean = +home_margin_expectation
elo_to_spread returns POSITIVE for home-favored
```
Add a **build-failing** assertion (not a log line) that a game with a known heavy favorite yields
`p_home > 0.5` on the correct side.

### C2. The RNG as specified makes every game the same game 🔴
`modeling.md` M1.4 specifies `Philox(key=MASTER_SEED, counter=k)` with `k` the per-game ordinal.
numpy's Philox counter advances by 1 per 4 outputs, so drawing N=100,000 doubles consumes ~25,000
counter increments — but consecutive games' counters differ by 1. **Every game's stream is the same
stream, offset by four outputs.**

Measured on a 272-game × 100,000-sim matrix:

| | distinct values in 4M cells | values shared between game 0 and game 1 |
|---|---|---|
| Spec as written (`counter=k`) | **100,156 (2.5%)** | **99,996 of 100,000** |
| Fixed (`key` varies) | 4,000,000 (100%) | 0 |

**Fix:** vary the *key*, not the counter —
`Philox(key=MASTER_SEED ^ (STABLE_ORDINAL[game_id] * 0x9E3779B97F4A7C15))`. This preserves every
property M1.4 wanted: per-game streams stay bit-identical as other games complete, so the hour-to-hour
stability guarantee survives intact.

**The test matters as much as the fix.** The audit proposed asserting pairwise column correlation is
within 3 SE of 0. **That test passes on the broken version** (max |corr| 0.0067 against a 3 SE bound of
0.0095) because the 4-output offset decorrelates element-wise while the streams still overlap almost
completely. Assert instead:
```python
assert np.unique(np.concatenate(cols)).size == N * len(cols)     # no shared values
assert np.intersect1d(cols[i], cols[j]).size == 0                # for sampled pairs
```

### C3. Delete the consensus blend 🔴
`modeling.md` M5.2-M5.3 blends five sources. **Three of the five are unobtainable:** nfelo sets
`Disallow: /api/` for every agent, NFL.com has no stable public JSON, and no "Packers to make the
playoffs" futures market was found. That leaves 0.40 of external weight against M5.3's own 0.35
publication floor — one adapter failure collapses it. The staleness machinery cannot work either,
because neither remaining source exposes `games_complete` and age is measured from our own fetch, so
it can never detect the one failure it exists for: a frozen number behind a fresh HTTP 200. And our
own simulation already runs on devigged betting markets, so blending in Kalshi would give market data
~60% of a headline presented as a model/market consensus.

**Instead:** our simulation is the headline, full stop. ESPN FPI and the Kalshi-implied number are two
**named, timestamped comparison rows**, labeled a comparison and not a consensus. Delete M5.2's
`blend()`, M5.3's weight table and staleness decay, and `frontend.md` §5.1's "consensus of 5 models"
copy. **Keep** M5.5's disagreement diagnostic and the clinch/eliminate override.

> This is the one place the plan departs from what was asked for. A consensus was requested; only two
> external sources turned out to be automatable at all, and one of them is a thin market with a ±67%
> relative spread on Green Bay. Showing two named numbers beside ours is the honest version of the same
> idea. Call it a comparison in the UI.

### C4. Delete `frontend.md` §4.3 rule 1 🔴
It says: if the inter-source spread on GB's playoff probability exceeds the swing being claimed, do not
print a precise swing. That is a category error — inter-source spread measures disagreement about the
**level**; a swing is a difference **inside one model**, with its own `SE(swing)` of 0.06-0.45 pp. On
today's data the FPI-to-Kalshi spread is 25-30 pp, so **every game in the rooting guide would render as
"too close to call" forever.** The product ships blank.

Gate swings on `se_swing` from the pipeline (M4.2's `eps_G`). Keep the interval bar as a disagreement
band around the headline.

### C5. Build-time rendering, one data contract 🔴
`infra.md` §4.3 has the client fetch JSON and re-render on a 60-second interval; `frontend.md` §1 bakes
every number into the HTML at build time. **Frontend is right** — simpler, faster, works with JS off,
and it is the only version that meets the stated CLS target. Keep emitting `version.json` for the
watchdog and keep the non-blocking "newer data available" pill; delete the 48-file retention and the
client re-render path.

The three specs also sketch **three incompatible JSON contracts** (different filenames, different
top-level keys, different module trees, and swing in *fractions* in one spec and *points* in another).
`infra.md`'s `payload.schema.json` — its stated deploy gate — has no field for swing, leverage, label,
precision, `se_swing`, or seed distribution. **Write the unified schema first, before any other code,**
with units in every numeric field name (`swing_pp`, `probability_fraction`). Pick `pipeline/` as the
tree, one filename, cron at `:17`.

### C6. Zero secrets
`infra.md` builds degradation machinery around `ODDS_API_KEY`. The source it belongs to (The Odds API)
was disqualified — hourly polling is ~720 credits/month against a free tier of ~500. **nflverse carries
`away_moneyline`, `home_moneyline`, `spread_line` and `total_line` with no key and no rate limit.**
Delete the secret entirely. The project needs none, which also makes forks work.

### C7. Cut the model to fit the runner
N = **25,000**, not 100,000. Tiebreakers **through step 6** (head-to-head, division, common games,
conference, strength of victory, strength of schedule), then the deterministic coin toss with a logged
invocation counter. **No scoring layer, no steps 7-11** — this matches nflseedR, the mature reference
implementation, which defaults to stopping at strength of schedule. Paired CRN for **GB's six games
only**, not 31 games. `timeout-minutes: 20`. Log per-stage timing. Game-day cadence stays **off** until
the job has been measured.

Note: steps 10-11 need **net touchdowns**, which `games.csv` does not carry. "Full NFL tiebreakers"
cannot be met from the keystone source without pulling play-by-play data. Stop at step 6 and say so.

### C8. Never print 0% or 100% from a Monte Carlo
Zero hits out of 25,000 sims is not a proof of elimination. For a site whose entire pitch is honesty,
declaring a team eliminated when a live path exists is the worst available error. Add a **separate
deterministic check** — GB wins out, relevant rivals take their worst results, apply tiebreakers — and
flag clinched/eliminated only when provable. Otherwise display `<0.1%` / `>99.9%`.

### C9. Ties are live this season — three ways to get them wrong
The Giants are 7-3-1 and the Commanders 5-5-1, both in GB's wild-card chase. This is day-one exposure.

1. **`result == ''` is not `result == 0`.** nflverse has no `ties` column: a tie is `result == 0`, an
   unplayed game is empty/NA. A naive `float(row['result'] or 0)` or `.fillna(0)` **turns all 92
   remaining games into 0-0 ties** and produces a plausible-looking, meaningless simulation. No spec
   mentioned this.
2. **Record strings have three parts with ties.** ESPN's `"7-4"` becomes `"7-3-1"`. A two-part split
   crashes or misparses. Same for `standingSummary`, `recordSummary`, `vsdiv`, `vsconf`.
3. **Cross-multiply when comparing unequal games played.** 24 teams have played 11 games and 8 have
   played 12. Compare `hw_a * g_b` vs `hw_b * g_a` in integers — never `hw_a/g_a == hw_b/g_b` in
   floats, which reintroduces the nondeterministic grouping the half-win representation exists to
   prevent.
4. **The UI has no `T`.** `frontend.md` §7.3's glyph table has W and L only, and no mock renders a
   three-part record. Add the tie path.

### C10. The frontend mocks are from a different season
Every mock in `frontend.md` shows Week 15, GB 9-4, 87% playoff odds, seed 3, and an NFC table of
PHI/SF/GB/ARI/SEA. None of it is real — GB is 6-5 and the 8 seed, and the NFC top four are SF, CHI,
NYG, CAR. Harmless as sketch content, dangerous in a handoff, because coding agents lift mock values
into fixtures and skeleton HTML. **Regenerate the mocks from real Week-13 state or prefix every
placeholder `FIXTURE_`,** and add a test that no literal `87`, `9-4` or `Week 15` appears outside
`tests/`.

### C11. Smaller corrections
| Item | Correction |
|---|---|
| Current week | **Week 13**, not 14. Derive at runtime; never hardcode |
| Remaining games | **92**, not 96 — eight teams still have byes. Count `R` from data |
| Reseeding | `modeling.md` M0 says the NFL does not reseed. **It does** — the No. 1 seed is rematched with the lowest remaining seed. Harmless in v1 but will mislead whoever adds round-by-round odds |
| Packers green | Use frontend's audited `#203731` (white 12.71:1), **not** ESPN's `204e32` (9.56:1). Commit the color table; never fetch colors hourly |
| Team table | Nobody owns it. Build the 32-team static table — `{abbr, city, nickname, primary, secondary, chip_text}` — as a committed source of truth. Only the 16 NFC teams were contrast-audited; **Miami `#008E97` fails AA on white (3.95:1) and needs the dark text at 4.54:1**, and GB plays Miami |
| Swing thresholds | modeling's dynamic `eps_G` and frontend's six fixed buckets disagree, in different units. The **pipeline** emits both `label` and `magnitude_bucket`; the template re-derives nothing |
| ESPN budget | `data-sources.md` caps ESPN at 4 calls/run; `infra.md` adds a 15-minute weekend cadence = 16/hour. Keep hourly for v1. The proposed burst window was also wrong — `17-23` UTC ends before Sunday night football and misses Monday and Thursday entirely |
| σ | Use **13.2** in both the win-probability map and the margin SD, for internal coherence |
| Devig | Multiplicative only for v1. Both specs concede the difference is under 1 pp on two-way lines |
| nflverse fetch | The release URL **302-redirects** — use `-L` / `allow_redirects` |
| Timestamps | Emit **UTC** everywhere; the client localizes |
| `game_type` | Filter to `'REG'` — postseason rows land in `games.csv` in January |

---

## 4. MVP — build this first

Roughly 40% of what the specs describe, and it is the honest, complete, useful version.

1. **One data source: nflverse `games.csv`.** No ESPN, no Kalshi, no secrets. It has schedule, scores,
   ties, the ESPN join id, moneylines and spreads. Fetch with `-L` and an ETag.
2. **Derive everything from data:** current week, `R`, records as integer half-wins with
   cross-multiplied comparison, ties from `result == 0` strictly distinguished from unplayed,
   `game_type == 'REG'`.
3. **Game probabilities, three tiers, source recorded per game:** devigged nflverse moneyline →
   `Phi(spread_line / 13.2)` → fixed-HFA Elo replay (HFA = 48, no fitted calibration).
   **Publish the `p_source` mix on the page** — with roughly 64 of 92 games on Elo today, that
   disclosure is not optional.
4. **Monte Carlo, N = 25,000, tiebreakers through step 6**, deterministic coin toss with counter.
5. **GB marginals:** make playoffs, win division, full seed distribution plus "miss" (must sum to 1),
   first-round bye.
6. **Leverage by filtering for all 92 games**, labeled with `eps = max(3*SE, 0.5 pp)`. GB's own games
   in their own section. Paired CRN for GB's six games only — that is what keeps the
   `P(in | GB tie)` branch alive at N=25k.
7. **Deterministic clinch/elimination check**, separate from the Monte Carlo.
8. **One JSON Schema. Jinja2 build-time render. No blend.**
9. **Hourly at `:17`**, fail-soft, commit-on-change, Actions Pages deploy, honest `fetched_at`
   staleness copy, disclaimer footer, team chips with build-time contrast resolution.
10. **Tests:** golden orientation fixture; RNG distinct-value test (C2); tiebreaker fixtures M6 #1-11
    and #13; tie arithmetic including a three-part record string; reproducibility; schema validation;
    one end-to-end run against today's real `games.csv`.

### Then, in this order
1. ESPN scoreboard, **one call per run** — live scores, true-UTC kickoffs, current-week cross-check,
   and the cross-source drift gate via the `espn` join column.
2. ESPN FPI as a single named comparison row. Still no blend.
3. Payload-diff invariants and the disagreement diagnostic, wired to an auto-opened issue.
4. Kalshi comparison row — **only after** checking `/trade-api/v2/series` for a direct "makes playoffs"
   market. If only the sum-of-seeds workaround exists, show it with an explicit thin-market caveat.
5. Tiebreak steps 7-11 and the scoring layer — only if the step histogram shows the coin toss firing
   often enough to matter, and only with a net-touchdown source.
6. Paired CRN for the top league games, after the job is instrumented and timed.
7. **Season-phase handling and the end-of-life page — before January, not after.**
8. History chart, once there is history.
9. Custom fonts, custom domain, game-day cadence — last, and the cadence only if the job runs under
   ~4 minutes.

### Explicitly cut from v1
The five-source blend and staleness decay; paired CRN across 31 games; N=100,000; tiebreak steps 7-11
and the scoring layer; `devig_power` and `devig_shin`; the two fitted Elo calibration parameters; the
stochastic-dominance test that re-runs the pipeline; `ODDS_API_KEY`; 48 retained payloads and client
re-render; two self-hosted font families with metric-matched fallbacks; the history chart; Lighthouse
100/100/100/100 as a hard gate; the light-mode token appendix; custom domain.

---

## 5. Acceptance criteria

The build is done when all of these hold:

- [ ] A fresh clone, `make dev`, produces the site locally in two commands with no secrets.
- [ ] The hourly workflow runs green, commits only on change, and deploys.
- [ ] **The orientation fixture passes:** a toy league where GB's fate hinges on one known rival's
      game asserts `root_for` names the right team by abbreviation.
- [ ] **The RNG distinct-value test passes:** `np.unique(all_columns).size == N * R`.
- [ ] Two runs on identical input produce **byte-identical** JSON.
- [ ] Seed probabilities sum to 1; `P(division) <= P(playoffs)`; `P(bye) <= P(division)`.
- [ ] A three-part record string (`"7-3-1"`) parses, simulates and renders correctly end to end.
- [ ] Every unplayed game is distinguished from a tie; a deliberate `result` NA/0 confusion fails a
      test.
- [ ] No game is labeled "root for" when `|swing| < max(3*SE, 0.5 pp)`.
- [ ] The page never shows 0% or 100% unless the deterministic check proved it.
- [ ] The `p_source` mix is visible on the page.
- [ ] With every network source unreachable, the pipeline **exits 0**, the last good data is served,
      and the page says it is stale with an age.
- [ ] The disclaimer renders in the footer and the first two sentences are in `README.md`.
- [ ] No image assets anywhere; no NFL marks in the favicon, title or domain.
- [ ] `LICENSE` and `ATTRIBUTION.md` exist and credit nflverse (and ESPN/Kalshi if used).
- [ ] No literal mock value (`87`, `9-4`, `Week 15`) appears outside `tests/`.

---

## 6. Gaps the specs never covered

Decide these during the build rather than discovering them in January:

1. **Season-phase handling.** What does this page say on January 5th when the regular season ends, and
   on July 5th? Four specs have zero coverage. An end-of-life state is required, not optional.
2. **Week 18 is flex-scheduled** — GB's date and time are TBD. The pipeline must tolerate a null
   kickoff.
3. **Net-touchdown data** does not exist in `games.csv`; it gates tiebreak steps 10-11.
4. **A bye-week row** in the schedule table — GB's Week 11 bye appears in no mock.
5. **Where `favicon.svg` comes from.** This is the likeliest place an NFL mark sneaks in.
6. **Open Graph tags.** The distribution model is "share the link with friends" and nothing specifies
   the preview.
7. **A `robots.txt` decision for the site itself** — one deliberate line.
8. **Copy for AFC-only games**, which carry true swings of ~0.1 pp through strength of victory and must
   not be zeroed out.
9. **Analytics posture.** Probably none — say so.
10. **`nflseedR`** already solves NFL season simulation with tiebreakers and is the community
    reference. It is R, so not a drop-in for a Python pipeline, but it is the authority to check the
    tiebreaker interpretation against — particularly the strength-of-victory half-credit question,
    which is the one rule with no authoritative NFL text behind it — and a generator for historical
    regression fixtures.

---

## 7. Attribution and framing

This is a non-commercial fan project. Three things stay locked in regardless of anything else:
**no advertising, no merchandise, no monetization**; a visible disclaimer; and **no NFL shield or team
name in the site's title, logo, domain or branding** in a way that could read as official.

Footer on every page:

> This is an independent fan project. It is not affiliated with, authorized, endorsed by, or in any way
> officially connected with the National Football League, the Green Bay Packers, or any NFL club. Team
> names and abbreviations are used only to identify the teams. All trademarks are the property of their
> respective owners. Playoff odds are estimates, not predictions, and may be wrong or out of date.

Credit nflverse by name (and ESPN and Kalshi if those are added). Reproduce **numbers only** — never
article text or editorial content from any source.

**On ESPN specifically:** its API is undocumented, unversioned and unsupported, with no developer terms
granting use, and `www.espn.com/robots.txt` blocks AI user-agents by name. The API subdomains are a
different host and are not covered by that file, so hourly use at four calls per run is defensible —
but do not go faster, set a descriptive `User-Agent` identifying the repo, honor ETags, and **build the
adapter boundary on day one so ESPN can be dropped in one swap.** nflverse can carry the whole product
if ESPN disappears.

---

## 8. The specs

| File | What it covers | Status |
|---|---|---|
| `docs/specs/01-data-sources.md` | Every endpoint, JSON path, gotcha, rate limit and ToS analysis | Strong; endpoints verified live but through a summarizer — **re-run each once and assert the paths before building on them** |
| `docs/specs/02-modeling.md` | Simulation, Elo, devig, full tiebreakers, leverage math, 30 tests | Careful work; **apply C1, C2, C3, C7, C8 before implementing** |
| `docs/specs/03-infrastructure.md` | Repo layout, workflows, Pages, limits, owner checklist | The strongest spec — every GitHub claim verified correct. Apply C5, C6 |
| `docs/specs/04-frontend.md` | Design system, layout, components, contrast arithmetic, IP analysis | Contrast math verified exact. Apply C4, C5, C10 |
| `docs/specs/05-audit.md` | The full audit these corrections came from | Read §3 and §8 if you want the reasoning |
