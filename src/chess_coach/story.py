"""Picks the moments that tell the story of a game.

A walk through the key moments should be enough to follow the whole game, so on top
of the good and bad moves it always has the start, the opening, the change to the
endgame and the finish, and it never leaves a long gap.
"""

import chess

from chess_coach import motifs
from chess_coach.commentary import Narrator, standing

MAX_GAP = 10  # half-moves between one moment and the next
ERRORS = {"mistake": "Mistake", "miss": "Missed chance", "blunder": "Blunder"}

QUIET = {  # titles for stops where nothing dramatic happens
    "opening": ["Getting developed", "Setting up"],
    "middlegame": ["The middlegame", "Manoeuvring", "Building up"],
    "endgame": ["The endgame", "Endgame play", "Pressing on"],
}


def key_moments(
    records: list[dict],
    boards: list[chess.Board],
    white_win: list[float],
    opening: dict | None,
    user_color: str | None,
) -> list[dict]:
    """[{"ply", "title", "text"}] in order. `text` says where the game stands."""
    total = len(records)
    narrator = Narrator(user_color)
    names = narrator.names(user_color or "white")
    titles = {0: "The start"}

    if opening and opening["ply"] < total:
        titles[opening["ply"]] = "The opening"
    for previous, record in zip(records, records[1:]):
        if record["phase"] == "endgame" and previous["phase"] != "endgame":
            titles.setdefault(previous["ply"], "Into the endgame")
            break
    titles.setdefault(total, "The finish")

    # The moves that mattered most. Longer games get more of them.
    budget = max(3, min(16, round(total / 8)))
    swings = sorted(
        (r for r in records if _weight(r, user_color) > 0),
        key=lambda r: (-_weight(r, user_color), r["ply"]),
    )
    for record in swings[:budget]:
        titles[record["ply"]] = _title(record, user_color)

    # Fill long gaps with the most eventful move in the middle of each.
    while gap := _longest_gap(titles):
        start, end = gap
        middle = records[start + 2 : end - 3] or records[start : end - 1]
        pick = max(middle, key=lambda r: (_interest(r, boards), -abs(2 * r["ply"] - start - end)))
        titles[pick["ply"]] = _event(pick, boards, narrator)

    moments = []
    for ply in sorted(titles):
        win = white_win[ply]
        own = win if (user_color or "white") == "white" else 100 - win
        text = standing(own, names)
        if ply == 0:
            text = "From the first move."
        elif opening and ply == opening["ply"]:
            text = f"{opening['name']}. {text}"
        elif ply == total:
            text = _ending(boards[-1]) or text
        moments.append({"ply": ply, "title": titles[ply], "text": text})
    return moments


def _weight(r: dict, user_color: str | None) -> float:
    """How much a move deserves a stop. The player's own moves count for more."""
    mine = user_color in (None, r["color"])
    special = {"brilliant": 40, "great": 14, "tricky": 7}
    if r["class"] in special:
        return special[r["class"]] * (1 if mine else 0.6)
    return r["loss"] * (1 if mine else 0.7) if r["class"] in ERRORS else 0


def _title(r: dict, user_color: str | None) -> str:
    if (r["win_before"] - 50) * (r["win_after"] - 50) < 0 and r["loss"] >= 15:
        return "Turning point"
    label = ERRORS.get(r["class"]) or f"{r['class'].capitalize()} move"
    if user_color and r["color"] != user_color:
        return f"Opponent: {label.lower()}"
    return label


def _longest_gap(titles: dict[int, str]) -> tuple[int, int] | None:
    plies = sorted(titles)
    start, end = max(zip(plies, plies[1:]), key=lambda p: p[1] - p[0], default=(0, 0))
    return (start, end) if end - start > MAX_GAP else None


def _interest(r: dict, boards: list[chess.Board]) -> float:
    board, move = boards[r["ply"] - 1], chess.Move.from_uci(r["uci"])
    score = r["loss"]
    if board.is_castling(move):
        score += 5
    if board.is_capture(move):
        score += motifs.captured_value(board, move)
    return score + (2 if "+" in r["san"] else 0)


def _event(r: dict, boards: list[chess.Board], narrator: Narrator) -> str:
    board, move = boards[r["ply"] - 1], chess.Move.from_uci(r["uci"])
    if board.is_castling(move):
        return "Castling"
    if board.is_capture(move):
        taken = board.piece_type_at(move.to_square) or chess.PAWN
        if taken == chess.QUEEN and board.piece_type_at(move.from_square) == chess.QUEEN:
            return "Queens meet"
        return f"A {chess.piece_name(taken)} is taken"
    if "+" in r["san"]:
        return "Check"
    return narrator.pick(r["phase"], QUIET[r["phase"]])


def _ending(board: chess.Board) -> str | None:
    if board.is_checkmate():
        return f"{'Black' if board.turn else 'White'} wins by checkmate."
    if board.is_stalemate():
        return "Stalemate: a draw."
    if board.is_insufficient_material():
        return "Neither side can mate: a draw."
    return None
