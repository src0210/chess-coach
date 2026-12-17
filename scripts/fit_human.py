"""Fit the move-choice model in human.py on real Lichess games.

Takes positions from games across the rating range, has Stockfish score every legal
move, then finds the weights that best explain which move the person played.
See calibrate_elo.py for getting the games.

    python scripts/fit_human.py data/head.pgn
"""

import argparse
import io
import json
import pickle
import random
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.pgn
import numpy as np

from chess_coach import elo, human, scale
from chess_coach.engine import EnginePool

OUT = Path("src/chess_coach/data/human_model.json")
HEADER = re.compile(r'^\[(\w+) "(.*)"\]')
BINS = range(200, 2500, 100)
PER_GAME = 5
MIN_CLOCK = 30  # seconds: leave out time scrambles


def games(path):
    headers = {}
    with open(path, encoding="utf-8", errors="ignore") as file:
        for line in file:
            if match := HEADER.match(line):
                if match[1] == "Event":
                    headers = {}
                headers[match[1]] = match[2]
            elif line.startswith("1. "):
                yield headers, line


def sample(path, per_bin, rng):
    """(moves so far, the move played, rating) with every rating band equally present."""
    wanted = defaultdict(list)
    for headers, text in games(path):
        if "BOT" in (headers.get("WhiteTitle"), headers.get("BlackTitle")):
            continue
        speed = elo.speed_of(headers.get("TimeControl"))
        if speed == "bullet":
            continue
        try:
            ratings = [scale.from_lichess(int(headers[k]), speed) for k in ("WhiteElo", "BlackElo")]
        except (KeyError, ValueError):
            continue
        sides = [s for s in (0, 1) if len(wanted[int(ratings[s] // 100)]) < per_bin]
        if not sides or rng.random() < 0.3:
            continue
        game = chess.pgn.read_game(io.StringIO(text))
        nodes = list(game.mainline())
        for side in sides:
            own = [
                i
                for i, n in enumerate(nodes)
                if i % 2 == side and i >= 4 and (n.clock() or 0) >= MIN_CLOCK
            ]
            for i in rng.sample(own, min(PER_GAME, len(own))):
                moves = [n.move.uci() for n in nodes[:i]]
                row = (moves, nodes[i].move.uci(), ratings[side], headers["Site"])
                wanted[int(ratings[side] // 100)].append(row)
        if all(len(wanted[b // 100]) >= per_bin for b in BINS):
            break
    return [row for b in BINS for row in wanted[b // 100][:per_bin]]


def score_chunk(rows):
    found = []
    with EnginePool(workers=1, nodes=human.NODES) as engine:
        for moves, played, rating, site in rows:
            board = chess.Board()
            for uci in moves:
                board.push_uci(uci)
            if board.legal_moves.count() < 2:
                continue
            evaluation = engine.analyse(board, human.LINES)
            choices = [line.moves[0].uci() for line in evaluation.lines]
            if played not in choices:
                continue
            white = board.turn
            best = evaluation.lines[0].win_for(white)
            found.append(
                {
                    "x": np.array(human.features(board, evaluation), np.float32),
                    "y": choices.index(played),
                    "loss": np.array([best - x.win_for(white) for x in evaluation.lines]),
                    "rating": rating,
                    "site": site,
                }
            )
    return found


def stack(rows):
    """All moves of all positions in one table, with the position each belongs to."""
    size = [len(r["x"]) for r in rows]
    owner = np.repeat(np.arange(len(rows)), size)
    x = np.concatenate([r["x"] for r in rows])
    bend = np.array([(1.0, *human.blend(r["rating"])) for r in rows])[owner]
    wide = (x[:, :, None] * bend[:, None, :]).reshape(len(x), -1)
    starts = np.concatenate([[0], np.cumsum(size)[:-1]])
    return wide, owner, starts, starts + np.array([r["y"] for r in rows])


def chances(table, weights):
    wide, owner, starts, _ = table
    score = wide @ weights
    score -= np.maximum.reduceat(score, starts)[owner]
    odds = np.exp(score)
    return odds / np.add.reduceat(odds, starts)[owner]


def fit(table, ridge=3.0, steps=25):
    """Newton's method on the conditional logit, halving any step that overshoots."""
    wide, owner, starts, chosen = table

    def quality(w):
        return np.log(chances(table, w)[chosen] + 1e-300).sum() - ridge * (w @ w) / 2

    weights = np.zeros(wide.shape[1])
    now = quality(weights)
    for _ in range(steps):
        p = chances(table, weights)
        mean = np.add.reduceat(wide * p[:, None], starts)
        slope = wide[chosen].sum(0) - mean.sum(0) - ridge * weights
        curve = (wide * p[:, None]).T @ wide - mean.T @ mean + ridge * np.eye(len(weights))
        step = np.linalg.solve(curve, slope)
        while (new := quality(weights + step)) < now and np.abs(step).max() > 1e-6:
            step /= 2
        weights += step
        if new - now < 1e-3:
            break
        now = new
    return weights


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pgn")
    parser.add_argument("--per-bin", type=int, default=1500, help="positions per 100 points")
    parser.add_argument("--cache", default="data/human_positions.pkl")
    args = parser.parse_args()
    if not Path(args.cache).exists():
        rows = sample(args.pgn, args.per_bin, random.Random(1))
        print(len(rows), "positions", flush=True)
        random.Random(2).shuffle(rows)
        chunks = [rows[i : i + 200] for i in range(0, len(rows), 200)]
        with ProcessPoolExecutor(7) as pool:
            done = [r for chunk in pool.map(score_chunk, chunks) for r in chunk]
        Path(args.cache).write_bytes(pickle.dumps(done))
    rows = pickle.loads(Path(args.cache).read_bytes())
    # Split by game, so no game is in both halves.
    test = [r for r in rows if sum(map(ord, r["site"])) % 5 == 0]
    train = [r for r in rows if sum(map(ord, r["site"])) % 5]
    weights = fit(stack(train))
    table = stack(test)
    p = chances(table, weights)
    _, owner, starts, chosen = table
    loss = np.concatenate([r["loss"] for r in test])
    rating = np.array([r["rating"] for r in test])
    top = np.maximum.reduceat(p, starts) == p[chosen]
    engine_top = np.array([r["y"] == 0 for r in test])
    print(f"{len(train)} training and {len(test)} test positions")
    print("rating   matches  engine's  | blunders (15+): people model | mean loss: people model")
    for low in range(200, 2300, 300):
        at = (rating >= low) & (rating < low + 300)
        moves = at[owner]
        print(
            f"{low:>6}  {top[at].mean():>7.1%}  {engine_top[at].mean():>7.1%}  |"
            f" {(loss[chosen][at] >= 15).mean():>18.1%}"
            f" {(p * (loss >= 15))[moves].sum() / at.sum():>5.1%} |"
            f" {loss[chosen][at].mean():>15.2f} {(p * loss)[moves].sum() / at.sum():>5.2f}"
        )
    everything = fit(stack(rows)).reshape(-1, 3)
    report = {"features": list(human.NAMES), "positions": len(rows), "nodes": human.NODES}
    report["weights"] = [[round(float(v), 4) for v in row] for row in everything]
    report["source"] = "Lichess open database (CC0), start of 2026-10"
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
