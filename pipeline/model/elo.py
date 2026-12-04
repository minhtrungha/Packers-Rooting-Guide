"""Fixed-HFA Elo (modeling M2.2 with HANDOFF C1/C7 applied).

Orientation: ``elo_to_spread`` returns the points the HOME team is expected to win by, POSITIVE when
the home team is favored. This is the nflverse ``spread_line`` convention, and it is the only
convention used anywhere in this codebase.

No fitted calibration (HANDOFF §4 item 3). Instead of a cold start, the preseason rating is each
team's final rating from a replay of the previous ELO_PRIOR_SEASONS seasons, regressed one third
toward the mean (the "preferred" initialization in M2.2). That avoids the under-dispersion a
12-game cold start produces without fitting anything.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from .. import config
from ..league import Game


def win_prob(elo_home: float, elo_away: float, hfa: float = config.HFA_ELO) -> float:
    d = (elo_home + hfa) - elo_away
    return 1.0 / (10.0 ** (-d / 400.0) + 1.0)


def elo_to_spread(elo_home: float, elo_away: float, hfa: float = config.HFA_ELO) -> float:
    """Expected home margin in points. POSITIVE = home favored."""
    return ((elo_home + hfa) - elo_away) / config.ELO_POINTS_PER_POINT


def update(
    elo_home: float, elo_away: float, home_pts: int, away_pts: int, hfa: float = config.HFA_ELO
) -> tuple[float, float]:
    e_home = win_prob(elo_home, elo_away, hfa)
    pd = home_pts - away_pts
    s_home = 1.0 if pd > 0 else (0.5 if pd == 0 else 0.0)
    adj_home, adj_away = elo_home + hfa, elo_away
    if pd == 0:
        # ln(0 + 1) = 0 would make a tie carry no information; treat it as a 1-point game from the
        # underdog's perspective.
        pd_eff = 1
        elo_w, elo_l = min(adj_home, adj_away), max(adj_home, adj_away)
    elif pd > 0:
        pd_eff, elo_w, elo_l = abs(pd), adj_home, adj_away
    else:
        pd_eff, elo_w, elo_l = abs(pd), adj_away, adj_home
    mult = math.log(abs(pd_eff) + 1.0) * (2.2 / ((elo_w - elo_l) * 0.001 + 2.2))
    delta = config.ELO_K * mult * (s_home - e_home)
    return elo_home + delta, elo_away - delta


def replay(games: Iterable[Game], start: dict[str, float]) -> dict[str, float]:
    """Replay completed games in order. Neutral-site games get no home-field advantage."""
    ratings = dict(start)
    for g in games:
        if not g.completed:
            continue
        assert g.home_score is not None and g.away_score is not None
        hfa = 0.0 if g.neutral_site else config.HFA_ELO
        h = ratings.get(g.home, config.ELO_MEAN)
        a = ratings.get(g.away, config.ELO_MEAN)
        ratings[g.home], ratings[g.away] = update(h, a, g.home_score, g.away_score, hfa)
    return ratings


def regress(ratings: dict[str, float]) -> dict[str, float]:
    keep = 1.0 - config.ELO_REGRESSION
    return {t: config.ELO_MEAN + keep * (r - config.ELO_MEAN) for t, r in ratings.items()}


def build_prior(history: list[Game], teams: Iterable[str]) -> dict[str, float]:
    """Preseason ratings: replay the given past seasons, regressing between seasons."""
    ratings = {t: config.ELO_MEAN for t in teams}
    season: int | None = None
    for g in history:
        if season is not None and g.season != season:
            ratings = regress(ratings)
        season = g.season
        ratings = replay([g], ratings)
    if season is not None:
        ratings = regress(ratings)
    return {t: round(ratings.get(t, config.ELO_MEAN), 3) for t in sorted(teams)}
