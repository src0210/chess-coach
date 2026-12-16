"""Looks up opening names by position."""

import json
from functools import cache
from importlib import resources

import chess


@cache
def _table() -> dict:
    text = resources.files("chess_coach").joinpath("data/openings.json").read_text("utf-8")
    return json.loads(text)


def is_book(board: chess.Board) -> bool:
    return board.epd() in _table()


def name_of(board: chess.Board) -> tuple[str, str] | None:
    """(ECO code, name) if this exact position is a named opening."""
    entry = _table().get(board.epd())
    return tuple(entry) if entry else None
