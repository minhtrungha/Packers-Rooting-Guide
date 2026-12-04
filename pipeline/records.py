"""Win-loss-tie records as exact integers (HANDOFF C9, modeling M0).

A tie is half a win and half a loss in every record comparison. Records are held as integer
half-wins (``hw = 2W + T``) and integer games (``g``). Two records are compared by
cross-multiplying, ``hw_a * g_b`` against ``hw_b * g_a``, never by dividing into floats: ties are
detected with an equality test, and that test must be exact and deterministic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_RECORD_RE = re.compile(r"^\s*(\d+)-(\d+)(?:-(\d+))?\s*$")


@dataclass(frozen=True, order=False)
class Record:
    wins: int = 0
    losses: int = 0
    ties: int = 0

    @property
    def games(self) -> int:
        return self.wins + self.losses + self.ties

    @property
    def half_wins(self) -> int:
        return 2 * self.wins + self.ties

    def display(self) -> str:
        """``W-L`` or ``W-L-T``; the tie part appears only when there is a tie."""
        if self.ties:
            return f"{self.wins}-{self.losses}-{self.ties}"
        return f"{self.wins}-{self.losses}"

    def pct(self) -> float:
        """For display only. Never use this for comparison."""
        return self.half_wins / (2 * self.games) if self.games else 0.0

    def add(self, outcome: str) -> Record:
        if outcome == "W":
            return Record(self.wins + 1, self.losses, self.ties)
        if outcome == "L":
            return Record(self.wins, self.losses + 1, self.ties)
        if outcome == "T":
            return Record(self.wins, self.losses, self.ties + 1)
        raise ValueError(f"unknown outcome {outcome!r}")

    def as_json(self) -> dict[str, object]:
        return {
            "wins": self.wins,
            "losses": self.losses,
            "ties": self.ties,
            "half_wins": self.half_wins,
            "games": self.games,
            "display": self.display(),
        }


def parse_record(text: str) -> Record:
    """Parse ``"7-4"`` or ``"7-3-1"``. A two-part split would misread every record with a tie."""
    m = _RECORD_RE.match(text)
    if not m:
        raise ValueError(f"not a record string: {text!r}")
    return Record(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def compare_fractions(hw_a: int, g_a: int, hw_b: int, g_b: int) -> int:
    """Return 1 if a's win percentage is higher, -1 if lower, 0 if exactly equal.

    Cross-multiplies in integers. A record with zero games is treated as .000.
    """
    if g_a == 0:
        hw_a, g_a = 0, 1
    if g_b == 0:
        hw_b, g_b = 0, 1
    left, right = hw_a * g_b, hw_b * g_a
    return (left > right) - (left < right)


def compare_records(a: Record, b: Record) -> int:
    return compare_fractions(a.half_wins, a.games, b.half_wins, b.games)
