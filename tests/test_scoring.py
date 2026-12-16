import pytest

from chess_coach import scoring


def test_win_percent_is_symmetric_and_capped():
    assert scoring.win_percent(0) == 50
    assert scoring.win_percent(100) + scoring.win_percent(-100) == pytest.approx(100)
    assert scoring.win_percent(5000) == scoring.win_percent(1000)


def test_mate_scores_for_the_side_that_is_mating():
    assert scoring.to_centipawns(None, 3) == 1000
    assert scoring.to_centipawns(None, -3) == -1000
    assert scoring.to_centipawns(None, 0) == -1000


def test_move_rating_runs_from_ten_down_to_one():
    assert scoring.move_rating(0) == 10
    assert scoring.move_rating(100) == 1
    ratings = [scoring.move_rating(x) for x in range(0, 100, 5)]
    assert ratings == sorted(ratings, reverse=True)


def test_losses_belong_to_the_side_that_moved():
    white_win = [50, 50, 80, 60]  # Black loses 30, then White loses 20
    assert scoring.losses(white_win, white=True) == [0, 20]
    assert scoring.losses(white_win, white=False) == [30]


def test_losses_when_black_moves_first():
    assert scoring.losses([50, 70, 60], white=False, white_first=False) == [20]
    assert scoring.losses([50, 70, 60], white=True, white_first=False) == [10]


def test_game_accuracy():
    assert scoring.game_accuracy([50.0] * 41, white=True) == 100
    one_slip = [50.0] * 20 + [20.0] * 21  # Black's 10th move helps Black: no loss
    assert scoring.game_accuracy(one_slip, white=False) == 100
    assert scoring.game_accuracy([50.0] * 21 + [20.0] * 20, white=True) < 95
    assert scoring.game_accuracy([50.0], white=True) is None
