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


def test_move_rating_follows_the_scale():
    order = ["brilliant", "great", "tricky", "best", "excellent", "good"]
    assert [scoring.move_rating(label, 0) for label in order] == [10, 9, 8, 7, 6.5, 6]
    assert scoring.move_rating("inaccuracy", 7.5) == 5
    assert scoring.move_rating("mistake", 10) == 4
    assert scoring.move_rating("mistake", 15) == 3
    assert scoring.move_rating("blunder", 100) == 1
    errors = [("inaccuracy", 5), ("inaccuracy", 9), ("mistake", 11), ("mistake", 14)]
    errors += [("blunder", 15), ("blunder", 30), ("blunder", 60)]
    ratings = [scoring.move_rating(*e) for e in errors]
    assert ratings == sorted(ratings, reverse=True)


def test_moves_that_say_nothing_about_skill_are_not_rated():
    assert scoring.move_rating("book", 0) is None
    assert scoring.move_rating("forced", 0) is None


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


def rate(**counts):
    losses = {"inaccuracy": 7, "mistake": 12, "blunder": 30, "good": 3, "excellent": 1}
    return scoring.game_rating([(k, losses.get(k, 0)) for k, n in counts.items() for _ in range(n)])


def test_game_rating_spreads_games_out():
    assert 8.5 <= rate(excellent=30) < rate(best=30) <= 10
    assert 2 <= rate(best=10, excellent=9, good=4, inaccuracy=3, mistake=1, blunder=3) <= 3.5
    assert (
        rate(best=12, excellent=12, good=5, blunder=1) < rate(best=12, excellent=12, good=6) - 1.5
    )


def test_special_moves_lift_a_game():
    plain = rate(best=14, excellent=10, good=4, blunder=2)
    assert rate(best=14, excellent=8, good=4, blunder=2, brilliant=2) > plain + 1


def test_length_alone_does_not_decide_a_game_rating():
    assert rate(excellent=15) == rate(excellent=80)
    assert 1 <= rate(blunder=40) <= 2
    assert scoring.game_rating([("book", 0), ("forced", 0)]) is None
