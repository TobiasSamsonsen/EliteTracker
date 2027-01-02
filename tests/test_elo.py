import pytest

from elitetracker.model.elo import MODEL_VERSION, EloConfig, draw_probability, expected_score, model_xg


class TestExpectedScore:
    def test_equal_ratings_give_an_even_match(self):
        assert expected_score(1500, 1500) == pytest.approx(0.5)

    def test_four_hundred_points_is_ten_to_one(self):
        """The defining property of the ELO scale."""
        assert expected_score(1900, 1500) == pytest.approx(10 / 11)
        assert expected_score(1500, 1900) == pytest.approx(1 / 11)

    def test_expectations_are_complementary(self):
        assert expected_score(1650, 1450) + expected_score(1450, 1650) == pytest.approx(1.0)

    def test_stronger_team_is_always_favoured(self):
        assert expected_score(1600, 1500) > 0.5
        assert expected_score(1400, 1500) < 0.5

    def test_only_the_difference_matters(self):
        assert expected_score(1700, 1600) == pytest.approx(expected_score(1400, 1300))

    def test_bounded_between_zero_and_one(self):
        assert 0.0 < expected_score(1300, 2500) < 1.0
        assert 0.0 < expected_score(2500, 1300) < 1.0


class TestDrawProbability:
    def test_peaks_for_evenly_matched_teams(self):
        config = EloConfig(draw_base=0.22)
        assert draw_probability(0, config) == pytest.approx(0.22)

    def test_falls_away_as_the_mismatch_grows(self):
        config = EloConfig()
        values = [draw_probability(gap, config) for gap in (0, 100, 200, 400, 800)]
        assert values == sorted(values, reverse=True)

    def test_symmetric_in_the_favourite(self):
        config = EloConfig()
        assert draw_probability(250, config) == pytest.approx(draw_probability(-250, config))

    def test_approaches_zero_for_a_total_mismatch(self):
        assert draw_probability(2000, EloConfig()) < 1e-6


class TestConfig:
    def test_model_version_is_declared(self):
        assert MODEL_VERSION == "v10.1"


class TestFittedDefaults:
    """The draw model is fitted, so pin it: a silent edit would move every
    probability on the site without moving a single rating."""

    def test_draw_model_defaults(self):
        config = EloConfig()
        assert (config.draw_base, config.draw_scale) == (0.26, 375.0)

    def test_the_draw_model_is_wider_than_the_first_guess(self):
        """0.22/250 came from one part-season and was far too narrow."""
        fitted = EloConfig()
        first_guess = EloConfig(draw_base=0.22, draw_scale=250.0)
        # Wider: at a 300-point gap the fitted model still expects real draws.
        assert draw_probability(300, fitted) > 2 * draw_probability(300, first_guess)


class TestCalibration:
    def test_default_home_advantage_is_the_backtest_fitted_value(self):
        """The full-season sweep prefers 60 over the 0.61-implied ~75; pin it so a
        silent edit cannot move every rating on the site."""
        config = EloConfig()
        assert config.home_advantage == pytest.approx(60.0)
        implied_home_edge = expected_score(1500 + config.home_advantage, 1500)
        # Lower than the raw 0.61 marginal rate, but the better full-season predictor.
        assert implied_home_edge == pytest.approx(0.585, abs=0.01)


def test_model_xg_weights_penalty_xg_where_npxg_is_known():
    """elo-v19.0: xG less npxG (the penalties) counts 1.5 times; pairs
    without npxG (Sofascore, older fotmob entries) are read as stored."""
    assert model_xg([2.0, 0.5, 1.1, 0.3, 1.21, 0.5, 90]) == pytest.approx((1.21 + 1.5 * 0.79, 0.5))
    assert model_xg([2.0, 0.5, 1.1, 0.3]) == (2.0, 0.5)
    assert model_xg((1.4, 0.9)) == (1.4, 0.9)

