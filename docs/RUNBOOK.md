# Runbook

Everything here is a step for the repository owner. The code needs no secrets and no paid service.

## One-time setup (before the first scheduled run)

| # | Where | Action | Why |
|---|---|---|---|
| 1 | Settings → General | Repository is **Public** | Standard runners are free for public repos; Pages on the Free plan |
| 2 | **Settings → Pages → Build and deployment → Source** | Set to **GitHub Actions** | Deploys fail until this is set. The most common setup failure |
| 3 | Settings → Environments → `github-pages` | Add **no** required reviewers or branch rules | Protection rules make every hourly deploy wait for approval, and the refresh stops |
| 4 | Settings → General → Features | **Issues** enabled | The pipeline opens one `pipeline-failure` issue when it serves stale data |
| 5 | Settings → Actions → General → Workflow permissions | Leave the default. If the "Commit data" step fails with **403**, switch to **Read and write permissions** | The repo setting caps what a job's `permissions:` block can request |
| 6 | Your account → Settings → Notifications → Actions | Email on **failed workflows** | The alert for hard failures and for GitHub's 60-day inactivity warning |
| 7 | Insights → Dependency graph → Dependabot | Enable version updates | `.github/dependabot.yml` is already in the repo |

Then: **Actions → Refresh data and deploy → Run workflow** once. When it finishes, the page URL is on
the run's `deploy` job.

## After the first deploy

| # | Where | Action | Why |
|---|---|---|---|
| 8 | Settings → Secrets and variables → Actions → **Variables** | Add `SITE_URL`: the page URL from the first deploy, e.g. `https://<owner>.github.io/<repo>` | The daily watchdog checks `SITE_URL/data/version.json`; without it the watchdog skips |
| 9 | An external uptime monitor (UptimeRobot, Healthchecks.io; free tiers) | Watch `SITE_URL/data/version.json` and alert if `fetched_at` is more than 6 hours old | The only check that still works if GitHub disables the scheduled workflows |
| 10 | Terminal | `curl -sI SITE_URL/ \| grep -i cache-control` | Confirms Pages' 10-minute cache, which the "Updated … ago" copy assumes |

## Verify the action versions (not done during the build)

The workflows pin `actions/checkout@v7`, `actions/setup-python@v7`, `actions/configure-pages@v6`,
`actions/upload-pages-artifact@v5`, `actions/deploy-pages@v5` and `actions/github-script@v8`, taken
from `docs/specs/03-infrastructure.md` §2.6. The build session could not query other repositories, so
these were **not** checked. Run this once and fix any line that differs:

```bash
for a in checkout setup-python configure-pages upload-pages-artifact deploy-pages github-script; do
  printf '%-24s %s\n' "$a" "$(gh api repos/actions/$a/releases/latest --jq .tag_name)"
done
```

`upload-pages-artifact` and `deploy-pages` must stay on matching majors.

## What failure looks like

| Symptom | Meaning | What to do |
|---|---|---|
| Page shows a yellow "Out of date" banner; an open issue **Data pipeline degraded** | nflverse was unreachable or sent data that failed validation; the site is serving the last good copy with its age | Usually nothing: it closes itself on the next healthy run. If it persists for a day, read the error in the issue |
| A red X on **Refresh data and deploy**, the site unchanged | A bug, or the spread-orientation check (`OrientationError`) | Read the log. Never "fix" an orientation failure by deleting the check: it means a sign convention changed upstream |
| Page says "This data is N hours old. The hourly update has not run." | No deploy for 6+ hours | Check the Actions tab. If the workflow was disabled for inactivity, click **Enable workflow** |
| **Watchdog** fails | The live `fetched_at` is over 6 hours old while the workflows look green | Same as above |

## The season calendar

- **Each spring**, when the new schedule appears in `games.csv`: set `SEASON` in `pipeline/config.py`
  to the new year and push. The page shows a preseason state until a week of results exists. The Elo
  prior for the new season is built automatically on the first run (10 seasons replayed).
- **Week 18** is flex-scheduled: until the league sets times, the page says "Time TBD".
- **After Week 18** the page switches to the final standings ("The regular season is over…"). The
  hourly job keeps running and costs nothing on a public repo; disable the workflow if you prefer and
  re-enable it next season.

## Decisions worth knowing

- **Analytics:** none. No cookies, no third-party requests. The page loads only its own files.
- **Search engines:** `robots.txt` disallows everything and pages carry `noindex`. This is a
  share-with-friends page. Delete those two lines in `pipeline/build/site.py` and
  `site/templates/base.html.j2` to allow indexing.
- **The Elo prior is far from the betting market on Green Bay.** On the Week 13 snapshot the market
  covers 28 of the 92 remaining games and Elo the other 64. Our model gives Green Bay about 20%; the
  same simulation with ratings implied by the betting lines gives about 27%; ESPN FPI showed about 52%
  at the time. The mechanics were checked (spread orientation, ties, current seeds against published
  standings, record-only bounds, division winners); the gap comes from the Elo ratings, which rate
  Green Bay about 2 points below the market. Calibrating Elo against the market lines is the first
  modelling improvement to consider.
- **Not yet checked against nflseedR:** the half-weight treatment of ties in strength of victory.

## Next steps, in the handoff's order

1. ESPN scoreboard, one call per run: live scores, true-UTC kickoffs, a cross-check of the week.
2. ESPN FPI as a single named comparison row (not a blend).
3. Payload-diff invariants and the disagreement diagnostic, wired to the failure issue.
4. Kalshi comparison row, only if a direct "makes playoffs" market exists.
5. Tiebreak steps 7-11, only if the step histogram on the methodology page shows the coin toss
   deciding often, and only with a net-touchdown source.
6. Paired common random numbers for the top league games.
7. History chart, once there is history. 8. Custom fonts, domain, game-day cadence.
