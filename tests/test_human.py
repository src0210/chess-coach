import chess

from chess_coach import human
from tests.fakes import FakeEngine


def chances(fen, rating, moves=()):
    board = chess.Board(fen)
    for uci in moves:
        board.push_uci(uci)
    evaluation = FakeEngine().analyse(board, human.LINES)
    odds = human.probabilities(human.scores(board, evaluation, rating))
    return {line.moves[0].uci(): p for line, p in zip(evaluation.lines, odds)}


def test_model_matches_the_features():
    model = human._weights()
    assert model["features"] == list(human.NAMES)
    board = chess.Board()
    rows = human.features(board, FakeEngine().analyse(board, human.LINES))
    assert {len(r) for r in rows} == {len(human.NAMES)} == {len(model["weights"])}


def test_chances_add_up():
    assert abs(sum(chances(chess.STARTING_FEN, 1200).values()) - 1) < 1e-9


def test_stronger_people_hang_fewer_pieces():
    # The rook on d1 can go to d5, where a pawn takes it.
    fen = "4k3/8/2p5/8/8/8/PPP5/2KR4 w - - 0 1"
    assert chances(fen, 400)["d1d5"] > chances(fen, 2000)["d1d5"]


def test_people_take_back():
    moves = ["e2e4", "d7d5", "e4d5"]
    odds = chances(chess.STARTING_FEN, 1200, moves)
    assert max(odds, key=odds.get) == "d8d5"
