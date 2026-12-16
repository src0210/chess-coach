"""Check that our quick analysis agrees with the Lichess evals the Elo model was
fitted on: same games, both sets of evals, compare accuracy and Elo signal.

    python scripts/compare_engines.py data/head.pgn --games 30 --nodes 200000
"""

import argparse
import io
import random
from statistics import correlation, fmean

import chess.pgn
from calibrate_elo import evals, read_games

from chess_coach import elo, scoring
from chess_coach.engine import EnginePool


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pgn")
    parser.add_argument("--games", type=int, default=30)
    parser.add_argument("--nodes", type=int, default=200_000)
    args = parser.parse_args()

    pool = []
    for headers, movetext in read_games(args.pgn):
        cps = evals(movetext)
        if cps and len(cps) > 2 * elo.MIN_MOVES:
            pool.append((headers, movetext, cps))
        if len(pool) == 5000:
            break
    sample = random.Random(1).sample(pool, args.games)

    rows = []
    with EnginePool(nodes=args.nodes) as engine:
        for headers, movetext, theirs in sample:
            board = chess.pgn.read_game(io.StringIO(movetext))
            boards = [board.board()]
            for move in board.mainline_moves():
                following = boards[-1].copy()
                following.push(move)
                boards.append(following)
            ours = [e.capped_cp for e in engine.analyse_many(boards)]
            speed = elo.speed_of(headers["TimeControl"])
            for white in (True, False):
                row = []
                for cps in (theirs, ours):
                    wins = [scoring.win_percent(c) for c in cps]
                    row.append(scoring.game_accuracy(wins, white))
                    score = elo.game_score(elo.features(cps, white, speed))
                    row.append(elo.combine([score]).rating)
                rows.append(row)
    lichess_acc, lichess_elo, our_acc, our_elo = zip(*rows, strict=True)
    for name, a, b in (
        ("accuracy", lichess_acc, our_acc),
        ("Elo estimate", lichess_elo, our_elo),
    ):
        bias = fmean(y - x for x, y in zip(a, b, strict=True))
        gap = fmean(abs(y - x) for x, y in zip(a, b, strict=True))
        r = correlation(a, b)
        print(f"{name}: correlation {r:.3f}, bias {bias:+.1f}, average gap {gap:.1f}")


if __name__ == "__main__":
    main()
