"""Score the tactic detectors against Lichess puzzles, which carry theme labels.

    curl -r 0-20971519 -o data/puzzles.csv.zst \
        https://database.lichess.org/lichess_db_puzzle.csv.zst
    zstd -dc data/puzzles.csv.zst > data/puzzles.csv
    python scripts/evaluate_motifs.py data/puzzles.csv

The labels are themselves produced by a program plus votes, and a puzzle often
omits a secondary theme, so treat precision as a lower bound.
"""

import argparse
import csv
import random
from collections import Counter, defaultdict

import chess

from chess_coach.motifs import captured_value, find_motifs

LABELS = {
    "fork": {"fork"},
    "pin": {"pin"},
    "skewer": {"skewer"},
    "discovered_attack": {"discoveredAttack", "discoveredCheck", "doubleCheck"},
    "trapped_piece": {"trappedPiece"},
    "hanging_piece": {"hangingPiece"},
    "back_rank": {"backRankMate"},
    "promotion": {"promotion"},
    "removed_defender": {"capturingDefender"},
    "overloaded": {"deflection", "overloading", "attraction"},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv")
    parser.add_argument("--puzzles", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=0, help="pick a different sample")
    parser.add_argument("--show", help="print disagreements for one theme")
    args = parser.parse_args()
    with open(args.csv, encoding="utf-8", errors="ignore") as file:
        rows = [r for r in csv.DictReader(file) if r.get("Themes")]
    rows = random.Random(args.seed).sample(rows, min(args.puzzles, len(rows)))

    counts = defaultdict(Counter)
    for row in rows:
        board = chess.Board(row["FEN"])
        setup, *solution = [chess.Move.from_uci(m) for m in row["Moves"].split()]
        paid = captured_value(board, setup)
        board.push(setup)
        themes = set(row["Themes"].split())
        mate = (len(solution) + 1) // 2 if "mate" in themes else None
        found = {m.key: m.text for m in find_motifs(board, solution, mate, paid)}
        for key, labels in LABELS.items():
            ours, theirs = key in found, bool(labels & themes)
            counts[key][ours, theirs] += 1
            if args.show == key and ours != theirs:
                kind = f"EXTRA: {found[key]}" if ours else "MISSED"
                print(kind, "|", board.fen(), "|", row["Moves"], "|", row["Themes"])

    print(f"{'theme':<20}{'labelled':>9}{'precision':>11}{'recall':>8}")
    for key, c in counts.items():
        both, extra, missed = c[True, True], c[True, False], c[False, True]
        precision = both / (both + extra) if both + extra else 0
        recall = both / (both + missed) if both + missed else 0
        print(f"{key:<20}{both + missed:>9}{precision:>11.0%}{recall:>8.0%}")


if __name__ == "__main__":
    main()
