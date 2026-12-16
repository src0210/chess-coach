"""Turn Lichess's CC0 opening list into a position lookup.

Download a.tsv to e.tsv from https://github.com/lichess-org/chess-openings into
data/, then run this from the repo root. Keyed by position, so transpositions
are recognised. Positions on the way to a named opening get a null name.
"""

import csv
import io
import json
from pathlib import Path

import chess.pgn

table = {}
for letter in "abcde":
    with open(f"data/{letter}.tsv", encoding="utf-8") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            board = chess.Board()
            for move in chess.pgn.read_game(io.StringIO(row["pgn"])).mainline_moves():
                board.push(move)
                table.setdefault(board.epd(), None)
            table[board.epd()] = [row["eco"], row["name"]]

out = Path("src/chess_coach/data/openings.json")
out.write_text(json.dumps(table, separators=(",", ":"), ensure_ascii=False))
print(len(table), "positions ->", out)
