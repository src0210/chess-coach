"""Reviews one game: rates every move, names the tactics and picks key moments.

`review_game` takes a python-chess game and returns a plain dict that is ready for
JSON. docs/api.md describes the shape.
"""

import io
from collections import Counter
from statistics import fmean

import chess
import chess.pgn

from chess_coach import commentary, elo, motifs, openings, positional, scale, scoring, story
from chess_coach.commentary import Narrator
from chess_coach.engine import EnginePool, Evaluation, Line

REVIEW_VERSION = 3
TRICKY_MARGIN = 5.0  # a best move this far ahead of the next one is easy to get wrong

# Best to worst, as shown in summaries.
CLASSES = (
    "brilliant",
    "great",
    "tricky",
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


# Which skills to learn first, roughly by the rating at which people start to need them.
LEVELS = {
    "beginner": (
        "hanging_piece", "mate_in_one", "ignored_threat", "development", "king_safety", "fork",
        "back_rank",
    ),
    "intermediate": (
        "pin", "skewer", "discovered_attack", "trapped_piece", "mating_net", "removed_defender",
        "promotion", "activity",
    ),
    "advanced": ("overloaded", "calculation", "pawn_structure", "passed_pawns"),
}  # fmt: skip
LEVEL_OF = {key: level for level, keys in LEVELS.items() for key in keys}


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
    opening, book_until, names = _opening(boards)
    narrator = Narrator(user_color, seed=sum(m.to_square for m in moves))

    records = []
    for i, move in enumerate(moves):
        records.append(
            _review_move(
                i, move, boards, evaluations, records, i < book_until, narrator, names.get(i + 1)
            )
        )

    white_cp = [e.capped_cp for e in evaluations]
    white_win = [scoring.win_percent(cp) for cp in white_cp]
    players = {}
    for color in ("white", "black"):
        white = color == "white"
        own = [r for r in records if r["color"] == color]
        rated = [r["rating"] for r in own if r["rating"] is not None]
        estimate = score = None
        if len(own) >= elo.MIN_MOVES:
            score = elo.game_score(elo.features(white_cp, white, speed, white_first))
            level = _known_rating(game.headers, color, speed)
            estimate = elo.combine([score], level=level).to_dict()
        accuracy = scoring.game_accuracy(white_win, white, white_first)
        counts = Counter(r["class"] for r in own)
        players[color] = {
            "name": game.headers.get(color.capitalize(), "?"),
            "accuracy": None if accuracy is None else round(accuracy, 1),
            "move_rating": round(fmean(rated), 1) if rated else None,
            "game_rating": scoring.game_rating([(r["class"], r["loss"]) for r in own]),
            "elo": estimate,
            "elo_score": score,
            "counts": {c: counts[c] for c in CLASSES},
            "phases": _phases(own),
        }

    greeting, farewell = _coach_words(game, records, boards, players, opening, user_color)
    return {
        "version": REVIEW_VERSION,
        "greeting": greeting,
        "farewell": farewell,
        "user_color": user_color,
        "result": game.headers.get("Result", "*"),
        "speed": speed,
        "opening": opening,
        "players": players,
        "key_moments": story.key_moments(records, boards, white_win, opening, user_color),
        "positions": [position_to_dict(b, e) for b, e in zip(boards, evaluations, strict=True)],
        "moves": records,
    }


def _known_rating(headers, color: str, speed: str) -> float | None:
    """The rating in the PGN, on our scale. Expected strength is the fairest start."""
    text = headers.get(f"{color.capitalize()}Elo", "")
    if not text.isdigit() or int(text) < scale.LOWEST:
        return None
    if "lichess" in headers.get("Site", "").lower():
        return scale.from_lichess(int(text), speed)
    return float(text)


def _coach_words(game, records, boards, players, opening, user_color) -> tuple[str, str]:
    names = Narrator(user_color).names(user_color or "white")
    name = opening["name"] if opening else None
    finish = story.ending(boards[-1])
    count = (len(records) + 1) // 2
    if user_color is None:
        return commentary.greeting(names, None, count, name), finish or "That's the game."
    opponent = players["black" if user_color == "white" else "white"]["name"]
    result = game.headers.get("Result", "*")
    score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(result)
    if score is not None and user_color == "black":
        score = 1 - score
    cost = Counter()
    for r in records:
        if r["color"] == user_color and r["class"] in ERRORS:
            keys = {m["key"] for m in r["missed"] + r["allowed"]} | {r["positional"]} - {None}
            for key in keys:
                cost[key] += r["loss"] / len(keys)
    worst = THEMES[cost.most_common(1)[0][0]][0] if cost else None
    side = players[user_color]
    return (
        commentary.greeting(names, opponent, count, name),
        commentary.farewell(side, score, opponent, worst, finish),
    )


def _opening(boards) -> tuple[dict | None, int, dict[int, str]]:
    """The opening, how many moves stayed in the book, and the names by ply."""
    named, last, names = None, 0, {}
    if boards[0].fen() != chess.STARTING_FEN:
        return None, 0, names
    for i, board in enumerate(boards[1:41], start=1):
        if not openings.is_book(board):
            continue
        last = i
        found = openings.name_of(board)
        if found and (named is None or found[1] != named["name"]):
            named = {"eco": found[0], "name": found[1], "ply": i}
            names[i] = found[1]
    return named, last, names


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


def judge_move(
    board: chess.Board, move: chess.Move, before: Evaluation, after: Evaluation, voice: str | None
) -> dict:
    """Reviews one move on its own, e.g. while exploring or during a game."""
    following = board.copy()
    following.push(move)
    in_book = openings.is_book(following)
    named = openings.name_of(following)
    seed = move.from_square + move.to_square
    record = _review_move(
        0,
        move,
        [board, following],
        [before, after],
        [],
        in_book,
        Narrator(voice, seed),
        named[1] if named else None,
    )
    record["position"] = position_to_dict(following, after)
    return record


def _review_move(i, move, boards, evaluations, earlier, in_book, narrator, opening=None) -> dict:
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
        "rating": scoring.move_rating(kind, loss),
        "accuracy": round(scoring.move_accuracy(loss), 1),
        "loss": round(loss, 1),
        "win_before": round(win_before, 1),
        "win_after": round(win_after, 1),
        "phase": phase,
        "best": board.san(best.moves[0]) if best else None,
        "best_uci": best.moves[0].uci() if best else None,
        "missed": [m.to_dict() for m in missed],
        "allowed": [m.to_dict() for m in allowed],
        "found": [m.to_dict() for m in found],
        "positional": position_theme,
    }
    record["comment"] = narrator.comment(record, board, move, opening)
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
        return "great"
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
    margin = before.best.win_for(white) - next_best
    simple = obvious or board.is_check() or motifs.is_recapture(board, move)
    if is_best and not simple and margin >= scoring.MISTAKE_LOSS:
        return "great"
    if is_best and not simple and margin >= TRICKY_MARGIN:
        return "tricky"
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
