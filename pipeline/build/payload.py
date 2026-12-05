"""Assemble the payload described by schemas/payload.schema.json.

Units are in the field names (``*_fraction`` 0..1, ``*_pp`` percentage points, ``*_points``
football points). Floats are rounded to fixed places and the JSON is written with sorted keys, so
two runs on the same input produce byte-identical files.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .. import config
from ..analysis.clinch import METHOD as PROOF_METHOD
from ..analysis.clinch import Proof, prove
from ..analysis.leverage import focus_game_entries, league_game_entries
from ..analysis.outcomes import probability, se_pp, seed_shares
from ..league import Game, League
from ..model.elo import replay
from ..model.game_probs import GameProb, check_orientation, game_probability
from ..records import Record
from ..sim.seeding import seed_conference
from ..sim.simulate import SimResult, simulate
from ..sim.standings import current_batch
from ..sim.tiebreakers import Tiebreaker
from .contrast import chip_text

log = logging.getLogger(__name__)

VOLATILE_KEYS = ("fetched_at", "status", "status_detail", "sources", "warnings", "data_version")


@dataclass
class RunInfo:
    status: str  # ok | stale
    status_detail: str | None
    fetched_at: str | None
    sources: list[dict[str, object]]
    warnings: list[str] = field(default_factory=list)


@dataclass
class Standings:
    """The standings if the season ended today."""

    division_rank: dict[str, int | None]
    seed: dict[str, int | None]
    hunt_rank: dict[str, int | None]
    records: dict[str, Record]
    div_records: dict[str, Record]
    conf_records: dict[str, Record]


def _record_from(hw: int, g: int, ties: int) -> Record:
    wins = (hw - ties) // 2
    return Record(wins, g - wins - ties, ties)


def current_standings(league: League) -> Standings:
    teams = list(league.teams)
    tie_count: Counter[str] = Counter()
    div_ties: Counter[str] = Counter()
    conf_ties: Counter[str] = Counter()
    for g in league.completed:
        if g.result == 0:
            same_div = league.teams[g.home].division == league.teams[g.away].division
            same_conf = league.teams[g.home].conference == league.teams[g.away].conference
            for t in (g.home, g.away):
                tie_count[t] += 1
                div_ties[t] += same_div
                conf_ties[t] += same_conf
    if not league.completed:
        empty = {t: None for t in teams}
        zero = {t: Record() for t in teams}
        return Standings(dict(empty), dict(empty), dict(empty), zero, dict(zero), dict(zero))
    b = current_batch(league)
    s = b.sched
    tb = Tiebreaker(b)
    seed: dict[str, int | None] = {t: None for t in teams}
    hunt: dict[str, int | None] = {t: None for t in teams}
    for conf in ("AFC", "NFC"):
        order = seed_conference(tb, conf, wild_cards=12)[0]
        for pos, t in enumerate(order):
            name = s.teams[int(t)]
            hunt[name] = pos + 1
            seed[name] = pos + 1 if pos < 7 else None
    assert tb.div_rank is not None
    div_rank: dict[str, int | None] = {t: int(tb.div_rank[0, s.index[t]]) for t in teams}
    records = {t: _record_from(int(s.hw_c[s.index[t]]), int(s.g_c[s.index[t]]), tie_count[t]) for t in teams}
    div_records = {t: _record_from(int(s.hwdiv_c[s.index[t]]), int(s.gdiv_c[s.index[t]]), div_ties[t]) for t in teams}
    conf_records = {t: _record_from(int(s.hwconf_c[s.index[t]]), int(s.gconf_c[s.index[t]]), conf_ties[t]) for t in teams}
    return Standings(div_rank, seed, hunt, records, div_records, conf_records)


def _kickoff(league: League, g: Game) -> tuple[str | None, bool]:
    if g.completed:
        return g.kickoff_utc(), False
    tbd = league.kickoff_tbd(g)
    return (None if tbd else g.kickoff_utc()), tbd


def _schedule_rows(league: League, focus: str, probs: dict[str, GameProb]) -> list[dict[str, object]]:
    by_week = {g.week: g for g in league.games if focus in (g.home, g.away)}
    weeks = range(1, max([g.week for g in league.games], default=0) + 1)
    rows: list[dict[str, object]] = []
    for w in weeks:
        g = by_week.get(w)
        if g is None:
            rows.append({
                "week": w, "is_bye": True, "game_id": None, "opponent": None, "home_away": None,
                "neutral_site": False, "kickoff_utc": None, "kickoff_tbd": False, "state": None,
                "result": None, "win_probability_fraction": None, "p_source": None,
            })
            continue
        home = g.home == focus
        kickoff, tbd = _kickoff(league, g)
        result = None
        win_p = None
        source = None
        if g.completed:
            assert g.home_score is not None and g.away_score is not None
            pf, pa = (g.home_score, g.away_score) if home else (g.away_score, g.home_score)
            result = {"outcome": g.outcome_for(focus), "points_for": pf, "points_against": pa, "overtime": g.overtime}
        elif g.game_id in probs:
            p = probs[g.game_id]
            win_p = round(p.p_home if home else p.p_away, 6)
            source = p.p_source
        rows.append({
            "week": w, "is_bye": False, "game_id": g.game_id, "opponent": g.away if home else g.home,
            "home_away": "home" if home else "away", "neutral_site": g.neutral_site,
            "kickoff_utc": kickoff, "kickoff_tbd": tbd, "state": "final" if g.completed else "upcoming",
            "result": result, "win_probability_fraction": win_p, "p_source": source,
        })
    return rows


def _status_for(p: float, proof: str) -> str:
    """Clinched/eliminated only when proven. A proof that contradicts the simulation is a bug."""
    if proof == "clinched":
        if p < 1.0:
            raise AssertionError(f"proof says clinched but the simulation has P = {p}")
        return "clinched"
    if proof == "eliminated":
        if p > 0.0:
            raise AssertionError(f"proof says eliminated but the simulation has P = {p}")
        return "eliminated"
    return "estimate"


def _axis_max(games: list[dict[str, object]]) -> int:
    mags = [abs(float(g["swing_pp"])) for g in games if g["label"] in ("root_for", "slight_lean") and g["swing_pp"] is not None]
    return max(2, math.ceil(max(mags))) if mags else 2


def _rank(games: list[dict[str, object]]) -> list[dict[str, object]]:
    games = sorted(games, key=lambda g: (-float(g["leverage_pp"]), str(g["game_id"])))
    rank = 0
    for g in games:
        if g["label"] in ("root_for", "slight_lean"):
            rank += 1
            g["rank_in_week"] = rank
        else:
            g["rank_in_week"] = None
    return games


def _team_entries(league: League, st: Standings, ratings: dict[str, float]) -> list[dict[str, object]]:
    out = []
    for abbr, t in league.teams.items():
        mode, text = chip_text(t.primary)
        out.append({
            "abbr": abbr, "short": t.short, "city": t.city, "nickname": t.nickname,
            "conference": t.conference, "division": t.division, "primary": t.primary,
            "secondary": t.secondary, "chip_mode": mode, "chip_text": text,
            "record": st.records[abbr].as_json(),
            "division_record": st.div_records[abbr].as_json(),
            "conference_record": st.conf_records[abbr].as_json(),
            "current_division_rank": st.division_rank[abbr],
            "current_seed": st.seed[abbr],
            "elo_rating": round(ratings.get(abbr, config.ELO_MEAN), 1),
        })
    return out


def compute_data_version(payload: dict[str, object]) -> str:
    content = {k: v for k, v in payload.items() if k not in VOLATILE_KEYS}
    blob = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:8]


def dumps(payload: dict[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def build_payload(
    league: League,
    prior: dict[str, float],
    run: RunInfo,
    n_sims: int = config.N_SIMS,
    focus: str = config.FOCUS_TEAM,
) -> tuple[dict[str, object], SimResult | None]:
    phase = league.phase()
    warnings = list(run.warnings)
    ratings = replay(league.completed, prior)
    probs = {g.game_id: game_probability(g, ratings) for g in league.remaining}
    checked, disagreements = check_orientation(league.games) if league.games else (0, 0)
    st = current_standings(league)
    sim: SimResult | None = None
    proofs: dict[str, Proof] = {}
    nfc = [a for a, t in league.teams.items() if t.conference == "NFC"]

    playoffs_p: dict[str, float] = {}
    division_p: dict[str, float] = {}
    focus_seeds: np.ndarray | None = None
    if phase == "regular":
        sim = simulate(league, probs, n_sims, focus)
        proofs = prove(sim.sched)
        for abbr in nfc:
            col = sim.base.seeds[:, sim.team_col(abbr)]
            playoffs_p[abbr] = float((col > 0).mean())
            division_p[abbr] = float(((col >= 1) & (col <= 4)).mean())
        focus_seeds = sim.base.seeds[:, sim.team_col(focus)]
    elif phase in ("postseason", "offseason") and league.games:
        # Every game is final: the standings are the answer, no simulation needed.
        for abbr in nfc:
            seed = st.seed[abbr]
            playoffs_p[abbr] = 1.0 if seed else 0.0
            division_p[abbr] = 1.0 if seed and seed <= 4 else 0.0
            proofs[abbr] = Proof(
                "clinched" if seed else "eliminated",
                "clinched" if seed and seed <= 4 else "eliminated",
            )
        seed_f = st.seed[focus]
        focus_seeds = np.array([seed_f or 0], dtype=np.int8)

    def prob_obj(abbr: str, kind: str) -> dict[str, object] | None:
        table = playoffs_p if kind == "playoffs" else division_p
        if abbr not in table:
            return None
        proof = getattr(proofs.get(abbr, Proof("undetermined", "undetermined")), kind)
        return probability(table[abbr], _status_for(table[abbr], proof))

    focus_block: dict[str, object] = {
        "team": focus,
        "record": st.records[focus].as_json(),
        "current_seed": st.seed[focus],
        "current_division_rank": st.division_rank[focus],
        "playoffs": prob_obj(focus, "playoffs"),
        "division": prob_obj(focus, "division"),
        "bye": None,
        "seed_distribution": [],
        "proof": {
            "playoffs": proofs[focus].playoffs if focus in proofs else "undetermined",
            "division": proofs[focus].division if focus in proofs else "undetermined",
            "method": PROOF_METHOD,
        },
        "schedule": _schedule_rows(league, focus, probs),
        "games": [],
        "final_seed": st.seed[focus] if phase in ("postseason", "offseason") and league.games else None,
    }
    if focus_seeds is not None:
        bye = float((focus_seeds == 1).mean())
        bye_status = "estimate"
        if phase != "regular":
            bye_status = "clinched" if bye == 1.0 else "eliminated"
        focus_block["bye"] = probability(bye, bye_status)
        focus_block["seed_distribution"] = seed_shares(focus_seeds)

    games_by_id = {g.game_id: g for g in league.games}
    rooting: dict[str, object] | None = None
    if sim is not None:
        assert focus_seeds is not None
        made = focus_seeds > 0
        entries = league_game_entries(sim, made, focus)
        for e in entries:
            g = games_by_id[str(e["game_id"])]
            kickoff, tbd = _kickoff(league, g)
            e.update({"week": g.week, "kickoff_utc": kickoff, "kickoff_tbd": tbd, "neutral_site": g.neutral_site})
        focus_games = focus_game_entries(sim, focus)
        for e in focus_games:
            g = games_by_id[str(e["game_id"])]
            kickoff, tbd = _kickoff(league, g)
            e.update({"week": g.week, "kickoff_utc": kickoff, "kickoff_tbd": tbd, "neutral_site": g.neutral_site})
        focus_block["games"] = sorted(focus_games, key=lambda e: (int(e["week"]), str(e["game_id"])))
        week = league.current_week()
        assert week is not None
        this_week = _rank([e for e in entries if e["week"] == week])
        later = []
        for w in sorted({int(e["week"]) for e in entries if int(e["week"]) > week}):
            ws = _rank([e for e in entries if e["week"] == w])
            later.append({"week": w, "axis_max_pp": _axis_max(ws), "kickoff_tbd": w in league.tbd_weeks, "games": ws})
        rooting = {
            "week": week,
            "axis_max_pp": _axis_max(this_week),
            "total_leverage_pp": round(sum(float(e["leverage_pp"]) for e in this_week), 4),
            "games": this_week,
            "later_weeks": later,
        }

    picture_order = sorted(
        nfc, key=lambda a: (st.hunt_rank[a] if st.hunt_rank[a] is not None else 99, a)
    )
    picture = [{
        "abbr": a,
        "current_seed": st.seed[a],
        "hunt_rank": st.hunt_rank[a],
        "record": st.records[a].as_json(),
        "playoffs": prob_obj(a, "playoffs"),
        "division": prob_obj(a, "division"),
        "is_focus": a == focus,
    } for a in picture_order]

    mix = Counter(p.p_source for p in probs.values())
    last = league.last_completed()
    p_focus = playoffs_p.get(focus, 0.0)
    payload: dict[str, object] = {
        "schema_version": 1,
        "status": run.status,
        "status_detail": run.status_detail,
        "season": league.season,
        "season_phase": phase,
        "current_week": league.current_week(),
        "fetched_at": run.fetched_at,
        "data_version": "00000000",
        "focus_team": focus,
        "sources": run.sources,
        "warnings": warnings,
        "teams": _team_entries(league, st, ratings),
        "focus": focus_block,
        "rooting_guide": rooting,
        "nfc_picture": picture,
        "model": {
            "n_sims": sim.n if sim else 0,
            "master_seed_hex": f"{config.MASTER_SEED:016x}",
            "rng": "Philox, one independent stream per game, keyed by a hash of the game id and the season seed",
            "games_total": len(league.games),
            "games_completed": len(league.completed),
            "games_remaining": len(league.remaining),
            "last_completed_game_id": last.game_id if last else None,
            "p_source_mix": {k: mix.get(k, 0) for k in ("market", "spread", "elo")},
            "sigma_points": config.SIGMA_POINTS,
            "hfa_elo": config.HFA_ELO,
            "elo_k": config.ELO_K,
            "elo_prior": (
                f"previous {config.ELO_PRIOR_SEASONS} seasons replayed from {config.ELO_MEAN:.0f}, "
                f"regressed {config.ELO_REGRESSION:.2f} toward the mean between seasons"
            ),
            "tie_probability": (
                f"{config.TIE_BASE} * exp(-|expected margin| / {config.TIE_DECAY_POINTS:g}), "
                f"clipped to [{config.TIE_MIN}, {config.TIE_MAX}]"
            ),
            "devig": "multiplicative",
            "tiebreak_depth": "through strength of schedule (step 6), then a deterministic coin toss",
            "sov_tie_interpretation": (
                "a tied game counts half: half weight in both the numerator and the denominator "
                "of strength of victory (our interpretation; the rule text does not define it)"
            ),
            "tiebreak_step_histogram": dict(sorted(sim.base.log.histogram.items())) if sim else {},
            "coin_toss_invocations": sim.base.log.coin_tosses if sim else 0,
            "label_se_multiplier": config.LABEL_SE_MULTIPLIER,
            "label_floor_pp": config.LABEL_FLOOR_PP,
            "root_for_threshold_pp": config.ROOT_FOR_THRESHOLD_PP,
            "min_conditional_sample": config.MIN_CONDITIONAL_SAMPLE,
            "playoffs_se_pp": round(se_pp(p_focus, sim.n), 4) if sim else 0.0,
            "orientation_check": {"games_checked": checked, "disagreements": disagreements},
        },
    }
    payload["data_version"] = compute_data_version(payload)
    return payload, sim


def sanity_check(payload: dict[str, object]) -> None:
    """Invariants that must hold on every build (modeling M6 #14, #17)."""
    focus = payload["focus"]
    assert isinstance(focus, dict)
    shares = focus["seed_distribution"]
    if shares:
        total = sum(float(s["probability_fraction"]) for s in shares)
        assert abs(total - 1.0) < 1e-5, f"seed shares sum to {total}"
        p_in = 1.0 - float(shares[-1]["probability_fraction"])
        playoffs, division, bye = focus["playoffs"], focus["division"], focus["bye"]
        assert abs(p_in - float(playoffs["probability_fraction"])) < 1e-5
        assert float(division["probability_fraction"]) <= float(playoffs["probability_fraction"]) + 1e-12
        assert float(bye["probability_fraction"]) <= float(division["probability_fraction"]) + 1e-12
