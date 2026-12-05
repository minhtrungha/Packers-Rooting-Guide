"""The whole pipeline on the committed snapshot: schema, reproducibility, fail-soft, rendering."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from pipeline import cli
from pipeline.build.payload import build_payload, compute_data_version, dumps
from pipeline.build.site import DISCLAIMER
from pipeline.build.validate import validate_payload, validate_version
from pipeline.fetch import FetchResult
from pipeline.league import League, load_teams

from .conftest import FIXTURE_CSV, FIXTURE_PRIOR, run_info

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-04T22:38:42Z"
BUILT = "2026-12-04T22:40:00Z"


def seeded_data_dir(tmp: Path) -> Path:
    data = tmp / "data"
    (data / "source").mkdir(parents=True)
    shutil.copy(FIXTURE_CSV, data / "source" / "games_2026.csv")
    shutil.copy(FIXTURE_PRIOR, data / "source" / "elo_prior_2026.json")
    (data / "source" / "fetch_state.json").write_text(json.dumps({"fetched_at": NOW, "etag": '"x"'}))
    return data


def run(tmp: Path, *extra: str) -> tuple[int, dict, Path]:
    data = tmp / "data"
    site = tmp / "site"
    code = cli.main(["--data", str(data), "--site", str(site), "--n-sims", "2000", "--now", NOW, "--built-at", BUILT, *extra])
    return code, json.loads((data / "latest.json").read_text("utf-8")), site


# --- schema and determinism ------------------------------------------------------------------
def test_payload_validates_against_the_schema(built):
    payload, _ = built
    validate_payload(payload)
    assert payload["season_phase"] == "regular" and payload["current_week"] == 13
    assert payload["model"]["p_source_mix"] == {"market": 28, "spread": 0, "elo": 64}
    assert sum(payload["model"]["p_source_mix"].values()) == payload["model"]["games_remaining"] == 92
    assert payload["model"]["orientation_check"]["disagreements"] == 0
    assert len(payload["teams"]) == 32 and len(payload["nfc_picture"]) == 16


def test_schema_rejects_extra_and_missing_fields(built):
    payload, _ = built
    bad = json.loads(dumps(payload))
    bad["surprise"] = 1
    with pytest.raises(ValueError):
        validate_payload(bad)
    bad = json.loads(dumps(payload))
    del bad["focus"]["playoffs"]["status"]
    with pytest.raises(ValueError):
        validate_payload(bad)


def test_same_input_gives_byte_identical_json(fixture_league, fixture_prior):
    a, _ = build_payload(fixture_league, fixture_prior, run_info(), n_sims=1500)
    b, _ = build_payload(fixture_league, fixture_prior, run_info(), n_sims=1500)
    assert dumps(a) == dumps(b)
    assert a["data_version"] == compute_data_version(a)


def test_data_version_ignores_fetch_metadata(built):
    payload, _ = built
    other = json.loads(dumps(payload))
    other["fetched_at"] = "2030-01-01T00:00:00Z"
    other["status"] = "stale"
    other["sources"] = []
    assert compute_data_version(other) == payload["data_version"]


def test_three_part_record_reaches_the_payload(built):
    payload, _ = built
    nyg = next(t for t in payload["teams"] if t["abbr"] == "NYG")
    assert nyg["record"] == {"wins": 7, "losses": 3, "ties": 1, "half_wins": 15, "games": 11, "display": "7-3-1"}


# --- the CLI: offline, stale, cold start -----------------------------------------------------
def test_offline_build_from_cache_is_stale_and_exits_zero(tmp_path):
    seeded_data_dir(tmp_path)
    code, payload, site = run(tmp_path, "--offline")
    assert code == 0
    assert payload["status"] == "stale" and payload["fetched_at"] == NOW
    html = (site / "index.html").read_text("utf-8")
    assert "Out of date." in html
    validate_version(json.loads((site / "data" / "version.json").read_text()))


def test_unreachable_upstream_serves_stale_data_and_exits_zero(tmp_path, monkeypatch):
    seeded_data_dir(tmp_path)
    calls = []

    def dead(url, **kw):
        calls.append(url)
        return FetchResult("failed", error="URLError: [Errno -3] Temporary failure in name resolution after 4 attempt(s)")

    monkeypatch.setattr(cli, "fetch_text", dead)
    code, payload, site = run(tmp_path)
    assert code == 0 and calls
    assert payload["status"] == "stale"
    assert payload["sources"][0]["status"] == "failed"
    assert "name resolution" in payload["sources"][0]["error"]
    assert payload["rooting_guide"] is not None  # still the full product, from the cache
    assert "Could not refresh" in (site / "index.html").read_text("utf-8")


def test_upstream_garbage_keeps_the_last_good_copy(tmp_path, monkeypatch):
    seeded_data_dir(tmp_path)
    before = (tmp_path / "data" / "source" / "games_2026.csv").read_bytes()
    monkeypatch.setattr(cli, "fetch_text", lambda url, **kw: FetchResult("ok", body="<html>rate limited</html>"))
    code, payload, _ = run(tmp_path)
    assert code == 0 and payload["status"] == "stale"
    assert "validation failed" in payload["sources"][0]["error"]
    assert (tmp_path / "data" / "source" / "games_2026.csv").read_bytes() == before


def test_not_modified_counts_as_fresh(tmp_path, monkeypatch):
    seeded_data_dir(tmp_path)
    monkeypatch.setattr(cli, "fetch_text", lambda url, **kw: FetchResult("not_modified", etag=kw.get("etag")))
    code, payload, _ = run(tmp_path)
    assert code == 0 and payload["status"] == "ok" and payload["fetched_at"] == NOW


def test_cold_start_with_no_data_still_builds(tmp_path):
    code, payload, site = run(tmp_path, "--offline")
    assert code == 0
    assert payload["status"] == "stale" and payload["fetched_at"] is None
    assert payload["season_phase"] == "offseason"
    validate_payload(payload)
    assert "No data has been fetched yet" in (site / "index.html").read_text("utf-8")


def test_two_cli_runs_write_identical_files(tmp_path):
    for name in ("a", "b"):
        seeded_data_dir(tmp_path / name)
        assert run(tmp_path / name, "--offline")[0] == 0
    for rel in ("data/latest.json", "site/index.html", "site/methodology.html", "site/data/version.json"):
        assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes(), rel


# --- season phases ---------------------------------------------------------------------------
def test_preseason_and_postseason_payloads_validate(fixture_league, fixture_prior, tmp_path):
    from dataclasses import replace

    from pipeline.build.site import render_site

    early = replace(fixture_league, games=[replace(g, home_score=None, away_score=None) for g in fixture_league.games])
    pre, sim = build_payload(early, fixture_prior, run_info(), n_sims=500)
    assert pre["season_phase"] == "preseason" and sim is None and pre["focus"]["playoffs"] is None
    validate_payload(pre)
    render_site(pre, tmp_path / "pre", BUILT)
    assert "Playoff odds start once" in (tmp_path / "pre" / "index.html").read_text("utf-8")

    done = replace(fixture_league, games=[
        g if g.completed else replace(g, home_score=21, away_score=14) for g in fixture_league.games
    ])
    post, sim = build_payload(done, fixture_prior, run_info(), n_sims=500)
    assert post["season_phase"] == "postseason" and post["rooting_guide"] is None
    validate_payload(post)
    statuses = {r["playoffs"]["status"] for r in post["nfc_picture"]}
    assert statuses == {"clinched", "eliminated"}
    render_site(post, tmp_path / "post", BUILT)
    html = (tmp_path / "post" / "index.html").read_text("utf-8")
    assert "regular season is over" in html and "stops updating" in html

    empty = League(2026, load_teams(), [])
    off, _ = build_payload(empty, {}, run_info(), n_sims=500)
    assert off["season_phase"] == "offseason"
    validate_payload(off)


# --- what the page says ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def site(tmp_path_factory, built):
    from pipeline.build.site import render_site

    out = tmp_path_factory.mktemp("site")
    render_site(built[0], out, BUILT)
    return out


def test_page_has_disclaimer_mix_and_no_marks(site, built):
    payload, _ = built
    html = (site / "index.html").read_text("utf-8")
    method = (site / "methodology.html").read_text("utf-8")
    for page in (html, method):
        assert DISCLAIMER.replace("'", "&#39;") in page
        assert 'name="description" content="Unofficial fan-made' in page
        assert "<img" not in page and "og:image" not in page
    mix = payload["model"]["p_source_mix"]
    assert f"{mix['market']} from betting markets, {mix['spread']} from point spreads, {mix['elo']} from our Elo rating" in html
    assert "aggregated" not in html
    assert (site / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"
    assert (site / ".nojekyll").exists()
    assert not list(site.rglob("*.png")) and not list(site.rglob("*.jpg"))


def test_page_shows_ties_byes_and_three_part_records(site):
    html = (site / "index.html").read_text("utf-8")
    assert "7–3–1" in html  # NYG in the NFC picture
    assert "Bye week" in html
    assert '<th scope="col" class="num">If tie</th>' in html
    assert "Time TBD" in html or "TBD" in html  # Week 18 is flex-scheduled


def test_tie_result_renders_with_a_t(tmp_path, built):
    from pipeline.build.site import render_site

    payload = json.loads(dumps(built[0]))
    row = next(r for r in payload["focus"]["schedule"] if r["state"] == "final")
    row["result"] = {"outcome": "T", "points_for": 20, "points_against": 20, "overtime": True}
    render_site(payload, tmp_path, BUILT)
    html = (tmp_path / "index.html").read_text("utf-8")
    assert re.search(r'<span class="res res--t"><abbr title="Tie">T</abbr></span> 20&ndash;20', html)


def test_no_root_for_text_on_quiet_games(site, built):
    html = (site / "index.html").read_text("utf-8")
    quiet = html.split('<details class="quiet">', 1)[1].split("</details>", 1)[0]
    assert "root for" not in quiet and "over</span>" not in quiet
    assert "No measurable effect" in quiet


def test_no_mock_values_in_source():
    """C10: the design mocks' 87%, 9-4 and Week 15 must never be hardcoded anywhere that ships."""
    patterns = [re.compile(r"\b87\s*%"), re.compile(r"\b9[-–]4\b"), re.compile(r"Week 15\b"), re.compile(r"\b87\b")]
    for folder in ("pipeline", "site", "schemas"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix in (".py", ".j2", ".css", ".js", ".json", ".svg", ".html"):
                text = path.read_text("utf-8")
                for pat in patterns:
                    if path.name == "teams.json" and pat.pattern == r"\b87\b":
                        continue  # hex colours such as #00338D can contain the digits
                    assert not pat.search(text), f"{path.relative_to(ROOT)} contains {pat.pattern}"
