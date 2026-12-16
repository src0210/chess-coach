"""Choose practice puzzles for each coaching theme from Lichess's CC0 puzzle database.

See scripts/evaluate_motifs.py for the download, then from the repo root:

    python scripts/build_puzzles.py data/puzzles.csv
"""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from chess_coach.review import THEMES

OUT = Path("src/chess_coach/data/puzzles.json")
BANDS = range(600, 2400, 200)
PER_BAND = 14

# Our theme -> Lichess tags that practise it. All of the second set must be absent.
TAGS = {
    "mate_in_one": ({"mateIn1"}, set()),
    "back_rank": ({"backRankMate"}, set()),
    "mating_net": ({"mateIn2", "mateIn3"}, {"backRankMate"}),
    "hanging_piece": ({"hangingPiece"}, {"mate"}),
    "fork": ({"fork"}, {"mate"}),
    "pin": ({"pin"}, {"mate"}),
    "skewer": ({"skewer"}, {"mate"}),
    "discovered_attack": ({"discoveredAttack"}, {"mate"}),
    "overloaded": ({"deflection", "overloading"}, {"mate"}),
    "removed_defender": ({"capturingDefender"}, set()),
    "trapped_piece": ({"trappedPiece"}, set()),
    "promotion": ({"promotion"}, {"mate"}),
    "calculation": ({"long", "veryLong"}, {"mate"}),
    "king_safety": ({"exposedKing", "kingsideAttack"}, set()),
    "development": ({"opening"}, set()),
    "pawn_structure": ({"pawnEndgame"}, set()),
    "passed_pawns": ({"advancedPawn"}, {"mate"}),
    "activity": ({"quietMove"}, {"mate"}),
    "ignored_threat": ({"defensiveMove"}, set()),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv")
    assert set(TAGS) == set(THEMES), set(TAGS) ^ set(THEMES)
    pools = defaultdict(list)
    with open(parser.parse_args().csv, encoding="utf-8", errors="ignore") as file:
        for row in csv.DictReader(file):
            if not row.get("Themes") or int(row["Popularity"]) < 85 or int(row["NbPlays"]) < 300:
                continue
            tags, rating = set(row["Themes"].split()), int(row["Rating"])
            band = min(max(rating // 200 * 200, BANDS[0]), BANDS[-1])
            for theme, (wanted, unwanted) in TAGS.items():
                if tags & wanted and not tags & unwanted:
                    pools[theme, band].append(row)
    rng = random.Random(0)
    puzzles = {}
    for (theme, _), rows in sorted(pools.items()):
        for row in rng.sample(rows, min(PER_BAND, len(rows))):
            entry = puzzles.setdefault(
                row["PuzzleId"],
                {"fen": row["FEN"], "moves": row["Moves"], "rating": int(row["Rating"])}
                | {"themes": []},
            )
            entry["themes"].append(theme)
    OUT.write_text(json.dumps(puzzles, separators=(",", ":")) + "\n")
    for theme in TAGS:
        print(f"{theme:<20}{sum(theme in p['themes'] for p in puzzles.values())}")
    print(len(puzzles), "puzzles ->", OUT, f"({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
