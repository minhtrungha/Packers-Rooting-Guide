"""Moneyline devig. Multiplicative only for v1 (HANDOFF C11): on two-way lines the alternatives
differ by under a point."""

from __future__ import annotations

from .. import config


def american_to_decimal(american: int) -> float:
    if american == 0:
        raise ValueError("an American price of 0 is not a price")
    if american < 0:
        return 1.0 + 100.0 / abs(american)
    return 1.0 + american / 100.0


def devig_multiplicative(home_american: int, away_american: int) -> tuple[float, float] | None:
    """Return fair (p_home, p_away), or None if the pair is unusable (fall through to the next
    tier): a zero price, a negative overround, or an overround above MAX_OVERROUND."""
    try:
        q_home = 1.0 / american_to_decimal(home_american)
        q_away = 1.0 / american_to_decimal(away_american)
    except ValueError:
        return None
    total = q_home + q_away
    overround = total - 1.0
    if overround < 0 or overround > config.MAX_OVERROUND:
        return None
    return q_home / total, q_away / total
