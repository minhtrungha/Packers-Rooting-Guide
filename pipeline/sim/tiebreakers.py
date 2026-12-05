"""NFL tiebreakers through step 6, vectorized over simulations (HANDOFF C7, modeling M3).

Division (two clubs, or three or more):
  1 head-to-head among the tied clubs  2 division record  3 common games  4 conference record
  5 strength of victory  6 strength of schedule  -> coin toss
Wild card, two clubs (step 0: same division -> division tiebreaker):
  1 head-to-head if they played  2 conference record  3 common games, minimum four
  4 strength of victory  5 strength of schedule  -> coin toss
Wild card, three or more clubs:
  1 reduce to the highest-ranked club of each division  2 head-to-head SWEEP only
  3 conference record  4 common games, minimum four  5 strength of victory
  6 strength of schedule  -> coin toss

Steps 7-11 (points rankings, net points, net touchdowns) are not implemented. This matches
nflseedR's default, and net touchdowns are not in games.csv at all. The coin toss is a
deterministic hash of (season, simulation index, context, teams) and every use is counted.

Mechanics (modeling M3.3): only one club advances per selection. When a step eliminates some but
not all of the remaining clubs, the survivors restart: division ties from step 1 of the format
for their new size; wild-card ties from step 1 of the two-club format if two remain, or from
step 2 of the multi-club format if three or more remain. Each step keeps the clubs with the best
value; it is not a stable multi-key sort.

Every function here takes a group of team indices and an array of simulation rows, and works on
the whole array at once. A configuration is a (group, step) pair; the number of distinct
configurations is small even when the number of tied simulations is large (modeling M1.3). The
unit fixtures run through exactly the same code with one simulation.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .. import config
from .rng import AWAY, HOME, TIE
from .standings import Batch

DIVISION_STEPS = (
    "head_to_head", "division_record", "common_games", "conference_record",
    "strength_of_victory", "strength_of_schedule",
)
WILDCARD_TWO_STEPS = (
    "head_to_head", "conference_record", "common_games_min4",
    "strength_of_victory", "strength_of_schedule",
)
WILDCARD_MULTI_STEPS = (
    "head_to_head_sweep", "conference_record", "common_games_min4",
    "strength_of_victory", "strength_of_schedule",
)

Group = tuple[int, ...]


@dataclass
class TiebreakLog:
    histogram: Counter[str] = field(default_factory=Counter)
    coin_tosses: int = 0


def min_rank(values: list[float], higher_is_better: bool = True) -> list[int]:
    """Competition ranking ('1, 1, 3'): tied values share the best rank and the next value keeps
    its actual position. This is rankdata(method='min'). Used by the combined-ranking steps
    (7-8), which are not wired in yet; kept tested so adding them later starts from a correct
    primitive."""
    key = [-v for v in values] if higher_is_better else list(values)
    return [1 + sum(1 for other in key if other < mine) for mine in key]


def _bits(k: int) -> np.ndarray:
    return (np.int64(1) << np.arange(k, dtype=np.int64)).astype(np.int64)


class Tiebreaker:
    def __init__(self, batch: Batch, log: TiebreakLog | None = None) -> None:
        self.b = batch
        self.s = batch.sched
        self.log = log or TiebreakLog()
        self.div_rank: np.ndarray | None = None  # (N, T), set once division orders are known

    # ------------------------------------------------------------------ primitive records
    def pair_record(self, i: int, j: int, sims: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Half-wins and games of club i against club j, per simulation."""
        m = sims.size
        hw = np.full(m, self.s.pair_hw_c[i, j], dtype=np.int64)
        g = np.full(m, self.s.pair_g_c[i, j], dtype=np.int64)
        for col, i_home in self.s.pair_rem.get((i, j), ()):
            oc = self.b.outcomes[sims, col]
            win = HOME if i_home else AWAY
            hw += 2 * (oc == win) + (oc == TIE)
            g += 1
        return hw, g

    def metric(self, step: str, group: Group, sims: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(num, den) arrays of shape (m, k). A row with den == 0 for any club means the step does
        not apply to that simulation."""
        G = list(group)
        m, k = sims.size, len(G)
        if step == "head_to_head":
            num = np.zeros((m, k), np.int64)
            den = np.zeros((m, k), np.int64)
            for a, i in enumerate(G):
                for j in G:
                    if i != j:
                        hw, g = self.pair_record(i, j, sims)
                        num[:, a] += hw
                        den[:, a] += 2 * g
            return num, den
        if step == "division_record":
            return self.b.hw_div[np.ix_(sims, G)], np.broadcast_to(2 * self.b.g_div[G], (m, k))
        if step == "conference_record":
            return self.b.hw_conf[np.ix_(sims, G)], np.broadcast_to(2 * self.b.g_conf[G], (m, k))
        if step in ("common_games", "common_games_min4"):
            hw_c, g_c, rem = self.s.common_games(group)
            order = sorted(group)
            num = np.zeros((m, k), np.int64)
            den = np.zeros((m, k), np.int64)
            for a, t in enumerate(G):
                pos = order.index(t)
                n = np.full(m, hw_c[pos], np.int64)
                for col, t_home in rem[pos]:
                    oc = self.b.outcomes[sims, col]
                    n += 2 * (oc == (HOME if t_home else AWAY)) + (oc == TIE)
                num[:, a] = n
                games = int(g_c[pos]) + len(rem[pos])
                if step == "common_games_min4" and games < 4:
                    games = 0  # fewer than four common games: the step is skipped, not scored
                den[:, a] = 2 * games
            return num, den
        if step == "strength_of_victory":
            num = self.b.sov_num[np.ix_(sims, G)].copy()
            den = self.b.sov_den[np.ix_(sims, G)].copy()
            zero = den == 0  # no wins: SOV is defined as .000
            num[zero] = 0
            den[zero] = 1
            return num, den
        if step == "strength_of_schedule":
            return self.b.sos_num[np.ix_(sims, G)], np.broadcast_to(self.b.sos_den[G], (m, k))
        raise ValueError(f"unknown step {step}")

    @staticmethod
    def best_mask(num: np.ndarray, den: np.ndarray) -> np.ndarray:
        """Clubs whose value equals the best value in their row, by exact cross-multiplication.
        Rows where the step does not apply keep every club."""
        m, k = num.shape
        rows = np.arange(m)
        best = np.zeros(m, dtype=np.int64)
        for a in range(1, k):
            bn, bd = num[rows, best], den[rows, best]
            better = num[:, a] * bd > bn * den[:, a]
            best = np.where(better, a, best)
        bn, bd = num[rows, best], den[rows, best]
        keep = num * bd[:, None] == bn[:, None] * den
        keep[(den == 0).any(axis=1)] = True
        return keep

    def keep_mask(self, step: str, group: Group, sims: np.ndarray) -> np.ndarray:
        if step == "head_to_head_sweep":
            return self._sweep(group, sims)
        num, den = self.metric(step, group, sims)
        return self.best_mask(num, den)

    def _sweep(self, group: Group, sims: np.ndarray) -> np.ndarray:
        """Multi-club wild card head-to-head: applies only if one club beat each of the others
        (it advances) or lost to each of the others (it is eliminated). A 2-1 record among three
        clubs separates nobody."""
        G = list(group)
        m, k = sims.size, len(G)
        swept = np.ones((m, k), bool)
        lost_all = np.ones((m, k), bool)
        for a, i in enumerate(G):
            for j in G:
                if i == j:
                    continue
                hw, g = self.pair_record(i, j, sims)
                played = g > 0
                swept[:, a] &= played & (hw == 2 * g)
                lost_all[:, a] &= played & (hw == 0)
        keep = np.ones((m, k), bool)
        has_sweeper = swept.any(axis=1)
        keep[has_sweeper] = swept[has_sweeper]
        loser_rows = ~has_sweeper & lost_all.any(axis=1)
        keep[loser_rows] = ~lost_all[loser_rows]
        return keep

    # ------------------------------------------------------------------ selection machinery
    def _run(self, group: Group, sims: np.ndarray, steps: tuple[str, ...], kind: str, ctx: str, restart) -> np.ndarray:
        k = len(group)
        G = np.array(group, dtype=np.int64)
        winner = np.full(sims.size, -1, dtype=np.int64)
        undecided = np.arange(sims.size)
        for step in steps:
            if undecided.size == 0:
                break
            keep = self.keep_mask(step, group, sims[undecided])
            cnt = keep.sum(axis=1)
            one = cnt == 1
            if one.any():
                winner[undecided[one]] = G[np.argmax(keep[one], axis=1)]
                self.log.histogram[f"{kind}:{step}"] += int(one.sum())
            part = (cnt > 1) & (cnt < k)
            if part.any():
                local = undecided[part]
                patterns = keep[part].astype(np.int64) @ _bits(k)
                for pat in np.unique(patterns):
                    sel = local[patterns == pat]
                    sub = tuple(int(G[a]) for a in range(k) if (int(pat) >> a) & 1)
                    winner[sel] = restart(sub, sims[sel], ctx)
            undecided = undecided[cnt == k]
        if undecided.size:
            winner[undecided] = self.coin(group, sims[undecided], ctx)
            self.log.histogram[f"{kind}:coin_toss"] += int(undecided.size)
        return winner

    def coin(self, group: Group, sims: np.ndarray, ctx: str) -> np.ndarray:
        """Deterministic given the simulation index, fair across simulations (modeling M3.5)."""
        names = sorted(self.s.teams[t] for t in group)
        joined = "-".join(names)
        out = np.empty(sims.size, dtype=np.int64)
        for r, sid in enumerate(self.b.sim_ids[sims]):
            h = hashlib.blake2b(f"{config.SEASON}|{int(sid)}|{ctx}|{joined}".encode(), digest_size=16).digest()
            pick = min(names, key=lambda t: hashlib.blake2b(h + t.encode(), digest_size=8).digest())
            out[r] = self.s.index[pick]
        self.log.coin_tosses += int(sims.size)
        return out

    def division_pick(self, group: Group, sims: np.ndarray, ctx: str) -> np.ndarray:
        if len(group) == 1:
            return np.full(sims.size, group[0], dtype=np.int64)
        return self._run(group, sims, DIVISION_STEPS, "division", ctx, self.division_pick)

    def wildcard_pick(self, group: Group, sims: np.ndarray, ctx: str) -> np.ndarray:
        """Select the single club that wins a wild-card style tie (also used to order division
        winners for seeds 1-4)."""
        if len(group) == 1:
            return np.full(sims.size, group[0], dtype=np.int64)
        divs = [int(self.s.division[t]) for t in group]
        if len(set(divs)) == len(group):
            return self._wildcard_distinct(group, sims, ctx)
        if self.div_rank is None:
            raise RuntimeError("division ranks are needed before wild-card ties")
        ranks = self.div_rank[np.ix_(sims, list(group))]
        if len(group) == 2:
            # Step 0: clubs from the same division use the division tiebreaker, i.e. their
            # division finish order.
            self.log.histogram["wildcard:division_tiebreaker"] += int(sims.size)
            G = np.array(group)
            return G[np.argmin(ranks, axis=1)]
        # Step 1: keep only the highest-ranked club from each division.
        k = len(group)
        keep = np.ones((sims.size, k), bool)
        for d in set(divs):
            members = [a for a in range(k) if divs[a] == d]
            if len(members) < 2:
                continue
            sub = ranks[:, members]
            best = np.argmin(sub, axis=1)
            for pos, a in enumerate(members):
                keep[:, a] = best == pos
        winner = np.full(sims.size, -1, dtype=np.int64)
        patterns = keep.astype(np.int64) @ _bits(k)
        for pat in np.unique(patterns):
            sel = np.nonzero(patterns == pat)[0]
            sub_group = tuple(group[a] for a in range(k) if (int(pat) >> a) & 1)
            if len(sub_group) == 1:
                winner[sel] = sub_group[0]
                self.log.histogram["wildcard:one_per_division"] += int(sel.size)
            else:
                winner[sel] = self._wildcard_distinct(sub_group, sims[sel], ctx)
        return winner

    def _wildcard_distinct(self, group: Group, sims: np.ndarray, ctx: str) -> np.ndarray:
        """Clubs from different divisions. Two clubs: two-club format from step 1. Three or more:
        multi-club format from step 2 (head-to-head sweep)."""
        if len(group) == 2:
            return self._run(group, sims, WILDCARD_TWO_STEPS, "wildcard", ctx, self._wildcard_distinct)
        return self._run(group, sims, WILDCARD_MULTI_STEPS, "wildcard", ctx, self._wildcard_distinct)

    def order_group(self, group: Group, sims: np.ndarray, pick, ctx: str) -> np.ndarray:
        """Full finish order of a tied group: pick a winner, then the rest revert to step 1."""
        k = len(group)
        out = np.empty((sims.size, k), dtype=np.int64)
        if k == 1:
            out[:, 0] = group[0]
            return out
        first = pick(group, sims, ctx)
        out[:, 0] = first
        for w in np.unique(first):
            sel = np.nonzero(first == w)[0]
            rest = tuple(t for t in group if t != int(w))
            out[sel, 1:] = self.order_group(rest, sims[sel], pick, ctx)
        return out
