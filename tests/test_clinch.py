"""Deterministic clinch / elimination proofs (HANDOFF C8)."""

from __future__ import annotations

import numpy as np

from pipeline.analysis.clinch import prove
from pipeline.build.payload import _status_for
from pipeline.sim.standings import build_schedule

from .conftest import league_of, win


def test_proofs_on_the_real_snapshot_agree_with_the_simulation(built, fixture_league):
    payload, sim = built
    proofs = prove(sim.sched)
    for row in payload["nfc_picture"]:
        p = proofs[row["abbr"]]
        col = sim.base.seeds[:, sim.team_col(row["abbr"])]
        if p.playoffs == "clinched":
            assert np.all(col > 0)
        if p.playoffs == "eliminated":
            assert np.all(col == 0)
        if p.division == "eliminated":
            assert not np.any((col >= 1) & (col <= 4))
        assert row["playoffs"]["status"] == {"clinched": "clinched", "eliminated": "eliminated"}.get(p.playoffs, "estimate")
    # Week 13: ARI (3-9) cannot catch the NFC West leader any more.
    assert proofs["ARI"].division == "eliminated"
    assert proofs["GB"].playoffs == "undetermined"


def test_division_clinch_and_elimination_from_bounds():
    # Two-game season fragment: GB 2-0 with nothing left can't be caught by division rivals at 0-x.
    games = [win("GB", "CHI", 1), win("GB", "DET", 2), win("MIN", "CHI", 1), win("MIN", "DET", 2)]
    others = []
    teams = league_of([]).teams
    played = {"GB", "CHI", "DET", "MIN"}
    rest = [t for t in teams if t not in played]
    for i in range(0, len(rest), 2):
        others += [win(rest[i], rest[i + 1], 1), win(rest[i + 1], rest[i], 2)]
    proofs = prove(build_schedule(league_of(games + others)))
    assert proofs["CHI"].division == "eliminated"
    assert proofs["DET"].division == "eliminated"
    assert proofs["GB"].division == "undetermined"  # MIN is level at 2-0: a tiebreaker decides
    # Only MIN can finish level with GB, so GB is at worst a wild card: a playoff clinch.
    assert proofs["GB"].playoffs == "clinched"
    assert proofs["MIN"].playoffs == "clinched"
    # Nothing is left to play and CHI (0-2) is strictly behind at least three possible wild cards.
    assert proofs["CHI"].playoffs == "eliminated"


def test_proof_contradicting_the_simulation_is_a_bug():
    assert _status_for(1.0, "clinched") == "clinched"
    assert _status_for(0.4, "undetermined") == "estimate"
    try:
        _status_for(0.99, "clinched")
    except AssertionError:
        pass
    else:
        raise AssertionError("a clinch proof with P < 1 must fail loudly")
