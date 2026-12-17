"""Which move would a person of a given rating play here?

Stockfish scores every move. This then turns each move into a probability, from how
much it loses, how visible the problem is, and how natural the move looks: people take
back, develop, castle and answer threats, and they overlook quiet tactics far more often
than they play a pointless rook shuffle. The weights are fitted on real games by
scripts/fit_human.py.
"""

import json
import math
from functools import cache
from importlib import resources

import chess

from chess_coach import motifs, positional
from chess_coach.engine import Evaluation
from chess_coach.motifs import VALUES

LINES = 60  # moves scored before choosing: in practice, all of them
NODES = 30_000  # the weights are fitted at this depth, so play at it too
CENTRE = chess.SquareSet([chess.C4, chess.D4, chess.E4, chess.C5, chess.D5, chess.E5])
HOME = {chess.WHITE: chess.BB_RANK_1, chess.BLACK: chess.BB_RANK_8}

NAMES = (
    "loss", "root_loss", "big_loss", "best", "hidden_loss", "material_pull",
    "hangs", "wins_exchange", "loses_exchange", "takes", "takes_back", "check", "mate_in_one",
    "castles", "develops", "centre_pawn", "edge_pawn", "pawn", "king", "early_queen", "rook",
    "rim_knight", "backward", "same_piece", "undoes", "near_last", "saves", "distance",
    "promotes", "underpromotes", "threatens", "endgame_king", "late_loss",
)  # fmt: skip


def features(board: chess.Board, evaluation: Evaluation) -> list[list[float]]:
    """One row of numbers per engine line, in the order of NAMES."""
    us = board.turn
    white = us == chess.WHITE
    top = evaluation.lines[0].win_for(white)
    top_cp = evaluation.lines[0].capped_cp * (1 if white else -1)
    phase = positional.phase_of(board)
    stack = board.move_stack
    last = stack[-1] if stack else None
    mine = stack[-2] if len(stack) > 1 else None
    attacked = {}  # what each of our pieces stands to lose if it stays
    if not board.is_check():
        passed = board.copy(stack=False)
        passed.push(chess.Move.null())
        for capture in passed.generate_legal_captures():
            gain = motifs.exchange_gain(passed, capture)
            attacked[capture.to_square] = max(gain, attacked.get(capture.to_square, 0))

    rows = []
    for line in evaluation.lines:
        move = line.moves[0]
        kind = board.piece_type_at(move.from_square)
        start, end = move.from_square, move.to_square
        loss = max(0.0, top - line.win_for(white))
        gave = max(0, top_cp - line.capped_cp * (1 if white else -1))
        takes = motifs.captured_value(board, move)
        net = motifs.exchange_gain(board, move) if takes or move.promotion else 0
        after = board.copy(stack=False)
        after.push(move)
        check = after.is_check()
        mate = check and after.is_checkmate()
        hangs = 0 if mate else motifs.best_capture(after)[0]
        steps = chess.square_rank(end) - chess.square_rank(start)
        threat = max(
            (
                motifs.value(after, s) - VALUES[kind]
                for s in after.attacks(end)
                if after.color_at(s) == (not us)
            ),
            default=0,
        )
        rows.append(
            [
                loss / 10,
                math.sqrt(loss / 10),
                float(loss >= 15),
                float(loss < 0.5),
                loss / 10 if hangs < 2 else 0.0,
                math.log1p(gave / 100),
                min(hangs, 9) / 3,
                max(0, net) / 3,
                max(0, -net) / 3,
                takes / 3,
                float(motifs.is_recapture(board, move)),
                float(check),
                float(mate),
                float(board.is_castling(move)),
                float(
                    phase == "opening"
                    and kind in (chess.KNIGHT, chess.BISHOP)
                    and bool(chess.BB_SQUARES[start] & HOME[us])
                ),
                float(phase == "opening" and kind == chess.PAWN and end in CENTRE),
                float(kind == chess.PAWN and chess.square_file(end) in (0, 7)),
                float(kind == chess.PAWN),
                float(kind == chess.KING and phase != "endgame" and not board.is_castling(move)),
                float(kind == chess.QUEEN and phase == "opening"),
                float(kind == chess.ROOK),
                float(kind == chess.KNIGHT and chess.square_file(end) in (0, 7)),
                float(steps < 0 if white else steps > 0),
                float(mine is not None and mine.to_square == start),
                float(mine is not None and (mine.to_square, mine.from_square) == (start, end)),
                0.0 if last is None else 1 / (1 + chess.square_distance(end, last.to_square)),
                min(attacked.get(start, 0), 9) / 3,
                chess.square_distance(start, end) / 7,
                float(move.promotion == chess.QUEEN),
                float(move.promotion not in (None, chess.QUEEN)),
                max(0, threat) / 3 if hangs < 2 else 0.0,
                float(kind == chess.KING and phase == "endgame"),
                loss / 10 if phase == "endgame" else 0.0,
            ]
        )
    return rows


def blend(rating: float) -> tuple[float, float]:
    """The weights are a + b*x + c*x², with x the rating in units around 1200."""
    x = (rating - 1200) / 500
    return x, x * x


@cache
def _weights() -> dict:
    text = resources.files("chess_coach").joinpath("data/human_model.json").read_text()
    return json.loads(text)


def weights_for(rating: float) -> list[float]:
    x, square = blend(rating)
    return [a + b * x + c * square for a, b, c in _weights()["weights"]]


def scores(board: chess.Board, evaluation: Evaluation, rating: float) -> list[float]:
    """Log-odds per engine line. Softmax them for probabilities."""
    weights = weights_for(rating)
    return [sum(w * x for w, x in zip(weights, row)) for row in features(board, evaluation)]


def probabilities(values: list[float]) -> list[float]:
    top = max(values)
    odds = [math.exp(v - top) for v in values]
    total = sum(odds)
    return [o / total for o in odds]
