"""Practice puzzles by theme, matched to the player's level."""

import json
from functools import cache
from importlib import resources


@cache
def _all() -> dict[str, dict]:
    text = resources.files("chess_coach").joinpath("data/puzzles.json").read_text("utf-8")
    return json.loads(text)


def get(puzzle_id: str) -> dict | None:
    return _all().get(puzzle_id)


def choose(theme: str, rating: float, solved: set[str], count: int = 5) -> list[dict]:
    """Unsolved puzzles on a theme, the closest to the rating first."""
    pool = [
        (abs(p["rating"] - rating), key, p)
        for key, p in _all().items()
        if theme in p["themes"] and key not in solved
    ]
    pool.sort(key=lambda row: row[:2])
    return [
        {
            "id": key,
            "fen": p["fen"],
            # The first move is the opponent's. The rest is the solution.
            "moves": p["moves"].split(),
            "rating": p["rating"],
        }
        for _, key, p in pool[:count]
    ]
