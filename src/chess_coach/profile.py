"""Builds a player profile from many reviewed games: strengths, weaknesses, trend."""

from collections import defaultdict
from statistics import fmean

from chess_coach import elo
from chess_coach.review import CLASSES, ERRORS, THEMES

MIN_GAMES_FOR_TREND = 4
MIN_SIGHTINGS = 3  # a theme needs this many occurrences before we call it a pattern
MAX_EXAMPLES = 5
WINNING, LOSING = 80, 20  # win% that counts as a won or lost position


def build_profile(
    games: list[dict], level: float | None = None, examples: int = MAX_EXAMPLES
) -> dict:
    """`games` are {"id", "color", "date", "opponent", "review"}, oldest first.

    `level` is the rating the player gave themselves, used as a starting point.
    """
    sides = [_side(g) for g in games]
    scores = [s["elo_score"] for s in sides if s["elo_score"] is not None]
    estimate = elo.combine(scores, level=level)
    themes = _themes(games, examples)
    return {
        "games": len(games),
        "results": _results(games),
        "elo": estimate.to_dict() if estimate else None,
        "accuracy": _mean([s["accuracy"] for s in sides]),
        "move_rating": _mean([s["move_rating"] for s in sides]),
        "counts": {c: sum(s["counts"][c] for s in sides) for c in CLASSES},
        "phases": _phases(sides),
        "openings": _openings(games),
        "conversion": _conversion(games),
        "weaknesses": [t for t in themes if t["verdict"] == "weakness"],
        "strengths": sorted(
            (t for t in themes if t["verdict"] == "strength"),
            key=lambda t: -t["found"],
        ),
        "unproven": [t for t in themes if t["verdict"] == "unproven"],
        "trend": _trend(games, sides),
    }


def _side(game: dict) -> dict:
    return game["review"]["players"][game["color"]]


def _own_moves(game: dict) -> list[dict]:
    return [m for m in game["review"]["moves"] if m["color"] == game["color"]]


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(fmean(values), 1) if values else None


def score_of(result: str, color: str) -> float | None:
    """1 win, 0.5 draw, 0 loss, None if unfinished."""
    white = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(result)
    if white is None:
        return None
    return white if color == "white" else 1 - white


def _results(games) -> dict:
    scores = [score_of(g["review"]["result"], g["color"]) for g in games]
    return {"won": scores.count(1), "drawn": scores.count(0.5), "lost": scores.count(0)}


def _phases(sides) -> dict:
    """Accuracy per phase over all moves, so long games count for more."""
    result = {}
    for phase in ("opening", "middlegame", "endgame"):
        rows = [s["phases"][phase] for s in sides if phase in s["phases"]]
        moves = sum(r["moves"] for r in rows)
        if moves:
            total = sum(r["accuracy"] * r["moves"] for r in rows)
            result[phase] = {"moves": moves, "accuracy": round(total / moves, 1)}
    return result


def _openings(games) -> list[dict]:
    groups = defaultdict(list)
    for game in games:
        opening = game["review"]["opening"]
        if opening:
            # "Sicilian Defense: Najdorf Variation" -> "Sicilian Defense"
            groups[opening["name"].split(":")[0], game["color"]].append(game)
    rows = []
    for (name, color), group in groups.items():
        scores = [score_of(g["review"]["result"], g["color"]) for g in group]
        scores = [s for s in scores if s is not None]
        rows.append(
            {
                "name": name,
                "color": color,
                "games": len(group),
                "score": round(100 * fmean(scores)) if scores else None,
                "accuracy": _mean([_side(g)["accuracy"] for g in group]),
            }
        )
    return sorted(rows, key=lambda r: (-r["games"], r["name"]))


def _conversion(games) -> dict:
    """How often won positions were won, and lost positions were saved."""
    ahead = converted = behind = saved = 0
    for game in games:
        score = score_of(game["review"]["result"], game["color"])
        wins = [m["win_after"] for m in _own_moves(game)]
        if score is None or not wins:
            continue
        if max(wins) >= WINNING:
            ahead += 1
            converted += score == 1
        if min(wins) <= LOSING:
            behind += 1
            saved += score > 0
    return {"winning": ahead, "converted": converted, "losing": behind, "saved": saved}


def _themes(games, max_examples: int) -> list[dict]:
    """One row per theme: how often it was found, missed and allowed, and its cost.

    A costly move can show several themes. Its cost is shared between them, so the
    totals never add up to more than was really lost.
    """
    rows = {
        key: {"found": 0, "missed": 0, "allowed": 0, "cost": 0.0, "examples": []} for key in THEMES
    }
    for game in games:
        for move in _own_moves(game):
            for key in {m["key"] for m in move["found"]}:
                rows[key]["found"] += 1
            if move["class"] not in ERRORS:
                continue
            missed = {m["key"] for m in move["missed"]}
            allowed = {m["key"] for m in move["allowed"]}
            if move["positional"]:
                allowed.add(move["positional"])
            keys = missed | allowed
            for key in keys:
                row = rows[key]
                row["missed"] += key in missed
                row["allowed"] += key in allowed
                row["cost"] += move["loss"] / len(keys)
                row["examples"].append(
                    {
                        "game": game["id"],
                        "ply": move["ply"],
                        "opponent": game["opponent"],
                        "move": f"{move['number']}{'.' if move['color'] == 'white' else '...'}"
                        f"{move['san']}",
                        "loss": move["loss"],
                        "fen": game["review"]["positions"][move["ply"] - 1]["fen"],
                        "comment": move["comment"],
                        "color": move["color"],
                    }
                )
    result = []
    for key, row in rows.items():
        errors = len(row["examples"])
        if not errors and not row["found"]:
            continue
        chances = row["found"] + row["missed"]
        find_rate = round(100 * row["found"] / chances) if chances else None
        if row["found"] >= MIN_SIGHTINGS and find_rate >= 70 and row["allowed"] < row["found"]:
            verdict = "strength"
        elif errors >= MIN_SIGHTINGS:
            verdict = "weakness"
        else:
            verdict = "unproven"
        name, advice = THEMES[key]
        row["examples"].sort(key=lambda e: -e["loss"])
        result.append(
            {
                "key": key,
                "name": name,
                "advice": advice,
                "verdict": verdict,
                "found": row["found"],
                "missed": row["missed"],
                "allowed": row["allowed"],
                "find_rate": find_rate,
                "cost_per_game": round(row["cost"] / len(games), 1),
                "examples": row["examples"][:max_examples],
            }
        )
    return sorted(result, key=lambda t: (-t["cost_per_game"], t["name"]))


def _trend(games, sides) -> dict:
    points = [
        {"game": g["id"], "date": g["date"], "accuracy": s["accuracy"]}
        for g, s in zip(games, sides, strict=True)
    ]
    change = None
    if len(points) >= MIN_GAMES_FOR_TREND:
        values = [p["accuracy"] for p in points if p["accuracy"] is not None]
        half = len(values) // 2
        change = round(fmean(values[half:]) - fmean(values[:half]), 1)
    return {"points": points, "change": change}
