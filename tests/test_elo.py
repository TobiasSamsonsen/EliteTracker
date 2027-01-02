import math

import pytest

from dataclasses import replace

from elitetracker.model.elo import (
    BOUNDARY_SEASON,
    MODEL_VERSION,
    MODERN_CONFIG,
    EloConfig,
    era_config,
    actual_score,
    draw_probability,
    expected_score,
    model_xg,
    update,
    updated_pair,
    xg_implied_score,
)


class TestEraConfig:
    def test_the_defaults_are_the_legacy_and_the_modern_config(self):
        assert era_config(BOUNDARY_SEASON - 1) == EloConfig()
        assert era_config(BOUNDARY_SEASON) == MODERN_CONFIG
        assert MODERN_CONFIG == replace(EloConfig(), k_factor=MODERN_CONFIG.k_factor, xg_alpha=MODERN_CONFIG.xg_alpha)

    def test_a_changed_base_setting_holds_in_the_modern_era_too(self):
        base = EloConfig(season_regression=0.92, home_advantage=55.0)
        old, new = era_config(BOUNDARY_SEASON - 1, base), era_config(BOUNDARY_SEASON, base)
        assert old == base
        assert (new.season_regression, new.home_advantage) == (0.92, 55.0)
        assert (new.k_factor, new.xg_alpha) == (MODERN_CONFIG.k_factor, MODERN_CONFIG.xg_alpha)

    def test_an_explicit_modern_config_wins(self):
        modern = EloConfig(k_factor=40.0)
        assert era_config(BOUNDARY_SEASON, EloConfig(season_regression=0.92), modern) is modern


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


class TestActualScore:
    def test_home_win(self):
        assert actual_score(2, 1) == 1.0

    def test_away_win(self):
        assert actual_score(1, 2) == 0.0

    def test_draw(self):
        assert actual_score(1, 1) == 0.5

    def test_goalless_draw(self):
        assert actual_score(0, 0) == 0.5

    def test_margin_is_ignored_in_v1(self):
        assert actual_score(5, 0) == actual_score(1, 0)


class TestUpdate:
    def test_meeting_expectations_leaves_the_rating_alone(self):
        assert update(1500, expected=0.5, actual=0.5, k_factor=20) == pytest.approx(1500)

    def test_winning_more_than_expected_raises_the_rating(self):
        assert update(1500, expected=0.25, actual=1.0, k_factor=20) == pytest.approx(1515)

    def test_losing_lowers_the_rating(self):
        assert update(1500, expected=0.75, actual=0.0, k_factor=20) == pytest.approx(1485)

    def test_k_factor_scales_the_movement(self):
        small = update(1500, 0.5, 1.0, k_factor=10) - 1500
        large = update(1500, 0.5, 1.0, k_factor=40) - 1500
        assert large == pytest.approx(4 * small)

    def test_beating_a_favourite_moves_more_than_beating_a_minnow(self):
        upset = update(1500, expected=0.1, actual=1.0, k_factor=20) - 1500
        routine = update(1500, expected=0.9, actual=1.0, k_factor=20) - 1500
        assert upset > routine


class TestUpdatedPair:
    def test_ratings_are_zero_sum(self):
        home, away = updated_pair(1500, 1500, 3, 0, EloConfig())
        assert home + away == pytest.approx(3000)

    def test_home_advantage_lowers_the_reward_for_winning_at_home(self):
        with_advantage = updated_pair(1500, 1500, 1, 0, EloConfig(home_advantage=100))[0]
        without = updated_pair(1500, 1500, 1, 0, EloConfig(home_advantage=0))[0]
        assert with_advantage < without

    def test_home_advantage_makes_an_away_win_more_valuable(self):
        _, away = updated_pair(1500, 1500, 0, 1, EloConfig(home_advantage=100))
        _, away_neutral = updated_pair(1500, 1500, 0, 1, EloConfig(home_advantage=0))
        assert away > away_neutral

    def test_an_even_draw_at_home_costs_the_home_team(self):
        """With home advantage the home side is favoured, so a draw underperforms."""
        home, away = updated_pair(1500, 1500, 1, 1, EloConfig(home_advantage=75))
        assert home < 1500
        assert away > 1500

    def test_a_draw_between_equals_on_neutral_terms_changes_nothing(self):
        home, away = updated_pair(1500, 1500, 0, 0, EloConfig(home_advantage=0))
        assert (home, away) == pytest.approx((1500, 1500))

    def test_margin_of_victory_is_ignored_in_v1(self):
        assert updated_pair(1500, 1500, 1, 0, EloConfig()) == updated_pair(1500, 1500, 6, 0, EloConfig())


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
    def test_defaults_are_documented_values(self):
        config = EloConfig()
        assert (config.k_factor, config.home_advantage) == (20.0, 60.0)
        assert config.season_regression == pytest.approx(0.88)

    def test_model_version_is_declared(self):
        assert MODEL_VERSION == "v10.1"

    def test_xg_alpha_default(self):
        config = EloConfig()
        assert config.xg_alpha == pytest.approx(0.45)

    def test_xg_margin_rewards_a_deserved_win_more(self):
        base = EloConfig(xg_margin=0.0)
        margin = EloConfig(xg_margin=0.10)
        # A 1-0 win on 2.5 xG to 0.3 moves more with the margin term...
        assert updated_pair(1500, 1500, 1, 0, margin, 2.5, 0.3)[0] > updated_pair(1500, 1500, 1, 0, base, 2.5, 0.3)[0]
        # ...and without xG the term never applies.
        assert updated_pair(1500, 1500, 1, 0, margin) == updated_pair(1500, 1500, 1, 0, base)
        # Ratings stay zero-sum.
        home, away = updated_pair(1500, 1500, 0, 2, margin, 0.4, 1.9)
        assert home + away == pytest.approx(3000)

    def test_xg_margin_is_not_clamped(self):
        """elo-v16.0: a dominant win keeps its margin. Clamped to [0, 1], the
        score of a 3-0 on 3.0 xG to 0.2 stopped at a win's 1."""
        config = EloConfig()
        assert config.xg_margin == pytest.approx(0.12)
        home, away = updated_pair(1500, 1500, 3, 0, config, 3.0, 0.2)
        expected = expected_score(1500 + config.home_advantage, 1500)
        assert home - 1500 > config.k_factor * (1.0 - expected)
        assert home + away == pytest.approx(3000)

    def test_xg_margin_follows_the_xg_not_the_scoreline(self):
        """elo-v12.0 signed the term by the goals winner, so a 1-0 win on 0.25
        xG to 2.5 gained *more* the worse the winner was outplayed."""
        base = EloConfig(xg_margin=0.0)
        margin = EloConfig(xg_margin=0.10)
        lucky = updated_pair(1500, 1500, 1, 0, margin, 0.25, 2.5)[0]
        assert lucky < updated_pair(1500, 1500, 1, 0, base, 0.25, 2.5)[0]
        # A dominant draw moves toward the side that created more...
        assert updated_pair(1500, 1500, 1, 1, margin, 2.8, 0.2)[0] > updated_pair(1500, 1500, 1, 1, base, 2.8, 0.2)[0]
        # ...and a 0.0 xG side is no special case (smoothed, finite).
        shut_out = updated_pair(1500, 1500, 2, 0, margin, 1.9, 0.0)[0]
        assert updated_pair(1500, 1500, 2, 0, base, 1.9, 0.0)[0] < shut_out < 1500 + margin.k_factor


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

    def test_ratings_are_untouched_by_the_draw_model(self):
        """elo-v3 changes probabilities only; a stored rating must not move."""
        wide = updated_pair(1500, 1400, 2, 1, EloConfig())
        narrow = updated_pair(1500, 1400, 2, 1, EloConfig(draw_base=0.22, draw_scale=250.0))
        assert wide == narrow


class TestCalibration:
    def test_default_home_advantage_is_the_backtest_fitted_value(self):
        """The full-season sweep prefers 60 over the 0.61-implied ~75; pin it so a
        silent edit cannot move every rating on the site."""
        config = EloConfig()
        assert config.home_advantage == pytest.approx(60.0)
        implied_home_edge = expected_score(1500 + config.home_advantage, 1500)
        # Lower than the raw 0.61 marginal rate, but the better full-season predictor.
        assert implied_home_edge == pytest.approx(0.585, abs=0.01)

    def test_default_season_regression_mean_reverts(self):
        """0.88 pulls each rating 12% toward its division mean across the close season."""
        config = EloConfig()
        assert config.season_regression == pytest.approx(0.88)
        assert 0.0 < config.season_regression < 1.0

    def test_eliteserien_is_pulled_less_once_its_ratings_are_made_of_xg(self):
        config = EloConfig()
        assert [config.offseason("eliteserien", year) for year in (2020, 2021, 2027)] == [0.88, 0.97, 0.97]
        assert config.offseason("obosligaen", 2027) == 0.88


class TestXgImpliedScore:
    def test_equal_xg_gives_half(self):
        """Equal xG means an even match: P(win) + 0.5*P(draw) = 0.5."""
        assert xg_implied_score(1.5, 1.5) == pytest.approx(0.5, abs=1e-12)

    def test_matches_the_full_poisson_sum(self):
        """The recurrence, normalised at 12 goals, is the untruncated sum to
        within 1e-6 at ordinary xG and 2e-4 at 4+ a side (the double loop it
        replaced stopped at 9 goals and put 5.0 v 0.3 at 0.957)."""
        def full(h, a, cap=60):
            ph = [math.exp(-h) * h ** k / math.factorial(k) for k in range(cap)]
            pa = [math.exp(-a) * a ** k / math.factorial(k) for k in range(cap)]
            return sum(ph[i] * pa[j] * (1.0 if i > j else 0.5 if i == j else 0.0)
                       for i in range(cap) for j in range(cap))
        for h, a in ((0.0, 0.0), (0.0, 2.0), (1.2, 0.8), (2.4, 1.1)):
            assert xg_implied_score(h, a) == pytest.approx(full(h, a), abs=1e-6)
        for h, a in ((5.0, 0.3), (4.4, 3.9)):
            assert xg_implied_score(h, a) == pytest.approx(full(h, a), abs=2e-4)
        assert xg_implied_score(5.0, 0.3) == pytest.approx(0.9887, abs=1e-4)

    def test_higher_home_xg_gives_advantage(self):
        assert xg_implied_score(2.0, 1.0) > 0.5

    def test_lower_home_xg_gives_disadvantage(self):
        assert xg_implied_score(0.5, 2.0) < 0.5

    def test_extreme_xg_near_one(self):
        """With 5.0 xG vs 0.1 xG the home side almost surely wins."""
        assert xg_implied_score(5.0, 0.1) > 0.95

    def test_symmetric(self):
        assert xg_implied_score(1.0, 2.0) == pytest.approx(1.0 - xg_implied_score(2.0, 1.0), abs=1e-12)

    def test_bounded(self):
        assert 0.0 < xg_implied_score(1.0, 1.0) < 1.0


class TestUpdatedPairXg:
    def test_xg_blends_lucky_win(self):
        """A 1-0 win where xG favoured the loser should gain fewer points."""
        config_no_xg = EloConfig(xg_alpha=0.0)
        config_xg = EloConfig(xg_alpha=0.45)
        # Home wins 1-0 but away had higher xG (lucky win)
        home_no, away_no = updated_pair(1500, 1500, 1, 0, config_no_xg)
        home_xg, away_xg = updated_pair(1500, 1500, 1, 0, config_xg, home_xg=0.5, away_xg=1.5)
        # The lucky win should gain fewer points with xG
        assert home_xg < home_no
        assert away_xg > away_no

    def test_xg_amplifies_deserved_win(self):
        """A deserved win (high xG) loses fewer points than a lucky win (low xG)."""
        config_xg = EloConfig(xg_alpha=0.45)
        # Home wins 1-0 with high xG (deserved)
        home_deserved, _ = updated_pair(1500, 1500, 1, 0, config_xg, home_xg=1.5, away_xg=0.5)
        # Home wins 1-0 with low xG (lucky)
        home_lucky, _ = updated_pair(1500, 1500, 1, 0, config_xg, home_xg=0.5, away_xg=1.5)
        # Deserved win gains more than lucky win
        assert home_deserved > home_lucky

    def test_no_xg_falls_back_to_binary(self):
        """Without xG data, the result is identical to plain Elo."""
        config = EloConfig(xg_alpha=0.45)
        home1, away1 = updated_pair(1500, 1500, 2, 1, config)
        home2, away2 = updated_pair(1500, 1500, 2, 1, config, home_xg=None, away_xg=None)
        assert (home1, away1) == pytest.approx((home2, away2))

    def test_alpha_zero_ignores_xg(self):
        """With alpha=0, xG data is ignored."""
        config = EloConfig(xg_alpha=0.0)
        home1, away1 = updated_pair(1500, 1500, 1, 0, config, home_xg=0.5, away_xg=1.5)
        home2, away2 = updated_pair(1500, 1500, 1, 0, config)
        assert (home1, away1) == pytest.approx((home2, away2))

    def test_still_zero_sum(self):
        """Ratings remain zero-sum even with xG blending."""
        config = EloConfig(xg_alpha=0.45)
        home, away = updated_pair(1500, 1500, 2, 1, config, home_xg=1.5, away_xg=0.8)
        assert home + away == pytest.approx(3000)


def test_model_xg_weights_penalty_xg_where_npxg_is_known():
    """elo-v19.0: xG less npxG (the penalties) counts 1.5 times; pairs
    without npxG (Sofascore, older fotmob entries) are read as stored."""
    assert model_xg([2.0, 0.5, 1.1, 0.3, 1.21, 0.5, 90]) == pytest.approx((1.21 + 1.5 * 0.79, 0.5))
    assert model_xg([2.0, 0.5, 1.1, 0.3]) == (2.0, 0.5)
    assert model_xg((1.4, 0.9)) == (1.4, 0.9)

