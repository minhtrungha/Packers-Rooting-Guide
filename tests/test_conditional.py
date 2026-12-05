"""Leverage math (modeling M6 #19-22, HANDOFF C4) and the one product rule."""

from __future__ import annotations

import math

import numpy as np
import pytest

from pipeline import config
from pipeline.analysis.leverage import label_game, magnitude_bucket
from pipeline.sim.rng import AWAY, HOME, TIE


def test_law_of_total_probability_exact(built):
    """sum_o (n_o / N) * P(in | o) == P(in), exactly, for every remaining game. Catches any mask
    or column misalignment between the outcome matrix and the seeds."""
    _, sim = built
    made = sim.base.seeds[:, sim.team_col("GB")] > 0
    n = sim.n
    p_all = made.sum() / n
    for c in range(len(sim.sched.rem_ids)):
        col = sim.outcomes[:, c]
        total = 0.0
        for code in (HOME, AWAY, TIE):
            mask = col == code
            if mask.any():
                total += (mask.sum() / n) * (made[mask].sum() / mask.sum())
        assert total == pytest.approx(p_all, abs=1e-12)


def test_published_conditionals_match_the_filtered_batch(built):
    payload, sim = built
    made = sim.base.seeds[:, sim.team_col("GB")] > 0
    col_of = {gid: c for c, gid in enumerate(sim.sched.rem_ids)}
    games = list(payload["rooting_guide"]["games"])
    for wk in payload["rooting_guide"]["later_weeks"]:
        games += wk["games"]
    assert len(games) == len(sim.sched.rem_ids) - 6  # every non-GB remaining game, once
    for g in games:
        col = sim.outcomes[:, col_of[g["game_id"]]]
        assert g["n_home"] == int((col == HOME).sum())
        assert g["n_away"] == int((col == AWAY).sum())
        if g["playoffs_if_home_fraction"] is not None:
            assert g["playoffs_if_home_fraction"] == pytest.approx(made[col == HOME].mean(), abs=1e-6)
        if g["swing_pp"] is not None:
            want = 100 * (made[col == HOME].mean() - made[col == AWAY].mean())
            assert g["swing_pp"] == pytest.approx(want, abs=1e-3)


def test_filtered_and_paired_estimates_agree_for_gb_games(built):
    """M6 #20: P(in | GB wins) - P(in | GB loses) from forced passes vs from filtering the base."""
    payload, sim = built
    made = sim.base.seeds[:, sim.team_col("GB")] > 0
    fidx = sim.sched.index["GB"]
    for g in payload["focus"]["games"]:
        c = sim.sched.rem_ids.index(g["game_id"])
        home = sim.sched.rem_home[c] == fidx
        col = sim.outcomes[:, c]
        w, lo = (col == (HOME if home else AWAY)), (col == (AWAY if home else HOME))
        pw, pl = made[w].mean(), made[lo].mean()
        filtered = 100 * (pw - pl)
        se_f = 100 * math.sqrt(pw * (1 - pw) / w.sum() + pl * (1 - pl) / lo.sum())
        tol = 3 * math.sqrt(se_f**2 + g["se_swing_pp"] ** 2) + 0.05
        assert abs(filtered - g["swing_pp"]) <= tol, g["game_id"]


def test_gb_wins_never_hurt_much(built):
    """M6 #21: P(in | GB wins) >= P(in | GB loses); > 1 pp the other way is a hard failure."""
    payload, _ = built
    for g in payload["focus"]["games"]:
        assert g["playoffs_if_win_fraction"] - g["playoffs_if_loss_fraction"] > -0.01, g["game_id"]
        assert g["division_if_win_fraction"] - g["division_if_loss_fraction"] > -0.01, g["game_id"]


def test_labels_follow_the_noise_rule():
    floor = config.LABEL_FLOOR_PP
    assert label_game(0.4, 0.05) == ("no_effect", floor)  # below the absolute floor
    assert label_game(1.0, 0.4)[0] == "no_effect"  # below 3 standard errors (1.2)
    assert label_game(-1.3, 0.4)[0] == "slight_lean"
    assert label_game(2.9, 0.1)[0] == "slight_lean"
    assert label_game(3.0, 0.1)[0] == "root_for"
    assert label_game(-6.0, 1.5)[0] == "root_for"
    assert label_game(None, None) == ("insufficient_sample", None)
    assert magnitude_bucket(0.6, "slight_lean") == "negligible"
    assert magnitude_bucket(12.0, "root_for") == "huge"
    assert magnitude_bucket(1.0, "no_effect") == "none"


def test_no_root_for_on_noise_in_the_payload(built):
    payload, _ = built
    guide = payload["rooting_guide"]
    games = list(guide["games"]) + [g for wk in guide["later_weeks"] for g in wk["games"]]
    labelled = 0
    for g in games:
        if g["label"] in ("root_for", "slight_lean"):
            labelled += 1
            assert abs(g["swing_pp"]) >= g["eps_pp"] >= config.LABEL_FLOOR_PP
            assert g["eps_pp"] == pytest.approx(max(3 * g["se_swing_pp"], config.LABEL_FLOOR_PP), abs=1e-3)
            assert g["root_for"] in (g["home"], g["away"]) and g["root_against"] != g["root_for"]
            winner_home = g["root_for"] == g["home"]
            assert (g["swing_pp"] > 0) == winner_home
            assert g["rank_in_week"] is not None
        else:
            assert g["root_for"] is None and g["rank_in_week"] is None
            assert g["magnitude_bucket"] == "none"
    assert labelled > 0
    ranks = [g["rank_in_week"] for g in guide["games"] if g["rank_in_week"]]
    assert ranks == list(range(1, len(ranks) + 1))
    lev = [g["leverage_pp"] for g in guide["games"]]
    assert lev == sorted(lev, reverse=True)


def test_afc_games_are_not_zeroed_out(built):
    payload, _ = built
    games = payload["rooting_guide"]["games"] + [g for wk in payload["rooting_guide"]["later_weeks"] for g in wk["games"]]
    afc = [g for g in games if g["scope"] == "afc"]
    assert afc, "the snapshot has AFC games left"
    assert any(g["swing_pp"] not in (None, 0.0) for g in afc)
    assert np.isfinite([g["leverage_pp"] for g in afc]).all()
