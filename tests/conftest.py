import pytest
from fastapi.testclient import TestClient

from chess_coach.api import create_app
from tests.fakes import FakeEngine


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "coach.db", engine=FakeEngine())
    yield TestClient(app)
    app.state.coach.close()
