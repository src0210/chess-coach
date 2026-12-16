# Using the coach inside a bigger app

The coach and [chess-position-recogniser](https://github.com/src0210/chess-position-recogniser) share no code. They meet at FEN, the standard text form of a position.

## Why they don't clash

| | Recogniser | Coach |
|---|---|---|
| Python package | `src` | `chess_coach` |
| Virtual environment | its own `.venv` | its own `.venv` |
| Dependencies | torch, opencv, chess | fastapi, chess |
| Stored data | `data/`, `models/` | one SQLite file, table `coach_games` |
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

## The three calls an app needs

**After a game against a bot or a person**, send the moves:

```
POST /api/games
{"player": "Sam", "color": "white", "white": "Sam", "black": "Bot 1200",
 "result": "1-0", "date": "2026-12-16", "moves": ["e2e4", "e7e5", ...]}
```

Or send `"pgn"` in place of `"moves"`. The review runs in the background. Poll `GET /api/games/{id}` until `status` is `done`.

**From a photo**, send the FEN that the recogniser produced:

```
POST /api/position   {"fen": "..."}
```

**During a game**, judge a move as it is played:

```
POST /api/try        {"fen": "...", "move": "g1f3"}
```

`GET /api/profile?player=Sam` returns the profile across games. Full request and response details are at `/docs` while the server runs.

## Before shipping an app

python-chess and Stockfish are both GPL-3.0. That is fine for a personal project or a server you run yourself, but distributing an app that contains them means following the GPL. Both projects use them, so settle this before a release.
