"""Command line: `chess-coach review game.pgn` and `chess-coach serve`."""

import argparse
import sys
from pathlib import Path

from chess_coach.engine import DEFAULT_NODES, EngineNotFound, EnginePool
from chess_coach.review import InvalidGame, games_from_pgn, review_game

DEFAULT_PORT = 8421


def main() -> None:
    parser = argparse.ArgumentParser(prog="chess-coach")
    commands = parser.add_subparsers(dest="command", required=True)
    review = commands.add_parser("review", help="review the first game in a PGN file")
    review.add_argument("pgn", type=Path)
    review.add_argument("--color", choices=("white", "black"), help="the side you played")
    review.add_argument("--nodes", type=int, default=DEFAULT_NODES)
    serve = commands.add_parser("serve", help="open the web app")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--db", type=Path, default=Path("data/coach.db"))
    args = parser.parse_args()
    try:
        if args.command == "review":
            _review(args)
        else:
            _serve(args)
    except (InvalidGame, EngineNotFound, OSError) as error:
        sys.exit(f"chess-coach: {error}")


def _review(args) -> None:
    game = games_from_pgn(args.pgn.read_text(encoding="utf-8-sig"))[0]
    with EnginePool(nodes=args.nodes) as engine:
        result = review_game(game, engine, args.color)
    opening = result["opening"]
    print(opening["name"] if opening else "No named opening")
    for side in result["players"].values():
        line = f"{side['name']}: accuracy {side['accuracy']}, moves {side['move_rating']}/10"
        if side["elo"]:
            e = side["elo"]
            line += f", played like {e['rating']} (likely {e['low']}-{e['high']})"
        print(line)
    for r in result["moves"]:
        marker = "*" if r["ply"] in result["key_moments"] else " "
        dots = "." if r["color"] == "white" else "..."
        move = f"{r['number']}{dots}{r['san']}"
        print(f"{marker} {move:<12}{r['rating']:>5}  {r['class']:<11}{r['comment']}")


def _serve(args) -> None:
    import uvicorn

    from chess_coach.api import create_app

    print(f"Chess coach: http://127.0.0.1:{args.port}")
    uvicorn.run(create_app(args.db), host="127.0.0.1", port=args.port, log_level="warning")
