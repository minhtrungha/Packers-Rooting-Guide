"""Which results help the focus team, and by how much (modeling M4 with HANDOFF C4/C7/C11).

League games: filter the retained base pass on each game's outcome. Filtering gives an unbiased
sample of the exact conditional distribution under the model, and the two branches are disjoint,
so ``SE(swing) = sqrt(p_h(1-p_h)/n_h + p_a(1-p_a)/n_a)``.

The one product rule: never tell anyone to root for noise. ``eps = max(3 * SE, 0.5 pp)``; a game
whose |swing| is below eps gets no rooting instruction. The label and the magnitude bucket are
both decided here, in percentage points, and the template re-derives nothing.

Focus-team games: the paired estimator from the forced passes in ``simulate.py``.
"""

from __future__ import annotations

import math

import numpy as np

from .. import config
from ..sim.rng import AWAY, HOME, TIE
from ..sim.simulate import SimResult


def label_game(swing_pp: float | None, se_pp: float | None) -> tuple[str, float | None]:
    """Return (label, eps_pp). The single function that decides whether a game gets a rooting
    instruction."""
    if swing_pp is None or se_pp is None:
        return "insufficient_sample", None
    eps = max(config.LABEL_SE_MULTIPLIER * se_pp, config.LABEL_FLOOR_PP)
    mag = abs(swing_pp)
    if mag < eps:
        return "no_effect", eps
    if mag < config.ROOT_FOR_THRESHOLD_PP:
        return "slight_lean", eps
    return "root_for", eps


def magnitude_bucket(swing_pp: float | None, label: str) -> str:
    """Frontend §4.3's six buckets, computed from the same number against the labeling floor."""
    if label in ("no_effect", "insufficient_sample") or swing_pp is None:
        return "none"
    mag = abs(swing_pp)
    if mag < 0.8:
        return "negligible"
    if mag < 2.0:
        return "slight"
    if mag < 5.0:
        return "meaningful"
    if mag < 10.0:
        return "big"
    return "huge"


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(float(x), nd)


def league_game_entries(sim: SimResult, made: np.ndarray, focus: str) -> list[dict[str, object]]:
    """One entry per remaining game the focus team is not playing."""
    s = sim.sched
    fidx = s.index[focus]
    p_all = float(made.mean())
    n = sim.n
    entries: list[dict[str, object]] = []
    for c, gid in enumerate(s.rem_ids):
        h, a = int(s.rem_home[c]), int(s.rem_away[c])
        if fidx in (h, a):
            continue
        prob = sim.probs[c]
        col = sim.outcomes[:, c]
        branches = {}
        for code in (HOME, AWAY, TIE):
            mask = col == code
            cnt = int(mask.sum())
            branches[code] = (cnt, float(made[mask].mean()) if cnt else None)
        n_h, p_h = branches[HOME]
        n_a, p_a = branches[AWAY]
        n_t, p_t = branches[TIE]
        ok = n_h >= config.MIN_CONDITIONAL_SAMPLE and n_a >= config.MIN_CONDITIONAL_SAMPLE
        if ok:
            assert p_h is not None and p_a is not None
            swing = 100.0 * (p_h - p_a)
            se = 100.0 * math.sqrt(p_h * (1 - p_h) / n_h + p_a * (1 - p_a) / n_a)
        else:
            swing = se = None
        label, eps = label_game(swing, se)
        # Expected absolute move: model probabilities times filtered conditionals. The tie branch
        # is included only when its sample is large enough to say anything.
        lev = 0.0
        if p_h is not None:
            lev += prob.p_home * abs(p_h - p_all)
        if p_a is not None:
            lev += prob.p_away * abs(p_a - p_all)
        if p_t is not None and n_t >= config.MIN_CONDITIONAL_SAMPLE:
            lev += prob.p_tie * abs(p_t - p_all)
        root_for = root_against = None
        if label in ("root_for", "slight_lean"):
            assert swing is not None
            home_abbr, away_abbr = s.teams[h], s.teams[a]
            root_for, root_against = (home_abbr, away_abbr) if swing > 0 else (away_abbr, home_abbr)
        conf_h, conf_a = int(s.conference[h]), int(s.conference[a])
        scope = "cross" if conf_h != conf_a else ("nfc" if conf_h == 1 else "afc")
        entries.append({
            "game_id": gid,
            "home": s.teams[h],
            "away": s.teams[a],
            "p_home_fraction": round(prob.p_home, 6),
            "p_away_fraction": round(prob.p_away, 6),
            "p_tie_fraction": round(prob.p_tie, 6),
            "p_source": prob.p_source,
            "home_margin_expectation_points": round(prob.home_margin_expectation, 2),
            "n_home": n_h,
            "n_away": n_a,
            "playoffs_if_home_fraction": _r(p_h if n_h >= config.MIN_CONDITIONAL_SAMPLE else None, 6),
            "playoffs_if_away_fraction": _r(p_a if n_a >= config.MIN_CONDITIONAL_SAMPLE else None, 6),
            "swing_pp": _r(swing),
            "se_swing_pp": _r(se),
            "eps_pp": _r(eps),
            "leverage_pp": round(100.0 * lev, 4),
            "label": label,
            "magnitude_bucket": magnitude_bucket(swing, label),
            "root_for": root_for,
            "root_against": root_against,
            "precision": "filtered",
            "scope": scope,
        })
    assert n > 0
    return entries


def focus_game_entries(sim: SimResult, focus: str) -> list[dict[str, object]]:
    s = sim.sched
    fidx = s.index[focus]
    col = sim.team_col(focus)
    n = sim.n
    out: list[dict[str, object]] = []
    for c, gid in enumerate(s.rem_ids):
        h, a = int(s.rem_home[c]), int(s.rem_away[c])
        if fidx not in (h, a):
            continue
        prob = sim.probs[c]
        home = h == fidx
        seeds = {k: sim.forced[(gid, k)][:, col] for k in ("win", "loss", "tie")}
        made = {k: v > 0 for k, v in seeds.items()}
        div = {k: (v >= 1) & (v <= 4) for k, v in seeds.items()}
        d = made["win"].astype(np.int8) - made["loss"].astype(np.int8)
        swing = 100.0 * float(d.mean())
        se = 100.0 * float(d.std(ddof=1)) / math.sqrt(n) if n > 1 else 0.0
        out.append({
            "game_id": gid,
            "opponent": s.teams[a if home else h],
            "home_away": "home" if home else "away",
            "p_win_fraction": round(prob.p_home if home else prob.p_away, 6),
            "p_loss_fraction": round(prob.p_away if home else prob.p_home, 6),
            "p_tie_fraction": round(prob.p_tie, 6),
            "p_source": prob.p_source,
            "playoffs_if_win_fraction": round(float(made["win"].mean()), 6),
            "playoffs_if_loss_fraction": round(float(made["loss"].mean()), 6),
            "playoffs_if_tie_fraction": round(float(made["tie"].mean()), 6),
            "division_if_win_fraction": round(float(div["win"].mean()), 6),
            "division_if_loss_fraction": round(float(div["loss"].mean()), 6),
            "swing_pp": round(swing, 4),
            "se_swing_pp": round(se, 4),
            "precision": "paired",
        })
    return out
