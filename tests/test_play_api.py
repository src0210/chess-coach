import chess
import pytest

from chess_coach import puzzles
from chess_coach.review import THEMES
from tests.test_api import wait_for

ANN = {"player": "Ann", "bot": "pip", "color": "white"}


def start(client, **changes):
    return client.post("/api/play", json=ANN | changes).json()


def move(client, game, uci):
    return client.post(
        f"/api/play/{game['id']}/move", json={"move": uci, "ply": len(game["moves"])}
    )


def test_the_bot_answers_each_move(client):
    game = start(client)
    assert game["moves"] == [] and game["said"]
    after = move(client, game, "e2e4").json()
    assert after["moves"][0] == "e2e4" and len(after["moves"]) == 2
    assert client.get(f"/api/play/{game['id']}").json()["moves"] == after["moves"]


def test_the_bot_opens_as_white(client):
    assert len(start(client, color="black")["moves"]) == 1


def test_bad_and_repeated_moves_are_refused(client):
    game = start(client)
    assert move(client, game, "e2e5").status_code == 422
    assert move(client, game, "e2e4").status_code == 200
    assert move(client, game, "d2d4").status_code == 409  # sent twice
    assert client.post("/api/play", json=ANN | {"bot": "nobody"}).status_code == 404


def test_a_lost_game_is_rated_reviewed_and_in_the_history(client):
    client.put("/api/player", json={"name": "Ann", "start_rating": 1100})
    game = move(client, start(client), "e2e4").json()
    over = client.post(f"/api/play/{game['id']}/resign").json()
    assert over["result"] == "0-1" and over["score"] == 0
    assert over["rating"]["before"] == 1100 > over["rating"]["after"]
    assert client.post(f"/api/play/{game['id']}/resign").status_code == 409
    review = wait_for(client, over["game_id"])
    assert review["status"] == "done" and review["black"] == "Pip"
    player = client.get("/api/player", params={"name": "Ann"}).json()
    assert player["history"] == [1100, over["rating"]["after"]]


def test_an_older_game_keeps_its_own_rating_change(client):
    results = []
    for _ in range(2):
        game = move(client, start(client), "e2e4").json()
        results.append(client.post(f"/api/play/{game['id']}/resign").json())
    first = client.get(f"/api/play/{results[0]['id']}").json()
    assert first["rating"] == results[0]["rating"] != results[1]["rating"]


def test_coached_games_are_not_rated(client):
    game = move(client, start(client, coached=True), "e2e4").json()
    over = client.post(f"/api/play/{game['id']}/resign").json()
    assert "rating" not in over and over["game_id"]
    assert len(client.get("/api/player", params={"name": "Ann"}).json()["history"]) == 1


def test_leaving_before_the_first_move_records_nothing(client):
    game = start(client)
    assert client.post(f"/api/play/{game['id']}/resign").json()["cancelled"]
    assert client.get(f"/api/play/{game['id']}").status_code == 404
    assert client.get("/api/games").json()["games"] == []


def test_skills_offer_unsolved_puzzles(client):
    url, ask = "/api/skills/fork", {"player": "Ann"}
    first = client.get(url, params=ask).json()["puzzles"][0]
    result = {"player": "Ann", "theme": "fork", "solved": True}
    assert client.post(f"/api/puzzles/{first['id']}", json=result).status_code == 204
    after = client.get(url, params=ask).json()
    assert after["solved"] == 1
    assert first["id"] not in {p["id"] for p in after["puzzles"]}
    assert client.get("/api/skills/juggling", params=ask).status_code == 404
    solved = {s["key"]: s["solved"] for s in client.get("/api/skills", params=ask).json()["skills"]}
    assert solved["fork"] == 1 and set(solved) == set(THEMES)


@pytest.mark.parametrize("theme", ["fork", "trapped_piece", "mate_in_one", "promotion"])
def test_puzzles_are_playable(theme):
    chosen = puzzles.choose(theme, 1000, set(), count=30)
    assert len(chosen) == 30
    for puzzle in chosen:
        board = chess.Board(puzzle["fen"])
        for uci in puzzle["moves"]:
            board.push(board.parse_uci(uci))
        assert len(puzzle["moves"]) % 2 == 0  # the player has the last word
