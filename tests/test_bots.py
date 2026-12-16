import random
from importlib import resources

import chess
import pytest

from chess_coach import bots, games
from tests.fakes import FakeEngine

WEAKEST, STRONGEST = bots.BOTS[0], bots.BOTS[-1]


def test_the_line_up_is_complete():
    portraits = resources.files("chess_coach") / "web" / "bots"
    assert len(bots.BY_ID) == len(bots.BOTS)
    ratings = [b.rating for b in bots.BOTS]
    assert ratings == sorted(ratings)
    for bot in bots.BOTS:
        assert (portraits / f"{bot.id}.svg").is_file()
        assert {"hello", "win", "lose", "draw"} <= set(bot.lines)


@pytest.mark.parametrize("bot", bots.BOTS, ids=lambda b: b.id)
def test_openings_are_legal(bot):
    for line in bot.openings:
        board = chess.Board()
        for move in line.split():
            board.push_san(move)


@pytest.mark.parametrize("bot", bots.BOTS, ids=lambda b: b.id)
def test_bots_play_legal_games(bot):
    rng, board = random.Random(1), chess.Board()
    for _ in range(40):
        if games.ending(board):
            break
        uci, _ = games.bot_reply(board, bot, FakeEngine(), rng)
        assert board.peek().uci() == uci
    assert board.is_valid()


def test_weaker_bots_leave_more_behind():
    """With a free pawn on offer, the strong bot takes it more often."""
    board = chess.Board("4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1")

    def taken(bot):
        rng = random.Random(7)
        return sum(
            bots.choose_move(board, bot, FakeEngine(), rng).uci() == "d1d5" for _ in range(200)
        )

    assert taken(STRONGEST) > 100
    assert taken(WEAKEST) < 0.6 * taken(STRONGEST)


def test_draws_are_called():
    shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    assert games.ending(games.board_of(shuffle))[0] == "1/2-1/2"
    assert games.ending(games.board_of(shuffle[:4])) is None


def test_bad_moves_are_refused():
    for move in ("e2e5", "zzz", "e7e5"):
        with pytest.raises(games.IllegalMove):
            games.play_move(chess.Board(), move)


def test_score_is_the_players():
    assert games.score_for("white", "1-0") == games.score_for("black", "0-1") == 1
    assert games.score_for("black", "1-0") == 0
    assert games.score_for("black", "1/2-1/2") == 0.5
