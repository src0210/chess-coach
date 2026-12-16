"""A stand-in engine: judges by material, one ply deep. Fast and predictable."""

import chess

from chess_coach.engine import Evaluation, Line, finished
from chess_coach.motifs import best_capture, material


class FakeEngine:
    def analyse(self, board, lines=3, nodes=None):
        if over := finished(board):
            return over
        scored = []
        for move in board.legal_moves:
            after = board.copy(stack=False)
            after.push(move)
            if after.is_checkmate():
                scored.append((10_000, move, 1))
                continue
            score = material(after, board.turn) - best_capture(after)[0]
            scored.append((score, move, None))
        scored.sort(key=lambda s: (-s[0], s[1].uci()))
        sign = 1 if board.turn == chess.WHITE else -1
        return Evaluation(
            tuple(
                Line((m,), None if mate else sign * 100 * s, sign * mate if mate else None)
                for s, m, mate in scored[:lines]
            )
        )

    def analyse_many(self, boards, lines=3, on_progress=None):
        results = []
        for board in boards:
            results.append(self.analyse(board, lines))
            if on_progress:
                on_progress(len(results), len(boards))
        return results

    def close(self):
        pass
