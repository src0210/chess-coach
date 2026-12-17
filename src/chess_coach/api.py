"""HTTP API and web app.

`create_app` runs the coach on its own. To put it inside a bigger app, mount it:

    main_app.mount("/coach", create_app("coach.db"))

Mounted apps don't run their own startup code, so the engine starts on first use.
"""

import logging
import queue
import random
import re
import threading
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Literal

import chess
import chess.svg
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from chess_coach import bots, games, puzzles, rating, scale, scoring
from chess_coach import review as reviewer
from chess_coach.engine import EngineNotFound, EnginePool
from chess_coach.profile import build_profile
from chess_coach.store import Store

log = logging.getLogger("chess_coach")
WEB = Path(__file__).parent / "web"
MAX_GAMES_PER_IMPORT = 50


class NewGames(BaseModel):
    """Either a PGN (one or more games) or one game as UCI moves."""

    player: str = Field(min_length=1, max_length=100)
    name_in_game: str | None = Field(default=None, max_length=100)  # if not `player`
    color: Literal["white", "black"] | None = None
    pgn: str | None = Field(default=None, max_length=2_000_000)
    moves: list[str] | None = Field(default=None, max_length=1000)
    start_fen: str | None = None
    white: str = "White"
    black: str = "Black"
    result: Literal["1-0", "0-1", "1/2-1/2", "*"] = "*"
    date: str | None = None


class PositionQuery(BaseModel):
    fen: str
    lines: int = Field(default=3, ge=1, le=5)


class MoveQuery(BaseModel):
    fen: str
    move: str
    voice: Literal["white", "black"] | None = None  # whom the comment calls "you"


class PlayerSettings(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    start_rating: float = Field(ge=100, le=3000)


class NewPlay(BaseModel):
    player: str = Field(min_length=1, max_length=100)
    bot: str
    color: Literal["white", "black", "random"] = "random"
    coached: bool = False  # shows advice during the game, so the game isn't rated


class PlayedMove(BaseModel):
    move: str
    ply: int  # moves played so far, so a repeated request can't play twice


class Attempt(BaseModel):
    player: str = Field(min_length=1, max_length=100)
    theme: str
    solved: bool


class Coach:
    """Owns the engine and reviews queued games one at a time in the background."""

    def __init__(self, store: Store, engine=None):
        self.store = store
        self._engine = engine
        self._engine_lock = threading.Lock()
        self.play_lock = threading.Lock()
        self._jobs: queue.Queue[int | None] = queue.Queue()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()
        store.requeue_old_reviews(reviewer.REVIEW_VERSION)
        for game_id in store.unfinished():  # pick up where a restart interrupted us
            self._jobs.put(game_id)

    @property
    def engine(self):
        with self._engine_lock:
            if self._engine is None:
                self._engine = EnginePool()
            return self._engine

    def add_game(self, game, player: str, color: str) -> tuple[int, bool]:
        """Saves a finished game and queues its review."""
        headers = game.headers
        game_id, is_new = self.store.add(
            player=player,
            color=color,
            white=headers.get("White", "?"),
            black=headers.get("Black", "?"),
            result=headers.get("Result", "*"),
            played_on=_iso_date(headers.get("UTCDate") or headers.get("Date")),
            pgn=str(game),
        )
        # A failed review can be retried by adding the game again.
        if is_new or self.store.get(game_id)["status"] == "failed":
            self._jobs.put(game_id)
        return game_id, is_new

    def rating_history(self, player: str) -> list[rating.Rating]:
        start = self.store.start_rating(player) or rating.DEFAULT_START
        return rating.history(
            start,
            [
                (p["bot_rating"], games.score_for(p["color"], p["result"]))
                for p in self.store.rated_plays(player)
            ],
        )

    def _work(self) -> None:
        while (game_id := self._jobs.get()) is not None:
            row = self.store.get(game_id)
            if row is None or row["status"] == "done":
                continue
            try:
                self.store.set_progress(game_id, 0)
                game = reviewer.game_from_pgn(row["pgn"])
                review = reviewer.review_game(
                    game,
                    self.engine,
                    row["color"],
                    lambda done, total, i=game_id: self.store.set_progress(i, done / total),
                )
                self.store.save_review(game_id, review)
            except EngineNotFound as error:
                self.store.save_error(game_id, str(error))
            except Exception:
                log.exception("Review of game %s failed", game_id)
                self.store.save_error(game_id, "The review failed. Try adding the game again.")

    def close(self) -> None:
        self._jobs.put(None)
        self._thread.join(timeout=30)
        if self._engine is not None:
            self._engine.close()


def create_app(db: Path | str = "data/coach.db", engine=None) -> FastAPI:
    coach = Coach(Store(db), engine)
    app = FastAPI(title="Chess coach")
    app.state.coach = coach
    store = coach.store

    @app.post("/api/games", status_code=201)
    def add_games(body: NewGames) -> dict:
        try:
            found = _read_games(body)
        except reviewer.InvalidGame as error:
            raise HTTPException(422, str(error)) from error
        if len(found) > MAX_GAMES_PER_IMPORT:
            raise HTTPException(422, f"Import at most {MAX_GAMES_PER_IMPORT} games at a time.")
        # Work out every side first, so a bad game doesn't leave a half-done import.
        colors = [_player_color(game, body, i) for i, game in enumerate(found, start=1)]
        added = []
        for game, color in zip(found, colors, strict=True):
            game_id, is_new = coach.add_game(game, body.player.strip(), color)
            added.append({"id": game_id, "new": is_new})
        return {"games": added}

    @app.get("/api/games")
    def list_games(player: str | None = None) -> dict:
        return {"games": store.games(player)}

    @app.get("/api/games/{game_id}")
    def get_game(game_id: int) -> dict:
        if (row := store.get(game_id)) is None:
            raise HTTPException(404, "No such game.")
        return row

    @app.delete("/api/games/{game_id}", status_code=204)
    def delete_game(game_id: int) -> None:
        if not store.delete(game_id):
            raise HTTPException(404, "No such game.")

    @app.get("/api/players")
    def list_players() -> dict:
        return {"players": store.players()}

    @app.get("/api/profile")
    def profile(player: str, last: int | None = Query(default=None, ge=1)) -> dict:
        reviewed = store.reviewed(player)
        if not reviewed:
            raise HTTPException(404, "No reviewed games for that player yet.")
        chosen = reviewed[-last:] if last else reviewed
        return build_profile(chosen, store.start_rating(player))

    @app.get("/api/player")
    def player(name: str) -> dict:
        ratings = coach.rating_history(name)
        now = ratings[-1]
        return {
            "name": name,
            "start_rating": store.start_rating(name),
            "levels": rating.START_LEVELS,
            "rating": round(now.value),
            "range": round(1.2816 * now.deviation),
            "provisional": now.provisional,
            "history": [round(r.value) for r in ratings],
            "unfinished": [_play_state(p) for p in store.unfinished_plays(name)],
        }

    @app.put("/api/player", status_code=204)
    def save_player(body: PlayerSettings) -> None:
        store.set_start_rating(body.name.strip(), body.start_rating)

    @app.get("/api/bots")
    def list_bots() -> dict:
        return {"bots": [b.to_dict() for b in bots.BOTS]}

    def load_play(play_id: int) -> dict:
        if (play := store.play(play_id)) is None:
            raise HTTPException(404, "No such game.")
        return play

    def finish(play: dict, board: chess.Board, result: str, reason: str) -> None:
        """Ends a game. It is reviewed if anything much was played."""
        bot = bots.BY_ID[play["bot"]]
        game_id = None
        if len(play["moves"]) >= 2:
            known = store.start_rating(play["player"]) or store.rated_plays(play["player"])
            level = round(coach.rating_history(play["player"])[-1].value) if known else None
            headers = games.headers(play["player"], level, play["color"], bot, result, date.today())
            headers["Round"] = str(play["id"])  # keeps two identical games apart
            record = reviewer.game_from_moves(play["moves"], None, headers)
            game_id, _ = coach.add_game(record, play["player"], play["color"])
        store.finish_play(play["id"], result, reason, game_id)

    def reply(play: dict, board: chess.Board) -> str | None:
        """Lets the bot move if it is its turn, then saves and checks for the end."""
        bot, said = bots.BY_ID[play["bot"]], None
        if not games.ending(board) and (board.turn == chess.WHITE) != (play["color"] == "white"):
            try:
                _, said = games.bot_reply(board, bot, coach.engine)
            except EngineNotFound as error:
                raise HTTPException(503, str(error)) from error
        play["moves"] = [m.uci() for m in board.move_stack]
        store.save_moves(play["id"], play["moves"])
        if over := games.ending(board):
            finish(play, board, *over)
            said = games.last_words(bot, play["color"], over[0])
        return said

    def answer(play_id: int, said: str | None = None) -> dict:
        play = load_play(play_id)
        state = _play_state(play) | {"said": said}
        if play["result"] and not play["coached"]:
            order = [p["id"] for p in store.rated_plays(play["player"])].index(play_id)
            before, after = coach.rating_history(play["player"])[order : order + 2]
            state["rating"] = {"before": round(before.value), "after": round(after.value)}
        return state

    @app.post("/api/play", status_code=201)
    def start_play(body: NewPlay) -> dict:
        if (bot := bots.BY_ID.get(body.bot)) is None:
            raise HTTPException(404, "No such opponent.")
        color = random.choice(("white", "black")) if body.color == "random" else body.color
        with coach.play_lock:
            play_id = store.add_play(
                player=body.player.strip(),
                bot=bot.id,
                bot_rating=bot.rating,
                color=color,
                coached=body.coached,
            )
            reply(store.play(play_id), chess.Board())
        return answer(play_id, bot.lines["hello"])

    @app.get("/api/play/{play_id}")
    def get_play(play_id: int) -> dict:
        return answer(play_id)

    @app.post("/api/play/{play_id}/move")
    def play_move(play_id: int, body: PlayedMove) -> dict:
        with coach.play_lock:
            play = load_play(play_id)
            if play["result"]:
                raise HTTPException(409, "This game is over.")
            if body.ply != len(play["moves"]):
                raise HTTPException(409, "The game has moved on. Reload to catch up.")
            board = games.board_of(play["moves"])
            try:
                games.play_move(board, body.move)
            except games.IllegalMove as error:
                raise HTTPException(422, str(error)) from error
            said = reply(play, board)
        return answer(play_id, said)

    @app.post("/api/play/{play_id}/resign")
    def resign(play_id: int) -> dict:
        with coach.play_lock:
            play = load_play(play_id)
            if play["result"]:
                raise HTTPException(409, "This game is over.")
            if len(play["moves"]) < 2:
                # Nothing was played, so there is nothing to lose.
                store.delete_play(play_id)
                return {"id": play_id, "cancelled": True}
            result = "0-1" if play["color"] == "white" else "1-0"
            finish(play, games.board_of(play["moves"]), result, "you resigned")
        return answer(play_id, bots.BY_ID[play["bot"]].lines["win"])

    @app.get("/api/skills/{theme}")
    def skill(theme: str, player: str) -> dict:
        """One skill in depth: the player's record, their own examples, and puzzles."""
        if theme not in reviewer.THEMES:
            raise HTTPException(404, "No such skill.")
        name, advice = reviewer.THEMES[theme]
        reviewed = store.reviewed(player)
        record = None
        if reviewed:
            profile = build_profile(reviewed, examples=12)
            rows = profile["weaknesses"] + profile["strengths"] + profile["unproven"]
            record = next((t for t in rows if t["key"] == theme), None)
        attempts = [a for a in store.attempts(player) if a["theme"] == theme]
        solved = {a["puzzle"] for a in attempts if a["solved"]}
        level = coach.rating_history(player)[-1].value
        return {
            "key": theme,
            "name": name,
            "advice": advice,
            "record": record,
            "solved": len(solved),
            "tried": len({a["puzzle"] for a in attempts}),
            "puzzles": puzzles.choose(theme, scale.to_lichess(level), solved),
        }

    @app.get("/api/skills")
    def skills(player: str) -> dict:
        solved = defaultdict(set)
        for attempt in store.attempts(player):
            if attempt["solved"]:
                solved[attempt["theme"]].add(attempt["puzzle"])
        return {
            "skills": [
                {
                    "key": key,
                    "name": name,
                    "advice": advice,
                    "level": reviewer.LEVEL_OF[key],
                    "solved": len(solved[key]),
                }
                for key, (name, advice) in reviewer.THEMES.items()
            ]
        }

    @app.post("/api/puzzles/{puzzle_id}", status_code=204)
    def puzzle_result(puzzle_id: str, body: Attempt) -> None:
        if puzzles.get(puzzle_id) is None or body.theme not in reviewer.THEMES:
            raise HTTPException(404, "No such puzzle.")
        store.add_attempt(body.player.strip(), puzzle_id, body.theme, body.solved)

    @app.post("/api/position")
    def position(body: PositionQuery) -> dict:
        """Best lines for any position, such as a FEN read from a photo."""
        board = _board(body.fen)
        evaluation = _analyse(coach, board, body.lines)
        return reviewer.position_to_dict(board, evaluation)

    @app.post("/api/try")
    def try_move(body: MoveQuery) -> dict:
        """Judges one move: exploring, retrying a mistake, or coaching during a game."""
        board = _board(body.fen)
        try:
            move = chess.Move.from_uci(body.move)
        except ValueError as error:
            raise HTTPException(422, "That is not a move.") from error
        if move not in board.legal_moves:
            raise HTTPException(422, "That move is not legal here.")
        before = _analyse(coach, board)
        if before.best is None:
            raise HTTPException(422, "The game is already drawn here.")
        after = board.copy()
        after.push(move)
        record = reviewer.judge_move(board, move, before, _analyse(coach, after), body.voice)
        return record | {"good": record["loss"] < scoring.INACCURACY_LOSS}

    @app.get("/pieces/{name}.svg")
    def piece(name: str) -> Response:
        if not re.fullmatch(r"[wb][PNBRQK]", name):
            raise HTTPException(404)
        symbol = name[1] if name[0] == "w" else name[1].lower()
        return Response(
            chess.svg.piece(chess.Piece.from_symbol(symbol)),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=604800"},
        )

    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app


def _read_games(body: NewGames):
    if (body.pgn is None) == (body.moves is None):
        raise reviewer.InvalidGame("Send either a PGN or a list of moves.")
    if body.pgn is not None:
        return reviewer.games_from_pgn(body.pgn)
    headers = {"White": body.white, "Black": body.black, "Result": body.result}
    if body.date:
        headers["Date"] = body.date.replace("-", ".")
    return [reviewer.game_from_moves(body.moves, body.start_fen, headers)]


def _player_color(game, body: NewGames, number: int) -> str:
    """The side the player had: by name if it matches, else the colour they gave."""
    name = (body.name_in_game or body.player).strip().casefold()
    if game.headers.get("White", "").strip().casefold() == name:
        return "white"
    if game.headers.get("Black", "").strip().casefold() == name:
        return "black"
    if body.color:
        return body.color
    raise HTTPException(
        422,
        f"Game {number} is {game.headers.get('White', '?')} against "
        f"{game.headers.get('Black', '?')}. Choose which side you played.",
    )


def _iso_date(date: str | None) -> str | None:
    return date.replace(".", "-") if re.fullmatch(r"\d{4}\.\d\d\.\d\d", date or "") else None


def _board(fen: str) -> chess.Board:
    try:
        board = chess.Board(fen)
    except ValueError as error:
        raise HTTPException(422, "That is not a valid FEN.") from error
    if not board.is_valid():
        raise HTTPException(422, "That position is not possible in chess.")
    return board


def _analyse(coach: Coach, board: chess.Board, lines: int = 3):
    try:
        return coach.engine.analyse(board, lines)
    except EngineNotFound as error:
        raise HTTPException(503, str(error)) from error


def _play_state(play: dict) -> dict:
    bot = bots.BY_ID[play["bot"]]
    return {
        "id": play["id"],
        "player": play["player"],
        "bot": bot.to_dict(),
        "color": play["color"],
        "coached": play["coached"],
        "moves": play["moves"],
        "result": play["result"],
        "reason": play["reason"],
        "score": games.score_for(play["color"], play["result"]) if play["result"] else None,
        "game_id": play["game_id"],
    }
