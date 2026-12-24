"""The high-stakes feature: which remaining fixtures swing a
contender's band chance most.

The unit tests drive `_compute_high_stakes` on hand-built
conditional tallies, so the arithmetic is exact and every branch
of the filters is reachable. The integration tests run the real
Monte Carlo and check the tally invariant and the report contract.
"""

import json
from dataclasses import asdict

import pytest

from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match
import numpy as np

from elitetracker.pipeline import (
    RUN_IN_ROUNDS, Band, _add_swings, _compute_high_stakes, _coming_round, _next_stakes, _rival_watch, build_all_careers, build_report,
)
from elitetracker.simulation.history import HistoryConfig
from elitetracker.simulation.season import SimulationConfig, simulate_season

# A two-club world: the title and the drop are the only bands that
# can be contended for, which is exactly what the orientation tests
# need pinned down.
BANDS = (
    Band("Champions", 1, 1, "champion"),
    Band("Relegation", 2, 2, "relegation"),
)
# The filter tests want one band: in a two-club world every club
# contends for both, which would double its entries.
TITLE = (BANDS[0],)


def match(match_id, home, away, day=1, score=None):
    home_goals, away_goals = score if score else (None, None)
    date = day if isinstance(day, str) else f"2026-03-{day:02d}"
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


def tallies(outcomes, positions=2):
    """One fixture's conditional tally: `outcomes` maps an outcome
    code to {side: position counts} (0 the home club, 1 the away
    club); missing cells are zero."""
    fixture = [[[0] * positions for _ in range(2)] for _ in range(3)]
    for outcome, per_side in outcomes.items():
        for side, counts in per_side.items():
            fixture[outcome][side] = counts
    return fixture


def league_matches():
    games = [
        match(1, "A", "B", day=1, score=(2, 0)),
        match(2, "C", "D", day=1, score=(1, 1)),
    ]
    games += [
        match(10 + i, home, away, day=10 + i)
        for i, (home, away) in enumerate(
            [("A", "B"), ("C", "D"), ("A", "C"), ("B", "D"), ("A", "D"), ("B", "C")]
        )
    ]
    return games


RATINGS = {"A": 1600, "B": 1500, "C": 1450, "D": 1400}


class TestStakeOrientation:
    def test_getting_in_bands_read_the_win_and_relegation_the_loss(self):
        """The chance of the band given the favourable outcome: for a
        getting-in band that is the win, for relegation the loss --
        losing is what brings the drop closer."""
        # A win puts A top for certain, a loss leaves it top a
        # quarter of the time; the draw splits the difference.
        # B's finishing counts are flat, so only A has a swing.
        conditionals = [tallies({
            0: {0: [1000, 0], 1: [500, 500]},
            1: {0: [500, 500], 1: [500, 500]},
            2: {0: [250, 750], 1: [500, 500]},
        })]
        clubs = ["A", "B"]
        fixtures = [match("f0", "A", "B")]
        unconditional = {"A": [0.5833, 0.4167], "B": [0.4167, 0.5833]}
        entries = _compute_high_stakes(
            conditionals, clubs, fixtures, unconditional, BANDS,
            SimulationConfig(simulations=3000),
        )
        champions = next(
            e for e in entries if e["team_id"] == "A" and e["band_tone"] == "champion"
        )
        assert champions["p_favourable"] == 1.0
        assert champions["p_unfavourable"] == 0.25
        assert champions["p_draw"] == 0.5
        relegation = next(
            e for e in entries if e["team_id"] == "A" and e["band_tone"] == "relegation"
        )
        assert relegation["p_favourable"] == 0.75
        assert relegation["p_unfavourable"] == 0.0
        assert relegation["p_draw"] == 0.5


class TestPairingCollapse:
    def test_a_pairing_collapses_to_its_higher_swing_leg(self):
        """Two legs against one opponent produce one entry per club
        and band, naming the higher-swing leg, with both legs
        attached so the view can show the whole pairing."""
        # Leg f0 (A at home): A is certain top on a win and certain
        # second on a loss -- a full swing. Leg f1 (A away): the
        # same shape at half the swing.
        leg0 = tallies({
            0: {0: [1000, 0], 1: [0, 1000]},
            1: {0: [500, 500], 1: [500, 500]},
            2: {0: [0, 1000], 1: [1000, 0]},
        })
        # (B is at home in f1: the home side's counts come first.)
        leg1 = tallies({
            0: {0: [1125, 375], 1: [375, 1125]},
            1: {0: [750, 750], 1: [750, 750]},
            2: {0: [375, 1125], 1: [1125, 375]},
        })
        conditionals = [leg0, leg1]
        clubs = ["A", "B"]
        fixtures = [match("f0", "A", "B", day=1), match("f1", "B", "A", day=2)]
        unconditional = {"A": [0.5, 0.5], "B": [0.5, 0.5]}
        entries = _compute_high_stakes(
            conditionals, clubs, fixtures, unconditional, BANDS,
            SimulationConfig(simulations=3000),
        )
        champions = [
            e for e in entries if e["team_id"] == "A" and e["band_tone"] == "champion"
        ]
        assert len(champions) == 1
        entry = champions[0]
        assert entry["match_id"] == "f0"
        assert sorted(entry["leg_match_ids"]) == ["f0", "f1"]
        assert entry["swing"] == 1.0


class TestFilters:
    def test_a_club_out_of_contention_gets_no_entry(self):
        """A club below the band-probability bar is not a contender,
        however decisive its fixtures are."""
        conditionals = [tallies({
            0: {0: [1000, 0], 1: [0, 1000]},
            1: {0: [500, 500], 1: [500, 500]},
            2: {0: [0, 1000], 1: [1000, 0]},
        })]
        clubs = ["A", "B"]
        fixtures = [match("f0", "A", "B")]
        # B is certain to finish top whatever happens, but the model
        # gives it a 5% chance: below the contention bar.
        unconditional = {"A": [0.95, 0.05], "B": [0.05, 0.95]}
        entries = _compute_high_stakes(
            conditionals, clubs, fixtures, unconditional, TITLE,
            SimulationConfig(simulations=3000),
        )
        assert [e["team_id"] for e in entries] == ["A"]

    def test_a_branch_thinner_than_the_floor_is_left_off(self):
        """A branch holding too few runs is Monte Carlo noise, not a
        probability: the fixture is left off rather than divided
        into a tiny denominator."""
        # A's branches swing the title; B's finishing counts
        # are flat, so B has no stake of its own to report.
        thin = tallies({
            0: {0: [2900, 0], 1: [50, 50]},
            1: {0: [0, 0], 1: [50, 50]},
            2: {0: [50, 50], 1: [50, 50]},
        })
        thick = tallies({
            0: {0: [2400, 0], 1: [300, 300]},
            1: {0: [0, 0], 1: [300, 300]},
            2: {0: [300, 300], 1: [300, 300]},
        })
        clubs = ["A", "B"]
        fixtures = [match("f0", "A", "B")]
        unconditional = {"A": [0.8, 0.2], "B": [0.05, 0.95]}
        config = SimulationConfig(simulations=3000)
        # The loss branch holds 100 runs: under the floor. A's swing
        # would be 0.5, so only the guard can be keeping it off.
        assert _compute_high_stakes([thin], clubs, fixtures, unconditional, TITLE, config) == []
        # Thicken the branch to 600 runs and the stake appears.
        entries = _compute_high_stakes([thick], clubs, fixtures, unconditional, TITLE, config)
        assert [e["team_id"] for e in entries] == ["A"]

    def test_empty_inputs_produce_no_entries(self):
        assert _compute_high_stakes(None, ["A"], [], {}, BANDS) == []
        assert _compute_high_stakes([], ["A"], [], {}, BANDS) == []
        # A club with no recorded chances has a zero baseline.
        assert _compute_high_stakes(
            [[[ [0] ]]], ["A"], [match("f0", "A", "B")], {}, BANDS
        ) == []


# A full swing for A: certain top on a win, certain second on a loss.
DECIDER = tallies({
    0: {0: [1000, 0], 1: [0, 1000]},
    1: {0: [500, 500], 1: [500, 500]},
    2: {0: [0, 1000], 1: [1000, 0]},
})


class TestRunIn:
    def test_badges_wait_for_the_run_in(self):
        """Before the last RUN_IN_ROUNDS rounds no fixture is knowably
        decisive, so none is badged however big its swing. A
        two-club league plays one match a round."""
        clubs = ["A", "B"]
        unconditional = {"A": [0.5, 0.5], "B": [0.5, 0.5]}
        config = SimulationConfig(simulations=3000)

        def stakes(rounds):
            fixtures = [match(f"f{i}", "A", "B", day=i + 1) for i in range(rounds)]
            return _compute_high_stakes([DECIDER] * rounds, clubs, fixtures, unconditional, TITLE, config)

        assert stakes(RUN_IN_ROUNDS)
        assert stakes(RUN_IN_ROUNDS + 1) == []


class TestNextStakes:
    def test_the_next_fixture_is_named_all_season(self):
        """The line names the club's next fixture by date, not its
        biggest one, and holds before the run-in too. A club whose
        next result moves nothing gets no line."""
        # A's next match only nudges the title; every later one is a
        # decider. B's counts in the next match are flat.
        nudge = tallies({
            0: {0: [750, 250], 1: [500, 500]},
            1: {0: [500, 500], 1: [500, 500]},
            2: {0: [500, 500], 1: [500, 500]},
        })
        rounds = RUN_IN_ROUNDS + 1
        # The next fixture is listed last: order comes from the date.
        fixtures = [match(f"f{i}", "A", "B", day=i + 2) for i in range(rounds - 1)]
        fixtures.append(match("next", "A", "B", day=1))
        conditionals = [DECIDER] * (rounds - 1) + [nudge]
        args = (conditionals, ["A", "B"], fixtures, {"A": [0.5, 0.5], "B": [0.5, 0.5]},
                TITLE, SimulationConfig(simulations=3000))
        assert _compute_high_stakes(*args) == []
        entries = _next_stakes(*args)
        assert [e["team_id"] for e in entries] == ["A"]
        assert entries[0]["match_id"] == "next"
        assert entries[0]["leg_match_ids"] == ["next"]
        assert entries[0]["swing"] == 0.25

    def test_the_band_with_most_at_stake_is_named(self):
        """A club riding on two bands gets the one its next result
        moves most: here the drop, not the title."""
        # Three clubs, three places: A wins and is never bottom,
        # loses and is bottom half the time; the title barely moves.
        fixture = tallies({
            0: {0: [600, 400, 0]},
            2: {0: [500, 0, 500]},
        }, positions=3)
        bands = (Band("Champions", 1, 1, "champion"), Band("Relegation", 3, 3, "relegation"))
        entries = _next_stakes(
            [fixture], ["A", "B", "C"], [match("f0", "A", "B")],
            {"A": [0.5, 0.2, 0.3]}, bands, SimulationConfig(simulations=3000),
        )
        assert [(e["team_id"], e["band_tone"]) for e in entries] == [("A", "relegation")]
        assert entries[0]["p_favourable"] == 0.5
        assert entries[0]["p_unfavourable"] == 0.0

    def test_with_weights_the_title_outranks_a_slightly_bigger_swing(self):
        """The excitement rating's race: swing times the band's weight."""
        # A win against a loss moves the title by 0.30 and the top two by 0.33.
        fixture = tallies({0: {0: [600, 330, 70]}, 2: {0: [300, 300, 400]}}, positions=3)
        bands = (Band("Champions", 1, 1, "champion"), Band("CL", 1, 2, "top"))
        args = ([fixture], ["A", "B", "C"], [match("f0", "A", "B")], {"A": [0.4, 0.3, 0.3]}, bands,
                SimulationConfig(simulations=3000))
        assert [e["band_label"] for e in _next_stakes(*args)] == ["CL"]
        assert [e["band_label"] for e in _next_stakes(*args, weights={"champion": 1.0, "top": 0.85})] == ["Champions"]


class TestRivalWatch:
    """Other clubs' matches that move a club's band chance."""

    def watch(self, title_by_result, drop_by_result, fixtures=None, baseline=(0.5, 0.2)):
        # Clubs A, B, C; fixture 0 is B v C, so A is not playing in it.
        rivals = np.zeros((1, 3, 3, 2), dtype=np.int64)
        for k in range(3):
            rivals[0, k, 0] = (title_by_result[k], drop_by_result[k])
        runs = np.array([[1000, 1000, 1000]])
        bands = (Band("Champions", 1, 1, "champion"), Band("Relegation", 3, 3, "relegation"))
        fixtures = fixtures or [match("f0", "B", "C")]
        return _rival_watch(rivals, runs, ["A", "B", "C"], fixtures, {"A": [baseline[0], 0.3, baseline[1]]},
                            bands, SimulationConfig(simulations=3000))

    def test_the_result_that_helps_and_the_one_that_hurts_are_named_per_race(self):
        entries = self.watch([800, 500, 200], [100, 400, 700])
        title = next(e for e in entries if e["band_tone"] == "champion")
        assert (title["helps"], title["p_helps"], title["hurts"], title["p_hurts"]) == ("home", 0.8, "away", 0.2)
        assert title["swing"] == pytest.approx(0.6) and title["p_baseline"] == 0.5
        # The track draws all three results: home win, draw, away win.
        assert (title["p_home_win"], title["p_draw"], title["p_away_win"]) == (0.8, 0.5, 0.2)
        assert (title["home"], title["away"], title["match_id"]) == ("B", "C", "f0")

    def test_the_drop_is_helped_by_the_lower_figure(self):
        # A's relegation chance is 10 % after a B win and 70 % after a C win:
        # a B win helps, whatever the title figures do.
        entries = self.watch([500, 500, 500], [100, 400, 700], baseline=(0.5, 0.3))
        drop = next(e for e in entries if e["band_tone"] == "relegation")
        assert (drop["helps"], drop["p_helps"], drop["hurts"], drop["p_hurts"]) == ("home", 0.1, "away", 0.7)

    def test_one_entry_per_match_on_the_race_it_moves_most(self):
        entries = self.watch([800, 500, 200], [250, 400, 450], baseline=(0.5, 0.3))
        assert [e["band_tone"] for e in entries] == ["champion"]   # 0.6 beats 0.2

    def test_a_clubs_own_matches_and_small_swings_are_left_off(self):
        assert self.watch([800, 500, 200], [100, 400, 700], fixtures=[match("f0", "A", "C")]) == []
        assert self.watch([505, 500, 495], [300, 300, 310]) == []

    def test_clubs_out_of_a_race_and_thin_branches_are_left_off(self):
        # A has a 5 % title chance and a 5 % drop chance: no entry for either.
        assert self.watch([800, 500, 200], [100, 400, 700], baseline=(0.05, 0.05)) == []
        rivals = np.zeros((1, 3, 3, 2), dtype=np.int64)
        rivals[0, :, 0, 0] = (80, 50, 20)
        thin = np.array([[100, 100, 100]])
        assert _rival_watch(rivals, thin, ["A", "B", "C"], [match("f0", "B", "C")], {"A": [0.5, 0.3, 0.2]},
                            (Band("Champions", 1, 1, "champion"),), SimulationConfig(simulations=3000)) == []

    def test_nothing_without_the_tallies(self):
        assert _rival_watch(None, None, ["A"], [match("f0", "B", "C")], {}, BANDS) == []

    def test_only_keeps_to_the_matches_named_for_the_club(self):
        rivals = np.zeros((1, 3, 3, 2), dtype=np.int64)
        rivals[0, :, 0, 0] = (800, 500, 200)
        runs = np.full((1, 3), 1000)
        ask = lambda only: _rival_watch(rivals, runs, ["A", "B", "C"], [match("f0", "B", "C")],  # noqa: E731
                                        {"A": [0.5, 0.3, 0.2]}, BANDS, SimulationConfig(simulations=3000), only=only)
        assert [entry["match_id"] for entry in ask({"A": {"f0"}})] == ["f0"]
        assert ask({"A": {"other"}}) == [] and ask({}) == []


def test_coming_round_is_the_round_of_the_next_fixture_and_drops_a_postponed_match():
    from dataclasses import replace

    games = [replace(match("f0", "A", "B"), round=5, date="2026-05-10"),
             replace(match("f1", "C", "D"), round=5, date="2026-05-11"),
             replace(match("f2", "E", "F"), round=5, date="2026-08-01"),
             replace(match("f3", "A", "C"), round=6, date="2026-05-17")]
    coming = _coming_round(games)
    assert coming["A"] == {"f0", "f1"} and coming["E"] == {"f2"}

    def test_the_tally_matches_the_conditionals_for_the_clubs_playing(self):
        """For the two clubs in a fixture the band tally is the position tally
        summed over the band's places, and every fixture's outcomes cover the runs."""
        games = league_matches()
        edges = ((1, 1), (2, 4))
        config = SimulationConfig(simulations=400, seed=3)
        projection = simulate_season(games, RATINGS, config=config, rival_bands=edges)
        unplayed = [game for game in games if not game.played]
        order = [row.team_id for row in table_from_matches(games)]
        assert (projection.rival_runs.sum(axis=1) == config.simulations).all()
        for fixture_index, game in enumerate(unplayed):
            for side, club_id in enumerate((game.home_id, game.away_id)):
                club = order.index(club_id)
                for outcome in range(3):
                    positions = projection.conditionals[fixture_index][outcome][side]
                    for band, (first, last) in enumerate(edges):
                        assert projection.rivals[fixture_index][outcome][club][band] == sum(positions[first - 1:last])
        # The bands cover every place, so any club's branches add up to the run count.
        assert (projection.rivals.sum(axis=(1, 3)) == config.simulations).all()

    def test_the_finishing_odds_are_the_same_with_the_tally_on(self):
        games = league_matches()
        config = SimulationConfig(simulations=400, seed=3)
        plain = simulate_season(games, RATINGS, config=config)
        watched = simulate_season(games, RATINGS, config=config, rival_bands=((1, 1), (2, 4)))
        assert [t.position_probabilities for t in plain.teams] == [t.position_probabilities for t in watched.teams]


class TestSimulation:
    def test_the_three_outcome_branches_sum_to_the_run_count(self):
        """The tally invariant: for any fixture and either club in
        it, the three outcome branches sum to exactly the run count,
        because every run lands the club in exactly one branch."""
        projection = simulate_season(
            league_matches(), RATINGS,
            config=SimulationConfig(simulations=400, seed=3),
        )
        unplayed = [game for game in league_matches() if not game.played]
        for fixture_index, game in enumerate(unplayed):
            for side in (0, 1):
                total = sum(
                    sum(branch[side]) for branch in projection.conditionals[fixture_index]
                )
                assert total == projection.simulations

    def test_conditionals_reproduce_the_finishing_odds(self):
        """Summing a club's branches over the fixtures it plays must
        rebuild its finishing-position probabilities exactly."""
        games = league_matches()
        projection = simulate_season(
            games, RATINGS, config=SimulationConfig(simulations=400, seed=3)
        )
        unplayed = [game for game in games if not game.played]
        for team in projection.teams:
            # The fixtures the club plays, each as the side it is on.
            sides = [
                (fixture_index, 0 if game.home_id == team.team_id else 1)
                for fixture_index, game in enumerate(unplayed)
                if team.team_id in (game.home_id, game.away_id)
            ]
            for position in range(len(projection.teams)):
                tally = sum(
                    projection.conditionals[fixture_index][outcome][side][position]
                    for fixture_index, side in sides
                    for outcome in range(3)
                )
                expected = len(sides) * projection.simulations * team.position_probabilities[position]
                assert tally == pytest.approx(expected)

    def test_the_same_seed_reproduces_the_same_stakes(self):
        games = league_matches()
        clubs = [row.team_id for row in table_from_matches(games)]
        unplayed = [game for game in games if not game.played]
        bands = (BANDS[0], BANDS[1])
        config = SimulationConfig(simulations=3000, seed=9)
        stakes = []
        for _ in range(2):
            projection = simulate_season(games, RATINGS, config=config)
            unconditional = {
                team.team_id: team.position_probabilities for team in projection.teams
            }
            stakes.append(_compute_high_stakes(
                projection.conditionals, clubs, unplayed, unconditional, bands, config,
            ))
        assert stakes[0] == stakes[1]
        assert stakes[0]  # this league has stakes to reproduce


@pytest.fixture
def tiny_league(tmp_path):
    """A two-club Eliteserien, level on points, with one match left."""
    for slug, pair in (("eliteserien", ["A", "B"]), ("obosligaen", ["C", "D"])):
        (tmp_path / f"{slug}_2014_standings.json").write_text(json.dumps([
            dict(position=i + 1, team=name, team_id=name, played=2, wins=1,
                 draws=0, losses=1, goals_for=2, goals_against=2, points=3)
            for i, name in enumerate(pair)
        ]), encoding="utf-8")
        for season in (2015, 2016):
            games = [
                match(f"{slug[0]}{season}1", pair[0], pair[1], f"{season}-03-01", score=(2, 0)),
                match(f"{slug[0]}{season}2", pair[1], pair[0], f"{season}-06-01", score=(1, 0)),
            ]
            if slug == "eliteserien" and season == 2016:
                # The decider: both clubs are level on points and
                # goal difference, so this match settles the title.
                games.append(match("e20163", "A", "B", "2016-09-01"))
            (tmp_path / f"{slug}_{season}_matches.json").write_text(
                json.dumps([asdict(game) for game in games]), encoding="utf-8"
            )
    return tmp_path


class TestReport:
    def test_the_report_carries_the_stakes_and_the_table_points_at_them(self, tiny_league):
        careers = build_all_careers(tiny_league)
        report = build_report(
            "eliteserien", 2016, root=tiny_league, careers=careers,
            simulation=SimulationConfig(simulations=2000, seed=4),
            history=HistoryConfig(simulations=60, max_snapshots=4),
        )
        entries = report["high_stakes"]
        assert entries
        for entry in entries:
            for key in (
                "team_id", "team", "opponent_id", "opponent", "band_label",
                "band_first", "band_last", "band_tone", "match_id",
                "leg_match_ids", "date", "home_id", "away_id",
                "p_baseline", "p_favourable", "p_unfavourable", "swing",
            ):
                assert key in entry
            assert entry["leg_match_ids"]
            assert entry["match_id"] in entry["leg_match_ids"]
            assert 0.0 <= entry["p_favourable"] <= 1.0
            assert 0.0 <= entry["p_unfavourable"] <= 1.0
        # Sorted by swing, biggest first.
        swings = [entry["swing"] for entry in entries]
        assert swings == sorted(swings, reverse=True)
        # The title decider must be in there for both clubs: the
        # winner is certain to finish top, the loser certain second.
        deciders = [e for e in entries if e["match_id"] == "e20163"]
        assert {e["team_id"] for e in deciders} == {"A", "B"}
        for entry in deciders:
            assert entry["p_favourable"] == pytest.approx(1.0)
            assert entry["p_unfavourable"] == pytest.approx(0.0)
        # The table rows point at their own entries.
        table = {row["team_id"]: row for row in report["table"]}
        for entry in entries:
            assert entry["match_id"] in table[entry["team_id"]]["high_stakes_match_ids"]
        for row in report["table"]:
            own = [e for e in entries if e["team_id"] == row["team_id"]]
            assert row["high_stakes_match_ids"] == [e["match_id"] for e in own]

    def test_the_report_carries_each_clubs_next_stake(self, tiny_league):
        careers = build_all_careers(tiny_league)
        report = build_report(
            "eliteserien", 2016, root=tiny_league, careers=careers,
            simulation=SimulationConfig(simulations=2000, seed=4),
            history=HistoryConfig(simulations=60, max_snapshots=4),
        )
        # The decider is both clubs' next match, and it settles the title.
        entries = {e["team_id"]: e for e in report["next_stakes"]}
        assert set(entries) == {"A", "B"}
        for entry in entries.values():
            assert entry["match_id"] == "e20163"
            assert entry["band_tone"] == "champion"

    def test_a_finished_season_has_no_stakes(self, tiny_league):
        careers = build_all_careers(tiny_league)
        report = build_report(
            "eliteserien", 2015, root=tiny_league, careers=careers,
            simulation=SimulationConfig(simulations=2000, seed=4),
            history=HistoryConfig(simulations=60, max_snapshots=4),
        )
        assert report["model"]["matches_remaining"] == 0
        assert report["high_stakes"] == []
        assert report["next_stakes"] == []
        for row in report["table"]:
            assert row["high_stakes_match_ids"] == []

    def test_the_same_seed_builds_the_same_stakes(self, tiny_league):
        careers = build_all_careers(tiny_league)
        kwargs = dict(
            root=tiny_league, careers=careers,
            simulation=SimulationConfig(simulations=2000, seed=4),
            history=HistoryConfig(simulations=60, max_snapshots=4),
        )
        first = build_report("eliteserien", 2016, **kwargs)
        second = build_report("eliteserien", 2016, **kwargs)
        assert first["high_stakes"] == second["high_stakes"]


def test_every_fixture_carries_its_swing_not_only_the_next():
    def leg(match_id, win, draw, loss):
        return {"match_id": match_id, "swing": win - loss, "p_favourable": win, "p_draw": draw, "p_unfavourable": loss,
                "home": True, "date": "2026-03-01", "opponent": "x", "fixture_index": 0, "round": 1}

    fixtures = [{"match_id": mid, "home_id": "a", "away_id": "b", "home_win": 0.5, "draw": 0.3, "away_win": 0.2}
                for mid in ("next", "far", "dead")]
    entry = lambda team, band, baseline, one, legs: {
        "team_id": team, "band_label": band.label, "band_tone": band.tone, "p_baseline": baseline, **one}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("elitetracker.pipeline._stake_entry", entry)
        legs = [leg("next", 0.6, 0.5, 0.4), leg("far", 0.8, 0.5, 0.2), leg("dead", 0.5, 0.5, 0.5)]
        _add_swings(fixtures, iter([("a", BANDS[0], 0.5, legs)]), [])
    # 0.5 x 0.1 + 0.2 x 0.1, then 0.5 x 0.3 + 0.2 x 0.3; the title weighs 1.0.
    assert [f["swing"] for f in fixtures] == [0.07, 0.21, 0.0]

    unsimulated = [{"match_id": "next", "home_id": "a", "away_id": "b", "home_win": 0.5, "draw": 0.3, "away_win": 0.2}]
    _add_swings(unsimulated, iter([]), [])
    assert "swing" not in unsimulated[0]
