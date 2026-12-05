"""Every tunable constant in one place.

SEASON is the single switch for a season rollover: changing it changes the input filter, the
cache file names and the RNG master seed together, in one deliberate commit.
"""

from __future__ import annotations

import hashlib

SEASON = 2026
FOCUS_TEAM = "GB"

# --- data source ---------------------------------------------------------------------------------
NFLVERSE_GAMES_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv"
# Descriptive and generic: identifies the project, never the owner.
USER_AGENT = "scoreboard-watching/1.0 (+https://github.com/minhtrungha/packers-rooting-guide)"
HTTP_TIMEOUT_SECONDS = 15
HTTP_ATTEMPTS = 4

# --- simulation ----------------------------------------------------------------------------------
N_SIMS = 25_000
# Constant for the whole season (modeling M1.4): the number moves only when the world moves.
MASTER_SEED = int.from_bytes(
    hashlib.blake2b(f"gb-rooting-guide|{SEASON}".encode(), digest_size=8).digest(), "big"
)

# --- game probabilities --------------------------------------------------------------------------
# One sigma for both the spread->probability map and the margin SD (HANDOFF C11).
SIGMA_POINTS = 13.2
HFA_ELO = 48.0
ELO_K = 20.0
ELO_MEAN = 1505.0
ELO_POINTS_PER_POINT = 25.0  # Elo difference / 25 = expected margin in points
ELO_PRIOR_SEASONS = 10  # seasons replayed to build the preseason prior
ELO_REGRESSION = 1.0 / 3.0  # regress one third toward the mean between seasons
MAX_OVERROUND = 0.10  # reject moneyline pairs with negative overround or more than this

# Tie model for unplayed games: p_tie = 0.0075 * exp(-|margin| / 8), clipped. Tunable, not a rule.
TIE_BASE = 0.0075
TIE_DECAY_POINTS = 8.0
TIE_MIN = 0.0005
TIE_MAX = 0.0085

# --- labeling (modeling M4.2, HANDOFF C4) --------------------------------------------------------
LABEL_SE_MULTIPLIER = 3.0
LABEL_FLOOR_PP = 0.5
ROOT_FOR_THRESHOLD_PP = 3.0
MIN_CONDITIONAL_SAMPLE = 400

# --- input sanity --------------------------------------------------------------------------------
# NFL seasons average about one tie. More than this means unplayed games are being read as ties
# (the result == '' vs result == 0 trap, HANDOFF C9).
MAX_PLAUSIBLE_TIES = 6
# Never simulate a season with fewer completed games than this; show the preseason page instead.
MIN_COMPLETED_FOR_MODEL = 16

# Old abbreviations that appear in historical rows of games.csv.
FRANCHISE_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
