"""Devig, Elo and the tie model."""

from __future__ import annotations

import pytest

from pipeline import config
from pipeline.model.devig import american_to_decimal, devig_multiplicative
from pipeline.model.elo import elo_to_spread, update, win_prob
from pipeline.model.game_probs import spread_to_p_home, tie_probability


def test_american_odds():
    assert american_to_decimal(-200) == pytest.approx(1.5)
    assert american_to_decimal(150) == pytest.approx(2.5)


def test_devig_multiplicative_removes_the_margin():
    p_home, p_away = devig_multiplicative(-110, -110)
    assert p_home == pytest.approx(0.5) and p_away == pytest.approx(0.5)
    p_home, p_away = devig_multiplicative(-280, 230)
    assert p_home + p_away == pytest.approx(1.0)
    assert 0.70 < p_home < 0.72  # raw 0.737 / 0.303, total 1.040


def test_devig_rejects_implausible_books():
    assert devig_multiplicative(-1000, -1000) is None  # overround far above the limit
    assert devig_multiplicative(500, 500) is None  # negative overround


def test_spread_mapping_uses_sigma():
    assert spread_to_p_home(0.0) == pytest.approx(0.5)
    assert spread_to_p_home(config.SIGMA_POINTS) == pytest.approx(0.8413, abs=1e-4)
    assert spread_to_p_home(-3.0) == pytest.approx(1 - spread_to_p_home(3.0))


def test_tie_probability_shape():
    assert tie_probability(0.0) == pytest.approx(min(config.TIE_BASE, config.TIE_MAX))
    assert tie_probability(3.0) > tie_probability(10.0) >= config.TIE_MIN
    assert tie_probability(-7.0) == tie_probability(7.0)
    assert tie_probability(1000.0) == config.TIE_MIN


def test_elo_win_probability_and_spread_agree_in_sign():
    assert win_prob(1500, 1500) > 0.5  # home field
    assert win_prob(1500, 1500, hfa=0) == pytest.approx(0.5)
    assert elo_to_spread(1600, 1500) > 0 > elo_to_spread(1400, 1600)


def test_elo_update_is_zero_sum_and_moves_the_right_way():
    h, a = update(1500, 1500, 24, 10)
    assert h > 1500 > a
    assert h - 1500 == pytest.approx(1500 - a)
    h2, a2 = update(1500, 1500, 10, 24)
    assert h2 < 1500 < a2
    ht, at = update(1600, 1400, 20, 20)  # a tie costs the favourite
    assert ht < 1600 and at > 1400
