"""Playing against a bot: the rules around one game, kept apart from HTTP and storage."""

import random
from datetime import date

import chess

from chess_coach import bots

REASONS = {
    chess.Termination.CHECKMATE: "checkmate",
    chess.Termination.STALEMATE: "stalemate",
    chess.Termination.INSUFFICIENT_MATERIAL: "not enough pieces left to mate",
    chess.Termination.THREEFOLD_REPETITION: "the position came up three times",
    chess.Termination.FIVEFOLD_REPETITION: "the position came up five times",
    chess.Termination.FIFTY_MOVES: "fifty moves without progress",
    chess.Termination.SEVENTYFIVE_MOVES: "seventy-five moves without progress",
}


class IllegalMove(ValueError):
    pass


def board_of(moves: list[str]) -> chess.Board:
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    return board


def ending(board: chess.Board) -> tuple[str, str] | None:
    """(result, reason) if the game is over. Draws by repetition are automatic."""
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        if board.is_repetition(3):
            return "1/2-1/2", REASONS[chess.Termination.THREEFOLD_REPETITION]
        if board.is_fifty_moves():
            return "1/2-1/2", REASONS[chess.Termination.FIFTY_MOVES]
        return None
    return outcome.result(), REASONS[outcome.termination]


def play_move(board: chess.Board, uci: str) -> None:
    try:
        move = chess.Move.from_uci(uci)
    except ValueError as error:
        raise IllegalMove("That is not a move.") from error
    if move not in board.legal_moves:
        raise IllegalMove("That move is not legal here.")
    board.push(move)


def bot_reply(board: chess.Board, bot: bots.Bot, engine, rng=random) -> tuple[str, str | None]:
    """Plays the bot's move on the board. Returns it with anything the bot says."""
    move = bots.choose_move(board, bot, engine, rng)
    said = bots.remark(board, move, bot, rng)
    board.push(move)
    return move.uci(), said


def score_for(color: str, result: str) -> float:
    if result == "1/2-1/2":
        return 0.5
    return 1.0 if (result == "1-0") == (color == "white") else 0.0


def last_words(bot: bots.Bot, color: str, result: str) -> str:
    return bot.lines[{1.0: "lose", 0.5: "draw", 0.0: "win"}[score_for(color, result)]]


def headers(
    player: str, level: int | None, color: str, bot: bots.Bot, result: str, played_on: date
) -> dict:
    """PGN headers. `level` is the player's rating, if they have one yet."""
    sides = (player, bot.name) if color == "white" else (bot.name, player)
    ratings = (level or "?", bot.rating) if color == "white" else (bot.rating, level or "?")
    return {
        "Event": "Game against a bot",
        "White": sides[0],
        "Black": sides[1],
        "Result": result,
        "WhiteElo": str(ratings[0]),
        "BlackElo": str(ratings[1]),
        "Date": played_on.strftime("%Y.%m.%d"),
    }
