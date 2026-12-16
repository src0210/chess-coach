"""SQLite storage for games and their reviews.

The coach keeps its own database file and prefixes its table, so it can live next
to (or inside) another app's data without clashing.
"""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS coach_games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player TEXT NOT NULL,
    color TEXT NOT NULL CHECK (color IN ('white', 'black')),
    white TEXT NOT NULL,
    black TEXT NOT NULL,
    result TEXT NOT NULL,
    played_on TEXT,
    pgn TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    progress REAL NOT NULL DEFAULT 0,
    error TEXT,
    review TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (player, pgn)
);
"""
SUMMARY = (
    "id, player, color, white, black, result, played_on, status, progress, error, "
    "json_extract(review, '$.players') AS players, "
    "json_extract(review, '$.opening.name') AS opening"
)


class Store:
    """Thread-safe: one connection guarded by a lock."""

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.executescript(SCHEMA)

    def _run(self, sql: str, values=()) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, values)

    def _rows(self, sql: str, values=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, values).fetchall()]

    def add(self, *, player, color, white, black, result, played_on, pgn) -> tuple[int, bool]:
        """Returns (game id, whether it is new)."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO coach_games "
                "(player, color, white, black, result, played_on, pgn, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    player,
                    color,
                    white,
                    black,
                    result,
                    played_on,
                    pgn,
                    datetime.now(UTC).isoformat(),
                ),
            )
            if cursor.rowcount:
                return cursor.lastrowid, True
            row = self._db.execute(
                "SELECT id FROM coach_games WHERE player = ? AND pgn = ?", (player, pgn)
            ).fetchone()
            return row["id"], False

    def games(self, player: str | None = None) -> list[dict]:
        where, values = ("WHERE player = ?", (player,)) if player else ("", ())
        rows = self._rows(
            f"SELECT {SUMMARY} FROM coach_games {where} "
            "ORDER BY coalesce(played_on, substr(created_at, 1, 10)) DESC, id DESC",
            values,
        )
        for row in rows:
            players = json.loads(row.pop("players") or "null")
            side = players[row["color"]] if players else {}
            row["accuracy"] = side.get("accuracy")
            row["move_rating"] = side.get("move_rating")
        return rows

    def get(self, game_id: int) -> dict | None:
        rows = self._rows("SELECT * FROM coach_games WHERE id = ?", (game_id,))
        if not rows:
            return None
        rows[0]["review"] = json.loads(rows[0]["review"] or "null")
        return rows[0]

    def reviewed(self, player: str) -> list[dict]:
        """Reviewed games for a profile, oldest first."""
        rows = self._rows(
            "SELECT * FROM coach_games WHERE player = ? AND status = 'done' "
            "ORDER BY coalesce(played_on, substr(created_at, 1, 10)), id",
            (player,),
        )
        return [
            {
                "id": r["id"],
                "color": r["color"],
                "date": r["played_on"],
                "opponent": r["black"] if r["color"] == "white" else r["white"],
                "review": json.loads(r["review"]),
            }
            for r in rows
        ]

    def players(self) -> list[dict]:
        return self._rows(
            "SELECT player AS name, count(*) AS games FROM coach_games "
            "GROUP BY player ORDER BY games DESC, name"
        )

    def unfinished(self) -> list[int]:
        rows = self._rows(
            "SELECT id FROM coach_games WHERE status IN ('queued', 'running') ORDER BY id"
        )
        return [r["id"] for r in rows]

    def set_progress(self, game_id: int, progress: float) -> None:
        self._run(
            "UPDATE coach_games SET status = 'running', progress = ? WHERE id = ?",
            (progress, game_id),
        )

    def save_review(self, game_id: int, review: dict) -> None:
        self._run(
            "UPDATE coach_games SET status = 'done', progress = 1, error = NULL, review = ? "
            "WHERE id = ?",
            (json.dumps(review, separators=(",", ":")), game_id),
        )

    def save_error(self, game_id: int, message: str) -> None:
        self._run(
            "UPDATE coach_games SET status = 'failed', error = ? WHERE id = ?",
            (message, game_id),
        )

    def delete(self, game_id: int) -> bool:
        return self._run("DELETE FROM coach_games WHERE id = ?", (game_id,)).rowcount > 0

    def close(self) -> None:
        with self._lock:
            self._db.close()
