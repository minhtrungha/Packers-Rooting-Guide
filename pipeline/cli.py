"""``python -m pipeline``: fetch, validate, model, write data/latest.json, render the site.

The fail-soft contract (infra §2.5): an unreachable or malformed upstream is NOT an error. The run
falls back to the cached input, marks the payload ``status: "stale"`` with ``fetched_at`` carried
forward, still renders and exits 0, so the deploy happens and the page can say how old its data
is. A non-zero exit means a bug (or the spread-orientation assertion), never a dead API.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from . import config
from .build.payload import RunInfo, build_payload, dumps, sanity_check
from .build.site import render_site
from .build.validate import validate_payload
from .fetch import FetchResult, fetch_text
from .league import InputError, League, build_league, historical_games, load_teams, read_rows
from .model.elo import build_prior

log = logging.getLogger("pipeline")

SOURCE_ID = "nflverse_games"
SOURCE_NAME = "nflverse games.csv"
SOURCE_ROLE = "schedule, scores, ties, moneylines and spreads"


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write(path: Path, text: str) -> None:
    """Write to a temp file and rename, so a crash never leaves a partial file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, 0o644)  # mkstemp creates 0600; these are ordinary repository files
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class Paths:
    def __init__(self, data: Path) -> None:
        self.data = data
        self.source = data / "source"
        self.games = self.source / f"games_{config.SEASON}.csv"
        self.state = self.source / "fetch_state.json"
        self.prior = self.source / f"elo_prior_{config.SEASON}.json"
        self.latest = data / "latest.json"


def _read_json(path: Path) -> dict[str, object] | None:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _season_csv(header: list[str], rows: list[dict[str, str]]) -> str:
    import csv
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=header, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        if r.get("season", "").strip() == str(config.SEASON):
            writer.writerow(r)
    return buf.getvalue()


def acquire(paths: Paths, offline: bool, now: str) -> tuple[League, dict[str, float], RunInfo]:
    """Return the league to model, the Elo prior and the run status. Never raises for upstream
    trouble."""
    teams = load_teams()
    state = _read_json(paths.state) or {}
    have_cache = paths.games.exists()
    source = {
        "id": SOURCE_ID, "name": SOURCE_NAME, "url": config.NFLVERSE_GAMES_URL, "role": SOURCE_ROLE,
        "status": "failed", "fetched_at": state.get("fetched_at"),
        "upstream_last_modified": state.get("last_modified"), "error": None,
    }
    result: FetchResult
    if offline:
        result = FetchResult("failed", error="offline build: the network was not used")
    else:
        result = fetch_text(
            config.NFLVERSE_GAMES_URL,
            etag=str(state.get("etag")) if have_cache and state.get("etag") else None,
            last_modified=str(state.get("last_modified")) if have_cache and state.get("last_modified") else None,
        )

    league: League | None = None
    prior: dict[str, float] | None = None
    fresh = False
    if result.status == "ok":
        assert result.body is not None
        try:
            header, rows = read_rows(result.body)
            league = build_league(rows, config.SEASON, teams)
            prior_doc = _read_json(paths.prior)
            if not prior_doc or prior_doc.get("season") != config.SEASON:
                first, last = config.SEASON - config.ELO_PRIOR_SEASONS, config.SEASON - 1
                prior = build_prior(historical_games(rows, first, last), teams)
                atomic_write(paths.prior, json.dumps(
                    {"season": config.SEASON, "seasons_replayed": [first, last], "ratings": prior},
                    indent=1, sort_keys=True) + "\n")
            atomic_write(paths.games, _season_csv(header, rows))
            fresh = True
            source.update(status="ok", fetched_at=now, upstream_last_modified=result.last_modified)
            atomic_write(paths.state, json.dumps({
                "url": config.NFLVERSE_GAMES_URL, "etag": result.etag, "last_modified": result.last_modified,
                "fetched_at": now,
                "season_rows_sha256": hashlib.sha256(paths.games.read_bytes()).hexdigest(),
            }, indent=1, sort_keys=True) + "\n")
        except InputError as exc:
            log.error("upstream data failed validation, keeping the last good copy: %s", exc)
            source["error"] = f"validation failed: {exc}"
            league = None
    elif result.status == "not_modified":
        fresh = True
        source.update(status="not_modified", fetched_at=now)
        state["fetched_at"] = now
        atomic_write(paths.state, json.dumps(state, indent=1, sort_keys=True) + "\n")
    else:
        source["error"] = result.error

    if league is None and paths.games.exists():
        try:
            header, rows = read_rows(paths.games.read_text("utf-8"))
            league = build_league(rows, config.SEASON, teams)
        except InputError as exc:
            log.error("cached data failed validation: %s", exc)
            fresh = False
            source["error"] = f"{source['error'] or ''}; cached copy invalid: {exc}".strip("; ")
    if league is None:
        league = League(season=config.SEASON, teams=teams, games=[])
        fresh = False
    if prior is None:
        prior_doc = _read_json(paths.prior)
        prior = dict(prior_doc["ratings"]) if prior_doc and isinstance(prior_doc.get("ratings"), dict) else {}  # type: ignore[arg-type]

    if fresh:
        run = RunInfo("ok", None, now, [source])
    else:
        fetched = state.get("fetched_at")
        detail = "Could not refresh the schedule and scores; showing the last data we have."
        if offline:
            detail = "Offline build from the cached copy of the data."
        run = RunInfo("stale", detail, str(fetched) if fetched else None, [source])
    return league, prior, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"), help="committed data directory")
    parser.add_argument("--site", type=Path, default=Path("_site"), help="output directory for the site")
    parser.add_argument("--offline", action="store_true", help="do not use the network; build from the cache")
    parser.add_argument("--n-sims", type=int, default=config.N_SIMS)
    parser.add_argument("--now", help="override the fetch timestamp (tests)")
    parser.add_argument("--built-at", default=os.environ.get("BUILT_AT"), help="override the build timestamp")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    t0 = time.perf_counter()
    paths = Paths(args.data)
    previous = _read_json(paths.latest) or {}
    previous_state = _read_json(paths.state) or {}
    now = args.now or utc_now()
    built_at = args.built_at or utc_now()
    league, prior, run = acquire(paths, args.offline, now)
    t1 = time.perf_counter()
    payload, sim = build_payload(league, prior, run, n_sims=args.n_sims)
    t2 = time.perf_counter()
    sanity_check(payload)
    validate_payload(payload)  # deploy gate: a malformed payload is never written or rendered
    atomic_write(paths.latest, dumps(payload))
    render_site(payload, args.site, built_at)
    t3 = time.perf_counter()

    timing = {"acquire_seconds": round(t1 - t0, 2), "model_seconds": round(t2 - t1, 2), "render_seconds": round(t3 - t2, 2)}
    if sim is not None:
        timing.update(sim.timing)
    log.info(
        "status=%s phase=%s data_version=%s timing=%s",
        payload["status"], payload["season_phase"], payload["data_version"], timing,
    )
    focus = payload["focus"]
    assert isinstance(focus, dict)
    if focus.get("playoffs"):
        log.info("%s playoffs %s, division %s", payload["focus_team"], focus["playoffs"]["display"], focus["division"]["display"])
    state = _read_json(paths.state) or {}
    changed = previous.get("data_version") != payload["data_version"] or any(
        previous_state.get(k) != state.get(k) for k in ("etag", "last_modified", "season_rows_sha256")
    )
    log.info("content changed since the committed copy: %s", changed)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"changed={'true' if changed else 'false'}\n")
            fh.write(f"status={payload['status']}\n")
            fh.write(f"data_version={payload['data_version']}\n")
            fh.write(f"fetched_at={payload['fetched_at'] or ''}\n")
            fh.write(f"season_phase={payload['season_phase']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
