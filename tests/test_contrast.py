"""Team chips pick readable text at build time (HANDOFF C11, frontend §6.4)."""

from __future__ import annotations

import pytest

from pipeline.build.contrast import chip_text, ratio
from pipeline.league import load_teams


@pytest.mark.parametrize("abbr", ["CAR", "NO", "MIA", "GB", "LA", "PIT", "JAX"])
def test_named_chips_are_readable(abbr):
    team = load_teams()[abbr]
    mode, text = chip_text(team.primary)
    if mode == "fill":
        assert ratio(text, team.primary) >= 4.5
    else:
        assert ratio(text, "#0B1A14") >= 4.5  # outline chips sit on the page colour


def test_white_on_the_problem_colours_would_fail():
    # Why the chip colour is computed rather than hardcoded.
    for hex_color in ("#0085CA", "#D3BC8D", "#008E97"):
        assert ratio("#FFFFFF", hex_color) < 4.5


def test_every_team_has_a_readable_chip():
    for team in load_teams().values():
        mode, text = chip_text(team.primary)
        bg = team.primary if mode == "fill" else "#0B1A14"
        assert ratio(text, bg) >= 4.5, team.abbr


def test_reference_table_is_complete():
    teams = load_teams()
    assert len(teams) == 32
    assert sum(t.conference == "NFC" for t in teams.values()) == 16
    assert len({t.division for t in teams.values()}) == 8
    assert teams["LA"].short == "LAR"
