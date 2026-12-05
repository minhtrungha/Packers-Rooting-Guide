"""Parsing games.csv: unplayed vs tie (HANDOFF C9), REG filter, kickoffs, flex weeks."""

from __future__ import annotations

import pytest

from pipeline.league import REQUIRED_COLUMNS, InputError, build_league, parse_game, read_rows
from pipeline.records import parse_record


def row(**kw: str) -> dict[str, str]:
    base = {c: "" for c in REQUIRED_COLUMNS}
    base.update(game_id="2026_13_GB_NO", season="2026", game_type="REG", week="13", gameday="2026-12-06",
                gametime="13:00", away_team="GB", home_team="NO", location="Home", div_game="0")
    base.update(kw)
    return base


def test_empty_result_is_unplayed_not_a_tie():
    g = parse_game(row())
    assert not g.completed
    assert g.result is None
    assert g.outcome_for("GB") is None


@pytest.mark.parametrize("blank", ["", "NA", "nan", "None", "  "])
def test_na_spellings_are_unplayed(blank):
    g = parse_game(row(result=blank, home_score=blank, away_score=blank))
    assert g.result is None and not g.completed


def test_result_zero_with_scores_is_a_tie():
    g = parse_game(row(result="0", home_score="27", away_score="27"))
    assert g.completed and g.result == 0
    assert g.outcome_for("GB") == "T" and g.outcome_for("NO") == "T"


def test_result_zero_without_scores_is_rejected():
    with pytest.raises(InputError):
        parse_game(row(result="0"))


def test_one_score_or_inconsistent_result_is_rejected():
    with pytest.raises(InputError):
        parse_game(row(home_score="20"))
    with pytest.raises(InputError):
        parse_game(row(result="3", home_score="20", away_score="20"))


def test_reading_unplayed_games_as_zero_zero_fails_the_build(fixture_rows):
    """The NA -> 0 coercion bug must not survive validation: it would mint ~90 ties."""
    header, rows = fixture_rows
    broken = []
    for r in rows:
        r = dict(r)
        if r["result"].strip() == "":
            r.update(result="0", home_score="0", away_score="0")
        broken.append(r)
    with pytest.raises(InputError, match="tie games"):
        build_league(broken, 2026)


def test_fixture_has_exactly_one_tie_and_three_part_records(fixture_league):
    ties = [g for g in fixture_league.completed if g.result == 0]
    assert [g.game_id for g in ties] == ["2026_05_NYG_WAS"]
    assert fixture_league.record("NYG") == parse_record("7-3-1")
    assert fixture_league.record("WAS").display() == "5-5-1"
    assert fixture_league.record("GB").display() == "6-5"


def test_postseason_rows_are_filtered_out(fixture_rows):
    header, rows = fixture_rows
    extra = dict(rows[0])
    extra.update(game_id="2026_19_GB_CHI", game_type="WC", week="19", away_team="GB", home_team="CHI",
                 result="", home_score="", away_score="", div_game="1")
    league = build_league(rows + [extra], 2026)
    assert all(g.game_type == "REG" for g in league.games)
    assert [g.game_id for g in league.postseason] == ["2026_19_GB_CHI"]
    assert league.phase() == "regular"


def test_missing_column_is_an_input_error():
    with pytest.raises(InputError, match="missing columns"):
        read_rows("game_id,season\n1,2026\n")


def test_kickoffs_are_converted_from_eastern_to_utc():
    assert parse_game(row(gameday="2026-12-06", gametime="13:00")).kickoff_utc() == "2026-12-06T18:00:00Z"
    assert parse_game(row(gameday="2026-09-13", gametime="13:00")).kickoff_utc() == "2026-09-13T17:00:00Z"


def test_week_is_derived_from_data_and_flex_week_is_tbd(fixture_league):
    assert fixture_league.phase() == "regular"
    assert fixture_league.current_week() == 13
    assert 18 in fixture_league.tbd_weeks
    assert 14 not in fixture_league.tbd_weeks


def test_phases():
    from pipeline.league import League, load_teams

    assert League(2026, load_teams(), []).phase() == "offseason"
