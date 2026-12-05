> **Read `HANDOFF.md` first.** This spec was written independently of the other three and
> contains defects corrected in HANDOFF.md §3. Where they disagree, HANDOFF.md wins.

# Infrastructure & CI Specification — Packers Playoff Rooting Guide

**Target implementer:** Codex (AI coding agent). **Owner:** single developer, minimal maintenance.
**Verification note:** every GitHub-specific claim below was checked against GitHub docs and action release pages on 2026-12-04. Facts I verified are cited inline. Where GitHub's own documentation contradicts the actions' release pages, I flag it explicitly rather than guessing (see §2.6).

---

## 0. Executive decisions

| Decision | Choice | Why |
|---|---|---|
| Repo visibility | **Public** | Standard runners are free on public repos; hourly job costs $0. §3 |
| Generated data | **Commit to repo AND deploy via Pages artifact** (hybrid) | Gives free odds history, solves the 60-day auto-disable, and makes stale fallback trivial. §1.2 |
| Pages publishing | **Actions deploy flow** (`configure-pages` → `upload-pages-artifact` → `deploy-pages`) | Not branch-based. §4.1 |
| Cron minute | **`:17`, never `:00`** | GitHub documents the top of every hour as a high-load window. §2.1 |
| Game-day cadence | **Yes — one extra cron line** | Near-zero complexity cost. §2.3 |
| Pipeline failure | **Fail soft, report loud** | Pipeline exits 0 with `status:"stale"`; a separate step opens an issue. §2.7 |
| Cache busting | **Content-hashed data file + `version.json` fetched `no-store`** | Pages forces `Cache-Control: max-age=600` and it cannot be changed. §4.3 |

---

## 1. Repository layout

### 1.1 Tree

```
packers-playoff-guide/
├── .github/
│   ├── workflows/
│   │   ├── refresh.yml          # hourly: fetch → validate → commit → build → deploy
│   │   ├── ci.yml               # PR gates: ruff, mypy, pytest, schema check
│   │   └── watchdog.yml         # daily: verify live site freshness (see §2.2 caveat)
│   └── dependabot.yml           # keeps action pins current; also = repo activity
├── pipeline/
│   ├── __init__.py
│   ├── __main__.py              # `python -m pipeline` entrypoint
│   ├── config.py                # env/secret resolution, source toggles
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── base.py              # Source protocol: fetch() -> dict, name, requires_key
│   │   ├── standings.py         # keyless (public endpoints)
│   │   ├── odds.py              # needs ODDS_API_KEY; degrades to no-op if absent
│   │   └── schedule.py
│   ├── scenarios.py             # rooting-guide logic (who to root for)
│   ├── http.py                  # retry/backoff/timeout wrapper — ALL network via here
│   ├── model.py                 # dataclasses mirroring the JSON Schema
│   ├── render.py                # writes site/data/*, version.json, build.json
│   └── validate.py              # jsonschema validation, importable + CLI
├── schemas/
│   ├── payload.schema.json      # THE data contract. Deploy gate. Versioned.
│   └── version.schema.json
├── data/                        # ← COMMITTED generated output (canonical)
│   ├── latest.json              # current payload; committed only when changed
│   └── history/
│       └── 2026-12.jsonl        # append-only, one line per successful run
├── site/                        # static site source (hand-written)
│   ├── index.html
│   ├── assets/
│   │   ├── app.js               # fetches version.json → hashed data file
│   │   ├── style.css
│   │   └── favicon.svg
│   └── data/                    # .gitignore'd — populated at build time
│       └── .gitkeep
├── tests/
│   ├── conftest.py
│   ├── fixtures/                # recorded upstream responses (offline CI)
│   │   ├── standings_ok.json
│   │   ├── odds_ok.json
│   │   └── odds_500.json
│   ├── test_scenarios.py
│   ├── test_http_retry.py
│   ├── test_stale_fallback.py   # asserts exit 0 + status=="stale"
│   └── test_schema_contract.py  # fixture payload validates against schema
├── docs/
│   ├── ARCHITECTURE.md
│   ├── RUNBOOK.md               # "site is stale / broken" → what to click
│   └── DATA_CONTRACT.md
├── .gitignore                   # site/data/* (except .gitkeep), .venv, __pycache__
├── pyproject.toml               # deps + [tool.ruff] + [tool.mypy] + [tool.pytest]
├── requirements.lock            # pip-compile output; cache key + reproducibility
├── Makefile                     # two-command local dev (§7)
└── README.md
```

### 1.2 Commit generated JSON, or Pages artifact only?

This is the pivotal architectural question. **Recommendation: commit it** (hybrid — commit the canonical JSON *and* deploy via artifact).

| | **A. Commit to repo** | **B. Artifact only** |
|---|---|---|
| Historical odds charts | Free. `data/history/*.jsonl` is a ready time-series; `git log -p data/latest.json` is a second, independent record | **Impossible retroactively.** Pages serves only the current deployment; you'd need to add external storage later and would have zero back-history |
| 60-day auto-disable | **Solved as a side effect** — an hourly commit is repository activity, so the inactivity clock never advances | Not addressed; needs a separate keep-alive hack |
| Stale-data fallback | Trivial: `actions/checkout` already places the last good payload on disk. Fetch fails → don't overwrite → deploy what's there | Needs the job to re-download its own live site's JSON, or reach into a prior artifact. Fragile |
| Auditability / rollback | `git revert` a bad payload; every deploy traceable to a commit | Artifacts expire; no diff |
| Git history bloat | Real but bounded — see arithmetic below | None |
| Simplicity | One extra job step + `contents: write` | Marginally simpler |

**Bloat arithmetic.** Payload ~20 KB. With *commit-only-if-changed* (mandatory — see the commit step in §2.8), the offseason and overnight hours collapse to near-zero commits. Worst case, all 24 hourly runs change: 24 × 365 = 8,760 revisions/yr. Git delta-compresses successive near-identical JSON blobs in packs to roughly 1–3 KB effective, so **~10–30 MB/yr**. GitHub's documented limits give Pages source repos a *recommended* 1 GB, so this is comfortable for a decade. The append-only `history/*.jsonl` files delta-compress even better (a pure append is a near-free delta).

Mitigations baked into the design, which remove the remaining objection:
- Commit only on content change (hash compare) — the single biggest reducer.
- Keep history in monthly `.jsonl` files, not one file per run, so the tree doesn't grow unboundedly in file count.
- `fetch-depth: 1` in every workflow, so CI clone time never degrades regardless of history length.
- If the log ever becomes genuinely unwieldy, the escape hatch is cheap: move `data/` to an orphan `data` branch, keeping `main`'s history clean, without changing the pipeline.

The decisive point: the owner has said he *may* want historical odds charts. Option B forecloses that permanently, and the data to build them is being thrown away every hour. Option A's cost is tens of megabytes a year.

---

## 2. The hourly workflow

### 2.1 Scheduled runs are best-effort — handle it honestly

Verified, and this must shape both the cron and the UI:

- <cite index="79-1">"The `schedule` event can be delayed during periods of high loads of GitHub Actions workflow runs."</cite> Crucially, <cite index="79-2">"High load times include the start of every hour"</cite>, and <cite index="79-3">under heavy load "some queued jobs may be dropped."</cite>
- <cite index="79-4">"The shortest interval you can run scheduled workflows is once every 5 minutes."</cite>
- <cite index="79-5">Scheduled workflows run only on the default branch, on its latest commit</cite>, and <cite index="79-7">"This event will only trigger a workflow run if the workflow file exists on the default branch."</cite>

**Consequences for the implementer:**

1. **Cron at `:17`, not `:00`.** Scheduling at the top of the hour puts you in the documented worst-case queue.
2. **Delays of 10+ minutes are normal; dropped runs happen.** The site must never imply precision it doesn't have.
3. **Never display a "next refresh" countdown.** It would be a guess, and would be wrong often enough to erode trust.
4. **Three distinct timestamps must not be conflated.** This is the most common way a "last refreshed" display lies:

   | Field | Meaning | Use on page |
   |---|---|---|
   | `source_as_of` | when upstream says *its* data is current (if provided) | secondary, per-section |
   | `fetched_at` | when **our** pipeline last *successfully* fetched | **this is "last refreshed"** |
   | `built_at` | when the site was last built/deployed | debug footer only |

   If a fetch fails and we deploy the previous payload, `built_at` is fresh while `fetched_at` is an hour old. Showing `built_at` as "last refreshed" would be a straightforward falsehood. **The page's "last refreshed" MUST bind to `fetched_at`.**

5. **Honest copy, computed client-side from `fetched_at` age:**
   - `< 90 min` → `Updated 23 minutes ago` (neutral)
   - `90 min – 3 h` → `Updated 2 hours ago · refresh running late` (amber)
   - `> 3 h` → persistent banner: `This data is 5 hours old. Automatic refresh may be failing.` (red)
   - Always render the absolute time in the viewer's locale with a UTC title attribute.
   - Static footer text: *"Refreshes about once an hour. GitHub's scheduler is best-effort, so updates can arrive late."* — "about" and "best-effort" are doing real work here.
6. Compute relative age in the **browser**, from the ISO-8601 `fetched_at`. A server-rendered "23 minutes ago" is frozen at build time and becomes a lie within the hour.

### 2.2 The 60-day inactivity rule

Verified: <cite index="37-1">in a public repository, "scheduled workflows are automatically disabled when no repository activity has occurred in 60 days."</cite> GitHub sends a warning email some days ahead, saying the workflow will be disabled soon and that you can prevent this from the workflows page.

**Four layers of defense, in order of reliability:**

1. **Primary — the hourly commit is itself repository activity.** Because we chose to commit `data/`, the repo is never idle for 60 days while the site is working. Community reports confirm keep-alive commits prevent idling. This is the main reason the hybrid architecture in §1.2 is the right call: *the feature and the mitigation are the same mechanism.*
2. **Secondary — `dependabot.yml`** opening occasional action-bump PRs provides activity even if the pipeline is dormant (e.g. offseason with no data changes and therefore no commits).
3. **Tertiary — the warning email.** Requires account notifications to be on (§8, row 9). Tell the owner in `RUNBOOK.md` not to ignore it.
4. **Quaternary, optional — a genuinely external monitor.**

**Critical caveat about the watchdog, which the implementer must not get wrong:** a workflow cannot alert you about *its own* non-execution. If `refresh.yml` is disabled by the 60-day rule, it cannot report that. And a GitHub-hosted `watchdog.yml` is **no help for this specific failure mode**, because it is also a scheduled workflow and gets disabled by the same rule at the same time. `watchdog.yml` is therefore specified below only to catch *silent content staleness* (pipeline running but producing old data). The only true out-of-band check is an external uptime service (UptimeRobot, Healthchecks.io, cron-monitor — all have free tiers) polling `https://<site>/data/version.json` and alerting if `fetched_at` falls behind. Specify it as optional, and be clear it is the only layer that survives Actions being switched off.

Do **not** rely on `gh workflow enable` self-healing loops; they are the same class of error (a disabled workflow can't re-enable itself).

### 2.3 Game-day cadence — worth it?

**Yes, and the reason is that it costs almost nothing.** The complexity objection usually applies when you need conditional logic branching on which cron fired. Here you don't: the pipeline is idempotent and commit-on-change, so a second cron line is the *entire* change.

```yaml
  schedule:
    - cron: '17 * * * *'                      # hourly baseline
    - cron: '2,17,32,47 17-23 * * 0,6'        # Sat/Sun 17:00–23:59 UTC, every 15 min
```

Justification: a rooting guide's value *peaks* during the Sunday slate — "root for the Bears to lose" is live information. Hourly granularity during a 3-hour game window is too coarse for the site's core purpose.

Caveats to hand to Codex:
- **Cron is always UTC; there is no timezone support.** Playoff season is January = EST = UTC−5, so 17:00–23:59 UTC ≈ 12:00 p.m.–6:59 p.m. ET. The window shifts an hour under EDT; harmless for January, but note it in a YAML comment so nobody is surprised in September.
- 15 minutes is well above the documented 5-minute floor.
- Commit-on-change keeps the extra runs from producing 4× the commits.
- **Don't go below 15 minutes.** Below that, scheduler jitter (§2.1) means runs overlap and get serialized by the concurrency group, and you're paying latency for noise.

### 2.4 Recursion: what's actually needed

Verified: <cite index="80-1">"events triggered by the `GITHUB_TOKEN` will not create a new workflow run"</cite>, and <cite index="80-2">"For all other events, this behavior prevents you from accidentally creating recursive workflow runs."</cite>

**So the infinite-loop risk is already handled by GitHub.** A `GITHUB_TOKEN` push from the refresh job will not re-trigger a `push`-triggered workflow. Codex should not add complexity on the assumption that it will.

Belt-and-braces anyway, because both are free:
- Append `[skip ci]` to the bot commit message. Verified supported keywords: <cite index="83-1">`[skip ci]`, `[ci skip]`, `[no ci]`, `[skip actions]`, `[actions skip]`</cite>, which <cite index="83-2">apply only to `push` and `pull_request` events</cite> — so they can never suppress our scheduled or manual runs.
- Give `ci.yml` a `paths-ignore: ['data/**']` guard.

⚠️ **Caveat on `[skip ci]`:** <cite index="83-3">skipped workflows leave their checks in a "Pending" state, which can block merging if those checks are required.</cite> This is fine for bot commits pushed straight to `main`, but if the owner later adds required status checks plus a PR-only flow, `[skip ci]` on a PR head commit will wedge the merge button. Note it in `RUNBOOK.md`.

**This would become a real loop risk** if the owner ever swaps `GITHUB_TOKEN` for a PAT or GitHub App token (to make commits trigger other workflows). Leave a comment in the YAML saying so.

### 2.5 Failure handling contract

The single most important rule, and the one a naive implementation gets backwards:

> **The pipeline must exit 0 when it falls back to stale data.**

If it exits non-zero, the deploy step never runs — so the site keeps serving the *previous* build, whose `fetched_at` is old but whose stale *badge* was never rendered. The visitor sees confidently-presented stale data with no warning. Failing soft and deploying a payload explicitly marked `status: "stale"` is what makes the honest UI of §2.1 possible. The failure is then surfaced to the owner out-of-band (issue + email), not by breaking the deploy.

`payload.schema.json` must require:

```jsonc
{
  "schema_version": 1,
  "status": "ok" | "partial" | "stale",   // partial = some sources ok, some failed
  "fetched_at": "2026-12-04T17:19:33Z",   // last SUCCESSFUL fetch, carried forward if stale
  "built_at":   "2026-12-04T18:19:04Z",
  "data_age_seconds": 3571,
  "sources": {
    "standings": { "status": "ok",     "fetched_at": "...", "error": null },
    "odds":      { "status": "failed", "fetched_at": "...", "error": "HTTP 503 after 4 attempts" }
  },
  "degraded_sections": ["odds"],         // page hides/greys exactly these
  "teams": [ /* ... */ ],
  "scenarios": [ /* ... */ ]
}
```

Rules for `pipeline/`:
- **Never write a partial file.** Build the full payload in memory, validate against the schema, then atomically replace (`os.replace` of a tempfile). A crash mid-render must leave the last good `data/latest.json` untouched.
- **Per-source isolation.** One dead source degrades one section (`status:"partial"`); it never fails the run. Only *all* sources failing yields `status:"stale"`.
- **Retries** in `pipeline/http.py`: 4 attempts, exponential backoff with full jitter (~1s, 2s, 4s, 8s), 15s per-request timeout, ~60s per-source budget. Retry only on timeouts, connection errors, 429 and 5xx. **Never retry 4xx** other than 429 — a 401 means the key is wrong and retrying wastes a minute and may trip rate limits. Honour `Retry-After` when present. Set a descriptive generic `User-Agent`; do not put the owner's name or email in it.
- **The site must never blank.** `app.js` wraps render in try/catch; if `version.json` or the data file is unreachable or malformed, it shows a static "can't load data right now" card, never an empty page or an uncaught exception. The HTML ships with sane skeleton content, not an empty `<div id="root">`.

**Notification path** — use both:
1. **GitHub's built-in failed-workflow email.** Free, zero code. For scheduled runs the email goes to the repo owner. Requires the account notification setting (§8, row 9). Covers hard failures (crash, bad YAML, auth error).
2. **Auto-opened issue** for the soft-failure case, which produces no workflow failure and so sends no email. Must be **deduplicated** or an outage generates 24 issues/day: reuse a single open issue labelled `pipeline-failure`, and only comment if the last comment is older than 6 hours. Auto-close it on the next healthy run so the signal stays meaningful. Requires Issues enabled (§8, row 11).

### 2.6 Action versions — read this before pinning

I checked each action's releases page against GitHub's own Pages documentation and **found a genuine discrepancy the implementer must resolve, not paper over.**

| Action | Latest release (releases page, 2026-12-04) | Version in GitHub's Pages docs |
|---|---|---|
| `actions/checkout` | **v7** (v7.0.1, 20 Jul) | <cite index="88-1">`actions/checkout@v6`</cite> |
| `actions/setup-python` | **v7** (v7.1.0, 22 Oct) | n/a |
| `actions/configure-pages` | **v6** (v6.0.0, 25 Mar) | <cite index="88-2">`actions/configure-pages@v5`</cite> |
| `actions/upload-pages-artifact` | **v5** (v5.0.0, 10 Apr) | <cite index="88-3">`actions/upload-pages-artifact@v4`</cite> |
| `actions/deploy-pages` | **v5** (v5.0.1, 1 Sep) | <cite index="88-4">`actions/deploy-pages@v4`</cite> |

GitHub's documentation is lagging the releases by one major on the three Pages actions, and `upload-pages-artifact`'s own README is lagging even further (it still shows `@v3`). READMEs and docs pages are updated by hand and drift; releases pages are authoritative for what exists.

**Instruction for Codex:** use the latest-release majors in the YAML below, then **verify before first commit** with:

```bash
for a in checkout setup-python configure-pages upload-pages-artifact deploy-pages; do
  printf '%-24s %s\n' "$a" "$(gh api repos/actions/$a/releases/latest --jq .tag_name)"
done
```

If any differs, adjust. Two hard constraints:
- **`upload-pages-artifact` and `deploy-pages` must be on matching majors.** They share an artifact format; mixing majors is the classic "deployment failed, artifact not found" error.
- Major-tag pins (`@v7`) are correct for a low-maintenance personal project — they receive security patches automatically. Full-SHA pinning is the stricter supply-chain posture the owner will recognise from audit work; mention it in `ARCHITECTURE.md` as the hardening option, with Dependabot configured to bump SHAs. Don't default to it: it trades the owner's scarce attention for marginal risk reduction on first-party `actions/*`.

### 2.7 `.github/workflows/refresh.yml`

```yaml
name: Refresh data and deploy

on:
  schedule:
    # Hourly at :17 — deliberately NOT :00. GitHub documents the start of every
    # hour as a high-load window where scheduled runs are delayed or even dropped.
    - cron: '17 * * * *'
    # Game-day burst: every 15 min, Sat/Sun 17:00-23:59 UTC.
    # Cron is ALWAYS UTC (no tz support). In January (EST, UTC-5) this is
    # ~12:00pm-6:59pm ET. The window shifts 1h under EDT - fine for playoffs.
    - cron: '2,17,32,47 17-23 * * 0,6'
  workflow_dispatch:
    inputs:
      force_deploy:
        description: 'Deploy even if the data is unchanged'
        type: boolean
        default: false
      allow_stale:
        description: 'Deploy last-good data if every source fails'
        type: boolean
        default: true

# Deny by default; each job opts in to the minimum it needs.
permissions: {}

concurrency:
  # Serialises refresh runs AND Pages deploys (this is the only workflow that
  # deploys). cancel-in-progress is false: cancelling mid-push or mid-deploy is
  # worse than queueing. Job timeouts are kept short so no backlog can form.
  group: pages-refresh
  cancel-in-progress: false

env:
  PYTHON_VERSION: '3.13'
  FORCE_COLOR: '1'

jobs:
  refresh:
    name: Fetch, validate, commit, build
    runs-on: ubuntu-latest
    timeout-minutes: 8
    permissions:
      contents: write        # to commit data/ back to the default branch
      issues: write          # to open/close the failure-notification issue
    outputs:
      status:       ${{ steps.pipeline.outputs.status }}
      data_version: ${{ steps.pipeline.outputs.data_version }}
      fetched_at:   ${{ steps.pipeline.outputs.fetched_at }}
      changed:      ${{ steps.commit.outputs.changed }}
    steps:
      - name: Checkout
        uses: actions/checkout@v7
        with:
          # Depth 1 is enough: we only need the CURRENT data/latest.json as the
          # stale-fallback baseline, plus this month's history file to append to.
          # Keeps clone fast no matter how long the data history grows.
          fetch-depth: 1

      - name: Set up Python
        uses: actions/setup-python@v7
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: 'pip'
          cache-dependency-path: requirements.lock

      - name: Install dependencies
        run: |
          set -euo pipefail
          python -m pip install --upgrade pip
          pip install -r requirements.lock

      - name: Write build stamp
        id: stamp
        run: |
          set -euo pipefail
          {
            echo "built_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
            echo "run_url=${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"
            echo "commit=${GITHUB_SHA}"
          } >> "$GITHUB_OUTPUT"

      # The pipeline NEVER exits non-zero for upstream failure. It degrades to
      # status=partial|stale so the deploy still happens and the page can show an
      # honest staleness badge. A non-zero exit here means a BUG, not a dead API.
      - name: Run pipeline
        id: pipeline
        env:
          ODDS_API_KEY: ${{ secrets.ODDS_API_KEY }}   # may be empty; see §5
          BUILT_AT:     ${{ steps.stamp.outputs.built_at }}
          BUILD_RUN_URL: ${{ steps.stamp.outputs.run_url }}
          BUILD_COMMIT: ${{ steps.stamp.outputs.commit }}
          ALLOW_STALE:  ${{ inputs.allow_stale == false && '0' || '1' }}
        run: python -m pipeline --out data/ --site site/

      # DEPLOY GATE. A malformed payload must never reach Pages. This runs
      # BEFORE the commit, so a bad payload is never even recorded in history.
      - name: Validate payload against schema
        run: |
          set -euo pipefail
          check-jsonschema --schemafile schemas/payload.schema.json data/latest.json
          check-jsonschema --schemafile schemas/version.schema.json site/data/version.json

      - name: Commit data (only if changed)
        id: commit
        env:
          DATA_VERSION: ${{ steps.pipeline.outputs.data_version }}
          STATUS:       ${{ steps.pipeline.outputs.status }}
        run: |
          set -euo pipefail
          git config user.name  'github-actions[bot]'
          git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
          git add -A data/
          if git diff --cached --quiet; then
            echo 'changed=false' >> "$GITHUB_OUTPUT"
            echo 'No data change — skipping commit (keeps git history small).'
            exit 0
          fi
          echo 'changed=true' >> "$GITHUB_OUTPUT"
          # [skip ci] is belt-and-braces: GitHub already suppresses workflow runs
          # for GITHUB_TOKEN pushes. It WOULD matter if this token were ever
          # swapped for a PAT or App token.
          git commit -m "data: refresh ${DATA_VERSION} (${STATUS}) [skip ci]"
          # Rebase-and-retry in case the owner pushed while we were running.
          for attempt in 1 2 3; do
            if git push; then exit 0; fi
            echo "push failed (attempt ${attempt}), rebasing…"
            git pull --rebase --autostash origin "${GITHUB_REF_NAME}"
          done
          echo '::error::could not push data after 3 attempts'
          exit 1

      - name: Configure Pages
        uses: actions/configure-pages@v6

      - name: Upload Pages artifact
        uses: actions/upload-pages-artifact@v5
        with:
          path: site

      # --- Notification path 2: soft failures produce no workflow failure, so
      # --- GitHub sends no email. Surface them as a single deduplicated issue.
      - name: Open or update failure issue
        if: steps.pipeline.outputs.status != 'ok'
        uses: actions/github-script@v8
        env:
          STATUS:  ${{ steps.pipeline.outputs.status }}
          RUN_URL: ${{ steps.stamp.outputs.run_url }}
        with:
          script: |
            const LABEL = 'pipeline-failure';
            const { STATUS, RUN_URL } = process.env;
            const detail = require('fs').readFileSync('data/latest.json', 'utf8');
            const sources = JSON.parse(detail).sources;
            const body = [
              `Pipeline finished with \`status: ${STATUS}\`.`,
              '',
              `Run: ${RUN_URL}`,
              '',
              '```json',
              JSON.stringify(sources, null, 2),
              '```',
              '',
              'The site is still up and is flagging itself as stale/degraded.',
            ].join('\n');

            const { data: open } = await github.rest.issues.listForRepo({
              ...context.repo, state: 'open', labels: LABEL, per_page: 1,
            });

            if (open.length === 0) {
              await github.rest.issues.create({
                ...context.repo,
                title: 'Data pipeline degraded',
                labels: [LABEL],
                body,
              });
              return;
            }

            // Dedup: at most one comment every 6 hours during a long outage.
            const issue = open[0];
            const { data: comments } = await github.rest.issues.listComments({
              ...context.repo, issue_number: issue.number, per_page: 100,
            });
            const last = comments.at(-1) ?? issue;
            const ageHours = (Date.now() - Date.parse(last.created_at)) / 3.6e6;
            if (ageHours >= 6) {
              await github.rest.issues.createComment({
                ...context.repo, issue_number: issue.number, body,
              });
            } else {
              core.info(`Suppressing comment; last update ${ageHours.toFixed(1)}h ago.`);
            }

      - name: Close failure issue on recovery
        if: steps.pipeline.outputs.status == 'ok'
        uses: actions/github-script@v8
        with:
          script: |
            const LABEL = 'pipeline-failure';
            const { data: open } = await github.rest.issues.listForRepo({
              ...context.repo, state: 'open', labels: LABEL, per_page: 10,
            });
            for (const issue of open) {
              await github.rest.issues.createComment({
                ...context.repo, issue_number: issue.number,
                body: 'Recovered — pipeline reported `status: ok`. Closing.',
              });
              await github.rest.issues.update({
                ...context.repo, issue_number: issue.number, state: 'closed',
              });
            }

  deploy:
    name: Deploy to GitHub Pages
    needs: refresh
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions:
      contents: read
      pages: write        # required by deploy-pages
      id-token: write     # required: OIDC token for the Pages deployment
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy
        id: deployment
        uses: actions/deploy-pages@v5
```

Notes on choices above:
- **`permissions: {}` at top level**, elevated per job. `deploy` cannot write repo contents; `refresh` cannot deploy Pages. GitHub's docs state the deploy job <cite index="88-5">"must have a minimum of `pages: write` and `id-token: write` permissions"</cite> — `id-token: write` is non-optional because the deploy uses OIDC.
- **Deploy runs unconditionally** (no `if: changed == 'true'`). The payload embeds a freshness badge, so even an unchanged-data run should redeploy so `built_at` and the staleness state stay current. The deploy job is seconds long.
- **`environment: github-pages`** is required by the Pages deploy flow. ⚠️ If the owner adds protection rules to that environment, deploys will **queue for approval** and the hourly refresh silently stops. Flagged in §8, row 6.
- **Timeouts (8/5 min)** are deliberately far below the <cite index="86-1">6-hour per-job maximum</cite> — a hung fetch should fail fast, not burn an hour.

### 2.8 `.github/workflows/watchdog.yml`

Catches *silent content staleness*: pipeline green, data old. Re-read the §2.2 caveat — this does **not** protect against the 60-day disable, because it is itself a scheduled workflow.

```yaml
name: Watchdog

on:
  schedule:
    - cron: '41 13 * * *'      # daily, 13:41 UTC — off the top of the hour
  workflow_dispatch:

permissions: {}

jobs:
  freshness:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions:
      issues: write
    steps:
      - name: Check live site freshness
        env:
          SITE_URL: ${{ vars.SITE_URL }}      # e.g. https://user.github.io/packers-playoff-guide
          MAX_AGE_HOURS: '6'
        run: |
          set -euo pipefail
          curl -fsS --retry 3 --retry-delay 5 --max-time 30 \
               -H 'Cache-Control: no-cache' \
               "${SITE_URL}/data/version.json" -o version.json
          python - <<'PY'
          import datetime as dt, json, os, sys
          v = json.load(open('version.json'))
          fetched = dt.datetime.fromisoformat(v['fetched_at'].replace('Z', '+00:00'))
          age_h = (dt.datetime.now(dt.timezone.utc) - fetched).total_seconds() / 3600
          limit = float(os.environ['MAX_AGE_HOURS'])
          print(f'live fetched_at={fetched.isoformat()} age={age_h:.2f}h limit={limit}h')
          if age_h > limit:
              print(f'::error::live data is {age_h:.1f}h old (limit {limit}h)')
              sys.exit(1)
          PY
```

A failure here is a *hard* workflow failure, so GitHub's built-in email fires — which is exactly the behaviour wanted for "the site is quietly broken."

---

## 3. Free-tier limits and the arithmetic

### 3.1 Actions minutes

**Confirmed:** standard GitHub-hosted runners are **free in public repositories**, and that usage does not draw down included compute. GitHub's January 2026 pricing change <cite index="13-1">reduced hosted-runner prices by up to 39%</cite> and <cite index="13-2">confirmed that "runner usage in public repositories will remain free"</cite>.

One billing-model change worth knowing, since it invalidates older "2,000 free minutes" guidance: included allowances are now **dollar-denominated**, not minute-denominated. Per GitHub's billing docs the monthly included compute is **$12 (Free), $18 (Pro), $18 (Team)**, and the docs state explicitly that "the included compute usage is expressed as a monetary amount, not a fixed number of minutes or other usage units." The Linux 2-core x64 rate is **$0.006/min**.

### 3.2 The arithmetic

Per refresh cycle: `refresh` job ≈ 60–90 s, `deploy` job ≈ 20–40 s. **GitHub rounds each job up to the nearest minute, and bills per job** — so a 2-job run costs a minimum of 2 minutes. Budget **3 min/cycle** (2 + 1).

| | Cycles/month | Billed min/month |
|---|---|---|
| Hourly baseline (24/day × 30.4) | ~730 | ~2,190 |
| Game-day bursts (Jan: ~9 weekend days × 7 h × 4/h) | ~250 | ~750 |
| PR/CI runs | ~40 | ~160 |
| **Total (peak playoff month)** | **~1,020** | **~3,100** |

**Public repo:** **$0.00.** Unlimited standard-runner minutes. ✅

**Private repo:**
- 3,100 min × $0.006 = **$18.60/month** of compute.
- GitHub **Free** ($12 included) → ~$6.60/mo overage — *and Pages isn't even available*, see below.
- GitHub **Pro** ($18 included, $4/mo subscription) → $0.60/mo overage on top of the subscription. Essentially break-even on compute, but you're paying $4/mo for the plan.

**Recommendation: public, unambiguously.** Beyond cost, GitHub's Pages docs state Pages is <cite index="38-1">"available in public repositories with GitHub Free"</cite>, while private-repo Pages <cite index="38-2">requires Pro, Team, or Enterprise</cite>. So a private repo means a paid plan *and* metered minutes, to host a site whose entire content is public sports data. There is no upside. The only thing that must stay out of a public repo is the API key, and that lives in a repo secret (§5), never in the tree.

### 3.3 Pages limits

Verified from GitHub's Pages limits doc:
- Source repo: <cite index="40-1">"GitHub Pages source repositories have a recommended limit of 1 GB"</cite> — a *recommendation*, not a hard cap. Our data history (§1.2) stays well inside it.
- Published site: <cite index="40-2">"Published GitHub Pages sites may be no larger than 1 GB"</cite> — a firm limit. Our site is well under 1 MB.
- Bandwidth: <cite index="40-3">"a *soft* bandwidth limit of 100 GB per month."</cite> At ~200 KB/visit that's ~500k visits/month. A family-and-friends rooting guide will not approach this.
- Builds: <cite index="40-4">"a *soft* limit of 10 builds per hour"</cite> — **but, importantly, "This limit does not apply if you build and publish your site with a custom GitHub Actions workflow."</cite> This is precisely our setup, so the 15-min game-day cadence (4 builds/hour) is safe and wouldn't be capped even if it were higher. **This single fact is a decisive argument for the Actions deploy flow over legacy branch-based publishing**, which *would* be subject to the 10/hour cap.

Other relevant verified limits: <cite index="86-2">`GITHUB_TOKEN` is rate-limited to 1,000 requests/hour per repository</cite> (our few API calls per run are negligible), <cite index="86-3">Actions cache is 10 GB per repository</cite>, and <cite index="86-4">concurrent jobs on Free are 20</cite>.

---

## 4. Hosting and custom domain

### 4.1 Actions deploy flow vs. branch-based publishing

Use the **Actions flow**. Reasons, in order of weight:

1. **The 10-builds/hour soft limit does not apply** (§3.3) — branch-based publishing is capped, which directly conflicts with a 15-min game-day cadence.
2. No `gh-pages` branch, so no second commit stream and no force-push churn on top of the `data/` commits.
3. The build output (`site/`) never needs to be committed — only the canonical `data/` is, which is a deliberate choice, not a side effect.
4. Deploys are first-class: environment, URL output, deployment history, rollback.

⚠️ **Project-site base path.** A project site is served at `https://<user>.github.io/<repo>/`, but a custom domain serves from `/`. **Use only relative URLs** (`./data/version.json`, not `/data/version.json`) so the site works under both without a rebuild. `actions/configure-pages` exposes `base_path`/`base_url` outputs if an absolute path is ever genuinely needed; relative paths avoid the problem entirely.

### 4.2 Custom domain + HTTPS

From GitHub's custom-domain docs:

1. **Add the domain in GitHub first** (Settings → Pages → Custom domain → Save). The docs recommend doing this, and verifying the domain, *before* changing DNS.
2. **Apex DNS** — either four A records (`185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`) plus AAAA records (`2606:50c0:8000::153` through `...8003::153`), or a single `ALIAS`/`ANAME` to `<user>.github.io`. The docs advise keeping A records alongside AAAA since IPv6 adoption is still slow.
3. **`www` subdomain** — a `CNAME` to `<user>.github.io`, **without** the repository name.
4. **Verify** with `dig`; propagation can take up to 24 hours.
5. **Enforce HTTPS** — tick it in Settings → Pages once available; the option can take up to 24 hours to appear while the certificate is issued.
6. **Avoid wildcard records** like `*.example.com` — the docs specifically warn these create domain-takeover risk. (Worth flagging to this owner given the audit background: also use Settings → Pages → "Verified domains" to prevent takeover of the subdomain.)

🔴 **Gotcha Codex must handle:** with a custom Actions workflow, **no `CNAME` file is created, and any existing `CNAME` file is ignored.** The domain lives purely in the Pages setting. So: do *not* have the build write a `CNAME` into `site/` — it does nothing. (This differs from branch-based publishing, where saving the domain commits a `CNAME` file. Most blog guidance describes the branch behaviour and is wrong for our setup.)

### 4.3 Cache-control and cache busting — the part that actually breaks hourly updates

**Verified:** GitHub Pages sends `Cache-Control: max-age=600` for **all** content — a 10-minute browser cache — and per GitHub Support this header is identical for every asset on every Pages site, with **no way to alter the value**. You cannot ship a `_headers` file, a `netlify.toml`, or any per-path cache rule.

Consequences:
- Pages purges its **CDN** on deploy, so the edge is fresh immediately after each run.
- But a **visitor's browser** will reuse `index.html` and any plainly-named `data/latest.json` for up to 10 minutes. Worse: those two caches expire *independently*, so a naive setup can pair new HTML with stale JSON, or vice versa.
- Without cache busting, a visitor who loaded the page at `:16` and returns at `:20` sees the pre-refresh data with a "last refreshed" time that is itself cached — the staleness indicator lies about its own staleness.

**Specified strategy — content-hashed data file plus a pointer fetched `no-store`:**

1. The pipeline writes the canonical payload to `data/latest.json` (committed).
2. The build computes `sha256(canonical_json)[:8]` = `data_version` and writes the payload into the site as **`site/data/latest.<data_version>.json`**. This filename changes if and only if the content changes, so the file is effectively immutable and safe to cache.
3. The build writes a tiny pointer, `site/data/version.json`:
   ```json
   { "data_file": "latest.a3f91c04.json",
     "data_version": "a3f91c04",
     "status": "ok",
     "fetched_at": "2026-12-04T17:19:33Z",
     "built_at": "2026-12-04T17:19:58Z" }
   ```
4. Keep the **last ~48 hashed files** in the deployment, not just the current one. An open tab holding stale HTML can then still resolve its own data file instead of 404-ing. (Cheap: 48 × 20 KB ≈ 1 MB.)
5. `app.js` load sequence:

```js
async function loadData() {
  // version.json is tiny and MUST bypass the 10-minute browser cache.
  const v = await (await fetch('./data/version.json', { cache: 'no-store' })).json();
  // The hashed file is immutable, so a normal cached fetch is correct and fast.
  const payload = await (await fetch(`./data/${v.data_file}`)).json();
  return { v, payload };
}

// Keep an open tab honest without a reload.
setInterval(async () => {
  try {
    const v = await (await fetch('./data/version.json', { cache: 'no-store' })).json();
    if (v.data_version !== current.data_version) render(await loadData());
    else updateRelativeTimes(v.fetched_at);   // tick "23 minutes ago" regardless
  } catch { markOffline(); }                   // never throw, never blank
}, 60_000);
```

Why this works: `cache: 'no-store'` bypasses the browser HTTP cache, and the CDN was purged at deploy, so `version.json` always reflects reality. The payload URL then changes whenever content changes, so there is never a stale-data hit. The only residual 10-minute cache is on `index.html` itself, which matters not at all because the HTML carries **no data** — just the shell and `app.js`.

**Residual honesty requirement:** a visitor with a cached `index.html` still gets correct data via the pointer, so no disclaimer is needed for data freshness. But `app.js` is also `max-age=600`, so a *code* change can take 10 minutes to reach returning visitors. Harmless; note it in `ARCHITECTURE.md` so a future debugging session doesn't chase a ghost.

---

## 5. Secrets

**What needs a secret:** only the odds provider API key. Standings, schedules and scores are available from keyless public endpoints.

| Name | Kind | Required? | Behaviour when absent |
|---|---|---|---|
| `ODDS_API_KEY` | repository secret | No | odds section degrades; everything else renders |
| `SITE_URL` | repository **variable** (not a secret) | Yes for watchdog | watchdog skips with a notice |

**Storage:** Settings → Secrets and variables → Actions → *Secrets* → New repository secret. Non-sensitive config (`SITE_URL`) goes in the *Variables* tab, so it stays readable in logs for debugging.

**Graceful degradation — a hard requirement, not a nicety.** Forks and PRs from forks do **not** receive repository secrets, so `secrets.ODDS_API_KEY` is empty there. If the pipeline hard-fails without a key, every fork PR's CI fails and the project becomes unforkable.

```python
# pipeline/config.py
def odds_enabled() -> bool:
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        log.warning("ODDS_API_KEY absent — odds disabled, continuing with keyless sources.")
        return False
    return True
```

Then `status` becomes `"partial"` with `degraded_sections: ["odds"]`, the payload still validates, and the page renders with the odds panel replaced by an explanatory note. `tests/` must cover the no-key path explicitly.

**Hygiene points the owner will care about professionally:**
- Never interpolate `${{ secrets.* }}` directly into a `run:` script body — pass via `env:` and reference `$VAR`. Direct interpolation renders the value into the generated shell script and is a script-injection vector. (The YAML above follows this throughout, including for non-secret values like `DATA_VERSION`.)
- Secrets are masked in logs, but **a secret echoed into a committed JSON file is published permanently.** Add a `tests/test_no_secret_leak.py` that asserts no source credential appears in `data/latest.json`.
- Never use `pull_request_target` for CI on this repo. It would expose secrets to fork code. Note that <cite index="83-4">skip-ci keywords do not apply to `pull_request_target`</cite> either, so it offers no containment.
- If the odds provider supports it, scope the key to read-only and rotate it per-season.

---

## 6. Quality gates — `.github/workflows/ci.yml`

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]
    # The hourly bot commits only touch data/. Don't burn runs re-linting on them.
    # (Belt-and-braces: GITHUB_TOKEN pushes don't trigger workflows anyway, and
    # the bot commit also carries [skip ci].)
    paths-ignore:
      - 'data/**'

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true      # safe here: CI has no side effects

jobs:
  quality:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 1

      - uses: actions/setup-python@v7
        with:
          python-version: '3.13'
          cache: 'pip'
          cache-dependency-path: requirements.lock

      - name: Install
        run: |
          set -euo pipefail
          python -m pip install --upgrade pip
          pip install -r requirements.lock
          pip install -e .

      - name: Lint (ruff)
        run: ruff check --output-format=github .

      - name: Format check (ruff)
        run: ruff format --check --diff .

      - name: Type check (mypy)
        run: mypy pipeline tests

      - name: Unit tests
        run: pytest -q --cov=pipeline --cov-report=term-missing --cov-fail-under=80

      # ---- DATA CONTRACT GATE ----
      # Run the pipeline fully offline against recorded fixtures, then validate
      # the generated payload against the schema. This is what stops a malformed
      # payload from ever reaching Pages: a schema-breaking code change fails
      # here, on the PR, instead of at 03:17 on a Sunday.
      - name: Validate schemas are themselves valid
        run: |
          set -euo pipefail
          check-jsonschema --check-metaschema schemas/payload.schema.json
          check-jsonschema --check-metaschema schemas/version.schema.json

      - name: Build payload from fixtures (offline)
        env:
          PIPELINE_OFFLINE_FIXTURES: tests/fixtures
          ODDS_API_KEY: ''          # deliberately empty: proves the no-key path works
        run: python -m pipeline --out /tmp/data --site /tmp/site

      - name: Validate generated payload against contract
        run: |
          set -euo pipefail
          check-jsonschema --schemafile schemas/payload.schema.json /tmp/data/latest.json
          check-jsonschema --schemafile schemas/version.schema.json /tmp/site/data/version.json

      - name: Assert degraded-mode invariants
        run: |
          set -euo pipefail
          python - <<'PY'
          import json, sys
          p = json.load(open('/tmp/data/latest.json'))
          assert p['status'] in {'ok','partial','stale'}, p['status']
          # No key was provided, so odds MUST be degraded, not silently absent.
          assert 'odds' in p['degraded_sections'], 'no-key run should degrade odds'
          assert p['teams'], 'teams must never be empty'
          assert p['fetched_at'], 'fetched_at must always be present'
          print('invariants ok:', p['status'])
          PY
```

**Why the schema gate is specified twice** (here and in `refresh.yml`): CI catches *code* regressions before merge; the `refresh.yml` copy catches *upstream* regressions at runtime — an API changing its response shape produces a payload that fails validation and aborts before the commit and deploy, leaving the last good data in place. Both are needed; neither substitutes for the other.

`pyproject.toml` essentials: `ruff` (lint + format), `mypy --strict` on `pipeline/`, `pytest` + `pytest-cov`, `check-jsonschema`, `jsonschema`. Pin via `requirements.lock` (pip-compile) so the `cache-dependency-path` key is stable and runs are reproducible.

Keep `schema_version` in the payload and bump it on breaking changes; `app.js` should warn rather than crash on an unexpected `schema_version`.

---

## 7. Local development — two commands

```bash
make dev      # one-time: venv + deps + pre-commit hooks
make serve    # run pipeline against live sources, build site, serve on :8000
```

```makefile
PY := .venv/bin/python

.PHONY: dev serve offline check
dev:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements.lock -e '.[dev]'
	.venv/bin/pre-commit install
	@echo 'Ready. Put ODDS_API_KEY in .env (optional) then: make serve'

serve:                      ## fetch live data, build, serve
	set -a; [ -f .env ] && . ./.env; set +a; \
	$(PY) -m pipeline --out data/ --site site/
	@echo 'http://localhost:8000  (Ctrl-C to stop)'
	$(PY) -m http.server 8000 --directory site

offline:                    ## no network: build from recorded fixtures
	PIPELINE_OFFLINE_FIXTURES=tests/fixtures $(PY) -m pipeline --out data/ --site site/
	$(PY) -m http.server 8000 --directory site

check:                      ## everything CI runs
	.venv/bin/ruff check . && .venv/bin/ruff format --check . \
	  && .venv/bin/mypy pipeline tests && .venv/bin/pytest -q \
	  && .venv/bin/check-jsonschema --schemafile schemas/payload.schema.json data/latest.json
```

`.env` holds `ODDS_API_KEY` locally and **must be in `.gitignore`**. `python -m http.server` is essential rather than opening `index.html` via `file://`, because `fetch()` of local JSON is blocked by CORS under `file://`. Add `.env.example` documenting the variable without a value.

---

## 8. GitHub settings the human owner must click

These **cannot** be done by a coding agent. Hand this table to the owner as a checklist; `docs/RUNBOOK.md` should mirror it.

| # | Where | Action | Why it matters | When |
|---|---|---|---|---|
| 1 | Settings → General | Confirm visibility is **Public** | Unlimited free standard-runner minutes; Pages on Free plan | Before first run |
| 2 | **Settings → Pages → Build and deployment → Source** | Set to **GitHub Actions** | ⚠️ **Deploys fail until this is set.** Single most common setup failure | Before first run |
| 3 | Settings → Secrets and variables → Actions → Secrets | Add **`ODDS_API_KEY`** | Enables the odds section (site works without it, degraded) | Before first run |
| 4 | Settings → Secrets and variables → Actions → Variables | Add **`SITE_URL`** | Watchdog target | After first deploy (URL known) |
| 5 | Settings → Actions → General → Workflow permissions | Leave default; if the commit step returns **403**, switch to **Read and write permissions** | Repo-level setting caps what a job's `permissions:` block can request | Only if push fails |
| 6 | Settings → Environments → `github-pages` | **Do NOT add required reviewers or branch restrictions** | ⚠️ Protection rules make every hourly deploy **queue for manual approval** — the refresh silently stops | Verify once |
| 7 | Settings → General → Features | Ensure **Issues** are enabled | The auto-issue failure notification needs it | Before first run |
| 8 | Settings → Actions → General → Actions permissions | If restricting, allow **`actions/*`** | All workflow actions are first-party | Only if restricted |
| 9 | **Account** → Settings → Notifications → Actions | Enable **email on workflow failure** (account-level, not per-repo) | Primary alert for hard failures and the pre-disable warning | Before first run |
| 10 | Actions tab → left sidebar → the workflow | If auto-disabled after 60 days idle, click **Enable workflow** | Recovery for the §2.2 scenario. Hourly commits should prevent it | If it happens |
| 11 | Settings → Pages → Custom domain | Enter domain, **Save** | Do this *before* DNS changes, per GitHub docs | Optional |
| 12 | **DNS registrar** (outside GitHub) | A + AAAA for apex, CNAME for `www` (§4.2) | Domain resolution. No `CNAME` file is used with the Actions flow | Optional |
| 13 | Settings → Pages → **Enforce HTTPS** | Tick once available (up to 24 h for the cert) | TLS. Also note: no `CNAME` file needed/honoured | Optional, after #12 |
| 14 | Settings → Pages → Verified domains | Verify the domain | Prevents subdomain takeover | Optional, recommended |
| 15 | External (UptimeRobot / Healthchecks.io) | Monitor `<SITE_URL>/data/version.json` | **Only** layer that survives Actions being disabled entirely (§2.2) | Optional, recommended |
| 16 | Insights → Dependency graph → Dependabot | Enable version updates | Keeps action pins current; also generates repo activity | Recommended |

---

## 9. Facts verified on 2026-12-04 (and what I could not verify)

**Verified against primary sources:** the 60-day scheduled-workflow disable rule; scheduled-run delay behaviour including that the top of every hour is a documented high-load window; the 5-minute minimum cron interval; default-branch-only scheduling; `GITHUB_TOKEN` pushes not triggering workflow runs; the exact skip-ci keyword list and its `push`/`pull_request`-only scope plus the pending-check caveat; public repos remaining free on standard runners after the January 2026 price change; the dollar-denominated included-compute amounts ($12/$18/$18) and the $0.006/min Linux 2-core rate; all four Pages limits including that the 10-builds/hour cap does not apply to custom Actions workflows; Pages plan availability; custom-domain DNS records and the fact that the Actions flow ignores `CNAME` files; Pages' fixed `Cache-Control: max-age=600`; per-job 6-hour timeout, 1,000 req/hr `GITHUB_TOKEN` limit, 10 GB cache, 20 concurrent jobs on Free.

**Flagged uncertainty — the one thing to re-check before committing:** action major versions. The latest-release majors (`checkout@v7`, `setup-python@v7`, `configure-pages@v6`, `upload-pages-artifact@v5`, `deploy-pages@v5`) **disagree with GitHub's own Pages documentation**, which still shows v6/v5/v4/v4, and with `upload-pages-artifact`'s README, which shows v3. I used the release pages as authoritative, but §2.6 includes a one-command verification step Codex must run before the first commit, plus the constraint that `upload-pages-artifact` and `deploy-pages` stay on matching majors.

**Could not verify directly:** Pages cache headers empirically — the sandbox's egress proxy blocked `curl` to `*.github.com`, so the `max-age=600` value comes from a documented GitHub Support statement rather than my own observation. Worth a one-line `curl -I` confirmation after the first deploy. Also: GitHub release pages render dates without years, so the release dates above are inferred from surrounding context; the *major versions* are what matter and those are unambiguous.

**Two accuracy corrections to the brief's framing**, both of which simplify the build:
1. `[skip ci]`-style loop prevention is **not actually required** — GitHub already suppresses workflow runs for `GITHUB_TOKEN`-authored pushes. I kept it as defense-in-depth and documented when it *would* become load-bearing (a PAT or App token).
2. The 10-builds/hour Pages limit, often cited as a blocker for frequent updates, **does not apply** to the custom-Actions-workflow publishing path we're using — so the game-day 15-minute cadence is safe.

**One item for the main session's judgement:** the brief asked for a tighter game-day cadence "if worthwhile." I concluded yes, because it is literally one extra `cron:` line with no conditional logic (the pipeline is idempotent and commits only on change), and a rooting guide's value peaks during the live Sunday slate. If the owner prefers minimum moving parts, deleting that one line is a clean, zero-consequence downgrade to the hourly-only requirement as originally stated.

