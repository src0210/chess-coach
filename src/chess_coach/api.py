"""HTTP API and web app.

`create_app` runs the coach on its own. To put it inside a bigger app, mount it:

    main_app.mount("/coach", create_app("coach.db"))

Mounted apps don't run their own startup code, so the engine starts on first use.
"""

import logging
import queue
import re
import threading
from pathlib import Path
from typing import Literal

import chess
import chess.svg
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from chess_coach import review as reviewer
from chess_coach import scoring
from chess_coach.engine import EngineNotFound, EnginePool
from chess_coach.profile import build_profile
from chess_coach.store import Store

log = logging.getLogger("chess_coach")
WEB = Path(__file__).parent / "web"
MAX_GAMES_PER_IMPORT = 50


class NewGames(BaseModel):
    """Either a PGN (one or more games) or one game as UCI moves."""

    player: str = Field(min_length=1, max_length=100)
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


class Coach:
    """Owns the engine and reviews queued games one at a time in the background."""

    def __init__(self, store: Store, engine=None):
        self.store = store
        self._engine = engine
        self._engine_lock = threading.Lock()
        self._jobs: queue.Queue[int | None] = queue.Queue()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()
        for game_id in store.unfinished():  # pick up where a restart interrupted us
            self._jobs.put(game_id)

    @property
    def engine(self):
        with self._engine_lock:
            if self._engine is None:
                self._engine = EnginePool()
            return self._engine

    def submit(self, game_id: int) -> None:
        self._jobs.put(game_id)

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
            games = _read_games(body)
        except reviewer.InvalidGame as error:
            raise HTTPException(422, str(error)) from error
        if len(games) > MAX_GAMES_PER_IMPORT:
            raise HTTPException(422, f"Import at most {MAX_GAMES_PER_IMPORT} games at a time.")
        # Work out every side first, so a bad game doesn't leave a half-done import.
        colors = [_player_color(game, body, i) for i, game in enumerate(games, start=1)]
        added = []
        for game, color in zip(games, colors, strict=True):
            headers = game.headers
            game_id, is_new = store.add(
                player=body.player.strip(),
                color=color,
                white=headers.get("White", "?"),
                black=headers.get("Black", "?"),
                result=headers.get("Result", "*"),
                played_on=_iso_date(headers.get("UTCDate") or headers.get("Date")),
                pgn=str(game),
            )
            # A failed review can be retried by adding the game again.
            if is_new or store.get(game_id)["status"] == "failed":
                coach.submit(game_id)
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
        games = store.reviewed(player)
        if not games:
            raise HTTPException(404, "No reviewed games for that player yet.")
        return build_profile(games[-last:] if last else games)

    @app.get("/api/themes")
    def themes() -> dict:
        return {k: {"name": n, "advice": a} for k, (n, a) in reviewer.THEMES.items()}

    @app.post("/api/position")
    def position(body: PositionQuery) -> dict:
        """Best lines for any position, such as a FEN read from a photo."""
        board = _board(body.fen)
        evaluation = _analyse(coach, board, body.lines)
        return reviewer.position_to_dict(board, evaluation)

    @app.post("/api/try")
    def try_move(body: MoveQuery) -> dict:
        """Judges one move, for retrying a mistake or for coaching during a game."""
        board = _board(body.fen)
        try:
            move = chess.Move.from_uci(body.move)
        except ValueError as error:
            raise HTTPException(422, "That is not a move.") from error
        if move not in board.legal_moves:
            raise HTTPException(422, "That move is not legal here.")
        white = board.turn == chess.WHITE
        before = _analyse(coach, board)
        if before.best is None:
            raise HTTPException(422, "The game is already drawn here.")
        after = board.copy()
        after.push(move)
        after_eval = _analyse(coach, after)
        is_best = move == before.best.moves[0]
        loss = 0.0 if is_best else max(0.0, before.win_for(white) - after_eval.win_for(white))
        reply = after_eval.best
        tactics = reviewer.line_motifs(after, reply) if reply else []
        return {
            "san": board.san(move),
            "fen": after.fen(),
            "is_best": is_best,
            "good": loss < scoring.INACCURACY_LOSS,
            "rating": scoring.move_rating(loss),
            "loss": round(loss, 1),
            "reply": after.san(reply.moves[0]) if reply else None,
            "why_not": tactics[0].text if tactics and loss >= scoring.INACCURACY_LOSS else None,
        }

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
    name = body.player.strip().casefold()
    if game.headers.get("White", "").strip().casefold() == name:
        return "white"
    if game.headers.get("Black", "").strip().casefold() == name:
        return "black"
    if body.color:
        return body.color
    raise HTTPException(
        422,
        f"Game {number} is {game.headers.get('White', '?')} against "
        f"{game.headers.get('Black', '?')}. Choose which side {body.player} played.",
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
