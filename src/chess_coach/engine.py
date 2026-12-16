"""Stockfish access: several engine processes analysing positions in parallel."""

import os
import queue
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import chess
import chess.engine

from chess_coach import scoring

DEFAULT_NODES = 200_000  # per position; a node limit gives repeatable results
DEFAULT_LINES = 3
LINE_LENGTH = 10  # plies kept from each line


class EngineNotFound(RuntimeError):
    pass


def find_stockfish() -> str:
    path = os.environ.get("CHESS_COACH_STOCKFISH") or shutil.which("stockfish")
    if not path:
        raise EngineNotFound(
            "Stockfish not found. Install it (brew install stockfish) or set "
            "CHESS_COACH_STOCKFISH to its path."
        )
    return path


@dataclass(frozen=True)
class Line:
    """One engine line. Scores are from White's side; exactly one of cp/mate is set."""

    moves: tuple[chess.Move, ...]
    cp: int | None
    mate: int | None

    @property
    def capped_cp(self) -> int:
        return scoring.to_centipawns(self.cp, self.mate)

    def win_for(self, white: bool) -> float:
        win = scoring.win_percent(self.capped_cp)
        return win if white else 100 - win


@dataclass(frozen=True)
class Evaluation:
    """Engine lines for a position, best first. No lines means the game is over."""

    lines: tuple[Line, ...]
    final_cp: int = 0  # only used when the game is over

    @property
    def best(self) -> Line | None:
        return self.lines[0] if self.lines else None

    @property
    def capped_cp(self) -> int:
        return self.lines[0].capped_cp if self.lines else self.final_cp

    def win_for(self, white: bool) -> float:
        win = scoring.win_percent(self.capped_cp)
        return win if white else 100 - win


def finished(board: chess.Board) -> Evaluation | None:
    """The evaluation of a position with no legal continuation, else None."""
    if board.is_checkmate():
        loser_is_white = board.turn == chess.WHITE
        return Evaluation((), -scoring.CP_CEILING if loser_is_white else scoring.CP_CEILING)
    if board.is_stalemate() or board.is_insufficient_material():
        return Evaluation((), 0)
    return None


class EnginePool:
    """Reusable Stockfish processes. Thread-safe. Use as a context manager."""

    def __init__(self, workers: int | None = None, nodes: int = DEFAULT_NODES):
        self.nodes = nodes
        self.workers = workers or max(1, min(4, (os.cpu_count() or 2) // 2))
        self._path = find_stockfish()
        self._idle: queue.Queue = queue.Queue()
        for _ in range(self.workers):
            self._idle.put(self._start())

    def _start(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self._path)
        engine.configure({"Threads": 1, "Hash": 32})
        return engine

    def analyse(
        self, board: chess.Board, lines: int = DEFAULT_LINES, nodes: int | None = None
    ) -> Evaluation:
        if over := finished(board):
            return over
        engine = self._idle.get()
        try:
            infos = engine.analyse(
                board,
                chess.engine.Limit(nodes=nodes or self.nodes),
                multipv=lines,
                game=object(),  # clears the hash, so results don't depend on history
            )
        except chess.engine.EngineTerminatedError:
            engine = self._start()  # replace a crashed process, then report the failure
            raise
        finally:
            self._idle.put(engine)
        result = []
        for info in infos:
            if not info.get("pv"):
                continue
            score = info["score"].white()
            result.append(Line(tuple(info["pv"][:LINE_LENGTH]), score.score(), score.mate()))
        return Evaluation(tuple(result))

    def analyse_many(
        self,
        boards: list[chess.Board],
        lines: int = DEFAULT_LINES,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> list[Evaluation]:
        done = 0
        results = []
        with ThreadPoolExecutor(self.workers) as threads:
            for result in threads.map(lambda b: self.analyse(b, lines), boards):
                results.append(result)
                done += 1
                if on_progress:
                    on_progress(done, len(boards))
        return results

    def close(self) -> None:
        while not self._idle.empty():
            self._idle.get().quit()

    def __enter__(self) -> "EnginePool":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
