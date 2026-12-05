"""Random streams (HANDOFF C2, modeling M6 #24-26)."""

from __future__ import annotations

import numpy as np

from pipeline.sim.rng import AWAY, HOME, TIE, game_key, outcome_matrix, uniforms_for_game

IDS = ["2026_13_GB_NO", "2026_13_DAL_SEA", "2026_13_DET_ATL", "2026_14_BUF_GB", "2026_14_CHI_PHI"]


def test_different_games_get_distinct_streams():
    """C2: keying by game must give unrelated values, not the same stream shifted by a few draws."""
    draws = {gid: uniforms_for_game(gid, 2000) for gid in IDS}
    assert len({game_key(g) for g in IDS}) == len(IDS)
    for i, a in enumerate(IDS):
        for b in IDS[i + 1:]:
            x, y = draws[a], draws[b]
            assert not np.array_equal(x, y)
            # no shared values at any small offset (the failure mode of counter-keyed Philox)
            for lag in range(0, 9):
                assert np.intersect1d(x[lag:], y[: len(y) - lag]).size == 0
                assert np.intersect1d(y[lag:], x[: len(x) - lag]).size == 0
            assert abs(np.corrcoef(x, y)[0, 1]) < 0.1


def test_streams_are_reproducible_and_depend_on_the_master_seed():
    assert np.array_equal(uniforms_for_game(IDS[0], 100), uniforms_for_game(IDS[0], 100))
    assert not np.array_equal(uniforms_for_game(IDS[0], 100, master_seed=1), uniforms_for_game(IDS[0], 100, master_seed=2))


def test_column_for_a_game_is_unchanged_when_other_games_drop_out():
    """M6 #25: completing a game must not reshuffle the draws of any other game."""
    p_home = np.array([0.5, 0.6, 0.3, 0.45, 0.7])
    p_tie = np.full(5, 0.005)
    full = outcome_matrix(IDS, p_home, p_tie, 5000)
    keep = [0, 2, 3, 4]
    reduced = outcome_matrix([IDS[i] for i in keep], p_home[keep], p_tie[keep], 5000)
    assert np.array_equal(full[:, keep], reduced)


def test_outcome_frequencies_and_monotonicity():
    n = 200_000
    out = outcome_matrix(["x"], np.array([0.6]), np.array([0.01]), n)[:, 0]
    assert abs((out == HOME).mean() - 0.6) < 0.005
    assert abs((out == TIE).mean() - 0.01) < 0.002
    assert abs((out == AWAY).mean() - 0.39) < 0.005
    # Raising p_home by 0.01 (M6 #26): about 0.01 * N rows become HOME, no HOME row is lost, and
    # the only other change is the tie band sliding up by the same 0.01.
    bumped = outcome_matrix(["x"], np.array([0.61]), np.array([0.01]), n)[:, 0]
    assert np.all(bumped[out == HOME] == HOME)
    assert abs((bumped == HOME).mean() - (out == HOME).mean() - 0.01) < 0.001
    changed = bumped != out
    assert abs(changed.mean() - 0.02) < 0.002
    assert set(np.unique(bumped[changed]).tolist()) <= {HOME, TIE}
