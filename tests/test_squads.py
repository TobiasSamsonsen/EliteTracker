import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from elitetracker.sources.fotmob import FetchError, parse_team_squad, update_squads

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def props(members_by_group):
    groups = [{"title": "coach", "members": [{"name": "Coach"}]}]
    groups += [{"title": title, "members": members} for title, members in members_by_group.items()]
    return {"fallback": {"team-8478": {"overview": {"squad": groups}}}}


def test_parse_team_squad_keeps_lines_shirts_and_injuries_and_drops_the_coach():
    rows = parse_team_squad(props({
        "keepers": [{"name": "Arild Østbø", "shirtNumber": 1, "injury": None, "positionIds": "11",
                     "transferValue": 197157, "age": 35}],
        "defenders": [{"name": "Martin Roseth", "shirtNumber": "4", "injured": True,
                       "injury": {"id": "14", "expectedReturn": "Mid December 2026"}, "positionIds": "36"}],
        "attackers": [{"name": "No Number", "injured": True, "injury": {}}],
    }))
    assert rows == [
        ["Arild Østbø", 1, "gk", None, "11", 197157, 35],
        ["Martin Roseth", 4, "def", "Mid December 2026", "36", None, None],
        ["No Number", None, "fwd", "", None, None, None],
    ]
    assert parse_team_squad({"fallback": {}}) is None


def match(home_id, home, away_id, away):
    return SimpleNamespace(home_id=home_id, home=home, away_id=away_id, away=away)


def test_update_squads_asks_once_a_day_keeps_the_last_squad_and_stops_on_a_block(tmp_path):
    path = tmp_path / "squads.json"
    asked = []

    def fetch(tid, name):
        asked.append(tid)
        if tid == "3":
            raise FetchError("https://x returned HTTP 500")
        return [[f"{name} player", 9, "fwd", None]]

    matches = [match("1", "A", "2", "B"), match("3", "C", "1", "A")]
    assert update_squads(matches, path, now=NOW, fetch=fetch, delay=(0, 0)) == 2
    data = json.loads(path.read_text(encoding="utf-8"))["teams"]
    assert sorted(data) == ["1", "2"]
    assert data["1"]["players"] == [["A player", 9, "fwd", None]]

    asked.clear()
    assert update_squads(matches, path, now=NOW + timedelta(hours=6), fetch=fetch, delay=(0, 0)) == 0
    assert asked == ["3"]

    def blocked(tid, name):
        asked.append(tid)
        raise FetchError("https://x returned HTTP 429")

    asked.clear()
    assert update_squads(matches, path, now=NOW + timedelta(days=1), fetch=blocked, delay=(0, 0)) == 0
    assert asked == ["1"]
    assert json.loads(path.read_text(encoding="utf-8"))["teams"]["2"]["players"] == [["B player", 9, "fwd", None]]

    # A club out of the season leaves the file.
    update_squads([match("1", "A", "3", "C")], path, now=NOW + timedelta(days=2), fetch=fetch, delay=(0, 0))
    assert sorted(json.loads(path.read_text(encoding="utf-8"))["teams"]) == ["1"]
