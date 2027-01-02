import pytest

from elitetracker.model.career import Ratings
from elitetracker.model.initial_ratings import TeamRating
from elitetracker.normalize.matches import Match
from elitetracker.simulation.history import (
    HistoryConfig,
    as_of_date,
    build_history,
    round_snapshot_dates,
    snapshot_dates,
)

FAST = HistoryConfig(simulations=60)


def match(match_id, home, away, date, round_number=None, score=None):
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
        round=round_number,
        home_id=home,
        away_id=away,
    )


def two_team_season(played=2, total=4):
    """Matches on 1..total March, the first `played` of them completed."""
    return [
        match(day, "A", "B", f"2026-03-{day:02d}", round_number=day, score=(2, 0) if day <= played else None)
        for day in range(1, total + 1)
    ]


SEEDS = {
    "A": TeamRating("A", "A", 1500),
    "B": TeamRating("B", "B", 1500),
}


def start(seeds, second=()):
    """The ratings as the season begins, `seeds` by club; those of `second` play in OBOS-ligaen."""
    ratings = Ratings()
    ratings.begin({club: int(club in second) for club in seeds}, {club: seed.rating for club, seed in seeds.items()})
    return ratings


START = start(SEEDS)


class TestAsOfDate:
    def test_later_matches_revert_to_unplayed(self):
        rewound = as_of_date(two_team_season(), "2026-03-01")
        assert [m.played for m in rewound] == [True, False, False, False]

    def test_the_boundary_date_is_included(self):
        """A snapshot is the state at the *end* of its day."""
        rewound = as_of_date(two_team_season(), "2026-03-02")
        assert [m.played for m in rewound] == [True, True, False, False]

    def test_scores_are_cleared_when_rewound(self):
        later = as_of_date(two_team_season(), "2026-03-01")[1]
        assert (later.home_goals, later.away_goals) == (None, None)

    def test_earlier_matches_are_untouched(self):
        original = two_team_season()
        rewound = as_of_date(original, "2026-03-02")
        assert rewound[:2] == original[:2]

    def test_rewinding_before_the_season_clears_everything(self):
        assert all(not m.played for m in as_of_date(two_team_season(), "2026-01-01"))

    def test_the_fixture_list_never_shrinks(self):
        """Snapshots stay comparable only if every one simulates a full season."""
        original = two_team_season()
        for day in range(1, 6):
            assert len(as_of_date(original, f"2026-03-{day:02d}")) == len(original)

    def test_out_of_order_rounds_are_rewound_by_date_not_round(self):
        """Round 12 of Eliteserien 2026 is played after rounds 13-16."""
        games = [
            match("late-round", "A", "B", "2026-08-01", round_number=12, score=(1, 0)),
            match("early-round", "A", "B", "2026-05-01", round_number=16, score=(0, 1)),
        ]
        rewound = as_of_date(games, "2026-06-01")
        assert [m.played for m in rewound] == [False, True]


class TestSnapshotDates:
    def test_includes_preseason_then_every_match_day(self):
        assert snapshot_dates(two_team_season(played=3, total=5), 20) == [
            "2026-02-28", "2026-03-01", "2026-03-02", "2026-03-03",
        ]

    def test_preseason_is_the_day_before_the_first_match(self):
        assert snapshot_dates(two_team_season(), 20)[0] == "2026-02-28"

    def test_dates_are_chronological(self):
        dates = snapshot_dates(two_team_season(played=4, total=4), 20)
        assert dates == sorted(dates)

    def test_several_matches_on_one_day_give_one_snapshot(self):
        games = [
            match(1, "A", "B", "2026-03-01", score=(1, 0)),
            match(2, "C", "D", "2026-03-01", score=(2, 2)),
        ]
        assert snapshot_dates(games, 20) == ["2026-02-28", "2026-03-01"]

    def test_nothing_played_gives_no_snapshots(self):
        assert snapshot_dates(two_team_season(played=0), 20) == []

    def test_thinning_respects_the_cap(self):
        games = [
            match(day, "A", "B", f"2026-03-{day:02d}", score=(1, 0)) for day in range(1, 29)
        ]
        picked = snapshot_dates(games, 6)
        assert len(picked) <= 7
        assert picked[0] == "2026-02-28"
        assert picked[-1] == "2026-03-28"

    def test_thinning_keeps_dates_ordered_and_unique(self):
        games = [
            match(day, "A", "B", f"2026-03-{day:02d}", score=(1, 0)) for day in range(1, 29)
        ]
        picked = snapshot_dates(games, 6)
        assert picked == sorted(set(picked))


class TestRoundSnapshotDates:
    def four_club_season(self, played):
        # Two games a day, so a matchweek (two games) is one day.
        games = []
        for day in range(1, 5):
            stamp = f"2026-03-{day:02d}"
            score = (1, 0) if day <= played else None
            games += [match(day * 2, "A", "B", stamp, score=score), match(day * 2 + 1, "C", "D", stamp, score=score)]
        return games

    def test_preseason_then_one_per_matchweek(self):
        assert round_snapshot_dates(self.four_club_season(3)) == [
            "2026-02-28", "2026-03-01", "2026-03-02", "2026-03-03",
        ]

    def test_a_matchweek_spread_over_days_lands_on_its_last_game(self):
        games = [
            match(1, "A", "B", "2026-03-01", score=(1, 0)),
            match(2, "C", "D", "2026-03-02", score=(1, 0)),
            match(3, "A", "C", "2026-03-08", score=(1, 0)),
            match(4, "B", "D", "2026-03-09", score=(1, 0)),
        ]
        assert round_snapshot_dates(games) == ["2026-02-28", "2026-03-02", "2026-03-09"]

    def test_a_part_played_round_still_gets_the_last_day(self):
        games = [
            match(1, "A", "B", "2026-03-01", score=(1, 0)),
            match(2, "C", "D", "2026-03-01", score=(1, 0)),
            match(3, "A", "C", "2026-03-08", score=(1, 0)),
            match(4, "B", "D", "2026-03-09"),
        ]
        assert round_snapshot_dates(games) == ["2026-02-28", "2026-03-01", "2026-03-08"]

    def test_nothing_played_gives_no_snapshots(self):
        assert round_snapshot_dates(self.four_club_season(0)) == []


class TestBuildHistory:
    def test_one_snapshot_per_sampled_date(self):
        games = two_team_season()
        history = build_history(games, games, START, config=FAST)
        assert [s.date for s in history] == ["2026-02-28", "2026-03-01", "2026-03-02"]

    def test_each_snapshot_is_a_probability_distribution(self):
        games = two_team_season()
        for snapshot in build_history(games, games, START, config=FAST):
            for probabilities in snapshot.positions.values():
                assert sum(probabilities) == pytest.approx(1.0)

    def test_preseason_snapshot_has_nothing_played(self):
        history = build_history(two_team_season(), two_team_season(), START, config=FAST)
        assert history[0].matches_played == 0
        assert history[0].latest_round is None

    def test_matches_played_grows_with_the_season(self):
        games = two_team_season()
        counts = [s.matches_played for s in build_history(games, games, START, config=FAST)]
        assert counts == [0, 1, 2]

    def test_preseason_ratings_are_the_seeds(self):
        history = build_history(two_team_season(), two_team_season(), START, config=FAST)
        assert history[0].ratings == pytest.approx({"A": 1500, "B": 1500})

    def test_a_winning_team_climbs_across_snapshots(self):
        games = two_team_season(played=4, total=4)
        ratings = [s.ratings["A"] for s in build_history(games, games, START, config=FAST)]
        assert ratings == sorted(ratings)
        assert ratings[-1] > ratings[0]

    def test_latest_round_reports_the_furthest_round_played(self):
        games = [
            match(1, "A", "B", "2026-03-01", round_number=5, score=(1, 0)),
            match(2, "A", "B", "2026-03-02", round_number=2, score=(0, 1)),
        ]
        history = build_history(games, games, START, config=FAST)
        # Round 2 was played last, but round 5 is still the furthest reached.
        assert [s.latest_round for s in history] == [None, 5, 5]

    def test_the_final_snapshot_matches_a_direct_simulation(self):
        from elitetracker.model.ratings import build_rating_table
        from elitetracker.simulation.season import SimulationConfig, simulate_season

        games = two_team_season()
        history = build_history(games, games, START, config=FAST)

        from elitetracker.model.attack_defence import AttackDefence

        ratings = build_rating_table(START, games)
        direct = simulate_season(
            games, ratings, ad=AttackDefence().replay(games),
            config=SimulationConfig(simulations=FAST.simulations, seed=FAST.seed),
        )
        for team in direct.teams:
            assert history[-1].positions[team.team_id] == pytest.approx(team.position_probabilities)

    def test_ratings_span_both_divisions(self):
        """Only the league's own matches are simulated, but ratings see everything."""
        league = two_team_season()
        other = [
            match(f"o{day}", "C", "D", f"2026-03-{day:02d}", score=(3, 0)) for day in range(1, 3)
        ]
        history = build_history(league, league + other, start({**SEEDS, "C": TeamRating("C", "C", 1350), "D": TeamRating("D", "D", 1350)}, "CD"), config=FAST)
        assert set(history[-1].positions) == {"A", "B"}

    def test_is_reproducible(self):
        games = two_team_season()
        first = build_history(games, games, START, config=FAST)
        second = build_history(games, games, START, config=FAST)
        assert [s.positions for s in first] == [s.positions for s in second]

    def test_no_played_matches_gives_no_history(self):
        games = two_team_season(played=0)
        assert build_history(games, games, START, config=FAST) == []

    def test_cache_reuses_overlapping_snapshots_and_matches_uncached(self, monkeypatch):
        import elitetracker.simulation.history as history_mod

        games = two_team_season(played=4, total=4)
        earlier = as_of_date(games, "2026-03-02")

        calls = []
        real_simulate = history_mod.simulate_season

        def spy_simulate(*args, **kwargs):
            calls.append(len([m for m in args[0] if m.played]))
            return real_simulate(*args, **kwargs)

        monkeypatch.setattr(history_mod, "simulate_season", spy_simulate)

        cache = {}
        first = build_history(earlier, earlier, START, config=FAST, cache=cache)
        assert len(calls) == 3  # preseason, Mar 1, Mar 2
        assert len(cache) == 3

        calls.clear()
        second = build_history(games, games, START, config=FAST, cache=cache)
        # Only Mar 3 and Mar 4 should be simulated; the first 3 come from cache.
        assert calls == [3, 4]
        assert second[:3] == first
        assert second == build_history(games, games, START, config=FAST)

    def test_cache_does_not_collide_across_simulations_or_seed(self):
        games = two_team_season(played=2, total=4)
        cache = {}
        cfg_a = HistoryConfig(simulations=60, seed=1)
        cfg_b = HistoryConfig(simulations=80, seed=1)
        cfg_c = HistoryConfig(simulations=60, seed=2)

        res_a = build_history(games, games, START, config=cfg_a, cache=cache)
        res_b = build_history(games, games, START, config=cfg_b, cache=cache)
        res_c = build_history(games, games, START, config=cfg_c, cache=cache)

        assert len(cache) == 9  # 3 dates x 3 distinct (simulations, seed) configs
        assert res_a == build_history(games, games, START, config=cfg_a)
        assert res_b == build_history(games, games, START, config=cfg_b)
        assert res_c == build_history(games, games, START, config=cfg_c)
