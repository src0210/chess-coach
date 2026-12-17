"""Writes the coach's comment for each move.

Every sentence is built from facts about the position, then phrased in one of
several ways. The narrator works through the phrasings in turn, so a game doesn't
repeat itself, and the same game always reads the same way.
"""

from collections import Counter

import chess

from chess_coach import motifs, positional

CENTRE = (chess.D4, chess.E4, chess.D5, chess.E5)

# Each kind has two sets: talking to the player about their own move, and about anyone
# else's. {best} is the move the coach would have chosen.
VERDICTS = {
    "best": (
        [
            "That's the move I was hoping for.",
            "Just what I'd have played.",
            "Spot on.",
            "Lovely, you found the strongest move.",
            "I can't improve on that one.",
            "Yes! Nothing better here.",
            "Well judged.",
            "That's top of my list too.",
        ],
        [
            "I can't fault it.",
            "That's the strongest move here.",
            "It's what I'd have played.",
            "A good reply, nothing better.",
            "Right at the top of my list.",
        ],
    ),
    "excellent": (
        [
            "I had {best} in mind, but yours is nearly as good.",
            "Very close to {best}. I'm happy with that.",
            "Strong move. {best} was only a whisker better.",
            "{best} was my pick, but this does the job too.",
            "Nice. You could also look at {best} here.",
        ],
        [
            "Nearly as good as {best}.",
            "Hardly anything between this and {best}.",
            "A strong move, with {best} just ahead of it.",
            "I'd have picked {best}, but this works too.",
        ],
    ),
    "good": (
        [
            "That's fine, though I'd lean towards {best}.",
            "Perfectly playable. I like {best} slightly more.",
            "Nothing wrong with this. {best} asks a bit more of your opponent.",
            "Solid. For next time, have a look at {best}.",
            "A sensible move. {best} had a little extra in it.",
        ],
        [
            "Playable, though {best} was a little better.",
            "A reasonable move. I'd have gone for {best}.",
            "Solid enough. {best} was the sharper choice.",
        ],
    ),
    "tricky": (
        [
            "That was easy to get wrong, and you didn't.",
            "Careful play. The other moves would have given something away.",
            "Good eye. There were several wrong turns here.",
        ],
        [
            "Easy to miss, and the alternatives were worse.",
            "A precise choice with several wrong turns around it.",
        ],
    ),
    "great": (
        [
            "Great find! Nothing else really works here.",
            "I'm impressed. Every other move was clearly worse.",
            "This was the one good move, and you saw it.",
            "Well spotted. That's a hard one to see.",
        ],
        [
            "Credit where it's due: nothing else works here.",
            "The one good move in the position, and they found it.",
            "A strong find. Everything else was clearly worse.",
        ],
    ),
    "brilliant": (
        [
            "Wow. You gave up material, and it works!",
            "Brilliant! That sacrifice is completely sound.",
            "That's the sort of move I'd put on the wall.",
        ],
        [
            "I have to admire that: a real sacrifice, and it works.",
            "A sound sacrifice. Hats off.",
        ],
    ),
    "book": (
        [
            "We're still in known opening moves.",
            "Plenty of games have gone this way.",
            "All good, this is familiar ground.",
            "You're following the books so far.",
        ],
        [
            "Still a known opening move.",
            "A common choice here.",
            "We're on familiar ground.",
            "Straight from the opening books.",
        ],
    ),
    "forced": (
        [
            "No choice there, it was your only legal move.",
            "You had to play that.",
            "Nothing to decide: just one legal move.",
        ],
        ["The only legal move.", "No choice here.", "That one was forced."],
    ),
}
LEADS = {
    "allowed": [
        "Watch out for the reply: {x}.",
        "The trouble is what follows: {x}.",
        "Here's the problem: {x}.",
        "I'd worry about what comes next: {x}.",
    ],
    "missed": [
        "{who} had something better: {x}.",
        "There was a chance here: {x}.",
        "A tactic slipped by: {x}.",
        "Take another look at the position before this move: {x}.",
    ],
    "better": [
        "I'd have played {best}.",
        "{best} was the move.",
        "I wanted to see {best}.",
        "{best} holds on to more.",
    ],
    "positional": [
        "Compared with {best}, this {effect}.",
        "No tactic to worry about, but this {effect}. I prefer {best}.",
        "It's a quiet slip: this {effect}. {best} avoids that.",
    ],
    "miss": [
        "{other} had just slipped, and this lets the chance go.",
        "The move before was a mistake, but this doesn't punish it.",
        "A door had just opened, and this closes it again.",
    ],
    "drop": [
        "{whose} winning chances went from {a}% to {b}%.",
        "That took {whose_} winning chances from {a}% down to {b}%.",
        "It cost {whose_} side: {a}% winning chances became {b}%.",
    ],
    "threat": [
        "That threat was already there a move earlier.",
        "The warning signs were on the board before this.",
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
        mine = record["color"] == self.user_color
        if record["san"].endswith("#"):
            if mine:
                return self.pick(
                    "mate", ["Checkmate! Well played.", "And that's checkmate. Lovely."]
                )
            return self.pick("mate", ["Checkmate.", "And that's checkmate."])
        options = VERDICTS[kind][0 if mine else 1] if kind in VERDICTS else []
        key = f"{kind} {mine}"
        if kind == "forced":
            return self.pick(key, options)
        idea = self.idea(board, move)
        if kind == "book":
            if opening:
                named = self.pick(
                    "opening",
                    ["This is called the {}.", "That makes it the {}.", "We've reached the {}."],
                )
                return f"{idea} {named.format(opening)}".strip()
            return idea or self.pick(key, options)
        if kind in VERDICTS:
            verdict = self.pick(key, options).format(best=best) if best else ""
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


def greeting(names: dict[str, str], opponent: str | None, moves: int, opening: str | None) -> str:
    """What the coach says before the first move. `opponent` is None without a player."""
    length = "a short one" if moves <= 20 else "a long one" if moves >= 55 else f"{moves} moves"
    hello = (
        f"Let's look at your game against {opponent}." if opponent else "Let's look at this game."
    )
    began = f" It was {length}, and it began as the {opening}." if opening else f" It was {length}."
    return f"{hello}{began} I'll stop at the moments that mattered."


def farewell(
    side: dict, score: float | None, opponent: str | None, worst: str | None, finish: str | None
) -> str:
    """The coach's closing words. `worst` is the name of the skill that cost the most."""
    parts = [finish] if finish and score not in (0, 1) else []
    rating, counts = side["game_rating"], side["counts"]
    if score == 1:
        parts.append(f"You beat {opponent}, well done!")
    elif score == 0:
        parts.append(f"{opponent} took this one, but there's plenty to learn from it.")
    elif score == 0.5:
        parts.append(f"A draw with {opponent}.")
    if rating is not None:
        if rating >= 8:
            parts.append(f"I'm giving you {rating}/10. That was excellent chess.")
        elif rating >= 6:
            parts.append(f"I'm giving you {rating}/10, a good solid game.")
        elif rating >= 4:
            parts.append(f"I'm giving you {rating}/10. Some good moments, and a few to tidy up.")
        else:
            parts.append(f"I'm giving you {rating}/10. A rough one, but those teach us the most.")
    star = next((c for c in ("brilliant", "great", "tricky") if counts[c]), None)
    if star:
        count = counts[star]
        parts.append(f"My highlight: {count} {star} move{'s' if count > 1 else ''}.")
    if worst:
        parts.append(f"For next time, let's work on {worst[0].lower() + worst[1:]}.")
    return " ".join(parts)
