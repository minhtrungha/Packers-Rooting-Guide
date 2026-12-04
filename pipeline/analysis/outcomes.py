"""Marginal probabilities and how they are displayed (HANDOFF C8, frontend §5.1).

A Monte Carlo never prints 0% or 100%. Zero hits out of N is not a proof of elimination, so the
words "clinched" and "eliminated" appear only when the deterministic check in ``clinch.py``
proves them. Probabilities are shown as whole percents.
"""

from __future__ import annotations

import math

import numpy as np


def display_probability(p: float, status: str = "estimate") -> str:
    if status == "clinched":
        return "Clinched"
    if status == "eliminated":
        return "Eliminated"
    if p <= 0.001:
        return "<0.1%"
    if p >= 0.999:
        return ">99.9%"
    k = round(100 * p)
    if k <= 0:
        return "<1%"
    if k >= 100:
        return ">99%"
    return f"{k}%"


def probability(p: float, status: str = "estimate") -> dict[str, object]:
    return {"probability_fraction": round(float(p), 6), "display": display_probability(p, status), "status": status}


def seed_shares(seeds: np.ndarray) -> list[dict[str, object]]:
    """Seeds 1-7 then 'miss', from integer counts over the same simulations: sums to exactly 1."""
    n = seeds.size
    counts = [int((seeds == s).sum()) for s in range(1, 8)]
    miss = n - sum(counts)
    shares = [{"seed": s, "probability_fraction": round(c / n, 6)} for s, c in zip(range(1, 8), counts, strict=True)]
    shares.append({"seed": None, "probability_fraction": round(miss / n, 6)})
    return shares


def se_pp(p: float, n: int) -> float:
    return 100.0 * math.sqrt(max(p * (1 - p), 0.0) / n) if n else 0.0
