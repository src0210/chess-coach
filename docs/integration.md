# Using the coach inside a bigger app

The coach and [chess-position-recogniser](https://github.com/src0210/chess-position-recogniser) share no code. They meet at FEN, the standard text form of a position.

## Why they don't clash

| | Recogniser | Coach |
|---|---|---|
| Python package | `src` | `chess_coach` |
| Virtual environment | its own `.venv` | its own `.venv` |
| Dependencies | torch, opencv, chess | fastapi, chess |
| Stored data | `data/`, `models/` | one SQLite file, all tables named `coach_*` |
| Web | none | port 8421, or mounted under any path |

Both need `chess` 1.11, so they can also be installed in one environment.

## Mounting it

```python
from fastapi import FastAPI
from chess_coach.api import create_app

app = FastAPI()
app.mount("/coach", create_app("coach.db"))
```

This serves the web app at `/coach/` and the API at `/coach/api/`. The page uses relative links, so any path works. There are no user accounts: the host app must decide who may see which player's games before passing requests on.

## The calls an app needs

**After a game against a bot or a person**, send the moves:

```
POST /api/games
{"player": "Sam", "color": "white", "white": "Sam", "black": "Bot 1200",
 "result": "1-0", "date": "2026-12-16", "moves": ["e2e4", "e7e5", ...]}
```

Or send `"pgn"` in place of `"moves"`. The review runs in the background. Poll `GET /api/games/{id}` until `status` is `done`.

Each move in a review has a label, a rating, a comment and `best_uci`, the move the coach preferred. Each player has a `game_rating` out of 10. `greeting` and `farewell` are what the coach says at the start and end. If the PGN has ratings (`WhiteElo`, `BlackElo`), the Elo estimate starts from them. They are read as Chess.com ratings unless `Site` is Lichess.

**From a photo**, send the FEN that the recogniser produced:

```
POST /api/position   {"fen": "..."}
```

**To play a bot**, start a game and send each move. The answer includes the bot's reply:

```
GET  /api/bots
POST /api/play             {"player": "Sam", "bot": "kit", "color": "white"}
POST /api/play/{id}/move   {"move": "e2e4", "ply": 0}
POST /api/play/{id}/resign
```

`ply` is the number of moves played so far, so a move sent twice is refused. A finished game is reviewed automatically, and `game_id` points to the review.

**During any other game**, judge a move as it is played:

```
POST /api/try        {"fen": "...", "move": "g1f3", "voice": "white"}
```

The answer has the same shape as a move in a review, plus `good` and the new `position`. `voice` is the side the comment speaks to.

`GET /api/profile?player=Sam` returns the profile across games. `GET /api/skills?player=Sam` lists the skills, each with a `level`: beginner, intermediate or advanced. Full request and response details are at `/docs` while the server runs.

## Before shipping an app

python-chess and Stockfish are both GPL-3.0. That is fine for a personal project or a server you run yourself, but distributing an app that contains them means following the GPL. Both projects use them, so settle this before a release.
