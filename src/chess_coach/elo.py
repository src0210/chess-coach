"""Estimates a playing strength from move quality.

The numbers come from scripts/calibrate_elo.py, which fits them on real Lichess
games. One game says little about strength, so every estimate has a range and
more games narrow it. Estimates are on the Chess.com rapid scale (see scale.py).
"""

import json
import math
from dataclasses import asdict, dataclass
from functools import cache
from importlib import resources
from statistics import fmean

from chess_coach import scoring

SPEEDS = ("bullet", "blitz", "rapid", "classical")
MIN_MOVES = 10  # fewer moves than this per side is too little to judge


@dataclass(frozen=True)
class EloEstimate:
    rating: int
    low: int  # 80% range
    high: int
    games: int

    def to_dict(self) -> dict:
        return asdict(self)


def speed_of(time_control: str | None) -> str:
    """Lichess speed class of a PGN TimeControl such as "300+3"."""
    try:
        base, _, increment = (time_control or "").partition("+")
        seconds = int(base) + 40 * int(increment or 0)
    except ValueError:
        return "rapid"  # no clock known: assume a normal, unhurried game
    if seconds < 180:
        return "bullet"
    if seconds < 480:
        return "blitz"
    return "rapid" if seconds < 1500 else "classical"


def features(white_cp: list[int], white: bool, speed: str, white_first=True) -> list[float]:
    """Move-quality numbers for one side. `white_cp`: capped evals, White's view.

    Deliberately leaves out the result and the opponent's play: in rated games
    those track your rating, but against a bot they would not.
    """
    wins = [scoring.win_percent(cp) for cp in white_cp]
    sign = 1 if white else -1
    start = 0 if white == white_first else 1
    before = [w if white else 100 - w for w in wins[start:-1:2]]
    lost = scoring.losses(wins, white, white_first)
    cpl = [
        max(0, sign * (white_cp[i] - white_cp[i + 1])) for i in range(start, len(white_cp) - 1, 2)
    ]
    contested = [x for x, w in zip(lost, before) if 15 < w < 85]
    n = len(lost)

    def share(values, test):
        return sum(map(test, values)) / len(values) if values else 0.0

    def mean(values, default):
        return fmean(values) if values else default

    log_cpl = [math.log1p(x) for x in cpl]
    return [
        scoring.game_accuracy(wins, white, white_first),
        fmean(lost),
        math.log1p(fmean(cpl)),
        share(lost, lambda x: x >= scoring.INACCURACY_LOSS),
        share(lost, lambda x: x >= scoring.MISTAKE_LOSS),
        share(lost, lambda x: x >= scoring.BLUNDER_LOSS),
        math.log(n),
        # Opening, middlegame and later play, each on its own.
        mean(lost[:8], 1.0),
        mean(lost[8:20], 4.0),
        mean(lost[20:], 4.0),
        mean(log_cpl[:8], 2.0),
        mean(log_cpl[8:20], 3.0),
        fmean(log_cpl),
        # Precision: how often the move was as good as the engine's.
        share(lost, lambda x: x < 0.5),
        share(lost, lambda x: x < scoring.EXCELLENT_LOSS),
        share(cpl, lambda x: x < 10),
        share(cpl, lambda x: x < 30),
        fmean(math.sqrt(x) for x in lost),
        max(lost),
        # Play while the game was still open.
        len(contested) / n,
        mean(contested, 4.0),
        share(contested, lambda x: x >= scoring.MISTAKE_LOSS),
        *(float(speed == s) for s in SPEEDS[1:]),
    ]


@cache
def _model() -> dict:
    text = resources.files("chess_coach").joinpath("data/elo_model.json").read_text()
    return json.loads(text)


def game_score(feature_row: list[float], model: dict | None = None) -> float:
    """Reduces one game's features to a single strength signal."""
    m = model or _model()
    return m["bias"] + sum(w * x for w, x in zip(m["weights"], feature_row))


LEVEL_SD = 300  # how far off people's own idea of their level tends to be (assumed)


def combine(
    scores: list[float], model: dict | None = None, level: float | None = None
) -> EloEstimate | None:
    """Best estimate from one or more games' scores.

    Starts from `level`, the rating the player is known or thought to have. Without
    one it starts from the average player in the sample.

    Each score is read as signal = a + b * rating + noise. The noise has a part
    that averages out over games and a part that is fixed per player, so the
    range stops shrinking eventually instead of heading to zero.
    """
    if not scores:
        return None
    m = model or _model()
    n = len(scores)
    noise = m["player_var"] + m["game_var"] / n
    centre, spread = (level, LEVEL_SD) if level else (m["rating_mean"], m["rating_sd"])
    prior = 1 / spread**2
    precision = prior + m["slope"] ** 2 / noise
    signal = (fmean(scores) - m["intercept"]) * m["slope"] / noise
    rating = (centre * prior + signal) / precision
    half = 1.2816 * math.sqrt(1 / precision)
    return EloEstimate(
        rating=int(round(rating, -1)),
        low=int(round(rating - half, -1)),
        high=int(round(rating + half, -1)),
        games=n,
    )
