"""Each position is small enough to check by eye."""

import chess
import pytest

from chess_coach.motifs import best_capture, exchange_gain, find_motifs, is_recapture


def keys(fen, line, mate=None, paid=0):
    board = chess.Board(fen)
    return {m.key for m in find_motifs(board, [chess.Move.from_uci(m) for m in line], mate, paid)}


CASES = [
    ("fork", "r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", ["d5c7", "e8d7", "c7a8"], None),
    ("skewer", "4q3/8/8/4k3/8/8/8/R5K1 w - - 0 1", ["a1e1", "e5d6", "e1e8"], None),
    (
        "pin",
        "4k3/8/8/4n3/8/8/3P4/R5K1 w - - 0 1",
        ["a1e1", "e8e7", "d2d4", "e7d6", "e1e5"],
        None,
    ),
    ("hanging_piece", "4k3/8/8/3r4/8/8/8/3RK3 w - - 0 1", ["d1d5"], None),
    (
        "discovered_attack",
        "3q2k1/8/8/3N4/8/8/8/3RK3 w - - 0 1",
        ["d5e7", "g8h8", "d1d8"],
        None,
    ),
    ("promotion", "8/P7/8/8/8/7k/8/K7 w - - 0 1", ["a7a8q"], None),
    ("back_rank", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", ["a1a8"], 1),
    ("mate_in_one", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", ["a1a8"], 1),
    # The queen guards both c3 and d8. Taking on c3 drags her away from the mate.
    (
        "overloaded",
        "6k1/2q2ppp/8/8/8/2b3R1/5PPP/3R2K1 w - - 0 1",
        ["g3c3", "c7c3", "d1d8"],
        2,
    ),
]


@pytest.mark.parametrize("key,fen,line,mate", CASES, ids=[c[0] for c in CASES])
def test_finds(key, fen, line, mate):
    assert key in keys(fen, line, mate)


def test_taking_back_is_not_winning_a_piece():
    fen = "4k3/8/8/3b4/8/8/8/3RK3 w - - 0 1"
    assert keys(fen, ["d1d5"]) == {"hanging_piece"}
    assert keys(fen, ["d1d5"], paid=3) == set()


def test_quiet_line_has_no_tactics():
    assert keys(chess.STARTING_FEN, ["e2e4", "e7e5", "g1f3", "b8c6"]) == set()


def test_exchange_gain_counts_recaptures():
    defended = chess.Board("4k3/8/2p5/3r4/8/8/8/3QK3 w - - 0 1")
    assert exchange_gain(defended, chess.Move.from_uci("d1d5")) == 5 - 9
    assert best_capture(defended)[0] == 0


def test_a_fork_that_is_simply_taken_is_not_a_fork():
    # Same knight on c7, but now a bishop takes it.
    fen = "r3k3/4b3/3b4/3N4/8/8/8/4K3 w - - 0 1"
    assert "fork" not in keys(fen, ["d5c7", "d6c7"])


def test_a_piece_is_trapped_when_every_retreat_loses_it():
    # Black's pawns shut in the b3 bishop. It can grab a pawn first, but it is still lost.
    fen = "4k3/8/8/1pp5/8/1B6/P1P5/4K3 b - - 0 1"
    assert "trapped_piece" in keys(fen, ["c5c4", "b3c4", "b5c4"])


def test_taking_back_needs_something_to_have_been_taken():
    board = chess.Board("4k3/8/8/3b4/8/8/8/3RK3 b - - 0 1")
    board.push_uci("d5c6")
    assert not is_recapture(board, chess.Move.from_uci("d1d8"))
    board = chess.Board("4k3/8/2p5/3n4/4P3/8/8/4K3 w - - 0 1")
    board.push_uci("e4d5")
    assert is_recapture(board, chess.Move.from_uci("c6d5"))


def test_a_fork_still_counts_when_the_queen_gives_herself_up_for_it():
    fen = "r4rk1/p5p1/2p4p/3q2bP/3N2B1/2P2R1K/1P4Q1/8 w - - 6 37"
    assert "fork" in keys(fen, ["g4e6", "d5e6", "d4e6"])
