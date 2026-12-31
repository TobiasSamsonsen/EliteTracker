from __future__ import annotations

import json
from datetime import date

from elitetracker.normalize.matches import Match
from elitetracker.sources.nifs import update_crowds, update_shots


def _match(mid: str, day: str, played: bool = True) -> Match:
    return Match(match_id=mid, date=day, time="18:00", home="Viking", away="Brann",
                 home_goals=2 if played else None, away_goals=1 if played else None, played=played,
                 round=1, home_id="1", away_id="2")


def _nifs(day: str, attendance):
    return {"id": 77, "timestamp": f"{day}T18:00:00+02:00", "attendance": attendance,
            "stadium": {"id": 5, "name": "SR-Bank Arena"},
            "homeTeam": {"id": 10, "name": "Viking", "externalIds": {"enetpulse": [1]}},
            "awayTeam": {"id": 11, "name": "Brann", "externalIds": {"enetpulse": [2]}}}


def test_update_crowds_asks_only_for_matches_without_attendance(tmp_path):
    path = tmp_path / "raw" / "nifs_crowds.json"
    calls: list[str] = []
    attendance = {"value": None}

    def fetch(p: str):
        calls.append(p)
        if p.startswith("tournaments/"):
            return [{"id": 900, "yearStart": 2026, "fullName": "Eliteserien 2026"},
                    {"id": 901, "yearStart": 2026, "fullName": "Eliteserien kvalifisering 2026"}]
        if p.startswith("stages/"):
            return [_nifs("2026-12-01", attendance["value"])]
        return {"stadium": {"capacity": 15900, "sittingCapacity": 15900, "attendanceRecord": 16600}}

    league = {"eliteserien": [_match("m1", "2026-12-01"), _match("m2", "2026-12-20", played=False)]}
    # Blank at first: stored, retried later.
    assert update_crowds(league, 2026, path, fetch=fetch, today=date(2026, 12, 2)) == 0
    assert calls == ["tournaments/5/stages/", "stages/900/matches/", "matches/77/"]
    attendance["value"] = 15100
    assert update_crowds(league, 2026, path, fetch=fetch, today=date(2026, 12, 3)) == 1
    assert calls[3:] == ["stages/900/matches/"]  # stage id and capacity kept
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["matches"]["m1"] == [15100, "5"]
    assert data["stadiums"]["5"]["seasons"]["2026"] == [15900, 15900, 16600]
    # Nothing outstanding: no request at all.
    assert update_crowds(league, 2026, path, fetch=fetch, today=date(2026, 12, 4)) == 0
    assert len(calls) == 4


def test_update_shots_asks_for_each_new_match_once(tmp_path):
    path = tmp_path / "raw" / "nifs_shots.json"
    calls: list[str] = []
    numbers = {"value": None}

    def fetch(p: str):
        calls.append(p)
        if p.startswith("tournaments/"):
            return [{"id": 700, "yearStart": 2026, "fullName": "OBOS-ligaen 2026"}]
        if p.startswith("stages/"):
            return [_nifs("2026-12-01", None)]
        side = {"matchStatistics": numbers["value"]}
        return {"homeTeam": side, "awayTeam": side}

    matches = [_match("m1", "2026-12-01"), _match("m2", "2026-12-20", played=False)]
    # No numbers yet: asked again, the season's id kept only once something is stored.
    assert update_shots(matches, 2026, path, fetch=fetch, today=date(2026, 12, 2)) == 0
    assert calls == ["tournaments/6/stages/", "stages/700/matches/", "matches/77/"] and not path.exists()
    numbers["value"] = {"totalShots": 12, "shotsOnGoal": 5}
    assert update_shots(matches, 2026, path, fetch=fetch, today=date(2026, 12, 3)) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["matches"] == {"m1": [[12, 5], [12, 5]]}
    before = len(calls)
    assert update_shots(matches, 2026, path, fetch=fetch, today=date(2026, 12, 4)) == 0 and len(calls) == before


def test_update_shots_gives_up_on_a_match_nifs_never_counts(tmp_path):
    path = tmp_path / "nifs_shots.json"
    fetch = lambda p: ([{"id": 700, "yearStart": 2026, "fullName": "OBOS-ligaen 2026"}] if p.startswith("tournaments/")
                       else [_nifs("2026-12-01", None)] if p.startswith("stages/") else {"homeTeam": {}, "awayTeam": {}})
    lost = Match(match_id="m9", date="2026-12-01", time="18:00", home="Moss", away="Odd", home_goals=0, away_goals=0,
                 played=True, round=1, home_id="8", away_id="9")
    assert update_shots([_match("m1", "2026-12-01"), lost], 2026, path, fetch=fetch, today=date(2026, 12, 20)) == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["empty"] == ["m1"] and data["unmatched"] == ["m9"]
