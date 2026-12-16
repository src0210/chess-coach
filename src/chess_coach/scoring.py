"""Turns engine evaluations into win chances, accuracy and 1-10 move ratings.

Pure functions, no engine and no board. Win chances are percentages (0-100).
The win% curve, move accuracy and game accuracy follow Lichess:
https://lichess.org/page/accuracy
"""

import math
from statistics import fmean, pstdev

CP_CEILING = 1000  # evals beyond +-10 pawns (and mates) all count as "winning"
START_CP = 15  # White's small first-move edge

# Win% lost by a move. Inaccuracy/mistake/blunder match Lichess's cutoffs
# (0.1 / 0.2 / 0.3 on its -1..1 scale = 5 / 10 / 15 points of win%).
EXCELLENT_LOSS = 2.0
INACCURACY_LOSS = 5.0
MISTAKE_LOSS = 10.0
BLUNDER_LOSS = 15.0


def to_centipawns(cp: int | None, mate: int | None) -> int:
    """One capped number for a score. `mate` is signed; 0 means the side is mated."""
    if mate is not None:
        return CP_CEILING if mate > 0 else -CP_CEILING
    return max(-CP_CEILING, min(CP_CEILING, cp))


def win_percent(cp: int) -> float:
    cp = max(-CP_CEILING, min(CP_CEILING, cp))
    return 100 / (1 + math.exp(-0.00368208 * cp))


def move_accuracy(loss: float) -> float:
    """Accuracy (0-100) of a move that lowered the mover's win% by `loss`."""
    if loss <= 0:
        return 100.0
    # The +1 is Lichess's allowance for imperfect analysis.
    raw = 103.1668 * math.exp(-0.04354 * loss) - 3.1669 + 1
    return max(0.0, min(100.0, raw))


# Fixed ratings for moves that cost little or nothing. An ordinary good move sits
# at 6 or 7, so there is room above it for the moves that are hard to find.
RATINGS = {
    "brilliant": 10.0,
    "great": 9.0,
    "tricky": 8.0,
    "best": 7.0,
    "excellent": 6.5,
    "good": 6.0,
}
# Errors slide from the first rating down to the second as they cost more.
ERROR_RATINGS = {  # label: (smallest loss, its rating, big loss, its rating)
    "inaccuracy": (INACCURACY_LOSS, 5.5, MISTAKE_LOSS, 4.5),
    "mistake": (MISTAKE_LOSS, 4.0, BLUNDER_LOSS, 3.0),
    "miss": (MISTAKE_LOSS, 4.0, 40.0, 2.0),
    "blunder": (BLUNDER_LOSS, 2.5, 45.0, 1.0),
}


def move_rating(label: str, loss: float) -> float | None:
    """Rates a move from 1 to 10. Book and forced moves get no rating."""
    if label in RATINGS:
        return RATINGS[label]
    if label not in ERROR_RATINGS:
        return None
    small, high, big, low = ERROR_RATINGS[label]
    share = min(1.0, max(0.0, (loss - small) / (big - small)))
    return round(high + share * (low - high), 1)


def losses(white_win: list[float], white: bool, white_first: bool = True) -> list[float]:
    """Win% lost on each of one side's moves.

    `white_win` holds White's win% for every position, starting position included.
    """
    start = 0 if white == white_first else 1
    sign = 1 if white else -1
    return [
        max(0.0, sign * (white_win[i] - white_win[i + 1]))
        for i in range(start, len(white_win) - 1, 2)
    ]


def game_accuracy(white_win: list[float], white: bool, white_first: bool = True) -> float | None:
    """One side's accuracy for a game (0-100), or None if it made no moves.

    Mean of a volatility-weighted mean (sharp phases count more) and a harmonic
    mean (one awful move drags the score down), as Lichess does.
    """
    moves = len(white_win) - 1
    if moves < 1:
        return None
    size = max(2, min(8, moves // 10))
    padding = [white_win[:size]] * (min(size, len(white_win)) - 2)
    sliding = [white_win[i : i + size] for i in range(len(white_win) - size + 1)]
    windows = padding + (sliding or [white_win])
    weights = [max(0.5, min(12.0, pstdev(w))) for w in windows]

    start = 0 if white == white_first else 1
    accuracies = [move_accuracy(x) for x in losses(white_win, white, white_first)]
    if not accuracies:
        return None
    own = [weights[min(i, len(weights) - 1)] for i in range(start, moves, 2)]
    weighted = sum(a * w for a, w in zip(accuracies, own)) / sum(own)
    harmonic = len(accuracies) / sum(1 / max(a, 1.0) for a in accuracies)
    return fmean([weighted, harmonic])
