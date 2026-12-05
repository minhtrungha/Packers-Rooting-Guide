"""Monte Carlo orchestration (modeling M1.1, M4.3/M4.4 with HANDOFF C7 applied).

One base pass over N simulated season endings, retained in full because the rooting guide is
conditional filtering over it. Then, for each of the focus team's remaining games only, three
forced passes (win, loss, tie) on the SAME uniforms: the paired estimator. A simulation whose
base outcome already equals the forced outcome is identical in the forced world, so only the
others are re-seeded.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import numpy as np

from ..league import League
from ..model.game_probs import GameProb
from .rng import AWAY, HOME, TIE, outcome_matrix
from .seeding import seed_conference, seeds_by_team
from .standings import Schedule, build_batch, build_schedule
from .tiebreakers import Tiebreaker, TiebreakLog

log = logging.getLogger(__name__)

CONFERENCE = "NFC"


@dataclass
class PassResult:
    seeds: np.ndarray  # (N, 16) seed per conference club, 0 = out
    log: TiebreakLog


@dataclass
class SimResult:
    sched: Schedule
    probs: list[GameProb]  # aligned with the outcome-matrix columns
    outcomes: np.ndarray  # (N, R)
    base: PassResult
    forced: dict[tuple[str, str], np.ndarray] = field(default_factory=dict)  # (game_id, win|loss|tie)
    timing: dict[str, float] = field(default_factory=dict)

    @property
    def n(self) -> int:
        return int(self.outcomes.shape[0])

    @property
    def conf_teams(self) -> list[int]:
        return self.sched.conf_teams[CONFERENCE]

    def team_col(self, abbr: str) -> int:
        return self.conf_teams.index(self.sched.index[abbr])


def run_pass(sched: Schedule, outcomes: np.ndarray, sim_ids: np.ndarray) -> PassResult:
    batch = build_batch(sched, outcomes, sim_ids)
    tb = Tiebreaker(batch)
    order = seed_conference(tb, CONFERENCE)
    return PassResult(seeds_by_team(order, sched.conf_teams[CONFERENCE]), tb.log)


def simulate(league: League, probs: dict[str, GameProb], n: int, focus: str) -> SimResult:
    t0 = time.perf_counter()
    sched = build_schedule(league)
    aligned = [probs[gid] for gid in sched.rem_ids]
    p_home = np.array([p.p_home for p in aligned])
    p_tie = np.array([p.p_tie for p in aligned])
    outcomes = outcome_matrix(sched.rem_ids, p_home, p_tie, n)
    t1 = time.perf_counter()
    base = run_pass(sched, outcomes, np.arange(n, dtype=np.int64))
    t2 = time.perf_counter()
    result = SimResult(sched, aligned, outcomes, base)
    fidx = sched.index[focus]
    for c, gid in enumerate(sched.rem_ids):
        focus_home = sched.rem_home[c] == fidx
        if not focus_home and sched.rem_away[c] != fidx:
            continue
        codes = {
            "win": HOME if focus_home else AWAY,
            "loss": AWAY if focus_home else HOME,
            "tie": TIE,
        }
        for label, code in codes.items():
            seeds = base.seeds.copy()
            changed = np.nonzero(outcomes[:, c] != code)[0]
            if changed.size:
                sub = outcomes[changed].copy()
                sub[:, c] = code
                seeds[changed] = run_pass(sched, sub, changed).seeds
            result.forced[(gid, label)] = seeds
    t3 = time.perf_counter()
    result.timing = {
        "draws_seconds": round(t1 - t0, 3),
        "base_pass_seconds": round(t2 - t1, 3),
        "paired_passes_seconds": round(t3 - t2, 3),
    }
    log.info(
        "simulated %d seasons x %d games: draws %.2fs, base pass %.2fs, %d paired passes %.2fs",
        n, len(aligned), t1 - t0, t2 - t1, len(result.forced), t3 - t2,
    )
    return result
