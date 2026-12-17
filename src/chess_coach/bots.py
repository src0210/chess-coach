"""The computer opponents.

Stockfish scores the moves, and human.py says how likely a person of some rating would
be to play each one. Each bot then picks in its own way:

- `plays_at` is the rating handed to that model. It differs from the label, because the
  settings below also change how strong a bot is.
- `care` steers it away from moves that lose a lot. The model on its own plays too
  loosely above about 1500, where there are fewer games to learn from.
- `style` makes the kind of move the bot likes more likely.
- `openings` are lines it knows by heart.

Ratings come from scripts/calibrate_bots.py, which measures how the bots really play.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field

import chess

from chess_coach import human, motifs
from chess_coach.engine import Evaluation

# People have steadier days than a dice roll per move would give. So likely moves are
# made likelier, and moves far less likely than the favourite are never played.
FOCUS = 1.25
RULED_OUT = 0.07


@dataclass(frozen=True)
class Bot:
    id: str
    name: str
    rating: int
    tagline: str
    bio: str
    style_name: str
    plays_at: int
    care: float  # log-odds lost per 10 points of win chances
    style: Callable[[chess.Board, chess.Move], float]
    openings: tuple[str, ...] = ()
    lines: dict[str, str] = field(default_factory=dict)  # what it says, by occasion

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "rating": self.rating,
            "tagline": self.tagline,
            "bio": self.bio,
            "style": self.style_name,
            "greeting": self.lines["hello"],
        }


# Styles: how much likelier the bot is to play a move it is fond of (a log-odds bonus).


def _plain(board: chess.Board, move: chess.Move) -> float:
    return 0.0


def _wanderer(board, move) -> float:
    """Loves the queen, and brings her out far too early."""
    return 0.9 if board.piece_type_at(move.from_square) == chess.QUEEN else 0.0


def _collector(board, move) -> float:
    """Takes whatever can be taken."""
    return 0.5 + motifs.captured_value(board, move) / 10 if board.is_capture(move) else 0.0


def _pawn_lover(board, move) -> float:
    return 0.6 if board.piece_type_at(move.from_square) == chess.PAWN else 0.0


def _jumper(board, move) -> float:
    return 0.6 if board.piece_type_at(move.from_square) == chess.KNIGHT else 0.0


def _trader(board, move) -> float:
    """Swaps pieces and heads for the endgame."""
    taken = motifs.captured_value(board, move)
    return 0.8 if taken >= 3 and taken >= motifs.value(board, move.from_square) else 0.0


def _attacker(board, move) -> float:
    """Checks, and pieces and pawns heading for the enemy king."""
    king = board.king(not board.turn)
    bonus = 0.6 if board.gives_check(move) else 0.0
    nearer = chess.square_distance(move.from_square, king) - chess.square_distance(
        move.to_square, king
    )
    return bonus + max(0, nearer) * 0.2


def _fortress(board, move) -> float:
    """Castles, and keeps the king's pawns at home."""
    if board.is_castling(move):
        return 1.0
    king = board.king(board.turn)
    pawn = board.piece_type_at(move.from_square) == chess.PAWN
    if pawn and chess.square_distance(move.from_square, king) <= 1:
        return -0.7
    return 0.0


BOTS = (
    Bot(
        id="pip",
        name="Pip",
        rating=500,
        tagline="Just learned how the knight moves",
        bio="Pip is new to chess and excited about all of it. Expect surprises, mostly for Pip.",
        style_name="Anything goes",
        plays_at=250,
        care=0.0,
        style=_plain,
        lines={
            "hello": "Hi! Is it my turn? I love this game.",
            "win": "Wait, I won? I won!",
            "lose": "Aw. That was fun though. Again?",
            "draw": "Nobody lost! That's the best kind.",
            "capture": "Ooh, I'll have that.",
            "check": "Check! Did I say that right?",
        },
    ),
    Bot(
        id="dottie",
        name="Dottie",
        rating=700,
        tagline="Her queen goes everywhere first",
        bio="Dottie learned from her grandson and has one plan: get the queen out and see "
        "what happens. Watch for early threats, then chase her.",
        style_name="Early queen",
        plays_at=600,
        care=0.0,
        style=_wanderer,
        openings=("e4 e5 Qh5", "e4 c5 Qf3", "e4 e6 Qf3"),
        lines={
            "hello": "Sit down, dear. The kettle's on and my queen is ready.",
            "win": "Never underestimate a lady with a queen.",
            "lose": "Well played, dear. Have a biscuit.",
            "draw": "A draw. How civilised.",
            "capture": "I'll just tidy that away.",
            "check": "Check, dear.",
        },
    ),
    Bot(
        id="jasper",
        name="Jasper",
        rating=900,
        tagline="If it's shiny, he takes it",
        bio="Jasper can't leave a free pawn alone. Offer him something and see if he can "
        "afford it.",
        style_name="Grabs material",
        plays_at=800,
        care=0.2,
        style=_collector,
        lines={
            "hello": "Nice pieces. Shame if somebody took them.",
            "win": "A fine haul today.",
            "lose": "I may have been a bit greedy.",
            "draw": "We'll split it, then.",
            "capture": "Mine!",
            "check": "Check. And I'm eyeing that rook.",
        },
    ),
    Bot(
        id="gus",
        name="Gus",
        rating=1100,
        tagline="One pawn at a time",
        bio="Gus is a gardener and treats pawns the way he treats seedlings: plant plenty, "
        "push slowly. Break his wall before it reaches you.",
        style_name="Pawn storms",
        plays_at=1000,
        care=0.2,
        style=_pawn_lover,
        openings=("d4 d5 c4", "e4 e6 d4 d5", "d4 f5"),
        lines={
            "hello": "Morning. Lovely day to push some pawns.",
            "win": "Slow and steady. Works for beans too.",
            "lose": "Weeds got in. I'll dig it over.",
            "draw": "Good, honest game.",
            "capture": "Bit of pruning.",
            "check": "Mind your king, now.",
        },
    ),
    Bot(
        id="rosa",
        name="Rosa",
        rating=1300,
        tagline="Comes straight for your king",
        bio="Rosa plays chess like a street race. She opens with gambits and throws "
        "everything forward. Stay calm, take the material and trade pieces.",
        style_name="All-out attack",
        plays_at=1200,
        care=0.4,
        style=_attacker,
        openings=("e4 e5 f4 exf4 Nf3", "e4 c5 d4 cxd4 c3", "d4 e5 dxe5 Nc6", "e4 e5 Nf3 f5"),
        lines={
            "hello": "Hope you castled in your last life. Let's go.",
            "win": "Told you I was coming.",
            "lose": "Worth it. Did you see that attack, though?",
            "draw": "Ugh. Rematch.",
            "capture": "Out of my way.",
            "check": "Check! Keep running.",
        },
    ),
    Bot(
        id="kit",
        name="Kit",
        rating=1500,
        tagline="Forks first, questions later",
        bio="Kit thinks in L-shapes. The knights will turn up where you least want them, so "
        "check every square they can reach.",
        style_name="Tricky knights",
        plays_at=1400,
        care=0.35,
        style=_jumper,
        openings=("Nf3 d5 g3", "Nc3 d5 e4", "e4 Nf6", "d4 Nf6 c4 Nc6"),
        lines={
            "hello": "Two knights, one board, no mercy.",
            "win": "Hop, hop, mate. More or less.",
            "lose": "You covered the squares. Respect.",
            "draw": "We went round in circles. Well, in Ls.",
            "capture": "Hop.",
            "check": "Check. Anything else under attack?",
        },
    ),
    Bot(
        id="otto",
        name="Otto",
        rating=1750,
        tagline="You will not get through",
        bio="Otto designs bridges, and his positions are built the same way. He castles early, "
        "gives nothing away and waits for you to overreach.",
        style_name="Solid defence",
        plays_at=1650,
        care=0.6,
        style=_fortress,
        openings=("d4 d5 Nf3 Nf6 e3", "e4 c6 d4 d5", "d4 d5 c4 c6", "c4 e6"),
        lines={
            "hello": "Good day. I have checked the foundations.",
            "win": "The structure held.",
            "lose": "A flaw in the design. Thank you for finding it.",
            "draw": "Balanced. I approve.",
            "capture": "Accounted for.",
            "check": "Check, as calculated.",
        },
    ),
    Bot(
        id="mirela",
        name="Mirela",
        rating=2000,
        tagline="Swaps pieces, wins endgames",
        bio="Mirela has coached for thirty years. She will trade queens, take a tiny edge and "
        "squeeze it. Keep pieces on if you want a fight.",
        style_name="Endgame grinder",
        plays_at=1900,
        care=1.2,
        style=_trader,
        openings=("e4 e5 Nf3 Nc6 Bb5", "d4 Nf6 c4 e6 Nf3", "e4 e6 d4 d5 Nc3 Bb4", "d4 d5 c4 e6"),
        lines={
            "hello": "Sit up straight. Let us see your technique.",
            "win": "Small advantages, patiently collected. Study the endgame.",
            "lose": "Good. You have been practising.",
            "draw": "Correct play. No shame in that.",
            "capture": "Simplify.",
            "check": "Check. Think before you move.",
        },
    ),
    Bot(
        id="vesper",
        name="Vesper",
        rating=2400,
        tagline="Nobody knows where she trained",
        bio="Vesper makes very few mistakes and says very little. Beat her and people will "
        "talk about it.",
        style_name="No weaknesses",
        plays_at=2300,
        care=10.0,
        style=_plain,
        openings=("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6", "d4 Nf6 c4 g6 Nc3 Bg7", "c4 e5 Nc3"),
        lines={
            "hello": "Your move.",
            "win": "As expected.",
            "lose": "Interesting. I will remember you.",
            "draw": "You held. Few do.",
            "capture": "Noted.",
            "check": "Check.",
        },
    ),
)
BY_ID = {bot.id: bot for bot in BOTS}


def book_move(board: chess.Board, bot: Bot, rng: random.Random) -> chess.Move | None:
    """A move from the bot's own openings, if the game has followed one so far."""
    if board.root().fen() != chess.STARTING_FEN:
        return None
    options = set()
    for text in bot.openings:
        line, walk = text.split(), chess.Board()
        moves = [walk.push_san(san) for san in line]
        played = board.move_stack
        if len(played) < len(moves) and moves[: len(played)] == played:
            options.add(moves[len(played)])
    return rng.choice(sorted(options, key=str)) if options else None


def choose_move(board: chess.Board, bot: Bot, engine, rng: random.Random) -> chess.Move:
    """The bot's move. `engine` is an EnginePool or anything with its `analyse`."""
    if move := book_move(board, bot, rng):
        return move
    evaluation = engine.analyse(board, human.LINES, nodes=human.NODES)
    if not evaluation.lines:
        # A drawn position that still has legal moves.
        return rng.choice(list(board.legal_moves))
    return pick(board, bot, evaluation, rng)


def pick(board: chess.Board, bot: Bot, evaluation: Evaluation, rng: random.Random) -> chess.Move:
    moves = [line.moves[0] for line in evaluation.lines]
    if len(moves) == 1:
        return moves[0]
    appeal = human.scores(board, evaluation, bot.plays_at)
    white = board.turn == chess.WHITE
    best = evaluation.lines[0].win_for(white)
    odds = human.probabilities(
        [
            FOCUS * a + bot.style(board, m) - bot.care * (best - line.win_for(white)) / 10
            for a, m, line in zip(appeal, moves, evaluation.lines)
        ]
    )
    likely = [p if p >= RULED_OUT * max(odds) else 0.0 for p in odds]
    return rng.choices(moves, likely)[0]


def remark(board: chess.Board, move: chess.Move, bot: Bot, rng: random.Random) -> str | None:
    """Something to say about the bot's own move, now and then."""
    if board.gives_check(move) and rng.random() < 0.5:
        return bot.lines["check"]
    if motifs.captured_value(board, move) >= 3 and rng.random() < 0.4:
        return bot.lines["capture"]
    return None
