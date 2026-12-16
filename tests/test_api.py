import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from chess_coach.api import create_app
from chess_coach.store import Store
from tests.fakes import FakeEngine

GAME = '[White "Ann"]\n[Black "Bob"]\n[Date "2026.01.0{n}"]\n[Result "1-0"]\n\n'
MOVES = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"


def pgn(n=1):
    return GAME.format(n=n) + MOVES


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "coach.db", engine=FakeEngine())
    yield TestClient(app)
    app.state.coach.close()


def wait_for(client, game_id):
    for _ in range(200):
        game = client.get(f"/api/games/{game_id}").json()
        if game["status"] in ("done", "failed"):
            return game
        time.sleep(0.02)
    raise AssertionError("review did not finish")


def test_import_review_and_profile(client):
    body = {"player": "bob", "pgn": "\n\n".join(pgn(n) for n in (1, 2, 3))}
    added = client.post("/api/games", json=body).json()["games"]
    games = [wait_for(client, g["id"]) for g in added]
    assert [g["status"] for g in games] == ["done"] * 3
    assert games[0]["color"] == "black"  # matched by name, ignoring case
    assert games[0]["played_on"] == "2026-01-01"

    profile = client.get("/api/profile", params={"player": "bob"}).json()
    assert profile["games"] == 3
    assert profile["results"] == {"won": 0, "drawn": 0, "lost": 3}
    worst = profile["weaknesses"][0]
    assert worst["key"] == "mate_in_one"
    assert worst["allowed"] == 3
    assert worst["examples"][0]["move"] == "3...Nf6"


def test_adding_a_game_twice_keeps_one(client):
    first = client.post("/api/games", json={"player": "Ann", "pgn": pgn()}).json()["games"][0]
    second = client.post("/api/games", json={"player": "Ann", "pgn": pgn()}).json()["games"][0]
    assert second == {"id": first["id"], "new": False}


def test_game_as_a_move_list(client):
    body = {
        "player": "Sam",
        "color": "white",
        "white": "Sam",
        "black": "Bot 1200",
        "moves": ["e2e4", "e7e5", "g1f3"],
    }
    game_id = client.post("/api/games", json=body).json()["games"][0]["id"]
    assert [m["san"] for m in wait_for(client, game_id)["review"]["moves"]] == ["e4", "e5", "Nf3"]


@pytest.mark.parametrize(
    "body",
    [
        {"player": "Zed", "pgn": pgn()},  # not in the game and no colour given
        {"player": "Ann", "pgn": "nonsense"},
        {"player": "Ann"},
        {"player": "Ann", "pgn": pgn(), "moves": ["e2e4"]},
    ],
)
def test_unclear_imports_are_refused(client, body):
    assert client.post("/api/games", json=body).status_code == 422
    assert client.get("/api/games").json()["games"] == []


def test_position_and_try(client):
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    position = client.post("/api/position", json={"fen": fen}).json()
    assert position["lines"][0]["san"] == ["Qxf7#"]
    assert client.post("/api/try", json={"fen": fen, "move": "h5f7"}).json()["is_best"]
    assert not client.post("/api/try", json={"fen": fen, "move": "h5f3"}).json()["good"]
    assert client.post("/api/try", json={"fen": fen, "move": "h5a1"}).status_code == 422
    assert client.post("/api/position", json={"fen": "nope"}).status_code == 422
    drawn = {"fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 1", "move": "e1e2"}
    assert client.post("/api/try", json=drawn).status_code == 422


def test_delete(client):
    game_id = client.post("/api/games", json={"player": "Ann", "pgn": pgn()}).json()["games"][0][
        "id"
    ]
    wait_for(client, game_id)
    assert client.delete(f"/api/games/{game_id}").status_code == 204
    assert client.get(f"/api/games/{game_id}").status_code == 404


def test_can_be_mounted_inside_another_app(tmp_path):
    coach = create_app(tmp_path / "coach.db", engine=FakeEngine())
    main = FastAPI()
    main.mount("/coach", coach)
    client = TestClient(main)
    assert "Chess coach" in client.get("/coach/").text
    assert client.get("/coach/api/games").json() == {"games": []}
    assert client.get("/coach/pieces/wK.svg").status_code == 200
    coach.state.coach.close()


def test_interrupted_reviews_resume(tmp_path):
    store = Store(tmp_path / "coach.db")
    game_id, _ = store.add(
        player="Ann",
        color="white",
        white="Ann",
        black="Bob",
        result="1-0",
        played_on=None,
        pgn=pgn(),
    )
    store.set_progress(game_id, 0.5)
    store.close()
    app = create_app(tmp_path / "coach.db", engine=FakeEngine())
    assert wait_for(TestClient(app), game_id)["status"] == "done"
    app.state.coach.close()
