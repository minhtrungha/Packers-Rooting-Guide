"""Per-game probabilities from three tiers, with the source recorded per game.

1. ``market``: devigged nflverse moneyline (multiplicative).
2. ``spread``: ``p_home = Phi(spread_line / SIGMA)``.
3. ``elo``:    fixed-HFA Elo replay.

Orientation (HANDOFF C1). nflverse ``spread_line`` is POSITIVE when the HOME team is favored. The
canonical field is ``home_margin_expectation`` (points the home team is expected to win by), set
equal to ``spread_line``. :func:`check_orientation` runs on every build and raises, failing the
build, if the spread and the moneyline disagree about who is favored.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist

from .. import config
from ..league import Game
from .devig import devig_multiplicative
from .elo import elo_to_spread, win_prob

_NORMAL = NormalDist()


class OrientationError(AssertionError):
    """Spread and moneyline disagree about which side is favored: a sign convention is wrong."""


@dataclass(frozen=True)
class GameProb:
    game_id: str
    p_home: float  # all three sum to 1
    p_away: float
    p_tie: float
    p_source: str  # market | spread | elo
    home_margin_expectation: float  # points, positive = home favored


def phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def spread_to_p_home(home_margin_expectation: float) -> float:
    return phi(home_margin_expectation / config.SIGMA_POINTS)


def p_home_to_margin(p_home: float) -> float:
    p = min(max(p_home, 1e-6), 1 - 1e-6)
    return _NORMAL.inv_cdf(p) * config.SIGMA_POINTS


def tie_probability(home_margin_expectation: float) -> float:
    p = config.TIE_BASE * math.exp(-abs(home_margin_expectation) / config.TIE_DECAY_POINTS)
    return min(max(p, config.TIE_MIN), config.TIE_MAX)


def market_p_home(g: Game) -> float | None:
    if g.home_moneyline is None or g.away_moneyline is None:
        return None
    fair = devig_multiplicative(g.home_moneyline, g.away_moneyline)
    return None if fair is None else fair[0]


def game_probability(g: Game, ratings: dict[str, float]) -> GameProb:
    p_market = market_p_home(g)
    if p_market is not None:
        margin = g.spread_line if g.spread_line is not None else p_home_to_margin(p_market)
        p_home_raw, source = p_market, "market"
    elif g.spread_line is not None:
        margin = g.spread_line
        p_home_raw, source = spread_to_p_home(margin), "spread"
    else:
        hfa = 0.0 if g.neutral_site else config.HFA_ELO
        eh = ratings.get(g.home, config.ELO_MEAN)
        ea = ratings.get(g.away, config.ELO_MEAN)
        margin = elo_to_spread(eh, ea, hfa)
        p_home_raw, source = win_prob(eh, ea, hfa), "elo"
    p_tie = tie_probability(margin)
    p_home = p_home_raw * (1.0 - p_tie)
    p_away = (1.0 - p_home_raw) * (1.0 - p_tie)
    return GameProb(g.game_id, p_home, p_away, p_tie, source, margin)


def check_orientation(games: list[Game], min_spread: float = 2.5) -> tuple[int, int]:
    """Every game that has both a moneyline and a spread of at least ``min_spread`` points must
    agree on the favored side, and the spread tier must put p_home > 0.5 when spread_line > 0.

    Returns (games_checked, disagreements). Raises OrientationError when the disagreements are
    more than a stray bad quote (over 10% of the checked games, or any when fewer than 10).
    """
    checked = disagree = 0
    for g in games:
        if g.spread_line is None or abs(g.spread_line) < min_spread:
            continue
        p_market = market_p_home(g)
        if p_market is None:
            continue
        checked += 1
        spread_side = g.spread_line > 0
        if (p_market > 0.5) != spread_side or (spread_to_p_home(g.spread_line) > 0.5) != spread_side:
            disagree += 1
    limit = 0 if checked < 10 else checked // 10
    if disagree > limit:
        raise OrientationError(
            f"spread_line and moneyline disagree on the favorite in {disagree} of {checked} games; "
            "the spread sign convention is probably inverted (positive must mean home favored)"
        )
    return checked, disagree


def assert_known_favorite(p: GameProb, favored: str, home: str) -> None:
    """Hard assertion used by tests and the build: the favored team gets p > 0.5."""
    if favored == home and not p.p_home > p.p_away:
        raise OrientationError(f"{p.game_id}: home favorite {home} has p_home {p.p_home:.3f}")
    if favored != home and not p.p_away > p.p_home:
        raise OrientationError(f"{p.game_id}: away favorite {favored} has p_away {p.p_away:.3f}")
