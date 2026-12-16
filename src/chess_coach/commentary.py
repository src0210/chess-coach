"""Writes the coach's comment for each move.

Every sentence is built from facts about the position, then phrased in one of
several ways. The narrator works through the phrasings in turn, so a game doesn't
repeat itself, and the same game always reads the same way.
"""

from collections import Counter

import chess

from chess_coach import motifs, positional

CENTRE = (chess.D4, chess.E4, chess.D5, chess.E5)

VERDICTS = {
    "best": [
        "The engine's first choice.",
        "Exactly what the position asked for.",
        "Nothing better here.",
        "Spot on.",
        "The strongest move on the board.",
        "Well judged.",
        "Right at the top of the list.",
        "Hard to improve on.",
    ],
    "excellent": [
        "Nearly as good as {best}.",
        "Almost nothing between this and {best}.",
        "A strong alternative to {best}.",
        "{best} was the engine's pick, but this does the job too.",
        "Just a whisker behind {best}.",
    ],
    "good": [
        "Fine, though {best} was a little better.",
        "Playable. {best} had slightly more to it.",
        "A reasonable move, with {best} a touch stronger.",
        "Nothing wrong with this, but {best} asked more of the opponent.",
        "Solid enough. {best} was the sharper choice.",
    ],
    "tricky": [
        "Easy to miss, and the alternatives were worse.",
        "A precise choice: other moves would have given something away.",
        "The careful move in a position with several wrong turns.",
    ],
    "great": [
        "The only move that keeps the position together.",
        "Everything else was clearly worse. Well found.",
        "A move you have to see, because nothing else works.",
        "One good move here, and this is it.",
    ],
    "brilliant": [
        "A sound sacrifice, and the position holds up.",
        "Gives up material for something better. Superb.",
        "A real sacrifice, and it works.",
    ],
    "book": [
        "A known move here.",
        "Still following established theory.",
        "Well-trodden ground so far.",
        "Plenty of games have gone this way.",
        "All familiar opening play.",
        "Nothing out of the ordinary yet.",
        "Straight from the opening books.",
    ],
    "forced": [
        "The only legal move.",
        "No choice here.",
        "Forced: there was nothing else to play.",
    ],
}
LEADS = {
    "allowed": [
        "This allows a strong reply: {x}.",
        "The trouble is the answer: {x}.",
        "It runs into a problem, because {x}.",
        "The opponent now has a shot: {x}.",
    ],
    "missed": [
        "{who} had something better: {x}.",
        "There was a chance here: {x}.",
        "A tactic went by: {x}.",
        "Look again at the position before this move: {x}.",
    ],
    "better": [
        "{best} was better.",
        "{best} was the move.",
        "The engine wanted {best}.",
        "{best} would have held on to more.",
    ],
    "positional": [
        "Compared with {best}, this {effect}.",
        "No tactic here, but this {effect}. {best} avoids that.",
        "The quiet cost: this {effect}. {best} was better.",
    ],
    "miss": [
        "{other} had just slipped, and this lets the chance go.",
        "The last move was a mistake, but this doesn't punish it.",
        "A chance had just opened up, and this closes it again.",
    ],
    "drop": [
        "{whose} winning chances went from {a}% to {b}%.",
        "That took {whose_} winning chances from {a}% to {b}%.",
        "The cost: {a}% winning chances down to {b}%.",
    ],
    "threat": [
        "That threat was already on the board.",
        "The warning signs were there a move earlier.",
    ],
}


class Narrator:
    """Holds the voice ("you" or "White") and remembers which phrasings were used."""

    def __init__(self, user_color: str | None = None, seed: int = 0):
        self.user_color = user_color
        self._used = Counter()
        self._seed = seed

    def pick(self, key: str, options: list[str]) -> str:
        choice = options[(self._seed + self._used[key]) % len(options)]
        self._used[key] += 1
        return choice

    def names(self, color: str) -> dict[str, str]:
        """How to refer to the side that moved, and to the other one."""
        if self.user_color is None:
            who, other = ("White", "Black") if color == "white" else ("Black", "White")
            return {"who": who, "other": other, "whose": who + "'s", "whose_": who + "'s"}
        if color == self.user_color:
            return {"who": "You", "other": "Your opponent", "whose": "Your", "whose_": "your"}
        return {"who": "Your opponent", "other": "You", "whose": "Their", "whose_": "their"}

    def comment(
        self, record: dict, board: chess.Board, move: chess.Move, opening: str | None = None
    ) -> str:
        """`opening` is set when this move reaches a newly named opening."""
        kind, best = record["class"], record["best"]
        if record["san"].endswith("#"):
            return self.pick("mate", ["Checkmate.", "And that is checkmate.", "Mate. Game over."])
        if kind == "forced":
            return self.pick(kind, VERDICTS[kind])
        idea = self.idea(board, move)
        if kind == "book":
            if opening:
                named = self.pick(
                    "opening",
                    ["This is the {}.", "That makes it the {}.", "We have reached the {}."],
                )
                return f"{idea} {named.format(opening)}".strip()
            return idea or self.pick(kind, VERDICTS[kind])
        if kind in VERDICTS:
            verdict = self.pick(kind, VERDICTS[kind]).format(best=best) if best else ""
            if record["found"]:
                return f"{verdict} {record['found'][0]['text']}."
            # The special moves speak for themselves.
            parts = [verdict] if kind in ("brilliant", "great", "tricky") else [idea, verdict]
            return " ".join(p for p in parts if p) or "Nothing was at stake here."
        return self._error(record)

    def _error(self, r: dict) -> str:
        names = self.names(r["color"])
        best = r["best"]
        parts = []
        if r["class"] == "miss":
            parts.append(self.pick("miss", LEADS["miss"]).format(**names))
        missed = r["missed"][0]["text"] if r["missed"] else None
        allowed = next((m["text"] for m in r["allowed"] if m["key"] != "ignored_threat"), None)
        if allowed and (r["win_after"] < 50 or not missed):
            parts.append(self.pick("allowed", LEADS["allowed"]).format(x=allowed))
            if any(m["key"] == "ignored_threat" for m in r["allowed"]):
                parts.append(self.pick("threat", LEADS["threat"]))
            parts.append(self.pick("better", LEADS["better"]).format(best=best))
        elif missed:
            parts.append(self.pick("missed", LEADS["missed"]).format(x=missed, **names))
        elif r["positional"]:
            effect = positional.TEXTS[r["positional"]].format(whose=names["whose_"])
            parts.append(
                self.pick("positional", LEADS["positional"]).format(best=best, effect=effect)
            )
        else:
            parts.append(self.pick("better", LEADS["better"]).format(best=best))
        parts.append(
            self.pick("drop", LEADS["drop"]).format(
                a=round(r["win_before"]), b=round(r["win_after"]), **names
            )
        )
        return " ".join(parts)

    def idea(self, board: chess.Board, move: chess.Move) -> str:
        """What the move does, in a sentence. Empty if nothing simple describes it."""
        us = board.turn
        piece = board.piece_type_at(move.from_square)
        name = chess.piece_name(piece)
        to = chess.square_name(move.to_square)
        after = board.copy(stack=False)
        after.push(move)

        if board.is_castling(move):
            side = "kingside" if board.is_kingside_castling(move) else "queenside"
            options = [
                f"Castles {side}, tucking the king away.",
                f"The king goes to safety on the {side}, and a rook joins in.",
            ]
            return self.pick("castle", options)
        if move.promotion:
            return f"The pawn becomes a {chess.piece_name(move.promotion)}."
        if board.is_capture(move):
            taken = board.piece_type_at(move.to_square) or chess.PAWN
            target = chess.piece_name(taken)
            if motifs.is_recapture(board, move):
                options = [f"Takes back on {to}.", f"Recaptures with the {name}."]
                return self.pick("recapture", options)
            if taken == piece and after.attackers(not us, move.to_square):
                options = [f"Offers a trade of {target}s on {to}.", f"Looks to swap {target}s."]
                return self.pick("trade", options)
            return self.pick(
                "capture", [f"Takes the {target} on {to}.", f"Picks off the {target}."]
            )
        if after.is_check():
            options = [f"Check from the {name}.", f"Puts the king in check from {to}."]
            return self.pick("check", options)

        attacked = [
            s
            for s in after.attacks(move.to_square)
            if after.color_at(s) == (not us)
            and after.piece_type_at(s) not in (chess.PAWN, chess.KING)
            and (
                motifs.value(after, s) > motifs.value(after, move.to_square)
                or not after.attackers(not us, s)
            )
        ]
        if attacked:
            target = motifs.piece_on(after, max(attacked, key=lambda s: motifs.value(after, s)))
            options = [f"Hits the {target}.", f"Goes after the {target}.", f"Attacks the {target}."]
            return self.pick("attack", options)
        home = chess.BB_RANK_1 if us else chess.BB_RANK_8
        if piece in (chess.KNIGHT, chess.BISHOP) and chess.BB_SQUARES[move.from_square] & home:
            centre = [chess.square_name(s) for s in CENTRE if s in after.attacks(move.to_square)]
            watching = f", watching {' and '.join(centre[:2])}" if centre else ""
            options = [
                f"Develops the {name} to {to}{watching}.",
                f"The {name} comes out to {to}{watching}.",
                f"Brings the {name} into play{watching}.",
            ]
            return self.pick("develop", options)
        if piece == chess.PAWN:
            return self._pawn_idea(board, after, move, to)
        if (
            piece == chess.ROOK
            and not after.pieces_mask(chess.PAWN, us)
            & chess.BB_FILES[chess.square_file(move.to_square)]
        ):
            if chess.square_file(move.from_square) != chess.square_file(move.to_square):
                options = [f"Puts a rook on the {to[0]}-file, which is clear of its own pawns."]
                return self.pick("rook", options + [f"The rook takes up the {to[0]}-file."])
        if piece == chess.KING and positional.phase_of(board) == "endgame":
            options = ["The king steps up to help.", "In the endgame the king is a fighting piece."]
            return self.pick("king", options)
        if board.attackers(not us, move.from_square) and motifs.value(board, move.from_square) > 1:
            return self.pick("retreat", [f"Moves the {name} out of danger.", f"Saves the {name}."])
        return self.pick(
            "reroute",
            [
                f"Repositions the {name} to {to}.",
                f"The {name} heads for {to}.",
                f"A new post for the {name} on {to}.",
                "",
            ],
        )

    def _pawn_idea(self, board, after, move, to) -> str:
        us = board.turn
        if move.to_square in CENTRE:
            options = [
                f"Stakes a claim in the centre with the pawn on {to}.",
                "Takes space in the middle of the board.",
                f"A pawn lands on {to}, right in the centre.",
            ]
            return self.pick("centre", options)
        rank = chess.square_rank(move.to_square)
        ahead = rank if us else 7 - rank
        passed = positional.is_passed(after, move.to_square)
        if passed and ahead >= 4:
            return self.pick(
                "passed", ["The passed pawn runs.", f"Pushes the passed pawn to {to}."]
            )
        opened = any(
            len(after.attacks(s)) > len(board.attacks(s)) + 1
            for s in board.pieces(chess.BISHOP, us)
        )
        if opened:
            return self.pick("diagonal", ["Opens a diagonal for a bishop.", "Lets a bishop out."])
        if any(s in after.attacks(move.to_square) for s in CENTRE):
            options = [f"The pawn on {to} backs up the centre.", "Supports the centre with a pawn."]
            return self.pick("support", options)
        options = [f"A pawn move on the {to[0]}-file.", f"Gains a little room with {to}.", ""]
        return self.pick("pawn", options)


def standing(win: float, names: dict[str, str]) -> str:
    """Who is better, for a side with these winning chances."""
    who, other = names["who"], names["other"]
    if 40 <= win <= 60:
        return "The game is about level."
    ahead = win > 60
    side = who if ahead else other
    are = "are" if side == "You" else "is"
    edge = max(win, 100 - win)
    if edge >= 90:
        return f"{side} {are} winning."
    if edge >= 75:
        return f"{side} {are} clearly better."
    return f"{side} {are} a little better."
