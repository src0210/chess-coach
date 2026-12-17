"""Fit the Elo model on Lichess games that carry Stockfish evals.

Lichess ratings are first moved onto the app's scale (scale.py).

Get a slice of the open database (CC0), then run this from the repo root:

    curl -r 0-125829119 -o data/lichess_2026-10_head.pgn.zst \
        https://database.lichess.org/standard/lichess_db_standard_rated_2026-10.pgn.zst
    zstd -dc data/lichess_2026-10_head.pgn.zst > data/head.pgn
    python scripts/calibrate_elo.py data/head.pgn
"""

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np

from chess_coach import elo, scale, scoring

OUT = Path("src/chess_coach/data/elo_model.json")
HEADER = re.compile(r'^\[(\w+) "(.*)"\]')
EVAL = re.compile(r"\[%eval (#?)(-?[\d.]+)\]")


def read_games(path):
    headers = {}
    with open(path, encoding="utf-8", errors="ignore") as file:
        for line in file:
            if match := HEADER.match(line):
                if match[1] == "Event":
                    headers = {}
                headers[match[1]] = match[2]
            elif "[%eval" in line:
                yield headers, line


def evals(movetext):
    cps = [scoring.START_CP]
    for hash_mark, number in EVAL.findall(movetext):
        if hash_mark:
            cps.append(scoring.to_centipawns(None, -1 if number.startswith("-") else 1))
        else:
            cps.append(scoring.to_centipawns(round(float(number) * 100), None))
    plies = movetext.count("[%clk")
    if "#" in re.sub(r"\{[^}]*\}", "", movetext):  # the mating move has no eval
        cps.append(scoring.CP_CEILING if len(cps) % 2 else -scoring.CP_CEILING)
    return cps if len(cps) - 1 == plies else None


def load(path):
    rows, ratings, players = [], [], []
    for headers, movetext in read_games(path):
        if "BOT" in (headers.get("WhiteTitle"), headers.get("BlackTitle")):
            continue
        cps = evals(movetext)
        if cps is None or len(cps) - 1 < 2 * elo.MIN_MOVES:
            continue
        speed = elo.speed_of(headers.get("TimeControl"))
        for side in ("White", "Black"):
            if not headers.get(side + "Elo", "?").isdigit():
                continue
            rows.append(elo.features(cps, side == "White", speed))
            ratings.append(scale.from_lichess(int(headers[side + "Elo"]), speed))
            players.append(headers[side])
    return np.array(rows), np.array(ratings, float), np.array(players)


def fit(x, y, players):
    # Ridge regression on standardised features, then undo the scaling.
    mean, sd = x.mean(axis=0), x.std(axis=0)
    z = (x - mean) / sd
    weights = np.linalg.solve(z.T @ z + 10 * np.eye(z.shape[1]), z.T @ (y - y.mean())) / sd
    bias = y.mean() - weights @ mean
    score = bias + x @ weights
    slope, intercept = np.polyfit(y, score, 1)
    residual = score - (intercept + slope * y)

    # Split the noise into per-player and per-game parts using repeat players.
    groups = defaultdict(list)
    for name, r in zip(players, residual):
        groups[name].append(r)
    repeat = [np.array(g) for g in groups.values() if len(g) > 1]
    within = sum(((g - g.mean()) ** 2).sum() for g in repeat)
    game_var = within / sum(len(g) - 1 for g in repeat)
    player_var = max(0.0, residual.var() - game_var)
    return {
        "bias": bias,
        "weights": weights.tolist(),
        "slope": slope,
        "intercept": intercept,
        "game_var": game_var,
        "player_var": player_var,
        "rating_mean": y.mean(),
        "rating_sd": y.std(),
    }


def evaluate(model, x, y, players, min_games):
    """Error over players with at least `min_games`, using that many of their games."""
    groups = defaultdict(list)
    for i, name in enumerate(players):
        groups[name].append(i)
    errors, guess_errors, inside = [], [], []
    for index in groups.values():
        if len(index) < min_games:
            continue
        index = index[:min_games]
        estimate = elo.combine([elo.game_score(x[i], model) for i in index], model)
        truth = y[index].mean()
        errors.append(abs(estimate.rating - truth))
        guess_errors.append(abs(model["rating_mean"] - truth))
        inside.append(estimate.low <= truth <= estimate.high)
    return len(errors), *(float(np.mean(v)) for v in (errors, guess_errors, inside))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pgn")
    x, y, players = load(parser.parse_args().pgn)
    # Split by player, so nobody is in both halves.
    bucket = np.array([sum(map(ord, p)) * 2654435761 % 2**32 % 5 for p in players])
    train, test = bucket != 0, bucket == 0
    model = fit(x[train], y[train], players[train])

    print(f"{train.sum()} training and {test.sum()} test player-games")
    report = {}
    for n in (1, 2, 3, 5, 8):
        count, error, guess, coverage = evaluate(model, x[test], y[test], players[test], n)
        print(
            f"{n} game(s), {count} players: off by {error:.0f} on average "
            f"(guessing the mean: {guess:.0f}), 80% range holds {coverage:.0%}"
        )
        report[str(n)] = {
            "players": count,
            "mean_error": round(error),
            "guess_mean_error": round(guess),
            "range_coverage": round(coverage, 3),
        }
    model["held_out"] = report
    model["source"] = "Lichess open database (CC0), start of 2026-10, games with evals"
    assert all(math.isfinite(w) for w in model["weights"])
    OUT.write_text(json.dumps(model, indent=2) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
