"""Tests for the walk-forward backtest harness and the shared season replay."""

import json
import math

import pytest

from elitetracker.model.backtest import walk_forward
from elitetracker.model.career import SeasonSlice, replay
from elitetracker.model.elo import EloConfig
from elitetracker.model.europe_rating import APART, KEEP, POINTS_PER_STRENGTH
from elitetracker.normalize.matches import Match


def _match(match_id, home, away, home_goals=None, away_goals=None, date="2020-03-01"):
    return Match(
        match_id=match_id,
        date=date,
        time="18:00",
        home=home,
        away=away,
        home_goals=home_goals,
        away_goals=away_goals,
        played=home_goals is not None,
        home_id=home,
        away_id=away,
    )


def _slices():
    # Season 1: A beats B, C beats D. Season 2: B beats A, D beats C.
    return [
        SeasonSlice("top", "Top", 2020, [_match("m1", "A", "B", 2, 0), _match("m2", "C", "D", 1, 0)]),
        SeasonSlice("top", "Top", 2021, [_match("m3", "B", "A", 2, 1), _match("m4", "D", "C", 2, 0)]),
    ]


def _seeds():
    return {"A": 1600.0, "B": 1400.0, "C": 1600.0, "D": 1400.0}


class TestWalkForwardScoringWindow:
    def test_only_scores_from_the_requested_season(self):
        card = walk_forward(_slices(), _seeds(), EloConfig(), score_from_season=2021)
        assert card.matches == 2  # only the two 2021 matches are scored

    def test_scores_everything_when_window_reaches_back(self):
        card = walk_forward(_slices(), _seeds(), EloConfig(), score_from_season=2020)
        assert card.matches == 4

    def test_reports_finite_loss_and_calibration(self):
        card = walk_forward(_slices(), _seeds(), EloConfig(), score_from_season=2020)
        assert 0 < card.log_loss < 10
        assert 0.0 <= card.calibration_error() <= 1.0

    def test_predicts_before_it_learns(self):
        """A certain-looking result must still be scored on the pre-match rating."""
        slices = [SeasonSlice("top", "Top", 2020, [_match("m", "A", "B", 5, 0)])]
        card = walk_forward(slices, {"A": 1500.0, "B": 1500.0}, EloConfig(home_advantage=0), score_from_season=2020)
        # Level sides, no home edge: P(home win) = 0.5 - 0.26 / 2, whatever the score was.
        assert card.log_loss == pytest.approx(-math.log(0.5 - 0.13))

    def test_league_filter_scores_only_that_league(self):
        slices = _slices() + [SeasonSlice("second", "Second", 2020, [_match("m5", "E", "F", 1, 0)])]
        seeds = {**_seeds(), "E": 1500.0, "F": 1500.0}
        card = walk_forward(slices, seeds, EloConfig(), score_from_season=2020, league="top")
        assert card.matches == 4  # only top-league matches scored


def _season_starts(slices, seeds):
    """Ratings as each season kicks off."""
    return {season: dict(ratings) for season, _, ratings, _ in replay(slices, seeds)}


class TestTheWinter:
    def _unplayed(self, season, league, pairs):
        return SeasonSlice(league, league, season, [
            _match(f"{season}{h}{a}", h, a, date=f"{season}-04-01") for h, a in pairs
        ])

    def test_the_first_season_starts_from_the_tables_before_it(self):
        starts = _season_starts([self._unplayed(2020, "eliteserien", [("A", "B")])], {"A": 1700.0, "B": 1300.0})
        assert starts[2020] == pytest.approx({"A": 1700.0, "B": 1300.0})

    def test_pulls_every_club_toward_its_own_divisions_mean(self):
        seeds = {"A": 1600.0, "B": 1400.0, "C": 1400.0, "D": 1240.0}
        slices = [self._unplayed(year, league, pairs) for year in (2020, 2021) for league, pairs in (("eliteserien", [("A", "B")]), ("obosligaen", [("C", "D")]))]
        ratings = _season_starts(slices, seeds)[2021]
        below = 1500 - POINTS_PER_STRENGTH * APART                       # where the filter has OBOS-ligaen's mean before a ball is kicked
        assert ratings == pytest.approx({"A": 1500 + KEEP * 100, "B": 1500 - KEEP * 100, "C": below + KEEP * (1400 - below), "D": below + KEEP * (1240 - below)})

    def test_a_season_is_completed_even_if_the_caller_skips_its_matches(self):
        starts = _season_starts(_slices(), _seeds())
        assert starts[2021]["A"] > 1600.0  # 2020's win was applied before 2021 started


def test_rps_orders_outcomes_so_a_draw_is_a_smaller_miss():
    from elitetracker.model.backtest import ranked_probability_score
    from elitetracker.model.probabilities import MatchProbabilities
    favourite = MatchProbabilities(0.7, 0.2, 0.1)
    assert ranked_probability_score(favourite, "home_win") < ranked_probability_score(favourite, "draw")
    assert ranked_probability_score(favourite, "draw") < ranked_probability_score(favourite, "away_win")
    assert ranked_probability_score(MatchProbabilities(1.0, 0.0, 0.0), "home_win") == 0.0
    assert ranked_probability_score(MatchProbabilities(1.0, 0.0, 0.0), "away_win") == 1.0


def test_reliability_bins_predicted_against_realised():
    from elitetracker.model.backtest import Scorecard, reliability
    from elitetracker.model.probabilities import MatchProbabilities
    card = Scorecard()
    card.observe(MatchProbabilities(0.72, 0.18, 0.10), "home_win", "a")
    card.observe(MatchProbabilities(0.75, 0.15, 0.10), "draw", "b")
    bins = reliability(card)
    home = {round(b["lo"], 1): b for b in bins["home_win"]}
    assert home[0.7]["n"] == 2 and home[0.7]["observed"] == 0.5 and abs(home[0.7]["predicted"] - 0.735) < 1e-9
    assert sum(b["n"] for b in bins["all"]) == 6  # three outcomes per match, pooled


def test_calibration_payload_restricts_to_xg_matches_and_falls_back(monkeypatch):
    from types import SimpleNamespace
    from elitetracker import research
    from elitetracker.model import benchmark

    slices = [
        SeasonSlice("eliteserien", "Eliteserien", 2019, [_match("m19", "A", "B", 2, 0, "2019-04-01")]),
        SeasonSlice("eliteserien", "Eliteserien", 2020, [_match("m20", "A", "B", 1, 1, "2020-04-01")]),
        SeasonSlice("obosligaen", "OBOS-ligaen", 2023, [_match("m23", "C", "D", 0, 2, "2023-04-01")]),
    ]
    seeds = {t: SimpleNamespace(rating=r) for t, r in [("A", 1600.0), ("B", 1500.0), ("C", 1450.0), ("D", 1400.0)]}

    monkeypatch.setattr(research, "load_slices", lambda root=None: slices)
    monkeypatch.setattr(research, "seed_ratings", lambda root=None: seeds)
    monkeypatch.setattr(research, "market_values", lambda root=None: {})
    monkeypatch.setattr(research, "prediction_shifts", lambda root=None: {})
    monkeypatch.setattr(research, "playoff_played", lambda root=None: {})
    monkeypatch.setattr(research, "red_table", lambda root=None: {})
    monkeypatch.setattr(benchmark, "load_prices", lambda: {})
    monkeypatch.setattr(research, "track_record", lambda slices: None)

    monkeypatch.setattr(research, "shot_table", lambda root=None: {"m20": (1.4, 1.1), "m23": (0.8, 1.7)})
    payload = research.calibration_payload(score_from=2019)
    assert payload["xg_only"] is True
    assert payload["first_season"] == 2020
    assert payload["first_seasons"] == {"eliteserien": 2020, "obosligaen": 2023}
    assert payload["scores"]["all"]["n"] == 2
    assert payload["scores"]["eliteserien"]["n"] == 1
    assert payload["scores"]["obosligaen"]["n"] == 1
    assert "base_rate_log_loss" in payload["scores"]["all"]
    assert sum(b["n"] for b in payload["reliability"]["all"]) == 6
    assert abs(sum(row["observed"] for row in payload["scorelines"]) - 1.0) < 1e-4

    # The file is public: about the bookmakers only the leak-free record, never the flattered replay.
    monkeypatch.setattr(research, "BETTING_FROM", 2020)
    monkeypatch.setattr(benchmark, "load_prices", lambda: {"m20": (2.0, 3.5, 4.0)})
    priced = research.calibration_payload(score_from=2019)
    assert priced["against_elo"]["model"]["n"] == priced["against_elo"]["elo"]["n"] == 1
    text = json.dumps(priced)
    assert not [word for word in ("market", "priced", "kelly", "norsk_tipping", "bankroll") if word in text]

    # When no xG shots are available, falls back to all scored matches cleanly.
    monkeypatch.setattr(research, "shot_table", lambda root=None: {})
    fallback = research.calibration_payload(score_from=2019)
    assert fallback["xg_only"] is False
    assert fallback["first_season"] == 2019
    assert fallback["scores"]["all"]["n"] == 3


def test_the_track_record_reads_only_the_leak_free_odds_and_scores_the_match_as_played(monkeypatch, tmp_path):
    from elitetracker import research
    from elitetracker.model import benchmark
    from elitetracker.normalize import matches as normalized

    es = [_match("a", "A", "B", 2, 0, "2025-04-01"), _match("b", "A", "B", 3, 0, "2025-05-01"), _match("c", "A", "B", 1, 1, "2026-04-01")]
    obos = [_match("d", "C", "D", 0, 1, "2026-04-02")]
    slices = [SeasonSlice("eliteserien", "Eliteserien", 2025, es), SeasonSlice("obosligaen", "OBOS-ligaen", 2026, obos)]
    monkeypatch.setitem(normalized.AWARDED_ON_PITCH, "b", (3, 3))                    # awarded 3-0, drawn on the pitch
    path = tmp_path / "leak_free.json"
    monkeypatch.setattr(research, "LEAK_FREE_PATH", path)
    monkeypatch.setattr(research, "LOCKED_ODDS_PATH", tmp_path / "locked.json")
    assert research.track_record(slices) is None                                     # no test, no claim

    path.write_text(json.dumps({"version": "v9.1", "published": {"c": [0.4, 0.3, 0.3]},
                              "odds": {"a": [0.6, 0.2, 0.2], "b": [0.7, 0.2, 0.1], "c": [0.4, 0.3, 0.3], "d": [0.5, 0.3, 0.2]}}))
    (tmp_path / "locked.json").write_text(json.dumps({"c": {"h": 0.1, "d": 0.8, "a": 0.1}}))  # the committed odds come first
    monkeypatch.setattr(benchmark, "load_prices", lambda: {"a": (2.0, 4.0, 4.0), "b": (2.0, 4.0, 4.0)})
    monkeypatch.setattr(benchmark, "load_norsk_tipping", lambda: {"c": (4.0, 2.0, 4.0), "d": (4.0, 4.0, 2.0)})
    record = research.track_record(slices)
    close, tipping, second = record["tables"]
    assert (close["book"], tipping["league"], second["league"]) == ("close", "eliteserien", "obosligaen")
    assert close["all"] == {"n": 2, "model": round((0.6 * 0.2) ** 0.5, 5), "book": round((0.5 * 0.25) ** 0.5, 5)}
    assert [row["season"] for row in close["seasons"]] == [2025] and close["low"] <= close["gap"] <= close["high"]
    assert record["bets"][0]["bets"] == 2 and record["bets"][0]["roi"] == 0.0         # one won at 2.0, the draw lost
    assert [row["match_id"] for row in record["better"]] == ["a", "b"] and record["worse"][0]["home_goals"] == 3 == record["worse"][0]["away_goals"]
    assert record["published"]["n"] == 1 and record["published"]["model"] == 0.3 and record["published"]["since"] == "2026-04-01"
