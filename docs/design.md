# Design notes

## What other sites do

| Feature | Where it comes from | Here |
|---|---|---|
| Win chances, accuracy, error cut-offs | Lichess, published formulas and source | Same formulas |
| Move labels: brilliant, great, miss | Chess.com Game Review | Own rules, below |
| Retry your mistakes | Lichess "Learn from your mistakes" | "Find a better move" |
| Tactics found and missed, accuracy by phase | Chess.com Insights | Profile page |
| Converting won games, saving lost ones | Aimchess | "Finishing" on the profile |
| Time management | Aimchess | Not yet |

## Pipeline

1. `engine.py` analyses every position with Stockfish: top three lines, 200,000 nodes each, several processes in parallel. A node limit makes results repeatable.
2. `scoring.py` turns evaluations into win chances. A move's **loss** is the drop in win chances it caused, so a slip in a won position costs little.
3. `motifs.py` names the tactics in a line. `review.py` runs it on the best line (what was missed) and on the opponent's best reply (what was allowed).
4. `positional.py` is the fallback for errors without a tactic. It compares where the played line and the best line lead.
5. `elo.py` estimates strength, and `profile.py` adds up many reviews.

## Move ratings and labels

The 1–10 rating is Lichess's move accuracy rescaled: 10 loses nothing, 8.3 loses 5 points of win chances, 5.6 loses 15.

| Label | Rule |
|---|---|
| Inaccuracy / mistake / blunder | Loses 5 / 10 / 15 points (Lichess's cut-offs) |
| Missed chance | A mistake that hands back what the opponent's last error gave |
| Great | The best move, every other option at least 10 points worse, and not an obvious capture, recapture or check escape |
| Brilliant | A near-best move that gives up real material, without being lost afterwards or easily winning anyway |

## Elo estimate

`scripts/calibrate_elo.py` fits it on 59,604 player-games from the October 2026 Lichess database that carry engine evaluations. Testing used 15,268 player-games by different players.

- The first version used only accuracy, average loss and error rates. It was barely better than guessing (307 against 343) and **didn't improve with more games**. Adding phase-by-phase precision more than doubled the variance explained.
- Boosted trees did only slightly better than the linear model (R² 0.31 against 0.28), so the linear one stayed.
- The result and the opponent's accuracy are left out on purpose. They would help on rated games, where opponents are matched, but mislead against bots.
- Noise is split into a per-game part, which averages out, and a per-player part, which doesn't. That keeps the range honest with many games.
- Our evaluations are shallower than Lichess's. On 24 games (`scripts/compare_engines.py`), accuracy correlated at 0.99 with no real bias, and Elo estimates differed by 69 on average.

## Tactic detection

`scripts/evaluate_motifs.py` scores the detectors on Lichess puzzles. They were tuned on one sample of 20,000; these numbers are from a second (`--seed 99`):

| Theme | Precision | Recall |
|---|---|---|
| Fork | 93% | 73% |
| Discovered attack | 96% | 66% |
| Promotion | 99% | 91% |
| Skewer | 85% | 91% |
| Trapped piece | 84% | 20% |
| Pin | 76% | 27% |
| Back-rank mate | 64% | 100% |
| Overloaded piece | 58% | 18% |
| Hanging piece | 22% | 64% |
| Removing the defender | 31% | 51% |

The last two look worse than they are. Our "hanging piece" includes pieces defended too few times, while the puzzle label needs no defender at all, and puzzles often leave out secondary themes. In the disagreements checked by hand, the statements were nearly all true. Overloading is compared with the puzzle labels for deflection, overloading and attraction, which are broader.

## Ideas for later

- Bots of different strengths and styles, with a review after each game.
- Live coaching during a game. `POST /api/try` already supports it.
- Time management, from the clock times in a PGN.
- Practice puzzles drawn from your own weak themes.
