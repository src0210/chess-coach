import json
import shutil

import chess
import pytest

from chess_coach.engine import EnginePool, Evaluation, Line
from chess_coach.review import (
    LEVEL_OF,
    LEVELS,
    THEMES,
    InvalidGame,
    classify,
    game_from_moves,
    game_from_pgn,
    games_from_pgn,
    is_sacrifice,
    review_game,
)
from tests.fakes import FakeEngine

SCHOLARS_MATE = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"
OPERA = """[White "Morphy"]
[Black "Allies"]
[Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7
8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7
14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0"""


def test_review_is_complete_and_json_ready():
    seen = []
    review = review_game(
        game_from_pgn(SCHOLARS_MATE), FakeEngine(), "black", lambda *p: seen.append(p)
    )
    json.dumps(review)
    assert len(review["moves"]) == 7
    assert len(review["positions"]) == 8
    assert seen[-1] == (8, 8)
    blunder, mate = review["moves"][5], review["moves"][6]
    assert blunder["class"] == "blunder"
    assert "mate_in_one" in {m["key"] for m in blunder["allowed"]}
    assert "Qxf7# is checkmate" in blunder["comment"]
    assert "%" in blunder["comment"]
    assert mate["class"] == "great"
    assert mate["rating"] == 9
    assert review["positions"][-1]["mate"] == 0
    moments = {m["ply"]: m["title"] for m in review["key_moments"]}
    assert moments[0] == "The start"
    assert {6, 7} <= set(moments)  # the blunder and the finish


def test_the_coach_opens_and_closes_the_review():
    game = game_from_moves(
        [m.uci() for m in game_from_pgn(SCHOLARS_MATE).mainline_moves()],
        None,
        {"White": "Gus", "Black": "Ann", "Result": "1-0"},
    )
    review = review_game(game, FakeEngine(), "black")
    assert "Gus" in review["greeting"]
    assert review["farewell"].startswith("Gus took this one")
    assert f"{review['players']['black']['game_rating']}/10" in review["farewell"]


def test_errors_carry_the_better_move():
    review = review_game(game_from_pgn(SCHOLARS_MATE), FakeEngine(), "black")
    assert review["moves"][5]["best_uci"] != review["moves"][5]["uci"]


def test_a_known_rating_moves_the_estimate():
    def estimate(**headers):
        moves = ["g1f3", "g8f6", "f3g1", "f6g8"] * 6
        review = review_game(game_from_moves(moves, None, headers), FakeEngine())
        return review["players"]["white"]["elo"]["rating"]

    assert estimate(WhiteElo="600") < estimate(WhiteElo="1800")
    lichess = estimate(WhiteElo="1800", Site="https://lichess.org/abcd")
    assert lichess < estimate(WhiteElo="1800")


def test_every_skill_has_one_level():
    assert set(LEVEL_OF) == set(THEMES)
    assert sum(map(len, LEVELS.values())) == len(THEMES)


def test_short_games_get_no_elo():
    review = review_game(game_from_pgn(SCHOLARS_MATE), FakeEngine())
    assert review["players"]["white"]["elo"] is None


def test_games_can_start_from_a_position_with_black_to_move():
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 5 4"
    review = review_game(game_from_moves(["a7a6", "h5f7"], fen), FakeEngine())
    assert [m["color"] for m in review["moves"]] == ["black", "white"]
    assert review["opening"] is None
    assert review["moves"][0]["loss"] > 30
    assert review["moves"][1]["loss"] == 0


def test_play_continuing_in_a_dead_draw():
    review = review_game(
        game_from_moves(["e1e2", "e8e7"], "4k3/8/8/8/8/8/8/4K3 w - - 0 1"), FakeEngine()
    )
    assert [m["class"] for m in review["moves"]] == ["good", "good"]


@pytest.mark.parametrize(
    "pgn",
    ["", "hello", "1. e4 e5 2. Ke3", '[Variant "Atomic"]\n\n1. e4 e5'],
)
def test_bad_games_are_refused(pgn):
    with pytest.raises(InvalidGame):
        games_from_pgn(pgn)


def test_illegal_move_lists_are_refused():
    with pytest.raises(InvalidGame):
        game_from_moves(["e2e5"])


def test_sacrifice():
    board = chess.Board("3r2k1/5ppp/2p5/8/8/8/5PPP/3QR1K1 w - - 0 1")
    assert is_sacrifice(board, chess.Move.from_uci("d1d5"))  # the c-pawn takes a queen
    assert not is_sacrifice(board, chess.Move.from_uci("d1d8"))  # wins a rook for nothing
    trade = chess.Board("3q1rk1/5ppp/8/8/8/8/5PPP/3QR1K1 w - - 0 1")
    assert not is_sacrifice(trade, chess.Move.from_uci("d1d8"))


def test_miss_means_handing_back_a_chance():
    board = chess.Board()
    best, other = chess.Move.from_uci("e2e4"), chess.Move.from_uci("a2a3")
    before = Evaluation((Line((best,), 400, None), Line((other,), 0, None)))
    slip = {"loss": 30, "win_before": 50}  # Black was level, then slipped
    assert classify(board, other, before, 50, 31, previous=slip) == "miss"
    assert classify(board, other, before, 50, 31) == "blunder"
    assert classify(board, other, before, 20, 61, previous=slip) == "blunder"


@pytest.mark.skipif(not shutil.which("stockfish"), reason="needs Stockfish")
def test_opera_game_with_stockfish():
    with EnginePool(nodes=100_000) as engine:
        review = review_game(game_from_pgn(OPERA), engine, "white")
    by_san = {m["san"]: m for m in review["moves"]}
    assert review["opening"]["name"] == "Philidor Defense"
    assert by_san["Qb8+"]["class"] == "brilliant"
    assert by_san["Qb8+"]["found"][0]["key"] == "mating_net"
    white, black = review["players"]["white"], review["players"]["black"]
    assert white["accuracy"] > black["accuracy"]
    assert white["elo"]["low"] < white["elo"]["rating"] < white["elo"]["high"]
