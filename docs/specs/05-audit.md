> **Read `HANDOFF.md` first.** This spec was written independently of the other three and
> contains defects corrected in HANDOFF.md §3. Where they disagree, HANDOFF.md wins.

# AUDIT — Packers Playoff Rooting Guide, four-spec combined plan

Files audited: `/home/claude/packers-handoff/parts/{data-sources,modeling,infra,frontend}.md`, against `/home/claude/packers-handoff/facts-2026-12-04.md`.

**What I verified independently** (not from memory):
- Downloaded the real nflverse `games.csv` (2,193,818 B) and computed the live 2026 state.
- nflverse data dictionary for `spread_line` / `result` / `game_type` / `gametime` ([dictionary source](https://raw.githubusercontent.com/nflverse/nflreadr/main/data-raw/dictionary_schedules.csv)).
- numpy Philox parallel-stream semantics ([numpy docs](https://numpy.org/doc/stable/reference/random/bit_generators/philox.html)).
- NFL tiebreaking procedures ([operations.nfl.com](https://operations.nfl.com/the-rules/nfl-tiebreaking-procedures/), [nfl.com](https://www.nfl.com/standings/tie-breaking-procedures)), NFL reseeding ([SI](https://www.si.com/nfl/does-nfl-reseed-after-each-round-playoff-format-explained)), nflseedR's tiebreaker depth ([nflseedr.com](https://nflseedr.com/articles/nflseedR.html)).
- GitHub runner hardware ([docs](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), [blog](https://github.blog/news-insights/product-news/github-hosted-runners-double-the-power-for-open-source/)), Actions limits ([docs](https://docs.github.com/en/actions/reference/limits)), schedule-event rules ([docs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)).
- Action release tags (checkout v7.0.1, deploy-pages v5.0.1) via the releases pages.
- Kalshi rate limits ([docs](https://docs.kalshi.com/getting_started/rate_limits)), ESPN Terms ([espn.com](https://www.espn.com/sitetools/s/terms2.html)).
- Recomputed every WCAG ratio in `frontend.md` §2.1/§6.4 — all correct.
- Benchmarked the numpy primitives at project scale.

**Could not verify:** ESPN and Kalshi endpoints and `site.api.espn.com/robots.txt` (sandbox egress blocks those hosts — the same limit the data-sources author hit, so §1–§5 of that spec remains single-sourced); GitHub Pages `Cache-Control` empirically.

**Hard numbers from the live data, which several specs get wrong:**

| | Spec says | Actually |
|---|---|---|
| Remaining games `R` | `~96 (32×6/2)` (modeling M0) | **92.** 8 teams (ARI BAL DAL IND KC LA LV NYJ) have byes left and 5 games each |
| Games completed | — | 180 of 272 REG |
| Ties so far | NYG & WAS (facts) | 1 tie game: `2026_05_NYG_WAS` ✓ |
| Remaining games with a moneyline | "books post 1–2 weeks out" | **28 / 92** (weeks 13–14 only) |
| Remaining games with `spread_line` | "populated well before moneylines for distant weeks" (data-sources §4.6) | **28 / 92 — identical coverage.** The claim is false |
| Week 18 kickoff | TBD | nflverse ships **all 16 games at `13:00` on `2027-01-10`** — a silent placeholder, not a null |

---

## 1. Cross-spec contradictions

### 1.1 Spread sign convention — modeling is backwards vs. the keystone source  🔴 CRITICAL

- `data-sources.md` §4.6: "positive = HOME favored."
- `modeling.md` M1.5: "`margin_mean = -spread_home` (spread_home **negative when home favored**)"; M2.1: `p_home = Phi(-spread_home / 13.2)`; M2.2 `elo_to_spread` returns "negative => home favored."

**Who's right: data-sources.** Verified definition: *"A positive number means the home team was favored by that many points, a negative number means the away team was favored by that many points. This lines up with the result column."* Empirically, over the 180 completed 2026 games, `spread_line > 0` matched a home win 122/180 (67.8%) — exactly the favorite hit rate.

**Resolution:** one canonical field, `home_margin_expectation` (points the home team is expected to win by), set `= nflverse.spread_line`. Then `p_home = Phi(home_margin_expectation / sigma)`, `margin_mean = +home_margin_expectation`, and `elo_to_spread` returns **positive** for home-favored. Rewrite M1.5/M2.1/M2.2 accordingly and add the assertion data-sources §4.6 already demands, as a hard test not a log line.

### 1.2 The consensus blend is not viable as designed  🔴

`modeling.md` M5.3 assigns weights to five sources: our sim 0.30, betting futures 0.25, nfelo 0.15, ESPN FPI 0.15, NFL.com 0.15. `data-sources.md` §3 establishes that **three of the five are unobtainable**: nfelo sets `Disallow: /api/` for every agent; NFL.com has no stable public JSON (§2.2); and no "Packers to make the playoffs" futures market was ever found — only Kalshi per-seed markets, which data-sources itself calls "a **noisy** probability. Blend it; do not lead with it."

So the available external weight is 0.40 (FPI 0.15 + Kalshi-as-"futures" 0.25) against a 0.35 floor. One adapter failure drops it to 0.25 and the whole blend collapses to `own_model_only`. A five-source weighting scheme that can only ever run with two sources, one of which is explicitly described as noise, and which falls below its own publication floor on any single failure, is not a design — it is a fiction.

Three further defects:
- **The staleness machinery cannot work.** M5.3 decays weights by comparing each source's `games_complete` to ours. Neither FPI nor Kalshi exposes anything like it, and data-sources §7 says FPI's update cadence is unpublished. Fallback is "age-only decay" — but age is measured from *our fetch*, which is always ~0. The mechanism can therefore never detect the one failure it exists for: a source that returns a frozen number over a fresh HTTP 200.
- **Double counting.** Our simulation's game probabilities are devigged betting markets (nflverse moneylines). Blending that with Kalshi gives market data ~60% of the headline while presenting it as a model/market consensus.
- **The Kalshi derivation is biased, not just noisy.** Summing 7 seed events and renormalizing across 16 teams per event assumes uniform multiplicative overround. In practice ~10 of 16 teams in each event sit at 0¢ bid / 1¢ ask, where the "mid" of 0.5¢ is pure spread artifact. GB's own quote is 5¢/10¢ on a 7.5¢ mid — ±67% relative width. Compounding seven of these is not a probability.

**Resolution (data-sources §3.3 is right; implement it):** no blend. Publish **our simulation as the headline**, with ESPN FPI and the Kalshi-implied number as two named, timestamped **comparison rows** — explicitly labelled a comparison, not a consensus. Delete M5.2's `blend()`, M5.3's weight table and staleness decay. Keep M5.5's disagreement diagnostic (it is genuinely valuable) and M5.2's clinch/eliminate override. `frontend.md` §5.1's "consensus of 5 models", "median of 5 public models", and the 5-source `<details>` list all go with it.

### 1.3 Frontend's uncertainty gate would blank the entire product  🔴

`frontend.md` §4.3 rule 1, called out there as "the single most important rule in the section": *"If the inter-source spread on GB's own playoff probability is larger than the swing being claimed, do not print a precise swing."*

`modeling.md` M5.4 says the exact opposite, and is correct: *"Show the range as model disagreement, **not as error bars** — it is model disagreement, not sampling error... Do not conflate them."*

This is a category error with a fatal consequence. Inter-source spread measures disagreement about the **level**; a swing is a **difference inside one model**, whose uncertainty is `SE(swing)` ≈ 0.06–0.45 pp. On today's data the spread between FPI (51.9%) and any Kalshi-derived number (data-sources has GB's NFC-6 mid at 0.075; a plausible sum-of-seeds lands near 0.20–0.25) is **25–30 pp**. Under frontend's rule, *every game in the rooting guide* renders as "too close to call" with a hollow bar, forever. The rooting guide — the entire product — ships blank. Its companion rule, the §5.1 "spread exceeds 15 points → models disagree sharply" banner, would also be permanently on.

**Resolution:** delete §4.3 rule 1. Gate swings on `se_swing` from the pipeline (modeling M4.2's `eps_G`), which is the right quantity. Keep §5.1's interval bar as a disagreement band around the headline, labelled as model disagreement.

### 1.4 Logos: out, unanimously — but the team table nobody owns, and the wrong green

Both specs agree logos are out (`data-sources.md` §1.6 and §6 table: "Not used"; `frontend.md` §6.3 Option 1, §7.5 "Images **0KB**", §11 item 3 "No image assets anywhere"). `infra.md` never mentions them. **There is no logo contradiction.** Keep the §6.4 one-macro `logo` adapter, unset.

But two real problems hide underneath:

- **Nobody produces the team table.** `frontend.md` §6.4 requires per team `{abbr, city, nickname, primary, secondary, mark_text_on_primary}` for all 32 teams. `data-sources.md` §6 says only "Team colors — ESPN `/teams`, snapshot once, commit." No spec says who builds it, where it lives, or that it is the source of truth. It is a hard dependency of the renderer.
- **Two different Packers greens.** Frontend's audited palette uses `#203731` (white = 12.71:1, which I confirmed). ESPN reports `204e32` — a *different* green (white = 9.56:1). If Codex snapshots colors from ESPN, every measured ratio in frontend §2.1 and §6.4 is for a different colour set. **Resolution:** commit frontend's audited table as canonical; never fetch colours hourly (data-sources already says don't).
- **Only the 16 NFC teams are contrast-audited.** AFC chips will render (GB plays BUF/MIA/HOU, and modeling M4.5 insists AFC-only games stay in the guide with their true small swings). I measured the gaps: **MIA `#008E97` — white 3.95:1 (fails AA), dark 4.54:1**; PIT `#A5ACAF` — white 2.30:1. The build-time rule in §6.4 is genuinely load-bearing, and the audit table must be completed to 32 rows.

### 1.5 ESPN request budget vs. the game-day cadence  🔴

- `data-sources.md` §5.1: "**Hourly is defensible; do not go faster.** Keep to **≤4 ESPN calls per run**."
- `infra.md` §2.3: adds `cron: '2,17,32,47 17-23 * * 0,6'` — 4 runs/hour on weekends.

That is **16 ESPN calls/hour** during the window, 4× the stated ceiling, on an undocumented API whose owner blocks AI user-agents by name. infra's §2.3 justification ("it costs almost nothing") reasons only about *GitHub* cost and never consults the upstream budget. Compounding it: `data-sources.md` §4.1's per-game FPI predictors are "one call per team per game (~32/week)" — if those are used, the ceiling is gone entirely.

**Also, the burst window is wrong for its stated purpose.** `17-23` UTC in December/January (EST) is 12:00–18:59 ET. The Sunday 4:25 ET window ends ~19:30 ET (00:30 UTC Monday); Sunday Night Football is 20:20 ET = 01:20 UTC Monday; Monday Night Football and Thursday Night Football are missed entirely. The 15-minute cadence stops exactly when the late and primetime games — the ones a rooting guide most needs — are being decided. And `0,6` is the UTC day, so no Sunday-night window exists at all.

**Resolution:** keep hourly at `:17` for v1. If a game-day cadence is added later, (a) make it `'2,17,32,47 17-23,0-4 * * 0,1,6'` to cover ET primetime and the Monday-UTC rollover, (b) *drop ESPN to one scoreboard call per run* and take everything else from nflverse (which has no published limit and is built for programmatic fetching), (c) only enable it after re-timing the job (see §2 — it will not fit at 15-minute spacing today).

### 1.6 Current week number — one spec is living in a different season  🟠

`data-sources.md` §0 is right and emphatic: ESPN reports week **13**, GB is 6-5, next game Week 13 at NO on 2026-12-06, "**Codex must derive the current week at runtime, never hardcode it**." Verified: weeks 13–18 remain, 92 games.

`frontend.md` contradicts the ground truth in every mock: **Week 15**, GB **9-4**, **87%** playoff odds, **seed 3**, "consensus of 5 models · 7 pt spread", NFC seeds PHI 11-2 / SF 10-3 / GB 9-4 / ARI 7-6 / SEA 7-6, "Week 15 · 6 of 13 games move", and a schedule row "W 1 Sep 7 at CHI W 27–13" (GB's Week 1 was at MIN on 9/13, a 22-39 loss). None of it matches: the real NFC top four are SF, CHI, NYG, CAR and GB is the 8 seed at ~52% (FPI).

Individually harmless as sketch content; dangerous in a handoff, because coding agents lift mock values into fixtures, skeleton HTML and "sane default content" (which infra §2.5 explicitly asks for: "The HTML ships with sane skeleton content"). **Resolution:** regenerate all frontend mocks from the real Week-13 state, or prefix every placeholder `FIXTURE_` so it cannot ship. Add a test that no literal `87`, `9-4` or `Week 15` appears outside `tests/`.

### 1.7 Two incompatible render architectures  🔴

- `infra.md` §4.3: `app.js` fetches `version.json` with `cache: 'no-store'`, then the hashed payload, and calls `render(await loadData())`; a 60-second interval re-renders on change; 48 hashed payloads retained.
- `frontend.md` §1: "**It does not load JSON on the client at all for the primary content.** Every number... is interpolated into the HTML at build time. First paint is final paint. CLS is structurally 0." React is "strongly advise[d] against" precisely because client fetching "*guarantees* the flash of empty content this spec is required to prevent."

These cannot both be built. **Frontend is right** — build-time rendering is simpler, faster, works with JS off, and is the only version that meets the stated CLS/LCP goals.

But note what that costs infra's cache story: once data lives in `index.html`, the 10-minute `max-age=600` applies to the data, so a returning visitor can see numbers up to 10 minutes stale. That is acceptable *only* because frontend's §5.2 JS computes staleness from the baked `fetched_at` and will say so honestly. **Resolution:** build-time render; keep emitting `version.json` (the watchdog needs it) and keep frontend §1 item 4's non-blocking "newer data available — reload" pill; delete the 48-file retention and the client re-render path.

### 1.8 Three incompatible data contracts  🔴

| | infra §2.5 | modeling M4.6 / M7 | frontend §1 |
|---|---|---|---|
| Canonical file | `data/latest.json` | "public JSON" | `data/snapshot.json` + `data/history.json` |
| Top-level keys | `schema_version, status, fetched_at, built_at, data_age_seconds, sources, degraded_sections, teams, scenarios` | `headline, sources, seeds, per-game leverage, metadata` | `generated_at`, teams with colours, history array |
| Module tree | `pipeline/` | `src/` (config, data, model, sim, analysis, build) | `src.fetch`, `src.render`, `site/templates`, `site/static` |
| Cron minute | `:17` | — | `:7` |
| Swing units | absent from the schema entirely | fraction (`"swing": -0.059`) | **points** (`|swing| < 0.3 pt`) |

infra's `payload.schema.json` — described as "**THE data contract. Deploy gate.**" — has no field for a game's swing, leverage, label, precision, `se_swing`, `p_source`, seed distribution, or any modeling metadata. The deploy gate validates a schema that cannot represent the product. **Resolution:** write the unified schema *before* Codex starts (see §8). Pick one tree (`pipeline/` with modeling's subpackages inside it), one filename, `:17`.

### 1.9 Swing bucket thresholds disagree  🟠

`modeling.md` M4.2 emits a 3-value label with a *dynamic* cut: `eps_G = max(3·SE, 0.005)`; "doesn't matter" below `eps`, "slight lean" to 0.03, "root for" above. `frontend.md` §4.3 defines six *fixed* buckets starting at 0.3 pp, with "No effect" below 0.3 pp.

Overlap zone: a game with a 0.4 pp swing is "doesn't matter" to modeling (floor is 0.5 pp) and "Barely moves the needle — `<1 point`" to frontend. A game at 2.5 pp is "slight lean" to modeling and "Meaningful" with a gold `--swing-3` bar to frontend. And modeling's units are fractions while frontend's are points — a 100× unit error waiting to happen (see §3.4).

**Resolution:** the pipeline is the single source of truth. Emit `label` (modeling's enum) **and** `magnitude_bucket` (frontend's six, computed from the same number against modeling's floor), both with units in the schema. The template consumes them and re-derives nothing.

### 1.10 `ODDS_API_KEY` is a secret for a source that was disqualified  🟠

`infra.md` §5 says "only the odds provider API key" needs a secret, builds graceful degradation around it, and §6's CI *asserts* `'odds' in degraded_sections` on the no-key path; §8 row 3 tells the owner to add it. `data-sources.md` §4.3 says skip The Odds API (hourly ≈720 credits/month exceeds an [unverified] 500-credit free tier) and §4.2 concludes: "**Combined with nflverse's numeric moneylines, no betting-odds vendor is needed at all.**"

data-sources is right, and I confirmed nflverse carries `away_moneyline`, `home_moneyline`, `spread_line`, `total_line` with no key and no limit. **Resolution:** delete `ODDS_API_KEY` entirely. The project needs **zero secrets** — which makes forks trivially workable, removes checklist row 3, and removes infra's `test_no_secret_leak.py` rationale (keep the test anyway, it costs nothing).

### 1.11 Smaller contradictions

| Item | Positions | Resolution |
|---|---|---|
| Runner cores | modeling M1.2 "4 vCPU"; infra §3.2 "Linux 2-core" | **Both partly right.** Verified: public-repo `ubuntu-latest` = **4 vCPU / 16 GB / 14 GB SSD**; private = 2 vCPU / 8 GB. modeling's assumption is correct for a public repo; infra's billing rate refers to the 2-core SKU, which is moot at $0 |
| Job duration | modeling "sim+analysis ~1.5–4 min, whole Action under 6 min"; infra "`refresh` job ≈ 60–90 s", `timeout-minutes: 8` | infra never read modeling. See §2 |
| σ for spread→prob | data-sources §4.6 "13.45 conventional"; modeling 13.2 | Pick 13.2 and use it in both the win-prob map and the margin SD (internally coherent); document |
| Devig default | data-sources §4.5 "use multiplicative for two-way"; modeling M2.3 adds a power branch at `max(q) > 0.80` | Multiplicative only for v1; both specs concede the difference is <1 pp |
| p-source tier 1 | modeling M2.1 "sharp book (Pinnacle/Circa; else ≥3 books)" | Unobtainable — data-sources §4.4 says Pinnacle has no free API. Tier 1 = devigged nflverse moneyline |
| Fetch mechanism | data-sources §2.1: "Fetch the fixed asset URL directly; do not resolve releases through the API" | Correct, and note the release URL **302-redirects** — I had to use `-L` or the `raw.githubusercontent.com/nflverse/nfldata` mirror. Specify `-L`/`allow_redirects` |
| Timestamp example | frontend §1 emits an **ET** string; §5.2 mandates **UTC** labelling | §5.2 wins — label UTC explicitly |

---

## 2. Feasibility and runtime

### Memory: safe, with room to spare — this is not the problem

Verified public-repo runners have **16 GB RAM**. Measured peak RSS for the full primitive set at N=100,000, R=92 was **0.18 GB**.

- Retained `outcome` matrix: 100,000 × 92 `uint8` = **9.2 MB**. modeling M1.1's 9.6 MB at R=96 is right. Keeping it is correct and cheap.
- Uniforms: 100,000 × 92 `float64` = **73.6 MB** (M1.2's 77 MB at R=96 is right); measured generation **0.07 s** vs. the spec's claimed ~80 ms. Accurate. Use `float32` and it halves.
- The one item the spec sizes nowhere: `h2h_half_wins[pair]` in M1.1 step 4. 496 pairs × 100k is 50 MB as `int8`, 397 MB as `int64`. Survivable, but unnecessary — **derive h2h on demand per tie group from the `outcome` matrix** (completed h2h is a constant; only ~92 columns are live). Specify that.
- Scoring layer (M1.5) adds `margin` and `total` at N×R: 18 MB each as `int16`, 74 MB each as `float64`, plus derived `home_pts`/`away_pts`. Still fine.

**Verdict: memory-safe. The configuration-grouping scheme is memory-safe too** — it indexes into shared arrays rather than materialising per-group copies, provided `resolve_group_vectorized` takes index views and does not fancy-index whole N×T arrays per group.

### CPU: the vectorized layer is cheap; the tiebreaker loop is where it breaks

Measured on 2 cores (the runner has 4), at N=100,000:

| Stage | modeling M1.2 claims | Measured |
|---|---|---|
| Uniform draws | ~80 ms | **0.07 s** ✓ |
| Outcome categorization | part of 50–150 ms | **0.02 s** ✓ |
| Accumulation matmul (N,R)@(R,T) | part of 50–150 ms | **0.03 s** ✓ |
| SOV/SOS matmuls | ~100 ms | **0.01 s** ✓ |
| Division tie-group key sorts, 8× | part of "2–6 s" | **0.04 s** ✓ |
| One vectorized group resolution on 30k sims | — | **~4.6 ms** |

The vectorized claims are accurate, sometimes conservative. **The arithmetic that does not work is the tiebreaker and paired-CRN budget.**

**Error 1 — stage 2 doesn't multiply.** M4.3 specifies paired CRN for "the top 25 by `L_G` plus all remaining GB games (~31 games × 2 passes)" = **62 full `seed_pipeline` executions**. M1.2 prices the tiebreak stage of *one* pipeline at **2–6 s**. 62 × 2–6 s = **124–372 s**, but M1.2 lists stage 2 as "60–180 s". The spec's own two numbers disagree by ~2×. Its fallback is equally off: "top 10 games and N to 50,000 (under 60 s)" is 16 games × 2 = 32 passes at ~half cost = **32–96 s**.

**Error 2 — the 2–6 s figure is itself optimistic.** It has to cover, per batch: 8 division-winner resolutions, 2 orderings of 4 division winners, and 2 × 3 sequential wild-card selections — each a `resolve()` loop that advances **one club at a time and restarts** (M3.3 rule 2), across 12 steps, over "10²–10³ distinct configurations" (M1.3). At the measured ~4.6 ms per group-resolution, 10³ configs × ~12 steps × several ops lands at **100–400 s per batch**, not 2–6 s.

**Error 3 — the config-count bound is unsupported for wild cards.** For divisions it is sound: 8 divisions × ≤11 non-trivial subsets = ≤88 configs. For wild cards the key must include *which teams won their divisions* (it determines the candidate pool) **and** which of the three slots is being filled **and** the surviving subset after each restart. That is a combinatorial product, plausibly 10³–10⁴, and M1.3 gives no bound, no measurement and no fallback.

**Error 4 — small configs are overhead-bound, so cutting N barely helps the dominant stage.** A config covering 20 sims costs the same ~50 µs/op as one covering 30,000. Halving N removes a few rare configs but leaves per-op overhead untouched. This makes **M8.1 flag 1 wrong in both directions**: "If the budget gets cut, cut N before cutting paired CRN." Cutting N does not fix the bottleneck, and paired CRN is a **62× multiplier** on exactly the bottleneck.

**Where it breaks first:** the paired-CRN stage, by blowing `infra.md` §2.7's `timeout-minutes: 8`. The job also carries checkout + `setup-python` + `pip install -r requirements.lock` (numpy, pandas/pyarrow, jinja2, jsonschema, check-jsonschema) + the 2.1 MB nflverse fetch + schema validation + commit/push + artifact upload — realistically 60–120 s before the model runs at all. A 2–6 min model plus 2–6 min of paired CRN exceeds 8 minutes on a bad run, and the failure mode is a hard cancellation *after* the pipeline has exited 0 but *before* the deploy, which defeats infra's entire fail-soft design.

**Mitigations, in order:**
1. **Short-circuit the no-tie majority.** Most sims have no tie at most boundaries. Resolve those with a single global integer sort and run the tiebreaker machinery only on the tied minority. M1.3 hints at this; make it the stated primary optimization, with a logged `tie_groups_encountered` counter.
2. **Cut paired CRN to GB's 6 games + the top 6 league games** (24 passes, not 62), or drop it from v1. The filtered estimator at N=100k already gives `SE(swing)` = 0.32 pp, which clears modeling's own 0.5 pp honesty floor.
3. **N = 25,000.** Headline SE 0.32 pp, filtered swing SE 0.63 pp. The headline is rounded to whole percent with a 0.4 pp deadband anyway (M1.4 item 4), so 0.32 pp is invisible. 100k buys nothing the product can display.
4. **Bound the config loop.** Cap distinct configs; below a size threshold (say <50 sims) fall through to a batched scalar path. Log the count and fail the build if it exceeds a ceiling.
5. **Drop tiebreak steps 7–11 for v1** (see §6), which deletes the scoring layer, two N×R matrices, and the per-sim points rankings.
6. **Raise `timeout-minutes` to 20** (the verified per-job ceiling is 6 hours) and **instrument every stage** before touching the game-day cadence.
7. **Do not enable the 15-minute cadence until the job runs in under ~4 minutes.** With `concurrency: cancel-in-progress: false` and verified scheduler delays ("High load times include the start of every hour"; "some queued jobs may be dropped"), a 7-minute job at 15-minute spacing will queue and serialize. infra §2.3's own warning applies — it was just written against a 90-second job.

**One more arithmetic note:** infra §3.2 budgets 3 billed min/cycle and ~3,100 min/month. Real cost is ~6–9 min/cycle, ~6,000–9,000 min/month. Free on a public repo, so no action — but the private-repo figure in that table ($18.60/mo) understates by roughly 2×, and that is the number the owner would use to make the public/private call.

---

## 3. Correctness risks, ranked

### 3.1 🔴 Home/away orientation and spread sign — the "root for the wrong team" chain

There are five independent places the home/away axis can flip, and **no test in the 30-test suite would catch any of them**:

1. `nflverse.spread_line` (positive = home favored) vs. modeling's assumed negative-is-home (§1.1 — a live, documented contradiction).
2. ESPN `competitors[]` order — data-sources §1.1 warns "order is not guaranteed; filter on the field, never assume index 0 = home."
3. The `outcome` encoding `{HOME, AWAY, TIE}` vs. the uniform threshold in M1.4 item 3.
4. M4.2's `swing` "signed toward home".
5. The template's choice of which chip gets `.team--for` and the gold "↑ root for" tag.

Any single flip inverts the product's one instruction. And the suite's designated guardian is blind to it (§3.2 below). This is **the single highest-risk defect**: it is not hypothetical (two specs disagree in writing today), it corrupts the one thing the site exists to say, and nothing specified detects it.

**Required mitigation:** a golden end-to-end orientation fixture. Construct a toy league where GB's qualification depends on one known rival's game, assert `root_for` names the specific team by abbreviation, and assert `P(GB in | rival loses) > P(GB in | rival wins)`. Plus a build-time assertion that `spread_line > 0` ⟹ `p_home > 0.5` on a game with a known favorite, run every build and **failing the build**, not logging.

### 3.2 🔴 The law-of-total-probability test is a tautology, not a guardian

`modeling.md` M6 #19 calls this the "**Highest-value test in the suite**" and is explicit that it is "an **exact algebraic identity** when using *empirical* frequencies." It is — and that is precisely the problem. `Σ_o (n_o/N)·(k_o/n_o) = Σ_o k_o/N = k/N` holds for **any** partition of the sims, including a wrong one.

It catches: masks that don't partition, and conditionals computed from a different batch. It is **blind to**:
- the HOME/AWAY encoding being swapped (identity holds exactly; every label inverts);
- `outcome` columns mapped to the wrong games (identity holds for both games);
- `made` (the `gb_made_playoffs` vector) being computed wrongly.

The suite's own stated highest-value test cannot fail on the failure modes that matter. The spec's claim that it "catches... off-by-one game indexing" is wrong — a consistently off-by-one index satisfies the identity perfectly.

**Keep it** (it's free and does catch mask bugs), but **demote it** and add the golden orientation fixture as the actual guardian.

### 3.3 🔴 The Philox streams in M1.4 are not independent — they overlap almost completely

```python
rng = np.random.Generator(np.random.Philox(key=MASTER_SEED, counter=k))
```

Verified against the numpy documentation: the Philox counter "**is incremented by 1 for every 4 64-bit randoms produced**," and independence comes from **distinct keys** — numpy's own parallel example is `[Generator(Philox(key=key+i)) for i in range(10)]`, varying the *key*.

Generating N=100,000 doubles consumes ~25,000 counter increments. With `counter = k` for k = 0…271, game 1's stream begins 4 outputs into game 0's stream. **All 272 games share essentially the same random numbers, offset by 4.** The simulated outcomes of adjacent games (by `STABLE_ORDINAL`) become near-perfectly rank-correlated, the headline probability is wrong in an unquantifiable way, and the swing estimates are garbage because the games are not conditionally independent as M4.1's unbiasedness argument requires.

This is the closest runner-up for highest-risk, and it has **zero detection**. The spec's own reproducibility tests pass: #24 (byte-identical reruns) passes; #25 (columns bit-identical when a game is removed) passes — the property it protects is satisfied; #26 (perturbing one `p` changes only that column) passes. Nothing in M6 looks at cross-column correlation.

**Fix:** `Philox(key=MASTER_SEED ^ (STABLE_ORDINAL[game_id] * LARGE_ODD_CONSTANT))`, or `counter = k << 128`, or `SeedSequence(MASTER_SEED).spawn()` indexed by a stable ordinal. **Add test:** across the 92 remaining games, every pairwise correlation of the uniform columns is within 3 SE of 0. This is a one-line test that would have caught it.

### 3.4 🟠 Percent-vs-fraction, in five places

The specs mix units without a schema to enforce them:
- ESPN FPI `values` are **percent numbers** (51.9) — data-sources §3.1 flags it: "Divide by 100."
- `gameprojection = 73.854` is a **percent** (§4.1).
- Kalshi `yes_bid_dollars` is a **fixed-point dollar string** `"0.0500"` — a fraction, as a string.
- modeling emits swings as **fractions** (`"swing": -0.059`, thresholds `0.03`, `0.005`).
- frontend's buckets are in **points** (`|swing| < 0.3 pt`) and its labels print "+3.1 points".

A `0.059` fraction read as "0.059 points" renders "`<1 point` — barely moves the needle" for a 5.9 pp game. The inverse renders "+5.9 points" as a 590-point swing that overflows the fixed-domain axis. **Fix:** the schema names units on every numeric field (`swing_pp`, `probability_fraction`), and a single `pp()` helper in the renderer. FPI's 51.9 must be divided once, in the adapter, with a `0 ≤ p ≤ 1` assertion after.

### 3.5 🟠 "Eliminated" is asserted from a Monte Carlo estimate of zero

`modeling.md` M5.2: "If GB is mathematically in or out, the simulation returns exactly 1.0 or 0.0 and must bypass the blend entirely." `frontend.md` §5.1: at exactly 0 or 100, "replace the number with a `✓ Clinched` or `✕ Eliminated` chip"; §4.3 rule 3 permits "must win" language only at exactly 0 or 100.

**0 out of 100,000 sims is not a proof.** An unlikely-but-live path shows up at p < 1e-5 and the site will print "✕ Eliminated" over it. Conversely 100,000/100,000 prints "✓ Clinched" for a team with a live loss scenario. For a site whose whole pitch is honesty, declaring a team eliminated when it isn't is the worst possible error.

**Fix:** a separate deterministic check. Either an explicit best-case enumeration (GB wins out; all relevant rivals take their worst results; apply tiebreakers) or a flag only when the clinch/elimination is provable. Otherwise display `<0.1%` / `>99.9%`, never 0/100. The deterministic check is cheap — it's one pass over one scenario, not 100,000.

### 3.6 🟠 Tie handling: three concrete ways to get it wrong, all live this season

Ground truth has one tie already (`2026_05_NYG_WAS` → NYG 7-3-1, WAS 5-5-1), both teams in GB's wild-card chase, so this is day-one exposure, not an edge case.

1. **`result == ''` vs `result == 0`.** nflverse has no `ties` column; a tie is `result == 0` and an unplayed game is `result == ''`/`NA`. A naive `float(row['result'] or 0)` or `pd.to_numeric(...).fillna(0)` turns **all 92 remaining games into 0-0 ties**, which would produce a plausible-looking but meaningless simulation. No spec mentions this.
2. **Three-part record strings.** data-sources §1.4 shows ESPN's `records[].summary` as `"7-4"`; with ties it is `"7-3-1"`. A two-part split crashes or misparses. `standingSummary`, `recordSummary` and the `vsdiv`/`vsconf` strings all take a third component.
3. **Comparing unequal games played.** M0 mandates integer half-wins `hw = 2W + T` and integer games `g` for exactness — correct, and I verified every worked example in M0 and M6 #11 (7-3-1 → .6818, 5-5-1 → .5000, 9-6-1 vs 9-7-0 → .5938 vs .5625: all right). But the spec never says comparisons must cross-multiply (`hw_a · g_b` vs `hw_b · g_a`). Right now 24 teams have played 11 games and 8 have played 12 — and the site displays a *current* seed, which needs mid-season comparisons across unequal `g`. `hw_a/g_a == hw_b/g_b` in floats reintroduces the exact nondeterministic grouping M0 set out to avoid.

**Also:** `frontend.md` §7.3's redundant-cue table has `W` and `L` glyphs and colours, and no `T`. The schedule table mock shows "W 27–13"; the NFC table shows "9–4". **Neither can render NYG's 7-3-1 today.**

### 3.7 🟠 The scoring layer is internally inconsistent and decoupled from the outcome

`modeling.md` M1.5 gives two incompatible recipes in six lines:
- "`margin ~ Normal(margin_mean, 13.2)`, rounded, resampled if 0 unless `outcome == TIE`" — this draws a margin whose sign can **contradict** the already-drawn `outcome`.
- "Sample `|margin|` from a half-normal and apply the outcome's sign" — consistent with `outcome`, but a half-normal is centred at 0 and **discards `margin_mean` entirely**, so a 10-point underdog that wins gets the same margin distribution as a favorite that wins.

Correct construction: draw from a **truncated** Normal(`margin_mean`, σ) on the half-line matching `outcome`. Note also that `P(Normal(margin_mean, 13.2) > 0)` will not equal the devigged `p_home`, so points and outcomes come from two different models — tolerable (it only touches steps ≥7) but it must be documented, not left as two contradictory sentences. The "clipped to ≥ |margin|, parity-matched" total also permits impossible scores (a 1-point team total).

### 3.8 🟡 Conditional sample starvation — handled well, with one hole

M4.5's floor (`n_o ≥ 400`, emit `{"p": null, "status": "insufficient_sample"}`, display "not enough simulations to say", never a number) is genuinely good, as is M4.4's use of the forced estimator so GB's tie branch gets a full N instead of ~750 filtered sims (0.0075 × 100k = 750 ✓).

The hole: at N=25,000 (which §2 recommends), the tie branch is ~190 sims and falls below the floor — so dropping N silently removes the `P(in | GB tie)` feature unless paired CRN is retained **for GB games specifically**. Keep it there; that's 12 passes, which is affordable.

### 3.9 🟡 CRN makes a noise-induced mislabel persistent, not transient

M4.2 sets `eps_G = 3·SE` because "we test ~96 games per build: at 2 SE we would expect ~5 games per week labeled 'root for' purely from noise; at 3 SE the expected false-positive count is ~0.26 per build." The arithmetic is right. But M1.4's whole point is that the seed is **constant for the season**, so the sampling error is "a fixed deterministic bias given the seed — it does not shrink hour to hour."

Those two facts interact in a way neither section addresses: a game that crosses `eps` by noise crosses it *the same way every hour all week*. The per-build false-positive rate is 0.26; the per-week count of *persistently* mislabelled games is the same 0.26, and a visitor sees a stable, confident, wrong instruction rather than a flicker. Not a defect — but it means the 3-SE choice is the only thing standing between the product and a confidently wrong rooting label, and it argues for keeping paired CRN on the top games (which drives SE to ~0.06 pp) rather than relying on the 0.5 pp floor.

### 3.10 🟡 `L_G`'s closed form ignores the tie branch

M4.2's `L_G = 2p(1-p)|swing_G|` is derived correctly for two outcomes (I verified the algebra, and the 2 × .95 × .05 = 0.095 example). But every game has three outcomes under M1.5's `p_tie`. With `p_tie ≈ 0.0075` the error is negligible — just say so, rather than ranking all games by a formula stated for a different model.

### 3.11 🟡 Factual errors in the modeling spec

- **M0: "No reseeding after the wild-card round" is wrong.** Verified: the NFL **does** reseed — after the wild-card round the No. 1 seed is matched with the lowest remaining seed. Harmless for v1 (no bracket is simulated) but it will mislead whoever adds round-by-round odds, and modeling already lists FPI's `probmakedivplayoffs` / `probmakeconfchamp`.
- **M0: `~96 (32×6/2)`** — actually 92; 8 teams have byes remaining. Count `R` from the data.
- **M3.4's SOV half-credit flag is appropriate but incomplete.** Verified: the NFL text says only "Strength of victory in all games" with no definition, and the general rule is "Tie games count as one-half win and one-half loss for both clubs." Half-credit in the **numerator** is defensible; half-credit in the **denominator** (`W + 0.5T`) is a further invention, since the literal reading is "opponents a club has *defeated*" — tied opponents arguably don't enter at all. Document both and cross-check against nflseedR (§7).

### What else the test suite misses

The 30 tests in M6 are unusually thorough for tiebreakers but have systematic gaps as a **mid-season silent-regression** detector:

| Gap | Why it matters |
|---|---|
| No cross-column correlation test | §3.3 ships undetected |
| No orientation/golden-output test | §3.1 ships undetected |
| No test on **real current-season data** | Every tiebreaker test uses hand-built fixtures; a parsing change that breaks on NYG's `"7-3-1"` passes all 30 |
| No payload-diff invariants | A week's results vanishing, `games_complete` going backwards, GB's record regressing, or the headline jumping 30 pp with no GB game completing — all pass |
| No cross-source consistency gate | data-sources §2.1 identifies the `espn` join column as the drift detector and no spec requires using it |
| `#21` logs rather than fails on 0–1 pp monotonicity violations | Reasonable, but it is the only directional check and it is soft |
| `#23` (stochastic dominance) re-runs the whole pipeline perturbed | At the real cost of a pipeline run this test alone doubles CI time; it is a research check, not a CI gate |
| No renderer tests | No golden-HTML snapshot, no template test, no accessibility or Lighthouse gate — despite frontend §7.5 making 100/100/100/100 a stated requirement and §11 item 8 a manual checklist |

---

## 4. Legal, ToS, and reputational

Proportionate read: this is an unmonetized personal fan page. The realistic worst cases are a takedown and an embarrassing email, not litigation. But two items are genuinely worth changing.

**ESPN's undocumented API — the analysis is right, the conclusion is right, the emphasis is off.** data-sources §5 gets the law right: robots.txt is per-host, so `www.espn.com`'s blanket `Disallow: /` for `GPTBot`/`anthropic-ai`/`CCBot` does not bind `site.api.espn.com`. (I could not reach that host to check whether it serves its own robots.txt — nor could the original author, so this remains single-sourced.) Worth adding: **robots.txt is a crawler convention, not a contract**; the binding instrument is the Terms. I read ESPN's Terms and found **no** explicit anti-scraping or automated-access clause — the restrictions are on *redistributing copyrighted content* ("may not copy, reproduce, retransmit, distribute, publish, commercially exploit") and the AP carve-out in §14.

That reframes the risk. The exposure is not *fetching* — it is **republishing ESPN's FPI model output hourly on a public page**. FPI is ESPN's proprietary analytical product, and a public site that reproduces `probmakeplayoffs` every hour is a closer call than hotlinking a logo. It is also, per data-sources §3.3, one of only two external sources — so the blend was leaning on the most legally exposed element.

**What the owner should do:** keep ESPN to ≤1 call per run, as a *comparison* figure, attributed and linked, with a fetch timestamp — never as the headline or a blend input. Set a descriptive `User-Agent` naming the repo (infra §2.5 correctly says no personal name or email in it). Honor ETag. Build the adapter boundary data-sources §5.6 specifies so ESPN can be dropped in one swap — and after the §1.2 resolution, ESPN is no longer load-bearing at all, which is the real win.

**nflverse — the license claim is unverified and the attribution duty is understated.** data-sources §2.1 says nflverse is "permissively licensed and built for redistribution." I checked: the `nflverse-data` README **states no license, terms, attribution or citation requirement** and has no `LICENSE` file; the `nfldata` mirror is Lee Sharpe's personal repo with a README that invites use but states no terms. So "permissively licensed" is an inference, not a verified fact. **What to do:** it is plainly published for programmatic use and the community norm is credit — so use it, and credit it visibly and specifically ("Schedule, scores and betting lines from nflverse / Lee Sharpe's nfldata," linked). Add a `LICENSE` for your own code and an `ATTRIBUTION.md` listing each source. Do not claim a license nflverse hasn't granted.

**Logos and photos — the frontend's analysis is correct and should be locked.** No logos, no photos, no redrawn marks. The risk ranking in §6.3 is right, including that bundling files in the repo is worse than hotlinking from a DMCA standpoint, and that "redraw it in your own style" is a derivative work. Keep the `logo` adapter unset. The one thing to add: **no AFC/NFC conference logos and no NFL shield either**, including in the favicon — frontend's `favicon.svg` is unspecified and is exactly where that temptation lands.

**Betting odds.** Displaying moneylines and spreads is commentary and fine. Provenance matters: take them from **nflverse** (whose columns are published for analysis) rather than from ESPN's embedded DraftKings block (which is DraftKings data licensed to ESPN). Label them as closing/current market lines with a timestamp.

**Kalshi.** Cleanest ToS of any source — their robots.txt doesn't touch `/api` and they publish these as public market-data endpoints, consistent with data-sources §5. Two caveats I verified: every documented rate-limit tier is **authenticated** (Basic requires account signup), so the unauthenticated path is undocumented rather than blessed — be polite, cache, and back off on 429; and there is a **Kalshi Developer Agreement** that may govern redistribution of market data. If Kalshi becomes a displayed number, re-read that agreement. Show it as "prediction-market price," name Kalshi, timestamp it, and — **critically — no referral or affiliate link.** An affiliate link would convert the site from non-commercial to commercial and knock out the single factor the entire IP analysis in §6.2 rests on.

**Sources to leave alone, as all three specs agree:** nfelo (`Disallow: /api/`), FTN/DVOA, The Athletic/NYT, PFF, SportsDataIO's scrambled free tier.

**Framing.** No problem, and frontend §6.5 is well judged. "Scoreboard Watching — an unofficial Green Bay rooting guide" is the right register; the disclaimer wording is correct and correctly placed; `<meta name="description">` beginning "Unofficial fan-made…" is a good touch. Three additions: (1) a line stating the headline is **our own simulation**, with its method and the per-game probability source mix — with 64 of 92 games priced by a cold-start Elo (§1 table), "odds" without that qualifier overstates what this is; (2) the §6.5 disclaimer currently says odds are "aggregated from the public sources listed above," which after the §1.2 resolution is no longer true — fix the wording; (3) no mailing list, no ads, no merch, no tip jar, ever.

**Net:** nothing here should stop the project. Change two things — demote ESPN FPI to a clearly-attributed comparison, and credit nflverse specifically rather than claiming a license — and the posture is comfortably proportionate.

---

## 5. Operational failure modes

**Schema change mid-December.** The dangerous case is not a 500 (handled well: per-source isolation, `status: "partial"`, fail-soft) — it is a **type change that parses**. data-sources §1.1 already documents that `score` is a string `"0"` on `/scoreboard` and an object `{"value":39.0}` on `/teams/GB/schedule`. If ESPN flips one of those, a coercion like `int(score or 0)` yields **0-0 for every completed game**, the simulator treats them as ties, and the payload validates perfectly against `payload.schema.json`. The site publishes `status: "ok"` with a confidently wrong number. **Mitigation:** a cross-source consistency gate using the `espn` join column data-sources §2.1 already identified — assert completed-game count and every result match between ESPN and nflverse, and that GB's computed record equals `recordSummary`. Mismatch ⟹ `status: "stale"`, keep last-good. Plus payload-diff invariants vs. the previous commit (monotone `games_complete`, no record regressions, headline jump >15 pp without a completed GB game ⟹ flag).

**Week 18 flex TBD.** Not a missing value — a **silently wrong** one. I confirmed nflverse currently lists all 16 Week 18 games at `13:00` on `2027-01-10`. The site will print "Sunday 1:00 PM" for games that will actually be scattered across Saturday and Sunday slots. **Mitigation:** a heuristic flag — if every game in a week shares one `gametime` on one `gameday`, mark the week `schedule_tbd` and render "time TBD" instead of a time. Weeks 15–17 also carry flex risk for individual games; ESPN's true-UTC `date` is the better source once the slot is set, which is another reason to keep the ESPN scoreboard call.

**A game ends in a tie.** See §3.6 — three concrete failure paths, and `frontend.md` has no `T` glyph, no three-part record rendering and no tie row in the NFC table. Given NYG are 7-3-1 *today*, this is a day-one bug, not a seasonal one.

**GB mathematically eliminated (realistic: late December).** The rooting guide's premise collapses — every swing goes to 0.0, every band renders `--neutral-fill` with "Doesn't change Green Bay's odds," and the page becomes a wall of grey rows under a `✕ Eliminated` chip that (per §3.5) may not even be true. No spec specifies an eliminated-state layout. **Needed:** an `eliminated` mode that replaces the rooting guide with a short honest statement, keeps the schedule and NFC table, and optionally pivots to draft-order implications. Also kill the `✕ Eliminated` chip until a deterministic proof exists.

**Playoffs start (≈ Jan 9–11).** Nothing in any spec handles `seasontype=3`. Specifically: nflverse `game_type` becomes one of `REG, WC, DIV, CON, SB` — **no spec filters on it**. In January, postseason rows appear in `games.csv` and, unless filtered, the simulator will treat playoff games as regular-season games affecting records, standings and the leverage list. (The good news: `game_id` sorts lexicographically so `2026_19_*` lands after `2026_18_*` and `STABLE_ORDINAL` stays stable — the stability guarantee survives. The filter is still mandatory.) Then `R = 0`, every swing is undefined, and the site has nothing to say.

**January 5th, concretely.** Week 17 is done (GB @ home vs HOU on Mon Jan 4), Week 18 is the only week left: 16 games, all with placeholder 13:00 kickoffs, probably 0 of 16 with odds. So: all 16 games priced by Elo, all 16 kickoff times wrong, `R = 16`, the leverage list short and highly concentrated, GB possibly eliminated. The single most important page of the season is the one running on the weakest inputs. **This is the state to build and test against first**, not the comfortable Week-15 state frontend mocks.

**July 5th.** Every spec is silent. The hourly cron has fired ~4,300 more times. What actually happens: `R = 0`; `leverage` is an empty list; `L_G` ranking divides by nothing; the `2026` season's `playoffSeed` is historical; ESPN's `leagues[0].week.number` in `seasontype=4` is meaningless; and once the 2027 schedule lands in `games.csv` around May, a naive "max season" selector starts **simulating the 2027 season from zero games played** and publishing a playoff probability for a team that hasn't practised. `watchdog.yml` meanwhile fails every day from February onward — because `fetched_at` legitimately stops advancing when nothing changes — generating a daily hard-failure email forever. And `dependabot.yml` becomes the sole defense against the verified 60-day disable, since the hourly data commits stop.

**There is no end-of-life story. There needs to be one, and it is cheap:**
1. A `season_phase` field: `preseason | regular | postseason | offseason`, derived from `game_type` and dates.
2. `postseason` ⟹ freeze the final seeding, replace the rooting guide with the actual bracket result and a "final: GB finished the N seed" card.
3. `offseason` ⟹ publish a static "see you in September" page with the final standings; **skip the model entirely**; set `watchdog` `MAX_AGE_HOURS` to infinity or skip it; keep one cron/week purely as repo activity.
4. A season rollover gate: never simulate a season with fewer than, say, 4 completed games — publish the "preseason" page instead.
5. Put the season in config (`SEASON = 2026`) so rollover is one deliberate commit, not an accident. Note this also interacts with `MASTER_SEED = blake2b(b"gb-rooting-guide|2026")`, which already hardcodes the season — consistent, and worth making the single switch.

**Two smaller ones.** `infra.md`'s commit step runs `git pull --rebase --autostash` against a `fetch-depth: 1` clone — shallow rebases fail in awkward ways; use `git fetch --depth=1 && git reset`/retry, or deepen only on conflict. And the two cron lines both fire at `:17` on weekends, producing a redundant trigger that the concurrency group serializes.

---

## 6. Scope and sequencing

**Is it too big? Yes — roughly 3× too big for a first cut.** Taken literally the three specs ask for: a full 12-step NFL tiebreaker engine vectorized over 100,000 sims, a per-game Monte Carlo scoring model, an Elo system with two fitted calibration parameters, three devig methods, a two-stage variance-reduced leverage estimator across 92 games, a five-source log-odds consensus blend with staleness decay, a committed time-series history with an inline SVG chart, two self-hosted subset font families with metric-matched fallbacks, a 21-component design system, 30 model tests, a custom domain, and an hourly pipeline that fits in 8 minutes. Several of those contradict each other and two are infeasible.

### Ruthless MVP — the smallest version that is genuinely useful and honest

The product thesis is one sentence: *what do I want to happen today?* Everything that doesn't serve that is later.

1. **One data source: nflverse `games.csv`.** No ESPN, no Kalshi, **no secrets at all**. It has the schedule, scores, ties, the ESPN join id, moneylines and spreads. Fetch with `-L`/ETag.
2. **Derive everything from data**: current week, `R`, records as integer half-wins with cross-multiplied comparisons, ties from `result == 0` (strictly distinguished from unplayed), `game_type == 'REG'` filter.
3. **Game probabilities, three tiers, source recorded per game**: devigged nflverse moneyline (multiplicative) → `Phi(spread_line / 13.2)` → fixed-HFA Elo replay (HFA = 48, no fitted calibration). Publish the `p_source` mix on the page — with 64 of 92 games on Elo today, this is not optional honesty.
4. **Monte Carlo, N = 25,000, tiebreakers through step 6** (H2H, division, common games, conference, SOV, SOS), then the deterministic per-sim coin toss with a logged invocation counter. **No scoring layer, no steps 7–11.** This has precedent: nflseedR — the mature reference implementation — defaults to applying tiebreakers "through strength of schedule."
5. **GB marginals**: make playoffs, win division, full seed distribution + "miss" (they must sum to 1), bye.
6. **Leverage by filtering for all 92 games**, labelled with `eps = max(3·SE, 0.5 pp)`, three labels, GB's own games in their own section with their own axis. Paired CRN **only for GB's 6 games** (12 passes — affordable, and it's what keeps the `P(in | GB tie)` branch alive at N=25k).
7. **Deterministic clinch/elimination check**, separate from the Monte Carlo.
8. **One JSON Schema. Jinja2 build-time render. No blend** — our number is the headline, full stop.
9. **Hourly `:17`**, fail-soft, commit-on-change, Actions Pages deploy, honest `fetched_at` staleness copy (frontend §5.2 is good, ship it as written), disclaimer footer, team chips with build-time contrast resolution.
10. **Tests**: the golden orientation fixture; Philox cross-column independence; tiebreaker fixtures 1–11 and 13 from M6; tie arithmetic including a three-part record string; reproducibility; schema; one end-to-end run against today's real `games.csv`.

That is honest, complete, useful, and probably 40% of the specified work.

### Build order for the rest

1. **ESPN scoreboard, one call/run** — live scores, true-UTC kickoffs, current-week cross-check, and the cross-source consistency gate.
2. **FPI as a single named comparison row** (one call/run, `categories.names` lookup, `/100`, monotonicity sanity check). Still no blend.
3. **Payload-diff invariants and the disagreement diagnostic** (M5.5 is good; wire it to the issue, not just the log).
4. **Kalshi comparison row** — only after checking `/trade-api/v2/series` for a direct "makes playoffs" market, as data-sources §7 advises. If only the sum-of-seeds workaround exists, show it with an explicit "thin market" caveat or skip it.
5. **Tiebreak steps 7–11 + the scoring layer** — only if the step histogram shows the coin toss firing often enough to matter. Note step 10/11 needs **net touchdowns**, which `games.csv` does not carry (see §7).
6. **Paired CRN for the top league games**, after the job is instrumented and timed.
7. **Season-phase handling and the end-of-life page** — before January, not after.
8. **History chart** — once there is history. On day one it is a single point.
9. **Custom fonts, custom domain, game-day cadence** — last, and the cadence only if the job runs under ~4 minutes.

### Gold-plating to cut now

| Item | Where | Why |
|---|---|---|
| Five-source consensus blend + staleness decay | modeling M5.2–M5.3 | Three sources don't exist; the mechanism can't detect the staleness it targets (§1.2) |
| Paired CRN across 31 games | modeling M4.3 | 62 full pipeline passes on the most expensive stage (§2) |
| N = 100,000 | modeling M1.2 | The headline is rounded to whole percent with a 0.4 pp deadband; 0.32 pp SE is invisible |
| Tiebreak steps 7–11 + scoring layer | modeling M1.5, M3.1 | Deletes two N×R matrices, per-sim points rankings, and 5 of 12 steps; decides a vanishing fraction; nflseedR defaults to stopping at step 6 |
| `devig_power` + `devig_shin` | modeling M2.3 | Both specs concede <1 pp difference on two-way lines |
| Elo HFA + scale calibration fits | modeling M2.2 | Two fitted parameters from 180 games, with a documented "outside [0.7, 1.6] means miscalibrated" escape hatch that nobody will act on |
| Test #23 (stochastic dominance, re-runs perturbed) | modeling M6 | Doubles CI cost; a research check, not a gate |
| `ODDS_API_KEY` + degradation machinery | infra §5, §6, §8 row 3 | The source was disqualified (§1.10) |
| 48 retained hashed payloads + client re-render | infra §4.3 | Moot once HTML is build-time rendered (§1.7) |
| Two self-hosted font families, 4 woff2 subsets, `pyftsubset`, metric-matched `size-adjust` fallback | frontend §2.3, §7.5 | Real work for a solo owner; a system condensed stack carries the design for v1 |
| History chart | frontend §3.1, §9 #19 | No history exists; by the time it does GB's season is over. This is also the main justification for infra's commit-the-JSON decision — the 60-day-inactivity benefit is the stronger half of that argument |
| Lighthouse 100/100/100/100 as a hard gate | frontend §7.5 | Fine as an aspiration; there is no CI step for it and treating it as "a bug" invites yak-shaving |
| Light-mode token appendix | frontend §2.2 | Already marked optional — keep it that way |
| Custom domain, A/AAAA/CNAME, verified domains | infra §4.2, §8 rows 11–14 | Nothing depends on it |
| Hero count-up animation | frontend §8 | Keep if free; it's the first thing to drop under pressure |

**Credit where due:** `infra.md` is the strongest spec here — every GitHub claim I checked was correct (60-day disable, 5-minute minimum, "High load times include the start of every hour", default-branch-only, `GITHUB_TOKEN` non-recursion, 6-hour job limit, 1,000 req/hr token limit, public-repo-free runners, the 10-builds/hour cap not applying to custom Actions workflows, even the `checkout@v7.0.1` / `deploy-pages@v5.0.1` tags that contradict GitHub's own docs). Its fail-soft contract in §2.5 ("the pipeline must exit 0 when it falls back to stale data") is the single best decision in the whole handoff and should not be negotiated away. And `frontend.md`'s contrast arithmetic is exact — I recomputed CAR 4.03/4.44, NO 1.85/9.68, `--ink-2` 10.53, `--ink-4`-on-`surface-2` 4.27, `--gold` 10.20, `--border-strong` 3.63, all to the hundredth.

---

## 7. What is missing entirely

1. **The unified JSON Schema.** The one artifact all four specs depend on and none of them wrote. Three mutually incompatible sketches (§1.8). This is the first deliverable, before any code.
2. **Build-vs-reuse was never considered.** `nflseedR` already simulates NFL seasons with NFL tiebreakers and is the community reference. It's R, so not a drop-in for a Python pipeline — but it is (a) the authority to check the tiebreaker interpretation against, especially the SOV half-credit question modeling M8.2 flags, and (b) a generator for M6 test #12's "two real historical finishes with cited expected seeding." Four specs reinvented a solved problem without mentioning that it was solved.
3. **The 32-team static table** (abbr, city, nickname, primary, secondary, computed chip text colour) — required by the renderer, produced by nobody, and only half-audited for contrast (§1.4).
4. **`game_type != 'REG'` filtering.** Postseason rows land in `games.csv` in January and nothing excludes them (§5).
5. **Distinguishing `result == ''` from `result == 0`.** The most likely single line of code to silently convert 92 unplayed games into 92 ties (§3.6).
6. **Tie display.** No `T` glyph, no three-part record rendering, no tie row in the NFC table — with NYG 7-3-1 and WAS 5-5-1 live today.
7. **A bye-week row** in GB's schedule table. GB's Week 11 bye exists in the facts and in no mock.
8. **Net-touchdown data** for tiebreak steps 10/11. `games.csv` has no TD counts. The promise of "full NFL tiebreakers" cannot be met from the keystone source without pulling nflverse team stats or play-by-play (tens of MB/season). Either scope it or stop at step 6.
9. **Timezone normalization.** nflverse `gametime` is *US Eastern local*, ESPN `date` is true UTC. No spec says the pipeline must emit UTC and let the client localize — though frontend §5.2 correctly does that for the refresh timestamp, so the pattern exists and just needs applying to kickoffs.
10. **Week-18-TBD / flex detection** (§5).
11. **Season-phase handling, postseason behaviour, offseason behaviour, end-of-life** (§5). Zero coverage in four specs.
12. **A deterministic clinch/elimination proof** separate from the Monte Carlo (§3.5).
13. **Cross-source consistency gate** via the `espn` join id — identified as a drift detector in data-sources §2.1, never required anywhere.
14. **Payload-diff invariants vs. last-good** (§3, §5).
15. **`LICENSE` + `ATTRIBUTION.md`.** A public repo redistributing nflverse-derived data, with nflverse stating no license (§4).
16. **Renderer tests and any frontend CI.** No golden-HTML snapshot, no template test, no HTML validation, no axe/Lighthouse step — while frontend §7.5 makes 100/100/100/100 a requirement and §11 item 8 a manual pre-ship checklist that nobody will run hourly.
17. **Where `favicon.svg` comes from** (frontend §9 and infra's tree both reference it; nobody specifies it, and it's the likeliest place an NFL mark sneaks in).
18. **`<meta>` / Open Graph tags.** The site's whole distribution model is "the owner shares the link with friends," and there is no spec for what the share preview shows.
19. **A `robots.txt` / indexing decision for the site itself.** Given §4's reputational framing, deciding whether to let this be indexed is a one-line choice worth making deliberately.
20. **UI copy for AFC-only games.** modeling M4.5 insists these keep their true ~0.1 pp swings and must not be zeroed; frontend has no category for "this Jets–Titans game matters by a tenth of a point through strength of victory." The two honesty rules collide and need one sentence of copy.
21. **Analytics / privacy posture.** Probably "none," but say so — it matters for the no-third-party-requests budget in frontend §7.5.
22. **A documented `p_source_mix` surface.** modeling M7 emits it in metadata; frontend has nowhere to show it. With 70% of games on Elo, this is a headline-adjacent disclosure, not a debug field.

---

## 8. Verdict

**Not ready to hand to Codex.** The specs are individually strong — the infra spec is excellent and factually clean, the modeling spec's tiebreaker procedure is the most careful I've seen outside nflseedR, and the frontend spec's accessibility arithmetic is exact. But they were written in isolation and the seams are load-bearing. Handed over as-is, Codex would build three programs that don't fit together, around a data contract that doesn't exist, with a probability sign that is documented backwards and an RNG that makes every game the same game.

Three of the defects below would each, on their own, put a confidently wrong number on a public page with no test failing.

**Must change before handoff — in this order:**

1. **Write the unified JSON Schema**, with units on every numeric field, and pick the render architecture (build-time Jinja2, §1.7). Nothing else can be built correctly first.
2. **Fix the spread sign to nflverse's convention** (`positive = home favored`) across modeling M1.5/M2.1/M2.2, define one canonical `home_margin_expectation`, and add the build-failing orientation assertion (§1.1, §3.1).
3. **Fix the Philox stream derivation** to vary the key, not the counter, and add the cross-column independence test (§3.3).
4. **Delete the consensus blend.** Our simulation is the headline; FPI and Kalshi are named, timestamped comparison rows. Delete M5.2–M5.3 and frontend's "5 models" copy (§1.2).
5. **Delete frontend §4.3 rule 1** (the uncertainty gate), which would blank the rooting guide on today's data (§1.3).
6. **Delete `ODDS_API_KEY`** and the degradation machinery built on it. Zero secrets (§1.10).
7. **Cut the model to fit the runner:** N = 25,000, tiebreakers through step 6, no scoring layer, paired CRN for GB's games only, `timeout-minutes: 20`, per-stage timing logged. Game-day cadence stays off until the job is measured (§2).
8. **Add the deterministic clinch/elimination check** and stop printing 0%/100% from a Monte Carlo (§3.5).
9. **Regenerate frontend's mock data from the real Week-13 state**, or `FIXTURE_`-prefix it, and add the tie (`T`) display path (§1.6, §3.6).
10. **Reconcile the swing thresholds** to one pipeline-emitted `label` + `magnitude_bucket` (§1.9), and correct modeling M0's two factual errors — reseeding does happen, and `R = 92` must be counted from data (§3.11).

**Also worth the owner's half-hour before Codex starts:** read nflseedR's tiebreaker article. If its interpretation of the SOV half-credit question differs from modeling M3.4, that is the one modeling rule with no authoritative text behind it, and it is cheaper to settle now than to discover in January.

Do all ten and this is a genuinely good plan with an unusually honest product spine — the fail-soft contract, the `fetched_at`/`built_at` separation, the 3-SE labelling floor, the "not enough simulations to say" state, and the no-logos decision are all correct and worth defending. Without them it is a well-documented machine for publishing a wrong number every hour.

---

### Notes for the main session

- Nothing from the user's memory was needed or used for this audit beyond what the task itself stated. Nothing new about the user surfaced that is worth saving.
- Useful artifacts left in the sandbox, if the main session wants them: `/tmp/nfldl/games.csv` (real nflverse data, 2026 season), `/tmp/aud/an.py` (the schedule/odds/sign analysis), `/tmp/aud/bench.py` (the numpy scale benchmark), `/tmp/aud/wcag.py` (the contrast verifier, including the AFC teams frontend didn't audit). No project code was written and no files were created on the user's computer.
- One standing caveat worth passing on: ESPN and Kalshi endpoints are unreachable from this sandbox, so `data-sources.md` §1–§5 remains single-sourced. Its instruction that "Codex should re-run each endpoint once and assert the paths before building on them" is correct and should survive into the handoff.
