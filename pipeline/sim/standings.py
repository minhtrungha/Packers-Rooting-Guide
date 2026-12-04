"""Static schedule structure and vectorized per-simulation statistics.

Every record-like quantity is a rational ``(num, den)`` of integers compared by
cross-multiplication. Records are ``(half_wins, games)``. Completed games are folded into
constants once; only the remaining games vary across simulations (modeling M1.3).

The same code serves two uses: a batch of N simulated season endings (remaining games filled in
from the outcome matrix) and the current standings (N = 1, no remaining games).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..league import Game, League
from .rng import AWAY, HOME, TIE


@dataclass
class Schedule:
    teams: list[str]
    index: dict[str, int]
    conference: np.ndarray  # (T,) 0 = AFC, 1 = NFC
    division: np.ndarray  # (T,) division id
    division_names: list[str]
    conf_teams: dict[str, list[int]]  # "NFC" -> team indices
    conf_divisions: dict[str, list[int]]  # "NFC" -> division ids
    div_members: list[list[int]]
    # remaining games, one column each in the outcome matrix
    rem_ids: list[str]
    rem_home: np.ndarray
    rem_away: np.ndarray
    rem_div: np.ndarray
    rem_conf: np.ndarray
    # constants from completed games
    hw_c: np.ndarray
    g_c: np.ndarray
    hwdiv_c: np.ndarray
    gdiv_c: np.ndarray
    hwconf_c: np.ndarray
    gconf_c: np.ndarray
    g_final: np.ndarray  # games each team will have played when every scheduled game is done
    gdiv_final: np.ndarray
    gconf_final: np.ndarray
    pair_hw_c: np.ndarray  # (T, T) half-wins of i against j in completed games
    pair_g_c: np.ndarray  # (T, T) completed games between i and j
    win_weight_c: np.ndarray  # (T, T) 2 per completed win of i over j, 1 per tie (for SOV)
    schedule_count: np.ndarray  # (T, T) all scheduled games between i and j (for SOS)
    pair_rem: dict[tuple[int, int], list[tuple[int, bool]]]  # (i, j) -> [(col, i_is_home)]
    opponents: list[frozenset[int]]
    _common_cache: dict[tuple[int, ...], tuple[np.ndarray, np.ndarray, list[list[tuple[int, bool]]]]] = field(
        default_factory=dict
    )

    @property
    def n_remaining(self) -> int:
        return len(self.rem_ids)

    def common_games(self, group: tuple[int, ...]) -> tuple[np.ndarray, np.ndarray, list[list[tuple[int, bool]]]]:
        """Each club's completed record against the group's common opponents, plus the remaining
        columns against them. Common opponents are fixed by the schedule, so this is cached."""
        key = tuple(sorted(group))
        hit = self._common_cache.get(key)
        if hit is not None:
            return hit
        common = frozenset.intersection(*(self.opponents[t] for t in key))
        hw = np.zeros(len(key), dtype=np.int64)
        g = np.zeros(len(key), dtype=np.int64)
        rem: list[list[tuple[int, bool]]] = []
        for a, t in enumerate(key):
            cols: list[tuple[int, bool]] = []
            for o in common:
                hw[a] += self.pair_hw_c[t, o]
                g[a] += self.pair_g_c[t, o]
                cols.extend(self.pair_rem.get((t, o), []))
            rem.append(cols)
        self._common_cache[key] = (hw, g, rem)
        return hw, g, rem


def build_schedule(league: League, include_remaining: bool = True) -> Schedule:
    teams = sorted(league.teams)
    index = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    div_names = sorted({league.teams[t].division for t in teams})
    div_id = {d: i for i, d in enumerate(div_names)}
    conference = np.array([1 if league.teams[t].conference == "NFC" else 0 for t in teams], dtype=np.int8)
    division = np.array([div_id[league.teams[t].division] for t in teams], dtype=np.int8)
    div_members = [[i for i in range(T) if division[i] == d] for d in range(len(div_names))]
    conf_teams = {c: [i for i in range(T) if conference[i] == (1 if c == "NFC" else 0)] for c in ("AFC", "NFC")}
    conf_divs = {c: sorted({int(division[i]) for i in conf_teams[c]}) for c in ("AFC", "NFC")}

    completed = [g for g in league.games if g.completed]
    remaining = [g for g in league.games if not g.completed] if include_remaining else []

    hw_c = np.zeros(T, np.int64)
    g_c = np.zeros(T, np.int64)
    hwdiv_c = np.zeros(T, np.int64)
    gdiv_c = np.zeros(T, np.int64)
    hwconf_c = np.zeros(T, np.int64)
    gconf_c = np.zeros(T, np.int64)
    pair_hw = np.zeros((T, T), np.int64)
    pair_g = np.zeros((T, T), np.int64)
    win_w = np.zeros((T, T), np.int64)
    sched = np.zeros((T, T), np.int64)
    opponents: list[set[int]] = [set() for _ in range(T)]

    for g in completed:
        h, a = index[g.home], index[g.away]
        r = g.result
        assert r is not None
        hw_h = 2 if r > 0 else (1 if r == 0 else 0)
        hw_a = 2 - hw_h
        same_div = division[h] == division[a]
        same_conf = conference[h] == conference[a]
        for t, o, w in ((h, a, hw_h), (a, h, hw_a)):
            hw_c[t] += w
            g_c[t] += 1
            if same_div:
                hwdiv_c[t] += w
                gdiv_c[t] += 1
            if same_conf:
                hwconf_c[t] += w
                gconf_c[t] += 1
            pair_hw[t, o] += w
            pair_g[t, o] += 1
            win_w[t, o] += w
            sched[t, o] += 1
            opponents[t].add(o)

    rem_home = np.array([index[g.home] for g in remaining], dtype=np.int64)
    rem_away = np.array([index[g.away] for g in remaining], dtype=np.int64)
    rem_div = np.array([division[index[g.home]] == division[index[g.away]] for g in remaining], dtype=bool)
    rem_conf = np.array([conference[index[g.home]] == conference[index[g.away]] for g in remaining], dtype=bool)
    pair_rem: dict[tuple[int, int], list[tuple[int, bool]]] = {}
    g_final = g_c.copy()
    gdiv_final = gdiv_c.copy()
    gconf_final = gconf_c.copy()
    for c, g in enumerate(remaining):
        h, a = index[g.home], index[g.away]
        pair_rem.setdefault((h, a), []).append((c, True))
        pair_rem.setdefault((a, h), []).append((c, False))
        sched[h, a] += 1
        sched[a, h] += 1
        opponents[h].add(a)
        opponents[a].add(h)
        for t in (h, a):
            g_final[t] += 1
            if rem_div[c]:
                gdiv_final[t] += 1
            if rem_conf[c]:
                gconf_final[t] += 1

    return Schedule(
        teams=teams, index=index, conference=conference, division=division, division_names=div_names,
        conf_teams=conf_teams, conf_divisions=conf_divs, div_members=div_members,
        rem_ids=[g.game_id for g in remaining], rem_home=rem_home, rem_away=rem_away,
        rem_div=rem_div, rem_conf=rem_conf, hw_c=hw_c, g_c=g_c, hwdiv_c=hwdiv_c, gdiv_c=gdiv_c,
        hwconf_c=hwconf_c, gconf_c=gconf_c, g_final=g_final, gdiv_final=gdiv_final,
        gconf_final=gconf_final, pair_hw_c=pair_hw, pair_g_c=pair_g, win_weight_c=win_w,
        schedule_count=sched, pair_rem=pair_rem, opponents=[frozenset(o) for o in opponents],
    )


@dataclass
class Batch:
    """Per-simulation statistics for N season endings. ``sim_ids`` are the global simulation
    indices, used to seed coin tosses so that a sim keeps its coin across forced passes."""

    sched: Schedule
    outcomes: np.ndarray  # (N, R) uint8
    sim_ids: np.ndarray  # (N,)
    hw: np.ndarray  # (N, T) half-wins
    hw_div: np.ndarray
    hw_conf: np.ndarray
    sov_num: np.ndarray
    sov_den: np.ndarray
    sos_num: np.ndarray
    sos_den: np.ndarray  # (T,)

    @property
    def n(self) -> int:
        return int(self.hw.shape[0])

    @property
    def g(self) -> np.ndarray:
        return self.sched.g_final

    @property
    def g_div(self) -> np.ndarray:
        return self.sched.gdiv_final

    @property
    def g_conf(self) -> np.ndarray:
        return self.sched.gconf_final


def _one_hot(cols: np.ndarray, T: int) -> np.ndarray:
    m = np.zeros((cols.size, T), dtype=np.float64)
    m[np.arange(cols.size), cols] = 1.0
    return m


def build_batch(sched: Schedule, outcomes: np.ndarray, sim_ids: np.ndarray | None = None) -> Batch:
    T = len(sched.teams)
    N = outcomes.shape[0]
    if sim_ids is None:
        sim_ids = np.arange(N, dtype=np.int64)
    base = np.broadcast_to
    hw = base(sched.hw_c, (N, T)).astype(np.int64)
    hw_div = base(sched.hwdiv_c, (N, T)).astype(np.int64)
    hw_conf = base(sched.hwconf_c, (N, T)).astype(np.int64)
    R = sched.n_remaining
    if R:
        o = outcomes
        tie = (o == TIE).astype(np.float64)
        ph = 2.0 * (o == HOME) + tie  # half-wins earned by the home team, per column
        pa = 2.0 * (o == AWAY) + tie
        mh = _one_hot(sched.rem_home, T)
        ma = _one_hot(sched.rem_away, T)
        # float64 matmuls of small integers are exact; round to be explicit.
        hw = hw + np.rint(ph @ mh + pa @ ma).astype(np.int64)
        dv = sched.rem_div.astype(np.float64)
        cf = sched.rem_conf.astype(np.float64)
        hw_div = hw_div + np.rint((ph * dv) @ mh + (pa * dv) @ ma).astype(np.int64)
        hw_conf = hw_conf + np.rint((ph * cf) @ mh + (pa * cf) @ ma).astype(np.int64)
    hwf = hw.astype(np.float64)
    g2 = 2.0 * sched.g_final.astype(np.float64)
    # Strength of victory: opponents' records over games won, ties at half weight (our documented
    # interpretation; the rule text says only "combined record of opponents defeated").
    w = sched.win_weight_c.astype(np.float64)
    sov_num = hwf @ w.T
    sov_den = np.broadcast_to(w @ g2, (N, T)).copy()
    if R:
        hw_away_opp = hwf[:, sched.rem_away]
        hw_home_opp = hwf[:, sched.rem_home]
        sov_num = sov_num + (ph * hw_away_opp) @ mh + (pa * hw_home_opp) @ ma
        sov_den = sov_den + (ph * g2[sched.rem_away]) @ mh + (pa * g2[sched.rem_home]) @ ma
    # Strength of schedule: opponents' records over every scheduled game.
    s = sched.schedule_count.astype(np.float64)
    sos_num = hwf @ s.T
    sos_den = s @ g2
    return Batch(
        sched=sched, outcomes=outcomes, sim_ids=np.asarray(sim_ids, dtype=np.int64), hw=hw,
        hw_div=hw_div, hw_conf=hw_conf,
        sov_num=np.rint(sov_num).astype(np.int64), sov_den=np.rint(sov_den).astype(np.int64),
        sos_num=np.rint(sos_num).astype(np.int64), sos_den=np.rint(sos_den).astype(np.int64),
    )


def current_batch(league: League) -> Batch:
    """Standings as of now: completed games only, one 'simulation'."""
    sched = build_schedule(league, include_remaining=False)
    return build_batch(sched, np.zeros((1, 0), dtype=np.uint8))


def team_games(league: League, team: str) -> list[Game]:
    return [g for g in league.games if team in (g.home, g.away)]
