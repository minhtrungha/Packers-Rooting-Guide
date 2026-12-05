"""Distributional invariants on the real Week 13 snapshot (modeling M6 #14-18, HANDOFF C8)."""

from __future__ import annotations

import numpy as np

from pipeline.analysis.outcomes import display_probability, seed_shares
from pipeline.build.payload import sanity_check
from pipeline.sim.standings import build_batch


def test_seed_shares_sum_to_one_and_nest(built):
    payload, sim = built
    focus = payload["focus"]
    shares = [s["probability_fraction"] for s in focus["seed_distribution"]]
    assert len(shares) == 8 and focus["seed_distribution"][-1]["seed"] is None
    assert abs(sum(shares) - 1.0) < 1e-5
    seeds = sim.base.seeds[:, sim.team_col("GB")]
    counts = [int((seeds == s).sum()) for s in range(8)]
    assert sum(counts) == sim.n  # exact over integer counts
    p_in = focus["playoffs"]["probability_fraction"]
    p_div = focus["division"]["probability_fraction"]
    p_bye = focus["bye"]["probability_fraction"]
    assert p_bye <= p_div <= p_in
    sanity_check(payload)


def test_each_seed_is_held_by_exactly_one_club_per_simulation(built):
    _, sim = built
    seeds = sim.base.seeds  # (N, 16)
    for s in range(1, 8):
        assert np.all((seeds == s).sum(axis=1) == 1)
    assert np.all((seeds > 0).sum(axis=1) == 7)
    assert np.all(((seeds >= 1) & (seeds <= 4)).sum(axis=1) == 4)
    # one division winner per division
    div = sim.sched.division[sim.conf_teams]
    for d in set(div.tolist()):
        cols = np.nonzero(div == d)[0]
        assert np.all(((seeds[:, cols] >= 1) & (seeds[:, cols] <= 4)).sum(axis=1) == 1)


def test_every_team_plays_seventeen_games_in_every_simulation(built):
    _, sim = built
    b = build_batch(sim.sched, sim.outcomes)
    assert np.all(b.g == 17)
    assert np.all(b.hw <= 34) and np.all(b.hw >= 0)
    # half-wins across the league: 2 per game, completed and simulated alike
    assert np.all(b.hw.sum(axis=1) == 2 * 272)


def test_seed_shares_helper_is_exact():
    seeds = np.array([1, 1, 2, 0, 0, 0, 7, 3, 0, 5], dtype=np.int8)
    shares = seed_shares(seeds)
    assert sum(s["probability_fraction"] for s in shares) == 1.0
    assert shares[-1] == {"seed": None, "probability_fraction": 0.4}


def test_display_never_prints_zero_or_hundred_from_simulation():
    for p in [0.0, 1e-9, 0.0004, 0.001, 0.004, 0.005, 0.5, 0.995, 0.996, 0.999, 0.9999, 1.0]:
        text = display_probability(p)
        assert text not in ("0%", "100%"), (p, text)
    assert display_probability(0.0) == "<0.1%"
    assert display_probability(1.0) == ">99.9%"
    assert display_probability(0.004) == "<1%"
    assert display_probability(0.996) == ">99%"
    assert display_probability(0.2) == "20%"
    assert display_probability(1.0, "clinched") == "Clinched"
    assert display_probability(0.0, "eliminated") == "Eliminated"


def test_payload_never_shows_zero_or_hundred(built):
    payload, _ = built

    def walk(x):
        if isinstance(x, dict):
            if "display" in x and "status" in x:
                assert x["display"] not in ("0%", "100%")
                if x["status"] == "estimate":
                    assert x["display"] not in ("Clinched", "Eliminated")
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(payload)
