"""Norsk Tipping's odds before kick-off, logged once a match is played (fotmob.update_match_odds)."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from elitetracker import research
from elitetracker.sources import fotmob

NOW = datetime(2027, 4, 4, 18, 0, tzinfo=timezone.utc)


def match(match_id, home=2, away=0, played=True, kickoff="2027-04-04T15:00:00Z"):
    return SimpleNamespace(match_id=match_id, played=played, home_goals=home, away_goals=away,
                           kickoff_utc=kickoff, date=kickoff[:10], time=None)


def answer(winner=0, key="Norsk Tipping_norway", ongoing=False, prices=("1,67", "3,95", "13,50")):
    selections = [{"team": team, "oddsDecimal": price} for team, price in zip("HDA", prices)]
    return {"persistentKey": key, "ongoing": ongoing,
            "odds": {"resolvedOddsMarket": {"selections": selections, "resolvedWinnerIndex": winner}}}


def test_settled_odds_are_read_with_a_decimal_comma():
    assert fotmob.parse_match_odds(answer(), 2, 0) == [1.67, 3.95, 13.5]
    assert fotmob.parse_match_odds(answer(winner=1), 1, 1) == [1.67, 3.95, 13.5]


@pytest.mark.parametrize("data", [
    answer(ongoing=True),                                  # may be live odds
    answer(winner=2),                                      # settled on another result than ours
    answer(winner=None),                                   # not settled
    answer(prices=("1,67", "-", "13,50")),
    {"persistentKey": "Norsk Tipping_norway", "odds": None},
])
def test_unsettled_odds_are_not_kept(data):
    assert fotmob.parse_match_odds(data, 2, 0) is None


def test_each_played_match_is_asked_about_once(tmp_path):
    path = tmp_path / "odds.json"
    path.write_text(json.dumps({"1": [2.0, 3.5, 3.5]}), encoding="utf-8")
    asked = []
    rows = [match("1"), match("2"), match("3", played=False), match("4", kickoff="2027-03-30T15:00:00Z")]

    def fetch(match_id):
        asked.append(match_id)
        return answer()

    assert fotmob.update_match_odds(rows, path, now=NOW, fetch=fetch, delay=0) == 1
    assert fotmob.update_match_odds(rows, path, now=NOW, fetch=fetch, delay=0) == 0
    assert asked == ["2"]                                  # stored, unplayed and long past are left alone
    assert json.loads(path.read_text(encoding="utf-8")) == {"1": [2.0, 3.5, 3.5], "2": [1.67, 3.95, 13.5]}


def test_an_unsettled_match_is_asked_again_and_an_error_skips_only_itself(tmp_path):
    path = tmp_path / "odds.json"
    answers = {"1": answer(ongoing=True), "3": answer()}

    def fetch(match_id):
        if match_id == "2":
            raise fotmob.FetchError("HTTP 500")
        return answers[match_id]

    rows = [match("1"), match("2"), match("3")]
    assert fotmob.update_match_odds(rows, path, now=NOW, fetch=fetch, delay=0) == 1
    answers["1"] = answer()
    assert fotmob.update_match_odds(rows, path, now=NOW, fetch=fetch, delay=0) == 1
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"1", "3"}


def test_a_match_without_odds_does_not_hold_up_the_next(tmp_path):
    path = tmp_path / "odds.json"
    fetch = {"1": {}, "2": answer()}.get
    assert fotmob.update_match_odds([match("1"), match("2")], path, now=NOW, fetch=fetch, delay=0) == 1
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"2"}


def test_another_bookmaker_ends_the_round_and_stores_nothing(tmp_path):
    path, asked = tmp_path / "odds.json", []

    def fetch(match_id):
        asked.append(match_id)
        return answer(key="Bet365_usa")

    assert fotmob.update_match_odds([match("1"), match("2")], path, now=NOW, fetch=fetch, delay=0) == 0
    assert asked == ["1"] and not path.exists()


@pytest.mark.parametrize("code", [401, 403, 429])
def test_a_refusal_is_told_apart_from_other_errors(monkeypatch, code):
    def refuse(url):
        raise fotmob.FetchError(f"{url} returned HTTP {code}")

    monkeypatch.setattr(fotmob, "_download", refuse)
    with pytest.raises(fotmob.OddsRefused):
        fotmob.fetch_match_odds("1")


def test_the_backfill_goes_newest_first_and_saves_after_every_match(tmp_path):
    path, asked = tmp_path / "odds.json", []
    path.write_text(json.dumps({"3": [2.0, 3.5, 3.5]}), encoding="utf-8")
    rows = [match(str(n), kickoff=f"2025-04-0{n}T15:00:00Z") for n in range(1, 6)]

    def fetch(match_id):
        stored = set(json.loads(path.read_text(encoding="utf-8")))
        assert stored == {"3", *asked} - {"4"}
        asked.append(match_id)
        return {} if match_id == "4" else answer()

    assert research.backfill_match_odds(rows, path, delay=0, fetch=fetch) == 3
    assert asked == ["5", "4", "2", "1"]


def test_the_backfill_stops_where_the_odds_end_or_at_a_refusal(tmp_path):
    path, asked = tmp_path / "odds.json", []
    rows = [match(str(n)) for n in range(100, 150)]

    def empty(match_id):
        asked.append(match_id)
        return {}

    assert research.backfill_match_odds(rows, path, delay=0, fetch=empty) == 0
    assert len(asked) == research.ODDS_MISSES and not path.exists()
    asked.clear()

    def refuse(match_id):
        asked.append(match_id)
        raise fotmob.OddsRefused("HTTP 403")

    assert research.backfill_match_odds(rows, path, delay=0, fetch=refuse) == 0
    assert asked == ["149"]
