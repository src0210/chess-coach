"""Measure how strongly the bots play, to set their ratings honestly.

Two independent measurements:

1. Human scale. The bots play each other, the games are analysed, and the Elo model
   (fitted on people's games) says which rating plays with the same quality, and whether
   the bot swings from game to game more than a person does.
2. Results. Neighbouring bots and Stockfish's own limited levels play matches, which
   gives the gaps between bots. Stockfish's scale is for engines, not people.

    python scripts/calibrate_bots.py --games 40
"""

import argparse
import itertools
import math
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from statistics import fmean, stdev

import chess
import chess.engine

from chess_coach import bots, elo
from chess_coach.engine import EnginePool, find_stockfish

ANCHORS = (1320, 1600, 1900, 2200, 2500)
MAX_PLIES = 160


def play_game(white, black, engine, seed):
    """Returns (boards, white score). Players are Bots or callables."""
    rng = random.Random(seed)
    board = chess.Board()
    # Two random opening moves each would distort style, so vary only by seed.
    while not board.is_game_over(claim_draw=True) and board.ply() < MAX_PLIES:
        player = white if board.turn else black
        if isinstance(player, bots.Bot):
            move = bots.choose_move(board, player, engine, rng)
        else:
            move = player(board)
        board.push(move)
    result = board.result(claim_draw=True)
    score = {"1-0": 1.0, "0-1": 0.0}.get(result, 0.5)
    if result == "*":
        cp = engine.analyse(board, 1, nodes=100_000).capped_cp
        score = 1.0 if cp > 300 else 0.0 if cp < -300 else 0.5
    return board, score


def signals(board, engine, nodes):
    """The Elo model's strength signal for both sides of a game."""
    replay, cps = chess.Board(), []
    for move in [None, *board.move_stack]:
        if move:
            replay.push(move)
        cps.append(engine.analyse(replay, 1, nodes=nodes).capped_cp)
    if len(cps) < 2 * elo.MIN_MOVES + 2:
        return None
    return [elo.game_score(elo.features(cps, white, "rapid")) for white in (True, False)]


def human_rating(scores):
    """Rating whose typical signal matches the average. Not shrunk to the mean."""
    m = elo._model()
    return (fmean(scores) - m["intercept"]) / m["slope"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--games", type=int, default=40, help="per pairing")
    parser.add_argument("--nodes", type=int, default=60_000, help="per analysed position")
    parser.add_argument("--stockfish", action="store_true", help="also play its levels")
    parser.add_argument("--plays-at", help="try other values, e.g. pip=400,gus=950")
    parser.add_argument("--only", help="just these bots, e.g. pip,gus")
    args = parser.parse_args()
    changes = dict(p.split("=") for p in args.plays_at.split(",")) if args.plays_at else {}
    roster = [replace(b, plays_at=int(changes.get(b.id, b.plays_at))) for b in bots.BOTS]
    if args.only:
        roster = [b for b in roster if b.id in args.only.split(",")]

    points = defaultdict(float)
    played = defaultdict(int)
    quality = defaultdict(list)
    with EnginePool(workers=6) as engine, ThreadPoolExecutor(6) as threads:

        def job(task):
            first, second, seed = task
            white, black = (first, second) if seed % 2 == 0 else (second, first)
            board, score = play_game(white, black, engine, seed)
            return first, second, seed, score, signals(board, engine, args.nodes)

        pairs = list(itertools.pairwise(roster))
        tasks = [(a, b, s) for a, b in pairs for s in range(args.games)]
        for a, b, seed, score, both in threads.map(job, tasks):
            points[a.id, b.id] += score if seed % 2 == 0 else 1 - score
            played[a.id, b.id] += 1
            if both:
                quality[a.id].append(both[seed % 2])
                quality[b.id].append(both[1 - seed % 2])

        person = math.sqrt(elo._model()["game_var"])
        print(
            f"{'bot':<9}{'at':>6}{'label':>6}{'plays like':>12}{'+-':>5}{'swing':>7}"
            "   score against next (swing: 1.0 varies from game to game like a person)"
        )
        for i, bot in enumerate(roster):
            scores = quality[bot.id]
            error = stdev(scores) / math.sqrt(len(scores)) / elo._model()["slope"]
            line = f"{bot.id:<9}{bot.plays_at:>6}{bot.rating:>6}"
            line += f"{human_rating(scores):>12.0f}{error:>5.0f}{stdev(scores) / person:>7.2f}"
            if i + 1 < len(roster):
                key = bot.id, roster[i + 1].id
                share = min(0.99, max(0.01, points[key] / played[key]))
                gap = 400 * math.log10(1 / share - 1)
                line += f"   {share:.0%} (about {gap:+.0f} Elo)"
            print(line, flush=True)

    if not args.stockfish:
        return
    print("\nAgainst Stockfish's limited levels (engine scale):")
    with EnginePool(workers=4) as engine, ThreadPoolExecutor(4) as threads:

        def match(task):
            bot, level, seed = task
            rival = chess.engine.SimpleEngine.popen_uci(find_stockfish())
            rival.configure({"UCI_LimitStrength": True, "UCI_Elo": level, "Threads": 1})
            try:

                def move(board):
                    return rival.play(board, chess.engine.Limit(time=0.05)).move

                white, black = (bot, move) if seed % 2 == 0 else (move, bot)
                _, score = play_game(white, black, engine, seed)
                return bot.id, level, score if seed % 2 == 0 else 1 - score
            finally:
                rival.quit()

        tasks = [
            (bot, level, seed)
            for bot in roster[3:]
            for level in ANCHORS
            if abs(level - bot.rating) <= 350
            for seed in range(max(10, args.games // 2))
        ]
        totals = defaultdict(list)
        for bot_id, level, score in threads.map(match, tasks):
            totals[bot_id, level].append(score)
        for (bot_id, level), scores in totals.items():
            print(f"{bot_id:<9} vs {level}: {fmean(scores):.0%} of {len(scores)}")


if __name__ == "__main__":
    main()
