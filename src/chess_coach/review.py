"""Reviews one game: rates every move, names the tactics and picks key moments.

`review_game` takes a python-chess game and returns a plain dict that is ready for
JSON. docs/api.md describes the shape.
"""

import io
from collections import Counter
from statistics import fmean

import chess
import chess.pgn

from chess_coach import elo, motifs, openings, positional, scoring
from chess_coach.engine import EnginePool, Evaluation, Line

REVIEW_VERSION = 1
MAX_KEY_MOMENTS = 8

# Best to worst, as shown in summaries.
CLASSES = (
    "brilliant",
    "great",
    "best",
    "excellent",
    "good",
    "book",
    "forced",
    "inaccuracy",
    "mistake",
    "miss",
    "blunder",
)
ERRORS = ("inaccuracy", "mistake", "miss", "blunder")

THEMES = {
    **motifs.THEMES,
    **positional.THEMES,
    "ignored_threat": ("Ignored threats", "Ask what your opponent's last move threatens."),
}


class InvalidGame(ValueError):
    pass


def game_from_pgn(pgn: str) -> chess.pgn.Game:
    games = games_from_pgn(pgn)
    return games[0]


def games_from_pgn(pgn: str) -> list[chess.pgn.Game]:
    """Every game in a PGN. Raises InvalidGame if one is broken, empty or a variant."""
    stream = io.StringIO(pgn.strip())
    games = []
    while (game := chess.pgn.read_game(stream)) is not None:
        number = len(games) + 1
        if game.errors:
            raise InvalidGame(f"Game {number}: {game.errors[0]}")
        check_game(game, number)
        games.append(game)
    if not games:
        raise InvalidGame("No game found in that PGN.")
    return games


def game_from_moves(
    moves: list[str], start_fen: str | None = None, headers: dict | None = None
) -> chess.pgn.Game:
    """Builds a game from UCI moves, e.g. as recorded by a board in the app."""
    try:
        board = chess.Board(start_fen) if start_fen else chess.Board()
        for uci in moves:
            board.push_uci(uci)
    except ValueError as error:
        raise InvalidGame(str(error)) from error
    game = chess.pgn.Game.from_board(board)
    for key, text in (headers or {}).items():
        game.headers[key] = text
    check_game(game)
    return game


def check_game(game: chess.pgn.Game, number: int = 1) -> None:
    board = game.board()
    if type(board) is not chess.Board or board.chess960:
        raise InvalidGame(f"Game {number}: only standard chess is supported.")
    if not board.is_valid():
        raise InvalidGame(f"Game {number}: the starting position is not legal.")
    if game.next() is None:
        raise InvalidGame(f"Game {number}: there are no moves.")


def review_game(
    game: chess.pgn.Game,
    engine: EnginePool,
    user_color: str | None = None,
    on_progress=None,
) -> dict:
    """Full review. `user_color` ("white"/"black") makes the comments say "you"."""
    moves = list(game.mainline_moves())
    boards = [game.board()]
    for move in moves:
        # Keep the history, so the engine sees repetitions.
        following = boards[-1].copy()
        following.push(move)
        boards.append(following)
    evaluations = engine.analyse_many(boards, on_progress=on_progress)
    return build_review(game, moves, boards, evaluations, user_color)


def build_review(
    game: chess.pgn.Game,
    moves: list[chess.Move],
    boards: list[chess.Board],
    evaluations: list[Evaluation],
    user_color: str | None = None,
) -> dict:
    """The part of a review that needs no engine."""
    white_first = boards[0].turn == chess.WHITE
    speed = elo.speed_of(game.headers.get("TimeControl"))
    opening, book_until = _opening(boards)

    records = []
    for i, move in enumerate(moves):
        records.append(
            _review_move(i, move, boards, evaluations, records, i < book_until, user_color)
        )

    white_cp = [e.capped_cp for e in evaluations]
    white_win = [scoring.win_percent(cp) for cp in white_cp]
    players = {}
    for color in ("white", "black"):
        white = color == "white"
        own = [r for r in records if r["color"] == color]
        estimate = score = None
        if len(own) >= elo.MIN_MOVES:
            score = elo.game_score(elo.features(white_cp, white, speed, white_first))
            estimate = elo.combine([score]).to_dict()
        accuracy = scoring.game_accuracy(white_win, white, white_first)
        counts = Counter(r["class"] for r in own)
        players[color] = {
            "name": game.headers.get(color.capitalize(), "?"),
            "accuracy": None if accuracy is None else round(accuracy, 1),
            "move_rating": round(fmean(r["rating"] for r in own), 1) if own else None,
            "elo": estimate,
            "elo_score": score,
            "counts": {c: counts[c] for c in CLASSES},
            "phases": _phases(own),
        }

    return {
        "version": REVIEW_VERSION,
        "user_color": user_color,
        "result": game.headers.get("Result", "*"),
        "speed": speed,
        "opening": opening,
        "players": players,
        "key_moments": _key_moments(records, user_color),
        "positions": [position_to_dict(b, e) for b, e in zip(boards, evaluations, strict=True)],
        "moves": records,
    }


def _opening(boards) -> tuple[dict | None, int]:
    """The last named opening reached, and how many moves were still in the book."""
    named, last = None, 0
    if boards[0].fen() != chess.STARTING_FEN:
        return None, 0
    for i, board in enumerate(boards[1:41], start=1):
        if not openings.is_book(board):
            continue
        last = i
        named = openings.name_of(board) or named
    return ({"eco": named[0], "name": named[1]} if named else None), last


def _phases(own: list[dict]) -> dict:
    result = {}
    for phase in ("opening", "middlegame", "endgame"):
        rows = [r for r in own if r["phase"] == phase]
        if rows:
            result[phase] = {
                "moves": len(rows),
                "accuracy": round(fmean(r["accuracy"] for r in rows), 1),
            }
    return result


def line_to_dict(board: chess.Board, line: Line) -> dict:
    boards = motifs.play(board, line.moves)
    return {
        "moves": [m.uci() for m in line.moves],
        "san": [b.san(m) for b, m in zip(boards, line.moves)],
        "fens": [b.fen() for b in boards[1:]],
        "cp": line.cp,
        "mate": line.mate,
        "white_win": round(line.win_for(True), 1),
    }


def position_to_dict(board: chess.Board, evaluation: Evaluation) -> dict:
    best = evaluation.best
    return {
        "fen": board.fen(),
        "cp": best.cp if best else (None if board.is_checkmate() else 0),
        "mate": best.mate if best else (0 if board.is_checkmate() else None),
        "white_win": round(evaluation.win_for(True), 1),
        "check": board.is_check(),
        "lines": [line_to_dict(board, line) for line in evaluation.lines],
    }


def _review_move(i, move, boards, evaluations, earlier, in_book, user_color) -> dict:
    board, after = boards[i], boards[i + 1]
    before_eval, after_eval = evaluations[i], evaluations[i + 1]
    white = board.turn == chess.WHITE
    best = before_eval.best
    is_best = best is not None and move == best.moves[0]
    win_before, win_after = before_eval.win_for(white), after_eval.win_for(white)
    loss = 0.0 if is_best else max(0.0, win_before - win_after)
    phase = positional.phase_of(board)
    previous = earlier[-1] if earlier else None

    kind = classify(board, move, before_eval, win_after, loss, in_book, previous)
    missed, allowed, position_theme = [], [], None
    if loss >= scoring.INACCURACY_LOSS:
        missed = line_motifs(board, best)
        if after_eval.best:
            paid = motifs.captured_value(board, move)
            allowed = line_motifs(after, after_eval.best, paid)
            if allowed and _was_already_threatened(board, after_eval.best.moves[0]):
                reply = after.san(after_eval.best.moves[0])
                allowed.append(motifs.Motif("ignored_threat", f"{reply} was already a threat"))
        if not missed and not allowed:
            position_theme = _positional_theme(board, after, best, after_eval, white, phase)

    # Tactics the player found: only when the choice mattered.
    found = []
    second = before_eval.lines[1] if len(before_eval.lines) > 1 else None
    if loss < scoring.INACCURACY_LOSS and second and is_best:
        if best.win_for(white) - second.win_for(white) >= scoring.MISTAKE_LOSS:
            found = line_motifs(board, best, _just_lost(boards, i))

    record = {
        "ply": i + 1,
        "number": board.fullmove_number,
        "color": "white" if white else "black",
        "san": board.san(move),
        "uci": move.uci(),
        "class": kind,
        "rating": scoring.move_rating(loss),
        "accuracy": round(scoring.move_accuracy(loss), 1),
        "loss": round(loss, 1),
        "win_before": round(win_before, 1),
        "win_after": round(win_after, 1),
        "phase": phase,
        "best": board.san(best.moves[0]) if best else None,
        "missed": [m.to_dict() for m in missed],
        "allowed": [m.to_dict() for m in allowed],
        "found": [m.to_dict() for m in found],
        "positional": position_theme,
    }
    record["comment"] = _comment(record, user_color)
    return record


def _just_lost(boards: list[chess.Board], i: int) -> int:
    """Value of what the side to move lost to the previous move."""
    return motifs.captured_value(boards[i - 1], boards[i].peek()) if i else 0


def line_motifs(board: chess.Board, line: Line, paid: int = 0) -> list[motifs.Motif]:
    mate = line.mate
    if mate is not None and board.turn == chess.BLACK:
        mate = -mate
    return motifs.find_motifs(board, line.moves, mate, paid)


def classify(
    board: chess.Board,
    move: chess.Move,
    before: Evaluation,
    win_after: float,
    loss: float,
    in_book: bool = False,
    previous: dict | None = None,
) -> str:
    """One of CLASSES. `previous` is the opponent's last move record."""
    white = board.turn == chess.WHITE
    if board.legal_moves.count() == 1:
        return "forced"
    if board.san(move).endswith("#"):
        return "best"
    if before.best is None:
        return "good"  # already a dead draw, so nothing was at stake
    if in_book and loss < scoring.MISTAKE_LOSS:
        return "book"
    if loss >= scoring.MISTAKE_LOSS:
        # The opponent slipped, and this hands the chance straight back.
        if (
            previous
            and previous["loss"] >= scoring.MISTAKE_LOSS
            and win_after >= 100 - previous["win_before"] - scoring.INACCURACY_LOSS
        ):
            return "miss"
        return "blunder" if loss >= scoring.BLUNDER_LOSS else "mistake"
    if loss >= scoring.INACCURACY_LOSS:
        return "inaccuracy"
    if loss >= scoring.EXCELLENT_LOSS:
        return "good"

    is_best = move == before.best.moves[0]
    others = [x.win_for(white) for x in before.lines if x.moves[0] != move]
    next_best = max(others, default=0.0)
    if win_after >= 50 and next_best < 90 and is_sacrifice(board, move):
        return "brilliant"
    obvious = motifs.captured_value(board, move) and motifs.exchange_gain(board, move) >= 1
    only_good = before.best.win_for(white) - next_best >= scoring.MISTAKE_LOSS
    simple = obvious or board.is_check() or _is_recapture(board, move)
    if is_best and only_good and not simple:
        return "great"
    return "best" if is_best else "excellent"


def is_sacrifice(board: chess.Board, move: chess.Move) -> bool:
    """Whether the move lets the opponent win at least two pawns' worth of material.

    Pieces that could already be taken before the move don't count, unless the
    moved piece is the one being given up.
    """
    after = board.copy(stack=False)
    after.push(move)
    gained = motifs.captured_value(board, move)
    if move.promotion:
        return False
    offered = 0
    for capture in after.generate_legal_captures():
        target = capture.to_square
        if motifs.value(after, target) < 3:
            continue
        if target != move.to_square and _can_be_won(board, target):
            continue
        offered = max(offered, motifs.exchange_gain(after, capture))
    return offered - gained >= 2


def _can_be_won(board: chess.Board, square: int) -> bool:
    if board.is_check():
        return False
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    captures = passed.generate_legal_captures(to_mask=chess.BB_SQUARES[square])
    return any(motifs.exchange_gain(passed, m) >= 1 for m in captures)


def _is_recapture(board: chess.Board, move: chess.Move) -> bool:
    return bool(
        board.move_stack
        and board.is_capture(move)
        and board.peek()
        and board.peek().to_square == move.to_square
    )


def _was_already_threatened(board: chess.Board, reply: chess.Move) -> bool:
    """Whether the opponent's reply would have won material even before the move."""
    if board.is_check():
        return False
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return (
        reply in passed.legal_moves
        and motifs.captured_value(passed, reply) >= 1
        and motifs.exchange_gain(passed, reply) >= 2
    )


def _positional_theme(board, after, best, after_eval, white, phase) -> str | None:
    """Compares positions four plies on, so both lines have had a chance to settle."""
    reply = after_eval.best.moves if after_eval.best else ()
    played_end = motifs.play(after, reply[:4])[-1]
    best_end = motifs.play(board, best.moves[:5])[-1]
    return positional.compare(played_end, best_end, white, phase)


def _key_moments(records: list[dict], user_color: str | None) -> list[int]:
    """Plies worth stopping at: the costliest errors and the finest moves."""

    def weight(r):
        if r["class"] == "brilliant":
            return 40
        if r["class"] == "great":
            return 12
        return r["loss"] if r["class"] in ("mistake", "miss", "blunder") else 0

    pool = [r for r in records if user_color in (None, r["color"]) and weight(r)]
    pool.sort(key=lambda r: (-weight(r), r["ply"]))
    return sorted(r["ply"] for r in pool[:MAX_KEY_MOMENTS])


def _comment(r: dict, user_color: str | None) -> str:
    """One to three sentences on a move, built only from what the analysis found."""
    mine = r["color"] == user_color
    if user_color is None:
        who, other = ("White", "Black") if r["color"] == "white" else ("Black", "White")
        whose = who + "'s"
    else:
        who, other = ("You", "your opponent") if mine else ("Your opponent", "you")
        whose = "your" if mine else "their"
    kind, best = r["class"], r["best"]
    chances = f"{whose} winning chances"
    chances = chances[0].upper() + chances[1:]
    drop = f"{chances} went from {r['win_before']:.0f}% to {r['win_after']:.0f}%."

    if r["san"].endswith("#"):
        return "Checkmate."
    if kind == "forced":
        return "The only legal move."
    if kind == "book":
        return "A known opening move."
    if kind in ("brilliant", "great", "best", "excellent", "good"):
        start = {
            "brilliant": "A sound sacrifice, and the position holds up.",
            "great": "The only move that keeps the position. Everything else is clearly worse.",
            "best": "The engine's first choice.",
            "excellent": f"Nearly as good as {best}.",
            "good": f"Fine, though {best} was a little better." if best else "Fine.",
        }[kind]
        if r["found"]:
            start += f" {r['found'][0]['text']}."
        return start

    parts = []
    missed = r["missed"][0]["text"] if r["missed"] else None
    allowed = next((m["text"] for m in r["allowed"] if m["key"] != "ignored_threat"), None)
    ignored = any(m["key"] == "ignored_threat" for m in r["allowed"])
    if kind == "miss":
        lead = other[0].upper() + other[1:]
        parts.append(f"{lead} had just slipped, and this lets the chance go.")
    if allowed and (r["win_after"] < 50 or not missed):
        parts.append(f"This allows a strong reply: {allowed}.")
        if ignored:
            parts.append("That threat was already on the board.")
        parts.append(f"{best} was better.")
    elif missed:
        parts.append(f"{who} had something better: {missed}.")
    elif r["positional"]:
        effect = positional.TEXTS[r["positional"]].format(whose=whose)
        parts.append(f"Compared with {best}, this {effect}.")
    else:
        parts.append(f"{best} was better.")
    parts.append(drop)
    return " ".join(parts)
