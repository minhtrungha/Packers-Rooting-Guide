"""Per-game random streams (modeling M1.4 with HANDOFF C2 applied).

Each game owns an independent Philox stream whose KEY is derived from the season's master seed
and the game id. The counter is never used to separate games: numpy's Philox counter advances by
one per four outputs, so ``counter=k`` streams for consecutive k overlap almost completely and
every game becomes the same game offset by four draws (HANDOFF C2).

The key is a hash of the game id rather than the rank of the id in the schedule. Both vary the
key; the hash also survives a game being renamed or rescheduled, which would shift every rank
after it. Column ``k`` is bit-identical on every run regardless of which other games remain, so
the headline moves only when a game's probability or the set of completed games changes.
"""

from __future__ import annotations

import hashlib

import numpy as np

from .. import config

HOME, AWAY, TIE = 0, 1, 2


def game_key(game_id: str, master_seed: int = config.MASTER_SEED) -> int:
    digest = hashlib.blake2b(f"{master_seed:016x}|{game_id}".encode(), digest_size=16).digest()
    return int.from_bytes(digest, "big")


def uniforms_for_game(game_id: str, n: int, master_seed: int = config.MASTER_SEED) -> np.ndarray:
    rng = np.random.Generator(np.random.Philox(key=game_key(game_id, master_seed)))
    return rng.random(n)


def outcome_matrix(
    game_ids: list[str],
    p_home: np.ndarray,
    p_tie: np.ndarray,
    n: int,
    master_seed: int = config.MASTER_SEED,
) -> np.ndarray:
    """(n, R) uint8 matrix of HOME/AWAY/TIE. Monotone in the probabilities:
    u < p_home -> HOME; p_home <= u < p_home + p_tie -> TIE; else AWAY."""
    out = np.empty((n, len(game_ids)), dtype=np.uint8)
    for c, gid in enumerate(game_ids):
        u = uniforms_for_game(gid, n, master_seed)
        col = np.full(n, AWAY, dtype=np.uint8)
        col[u < p_home[c] + p_tie[c]] = TIE
        col[u < p_home[c]] = HOME
        out[:, c] = col
    return out
