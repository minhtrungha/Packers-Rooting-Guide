"""Shared fixtures. The real-data fixture is the 2026 season as of Week 13 (one 27-27 tie, 92 games
left), committed so the suite never touches the network."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from pipeline.build.payload import RunInfo, build_payload
from pipeline.league import Game, League, build_league, load_teams, read_rows
from pipeline.sim.standings import build_batch, build_schedule, current_batch
from pipeline.sim.tiebreakers import Tiebreaker

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_CSV = FIXTURES / "games_2026_week13.csv"
FIXTURE_PRIOR = FIXTURES / "elo_prior_2026.json"
TEST_SIMS = 3000


def _counter():
    i = 0
    while True:
        i += 1
        yield i


_ids = _counter()


def game(home: str, away: str, home_score: int | None = None, away_score: int | None = None, week: int = 1,
         gid: str | None = None, spread: float | None = None, home_ml: int | None = None,
         away_ml: int | None = None, teams=None) -> Game:
    teams = teams or load_teams()
    return Game(
        game_id=gid or f"2026_{week:02d}_{away}_{home}_{next(_ids)}",
        season=2026, game_type="REG", week=week, gameday=f"2026-09-{10 + week % 18:02d}", gametime="13:00",
        home=home, away=away, home_score=home_score, away_score=away_score, overtime=False,
        neutral_site=False, espn_id=None, home_moneyline=home_ml, away_moneyline=away_ml,
        spread_line=spread, div_game=teams[home].division == teams[away].division,
    )


def win(winner: str, loser: str, week: int = 1, home: str | None = None) -> Game:
    """A completed game won by ``winner``. Home is the winner unless stated."""
    home = home or winner
    away = loser if home == winner else winner
    hs, as_ = (20, 10) if home == winner else (10, 20)
    return game(home, away, hs, as_, week=week, gid=f"g{next(_ids)}")


def tie(a: str, b: str, week: int = 1) -> Game:
    return game(a, b, 17, 17, week=week, gid=f"g{next(_ids)}")


def league_of(games: list[Game]) -> League:
    return League(season=2026, teams=load_teams(), games=list(games))


def tiebreaker_for(games: list[Game]) -> tuple[Tiebreaker, dict[str, int]]:
    b = current_batch(league_of(games))
    return Tiebreaker(b), b.sched.index


def big_batch_tiebreaker(games: list[Game], n: int) -> Tiebreaker:
    sched = build_schedule(league_of(games), include_remaining=False)
    return Tiebreaker(build_batch(sched, np.zeros((n, 0), dtype=np.uint8)))


@pytest.fixture(scope="session")
def fixture_rows():
    return read_rows(FIXTURE_CSV.read_text("utf-8"))


@pytest.fixture(scope="session")
def fixture_league(fixture_rows):
    return build_league(fixture_rows[1], 2026)


@pytest.fixture(scope="session")
def fixture_prior():
    return json.loads(FIXTURE_PRIOR.read_text("utf-8"))["ratings"]


def run_info() -> RunInfo:
    return RunInfo("ok", None, "2026-12-04T22:38:42Z", [{
        "id": "nflverse_games", "name": "nflverse games.csv", "url": "https://example.invalid/games.csv",
        "role": "schedule", "status": "ok", "fetched_at": "2026-12-04T22:38:42Z",
        "upstream_last_modified": None, "error": None,
    }])


@pytest.fixture(scope="session")
def built(fixture_league, fixture_prior):
    """(payload, sim) for the real Week 13 snapshot at a test-sized N."""
    return build_payload(fixture_league, fixture_prior, run_info(), n_sims=TEST_SIMS)
