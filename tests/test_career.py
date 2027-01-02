import pytest

from elitetracker.model.career import SeasonSlice, build_careers
from elitetracker.model.europe_rating import KEEP, LOW, POINTS_PER_STRENGTH, EuropeanEvent
from elitetracker.model.initial_ratings import TeamRating
from elitetracker.normalize.matches import Match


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
    return SeasonSlice("eliteserien", "Top Flight", season, matches)


def second(season, matches):
    return SeasonSlice("obosligaen", "Second Tier", season, matches)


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
    def test_the_winter_keeps_most_of_the_lead(self):
        """The point of a career: December's rating is March's starting rating, but for the winter's pull."""
        careers = build_careers(two_season_slices(), SEEDS)
        first, secondseason = careers["A"].seasons
        assert secondseason.rating_start - 1500 == pytest.approx(KEEP * (first.rating_end - 1500), abs=0.1)

    def test_seeds_are_used_only_once(self):
        careers = build_careers(two_season_slices(), SEEDS)
        assert careers["A"].seasons[0].rating_start == pytest.approx(1600)
        assert careers["A"].seasons[1].rating_start != pytest.approx(1600)


class TestPoints:
    def test_a_point_is_recorded_for_every_match_played(self):
        careers = build_careers(two_season_slices(), SEEDS)
        assert [point[0] for point in careers["A"].points] == ["2020-04-01", "2020-09-01", "2021-03-31", "2021-04-01", "2021-09-01"]
        assert [len(point) for point in careers["B"].points] == [3, 3, 2, 3, 3]          # the day before a season: no match, no change
        assert careers["A"].points[3][2] == pytest.approx(careers["A"].points[3][1] - careers["A"].points[2][1], abs=0.11)

    def test_points_are_chronological(self):
        careers = build_careers(two_season_slices(), SEEDS)
        dates = [date for date, *_ in careers["A"].points]
        assert dates == sorted(dates)

    def test_ratings_stay_zero_sum_across_seasons(self):
        careers = build_careers(two_season_slices(), SEEDS)
        assert sum(career.current_rating for career in careers.values()) == pytest.approx(3000)

    def test_unplayed_matches_record_nothing(self):
        slices = [top(2020, [match(1, "A", "B", "2020-04-01")])]
        careers = build_careers(slices, SEEDS)
        assert careers["A"].points == []
        assert careers["A"].seasons[0].rating_end == pytest.approx(1600)


class TestDivisions:
    def test_both_divisions_share_one_scale(self):
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(1, 0))]),
            second(2020, [match(2, "C", "D", "2020-04-02", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS)
        assert set(careers) == {"A", "B", "C", "D"}

    def test_a_club_changing_division_keeps_its_rating(self):
        """Relegation moves a club between tables, not to a different scale: the winter pulls it toward the division it was in."""
        slices = [
            top(2020, [match(1, "A", "B", "2020-04-01", score=(0, 3))]),
            second(2021, [match(2, "A", "C", "2021-04-01", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS)
        first, secondseason = careers["A"].seasons
        assert (first.league, secondseason.league) == ("eliteserien", "obosligaen")
        assert secondseason.rating_start == pytest.approx(1500 + KEEP * (first.rating_end - 1500), abs=0.1)

    def test_a_club_from_below_starts_under_its_divisions_mean(self):
        slices = [top(2020, [match(1, "A", "B", "2020-04-01")]), second(2020, [match(2, "C", "D", "2020-04-01")]), second(2021, [match(3, "C", "New", "2021-04-01")])]
        start = lambda careers, club: careers[club].seasons[-1].rating_start
        careers = build_careers(slices, SEEDS | {c: TeamRating(c, c, 1320) for c in "CD"})
        assert start(careers, "New") == pytest.approx(1500 - POINTS_PER_STRENGTH * 0.7 + POINTS_PER_STRENGTH * LOW, abs=0.1)

    def test_a_promoted_clubs_matches_tell_how_far_apart_the_divisions_are(self):
        """Clubs that go up and do well lift every club they left behind."""
        def last(score):
            slices = [top(2020, [match(1, "A", "B", "2020-04-01", (1, 1))]), second(2020, [match(2, "C", "D", "2020-04-01", (1, 1))]),
                      top(2021, [match(3, "A", "C", "2021-04-01", score)]), second(2021, [match(4, "B", "D", "2021-05-01")])]
            return build_careers(slices, SEEDS | {c: TeamRating(c, c, 1320) for c in "CD"})["D"].seasons[-1].rating_end
        assert last((0, 3)) > last((3, 0))

    def test_seasons_are_replayed_oldest_first_whatever_the_input_order(self):
        forward = build_careers(two_season_slices(), SEEDS)
        backward = build_careers(list(reversed(two_season_slices())), SEEDS)
        assert forward["A"].points == backward["A"].points


class TestSeasonRecords:
    def test_one_record_per_season_played(self):
        careers = build_careers(two_season_slices(), SEEDS)
        assert [record.season for record in careers["A"].seasons] == [2020, 2021]

    def test_record_carries_the_final_table_position(self):
        careers = build_careers(two_season_slices(), SEEDS)
        # A won both 2020 matches, so it finished top of that season.
        assert careers["A"].seasons[0].position == 1
        assert careers["B"].seasons[0].position == 2

    def test_rating_change_is_end_minus_start(self):
        careers = build_careers(two_season_slices(), SEEDS)
        record = careers["A"].seasons[0]
        assert record.rating_change == pytest.approx(record.rating_end - record.rating_start)

    def test_a_winning_season_raises_the_rating(self):
        careers = build_careers([top(2020, [match(1, "A", "B", "2020-04-01", score=(3, 0)), match(2, "B", "A", "2020-09-01", score=(0, 3))])], SEEDS)
        assert careers["A"].seasons[0].rating_change > 0
        assert careers["B"].seasons[0].rating_change < 0

    def test_a_narrow_win_by_a_big_favourite_is_less_than_expected(self):
        careers = build_careers([top(2020, [match(1, "A", "B", "2020-04-01", score=(1, 0))])], SEEDS)
        assert careers["A"].seasons[0].rating_change < 0

    def test_points_and_played_come_from_the_table(self):
        careers = build_careers(two_season_slices(), SEEDS)
        record = careers["A"].seasons[0]
        assert (record.played, record.points) == (2, 6)


class TestSummaries:
    def test_peak_and_trough_bracket_the_line(self):
        careers = build_careers(two_season_slices(), SEEDS)
        career = careers["A"]
        values = [rating for _, rating, *_ in career.points]
        assert career.peak[1] == max(values)
        assert career.trough[1] == min(values)

    def test_current_rating_is_the_last_point(self):
        careers = build_careers(two_season_slices(), SEEDS)
        assert careers["A"].current_rating == careers["A"].points[-1][1]

    def test_a_club_with_no_matches_has_no_peak(self):
        slices = [top(2020, [match(1, "A", "B", "2020-04-01")])]
        careers = build_careers(slices, SEEDS)
        assert careers["A"].peak is None
        assert careers["A"].current_rating == 0.0

    def test_the_latest_spelling_of_a_name_wins(self):
        slices = [
            top(2020, [match(1, "Old Name", "B", "2020-04-01", score=(1, 0))]),
        ]
        careers = build_careers(slices, SEEDS)
        assert careers["Old Name"].team == "Old Name"


class TestReproducibility:
    def test_same_input_gives_the_same_history(self):
        first = build_careers(two_season_slices(), SEEDS)
        second_run = build_careers(two_season_slices(), SEEDS)
        assert {k: v.points for k, v in first.items()} == {k: v.points for k, v in second_run.items()}

    def test_empty_input(self):
        assert build_careers([], SEEDS) == {}


def test_a_match_in_europe_moves_the_club_and_its_league():
    slices = [top(2026, [match(1, "A", "B", "2026-07-01", (1, 1)), match(2, "A", "B", "2026-10-01")])]
    abroad = [EuropeanEvent("2026-07-20", "A", 0.5, (3.0, 0.0), (1.4, 1.4), None, {"": 0.1, "A": 0.1}, 0.0),
              EuropeanEvent("2026-08-20", "A", 0.5, (3.0, 0.0), (1.4, 1.4), None, {"": 0.12, "A": 0.2}, 0.1)]
    careers = build_careers(slices, SEEDS, europe=abroad)
    (_, league, _), (_, first, _), (day, second_, change) = careers["A"].points
    assert league == first and careers["A"].seasons[0].rating_start == pytest.approx(1600 + 0.1 * POINTS_PER_STRENGTH)   # the league is placed from the start
    assert (day, change) == ("2026-08-20", pytest.approx(0.1 * POINTS_PER_STRENGTH)) and second_ - first == pytest.approx(change, abs=0.11)
    assert len(careers["B"].points) == 1 and careers["B"].seasons[0].rating_end - careers["B"].points[0][1] == pytest.approx(0.02 * POINTS_PER_STRENGTH, abs=0.11)


def test_a_play_off_match_moves_the_ratings_but_makes_no_table_or_membership():
    """elo-v18.0: a play-off match after the season is rated like any match, in
    kickoff order, and its rating reaches the next season; it adds no season
    record, so the club's division is still its league's."""
    slices = [top(2020, [match(1, "A", "B", "2020-05-01", (1, 1))]),
              top(2021, [match(2, "A", "B", "2021-05-01", (1, 1))])]
    playoff = {2020: [match("p1", "B", "A", "2020-11-22", (3, 0))]}
    plain = build_careers(slices, SEEDS)
    with_playoff = build_careers(slices, SEEDS, playoffs=playoff)
    assert with_playoff["B"].points[1][0] == "2020-11-22"
    assert with_playoff["B"].points[1][1] > plain["B"].points[0][1]
    # The win carries into 2021: B starts it higher than without the play-off.
    assert with_playoff["B"].seasons[1].rating_start > plain["B"].seasons[1].rating_start
    assert [record.league for record in with_playoff["B"].seasons] == ["eliteserien", "eliteserien"]
    # An unplayed play-off match changes nothing.
    unplayed = build_careers(slices, SEEDS, playoffs={2020: [match("p2", "B", "A", "2020-11-29")]})
    assert unplayed["B"].seasons[1].rating_start == plain["B"].seasons[1].rating_start


def test_the_backtest_rates_play_off_matches_but_never_scores_them():
    from elitetracker.model.backtest import walk_forward

    slices = [top(2020, [match(1, "A", "B", "2020-05-01", (1, 1))]),
              top(2021, [match(2, "A", "B", "2021-05-01", (1, 1))])]
    seeds = {"A": 1600.0, "B": 1400.0}
    playoff = {2020: [match("p1", "B", "A", "2020-11-22", (3, 0))]}
    plain = walk_forward(slices, seeds, score_from_season=2020)
    rated = walk_forward(slices, seeds, score_from_season=2020, playoffs=playoff)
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
