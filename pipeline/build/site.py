"""Render the static site from a validated payload (frontend §1, HANDOFF C5).

Every number is baked into the HTML at build time: first paint is final paint, it works with
JavaScript off, and nothing is fetched on load. The payload is also published at
./data/latest.json, with a small ./data/version.json pointer for the watchdog and for the
non-blocking "newer data available" notice.

Presentation decisions (bar widths, copy, signs) are computed here in Python so they can be
tested. Labels and magnitude buckets come from the payload; nothing here re-decides them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .validate import validate_version

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "site" / "templates"
STATIC = ROOT / "site" / "static"

TITLE = "Scoreboard Watching — an unofficial Green Bay rooting guide"
DISCLAIMER = (
    "This is an independent fan project. It is not affiliated with, authorized, endorsed by, or in "
    "any way officially connected with the National Football League, the Green Bay Packers, or any "
    "NFL club. Team names and abbreviations are used only to identify the teams. All trademarks are "
    "the property of their respective owners. Playoff odds are estimates, not predictions, and may "
    "be wrong or out of date."
)
SOURCE_LABEL = {"market": "the betting market", "spread": "the point spread", "elo": "our Elo rating"}
MINUS = "−"


def signed(x: float, digits: int = 1) -> str:
    """'+3.1' / '−2.4' with a real minus sign; one decimal, never more (frontend §4.3)."""
    v = round(float(x), digits)
    if v == 0:
        return f"{0:.{digits}f}"
    return f"{'+' if v > 0 else MINUS}{abs(v):.{digits}f}"


def pct(p: float | None) -> str:
    """Whole-percent display for conditional probabilities, with the same never-0/100 rule."""
    from ..analysis.outcomes import display_probability

    return "—" if p is None else display_probability(float(p))


def record_text(rec: dict[str, object]) -> str:
    return str(rec["display"]).replace("-", "–")


def kickoff_text(iso: str | None, tbd: bool) -> str:
    """Server-rendered fallback, explicitly UTC. app.js rewrites it in the viewer's time zone."""
    if tbd or not iso:
        return "Time TBD"
    dt = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
    return dt.strftime("%a %b ") + str(dt.day) + dt.strftime(", %H:%M UTC")


def date_text(iso: str | None) -> str:
    if not iso:
        return "TBD"
    dt = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
    return dt.strftime("%b ") + str(dt.day)


def asset_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10]


def _band(game: dict[str, object], teams: dict[str, dict[str, object]], axis: int, p_base: float) -> dict[str, object]:
    """View model for one rooting band. Bars are drawn on the week's shared axis (+/- axis pp)."""
    label = str(game["label"])
    v: dict[str, object] = {"g": game, "label": label}
    home, away = str(game["home"]), str(game["away"])
    v["home"], v["away"] = teams[home], teams[away]
    if label in ("root_for", "slight_lean"):
        rf = str(game["root_for"])
        ra = str(game["root_against"])
        for_is_home = rf == home
        p_for = game["playoffs_if_home_fraction"] if for_is_home else game["playoffs_if_away_fraction"]
        p_against = game["playoffs_if_away_fraction"] if for_is_home else game["playoffs_if_home_fraction"]
        assert p_for is not None and p_against is not None
        gain = 100.0 * (float(p_for) - p_base)
        cost = 100.0 * (float(p_against) - p_base)
        v.update(
            team_for=teams[rf], team_against=teams[ra],
            gain=signed(gain), cost=signed(cost),
            pos_width=f"{min(100.0, max(0.0, 100.0 * gain / axis)):.1f}%",
            neg_width=f"{min(100.0, max(0.0, 100.0 * -cost / axis)):.1f}%",
            p_for=pct(float(p_for)), p_against=pct(float(p_against)),
            win_for=pct(float(game["p_home_fraction"] if for_is_home else game["p_away_fraction"])),
            swing=f"{abs(float(game['swing_pp'])):.1f}",  # type: ignore[arg-type]
            noise=f"{float(game['eps_pp']):.1f}",  # type: ignore[arg-type]
            se=f"{float(game['se_swing_pp']):.1f}",  # type: ignore[arg-type]
        )
    else:
        eps = game["eps_pp"]
        v["noise"] = f"{float(eps):.1f}" if eps is not None else None
    v["source"] = SOURCE_LABEL[str(game["p_source"])]
    v["kickoff"] = kickoff_text(game["kickoff_utc"], bool(game["kickoff_tbd"]))  # type: ignore[arg-type]
    return v


def view_model(payload: dict[str, object], built_at: str) -> dict[str, object]:
    teams = {str(t["abbr"]): t for t in payload["teams"]}  # type: ignore[union-attr]
    focus = payload["focus"]
    assert isinstance(focus, dict)
    model = payload["model"]
    assert isinstance(model, dict)
    p_base = float(focus["playoffs"]["probability_fraction"]) if focus["playoffs"] else 0.0
    vm: dict[str, object] = {
        "p": payload, "teams": teams, "focus": focus, "model": model, "built_at": built_at,
        "title": TITLE, "disclaimer": DISCLAIMER, "focus_team": teams[str(payload["focus_team"])],
        "source_label": SOURCE_LABEL,
    }
    guide = payload["rooting_guide"]
    if isinstance(guide, dict):
        axis = int(guide["axis_max_pp"])
        bands = [_band(g, teams, axis, p_base) for g in guide["games"]]
        vm["bands"] = [b for b in bands if b["label"] in ("root_for", "slight_lean")]
        vm["quiet"] = [b for b in bands if b["label"] not in ("root_for", "slight_lean")]
        vm["axis_pp"] = axis
        later = []
        for wk in guide["later_weeks"]:
            wb = [_band(g, teams, int(wk["axis_max_pp"]), p_base) for g in wk["games"]]
            later.append({
                "week": wk["week"], "tbd": wk["kickoff_tbd"], "axis": wk["axis_max_pp"],
                "bands": [b for b in wb if b["label"] in ("root_for", "slight_lean")],
                "quiet": [b for b in wb if b["label"] not in ("root_for", "slight_lean")],
            })
        vm["later"] = later
    games = []
    for g in focus["games"]:
        games.append({
            "g": g, "opp": teams[str(g["opponent"])],
            "kickoff": kickoff_text(g["kickoff_utc"], bool(g["kickoff_tbd"])),
            "win": pct(float(g["p_win_fraction"])),
            "if_win": pct(float(g["playoffs_if_win_fraction"])),
            "if_loss": pct(float(g["playoffs_if_loss_fraction"])),
            "if_tie": pct(float(g["playoffs_if_tie_fraction"])),
            "source": SOURCE_LABEL[str(g["p_source"])],
        })
    vm["gb_games"] = games
    upcoming = [r for r in focus["schedule"] if not r["is_bye"] and r["state"] == "upcoming"]
    vm["next_three"] = upcoming[:3]
    shares = focus["seed_distribution"]
    if shares:
        top = max(float(s["probability_fraction"]) for s in shares) or 1.0
        vm["seed_bars"] = [{
            "label": str(s["seed"]) if s["seed"] else "Out",
            "seed": s["seed"],
            "pct": pct(float(s["probability_fraction"])),
            "height": f"{max(2.0, 100.0 * float(s['probability_fraction']) / top):.1f}%",
        } for s in shares]
    mix = model["p_source_mix"]
    vm["mix"] = mix
    vm["remaining"] = model["games_remaining"]
    return vm


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(signed=signed, pct=pct, record=record_text, kickoff=kickoff_text, date=date_text)
    return env


def render_site(payload: dict[str, object], out: Path, built_at: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    assets = out / "assets"
    assets.mkdir(exist_ok=True)
    versions = {}
    for name in ("app.css", "app.js", "favicon.svg"):
        shutil.copyfile(STATIC / name, assets / name)
        versions[name] = asset_hash(STATIC / name)
    env = _env()
    vm = view_model(payload, built_at)
    vm["v"] = versions
    for template, target in (("index.html.j2", "index.html"), ("methodology.html.j2", "methodology.html")):
        (out / target).write_text(env.get_template(template).render(**vm), encoding="utf-8")
    data_dir = out / "data"
    data_dir.mkdir(exist_ok=True)
    from .payload import dumps

    (data_dir / "latest.json").write_text(dumps(payload), encoding="utf-8")
    version = {
        "schema_version": 1,
        "data_version": payload["data_version"],
        "data_file": "latest.json",
        "status": payload["status"],
        "season_phase": payload["season_phase"],
        "fetched_at": payload["fetched_at"],
        "built_at": built_at,
    }
    validate_version(version)
    (data_dir / "version.json").write_text(json.dumps(version, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    # Deliberate: this is a share-with-friends page, not something to put in search results.
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
