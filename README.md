# Chess coach

Reviews your chess games with Stockfish: walks you through the key moments, shows the best moves in every position, and builds a picture of what to work on across your games.

![Reviewing a blunder](docs/img/review.png)

A sister project to [chess-position-recogniser](https://github.com/src0210/chess-position-recogniser), which reads a board from a photo. The two are separate, and [fit together through FEN](docs/integration.md).

## What it does

**Single games**
- Play through the game with buttons or arrow keys, with the top three engine moves drawn on the board. Click any move in an engine line to step into it.
- Every move gets a rating from 1 to 10, a label (brilliant to blunder) and a short comment on why.
- Jump between key moments, and retry your mistakes on the board before seeing the answer.
- Accuracy, average move rating and an estimated Elo with its likely range, for both players.

**Across your games**
- Weaknesses ranked by the winning chances they cost you, each with example moves to revisit. Themes include hanging pieces, forks, pins, overloaded pieces, mating nets, ignored threats, king safety and pawn structure.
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

**Elo estimate**, on Lichess players held out of the fit:

| Games used | Players | Average error | Error if you always guess the mean | Real rating inside the 80% range |
|---|---|---|---|---|
| 1 | 9,377 | 281 | 325 | 81% |
| 3 | 1,192 | 262 | 359 | 78% |
| 5 | 369 | 249 | 386 | 79% |

One game says little about anyone's strength, so the app always shows the range.

**Tactic detection**, on a fresh sample of 20,000 labelled Lichess puzzles: precision is 93% for forks, 96% for discovered attacks, 85% for skewers, 84% for trapped pieces and 76% for pins. Recall is lower for some (27% for pins, 20% for trapped pieces), so the coach misses some tactics.

## Limitations

- Elo is on the Lichess scale, which usually reads higher than FIDE or Chess.com. It is fitted on games between people, so treat it with care for games against bots.
- Comments on quiet positional mistakes come from simple heuristics. They name the biggest visible difference from the best line, which isn't always the real reason.
- Standard chess only, no variants.

## Credits

Engine: [Stockfish](https://stockfishchess.org). Rules and piece images: [python-chess](https://github.com/niklasf/python-chess). Win chances and accuracy follow [Lichess's published formulas](https://lichess.org/page/accuracy). Calibration games, puzzles and [opening names](https://github.com/lichess-org/chess-openings) come from Lichess's open data (CC0).
