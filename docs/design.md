# Design notes

## What other sites do

| Feature | Where it comes from | Here |
|---|---|---|
| Win chances, accuracy, error cut-offs | Lichess, published formulas and source | Same formulas |
| Move labels: brilliant, great, miss | Chess.com Game Review | Own rules, below |
| Retry your mistakes | Lichess "Learn from your mistakes" | "Find a better move" |
| Tactics found and missed, accuracy by phase | Chess.com Insights | Profile page |
| Converting won games, saving lost ones | Aimchess | "Finishing" on the profile |
| Bots with personalities | Chess.com | Nine, each with a level and a style |
| Puzzles by theme | Lichess | Skills page, aimed at your weak themes |
| Time management | Aimchess | Not yet |

## Pipeline

1. `engine.py` analyses every position with Stockfish: top three lines, 200,000 nodes each, several processes in parallel. A node limit makes results repeatable.
2. `scoring.py` turns evaluations into win chances. A move's **loss** is the drop in win chances it caused, so a slip in a won position costs little.
3. `motifs.py` names the tactics in a line. `review.py` runs it on the best line (what was missed) and on the opponent's best reply (what was allowed).
4. `positional.py` is the fallback for errors without a tactic. It compares where the played line and the best line lead.
5. `commentary.py` words the comment for each move, and `story.py` picks the key moments.
6. `elo.py` estimates strength, and `profile.py` adds up many reviews.

Games against bots run through `games.py` (rules), `bots.py` (the opponents) and `rating.py` (the player's rating). `puzzles.py` serves practice by theme. Reviews carry a version: when it goes up, old reviews are redone the next time the server starts.

## Move ratings and labels

The label sets the 1–10 rating. An ordinary good move sits at 6 or 7, which leaves room above it for moves that are hard to find. Book and forced moves are not rated.

| Brilliant | Great | Tricky | Best | Excellent | Good | Inaccuracy | Mistake | Missed chance | Blunder |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 9 | 8 | 7 | 6.5 | 6 | 5.5–4.5 | 4–3 | 4–2 | 2.5–1 |

Within a range, the rating falls as the move costs more.

| Label | Rule |
|---|---|
| Inaccuracy / mistake / blunder | Loses 5 / 10 / 15 points (Lichess's cut-offs) |
| Missed chance | A mistake that hands back what the opponent's last error gave |
| Great | The best move, every other option at least 10 points worse, and not an obvious capture, recapture or check escape. Checkmate also counts |
| Tricky | The same, but with the other options 5 to 10 points worse |
| Brilliant | A near-best move that gives up real material, without being lost afterwards or easily winning anyway |

## Key moments and comments

Stepping through the key moments should be enough to follow a game. They always include the start, the point where the opening gets its name, the move into the endgame and the finish. The biggest swings come next, about one per eight half-moves (3 to 16). Any gap longer than 10 half-moves is then filled with its most eventful move.

Comments are built from facts about the position, then worded in one of several ways. Each game works through the wordings in turn, so it doesn't repeat itself and always reads the same when reopened.

## Two strength numbers

- **Rating** comes from results against the bots (Glicko-1). It starts at the level the player picks and settles with more games. Coached games don't count.
- **Moves play like** comes from the quality of the moves, as described below. The level the player picked is its starting assumption, with a spread of 300. That spread is a judgement, not a measurement.

## Elo estimate

`scripts/calibrate_elo.py` fits it on 59,604 player-games from the October 2026 Lichess database that carry engine evaluations. Testing used 15,268 player-games by different players.

- The first version used only accuracy, average loss and error rates. It was barely better than guessing (307 against 343) and **didn't improve with more games**. Adding phase-by-phase precision more than doubled the variance explained.
- Boosted trees did only slightly better than the linear model (R² 0.31 against 0.28), so the linear one stayed.
- The result and the opponent's accuracy are left out on purpose. They would help on rated games, where opponents are matched, but mislead against bots.
- Noise is split into a per-game part, which averages out, and a per-player part, which doesn't. That keeps the range honest with many games.
- Our evaluations are shallower than Lichess's. On 24 games (`scripts/compare_engines.py`), accuracy correlated at 0.99 with no real bias, and Elo estimates differed by 69 on average.

## Bots

Stockfish scores up to 40 moves, then each bot misjudges them by a random amount, in points of win chances. Less noise makes a stronger bot. A small bonus for the kind of move it likes gives each bot its style. Stockfish's own strength setting isn't used, because it starts at 1320 and is tuned against other engines.

`scripts/calibrate_bots.py` has neighbouring bots play each other and runs the Elo estimate on their moves. The noise values come from one curve fitted through all nine bots, not from adjusting each bot to its own noisy result. Results over 24 games per pair:

| Bot | Label | Noise | Plays like | Score against the next bot |
|---|---|---|---|---|
| Pip | 500 | 13.0 | 483 ± 130 | 8% |
| Dottie | 700 | 11.4 | 620 ± 79 | 12% |
| Jasper | 900 | 10.0 | 994 ± 85 | 38% |
| Gus | 1100 | 8.9 | 1113 ± 91 | 27% |
| Rosa | 1300 | 7.8 | 1264 ± 97 | 35% |
| Kit | 1500 | 6.9 | 1682 ± 85 | 33% |
| Otto | 1750 | 5.9 | 1859 ± 106 | 23% |
| Mirela | 2000 | 5.1 | 2112 ± 104 | 25% |
| Vesper | 2400 | 3.9 | 2290 ± 126 | |

The ± is one standard error. The Elo estimate was fitted on games between people, so it is only a guide for bots.

## Tactic detection

`scripts/evaluate_motifs.py` scores the detectors on Lichess puzzles. They were tuned on one sample of 20,000; these numbers are from a fresh one (`--seed 11`):

| Theme | Precision | Recall |
|---|---|---|
| Fork | 89% | 80% |
| Discovered attack | 98% | 69% |
| Promotion | 98% | 93% |
| Skewer | 83% | 91% |
| Trapped piece | 84% | 77% |
| Pin | 78% | 41% |
| Back-rank mate | 67% | 100% |
| Overloaded piece | 60% | 16% |
| Hanging piece | 23% | 62% |
| Removing the defender | 25% | 50% |

Two changes found most of the trapped pieces that used to be missed (recall was 20%). A doomed piece often grabs something or runs before it falls, so the detector now follows it. It also checks that every escape square really loses the piece. Pins now include attacking a pinned piece again and using a square whose guard is pinned (recall was 27%).

A fork also counts when the forked queen gives herself up for the attacker and is taken back, which raised fork recall by about five points. Of the forks still missed, nearly half are in checkmate or sacrifice puzzles, where the fork is a side theme.

The last two look worse than they are. Our "hanging piece" includes pieces defended too few times, while the puzzle label needs no defender at all, and puzzles often leave out secondary themes. In the disagreements checked by hand, the statements were nearly all true. Overloading is compared with the puzzle labels for deflection, overloading and attraction, which are broader.

## Ideas for later

- Time management, from the clock times in a PGN.
- Playing friends online. Today two people share one screen; playing at a distance needs accounts first.
- Clocks for bot games.
