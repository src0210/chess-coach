import random

import chess

from chess_coach.commentary import Narrator
from chess_coach.review import game_from_moves, review_game
from chess_coach.story import MAX_GAP
from tests.fakes import FakeEngine


def long_game(plies, seed=2):
    rng, board = random.Random(seed), chess.Board()
    for uci in ("e2e4", "c7c5", "g1f3", "d7d6"):
        board.push_uci(uci)
    while len(board.move_stack) < plies and not board.is_game_over():
        board.push(rng.choice(list(board.legal_moves)))
    return [m.uci() for m in board.move_stack]


def test_a_game_can_be_followed_from_its_key_moments():
    moves = long_game(80)
    review = review_game(game_from_moves(moves), FakeEngine(), "white")
    plies = [m["ply"] for m in review["key_moments"]]
    assert plies[0] == 0 and plies[-1] == len(moves)
    assert review["opening"]["ply"] in plies
    assert max(b - a for a, b in zip(plies, plies[1:])) <= MAX_GAP
    named = next(m for m in review["key_moments"] if m["ply"] == review["opening"]["ply"])
    assert "Sicilian" in named["text"]


def test_longer_games_get_more_moments():
    counts = [
        len(review_game(game_from_moves(long_game(n)), FakeEngine(), "white")["key_moments"])
        for n in (20, 60, 120)
    ]
    assert counts == sorted(set(counts))


def test_comments_do_not_repeat_back_to_back():
    review = review_game(game_from_moves(long_game(80)), FakeEngine(), "white")
    comments = [m["comment"] for m in review["moves"]]
    assert all(comments)
    assert all(a != b for a, b in zip(comments, comments[1:]))
    assert len(set(comments)) > 0.8 * len(comments)


def test_the_narrator_uses_every_phrase_before_repeating():
    narrator, options = Narrator("white"), ["a", "b", "c", "d"]
    assert {narrator.pick("x", options) for _ in options} == set(options)
