import pytest

from chess_coach import scale


def test_table_values_and_direction():
    assert scale.from_lichess(1795, "rapid") == 1500
    assert scale.from_lichess(1620, "blitz") == 1500
    assert scale.from_lichess(1500, "rapid") < 1200  # Lichess numbers run higher


@pytest.mark.parametrize("speed", ["bullet", "blitz", "rapid", "classical"])
def test_never_goes_down_and_has_a_floor(speed):
    values = [scale.from_lichess(r, speed) for r in range(400, 3000, 25)]
    assert values == sorted(values) and values[0] == scale.LOWEST


def test_round_trip():
    for rating in (500, 1000, 1500, 2000, 2400):
        assert scale.from_lichess(scale.to_lichess(rating), "rapid") == pytest.approx(rating)
