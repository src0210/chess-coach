"""Compares two positions in plain positional terms.

Used when a move costs win chances without losing material: we look at where the
played move leads and where the best move leads, and name the biggest difference.
These are simple heuristics, so the wording stays careful.
"""

import chess

from chess_coach.motifs import VALUES

# key -> (name, what to practise)
THEMES = {
    "king_safety": ("King safety", "Castle early and keep the pawns in front of your king."),
    "development": ("Development", "Bring every piece out before moving one twice."),
    "pawn_structure": ("Pawn structure", "Avoid doubled and isolated pawns without a reason."),
    "passed_pawns": ("Passed pawns", "Push your own passed pawns and block theirs."),
    "activity": ("Piece activity", "Find your worst-placed piece and improve it."),
}

# How big a difference has to be to be worth mentioning.
THRESHOLDS = {
    "king_safety": 2.0,
    "development": 1.0,
    "pawn_structure": 1.0,
    "passed_pawns": 1.0,
    "activity": 6.0,
}

TEXTS = {
    "king_safety": "leaves {whose} king more exposed",
    "development": "falls behind in development",
    "pawn_structure": "leaves {whose} pawns weaker",
    "passed_pawns": "gives up ground in the passed-pawn race",
    "activity": "leaves {whose} pieces less active",
}


def phase_of(board: chess.Board) -> str:
    """opening, middlegame or endgame, by what is left on the board."""
    pieces = chess.popcount(board.occupied & ~board.pawns & ~board.kings)
    if pieces <= 6:
        return "endgame"
    home_white = board.occupied_co[chess.WHITE] & chess.BB_RANK_1
    home_black = board.occupied_co[chess.BLACK] & chess.BB_RANK_8
    undeveloped = min(chess.popcount(home_white), chess.popcount(home_black)) >= 4
    if pieces > 10 and board.fullmove_number <= 12 and undeveloped:
        return "opening"
    return "middlegame"


def _features(board: chess.Board, color: bool) -> dict[str, float]:
    return {
        "king_safety": _king_safety(board, color),
        "development": _development(board, color),
        "pawn_structure": -_weak_pawns(board, color),
        "passed_pawns": _passed_pawns(board, color),
        "activity": _activity(board, color),
    }


def _king_safety(board: chess.Board, color: bool) -> float:
    king = board.king(color)
    zone = board.attacks(king) | chess.SquareSet.from_square(king)
    attackers = set()
    for square in zone:
        attackers.update(board.attackers(not color, square))
    danger = sum(
        min(VALUES[board.piece_type_at(s)], 9) / 3
        for s in attackers
        if board.piece_type_at(s) not in (chess.PAWN, chess.KING)
    )
    shield = sum(board.piece_type_at(s) == chess.PAWN and board.color_at(s) == color for s in zone)
    return min(shield, 3) - danger


def _development(board: chess.Board, color: bool) -> float:
    home = chess.BB_RANK_1 if color else chess.BB_RANK_8
    minors = board.pieces_mask(chess.KNIGHT, color) | board.pieces_mask(chess.BISHOP, color)
    return -float(chess.popcount(minors & home))


def _weak_pawns(board: chess.Board, color: bool) -> float:
    files = [chess.square_file(s) for s in board.pieces(chess.PAWN, color)]
    doubled = len(files) - len(set(files))
    isolated = sum(f - 1 not in files and f + 1 not in files for f in files)
    return doubled + isolated


def _passed_pawns(board: chess.Board, color: bool) -> float:
    total = 0.0
    for square in board.pieces(chess.PAWN, color):
        if is_passed(board, square):
            rank = chess.square_rank(square)
            total += (rank if color else 7 - rank) / 3
    return total


def is_passed(board: chess.Board, square: int) -> bool:
    """Whether no enemy pawn can stop or take the pawn on `square`."""
    color = board.color_at(square)
    file, rank = chess.square_file(square), chess.square_rank(square)
    return not any(
        abs(chess.square_file(e) - file) <= 1
        and (chess.square_rank(e) > rank if color else chess.square_rank(e) < rank)
        for e in board.pieces(chess.PAWN, not color)
    )


def _activity(board: chess.Board, color: bool) -> float:
    own = chess.SquareSet(board.occupied_co[color])
    return float(
        sum(
            len(board.attacks(s) - own)
            for kind in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
            for s in board.pieces(kind, color)
        )
    )


def compare(played: chess.Board, best: chess.Board, color: bool, phase: str) -> str | None:
    """The theme where `played` is most behind `best` for `color`, if any stands out."""
    mine, ideal = _features(played, color), _features(best, color)
    theirs, theirs_ideal = _features(played, not color), _features(best, not color)
    gaps = {}
    for key, threshold in THRESHOLDS.items():
        if key == "development" and phase != "opening":
            continue
        if key == "king_safety" and phase == "endgame":
            continue
        gap = (ideal[key] - theirs_ideal[key]) - (mine[key] - theirs[key])
        gaps[key] = gap / threshold
    key = max(gaps, key=gaps.get)
    return key if gaps[key] >= 1 else None
