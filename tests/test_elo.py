import pytest

from chess_coach import elo


def test_speed_classes():
    assert elo.speed_of("60+0") == "bullet"
    assert elo.speed_of("180+2") == "blitz"
    assert elo.speed_of("600+0") == "rapid"
    assert elo.speed_of("1800+20") == "classical"
    assert elo.speed_of(None) == elo.speed_of("-") == "rapid"


def test_cleaner_play_gets_a_higher_estimate():
    clean = [15] * 61
    sloppy = [15]
    for i in range(60):
        sloppy.append(sloppy[-1] + (-150 if i % 2 == 0 else 150))
    estimates = [
        elo.combine([elo.game_score(elo.features(cps, True, "rapid"))]) for cps in (sloppy, clean)
    ]
    assert estimates[0].rating < estimates[1].rating


def test_more_games_narrow_the_range_but_never_to_nothing():
    score = elo.game_score(elo.features([15] * 61, True, "rapid"))
    widths = [e.high - e.low for e in (elo.combine([score] * n) for n in (1, 5, 1000))]
    assert widths[0] > widths[1] > widths[2] > 200


def test_shipped_model_matches_the_features_and_is_calibrated():
    model = elo._model()
    assert len(model["weights"]) == len(elo.features([15] * 41, True, "blitz"))
    one = model["held_out"]["1"]
    assert one["mean_error"] < one["guess_mean_error"]
    assert one["range_coverage"] == pytest.approx(0.8, abs=0.05)


def test_no_games_no_estimate():
    assert elo.combine([]) is None
