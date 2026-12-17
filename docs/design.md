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

Games against bots run through `games.py` (rules), `bots.py` (the opponents), `human.py` (how people choose moves) and `rating.py` (the player's rating). `puzzles.py` serves practice by theme. Reviews carry a version: when it goes up, old reviews are redone the next time the server starts.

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

## Game rating

The score out of 10 for a whole game is not an average of its moves, because most moves in any game are ordinary. `scoring.game_rating` starts from how good the sound moves were. Each error then takes away a share of that, and worse errors take more. Great, tricky and brilliant moves win some of it back, or lift a clean game further.

| Game | Rating |
|---|---|
| All best moves | about 9.4 |
| All excellent moves | about 8.8 |
| Three blunders in 30 moves | about 3 |

Longer games have more chances for errors, so error costs are scaled by length. On about 50,000 Lichess player-games, the average and the spread were nearly the same from 15 moves to over 50. The profile's "average move rating" is still a plain average.

## Key moments and comments

Stepping through the key moments should be enough to follow a game. They always include the start, the point where the opening gets its name, the move into the endgame and the finish. The biggest swings come next, about one per eight half-moves (3 to 16). Any gap longer than 10 half-moves is then filled with its most eventful move.

Comments are built from facts about the position, then worded in one of several ways. Each game works through the wordings in turn, so it doesn't repeat itself and always reads the same when reopened. The coach speaks in the first person, with separate wordings for the player's own moves and the opponent's. It opens with a greeting and closes with a highlight and one thing to work on.

After an error, a green arrow shows the better move. If the same piece should have gone elsewhere, the arrow starts where the player put it. Otherwise it starts from the piece that should have moved.

## Rating scale

Every rating is on the Chess.com rapid scale. The data comes from Lichess, whose numbers run higher, so `scale.py` converts them with [ChessGoals' comparison table](https://chessgoals.com/rating-comparison/) (July 2026). Lichess rapid 1500 is about 1100 on Chess.com. The conversion is an average over many players, so it can be off for any one person. Bullet games use the blitz column, which is approximate.

## Two strength numbers

- **Rating** comes from results against the bots (Glicko-1). It starts at the level the player picks and settles with more games. Coached games don't count.
- **Moves play like** comes from the quality of the moves, as described below. The level the player picked is its starting assumption, with a spread of 300. Imported games use the rating written in the PGN instead, converted if the game is from Lichess. That spread is a judgement, not a measurement.

## Elo estimate

`scripts/calibrate_elo.py` fits it on 59,604 player-games from the October 2026 Lichess database that carry engine evaluations. Testing used 15,268 player-games by different players.

- The first version used only accuracy, average loss and error rates. It was barely better than guessing and **didn't improve with more games**. Adding phase-by-phase precision more than doubled the variance explained.
- Boosted trees did only slightly better than the linear model (R² 0.31 against 0.28), so the linear one stayed.
- The result and the opponent's accuracy are left out on purpose. They would help on rated games, where opponents are matched, but mislead against bots.
- Noise is split into a per-game part, which averages out, and a per-player part, which doesn't. That keeps the range honest with many games.
- Our evaluations are shallower than Lichess's. On 24 games (`scripts/compare_engines.py`), accuracy correlated at 0.99 with no real bias, and Elo estimates differed by 69 points on average (measured before the change of scale).

On held-out players:

| Games used | Average error | Error if you always guess the mean | Real rating inside the 80% range |
|---|---|---|---|
| 1 | 342 | 419 | 81% |
| 2 | 327 | 431 | 79% |
| 3 | 317 | 453 | 77% |
| 5 | 299 | 479 | 82% |
| 8 | 301 | 518 | 80% |

The errors are larger than in the first version because ratings are more spread out on the Chess.com scale. Compared with guessing, the estimate does slightly better than before.

## Bots

The first bots took Stockfish's moves and misjudged them at random. They mixed pointless moves with perfect ones, which is not how people play. Bots now choose moves the way people of a given rating do.

`human.py` scores each legal move on 33 features: how good it is, and what makes it natural or easy to miss (captures, checks, development, retreats and so on). The weights change smoothly with rating. `scripts/fit_human.py` fits them on 34,135 positions from real Lichess games by players rated 200 to 2500.

On held-out positions, the model's first choice is the person's move 36–44% of the time, against 29–42% for Stockfish's. It also blunders about as often as people do (8.1% against 8.9% at 1100–1400).

Each bot has four settings:

- `plays_at`: the rating whose habits it copies.
- `care`: how strongly it avoids costly moves. Stronger bots need it, because the model alone is too loose at the top.
- A style: a small bonus for the kinds of move it likes.
- An opening repertoire.

`scripts/calibrate_bots.py` has neighbouring bots play each other and runs the Elo estimate on their moves. "Swing" is how much a bot varies from game to game, compared with a person (1.0 is the same).

| Bot | Label | `plays_at` | `care` | Plays like | Swing | Score against the next bot |
|---|---|---|---|---|---|---|
| Pip | 500 | 250 | 0.0 | 542 ± 99 | 0.81 | 35% |
| Dottie | 700 | 600 | 0.0 | 651 ± 74 | 0.86 | 25% |
| Jasper | 900 | 800 | 0.2 | 885 ± 85 | 1.00 | 52% |
| Gus | 1100 | 1000 | 0.2 | 1230 ± 80 | 0.94 | 29% |
| Rosa | 1300 | 1200 | 0.4 | 1485 ± 94 | 1.10 | 46% |
| Kit | 1500 | 1400 | 0.35 | 1700 ± 90 | 1.06 | 33% |
| Otto | 1750 | 1650 | 0.6 | 1912 ± 90 | 1.06 | 27% |
| Mirela | 2000 | 1900 | 1.2 | 1970 ± 83 | 0.98 | 25% |
| Vesper | 2400 | 2300 | 10.0 | 2032 ± 104 | 0.86 |  |

Each pair played 24 games. The ± is one standard error. The Elo estimate was fitted on games between people, so it is only a guide for bots.

Rosa, Kit and Otto measured 160 to 200 above their labels, and Vesper about 370 below. Raising Vesper's `care` from 5 to 10 gave no measurable gain (2177, then 2032), so a stronger Vesper probably needs something other than more `care`. Jasper and Gus were level over their 24 games.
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
