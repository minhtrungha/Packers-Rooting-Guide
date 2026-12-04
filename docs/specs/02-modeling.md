> **Read `HANDOFF.md` first.** This spec was written independently of the other three and
> contains defects corrected in HANDOFF.md §3. Where they disagree, HANDOFF.md wins.

# Modeling & Simulation Spec

Sources verified: nfl.com/standings/tie-breaking-procedures, operations.nfl.com/the-rules/nfl-tiebreaking-procedures,
Neil Paine's NFL Elo writeup (constants), devig method comparisons.

## M0. Scope, state, invariants

~96 league games remain (32 x 6 / 2) as of 2026-12-04. All math must degrade gracefully as R -> 0.

Format: 14 playoff teams, 7 per conference. Four division winners take seeds 1-4 ordered by record;
three wild cards take seeds 5-7. The No. 1 seed gets the only first-round bye. No reseeding after the
wild-card round. **Division winners always outrank non-division-winners regardless of record** — a hard
invariant, not a tiebreaker.

### Record arithmetic (this season's live edge case)
A tie counts as one-half win and one-half loss. `win_pct = (W + 0.5T) / (W + L + T)`.
- Giants 7-3-1 -> 7.5/11 = .6818
- Commanders 5-5-1 -> 5.5/11 = .5000

Every record comparison (overall, division, conference, common games) must use this half-credit form.
**Never compare raw W or W-L integers.** Represent records internally as integer half-wins
(`hw = 2W + T`) and integer games (`g`) so all comparisons are exact integer arithmetic. This matters
because tie *detection* is an equality test, and float equality on `.681818...` produces
nondeterministic groupings.

## M1. Monte Carlo simulator

### M1.1 Algorithm
```
INPUT: completed_results (frozen), remaining_games[g] = (game_id, home, away, p_home, p_away, p_tie), N
1. U = common_random_numbers(N, R)       # fixed for the whole season, see M1.4
2. outcome[n,g] in {HOME, AWAY, TIE}
3. margin[n,g], total[n,g]               # scoring layer, M1.5 — needed for tiebreak steps 7-11
4. accumulate per-sim per-team: half_wins, games, div_half_wins, conf_half_wins,
   points_for, points_against, h2h_half_wins[pair]     (vectorized, M1.3)
5. per conference: resolve 4 division winners   (M3.1)
6. per conference: resolve 3 wild cards         (M3.2)
7. seeds 1-4 = division winners ordered by WILD-CARD tiebreakers; seeds 5-7 = wild cards
8. tally GB: made_playoffs[n], won_division[n], seed[n], bye[n]
OUTPUT: outcome matrix (RETAINED), gb_seed vector, per-team seed vectors
```
The `outcome` matrix **must be retained in memory** — the entire leverage product is conditional
filtering over it. At N=100k, R=96, `uint8` -> 9.6 MB. Do not stream-and-discard.

### M1.2 N and runtime
`SE(p_hat) = sqrt(p(1-p)/N)`

| N | SE at p=0.5 | 3*SE | SE of filtered swing |
|---|---|---|---|
| 10,000 | 0.50 pp | 1.50 pp | 1.00 pp |
| 25,000 | 0.32 pp | 0.95 pp | 0.63 pp |
| 50,000 | 0.22 pp | 0.67 pp | 0.45 pp |
| **100,000** | **0.16 pp** | **0.47 pp** | **0.32 pp** |
| 200,000 | 0.11 pp | 0.34 pp | 0.22 pp |

**Recommendation: N = 100,000.** The binding constraint is not the headline (0.16 pp is far finer than
the ~±5 pp real model uncertainty) but the *swing* estimates, which must distinguish a real 1-point
swing from noise. Make N a config constant; log wall-clock per stage.

Runtime on `ubuntu-latest` (4 vCPU, numpy, N=100k, R=96):
- uniform draws (100k x 96 float64, 77 MB): ~80 ms
- outcome categorization + accumulation matmuls: ~50-150 ms
- SOV/SOS matmuls: ~100 ms
- tiebreak resolution, configuration-grouped (M1.3): ~2-6 s
- GB tallies + 192 conditional filters: ~0.3 s
- paired-CRN refinement, top ~25 games + all GB games: ~60-180 s

**Total sim+analysis ~1.5-4 min; whole Action under 6 min.** ~150 min/day of runner time — free on a
public repo. If it must be faster: drop refinement to the top 10 games and N to 50,000 (under 60 s).

**Do not write a per-simulation Python loop.** 100k sims x a Python tiebreaker function is
minutes-to-hours and will time out. If the tiebreak stage dominates, the lever is pushing more steps
into the vectorized layer, not multiprocessing.

### M1.3 Vectorizing the tiebreakers (the non-obvious part)
NFL tiebreakers are *group-relative* (head-to-head and common games are defined among the tied clubs),
so there is no single global sort key. The trick:

> The number of distinct tie *configurations* is tiny even when the number of tied sims is huge. A
> division tie is a subset of 4 teams (<=11 non-trivial subsets per division). Across 100k sims you
> will see on the order of 10^2-10^3 distinct `(boundary, frozenset_of_tied_teams)` configurations.

**Loop over configurations (dozens to hundreds); vectorize over the sims inside each.**
```python
grp = defaultdict(list)
for key, sim_idx in detect_tie_groups(half_wins, games):   # key = (conf, division|wildcard, frozenset(teams))
    grp[key].append(sim_idx)
for key, sims in grp.items():
    order[sims] = resolve_group_vectorized(key, sims, stats)
```
`detect_tie_groups` is itself vectorized: sort each division's 4 integer win-pct keys, find equal runs.

Two precomputations that make `resolve_group_vectorized` cheap:
- **Common opponents are schedule-determined, not result-determined.** Precompute per team-pair and
  candidate tie-set once at build time: `common_games[frozenset(teams)] -> {team: [game_idx,...]}`.
- **Completed games are constant.** Split each record into `completed_part` (scalar, computed once) +
  `simulated_part` (a matmul). Only ~6 games per team are live.

SOV and SOS are plain matmuls:
```
SOS_t = (sum over all 17 opponents of opp_win_pct) / 17
SOV_t = (sum_{games t won} opp_win_pct + 0.5 * sum_{games t tied} opp_win_pct) / (W_t + 0.5*T_t)
```
Official language is terse ("combined record of all opponents a team defeated"), so the half-credit
treatment of tied games in SOV is **our documented interpretation**, not quoted rule text. Put it in a
docstring. If a team has zero wins SOV is undefined — define as 0.0 and document.

SOV/SOS depend on **all 32 teams including AFC teams**, which is why AFC-only games have small but
nonzero leverage on GB.

### M1.4 RNG seeding — reproducibility and hour-to-hour stability
**The single most important design decision for product quality.** If the seed changes each run, the
headline jitters ±0.2-0.5 pp every hour from pure simulation noise and the rooting labels flicker.
Requirement: **the number moves only when the world moves.**

1. **One master seed, constant for the entire season.**
   `MASTER_SEED = int.from_bytes(blake2b(b"gb-rooting-guide|2026", digest_size=8).digest(), "big")`.
   Hard-code it. Do **not** derive it from time, git SHA, or a hash of completed results — a rotating
   seed causes a visible discontinuity on top of the real one.
2. **Per-game independent counter-based streams, keyed by a stable game id.** Each game gets a
   permanent ordinal `k` (rank of `game_id` in the sorted list of all 272 schedule ids — fixed for the
   season, independent of which games remain).
```python
def uniforms_for_game(game_id, N):
    k = STABLE_ORDINAL[game_id]
    rng = np.random.Generator(np.random.Philox(key=MASTER_SEED, counter=k))
    return rng.random(N)
```
   Philox is counter-based, so column *k* is bit-identical every run regardless of which other games
   exist. **Never** use one `default_rng(seed).random((N, R))` for the whole matrix: the column a game
   lands in shifts as games complete, so every column re-rolls.
3. **Outcome from the uniform must be monotone in the probabilities:**
```
u < p_home                  -> HOME
p_home <= u < p_home+p_tie  -> TIE
else                        -> AWAY
```
   A line moving -3 to -3.5 (p_home .58 -> .60) flips exactly the ~2% of sims with u in [.58,.60).

**Variance, stated honestly.** The *level* still carries sampling error (0.16 pp at N=100k, p=.5). That
error is a fixed deterministic bias given the seed — it does not shrink hour to hour and does not
fluctuate. The *change* between consecutive runs is near-noiseless: identical uniforms mean
`p_t - p_{t-1}` reflects only genuinely flipped sims. This is common random numbers across time.

4. **Display hygiene on top of CRN.** Round the headline to the nearest whole percent and apply a
   0.4 pp deadband: update the displayed value only when `|p_new - p_displayed| > 0.004`. Store
   `probability`, `probability_display`, `probability_prev`, `delta_since_last_build`.

### M1.5 Scoring layer (tiebreak steps 7-11)
```
margin_mean = -spread_home            (spread_home negative when home favored)
margin ~ Normal(margin_mean, 13.2), rounded, resampled if 0 unless outcome==TIE
total  ~ Normal(44.0, 10.5), rounded, clipped to >= |margin|, parity-matched
home_pts = (total + margin)/2 ;  away_pts = (total - margin)/2
```
Sample `|margin|` from a half-normal and apply the outcome's sign; `margin = 0` iff `outcome == TIE`.
These only decide steps >= 7, which resolve a vanishing fraction of seeds, so the approximation is
adequate — but it must exist so the tiebreaker is complete. **Log a counter of how often each tiebreak
step was the deciding step** so the assumption is auditable.

Tie probability for unplayed games (NFL averages ~1 tie per 270 games):
`p_tie = 0.0075 * exp(-|spread|/8.0)`, clipped to [0.0005, 0.0085]. Tunable constant, not a rule.
Existing ties (NYG, WAS) are *data*, not modeled.

## M2. Per-game win probability

### M2.1 Source hierarchy
1. **Devigged two-way moneyline** from a sharp book (Pinnacle/Circa; else consensus of >=3 books).
   Only if the quote is < 24 h old.
2. **Spread-implied.** More liquid, less vig-contaminated: `p_home = Phi(-spread_home / 13.2)`.
   Cross-check against (1); if they differ by > 4 pp, prefer spread-implied and log it.
3. **Elo** (M2.2) — will cover most of the remaining ~96 games, since books post lines ~1-2 weeks out.

Record the source per game (`p_source: "market" | "spread" | "elo"`) and surface the mix on the
methodology page. Mixing sources is fine; pretending it is all market data is not.

### M2.2 Elo spec
Constants (FiveThirtyEight / Neil Paine NFL Elo): K = 20; HFA ~65 Elo historically (~2.6 pts);
MoV multiplier `ln(|PD|+1) * (2.2 / ((ELOW-ELOL)*0.001 + 2.2))`; `Pr(A) = 1/(10^(-ELODIFF/400) + 1)`;
Elo-to-spread = Elo difference / 25; preseason regressed one-third toward 1505.

```python
HFA_ELO = 48.0; K = 20.0; MEAN = 1505.0

def win_prob(elo_home, elo_away, hfa=HFA_ELO):
    d = (elo_home + hfa) - elo_away
    return 1.0 / (10.0 ** (-d / 400.0) + 1.0)

def elo_to_spread(elo_home, elo_away, hfa=HFA_ELO):
    return -((elo_home + hfa) - elo_away) / 25.0     # negative => home favored

def update(elo_home, elo_away, home_pts, away_pts, hfa=HFA_ELO):
    e_home = win_prob(elo_home, elo_away, hfa)
    pd = home_pts - away_pts
    s_home = 1.0 if pd > 0 else (0.5 if pd == 0 else 0.0)
    adj_home, adj_away = elo_home + hfa, elo_away
    if pd == 0:                      # ln(0+1)=0 would freeze the update
        pd_eff = 1
        elo_w, elo_l = min(adj_home, adj_away), max(adj_home, adj_away)   # tie favors underdog
    elif pd > 0:
        pd_eff, elo_w, elo_l = abs(pd), adj_home, adj_away
    else:
        pd_eff, elo_w, elo_l = abs(pd), adj_away, adj_home
    mult = math.log(abs(pd_eff) + 1.0) * (2.2 / ((elo_w - elo_l) * 0.001 + 2.2))
    delta = K * mult * (s_home - e_home)
    return elo_home + delta, elo_away - delta        # zero-sum
```

Two deliberate deviations, implement as written and document:
- **HFA = 48, not 65.** The 65 figure is the long-run historical average; modern NFL HFA is ~1.5-2.0
  points, i.e. 38-50 Elo. Keep it a config constant and *calibrate* it: fit the value minimizing
  squared error between `elo_to_spread` and this season's actual closing spreads. Set HFA = 0 for
  neutral-site/international games (flag them in the schedule table).
- **Tie handling in the MoV multiplier.** `ln(|0|+1) = 0` makes a tie produce zero rating change, which
  is wrong — a tie is information. Use `pd_eff = 1` from the underdog's perspective as above.

**Initialization.** Preferred: carry prior-season-final Elo, regress one third toward 1505
(`elo_start = 1505 + (2/3)*(elo_prev_final - 1505)`), then replay this season's completed games.
Fallback: start all 32 at 1505 and replay. An 11-game cold start produces **under-dispersed** ratings
(favorites systematically under-favored). Required mitigation: after replaying, fit a scalar `s`
minimizing squared error between `s*(elo_i - 1505)`-implied spreads and observed closing spreads; apply
`s` to all ratings. Log `s`; outside [0.7, 1.6] means the Elo fallback is miscalibrated — report it on
the methodology page.

### M2.3 Devig math
`q_i = 1/dec_i`, `S = sum q_i`, overround `S - 1`.
- Multiplicative: `p_i = q_i / sum_j q_j`
- Power/odds-ratio: `p_i = q_i^c` with `c > 1` solved so `sum q_i^c = 1` (bisection)
- Shin: `p_i = (sqrt(z^2 + 4(1-z)*q_i/S) - z) / (2(1-z))`, `z` solved by bisection

For balanced -110/-110 markets all methods agree almost exactly; differences in unbalanced markets are
typically under 1%. Shin gives slightly more extreme fair odds than multiplicative; power sits between.

```python
def devig_multiplicative(q):
    s = sum(q); return [x / s for x in q]

def devig_power(q, lo=0.5, hi=3.0, tol=1e-12):
    f = lambda c: sum(x ** c for x in q) - 1.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0: lo = mid
        else:          hi = mid
        if hi - lo < tol: break
    c = 0.5 * (lo + hi)
    return [x ** c for x in q]
```
**Default multiplicative; power when lopsided.** If `max(q) <= 0.80` use multiplicative; if
`max(q) > 0.80` use power. Multiplicative implicitly assumes vig proportional to probability, which
misprices heavy favorites (favorite-longshot bias); power/Shin correct that. NFL regular-season
favorites almost never exceed -400 (q ~ 0.80), so multiplicative covers nearly everything — but the
branch costs nothing. Skip Shin: same bisection, same numerical neighborhood, extra unestimated
parameter. Reject any quote with negative overround or > 0.10 (stale/mis-scraped); fall through.

## M3. NFL tiebreakers — full ordered procedure

### M3.1 Division (clubs in the same division with identical win-lost-tied pct)
Two clubs: (1) head-to-head; (2) division record; (3) common games; (4) conference record;
(5) strength of victory; (6) strength of schedule; (7) best combined conference ranking for points
scored and points allowed; (8) best combined league-wide ranking for same; (9) net points in common
games; (10) net points in all games; (11) net touchdowns in all games; (12) coin toss.

Three or more clubs: same 12 steps, except Step 1 is head-to-head record *among the tied clubs*.

Restart: if two clubs remain tied after one or more are eliminated, restart at Step 1 of the two-club
format; if three remain after a fourth is eliminated, restart at Step 1 of the three-club format.

### M3.2 Wild card
Step 0: if the tied clubs are in the same division, apply the division tiebreaker instead.

Two clubs: (1) head-to-head if applicable; (2) conference record; (3) common games (**minimum four**);
(4) strength of victory; (5) strength of schedule; (6) combined conference ranking pts for/against;
(7) combined league-wide ranking; (8) net points in conference games; (9) net points all games;
(10) net TDs all games; (11) coin toss.

Three or more clubs: (1) **apply the division tiebreaker to eliminate all but the highest-ranked club
in each division**; (2) head-to-head **sweep** (applies only if one club beat all others or lost to all
others); (3) conference record; (4) common games (min four); (5) SOV; (6) SOS; (7) combined conference
ranking; (8) combined league ranking; (9) net points conference; (10) net points all; (11) net TDs;
(12) coin toss.

Restart for wild cards: two remaining after elimination -> Step 1 of the two-club format; three
remaining after a fourth is eliminated -> **Step 2** of the three-club format (not Step 1).

Second and third wild cards: repeat the procedure after each is identified. Before proceeding to Step
2, eliminate all but the highest-ranked club in each division. If the top-ranked club from a division
qualifies, the original seeding within that division stays the same for later applications.

### M3.3 The three rules naive implementations get wrong
1. **Reduce to one club per division FIRST** in a 3+ club wild-card tie, before any head-to-head. A
   naive sort by conference record is wrong whenever two same-division clubs are in the tie group.
2. **Only one club advances per step, then restart.** It is not a stable multi-key sort.
```python
def resolve(tied, kind):            # kind in {"division", "wildcard"}
    order, remaining = [], list(tied)
    while len(remaining) > 1:
        winner = run_steps(remaining, kind)      # returns exactly ONE club
        order.append(winner); remaining.remove(winner)
    order.extend(remaining)
    return order
```
   `run_steps` must also handle a step eliminating *some but not all* clubs: the surviving subset
   restarts from the appropriate step for its new size.
3. **Head-to-head in multi-club wild-card ties is SWEEP-ONLY.** A 2-1 record among three clubs
   separates nobody at that step. The division multi-club rule is different (best record, no sweep
   requirement). **Two different functions; do not share one.**

### M3.4 Supporting rules
Common-opponent comparisons use winning *percentage* (teams may have played different numbers).
The wild-card common-games step requires a **minimum of four** — if fewer, **skip the step entirely**,
do not score it as a tie.

Combined ranking: add rank in points scored to rank in points allowed; lower total wins. Clubs tied in
a category **share** that rank and the next club keeps its actual position (two tied for first both get
1, third-place club gets 3). This is `rankdata(method="min")`, not average or dense.

Seeding order among qualifiers: **home-field priority among division winners uses WILD-CARD
tiebreakers**; priority among wild-card qualifiers uses division tiebreakers if they share a division,
wild-card tiebreakers otherwise. Note the inversion — easy to get backwards.

### M3.5 Deterministic coin toss
Must be random *across* simulations (a 50/50 coin must contribute 50/50) and deterministic *given* the
simulation index.
```python
def coin_rank(sim_index, teams, context):
    key = f"{SEASON}|{sim_index}|{context}|{'-'.join(sorted(teams))}".encode()
    h = hashlib.blake2b(key, digest_size=16).digest()
    return deterministic_permutation(sorted(teams), h)
```
`context` distinguishes e.g. `"nfc-north-div"` from `"nfc-wc2"`. Log `coin_toss_invocations` — more
than a few per thousand sims means something upstream is wrong (probably a scoring bug making steps
7-11 always tie).

## M4. Leverage / rooting-guide math — the heart of the product

### M4.1 Core method: one batch, conditional filtering
Because every game is sampled independently given its probability, filtering stored results on
`outcome[:, g] == o` yields an **unbiased i.i.d. sample from the exact conditional distribution** under
the model. No re-simulation needed for the first pass; no bias introduced.
```python
made = gb_made_playoffs                 # bool array (N,)
for g in remaining_games:
    col = outcome[:, g]
    mask_h, mask_a = (col == HOME), (col == AWAY)
    p_h = made[mask_h].mean()           # P(GB in | home wins)
    p_a = made[mask_a].mean()           # P(GB in | away wins)
    n_h, n_a = mask_h.sum(), mask_a.sum()
```
Compute for **all ~96 remaining league games**, not just NFC games and not just GB's games.

### M4.2 Definitions
**Swing** (headline "root for" number), signed toward home:
```
swing_G = P(GB in | home wins) - P(GB in | away wins)
```
Display `root for <team>` where team = home if swing > 0 else away, magnitude `|swing|` in pp.

**Leverage** (ranking metric) = expected absolute move in GB's playoff probability:
```
L_G = sum_o P(G=o) * | P(GB in | G=o) - P(GB in) |
```
For a two-outcome game with `p = P(home win)`, the law of total probability gives the closed form:
```
L_G = 2 * p * (1 - p) * |swing_G|
```
This behaves correctly: a huge swing behind a 95% certain favorite (2*.95*.05 = 0.095) ranks below a
coin-flip game with a third the swing. Rank the week by `L_G` descending. Optionally expose
`sd_G = sqrt(p(1-p)) * |swing_G|` for a volatility sort. **Do not rank by raw |swing|** — it promotes
games already decided in expectation.

Sum `sum_G L_G` over the week as a "how much is on the line this week" scalar for the header.

**Noise-aware labeling.** The two filtered sub-samples are disjoint, hence independent:
```
SE(swing) = sqrt( p_h(1-p_h)/n_h + p_a(1-p_a)/n_a )
```
At N=100k, p_game=0.5 that is 0.32 pp; at N=50k, 0.45 pp.
```
eps_G = max(3 * SE(swing_G), 0.005)          # 3 SE, floored at 0.5 pp
|swing| <  eps_G          -> "doesn't matter"   (no rooting instruction)
eps_G <= |swing| < 0.03   -> "slight lean"      (shown, de-emphasized)
|swing| >= 0.03           -> "root for X"       (headline)
```
3 SE rather than 2 because we test ~96 games per build: at 2 SE (95%) we would expect ~5 games per week
labeled "root for" purely from noise; at 3 SE the expected false-positive count is ~0.26 per build. The
0.5 pp floor exists because a sub-0.5 pp swing is below the resolution the product can honestly
display even when statistically real. **This is the rule that prevents telling someone to root for
noise.** Write it as a single `label_game()` function and unit-test it.

### M4.3 Variance reduction: paired CRN for the games that matter
Filtering wastes the CRN advantage (disjoint sub-samples). The better estimator re-simulates both
branches on the same uniforms, forcing game `g`:
```python
def paired_swing(g, U, N):
    out_h = outcome_matrix_with_forced(U, g, HOME)
    out_a = outcome_matrix_with_forced(U, g, AWAY)
    y_h = seed_pipeline(out_h).gb_made
    y_a = seed_pipeline(out_a).gb_made
    d = y_h.astype(np.int8) - y_a.astype(np.int8)
    return d.mean(), d.std(ddof=1) / np.sqrt(N)
```
Every sim where game `g` does not change GB's fate contributes exactly `d_i = 0`, so variance collapses
to the flip rate. If a fraction `f` of sims flip, `SE(swing) ~ sqrt(f/N)`:

| flip rate f | SE at N=50k | 3*SE |
|---|---|---|
| 2% | 0.063 pp | 0.19 pp |
| 5% | 0.100 pp | 0.30 pp |
| 10% | 0.141 pp | 0.42 pp |
| 25% | 0.224 pp | 0.67 pp |

A 3-7x improvement, and **self-scaling**: genuinely irrelevant games get `swing = 0.0000 ± 0.0000`
instead of `0.1 ± 0.45`.

Two-stage pipeline:
1. **Stage 1 (cheap):** one base batch + filtering for all ~96 games -> rank by `L_G`.
2. **Stage 2 (precise):** paired-CRN for the **top 25 by `L_G` plus all remaining GB games** (~31
   games x 2 passes). Mark each game `precision: "filtered"` or `"paired"` in the JSON.

### M4.4 Games GB plays in
Condition on three outcomes: GB win, GB loss, GB tie. Headline
`swing = P(in | GB win) - P(in | GB loss)`. Expose `P(in | GB tie)` only when `n_tie >= 400` — use the
*forced* (paired) estimator for GB games so the tie branch gets a full N rather than ~750 filtered
sims. GB games always appear first in the UI regardless of `L_G` rank, always at stage-2 precision.

Copy note: for GB's own games `L_G` is typically the largest in the league, so a pure leverage sort
would bury the "other games to watch" story. Sort GB games into their own section.

### M4.5 Conditional-probability pitfalls
**Correlation between games.** Filtering gives the *exact* conditional distribution under the
generative model, so correlation is faithfully represented, not a bias. Two consequences: (a) swings
are **not additive** — `P(GB in | A and B) != P(GB in) + swing_A + swing_B`; the UI must never imply
they add. A combined-scenario feature must use joint filtering (`mask_A & mask_B`) subject to the
sub-sample floor. (b) If a future version samples team strength once per sim (model uncertainty),
games become genuinely correlated and filtering on `g` also shifts the posterior over team strength —
still correct conditioning, but a GB-irrelevant game can then show a nonzero swing because its result
is *informative*. Document that as intentional if added; it does not arise in the v1 independent model.

**Irrelevant games.** No bias, but small noisy swings. The paired estimator returns exactly 0;
filtering returns `0 ± SE` — precisely why the 3 SE threshold exists. AFC-only games do have genuinely
nonzero swings via SOV/SOS, typically well under 0.2 pp. Keep them with their true tiny values, bucket
as "doesn't matter," and **do not hard-code AFC games to zero** — that is a lie the validation tests
would otherwise catch.

**Sample starvation.** Minimum sub-sample for a displayed conditional: **`n_o >= 400`** (SE <= 2.5 pp
at p=0.5). At N=100k this binds only for `p_o < 0.004` — essentially tie branches and joint
conditioning. When `n_o < 400`, emit `{"p": null, "n": n_o, "status": "insufficient_sample"}` and have
the site display "not enough simulations to say" — **never a number.** Log a build-level warning
listing any game/outcome pair that hit the floor.

### M4.6 Output shape
```json
{
  "game_id": "2026_15_MIN_SEA",
  "week": 15, "home": "SEA", "away": "MIN",
  "p_home": 0.564, "p_source": "market",
  "p_gb_in_home": 0.412, "n_home": 56400,
  "p_gb_in_away": 0.471, "n_away": 42850,
  "swing": -0.059, "se_swing": 0.0021, "precision": "paired",
  "leverage": 0.0290,
  "label": "root_for_away", "root_for": "MIN",
  "rank_this_week": 3
}
```

## M5. Consensus blending

### M5.1 Adapters
Each source returns `{p, as_of, source, games_complete} | None`. **Never let an adapter failure fail
the build** — wrap each in try/except, log, return `None`.

Candidates: our simulation; ESPN FPI; NFL.com; nfelo; and a devigged betting-market "Packers to make
the playoffs" futures price (a genuinely independent signal — include it if obtainable). All external
ones are scrapes or semi-public endpoints and **will break**; the adapter contract and the graceful
degradation path matter more than any individual scraper.

### M5.2 Blend in log-odds space
```python
def logit(p, eps=2e-3):
    p = min(max(p, eps), 1 - eps); return math.log(p / (1 - p))

def blend(sources):                    # [(p, w), ...]
    W = sum(w for _, w in sources)
    z = sum(w * logit(p) for p, w in sources) / W
    return 1.0 / (1.0 + math.exp(-z))
```
**Why log-odds.** (a) The logit is the natural scale for combining evidence — a weighted logit mean is
the geometric mean of odds, the standard and better-calibrated pooling rule, whereas the linear average
is systematically under-confident at the extremes. (b) It cannot approach impossible values and treats
2%->4% as comparable to 48%->65%, matching how these numbers are used. (c) It is invariant to which
side you state (`blend(P(in)) == 1 - blend(P(out))`). For a mid-range number the difference is a few
tenths of a point; it becomes large late in the season when GB's odds get extreme — exactly when it
matters. Clip to [0.002, 0.998] before taking logits.

**Clinched/eliminated override.** If GB is mathematically in or out, the simulation returns exactly 1.0
or 0.0 and must **bypass the blend entirely** — a stale source at 3% must not drag a mathematically
eliminated team to 1%. Publish 0%/100% with `"status": "eliminated" | "clinched"` and show external
sources only as a disagreement note.

### M5.3 Weights and staleness
| source | base weight |
|---|---|
| our simulation | 0.30 |
| betting-market futures (devigged) | 0.25 |
| nfelo | 0.15 |
| ESPN FPI | 0.15 |
| NFL.com / other published model | 0.15 |

Renormalize over whatever is available. Our sim gets the largest single weight because it is the only
source whose currency we can verify, but it is deliberately under half so the headline is genuinely a
consensus.

Staleness decay, comparing each source's `games_complete` to ours (`delta`):
```
delta == 0 and age < 12h  -> w_eff = w
delta == 0 and age >= 12h -> w_eff = 0.6 w
delta == 1..2             -> w_eff = 0.4 w
delta >= 3  or age > 72h  -> w_eff = 0        (drop; mark "stale")
```
If `games_complete` is not scrapeable, infer it from the standings on the source's page, or fall back
to age-only decay.

**Degradation floor.** If total effective weight from *external* sources falls below 0.35, do not
publish a blended number — publish our simulation alone with `"consensus_basis": "own_model_only"` and
a visible note. Blending one stale source into our model and calling it a consensus is worse than
saying we have one model.

### M5.4 Displaying disagreement honestly
Publish alongside the headline: every source's own probability with `as_of` and whether it was
down-weighted or dropped; `spread_pp = max(p) - min(p)`; `dispersion` = sd of logits; and a one-line
verbal summary ("Models range from 31% (FPI) to 44% (nfelo)").

Show the range as a band around the headline, **not as error bars** — it is model disagreement, not
sampling error, and our sampling error of 0.16 pp is invisible by comparison. Do not conflate them.

### M5.5 Sanity check
```
gap = | logit(p_ours) - logit(p_consensus_excluding_ours) |
gap > 0.75  (odds ratio > 2.1)            -> "disagreement_flag": true
|p_ours - p_consensus_ex_ours| > 0.10     -> "disagreement_flag": true
```
When flagged the build must (a) still publish, (b) set the flag so the site can render a short note,
and (c) write a diagnostic block to the Action log: our seed probabilities, division-title probability,
implied win probabilities for GB's remaining games, and the top-5 teams by probability of taking the
last wild card. Most real causes are mechanical — stale schedule, wrong tie record (NYG/WAS are the
obvious candidates), mis-signed spread, tiebreaker bug — and that block is what makes them findable.
**Do not auto-correct our model toward the consensus; that hides bugs.**

## M6. Validation tests the agent must write

**Tiebreakers (`tests/test_tiebreakers.py`)** — hand-built fixtures, each isolating one step:
1. Two-club division tie decided at step 1 (head-to-head), both directions.
2. Two-club division tie with head-to-head split 1-1 -> falls through to division record.
3. Three-club division tie where one club swept the others at step 1.
4. Three-club division tie where step 1 separates only the *bottom* club, leaving two tied -> must
   restart at **step 1 of the two-club format**; result must differ from a naive stable sort.
5. Four-club division tie, one eliminated, three left -> restart at **step 1 of the three-club format**.
6. Three-club wild-card tie spanning two divisions -> reduce-to-one-per-division must run **before**
   any head-to-head; assert the answer differs from the version that skips it.
7. Three-club wild-card tie with head-to-head 2-1/1-1/1-2 and no sweep -> step 2 separates **nobody**;
   must advance to conference record.
8. Wild-card two-club tie with only 3 common games -> step **skipped**, not scored as a tie.
9. Wild-card 3->2 after elimination -> restart step 1 two-club; 4->3 -> restart **step 2**, not step 1.
10. Combined ranking with a tie in points scored -> both get rank 1, next club gets rank 3.
11. **Tie-game arithmetic:** 7-3-1 vs 8-3-0 (.6818 vs .7273, not tied); 7-3-1 vs 7-4-0 (.6818 vs
    .6364); 7-3-1 vs 8-4-0 (.6818 vs .6667); genuine ties 9-6-1 vs 9-6-1; 9-6-1 vs 9-7-0 (.5938 vs
    .5625). Also assert division/conference/common sub-records apply half credit.
12. At least two real historical finishes with cited expected seeding, as end-to-end regressions.
13. Coin-toss determinism: same `(sim_index, teams, context)` -> same result across runs and processes;
    across 100k sim indices the coin favors each club within 3 SE of 50%.

**Distributional invariants (`tests/test_invariants.py`)**:
14. `sum_{s=1..7} P(GB seed = s) + P(GB miss) == 1.0` exactly (counts over the same N).
15. For each seed `s`, `sum_{NFC teams} P(team = seed s) == 1.0` exactly.
16. Exactly 4 division winners and 3 wild cards per sim; no team twice; seed 1 unique.
17. `P(GB wins division) <= P(GB makes playoffs)` and `P(GB bye) <= P(GB wins division)`.
18. Every team's simulated games played == 17 in every sim.

**Law of total probability (`tests/test_conditional.py`)**:
19. For every game: `sum_o (n_o/N) * p_hat(GB in | G=o) == p_hat(GB in)` to 1e-12. This is an **exact
    algebraic identity** when using *empirical* frequencies `n_o/N` (both sides reduce to
    `sum_o k_o / N`), so it is a hard assertion, not a statistical one. **Highest-value test in the
    suite** — catches mask/index misalignment, off-by-one game indexing, and conditionals accidentally
    computed from a different batch. Substituting *model* probabilities `p_o` breaks the identity by
    O(1/sqrt(N)); a separate looser test (3 SE) can check that version as a sampler sanity check.
20. Filtered and paired-CRN swings for the same game agree within
    `3 * sqrt(SE_filtered^2 + SE_paired^2)`. Catches bugs in the forced-outcome path.

**Monotonicity (`tests/test_monotonicity.py`)**:
21. For every remaining GB game: `P(GB in | GB wins) >= P(GB in | GB loses)`, same for division and
    bye. Assert with 3 SE tolerance and **log rather than hard-fail** on small violations — a GB win
    raises GB's own SOV but also feeds opponents' SOS, so a pathological non-monotone case is
    theoretically constructible via tiebreakers. Treat > 1 pp as a hard failure, 0-1 pp as a warning
    with the game logged.
22. `P(GB in | GB wins out)` is the max over all conditioning and `P(GB in | GB loses out)` the
    minimum — a bracketing test.
23. Stochastic dominance: raising any `p_home` for a game GB benefits from must not decrease
    `P(GB in)` (re-run perturbed; 3 SE tolerance).

**Reproducibility (`tests/test_rng.py`)**:
24. Two runs with identical inputs produce **byte-identical** JSON.
25. Removing a completed game from the remaining set leaves all other games' uniform columns
    bit-identical (the Philox-per-game-id property). **This test protects the hour-to-hour stability
    guarantee** — without it a future refactor to `random((N,R))` silently reintroduces jitter.
26. Perturbing one game's `p_home` by 0.01 changes `P(GB in)` by < 1 pp and flips roughly `0.01*N`
    sims' outcome in that column only.

**Consensus (`tests/test_consensus.py`)**:
27. Blending identical sources returns that value; log-odds blend is order- and side-invariant.
28. All external sources unavailable -> `consensus_basis == "own_model_only"`, build succeeds.
29. A source returning garbage (None, NaN, 1.7, a string) -> dropped, logged, build succeeds.
30. Eliminated/clinched override bypasses the blend.

## M7. Module breakdown
```
src/
  config.py              MASTER_SEED, N_SIMS, HFA_ELO, K, MARGIN_SD, P_TIE_*, thresholds, weights
  data/
    schedule.py          all 272 games; STABLE_ORDINAL; neutral-site flags; precomputed common sets
    results.py           completed games -> records (half-win integers), points, h2h
    odds.py              book scrape/API -> moneylines + spreads, freshness
    external_probs.py    one adapter per consensus source -> Optional[SourceProb]
  model/
    devig.py             devig_multiplicative, devig_power, devig_shin, choose_method
    elo.py               win_prob, elo_to_spread, update, season_replay, regress_preseason,
                         calibrate_hfa, calibrate_scale
    game_probs.py        source hierarchy -> (p_home, p_away, p_tie, p_source) per remaining game
  sim/
    rng.py               uniforms_for_game (Philox per stable ordinal), outcome_matrix,
                         outcome_matrix_with_forced
    standings.py         vectorized records, div/conf records, points, SOV, SOS, combined ranks
    tiebreakers.py       division_steps, wildcard_two_club_steps, wildcard_multi_club_steps,
                         resolve (restart loop), coin_rank
    seeding.py           division winners -> wild cards -> seeds 1-7; per-sim seed vectors
    simulate.py          orchestration; returns SimBatch(outcome, seeds, gb_* tallies)
  analysis/
    outcomes.py          GB marginals: make/division/seed/bye + SEs
    leverage.py          filtered pass (all games), paired-CRN pass (top-k + GB), swing, leverage,
                         label_game
    consensus.py         logit blend, staleness decay, dispersion, disagreement_flag
  build/
    emit_json.py         public JSON: headline, sources, seeds, per-game leverage, metadata
tests/                   as in M6
```
Design rules: `tiebreakers.py` must have **zero** dependence on numpy-vs-scalar — write each step
against a `(sims_subset, teams_in_group)` view so the same code path is exercised by the scalar unit
fixtures and the 100k-sim production run. That shared path is what makes the tiebreaker tests
meaningful.

`emit_json.py` must include a `metadata` block with `N_SIMS`, `MASTER_SEED`, `generated_at`,
`last_completed_game`, `p_source_mix`, `tiebreak_step_histogram`, `coin_toss_invocations`, and
`warnings[]`. The methodology page is a product feature here, and those counters are what let anyone
check that the thing is honest.

## M8. Two flags
1. **The 1 pp honesty problem is the real design constraint.** With naive filtering at N=50k the noise
   floor on a swing is ~1.3 pp (3 SE), which would classify many genuinely meaningful games as
   "doesn't matter." Paired CRN (M4.3) fixes this (3-7x tighter, self-scaling). **If the budget gets
   cut, cut N before cutting paired CRN.**
2. **One rule not verifiable in official language:** the half-credit treatment of tied games inside
   *strength of victory*. Official text says only "combined record of all opponents a team defeated."
   The half-credit interpretation is ours (M1.3). It matters only for NYG and WAS this season and only
   at tiebreak step 5 — worth a line on the methodology page rather than silence.
