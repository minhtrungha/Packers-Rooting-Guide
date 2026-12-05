"""Hand-built tiebreaker fixtures, one step each (modeling M6 #1-11 and #13).

Each fixture is a handful of completed games among real clubs. The tiebreaker is called on the
tied group directly, through the same vectorized code the simulation uses, with one row.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

from pipeline.records import Record, compare_records, parse_record
from pipeline.sim.tiebreakers import Tiebreaker, min_rank

from .conftest import big_batch_tiebreaker, tie, tiebreaker_for, win

ONE = np.array([0])


def pick_division(games, *teams: str) -> str:
    tb, ix = tiebreaker_for(games)
    w = tb.division_pick(tuple(ix[t] for t in teams), ONE, "test")
    return tb.s.teams[int(w[0])]


def pick_wildcard(games, *teams: str, ranks: dict[str, int] | None = None, distinct_only: bool = False) -> tuple[str, Tiebreaker]:
    tb, ix = tiebreaker_for(games)
    if ranks:
        tb.div_rank = np.zeros((1, len(tb.s.teams)), dtype=np.int8)
        for t, r in ranks.items():
            tb.div_rank[0, ix[t]] = r
    group = tuple(ix[t] for t in teams)
    w = tb._wildcard_distinct(group, ONE, "test") if distinct_only else tb.wildcard_pick(group, ONE, "test")
    return tb.s.teams[int(w[0])], tb


# 1 -------------------------------------------------------------------------------------------
def test_two_club_division_head_to_head_both_directions():
    assert pick_division([win("GB", "CHI")], "GB", "CHI") == "GB"
    assert pick_division([win("CHI", "GB")], "GB", "CHI") == "CHI"
    assert pick_division([win("CHI", "GB")], "CHI", "GB") == "CHI"  # argument order is irrelevant


# 2 -------------------------------------------------------------------------------------------
def test_split_head_to_head_falls_through_to_division_record():
    games = [win("GB", "CHI", 1), win("CHI", "GB", 2), win("GB", "DET", 3), win("MIN", "CHI", 4)]
    tb, ix = tiebreaker_for(games)
    w = tb.division_pick((ix["GB"], ix["CHI"]), ONE, "t")
    assert tb.s.teams[int(w[0])] == "GB"
    assert tb.log.histogram["division:division_record"] == 1
    assert tb.log.histogram["division:head_to_head"] == 0


# 3 -------------------------------------------------------------------------------------------
def test_three_club_division_one_club_sweeps():
    games = [win("GB", "CHI"), win("GB", "DET"), win("CHI", "DET")]
    assert pick_division(games, "CHI", "DET", "GB") == "GB"


# 4 -------------------------------------------------------------------------------------------
def test_three_club_division_bottom_club_out_restarts_two_club_step_one():
    # Among the three: GB 2-1, CHI 2-1, DET 1-3. Step 1 removes only DET.
    # Two-club step 1: GB beat CHI -> GB. A naive continuation to step 2 (division record, where CHI
    # is 4-1 and GB 2-2) would pick CHI.
    games = [
        win("GB", "CHI", 1), win("GB", "DET", 2), win("DET", "GB", 3),
        win("CHI", "DET", 4), win("CHI", "DET", 5), win("CHI", "MIN", 6), win("CHI", "MIN", 7), win("MIN", "GB", 8),
    ]
    assert pick_division(games, "GB", "CHI", "DET") == "GB"
    tb, ix = tiebreaker_for(games)
    div = tb.b.hw_div[0]
    assert div[ix["CHI"]] / tb.b.g_div[ix["CHI"]] > div[ix["GB"]] / tb.b.g_div[ix["GB"]], "fixture premise"
    tb.division_pick((ix["GB"], ix["CHI"], ix["DET"]), ONE, "t")
    assert tb.log.histogram["division:head_to_head"] == 1
    assert tb.log.histogram["division:division_record"] == 0


# 5 -------------------------------------------------------------------------------------------
def test_four_club_division_one_out_restarts_three_club_step_one():
    # Four-club head-to-head: GB, CHI and DET all .667, MIN .167 -> MIN out.
    # Three-club head-to-head among GB, CHI, DET: GB 2-0 -> GB.
    games = [
        win("GB", "CHI", 1), win("GB", "DET", 2), win("MIN", "GB", 3),
        win("CHI", "DET", 4), win("CHI", "MIN", 5),
        win("DET", "MIN", 6), win("DET", "MIN", 7), win("DET", "MIN", 8), win("DET", "MIN", 9),
    ]
    tb, ix = tiebreaker_for(games)
    w = tb.division_pick((ix["GB"], ix["CHI"], ix["DET"], ix["MIN"]), ONE, "t")
    assert tb.s.teams[int(w[0])] == "GB"
    assert tb.log.histogram["division:head_to_head"] == 1  # decided at step 1 of the restarted format


# 6 -------------------------------------------------------------------------------------------
def test_wildcard_reduces_to_one_club_per_division_before_head_to_head():
    # DET finished above CHI in the North. Reduced group: DET, SEA. SEA beat DET -> SEA.
    # Skipping the reduction, the three-club format reaches conference record, where CHI (1-0) wins.
    games = [win("CHI", "SEA", 1), win("SEA", "DET", 2)]
    correct, _ = pick_wildcard(games, "CHI", "DET", "SEA", ranks={"DET": 2, "CHI": 3, "SEA": 1})
    skipped, _ = pick_wildcard(games, "CHI", "DET", "SEA", distinct_only=True)
    assert correct == "SEA"
    assert skipped == "CHI"


# 7 -------------------------------------------------------------------------------------------
def test_wildcard_three_clubs_without_sweep_go_to_conference_record():
    # Head-to-head among the three: SEA 2-1, DAL 1-1, ATL 0-1. No club beat or lost to every other,
    # so the sweep step separates nobody; DAL's 5-1 conference record decides.
    games = [
        win("SEA", "DAL", 1), win("DAL", "SEA", 2), win("SEA", "ATL", 3),
        win("DAL", "NYG", 4), win("DAL", "PHI", 5), win("DAL", "WAS", 6), win("DAL", "NO", 7),
    ]
    winner, tb = pick_wildcard(games, "SEA", "DAL", "ATL")
    assert winner == "DAL"
    assert tb.log.histogram["wildcard:conference_record"] == 1
    assert tb.log.histogram["wildcard:head_to_head_sweep"] == 0


def test_wildcard_sweep_eliminates_a_club_that_lost_to_all():
    games = [win("SEA", "ATL", 1), win("DAL", "ATL", 2), win("SEA", "DAL", 3)]
    winner, _ = pick_wildcard(games, "SEA", "DAL", "ATL")
    assert winner == "SEA"  # SEA swept both


# 8 -------------------------------------------------------------------------------------------
def test_wildcard_common_games_need_four():
    # SEA and DAL have three common opponents: DAL won all three, SEA lost all three. With fewer
    # than four common games the step is skipped, and strength of victory picks SEA.
    games = [
        win("ATL", "SEA", 1), win("NO", "SEA", 2), win("TB", "SEA", 3),
        win("SEA", "ARI", 4), win("SEA", "LA", 5), win("SEA", "SF", 6),
        win("DAL", "ATL", 1), win("DAL", "NO", 2), win("DAL", "TB", 3),
        win("NYG", "DAL", 4), win("PHI", "DAL", 5), win("WAS", "DAL", 6),
        win("ARI", "KC", 7), win("ARI", "BUF", 8), win("LA", "KC", 9), win("LA", "BUF", 10),
        win("SF", "KC", 11), win("SF", "BUF", 12),
    ]
    winner, tb = pick_wildcard(games, "SEA", "DAL")
    assert winner == "SEA"
    assert tb.log.histogram["wildcard:strength_of_victory"] == 1
    assert tb.log.histogram["wildcard:common_games_min4"] == 0


# 9 -------------------------------------------------------------------------------------------
def test_wildcard_three_to_two_restarts_two_club_head_to_head():
    # Conference record removes ATL; SEA and DAL restart at two-club step 1, where DAL beat SEA.
    games = [
        win("DAL", "SEA", 1), win("SEA", "NYG", 2), win("SEA", "PHI", 3),
        win("DAL", "ARI", 4), win("LA", "DAL", 5),
        win("NO", "ATL", 6), win("TB", "ATL", 7),
    ]
    winner, tb = pick_wildcard(games, "SEA", "DAL", "ATL")
    assert winner == "DAL"
    assert tb.log.histogram["wildcard:head_to_head"] == 1


def test_wildcard_four_to_three_restarts_at_sweep_not_head_to_head_percentage():
    # Four clubs from four divisions. Conference record removes CHI. The other three restart at the
    # sweep step (nobody swept), tie again on conference record, have no four common games, and
    # strength of victory picks ATL. A restart at a head-to-head percentage step would pick SEA (2-1).
    games = [
        win("SEA", "DAL", 1), win("DAL", "SEA", 2), win("SEA", "ATL", 3),
        win("DAL", "NYG", 4),
        win("ATL", "NO", 5), win("ATL", "TB", 6),
        win("GB", "CHI", 7),
        win("NO", "KC", 8), win("NO", "BUF", 9), win("NO", "MIA", 10),
        win("TB", "KC", 11), win("TB", "BUF", 12), win("TB", "MIA", 13),
    ]
    winner, tb = pick_wildcard(games, "SEA", "DAL", "ATL", "CHI")
    assert winner == "ATL"
    assert tb.log.histogram["wildcard:strength_of_victory"] == 1
    assert tb.log.histogram["wildcard:head_to_head"] == 0


# 10 ------------------------------------------------------------------------------------------
def test_combined_ranking_shares_best_rank():
    assert min_rank([30.0, 30.0, 21.0]) == [1, 1, 3]
    assert min_rank([3.0, 1.0, 1.0], higher_is_better=False) == [3, 1, 1]


# 11 ------------------------------------------------------------------------------------------
def test_tie_game_arithmetic():
    r = parse_record("7-3-1")
    assert (r.wins, r.losses, r.ties, r.games, r.half_wins) == (7, 3, 1, 11, 15)
    assert compare_records(r, parse_record("8-3-0")) < 0  # .6818 vs .7273
    assert compare_records(r, parse_record("7-4-0")) > 0  # .6818 vs .6364
    assert compare_records(r, parse_record("8-4-0")) > 0  # .6818 vs .6667
    assert compare_records(parse_record("9-6-1"), parse_record("9-6-1")) == 0
    assert compare_records(parse_record("9-6-1"), parse_record("9-7-0")) > 0  # .5938 vs .5625
    assert compare_records(Record(), Record()) == 0


def test_tie_counts_half_in_division_conference_and_common_records():
    games = [tie("GB", "CHI", 1), win("GB", "SEA", 2), win("CHI", "SEA", 3), tie("GB", "KC", 4)]
    tb, ix = tiebreaker_for(games)
    b = tb.b
    gb, chi = ix["GB"], ix["CHI"]
    assert (b.hw[0, gb], b.g[gb]) == (2 + 1 + 1, 3)
    assert (b.hw_div[0, gb], b.g_div[gb]) == (1, 1)
    assert (b.hw_conf[0, gb], b.g_conf[gb]) == (1 + 2, 2)
    hw_c, g_c, _ = tb.s.common_games((min(gb, chi), max(gb, chi)))
    order = sorted((gb, chi))
    assert int(hw_c[order.index(gb)]) == 2 and int(g_c[order.index(gb)]) == 1  # SEA is the one common opponent
    assert tb.pair_record(gb, chi, ONE)[0][0] == 1


# 13 ------------------------------------------------------------------------------------------
def test_coin_toss_is_deterministic_and_fair():
    n = 100_000
    tb = big_batch_tiebreaker([], n)
    ix = tb.s.index
    group = (ix["GB"], ix["CHI"])
    sims = np.arange(n)
    first = tb.coin(group, sims, "ctx")
    again = tb.coin(group, sims, "ctx")
    assert np.array_equal(first, again)
    assert np.array_equal(tb.coin(tuple(reversed(group)), sims, "ctx"), first)
    share = float((first == ix["GB"]).mean())
    assert abs(share - 0.5) < 3 * (0.25 / n) ** 0.5
    assert tb.log.coin_tosses == 3 * n


def test_coin_toss_is_identical_in_a_fresh_process():
    code = (
        "import numpy as np;"
        "from tests.test_tiebreakers import _coin_sample;"
        "print(_coin_sample())"
    )
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, check=True,
                         env={"PYTHONHASHSEED": "12345", "PATH": ""})
    assert out.stdout.strip() == _coin_sample()


def _coin_sample() -> str:
    tb = big_batch_tiebreaker([], 64)
    ix = tb.s.index
    picks = tb.coin((ix["SEA"], ix["DAL"], ix["ATL"]), np.arange(64), "NFC:wc1")
    return ",".join(tb.s.teams[int(p)] for p in picks)
