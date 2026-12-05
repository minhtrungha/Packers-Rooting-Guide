"""Parse nflverse ``games.csv`` into a validated league for one season.

Traps this module exists to avoid (HANDOFF C9, C11, audit §5):

* An unplayed game has an EMPTY ``result``; a tie has ``result == 0``. They are never conflated:
  a game is completed only when both scores are present.
* ``game_type`` is filtered to ``REG``; postseason rows land in the same file in January.
* ``gametime`` is US Eastern local time. Kickoffs are emitted in UTC; the client localizes.
* nflverse ships placeholder kickoffs for flex weeks (every Week 18 game at 13:00 on one day).
  A week whose games all share one date and time is marked ``kickoff_tbd``.
* Columns are looked up by header name, never by position.
"""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import resources
from zoneinfo import ZoneInfo

from . import config
from .records import Record

EASTERN = ZoneInfo("America/New_York")

REQUIRED_COLUMNS = (
    "game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score",
    "home_team", "home_score", "location", "result", "overtime", "espn", "away_moneyline",
    "home_moneyline", "spread_line", "div_game",
)
POSTSEASON_TYPES = ("WC", "DIV", "CON", "SB")


class InputError(ValueError):
    """The input data failed validation. Treated like an unreachable source: keep last good."""


@dataclass(frozen=True)
class Team:
    abbr: str
    short: str
    city: str
    nickname: str
    conference: str
    division: str
    primary: str
    secondary: str

    @property
    def name(self) -> str:
        return f"{self.city} {self.nickname}"


@dataclass(frozen=True)
class Game:
    game_id: str
    season: int
    game_type: str
    week: int
    gameday: str
    gametime: str
    home: str
    away: str
    home_score: int | None
    away_score: int | None
    overtime: bool
    neutral_site: bool
    espn_id: str | None
    home_moneyline: int | None
    away_moneyline: int | None
    spread_line: float | None
    div_game: bool

    @property
    def completed(self) -> bool:
        return self.home_score is not None and self.away_score is not None

    @property
    def result(self) -> int | None:
        """Home margin. None means UNPLAYED, 0 means a TIE. Never coerce None to 0."""
        if not self.completed:
            return None
        assert self.home_score is not None and self.away_score is not None
        return self.home_score - self.away_score

    def outcome_for(self, team: str) -> str | None:
        r = self.result
        if r is None:
            return None
        if r == 0:
            return "T"
        home_won = r > 0
        if team == self.home:
            return "W" if home_won else "L"
        if team == self.away:
            return "L" if home_won else "W"
        raise ValueError(f"{team} is not in {self.game_id}")

    def opponent(self, team: str) -> str:
        if team == self.home:
            return self.away
        if team == self.away:
            return self.home
        raise ValueError(f"{team} is not in {self.game_id}")

    def kickoff_utc(self) -> str | None:
        if not self.gameday or not self.gametime:
            return None
        local = datetime.strptime(f"{self.gameday} {self.gametime}", "%Y-%m-%d %H:%M")
        utc = local.replace(tzinfo=EASTERN).astimezone(UTC)
        return utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    def sort_key(self) -> tuple[str, str, str]:
        return (self.gameday or "9999", self.gametime or "99:99", self.game_id)


@dataclass
class League:
    season: int
    teams: dict[str, Team]
    games: list[Game]  # regular season only, sorted chronologically
    postseason: list[Game] = field(default_factory=list)
    tbd_weeks: frozenset[int] = frozenset()

    @property
    def completed(self) -> list[Game]:
        return [g for g in self.games if g.completed]

    @property
    def remaining(self) -> list[Game]:
        return [g for g in self.games if not g.completed]

    def phase(self) -> str:
        if not self.games:
            return "offseason"
        if len(self.completed) < config.MIN_COMPLETED_FOR_MODEL:
            return "preseason"
        if self.remaining:
            return "regular"
        sb = [g for g in self.postseason if g.game_type == "SB"]
        if sb and all(g.completed for g in sb):
            return "offseason"
        return "postseason"

    def current_week(self) -> int | None:
        if self.phase() != "regular":
            return None
        return min(g.week for g in self.remaining)

    def kickoff_tbd(self, game: Game) -> bool:
        return game.week in self.tbd_weeks or not game.gametime

    def record(self, team: str, games: list[Game] | None = None) -> Record:
        rec = Record()
        for g in self.completed if games is None else games:
            if team in (g.home, g.away) and g.completed:
                rec = rec.add(g.outcome_for(team) or "")
        return rec

    def last_completed(self) -> Game | None:
        done = self.completed
        return done[-1] if done else None


# --- reference table -------------------------------------------------------------------------------

def load_teams() -> dict[str, Team]:
    raw = json.loads(resources.files("pipeline.reference").joinpath("teams.json").read_text("utf-8"))
    teams = {t["abbr"]: Team(**t) for t in raw["teams"]}
    if len(teams) != 32:
        raise RuntimeError(f"reference table has {len(teams)} teams, expected 32")
    return dict(sorted(teams.items()))


# --- parsing ----------------------------------------------------------------------------------------

def _blank(value: str | None) -> bool:
    return value is None or value.strip() in ("", "NA", "NaN", "nan", "None")


def _int_or_none(value: str | None, column: str, game_id: str) -> int | None:
    if _blank(value):
        return None
    assert value is not None
    try:
        f = float(value)
    except ValueError as exc:
        raise InputError(f"{game_id}: {column}={value!r} is not a number") from exc
    if f != int(f):
        raise InputError(f"{game_id}: {column}={value!r} is not an integer")
    return int(f)


def _float_or_none(value: str | None, column: str, game_id: str) -> float | None:
    if _blank(value):
        return None
    assert value is not None
    try:
        return float(value)
    except ValueError as exc:
        raise InputError(f"{game_id}: {column}={value!r} is not a number") from exc


def read_rows(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(csv_text))
    header = list(reader.fieldnames or [])
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise InputError(f"games.csv is missing columns: {', '.join(missing)}")
    return header, list(reader)


def parse_game(row: dict[str, str]) -> Game:
    gid = row["game_id"]
    home_score = _int_or_none(row["home_score"], "home_score", gid)
    away_score = _int_or_none(row["away_score"], "away_score", gid)
    result = _int_or_none(row["result"], "result", gid)
    if (home_score is None) != (away_score is None):
        raise InputError(f"{gid}: only one score is present")
    if home_score is None:
        if result is not None:
            # A result without scores: refuse rather than guess which it is.
            raise InputError(f"{gid}: result={result} but no scores")
    else:
        assert away_score is not None
        if result is not None and result != home_score - away_score:
            raise InputError(f"{gid}: result {result} != {home_score}-{away_score}")
    alias = config.FRANCHISE_ALIASES
    return Game(
        game_id=gid,
        season=int(row["season"]),
        game_type=row["game_type"].strip(),
        week=int(row["week"]),
        gameday=row["gameday"].strip() if not _blank(row["gameday"]) else "",
        gametime=row["gametime"].strip() if not _blank(row["gametime"]) else "",
        home=alias.get(row["home_team"], row["home_team"]),
        away=alias.get(row["away_team"], row["away_team"]),
        home_score=home_score,
        away_score=away_score,
        overtime=(row.get("overtime") or "").strip() == "1",
        neutral_site=(row.get("location") or "").strip() == "Neutral",
        espn_id=None if _blank(row.get("espn")) else row["espn"].strip(),
        home_moneyline=_int_or_none(row["home_moneyline"], "home_moneyline", gid),
        away_moneyline=_int_or_none(row["away_moneyline"], "away_moneyline", gid),
        spread_line=_float_or_none(row["spread_line"], "spread_line", gid),
        div_game=(row.get("div_game") or "").strip() == "1",
    )


def season_rows(rows: list[dict[str, str]], season: int) -> list[dict[str, str]]:
    return [r for r in rows if r.get("season", "").strip() == str(season)]


def build_league(rows: list[dict[str, str]], season: int, teams: dict[str, Team] | None = None) -> League:
    """Build and validate one season. Raises InputError on anything implausible."""
    teams = teams or load_teams()
    games: list[Game] = []
    post: list[Game] = []
    for row in season_rows(rows, season):
        g = parse_game(row)
        if g.game_type == "REG":
            games.append(g)
        elif g.game_type in POSTSEASON_TYPES:
            post.append(g)
    games.sort(key=Game.sort_key)
    post.sort(key=Game.sort_key)
    league = League(season=season, teams=teams, games=games, postseason=post)
    if games:
        validate_league(league)
        league.tbd_weeks = _tbd_weeks(games)
    return league


def _tbd_weeks(games: list[Game]) -> frozenset[int]:
    """A week where every unplayed game shares one date and kickoff is a placeholder (flex)."""
    by_week: dict[int, set[tuple[str, str]]] = {}
    counts: Counter[int] = Counter()
    for g in games:
        if g.completed:
            continue
        by_week.setdefault(g.week, set()).add((g.gameday, g.gametime))
        counts[g.week] += 1
    return frozenset(w for w, slots in by_week.items() if counts[w] > 1 and len(slots) == 1)


def validate_league(league: League) -> None:
    teams = league.teams
    seen: Counter[str] = Counter()
    ids: set[str] = set()
    for g in league.games:
        if g.game_id in ids:
            raise InputError(f"duplicate game_id {g.game_id}")
        ids.add(g.game_id)
        for t in (g.home, g.away):
            if t not in teams:
                raise InputError(f"{g.game_id}: unknown team {t!r}")
            seen[t] += 1
        same_div = teams[g.home].division == teams[g.away].division
        if g.div_game != same_div:
            raise InputError(f"{g.game_id}: div_game={g.div_game} disagrees with the team table")
    if set(seen) != set(teams):
        raise InputError(f"season {league.season} schedule covers {len(seen)} teams, expected 32")
    counts = set(seen.values())
    if len(counts) != 1:
        raise InputError(f"teams play different numbers of games: {sorted(counts)}")
    ties = sum(1 for g in league.games if g.result == 0)
    if ties > config.MAX_PLAUSIBLE_TIES:
        raise InputError(
            f"{ties} tie games in one season is implausible; unplayed games are probably being "
            "read as 0-0 ties"
        )


def historical_games(rows: list[dict[str, str]], first: int, last: int) -> list[Game]:
    """Completed games (regular season and playoffs) from seasons first..last, chronological."""
    out: list[Game] = []
    for row in rows:
        try:
            season = int(row["season"])
        except (KeyError, ValueError):
            continue
        if first <= season <= last:
            g = parse_game(row)
            if g.completed and g.game_type in ("REG",) + POSTSEASON_TYPES:
                out.append(g)
    out.sort(key=lambda g: (g.season, *g.sort_key()))
    return out
