"""Spread sign convention (HANDOFF C1): positive spread_line means the HOME team is favored.

The golden test flips Green Bay from heavy favorite to heavy underdog in its remaining games, in
both home and away positions, and requires the simulated playoff chance to move the right way.
An inverted sign anywhere between games.csv and the standings fails it.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from pipeline.model.game_probs import (
    OrientationError,
    assert_known_favorite,
    check_orientation,
    game_probability,
)
from pipeline.sim.simulate import simulate

from .conftest import game


def test_spread_tier_positive_means_home_favored():
    home_fav = game_probability(game("GB", "CHI", spread=7.0), {})
    away_fav = game_probability(game("GB", "CHI", spread=-7.0), {})
    assert home_fav.p_source == "spread" and home_fav.p_home > 0.6 > home_fav.p_away
    assert away_fav.p_away > 0.6 > away_fav.p_home
    assert_known_favorite(home_fav, "GB", "GB")
    assert_known_favorite(away_fav, "CHI", "GB")
    with pytest.raises(OrientationError):
        assert_known_favorite(home_fav, "CHI", "GB")


def test_market_tier_and_probabilities_sum_to_one():
    p = game_probability(game("GB", "CHI", spread=6.5, home_ml=-280, away_ml=230), {})
    assert p.p_source == "market"
    assert p.p_home > 0.7
    assert p.p_home + p.p_away + p.p_tie == pytest.approx(1.0, abs=1e-12)
    assert p.home_margin_expectation == 6.5


def test_elo_tier_follows_ratings_and_home_field():
    strong_home = game_probability(game("GB", "CHI"), {"GB": 1650, "CHI": 1450})
    strong_away = game_probability(game("GB", "CHI"), {"GB": 1450, "CHI": 1650})
    even = game_probability(game("GB", "CHI"), {"GB": 1500, "CHI": 1500})
    assert strong_home.p_source == "elo"
    assert strong_home.p_home > 0.7 and strong_away.p_away > 0.6
    assert even.p_home > even.p_away  # home field
    assert strong_home.home_margin_expectation > 0 > strong_away.home_margin_expectation


def test_orientation_check_passes_on_real_data_and_fails_when_flipped(fixture_league):
    checked, bad = check_orientation(fixture_league.games)
    assert checked > 100 and bad == 0
    flipped = [replace(g, spread_line=-g.spread_line) if g.spread_line is not None else g for g in fixture_league.games]
    with pytest.raises(OrientationError):
        check_orientation(flipped)


def test_golden_focus_team_favorite_vs_underdog(fixture_league):
    """Green Bay as a 14-point favorite in every remaining game, home and away, must do far better
    than as a 14-point underdog."""
    def set_line(g, gb_by):
        if "GB" not in (g.home, g.away) or g.completed:
            return g
        home_margin = gb_by if g.home == "GB" else -gb_by
        return replace(g, spread_line=home_margin, home_moneyline=None, away_moneyline=None)

    def p_in(gb_by: float) -> float:
        league = replace(fixture_league, games=[set_line(g, gb_by) for g in fixture_league.games])
        probs = {g.game_id: game_probability(g, {}) for g in league.remaining}
        for g in league.remaining:
            if "GB" in (g.home, g.away):
                assert probs[g.game_id].p_source == "spread"
                assert_known_favorite(probs[g.game_id], "GB" if gb_by > 0 else g.opponent("GB"), g.home)
        sim = simulate(league, probs, 1500, "GB")
        return float((sim.base.seeds[:, sim.team_col("GB")] > 0).mean())

    high, low = p_in(14.0), p_in(-14.0)
    assert high > low + 0.3
    assert high > 0.5 and low < 0.1
    # GB has both home and away games left, so both orientations were exercised.
    left = [g for g in fixture_league.remaining if "GB" in (g.home, g.away)]
    assert {g.home == "GB" for g in left} == {True, False}
