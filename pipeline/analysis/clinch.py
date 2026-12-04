"""Deterministic clinch / elimination proofs, separate from the Monte Carlo (HANDOFF C8).

These are sufficient conditions computed from records alone, so they never claim more than is
true. They can fail to prove a real clinch or elimination; the page then shows "<0.1%" or
">99.9%" instead of a verdict, which is the safe direction.

Notation: every club finishes with the same number of games, so final records compare by
half-wins. For a club t, ``lo[t]`` is its current half-wins (loses out) and ``hi[t]`` is
``lo[t] + 2 * remaining[t]`` (wins out).

Eliminated from the division: some rival's ``lo`` exceeds the club's ``hi``.
Clinched the division: no rival's ``hi`` reaches the club's ``lo``.
Eliminated from the playoffs: it cannot win the division, and in every outcome at least three
  non-division-winners finish strictly ahead. Let A be the conference clubs whose ``lo`` exceeds
  the club's ``hi`` (always strictly ahead). At most one club of A per division can win that
  division, so at least ``sum over divisions of max(0, |A in division| - 1)`` clubs of A are wild-
  card rivals strictly ahead. If that is three or more, the club is out.
Clinched a playoff spot: it clinched its division, or the clubs that could finish level with or
  ahead of it (B: ``hi`` >= the club's ``lo``) are so few that at most two wild-card rivals can
  be: the club's own division winner is in B and is not a wild-card rival, so ``|B| - 1 <= 2``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..sim.standings import Schedule

METHOD = (
    "Record bounds: a team is called clinched or eliminated only if every possible result of the "
    "remaining games guarantees it, ignoring tiebreakers in the team's favour."
)


@dataclass(frozen=True)
class Proof:
    playoffs: str  # clinched | eliminated | undetermined
    division: str


def prove(sched: Schedule, conference: str = "NFC") -> dict[str, Proof]:
    teams = sched.conf_teams[conference]
    if len(set(int(sched.g_final[t]) for t in teams)) != 1:
        # Unequal season lengths would need cross-multiplied bounds; prove nothing.
        return {sched.teams[t]: Proof("undetermined", "undetermined") for t in teams}
    rem = sched.g_final - sched.g_c
    lo = sched.hw_c.astype(np.int64)
    hi = lo + 2 * rem
    out: dict[str, Proof] = {}
    for t in teams:
        rivals = [o for o in teams if o != t]
        div_rivals = [o for o in rivals if sched.division[o] == sched.division[t]]
        div_out = any(lo[o] > hi[t] for o in div_rivals)
        div_in = all(hi[o] < lo[t] for o in div_rivals)
        ahead = [o for o in rivals if lo[o] > hi[t]]
        per_div: dict[int, int] = {}
        for o in ahead:
            per_div[int(sched.division[o])] = per_div.get(int(sched.division[o]), 0) + 1
        wildcard_rivals_ahead = sum(max(0, c - 1) for c in per_div.values())
        maybe_level = [o for o in rivals if hi[o] >= lo[t]]
        if div_in or len(maybe_level) - 1 <= 2:
            playoffs = "clinched"
        elif div_out and wildcard_rivals_ahead >= 3:
            playoffs = "eliminated"
        else:
            playoffs = "undetermined"
        division = "clinched" if div_in else ("eliminated" if div_out else "undetermined")
        out[sched.teams[t]] = Proof(playoffs, division)
    return out
