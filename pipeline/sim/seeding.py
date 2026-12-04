"""Division finish order, division winners, wild cards and seeds 1-7 for one conference.

Seeds 1-4 are the division winners, ordered by record with WILD-CARD tiebreakers (modeling M3.4:
note the inversion). Seeds 5-7 are wild cards, selected one at a time; after each selection the
remaining clubs start the procedure again. A division winner always outranks a wild card,
whatever the records.

Most simulations have no tie at a given boundary; they are resolved by one vectorized comparison
and only the tied minority reaches the tiebreaker.
"""

from __future__ import annotations

import numpy as np

from .tiebreakers import Tiebreaker


def _lookup(team_list: list[int]) -> np.ndarray:
    """Array mapping a team index to its position in ``team_list`` (-1 if absent)."""
    lookup = np.full(int(max(team_list)) + 1, -1, dtype=np.int64)
    lookup[team_list] = np.arange(len(team_list))
    return lookup


def _safe(num: np.ndarray, den: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    zero = den == 0
    if zero.any():
        num = np.where(zero, 0, num)
        den = np.where(zero, 1, den)
    return num, den


def division_order(tb: Tiebreaker, d: int) -> np.ndarray:
    """(N, 4) team indices of division d in finish order."""
    b, s = tb.b, tb.s
    members = s.div_members[d]
    k = len(members)
    num, den = _safe(b.hw[:, members], np.broadcast_to(b.g[members], (b.n, k)))
    # how many division rivals have a strictly better record: equal records share a value
    better = np.zeros((b.n, k), dtype=np.int64)
    for a in range(k):
        for c in range(k):
            if a != c:
                better[:, a] += num[:, c] * den[:, a] > num[:, a] * den[:, c]
    codes = better @ (np.int64(k + 1) ** np.arange(k, dtype=np.int64))
    out = np.empty((b.n, k), dtype=np.int64)
    ctx = f"div:{s.division_names[d]}"
    for code in np.unique(codes):
        rows = np.nonzero(codes == code)[0]
        vec = better[rows[0]]
        for level in np.unique(vec):
            pos = [a for a in range(k) if vec[a] == level]
            group = tuple(members[a] for a in pos)
            if len(group) == 1:
                out[rows, level] = group[0]
            else:
                out[rows, level : level + len(group)] = tb.order_group(group, rows, tb.division_pick, ctx)
    return out


def set_division_ranks(tb: Tiebreaker, divisions: list[int]) -> dict[int, np.ndarray]:
    """Compute finish order for the given divisions and store ranks (1..4) on the tiebreaker."""
    b = tb.b
    if tb.div_rank is None:
        tb.div_rank = np.zeros((b.n, len(tb.s.teams)), dtype=np.int8)
    orders: dict[int, np.ndarray] = {}
    rows = np.arange(b.n)
    for d in divisions:
        order = division_order(tb, d)
        orders[d] = order
        for pos in range(order.shape[1]):
            tb.div_rank[rows, order[:, pos]] = pos + 1
    return orders


def select_sequence(tb: Tiebreaker, pool: np.ndarray, team_list: list[int], count: int, ctx: str) -> np.ndarray:
    """Pick ``count`` clubs one at a time from ``pool`` ((N, K) bool over ``team_list``): the best
    record each time, ties broken by the wild-card procedure. Returns (N, count) team indices."""
    b = tb.b
    K = len(team_list)
    T = np.array(team_list, dtype=np.int64)
    pool = pool.copy()
    num, den = _safe(b.hw[:, team_list], np.broadcast_to(b.g[team_list], (b.n, K)))
    pct = num / den
    bits = (np.int64(1) << np.arange(K, dtype=np.int64)).astype(np.int64)
    rows_all = np.arange(b.n)
    lookup = _lookup(team_list)
    out = np.full((b.n, count), -1, dtype=np.int64)
    for slot in range(count):
        masked = np.where(pool, pct, -1.0)
        best = np.argmax(masked, axis=1)
        bn, bd = num[rows_all, best], den[rows_all, best]
        top = pool & (num * bd[:, None] == bn[:, None] * den)
        cnt = top.sum(axis=1)
        chosen = np.full(b.n, -1, dtype=np.int64)
        single = cnt == 1
        chosen[single] = T[np.argmax(top[single], axis=1)]
        multi = np.nonzero(cnt > 1)[0]
        if multi.size:
            keys = top[multi].astype(np.int64) @ bits
            for key in np.unique(keys):
                sel = multi[keys == key]
                group = tuple(int(T[a]) for a in range(K) if (int(key) >> a) & 1)
                chosen[sel] = tb.wildcard_pick(group, sel, f"{ctx}{slot + 1}")
        if (chosen < 0).any():
            raise RuntimeError("selection left a simulation without a club")
        out[:, slot] = chosen
        pool[rows_all, lookup[chosen]] = False
    return out


def seed_conference(tb: Tiebreaker, conference: str, wild_cards: int = 3) -> np.ndarray:
    """(N, 4 + wild_cards) team indices in seed order. With wild_cards = 12 the order covers the
    whole conference (used for the 'in the hunt' order of the current standings)."""
    s = tb.s
    divisions = s.conf_divisions[conference]
    orders = set_division_ranks(tb, divisions)
    team_list = s.conf_teams[conference]
    winners = np.stack([orders[d][:, 0] for d in divisions], axis=1)
    K = len(team_list)
    lookup = _lookup(team_list)
    is_winner = np.zeros((tb.b.n, K), dtype=bool)
    for c in range(winners.shape[1]):
        is_winner[np.arange(tb.b.n), lookup[winners[:, c]]] = True
    top4 = select_sequence(tb, is_winner, team_list, len(divisions), f"{conference}:dw")
    wild = select_sequence(tb, ~is_winner, team_list, min(wild_cards, K - len(divisions)), f"{conference}:wc")
    return np.concatenate([top4, wild], axis=1)


def seeds_by_team(order: np.ndarray, team_list: list[int], playoff_slots: int = 7) -> np.ndarray:
    """(N, K) seed number per club of ``team_list`` (0 = out of the playoffs)."""
    n = order.shape[0]
    seeds = np.zeros((n, len(team_list)), dtype=np.int8)
    lookup = _lookup(team_list)
    rows = np.arange(n)
    for pos in range(min(playoff_slots, order.shape[1])):
        seeds[rows, lookup[order[:, pos]]] = pos + 1
    return seeds
