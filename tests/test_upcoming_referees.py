import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from elitetracker.sources.fotmob import referee_name, update_upcoming_referees

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def match(mid, days, played=False):
    kick = (NOW + timedelta(days=days)).isoformat().replace("+00:00", "Z")
    return SimpleNamespace(match_id=mid, played=played, kickoff_utc=kick, date=kick[:10], time="18:00")


def payload(name):
    return {"content": {"matchFacts": {"infoBox": {"Referee": {"text": name}} if name else {}}}}


def test_referee_name_reads_the_info_box():
    assert referee_name(payload("Espen Eskaas")) == "Espen Eskaas"
    assert referee_name(payload(None)) is None


def test_only_the_coming_week_is_asked_and_rechecks_wait(tmp_path):
    path = tmp_path / "up.json"
    asked = []
    names = {"a": "Espen Eskaas", "b": None}
    fetch = lambda mid: (asked.append(mid), payload(names[mid]))[1]
    matches = [match("a", 2), match("b", 3), match("far", 11), match("done", -1, played=True)]
    assert update_upcoming_referees(matches, path, now=NOW, fetch=fetch, delay=0) == 2
    assert asked == ["a", "b"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["a"]["referee"] == "Espen Eskaas" and data["b"]["referee"] is None and "far" not in data
    # Six hours on: nothing is due (not named waits 12 h, named 24 h).
    asked.clear()
    assert update_upcoming_referees(matches, path, now=NOW + timedelta(hours=6), fetch=fetch, delay=0) == 0
    # Thirteen hours on: only the match not named yet is asked again.
    names["b"] = "Tore Hansen"
    assert update_upcoming_referees(matches, path, now=NOW + timedelta(hours=13), fetch=fetch, delay=0) == 1
    assert asked == ["b"]
    assert json.loads(path.read_text(encoding="utf-8"))["b"]["referee"] == "Tore Hansen"


def test_late_swaps_are_caught_near_and_after_kick_off(tmp_path):
    path = tmp_path / "up.json"
    path.write_text(json.dumps({"a": {"referee": "Espen Eskaas", "checked": "2026-12-02T00:00:00Z"}}), encoding="utf-8")
    asked = []
    name = {"now": "Espen Eskaas"}
    fetch = lambda mid: (asked.append(mid), payload(name["now"]))[1]
    soon = [match("a", 0.25)]   # six hours out: a named referee is asked again after 3 hours
    assert update_upcoming_referees(soon, path, now=NOW, fetch=fetch, delay=0) == 1
    assert update_upcoming_referees(soon, path, now=NOW + timedelta(hours=2), fetch=fetch, delay=0) == 0
    name["now"] = "Sigurd Smehus Kringstad"
    assert update_upcoming_referees(soon, path, now=NOW + timedelta(hours=3), fetch=fetch, delay=0) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["a"]["referee"] == "Sigurd Smehus Kringstad"
    # Kicked off, result not in: asked once after kick-off, then not again; the entry stays.
    asked.clear()
    after = NOW + timedelta(hours=6, minutes=15)
    assert update_upcoming_referees(soon, path, now=after, fetch=fetch, delay=0) == 1
    assert update_upcoming_referees(soon, path, now=after + timedelta(hours=1), fetch=fetch, delay=0) == 0
    assert asked == ["a"] and "a" in json.loads(path.read_text(encoding="utf-8"))
    # Six hours past kick-off it leaves the file.
    update_upcoming_referees(soon, path, now=NOW + timedelta(hours=12, minutes=1), fetch=fetch, delay=0)
    assert json.loads(path.read_text(encoding="utf-8")) == {}


def test_played_matches_leave_the_file(tmp_path):
    path = tmp_path / "up.json"
    path.write_text(json.dumps({"a": {"referee": "X", "checked": "2026-12-01T00:00:00Z"}}), encoding="utf-8")
    update_upcoming_referees([match("a", -1, played=True)], path, now=NOW, fetch=lambda mid: payload("X"), delay=0)
    assert json.loads(path.read_text(encoding="utf-8")) == {}
