# Chess coach

Play chess against nine bots, then go through your games with a coach. It explains the key moments, shows the best moves, and works out which skills to practise.

![Reviewing a blunder](docs/img/review.png)

A sister project to [chess-position-recogniser](https://github.com/src0210/chess-position-recogniser), which reads a board from a photo. The two are separate, and [fit together through FEN](docs/integration.md).

## What it does

**Play**
- Nine bots from about 500 to 2400, each with its own character, style and openings.
- Your rating starts at the level you pick and moves with your results.
- Look at your moves or set up a premove while your opponent thinks.
- Optional coaching comments on each move as you play. Coached games aren't rated.

![Choosing an opponent](docs/img/play.png)

- Share the screen with a friend. You each get the game to review.

**Go through a game**
- Every finished game is reviewed and added to your list. You can also bring in games from other sites as PGN.
- Step through the key moments to follow the whole game, or play through every move. The best move is drawn on the board and the top three are listed beside it.
- Move any piece, at any point, to try your own ideas and hear what the coach thinks.
- Every move gets a rating from 1 to 10, a label (brilliant to blunder) and a short comment from the coach on why. After an error, a green arrow shows the better move.
- Retry your mistakes on the board before seeing the answer.
- A rating out of 10 for the whole game, where great moves and blunders count for more than ordinary ones.
- Accuracy and an estimated Elo with its likely range, for both players.

**Across your games**
- Weaknesses ranked by the winning chances they cost you, as skills to work on. Themes include hanging pieces, forks, pins, overloaded pieces, mating nets, ignored threats, king safety and pawn structure.
- Skills grouped into beginner, intermediate and advanced, each with moments from your own games and puzzles at your level.
- Strengths, accuracy by phase, results by opening, how often you convert won games, and your trend.

## Quick start

Needs Python 3.12+ and Stockfish (`brew install stockfish`).

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
chess-coach serve                            # then open http://127.0.0.1:8421
chess-coach review game.pgn --color white    # or review in the terminal
python -m pytest
```

A typical 40-move game takes about 15 seconds on an M-series Mac.

## How good is it?

Methods are in [docs/design.md](docs/design.md).

**Elo estimate**, on the Chess.com rapid scale, tested on Lichess players held out of the fit:

| Games used | Players | Average error | Error if you always guess the mean | Real rating inside the 80% range |
|---|---|---|---|---|
| 1 | 9,377 | 281 | 325 | 81% |
| 3 | 1,192 | 262 | 359 | 78% |
| 5 | 369 | 249 | 386 | 79% |

One game says little about anyone's strength, so the app always shows the range.

**Tactic detection**, on a fresh sample of 20,000 labelled Lichess puzzles: precision is 89% for forks, 98% for discovered attacks, 83% for skewers, 84% for trapped pieces and 78% for pins. Recall is 80% for forks, 77% for trapped pieces and 41% for pins, so the coach still misses some tactics.

**Bot ratings** are averages, so a bot can play above or below its number in any one game. The bots choose moves the way people of a given rating do, using a model fitted on 34,135 positions from Lichess games. Over 24 games against each neighbour, five of the nine measured within about 130 points of their label. Rosa, Kit and Otto measured 160 to 200 stronger, and Vesper about 370 weaker. The ratings haven't been checked against human players.

## Limitations

- Ratings are fitted on Lichess games and converted to Chess.com's rapid scale with [ChessGoals' comparison](https://chessgoals.com/rating-comparison/). That is right on average, not for every player.
- The Elo estimate is fitted on games between people, so treat it with care for games against bots.
- Comments on quiet positional mistakes come from simple heuristics. They name the biggest visible difference from the best line, which isn't always the real reason.
- Standard chess only, no variants.

## Credits

Engine: [Stockfish](https://stockfishchess.org). Rules and piece images: [python-chess](https://github.com/niklasf/python-chess). Win chances and accuracy follow [Lichess's published formulas](https://lichess.org/page/accuracy). Board rules in the browser: [chess.js](https://github.com/jhlywa/chess.js) (BSD-2). Calibration games, puzzles and [opening names](https://github.com/lichess-org/chess-openings) come from Lichess's open data (CC0).
