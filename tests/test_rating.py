import pytest

from chess_coach.rating import MIN_DEVIATION, Rating, history


def test_winning_raises_and_losing_lowers():
    start = Rating(1200)
    assert start.after(1200, 1).value > 1200 > start.after(1200, 0).value
    assert start.after(1200, 0.5).value == pytest.approx(1200)


def test_upsets_count_for_more():
    start = Rating(1200)
    assert start.after(1600, 1).value > start.after(800, 1).value


def test_the_rating_settles_but_never_freezes():
    ratings = history(1000, [(1000, i % 2) for i in range(200)])
    assert ratings[0].provisional and not ratings[-1].provisional
    assert ratings[-1].deviation == MIN_DEVIATION
    assert ratings[-1].after(1000, 1).value - ratings[-1].value > 5


def test_a_wrong_starting_level_is_corrected():
    # A player who beats 1500s half the time belongs near 1500, wherever they began.
    ratings = history(800, [(1500, i % 2) for i in range(40)])
    assert ratings[-1].value == pytest.approx(1500, abs=120)
