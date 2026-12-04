> **Read `HANDOFF.md` first.** This spec was written independently of the other three and
> contains defects corrected in HANDOFF.md §3. Where they disagree, HANDOFF.md wins.

# Data Sources Spec

Research date 2026-12-04. Legend: [CALL] = live endpoint hit and real JSON read this session.
[DOCS] = verified from documentation only. [UNVERIFIED] = could not confirm, treat as a guess.

## 0. State correction
As of 2026-12-04 ESPN's default scoreboard reports `leagues[0].week.number = 13`. GB's next game is
**Week 13 at New Orleans, 2026-12-06T18:00Z**. GB is 6-5 (`recordSummary "6-5"`,
`standingSummary "4th in NFC North"`, `playoffSeed 8.0`). Week 11 was the bye.
**Codex must derive the current week at runtime, never hardcode it.**

Verified GB results through Week 12 [CALL]:
```
2026_01_GB_MIN  GB 22 @ MIN 39      2026_07_GB_DET  GB 17 @ DET 20
2026_02_GB_NYJ  GB 20 @ NYJ 17      2026_08_CAR_GB  CAR 19 @ GB 27
2026_03_ATL_GB  ATL 35 @ GB 14      2026_09_GB_NE   GB 45 @ NE 27
2026_04_GB_TB   GB 17 @ TB 14       2026_10_MIN_GB  MIN 30 @ GB 10
2026_05_CHI_GB  CHI  7 @ GB 31      (Week 11 = bye)
2026_06_DAL_GB  DAL 13 @ GB 23      2026_12_GB_LA   GB 13 @ LA 26
```

## 1. ESPN

### 1.1 Scoreboard [CALL]
```
https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard
https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?week=14&seasontype=2&dates=2026
```
`seasontype`: 1=pre, 2=regular, 3=post, 4=off.

**Critical gotcha [CALL]:** `dates=2026` alone is a **calendar year**, not a season.
`?dates=2026&seasontype=2&limit=400` returned a **3.09 MB** payload whose earliest event was
2026-01-03 (a *2025*-season Week 18 game), mixing two seasons, with `leagues[0].week` absent.
**Do not pull a whole season in one call. Loop weeks 1-18 with explicit `week=N`.**
Other accepted `dates` forms [DOCS]: `YYYYMMDD`, `YYYYMMDD-YYYYMMDD` (max 13 months).

| Need | Path |
|---|---|
| Kickoff (UTC) | `events[].date` — ISO-8601, always `Z`. `status.type.detail`/`shortDetail` are **US Eastern strings** — never parse those for time math |
| Game state | `events[].competitions[0].status.type.state` in `pre`/`in`/`post`; plus `.name` (`STATUS_SCHEDULED`, `STATUS_IN_PROGRESS`, `STATUS_FINAL`), `.completed` |
| Home/away | `competitions[0].competitors[].homeAway` — **order is not guaranteed; filter on the field, never assume index 0 = home** |
| Score | `competitors[].score` — **a STRING** here (`"0"`) |
| Record | `competitors[].records[]` where `type=="total"` -> `.summary` ("7-4") |
| Week | `events[].week.number`; `leagues[0].week.number` for current week |
| Colors | `competitors[].team.color`, `.alternateColor` — 6-hex, **no `#`** |

**Shape inconsistency to normalize [CALL]:** on `/scoreboard`, `score` is a string (`"0"`). On
`/teams/GB/schedule` it is an object `{"value":39.0,"displayValue":"39"}`.

### 1.2 Team schedule [CALL]
```
https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/GB/schedule?season=2026&seasontype=2
```
Accepts the abbreviation `GB` (ESPN numeric team id for GB is **9**). Per event:
`week = {"number":1,"text":"Week 1"}`, `competitors[].score = {"value":39.0,...}`,
`competitors[].winner` (bool — handy, absent from `/scoreboard`). `team.alternateColor` is **absent**
here but present on `/teams/GB`.

### 1.3 Team detail [CALL]
```
https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/GB
https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams          (all 32)
```
`color "204e32"`, `alternateColor "ffb612"`, 17 logo variants, rich `record.items[]` (named stats:
`wins`, `losses`, `winPercent`, `playoffSeed` 8.0, `pointDifferential` -8.0, `divisionRecord`,
`leagueWinPercent` 0.4444, `streak` -2.0, `gamesPlayed` 11.0), and **`nextEvent`** —
`"GB @ NO"`, `date "2026-12-06T18:00Z"`. Cheapest "next game" source for the hero.

### 1.4 Standings — wrong host in the original brief [CALL]
`site.api.espn.com/.../nfl/standings` **FAILED**. The working endpoint is on `site.web.api.espn.com`:
```
https://site.web.api.espn.com/apis/v2/sports/football/nfl/standings?region=us&lang=en&contentorigin=espn&type=0&level=3&sort=winpercent%3Adesc
```
`level=3` -> NFL -> `children` (AFC/NFC) -> `children` (4 divisions) -> `standings.entries[]`.
Each entry has `team{...}` + a **flat `stats[]`** of `{name,abbreviation,value,displayValue}`.
Names present [CALL]: `wins`, `losses`, `ties`, `winPercent`, `playoffSeed`, `gamesBehind`, `streak`,
`pointsFor`, `pointsAgainst`, `differential`, `divisionWins/Losses/Ties`, `divisionRecord`,
`lockedDivRank`. Plus record-summary objects with `type` in `total`/`home`/`road`/`vsdiv`/`vsconf`.

**Tiebreaker caveat [CALL]:** there is **no** `vsconf` win-percentage stat here — conference record
arrives only as a `"7-1"` **string** to parse. (`leagueWinPercent` *is* a real number on `/teams/GB`.)
**Head-to-head and common games must be computed from the full game list** (nflverse, below).

Core-API alternative [DOCS]:
`https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/types/2/groups/{7|8}/standings`
— **8 = AFC, 7 = NFC**.

### 1.5 Core API — avoid for schedule [CALL]
`.../seasons/2026/types/2/weeks/14/events` returns a **`$ref` graph**: 15 events = 15 extra HTTP calls,
and the `$ref`s come back as **`http://`** (upgrade yourself). One `site.api` scoreboard call replaces
~16 core calls. **Use the core API only for per-game FPI predictors (4.1).**
`.../teams/9/projection` **FAILED** when called [CALL] — do not rely on it.

### 1.6 Logo CDN + colors [CALL]
```
https://a.espncdn.com/i/teamlogos/nfl/500/{abbr}.png            # standard
https://a.espncdn.com/i/teamlogos/nfl/500-dark/{abbr}.png       # dark-mode
https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/{abbr}.png
https://a.espncdn.com/i/teamlogos/nfl/500-dark/scoreboard/{abbr}.png
```
All four confirmed for `gb` and `lar`. A GUID-keyed family also exists but **GUIDs are opaque; do not
build URLs from them.** Colors 6-hex without `#`; GB = `204e32` / `ffb612`.
**Do not hot-link the CDN from a public Pages site** — ESPN-asset dependency and ToS risk.
(See the frontend spec: the recommended design uses no logos at all.)

## 2. Alternatives and fallbacks

### 2.1 nflverse — the keystone source [CALL, real curl]
The commonly guessed URL `releases/download/nflverse_data/schedules.csv` is **404**. Correct asset is
tag `schedules`, file `games.csv`:
```
https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv      # 200, 2,193,813 B
https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet  # 200
https://github.com/nflverse/nflverse-data/releases/download/schedules/games.rds      # 200
https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv.gz   # 200
# games.qs -> 404
```
Near-identical mirror: `https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv`

**Freshness [CALL]:** `Last-Modified: Fri, 04 Dec 2026 18:16:08 GMT` on a fetch at 18:29 GMT — rebuilt
13 minutes earlier. Supports `ETag`/`If-None-Match` for cheap conditional GETs.
Coverage: 2026 season = 272 rows through `2026_18_DAL_WAS` (2027-01-10).

46 columns:
```
game_id,season,game_type,week,gameday,weekday,gametime,away_team,away_score,home_team,
home_score,location,result,total,overtime,old_game_id,gsis,nfl_detail_id,pfr,pff,espn,ftn,
away_rest,home_rest,away_moneyline,home_moneyline,spread_line,away_spread_odds,
home_spread_odds,total_line,under_odds,over_odds,div_game,roof,surface,temp,wind,
away_qb_id,home_qb_id,away_qb_name,home_qb_name,away_coach,home_coach,referee,stadium_id,stadium
```
Real rows [CALL]:
```
2026_13_GB_NO , week 13, 2026-12-06 13:00 ET, GB @ NO, espn=401873099, ml -271/+222, spread_line -5.5
2026_14_BUF_GB, week 14, 2026-12-13 20:20 ET, BUF @ GB, espn=401873122, ml -151/+128, spread_line -3
2026_15_MIA_GB, week 15, 2026-12-20 13:00 ET, MIA @ GB, espn=401873133, (no odds yet)
```

Three things make this the keystone:
1. **`espn` column = the ESPN event id** -> a free exact join key; use it to reconcile and to detect
   ESPN schema drift.
2. **`away_moneyline`/`home_moneyline`/`spread_line` are already present** -> simulation inputs with
   **zero API keys and zero rate limits**.
3. Full-season game list in one file -> head-to-head and common-games tiebreakers computable offline.

`gametime` is **US Eastern local** and `gameday` a local date — combine and convert, or prefer ESPN's
true-UTC `date`. Free, no auth, no published rate limit, permissively licensed and built for
redistribution — **attribute nflverse**. Pin column names by header lookup, never by index.

**GitHub API caveat:** listing releases via `api.github.com` was 403 in the research sandbox (session
policy, not GitHub). Release-asset *downloads* over plain HTTPS worked. **Fetch the fixed asset URL
directly; do not resolve releases through the API.** Inside a real Action, `GITHUB_TOKEN` gives
5,000 req/hr anyway.

### 2.2 NFL.com [DOCS]
`/standings` and `/playoff-picture` are **JS-rendered React apps; no stable public JSON**. Published
probabilities appear only inside weekly editorial articles with a new URL slug every week.
robots.txt is permissive but there is nothing machine-readable to take. **Not recommended.**

### 2.3 TheSportsDB [DOCS]
v1 free key `123`; v2 is premium-only ($9/mo). Free tier 30 req/min. **Blockers:** docs give no NFL
league id, and `lookuptable.php` (standings) is "limited to featured soccer leagues ONLY". No license
terms stated. **Schedule backstop at best; not a standings source.**

### 2.4 SportsDataIO — disqualified [DOCS]
Free tier is a **"Scrambled Free Trial"**: data is deliberately scrambled ("realistic but not real")
and the site states it **"cannot be used for analysis or display."** **Do not use.**

### 2.5 api-sports / API-NFL [DOCS]
Free 100 req/day. Hourly polling = 24/day for one endpoint, so free technically fits but leaves no
headroom for retries. Requires a key. **Viable paid fallback, awkward free one.**

### 2.6 Wikipedia [DOCS]
Free, CC BY-SA 4.0 (**attribution + share-alike required**), wants a descriptive `User-Agent`.
Hand-edited, hours-to-days stale, wikitext parsing is brittle.
**Human cross-check only; never in the hourly path.**

## 3. Published playoff probabilities

| Source | Machine-readable? | Brittleness | ToS / hourly concern |
|---|---|---|---|
| **ESPN FPI** [CALL] | **YES — real JSON, no key** | Low-med (index-positional) | ESPN undocumented API; see §5 |
| **Kalshi** [CALL] | **YES — official public REST, no auth** | **Lowest** | robots.txt does not touch the API |
| nfelo [DOCS] | No public API | High (HTML) | robots.txt **`Disallow: /api/`** for every agent |
| FTN / DVOA, The Athletic/NYT, PFF | No | High | Paywalled. **Do not scrape.** |
| Inpredictable | Unknown | High | Endpoint **failed to fetch** — [UNVERIFIED] |
| SumerSports, numberFire, playoffpredictors | Not confirmed / not a model | — | [UNVERIFIED] |

### 3.1 ESPN FPI — fully decoded [CALL]
```
https://site.web.api.espn.com/apis/fitt/v3/sports/football/nfl/powerindex?region=us&lang=en&limit=40
# optional: &season=2026 &sort=projections.probmakeplayoffs:desc   (sort IS honored)
```
**The label mapping is the hard part.** Each `teams[].categories[]` element has only
`{name, displayName, totals, values, ranks}` — **no names inline**. The index->name mapping lives in
the **top-level `categories`** array, where `labels[i]` <-> `names[i]`:
```json
{"name":"projections",
 "labels":["PROJ W","PROJ L","WIN OUT%","WIN CONF%","WIN DIV%","PLAYOFFS%","PLAYOFFS%","MAKE NC%","WIN NC%","MAKE CC%"],
 "names":["projectedw","projectedl","probwinout","probwinconf","probwindiv","probmakeplayoffs",
          "probmakedivplayoffs","probmaketitlegame","probwintitle","probmakeconfchamp"]}
```
Live Green Bay `projections` [CALL]:
```json
"totals":["9.7","7.3","0.2%","-","6.7%","51.9%","24.9%","3.8%","1.5%","9.4%"],
"values":[9.685,7.283,0.2,null,6.7,51.9,24.9,3.8,1.5,9.4]
```
Decoded: projected **9.7-7.3**; win out 0.2%; **win NFC North 6.7%**; **make playoffs 51.9%**; reach
divisional round 24.9%; reach conference championship game 9.4%; reach Super Bowl 3.8%; win it 1.5%.

**Traps for Codex:**
- ESPN's names are **recycled college-football labels**. `probmaketitlegame` = reach the **Super Bowl**;
  `probwintitle` = **win** the Super Bowl; `probmakeconfchamp` = reach the **conference championship**.
  `probwinconf` is **null for the NFL** (`"-"`).
- The array order is **not** the playoff ladder — `probmakeconfchamp` sits at index **9**, logically
  between 6 and 7. Sanity-check monotonicity (GB: 51.9 >= 24.9 >= 9.4 >= 3.8 >= 1.5).
- **Never hardcode indices.** Read `categories[name=="projections"].names`, build a name->index map.
  If `names` is missing or its length != `totals` length, fail the FPI block and keep last-good JSON.
- `values` are **percent numbers (51.9), not fractions.** Divide by 100.
- `limit=40` covers all 32 teams in one call. `currentValues.conference:"9"` is a filter param, not a
  team id.

Cross-checks [CALL]: BUF 100%, SF 100% / 14.7 projected wins, DEN 99.6%.

### 3.2 Kalshi — market-implied probability [CALL]
Series **`KXNFLSEED`**, per-conference per-seed markets. Confirmed live, **unauthenticated**:
```
https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNFLSEED&status=open&limit=20
```
```json
{"markets":[{"ticker":"KXNFLSEED-27NFC6-GB","event_ticker":"KXNFLSEED-27NFC6",
  "yes_sub_title":"Green Bay",
  "yes_bid_dollars":"0.0500","yes_ask_dollars":"0.1000","last_price_dollars":"0.1700",
  "volume_fp":"379.96","open_interest_fp":"374.96",
  "close_time":"2027-02-07T15:00:00Z","status":"active"}]}
```
Event tickers follow `KXNFLSEED-27{NFC|AFC}{1..7}`; market tickers append `-{TEAM}`.

**Derivation:** the seven NFC seeds are mutually exclusive, so
`P(GB makes playoffs) = sum_{k=1..7} P(GB = NFC seed k)`.
Use the **bid/ask midpoint**, not `last_price` — GB's last trade (0.17) sits *outside* the current
0.05/0.10 spread, i.e. stale. Mid = 0.075. Then **renormalize**: each seed event's 16 team prices
should sum to ~1; divide by the actual sum to strip the overround.

Gotchas [CALL]: prices are **fixed-point dollar strings** (`"0.1800"`), **not integer cents**; `title`
is deprecated (use `yes_sub_title`); volume/OI are fixed-point **strings**; the query-`status` enum
(`unopened/open/paused/closed/settled`) **differs** from the response `status` enum
(`initialized/inactive/active/...`) — passing `status=open` returns `"status":"active"`. Paginate via
`cursor`; `limit` max 1000. Docs state public market-data endpoints need no API key; **no published
rate limit for unauthenticated reads** — be polite and cache.

**Caveat:** thin volume (GB OI ~375 contracts) and a 5-point spread make this a **noisy** probability.
Blend it; do not lead with it.

### 3.3 Practical consensus reality
Only **two** external sources are genuinely automatable: **ESPN FPI** (model) and **Kalshi** (market).
Everything else is paywalled, API-less, or unverifiable. Therefore:
- Compute **your own simulation** as the primary number.
- Show **FPI** and **Kalshi-implied** as two named comparison columns.
- **Do not** scrape nfelo / FTN / The Athletic / PFF hourly. Cite and link out instead.
- Label every blended number with its components and timestamps.
  **A "consensus" of 2 is a comparison, not a consensus — say so in the UI.**

## 4. Win probabilities and devig

### 4.1 ESPN per-game FPI predictors [CALL]
```
https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{EVENT_ID}/competitions/{EVENT_ID}/powerindex/{TEAM_ID}?lang=en&region=us
```
On event 401873099 (GB @ NO), team 9: `teampredptdiff = 6.356`, `gameprojection = 73.854` (**a percent,
not a fraction**), `matchupquality = 44.108`. `teamchanceloss`, `teamchancetie`, `oppfpi` were
**absent** — do not depend on them. **One call per team per game** (~32/week for a full slate).

### 4.2 ESPN embedded sportsbook odds — no API key [CALL]
The scoreboard payload already carries DraftKings odds including moneylines:
```json
"competitions":[{"odds":[{
  "provider":{"name":"DraftKings"},"details":"MIN -6","overUnder":39.5,"spread":6.0,
  "moneyline":{"home":{"close":{"odds":"+232"},"open":{"odds":"-225"}},
               "away":{"close":{"odds":"-284"},"open":{"odds":"+185"}}}}]}]
```
**Moneylines are at `competitions[0].odds[0].moneyline.{home,away}.{close,open}.odds`** — American-odds
**strings** with a leading `+`/`-`. They are **not** in `awayTeamOdds`/`homeTeamOdds` (those hold only
`favorite`/`underdog`/`favoriteAtOpen`/`team`), and there is **no `current` object**.

Combined with nflverse's numeric moneylines, **no betting-odds vendor is needed at all.**

### 4.3 The Odds API [DOCS]
Sport key `americanfootball_nfl`. **Credit cost = markets x regions** per call. Headers
`x-requests-remaining`/`-used`/`-last`. The docs page does not state the free-tier quota; the commonly
cited 500 credits/month is [UNVERIFIED], and **500 credits != 500 requests**. At 1 market x 1 region,
hourly = ~720 credits/month, which **exceeds a 500-credit free tier**.
**Skip unless you want multi-book consensus, and then poll every 6 h.**

### 4.4 Pinnacle [UNVERIFIED]
No free public API; access via paid aggregators or unofficial scraping.
**Not hourly-safe from a public Action. Skip.**

### 4.5 Devig math
**American -> decimal:** `A < 0: d = 1 + 100/|A|`; `A > 0: d = 1 + A/100`.
Worked example: `-284 -> 1.35211`, `+232 -> 3.32000`.
**Raw implied:** `q_i = 1/d_i` -> 0.73958 and 0.30120; `sum q = 1.04078`, overround **4.078%**.

- *Multiplicative (default):* `p_i = q_i / sum q` -> 0.71060 / 0.28940
- *Additive:* `p_i = q_i - (sum q - 1)/n` -> 0.71919 / 0.28081
- *Power:* solve `sum q_i^k = 1` by bisection on `k in [0.5, 1.5]`. Best simple correction for
  **favorite-longshot bias**; multiplicative systematically over-prices heavy favorites.
- *Shin:* solve for insider fraction `z`. Overkill for two-way NFL lines.

**Use multiplicative for two-way moneylines** (methods differ by <1 point at a 4% hold) and state the
method in the UI. **Use power** if you later devig 7-way seed markets or futures.

### 4.6 Spread -> win probability (fallback)
nflverse `spread_line` is populated well before moneylines for distant weeks.
`p_home_win = Phi(spread_line_home_favored_points / sigma)`, `sigma ~ 13.0-13.5` (13.45 conventional).
**Note the sign convention: positive = HOME favored** (`2026_14_BUF_GB` has `spread_line = -3` with BUF
away, i.e. BUF favored by 3). **Verify the sign against a known favorite every run** — a flipped sign
silently inverts every simulation.

## 5. robots.txt / ToS and hourly-safety

**`www.espn.com/robots.txt` [CALL] — the biggest red flag in this project.** It issues a blanket
`Disallow: /` to `GPTBot`, `anthropic-ai`, `CCBot`, `ChatGPT-User`, `Google-Extended`, `claritybot`,
`Omgilibot`, `Omgili`, `FacebookBot`, `Bytespider`. No `Crawl-delay`. `/apis/` and the
`site.api`/`site.web.api` subdomains are not mentioned.

Nuance: **robots.txt is per-host.** `www.espn.com`'s file does not govern `site.api.espn.com`,
`site.web.api.espn.com`, or `sports.core.api.espn.com`. `https://site.api.espn.com/robots.txt` failed
to fetch [CALL] — most likely none is served, which under the standard means no stated restriction.
But: the ESPN hidden API is **undocumented, unversioned, unsupported**, with **no public developer ToS
granting use** and no SLA; ESPN's site Terms prohibit commercial exploitation of its content; and the
explicit `anthropic-ai`/`GPTBot` blocks show ESPN is **actively hostile to automated consumption**.

**Guidance, stated plainly:**
1. **Hourly is defensible; do not go faster.** Keep to **<=4 ESPN calls per run** (one scoreboard week,
   one standings, one FPI, one team). Set a descriptive `User-Agent` identifying the repo. Honor
   `ETag`/`If-Modified-Since`. Add jitter so you are not exactly on :00.
2. **Cache and degrade.** Commit last-good JSON; on any non-200 or schema mismatch serve the cached
   blob with a visible timestamp rather than retrying in a loop.
3. **Attribute and disclaim.** Credit ESPN, nflverse, Kalshi by name; state the site is unofficial.
   Reproduce **numbers only**, never ESPN article text or editorial content.
4. **Do not hot-link `a.espncdn.com`** from Pages.
5. **Never scrape paywalled models** (FTN/DVOA, The Athletic/NYT, PFF) — ToS breach regardless of
   robots.txt.
6. **Design so ESPN is replaceable.** nflverse `games.csv` + the `espn` join column means ESPN can be
   dropped for schedule/scores/odds in one adapter swap. **Build that adapter boundary on day one.**

Other robots.txt [CALL]: **Kalshi** blocks only `/ideas`, `/sign-up?`, `/search` for AI agents and
explicitly allows `/docs/`; `/api` and `trade-api` are not mentioned and Kalshi publishes these as
public market-data endpoints -> **clearly hourly-safe**. **nfelo** sets `Disallow: /api/` for every
group -> **its data endpoints are off-limits**. **GitHub release assets / raw.githubusercontent** are
purpose-built for programmatic fetching -> unrestricted.

## 6. Final recommendation table

| What it feeds | Primary | Fallback | Hourly-safe |
|---|---|---|---|
| Current week number | ESPN `/scoreboard` -> `leagues[0].week.number` | nflverse max week with scores + date math | Yes (cap ~4 ESPN calls/run) |
| Full schedule, kickoff times | **nflverse `games.csv`** | ESPN `/scoreboard?week=N`, looped 1-18 | Yes (nflverse unrestricted) |
| Live scores + game state | ESPN `/scoreboard?week=N&seasontype=2&dates=2026` | nflverse scores (lags ~hours) | Yes, 1 call/run |
| Records, standings, seeds | ESPN `site.web.api` `/standings?level=3` | `/teams/GB` -> `record.items[]`; else compute from nflverse | Yes, 1 call/run |
| Head-to-head & common games | **Computed from nflverse `games.csv`** | ESPN `vsdiv`/`vsconf` strings (partial) | Yes |
| GB next game / hero | ESPN `/teams/GB` -> `nextEvent` | nflverse first GB row with empty score | Yes |
| Moneylines & spreads | **nflverse `away_moneyline`/`home_moneyline`/`spread_line`** | ESPN `odds[0].moneyline.*.close.odds` | Yes — **no vendor key needed** |
| Per-game win probability | **Own devig + sim** | ESPN `/powerindex/{TEAM_ID}` -> `gameprojection` | Yes, but budget calls |
| Published playoff prob (model) | ESPN FPI `probmakeplayoffs` via `categories.names` | Cached last-good | Yes, 1 call/run |
| Published playoff prob (market) | **Kalshi `KXNFLSEED`, sum seeds 1-7, bid/ask mid, renormalized** | FPI only | Yes — cleanest ToS of any source |
| Team colors | ESPN `/teams` — **snapshot once, commit** | Hardcoded palette | Yes (do not refetch hourly) |
| Team logos | **Not used** (see frontend spec) | — | Do not hot-link |
| DVOA / nfelo / Athletic / PFF | — | Link out, cite, no fetch | **No** |
| NFL.com probabilities | — | none | **No** — nothing machine-readable |
| SportsDataIO free tier | — | none | **No** — scrambled data |

**Suggested hourly budget: 4 ESPN calls + 1-2 Kalshi + 1 conditional nflverse GET (ETag) ~ 7
requests/hour.** Modest and defensible.

## 7. What could not be verified
- `curl` could not reach ESPN, Kalshi, The Odds API, Wikipedia, TheSportsDB from the research sandbox
  (egress allowlist). Everything marked [CALL] was verified through WebFetch against the live endpoint
  — real 2026 values, so the paths are sound, but read through a summarizer rather than raw bytes, and
  payloads over ~100 KB were truncated. **Codex should re-run each endpoint once and assert the paths
  before building on them.**
- Inpredictable failed to fetch — existence and shape [UNVERIFIED].
- SumerSports, numberFire, playoffpredictors.com: no odds endpoint confirmed [UNVERIFIED].
- The Odds API free-tier quota not stated on its own docs page [UNVERIFIED].
- Kalshi auth for `/markets`: docs ambiguous (`security: []` yet a documented 401); the unauthenticated
  call **succeeded**, but there is no published rate limit for anonymous reads.
- `KXNFLSEED` completeness: event tickers confirmed for NFC 3/5/6/7 and AFC 4/6, and GB in `27NFC6`.
  All 14 seed events were **not** enumerated. A dedicated "team makes playoffs" Kalshi series may exist
  — **check `/trade-api/v2/series` before relying on the sum-of-seeds workaround.**
- ESPN FPI cadence is not published; one snapshot observed. **Do not claim an update frequency in the
  UI — show the fetch timestamp instead.**
