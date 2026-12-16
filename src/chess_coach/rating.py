"""A player's rating, earned from results against the bots.

This is Glicko-1 (http://www.glicko.net/glicko/glicko.pdf). It keeps a rating and
a deviation, which says how sure we are. A new player starts at the level they pick,
with a large deviation, so the first few games move the rating a lot.
"""

import math
from dataclasses import dataclass

START_LEVELS = {  # what a new player can choose
    "New to chess": 500,
    "Beginner": 800,
    "Casual player": 1100,
    "Club player": 1500,
    "Strong club player": 1900,
}
DEFAULT_START = 800
START_DEVIATION = 200.0
MIN_DEVIATION = 60.0  # never so sure that the rating stops moving
BOT_DEVIATION = 50.0
PROVISIONAL = 110.0
FLOOR = 100.0
Q = math.log(10) / 400


@dataclass(frozen=True)
class Rating:
    value: float
    deviation: float = START_DEVIATION

    @property
    def provisional(self) -> bool:
        return self.deviation > PROVISIONAL

    def after(self, opponent: float, score: float) -> "Rating":
        """The rating after a game. `score` is 1 for a win, 0.5 a draw, 0 a loss."""
        g = 1 / math.sqrt(1 + 3 * (Q * BOT_DEVIATION / math.pi) ** 2)
        expected = 1 / (1 + 10 ** (-g * (self.value - opponent) / 400))
        information = (Q * g) ** 2 * expected * (1 - expected)
        precision = 1 / self.deviation**2 + information
        value = self.value + Q / precision * g * (score - expected)
        return Rating(max(FLOOR, value), max(MIN_DEVIATION, math.sqrt(1 / precision)))


def history(start: float, games: list[tuple[float, float]]) -> list[Rating]:
    """The rating before any game and after each (opponent rating, score)."""
    ratings = [Rating(start)]
    for opponent, score in games:
        ratings.append(ratings[-1].after(opponent, score))
    return ratings
