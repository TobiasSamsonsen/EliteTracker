import pytest

from elitetracker.model.career import SeasonSlice, build_careers
from elitetracker.model.elo import EloConfig
from elitetracker.model.initial_ratings import TeamRating
from elitetracker.normalize.matches import Match

# No home advantage and no cross-season regression: the original "plain ELO"
# baseline used by these continuity tests. (Regression is now on by default in
# EloConfig, so it must be switched off explicitly here.)
NEUTRAL = EloConfig(home_advantage=0, season_regression=1.0)


def match(match_id, home, away, date, score=None):
    home_goals, away_goals = score if score else (None, None)
    return Match(
        match_id=str(match_id),
        date=date,
        time="18:00",
        home=home,
        away=away,
        home_goals=home_goals,
        away_goals=away_goals,
        played=score is not None,
        home_id=home,
        away_id=away,
    )


def top(season, matches):
    return SeasonSlice("top", "Top Flight", season, matches)


def second(season, matches):
    return SeasonSlice("second", "Second Tier", season, matches)


SEEDS = {
    "A": TeamRating("A", "A", 1600),
    "B": TeamRating("B", "B", 1400),
}


def two_season_slices():
    return [
        top(2020, [
            match(1, "A", "B", "2020-04-01", score=(1, 0)),
            match(2, "B", "A", "2020-09-01", score=(0, 1)),
        ]),
        top(2021, [
            match(3, "A", "B", "2021-04-01", score=(0, 1)),
            match(4, "B", "A", "2021-09-01", score=(1, 0)),
        ]),
    ]


class TestContinuity:
    def test_ratings_carry_across_the_season_boundary(self):
        """The point of a career: December's rating is March's starting rating."""
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        first, secondseason = careers["A"].seasons
        assert secondseason.rating_start == pytest.approx(first.rating_end)

    def test_seeds_are_used_only_once(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert careers["A"].seasons[0].rating_start == pytest.approx(1600)
        assert careers["A"].seasons[1].rating_start != pytest.approx(1600)


class TestCrossSeasonRegression:
    def test_offseason_pulls_ratings_toward_the_mean(self):
        """With regression on, a club does not carry its full rating into next year."""
        config = EloConfig(home_advantage=0, season_regression=0.95)
        careers = build_careers(two_season_slices(), SEEDS, config=config)
        first, secondseason = careers["A"].seasons
        # A started at 1600, won, so first.rating_end > 1600; the offseason pulls
        # it back partway toward the (1600/1400) pool mean of 1500.
        assert secondseason.rating_start < first.rating_end
        assert secondseason.rating_start > 1500.0

    def test_no_regression_keeps_the_full_rating(self):
        config = EloConfig(home_advantage=0, season_regression=1.0)
        careers = build_careers(two_season_slices(), SEEDS, config=config)
        first, secondseason = careers["A"].seasons
        assert secondseason.rating_start == pytest.approx(first.rating_end)

    def test_a_point_is_recorded_for_every_match_played(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert len(careers["A"].points) == 4
        assert len(careers["B"].points) == 4

    def test_points_are_chronological(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        dates = [date for date, _ in careers["A"].points]
        assert dates == sorted(dates)

    def test_ratings_stay_zero_sum_across_seasons(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert sum(career.current_rating for career in careers.values()) == pytest.approx(3000)

    def test_unplayed_matches_record_nothing(self):
        slices = [top(2020, [match(1, "A", "B", "2020-04-01")])]
        careers = build_careers(slices, SEEDS, config=NEUTRAL)
        assert careers["A"].points == []
        assert careers["A"].seasons[0].rating_end == pytest.approx(1600)


class TestDivisions:
    def test_both_divisions_share_one_scale(self):
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(1, 0))]),
            second(2020, [match(2, "C", "D", "2020-04-02", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS, config=NEUTRAL)
        assert set(careers) == {"A", "B", "C", "D"}

    def test_a_club_changing_division_keeps_its_rating(self):
        """Relegation moves a club between tables, not to a different scale."""
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(0, 3))]),
            second(2021, [match(2, "A", "C", "2021-04-01", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS, config=NEUTRAL)
        first, secondseason = careers["A"].seasons
        assert first.league == "top"
        assert secondseason.league == "second"
        assert secondseason.rating_start == pytest.approx(first.rating_end)

    def test_a_club_with_no_history_starts_at_the_floor(self):
        slices = [top(2020, [match(1, "New", "Other", "2020-04-01", score=(1, 0))])]
        careers = build_careers(slices, {}, config=NEUTRAL)
        assert careers["New"].seasons[0].rating_start == pytest.approx(1330)

    def test_seasons_are_replayed_oldest_first_whatever_the_input_order(self):
        forward = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        backward = build_careers(list(reversed(two_season_slices())), SEEDS, config=NEUTRAL)
        assert forward["A"].points == backward["A"].points


class TestSeasonRecords:
    def test_one_record_per_season_played(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert [record.season for record in careers["A"].seasons] == [2020, 2021]

    def test_record_carries_the_final_table_position(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        # A won both 2020 matches, so it finished top of that season.
        assert careers["A"].seasons[0].position == 1
        assert careers["B"].seasons[0].position == 2

    def test_rating_change_is_end_minus_start(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        record = careers["A"].seasons[0]
        assert record.rating_change == pytest.approx(record.rating_end - record.rating_start)

    def test_a_winning_season_raises_the_rating(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert careers["A"].seasons[0].rating_change > 0
        assert careers["B"].seasons[0].rating_change < 0

    def test_points_and_played_come_from_the_table(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        record = careers["A"].seasons[0]
        assert (record.played, record.points) == (2, 6)


class TestSummaries:
    def test_peak_and_trough_bracket_the_line(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        career = careers["A"]
        values = [rating for _, rating in career.points]
        assert career.peak[1] == max(values)
        assert career.trough[1] == min(values)

    def test_current_rating_is_the_last_point(self):
        careers = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert careers["A"].current_rating == careers["A"].points[-1][1]

    def test_a_club_with_no_matches_has_no_peak(self):
        slices = [top(2020, [match(1, "A", "B", "2020-04-01")])]
        careers = build_careers(slices, SEEDS, config=NEUTRAL)
        assert careers["A"].peak is None
        assert careers["A"].current_rating == 0.0

    def test_the_latest_spelling_of_a_name_wins(self):
        slices = [
            top(2020, [match(1, "Old Name", "B", "2020-04-01", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS, config=NEUTRAL)
        assert careers["Old Name"].team == "Old Name"


class TestPerDivisionRegression:
    def test_each_division_mean_is_preserved_across_the_offseason(self):
        """Per-division regression conserves each division's mean, so the
        inter-division gap is not compressed the way the old combined-pool
        pull did."""
        seeds = {
            "A": TeamRating("A", "A", 1800),
            "B": TeamRating("B", "B", 1600),
            "C": TeamRating("C", "C", 1400),
            "D": TeamRating("D", "D", 1200),
        }
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(1, 0))]),
            second(2020, [match(2, "C", "D", "2020-04-02", score=(1, 0))]),
            top(2021, [match(3, "A", "B", "2021-04-01", score=(1, 0))]),
            second(2021, [match(4, "C", "D", "2021-04-02", score=(1, 0))]),
        ]
        config = EloConfig(home_advantage=0, season_regression=0.95)
        careers = build_careers(slices, seeds, config=config)

        top_end = (careers["A"].seasons[0].rating_end + careers["B"].seasons[0].rating_end) / 2
        top_start = (careers["A"].seasons[1].rating_start + careers["B"].seasons[1].rating_start) / 2
        second_end = (careers["C"].seasons[0].rating_end + careers["D"].seasons[0].rating_end) / 2
        second_start = (careers["C"].seasons[1].rating_start + careers["D"].seasons[1].rating_start) / 2

        assert top_start == pytest.approx(top_end)
        assert second_start == pytest.approx(second_end)
        assert top_start - second_start == pytest.approx(top_end - second_end)

    def test_the_gap_is_not_pulled_toward_the_combined_mean(self):
        """A stronger top division keeps its lead; the combined pool mean would
        have dragged it down toward the weaker second tier."""
        seeds = {
            "A": TeamRating("A", "A", 1800),
            "B": TeamRating("B", "B", 1600),
            "C": TeamRating("C", "C", 1400),
            "D": TeamRating("D", "D", 1200),
        }
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(1, 0))]),
            second(2020, [match(2, "C", "D", "2020-04-02", score=(1, 0))]),
            top(2021, [match(3, "A", "B", "2021-04-01", score=(1, 0))]),
            second(2021, [match(4, "C", "D", "2021-04-02", score=(1, 0))]),
        ]
        config = EloConfig(home_advantage=0, season_regression=0.95)
        careers = build_careers(slices, seeds, config=config)
        top_mean = (careers["A"].seasons[1].rating_start + careers["B"].seasons[1].rating_start) / 2
        # The top division is stronger than the combined pool mean (1500), so a
        # correct per-division pull leaves its mean above 1500.
        assert top_mean > 1500.0


class TestReproducibility:
    def test_same_input_gives_the_same_history(self):
        first = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        second_run = build_careers(two_season_slices(), SEEDS, config=NEUTRAL)
        assert {k: v.points for k, v in first.items()} == {k: v.points for k, v in second_run.items()}

    def test_empty_input(self):
        assert build_careers([], SEEDS, config=NEUTRAL) == {}


def test_a_club_relegated_into_obos_ligaen_is_placed_by_its_squad_value():
    from math import log

    from elitetracker.model.career import replay

    slices = [
        SeasonSlice("eliteserien", "Eliteserien", 2020, [match(1, "A", "B", "2020-04-01")]),
        SeasonSlice("obosligaen", "OBOS-ligaen", 2020, [match(2, "C", "D", "2020-04-01")]),
        SeasonSlice("eliteserien", "Eliteserien", 2021, [match(3, "B", "C", "2021-04-01")]),
        SeasonSlice("obosligaen", "OBOS-ligaen", 2021, [match(4, "A", "D", "2021-04-01")]),
    ]
    seeds = {"A": 1600.0, "B": 1500.0, "C": 1450.0, "D": 1350.0}
    config = EloConfig(season_regression=0.5, eliteserien_regression=0.5, relegated_regression=0.25, relegated_value_pull=100.0)
    values = {2020: {"A": 4e6, "D": 1e6}}
    opening = {}
    for season, _, ratings, _ in replay(slices, seeds, config, values=values):
        opening[season] = dict(ratings)
    after = opening[2021]
    # A came down: a quarter of its distance from OBOS-ligaen's mean (1475)
    # kept, toward a target lifted by 100 points per log value above the
    # division's geometric mean.
    goal = 1475 + 100 * 0.5 * log(4)
    assert after["A"] == pytest.approx(goal + 0.25 * (1600 - goal))
    assert after["D"] == pytest.approx(1475 + 0.5 * (1350 - 1475))
    # C went up: the ordinary pull, no value.
    assert after["B"] == pytest.approx(1487.5) and after["C"] == pytest.approx(1462.5)
    # Without values the relegated pull still applies, toward the plain mean.
    plain = [dict(r) for s, _, r, _ in replay(slices, seeds, config) if s == 2021][0]
    assert plain["A"] == pytest.approx(1475 + 0.25 * 125)


def test_a_play_off_match_moves_the_ratings_but_makes_no_table_or_membership():
    """elo-v18.0: a play-off match after the season is rated like any match, in
    kickoff order, and its rating reaches the next season; it adds no season
    record, so the club's division is still its league's."""
    slices = [top(2020, [match(1, "A", "B", "2020-05-01", (1, 1))]),
              top(2021, [match(2, "A", "B", "2021-05-01", (1, 1))])]
    playoff = {2020: [match("p1", "B", "A", "2020-11-22", (3, 0))]}
    plain = build_careers(slices, SEEDS, config=NEUTRAL)
    with_playoff = build_careers(slices, SEEDS, config=NEUTRAL, playoffs=playoff)
    assert with_playoff["B"].points[1] == ("2020-11-22", pytest.approx(with_playoff["B"].points[1][1]))
    assert with_playoff["B"].points[1][1] > plain["B"].points[0][1]
    # The win carries into 2021: B starts it higher than without the play-off.
    assert with_playoff["B"].seasons[1].rating_start > plain["B"].seasons[1].rating_start
    assert [record.league for record in with_playoff["B"].seasons] == ["top", "top"]
    # An unplayed play-off match changes nothing.
    unplayed = build_careers(slices, SEEDS, config=NEUTRAL, playoffs={2020: [match("p2", "B", "A", "2020-11-29")]})
    assert unplayed["B"].seasons[1].rating_start == plain["B"].seasons[1].rating_start


def test_the_backtest_rates_play_off_matches_but_never_scores_them():
    from elitetracker.model.backtest import walk_forward

    slices = [top(2020, [match(1, "A", "B", "2020-05-01", (1, 1))]),
              top(2021, [match(2, "A", "B", "2021-05-01", (1, 1))])]
    seeds = {"A": 1600.0, "B": 1400.0}
    playoff = {2020: [match("p1", "B", "A", "2020-11-22", (3, 0))]}
    plain = walk_forward(slices, seeds, NEUTRAL, score_from_season=2020)
    rated = walk_forward(slices, seeds, NEUTRAL, score_from_season=2020, playoffs=playoff)
    assert set(rated.predictions) == set(plain.predictions) == {"1", "2"}
    # B's play-off win makes it likelier in 2021's match.
    assert rated.predictions["2"][0].away_win > plain.predictions["2"][0].away_win


def test_an_awarded_result_rates_the_score_on_the_pitch():
    from elitetracker.model.attack_defence import AttackDefence
    from elitetracker.normalize.matches import AWARDED_ON_PITCH, on_pitch

    def m(mid, hg, ag):
        return Match(mid, "2025-11-22", "16:00", "A", "B", hg, ag, True, home_id="1", away_id="2")

    awarded, level = m("4695581", 3, 0), m("x", 3, 3)
    assert AWARDED_ON_PITCH["4695581"] == (3, 3)
    assert (on_pitch(awarded).home_goals, on_pitch(awarded).away_goals) == (3, 3)
    assert on_pitch(m("2948710", 0, 3)) is None
    a, b = AttackDefence(), AttackDefence()
    a.observe(awarded)
    b.observe(level)
    assert a.attack == b.attack and a.defence == b.defence
    walk = AttackDefence()
    walk.observe(m("2948710", 0, 3))
    assert walk.attack == {} and walk.defence == {}
