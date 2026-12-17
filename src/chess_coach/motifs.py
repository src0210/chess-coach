"""Names the tactics in an engine line: forks, pins, overloaded pieces and so on.

Every detector looks at a concrete line, and a motif is only reported if the line
actually wins material or mates. Written from scratch for this project; the theme
names follow the common ones used by puzzle sites.
"""

from dataclasses import dataclass

import chess

VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)

# key -> (name, what to practise)
THEMES = {
    "mate_in_one": ("Mate in one", "Before every move, check whether any check is mate."),
    "back_rank": ("Back-rank mate", "Give your king an escape square, and watch theirs."),
    "mating_net": ("Mating nets", "Look at every check and follow each one to the end."),
    "hanging_piece": ("Hanging pieces", "Before you move, count attackers and defenders."),
    "fork": ("Forks and double attacks", "Look for one move that hits two targets."),
    "pin": ("Pins", "Look for pieces lined up in front of a king or queen."),
    "skewer": ("Skewers", "Look for a valuable piece with another behind it."),
    "discovered_attack": (
        "Discovered attacks",
        "Check what a piece uncovers when it moves off a line.",
    ),
    "overloaded": ("Overloaded pieces", "Ask what each defender guards. Two jobs is too many."),
    "removed_defender": (
        "Removing the defender",
        "If a piece is defended once, see if you can take or chase the defender.",
    ),
    "trapped_piece": ("Trapped pieces", "Check that your pieces can always retreat."),
    "promotion": ("Passed pawns and promotion", "Count the race before pushing or trading."),
    "calculation": (
        "Longer calculations",
        "Follow each check and capture to the end before you decide.",
    ),
}


@dataclass(frozen=True)
class Motif:
    key: str
    text: str  # e.g. "Nc7+ forks the king on e8 and the rook on a8"
    squares: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"key": self.key, "text": self.text, "squares": list(self.squares)}


def value(board: chess.Board, square: int) -> int:
    kind = board.piece_type_at(square)
    return VALUES[kind] if kind else 0


def piece_on(board: chess.Board, square: int) -> str:
    return f"{chess.piece_name(board.piece_type_at(square))} on {chess.square_name(square)}"


def captured_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return 1
    return value(board, move.to_square) if board.is_capture(move) else 0


def is_recapture(board: chess.Board, move: chess.Move) -> bool:
    """Whether the move takes back on the square where something was just taken."""
    if not board.move_stack or board.peek().to_square != move.to_square:
        return False
    earlier = board.copy()
    last = earlier.pop()
    return earlier.is_capture(last) and board.is_capture(move)


def exchange_gain(board: chess.Board, move: chess.Move) -> int:
    """Material the mover nets if both sides keep capturing on the target square."""
    gain = captured_value(board, move)
    if move.promotion:
        gain += VALUES[move.promotion] - 1
    board.push(move)
    gain -= _best_recapture(board, move.to_square)
    board.pop()
    return gain


def _best_recapture(board: chess.Board, square: int) -> int:
    captures = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if not captures:
        return 0
    cheapest = min(captures, key=lambda m: value(board, m.from_square))
    return max(0, exchange_gain(board, cheapest))


def best_capture(board: chess.Board) -> tuple[int, chess.Move | None]:
    """The most material the side to move can win by a capture, and the move."""
    best, best_move = 0, None
    for move in board.generate_legal_captures():
        gain = exchange_gain(board, move)
        if gain > best:
            best, best_move = gain, move
    return best, best_move


def material(board: chess.Board, color: bool) -> int:
    """Material balance from `color`'s side, in pawns."""
    total = 0
    for kind in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        count = len(board.pieces(kind, color)) - len(board.pieces(kind, not color))
        total += VALUES[kind] * count
    return total


def play(board: chess.Board, moves) -> list[chess.Board]:
    """The position before each move, plus the final one."""
    boards = [board.copy(stack=False)]
    for move in moves:
        following = boards[-1].copy(stack=False)
        following.push(move)
        boards.append(following)
    return boards


def line_gain(boards: list[chess.Board], color: bool) -> int:
    """Material `color` wins over a line, after any exchange left hanging at its end."""
    last = boards[-1]
    gain = material(last, color) - material(boards[0], color)
    if last.turn != color:
        gain -= best_capture(last)[0]
    return gain


def find_motifs(board: chess.Board, moves, mate: int | None = None, paid: int = 0) -> list[Motif]:
    """Tactics that the side to move carries out in `moves`.

    `mate` is the number of moves in which that side mates, if it does. `paid` is
    what that side just lost to a capture, so that simply taking back isn't a win.
    """
    moves = list(moves)
    if not moves:
        return []
    us = board.turn
    boards = play(board, moves)
    sans = [b.san(m) for b, m in zip(boards, moves)]
    found: dict[str, Motif] = {}

    def add(motif: Motif | None) -> None:
        if motif:
            found.setdefault(motif.key, motif)

    if mate is not None and mate > 0:
        final = boards[-1]
        if mate == 1:
            add(Motif("mate_in_one", f"{sans[0]} is checkmate"))
        if final.is_checkmate() and _is_back_rank(final):
            king = final.king(not us)
            add(
                Motif(
                    "back_rank",
                    f"{sans[-1]} mates on the back rank",
                    (chess.square_name(king),),
                )
            )
        if mate > 1:
            add(Motif("mating_net", f"{sans[0]} forces mate in {mate}"))
        if mate == 1:
            return list(found.values())

    gain = line_gain(boards, us)
    if gain < 1 and mate is None:
        return []

    if gain >= 2 or mate is not None:
        for i in range(0, min(len(moves), 5), 2):
            for detector in (
                _fork,
                _discovered,
                _pin_or_skewer,
                _overloaded,
                _removed_defender,
                _trapped,
            ):
                add(detector(boards, moves, sans, i))
    add(_hanging(boards, moves, sans, paid, only_if_undefended=bool(found)))
    for i in range(0, len(moves), 2):
        if moves[i].promotion and gain >= 2:
            text = f"{sans[i]} promotes" if i == 0 else f"{sans[0]} leads to {sans[i]}"
            add(Motif("promotion", text, (chess.square_name(moves[i].to_square),)))
            break
    if not found and gain - paid >= 2:
        add(Motif("calculation", f"{sans[0]} starts a sequence that wins material"))
    return list(found.values())


def _hanging(boards, moves, sans, paid: int, only_if_undefended: bool) -> Motif | None:
    """The first move simply takes something that was not defended well enough."""
    board, move = boards[0], moves[0]
    taken = captured_value(board, move)
    if not taken or board.is_en_passant(move) or move.promotion:
        return None
    gain = exchange_gain(board, move) - paid
    undefended = gain == taken - paid
    if gain < 1 or (only_if_undefended and not undefended):
        return None
    if taken < 3 and not undefended:
        return None
    text = f"{sans[0]} wins the {piece_on(board, move.to_square)}"
    return Motif("hanging_piece", text, _names([move.to_square]))


def _is_back_rank(board: chess.Board) -> bool:
    loser = board.turn
    king = board.king(loser)
    rank = 0 if loser == chess.WHITE else 7
    if chess.square_rank(king) != rank:
        return False
    heavy = [
        s
        for s in board.checkers()
        if chess.square_rank(s) == rank and board.piece_type_at(s) in (chess.ROOK, chess.QUEEN)
    ]
    ahead = [s for s in board.attacks(king) if chess.square_rank(s) != rank]
    walled_in = sum(board.color_at(s) == loser for s in ahead)
    return bool(heavy) and walled_in == len(ahead)


def _captures_later(moves, i: int, square: int, by: int | None = None) -> bool:
    """Whether the attacker takes on `square` in its next two moves (with piece `by`)."""
    return any(
        moves[j].to_square == square and (by is None or moves[j].from_square == by)
        for j in range(i + 2, min(i + 5, len(moves)), 2)
    )


def _is_lost(moves, i: int, square: int) -> bool:
    """Whether the piece on `square` is taken in the attacker's next two moves.

    Follows the piece if it moves: a doomed piece often grabs something first.
    """
    where = square
    for j in range(i + 1, min(i + 5, len(moves))):
        ours = (j - i) % 2 == 0
        if ours and moves[j].to_square == where:
            return True
        if not ours and moves[j].from_square == where:
            where = moves[j].to_square
    return False


def _is_target(board: chess.Board, square: int, attacker_value: int) -> bool:
    """Worth attacking: the king, something dearer, or an undefended piece."""
    worth = value(board, square)
    if worth == 1:
        return False
    owner = board.color_at(square)
    return worth > attacker_value or not board.attackers(owner, square)


def _is_safe(after: chess.Board, square: int) -> bool:
    """Whether the opponent, to move, cannot win the piece on `square`."""
    captures = after.generate_legal_captures(to_mask=chess.BB_SQUARES[square])
    return all(exchange_gain(after, m) <= 0 for m in captures)


def _fork(boards, moves, sans, i) -> Motif | None:
    after, to = boards[i + 1], moves[i].to_square
    if after.is_checkmate():
        return None
    us = boards[i].turn
    worth = value(after, to)
    targets = [
        s
        for s in after.attacks(to)
        if after.color_at(s) == (not us) and _is_target(after, s, worth)
    ]
    if len(targets) < 2 or not _is_safe(after, to):
        return None
    if i + 1 < len(moves):
        if moves[i + 1].to_square == to:
            # The attacker is taken. That is a trade, unless a dearer target had to do it.
            taker = moves[i + 1].from_square
            retaken = i + 2 < len(moves) and moves[i + 2].to_square == to
            if taker not in targets or value(after, taker) <= worth or not retaken:
                return None
        elif not any(
            _captures_later(moves, i, s, by=to)
            or (value(after, s) > worth and _is_lost(moves, i, s))
            for s in targets
        ):
            return None
    targets.sort(key=lambda s: -value(after, s))
    names = [f"the {piece_on(after, s)}" for s in targets[:3]]
    listed = ", ".join(names[:-1]) + " and " + names[-1]
    return Motif("fork", f"{sans[i]} hits {listed}", _names([to, *targets[:3]]))


def _discovered(boards, moves, sans, i) -> Motif | None:
    before, after, move = boards[i], boards[i + 1], moves[i]
    us = before.turn
    if before.is_castling(move):
        return None
    for kind in SLIDERS:
        for slider in after.pieces(kind, us):
            if motif := _uncovered(before, after, moves, sans, i, slider):
                return motif
    return None


def _uncovered(before, after, moves, sans, i, slider) -> Motif | None:
    move = moves[i]
    if slider == move.to_square:
        return None
    for target in after.attacks(slider) & ~before.attacks(slider):
        if after.color_at(target) != after.turn:
            continue
        if not chess.BB_SQUARES[move.from_square] & chess.between(slider, target):
            continue
        if not _is_target(after, target, value(after, slider)):
            continue
        is_king = after.piece_type_at(target) == chess.KING
        if is_king or _captures_later(moves, i, target, by=slider):
            text = (
                f"{sans[i]} uncovers an attack by the {piece_on(after, slider)} "
                f"on the {piece_on(after, target)}"
            )
            return Motif("discovered_attack", text, _names([slider, target]))
    return None


def _pin_or_skewer(boards, moves, sans, i) -> Motif | None:
    after, to = boards[i + 1], moves[i].to_square
    them = after.turn
    # Landing on a square whose guard is pinned and so cannot take back.
    for defender in after.attackers(them, to):
        if after.is_pinned(them, defender) and to not in after.pin(them, defender):
            text = f"{sans[i]} works because the {piece_on(after, defender)} is pinned to the king"
            return Motif("pin", text, _names([defender, to]))
    # Piling up on a piece that is pinned and so cannot run.
    for target in after.attacks(to):
        if (
            after.color_at(target) == them
            and value(after, target) >= 3
            and after.is_pinned(them, target)
            and _captures_later(moves, i, target)
        ):
            text = f"{sans[i]} attacks the {piece_on(after, target)}, which is pinned to the king"
            return Motif("pin", text, _names([to, target]))
    if after.piece_type_at(to) not in SLIDERS:
        return None
    for front in after.attacks(to):
        if after.color_at(front) != them or value(after, front) == 1:
            continue
        behind = _piece_behind(after, to, front)
        if behind is None or after.color_at(behind) != them or value(after, behind) == 1:
            continue
        near, far = value(after, front), value(after, behind)
        if far > near and _captures_later(moves, i, front):
            text = f"{sans[i]} pins the {piece_on(after, front)} to the {piece_on(after, behind)}"
            return Motif("pin", text, _names([to, front, behind]))
        if near > far and near > value(after, to) and _captures_later(moves, i, behind, by=to):
            text = (
                f"{sans[i]} attacks the {piece_on(after, front)}, "
                f"with the {piece_on(after, behind)} behind it"
            )
            return Motif("skewer", text, _names([to, front, behind]))
    return None


def _piece_behind(board: chess.Board, slider: int, front: int) -> int | None:
    """The next piece on the line from `slider` through `front`."""
    ray = chess.SquareSet(chess.ray(slider, front))
    beyond = [
        s
        for s in ray
        if s not in (slider, front) and front in chess.SquareSet(chess.between(slider, s))
    ]
    occupied = [s for s in beyond if board.piece_at(s)]
    return min(occupied, key=lambda s: chess.square_distance(front, s), default=None)


def _overloaded(boards, moves, sans, i) -> Motif | None:
    """We take one thing, its defender recaptures, and we take the other it guarded."""
    if i + 2 >= len(moves):
        return None
    before, after = boards[i], boards[i + 1]
    first, reply, second = moves[i], moves[i + 1], moves[i + 2]
    if reply.to_square != first.to_square or not boards[i + 1].is_capture(reply):
        return None
    defender = reply.from_square
    target = second.to_square
    if target == first.to_square or after.piece_type_at(defender) == chess.PAWN:
        return None
    then = boards[i + 2]
    if then.is_checkmate() or boards[i + 3].is_checkmate():
        wins_second = target in after.attacks(defender)
    else:
        wins_second = (
            then.is_capture(second)
            and target in after.attacks(defender)
            and len(after.attackers(after.turn, target)) == 1
            and exchange_gain(then, second) >= 1
        )
    if not wins_second:
        return None
    who = piece_on(before, defender)
    if before.is_capture(first):
        jobs = f"{chess.square_name(first.to_square)} and {chess.square_name(target)}"
        text = f"{sans[i]} overloads the {who}, which has to guard both {jobs}"
    else:
        text = f"{sans[i]} drags the {who} away from guarding {chess.square_name(target)}"
    return Motif("overloaded", text, _names([defender, first.to_square, target]))


def _removed_defender(boards, moves, sans, i) -> Motif | None:
    """We take a defender, then take what it was guarding."""
    if i + 2 >= len(moves):
        return None
    before, then = boards[i], boards[i + 2]
    first, second = moves[i], moves[i + 2]
    defender, target = first.to_square, second.to_square
    if not before.is_capture(first) or before.is_en_passant(first) or target == defender:
        return None
    if moves[i + 1].from_square == target or not then.is_capture(second):
        return None
    them = not before.turn
    guarded = (
        before.color_at(target) == them
        and value(before, target) >= 3
        and list(before.attackers(them, target)) == [defender]
    )
    if not guarded or exchange_gain(then, second) < 1:
        return None
    text = f"{sans[i]} takes the only defender of the {piece_on(before, target)}"
    return Motif("removed_defender", text, _names([defender, target]))


def _trapped(boards, moves, sans, i) -> Motif | None:
    """An attacked piece is lost because every square it can reach is covered."""
    after = boards[i + 1]
    them = after.turn
    if after.is_check() or boards[i].piece_type_at(moves[i].from_square) == chess.KING:
        return None
    for target in chess.SquareSet(after.occupied_co[them]):
        if after.piece_type_at(target) in (chess.PAWN, chess.KING):
            continue
        if after.is_pinned(them, target):
            continue
        if not _is_lost(moves, i, target) or not _is_winnable(after, target):
            continue
        if _is_winnable(boards[i], target):
            continue  # it was already lost before this move
        escapes = [m for m in after.legal_moves if m.from_square == target]
        if all(_loses_piece(after, m) for m in escapes):
            text = f"{sans[i]} traps the {piece_on(after, target)}"
            return Motif("trapped_piece", text, _names([target]))
    return None


def _is_winnable(board: chess.Board, target: int) -> bool:
    """Whether the side not owning `target` wins material by taking it."""
    probe = board.copy(stack=False)
    probe.turn = not board.color_at(target)
    probe.ep_square = None
    captures = probe.generate_legal_captures(to_mask=chess.BB_SQUARES[target])
    return any(exchange_gain(probe, m) >= 1 for m in captures)


def _loses_piece(board: chess.Board, move: chess.Move) -> bool:
    gained = captured_value(board, move)
    board.push(move)
    captures = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))
    lost = max((exchange_gain(board, m) for m in captures), default=0)
    board.pop()
    return lost - gained >= 1


def _names(squares) -> tuple[str, ...]:
    return tuple(chess.square_name(s) for s in squares)
