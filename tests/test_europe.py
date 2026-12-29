import json
from datetime import datetime, timedelta, timezone

from elitetracker import refresh_schedule as rs
from elitetracker.sources import europe
from elitetracker.sources.fotmob import FetchError

NOW = datetime(2027, 1, 19, 20, 0, tzinfo=timezone.utc)
CLUBS = {"t_g": "8402"}


def pm(home="t_g", away="t_x", status="scheduled", score=(None, None), at="2027-01-19T17:45:00Z"):
    return {"id": "m", "status": status, "time_utc": at, "home_team": {"id": home, "name": home},
            "away_team": {"id": away, "name": away}, "score_home": score[0], "score_away": score[1]}


def stored(path, matches, season=2026):
    path.write_text(json.dumps({"season": season, "checked": "x", "clubs": CLUBS, "matches": matches}), encoding="utf-8")


def test_only_our_clubs_and_a_live_score_is_no_result():
    rows = europe.parse_matches([pm(status="live", score=(1, 0)), pm(home="t_y"), pm(status="postponed"),
                                 pm("t_x", "t_g", "finished", (2, 1))], "cl", CLUBS)
    assert [(r["home_id"], r["away_id"], r["home_goals"], r["away_goals"]) for r in rows] == [
        ("8402", None, None, None), (None, "8402", 2, 1)]


def test_a_result_is_asked_for_when_due_and_a_failure_keeps_what_is_stored(tmp_path):
    path, asked = tmp_path / "europe.json", []
    el = europe.parse_matches([pm("t_x", "t_g", at="2027-01-28T20:00:00Z")], "el", CLUBS)
    clq = europe.parse_matches([pm(status="finished", score=(3, 2), at="2026-08-11T16:00:00Z")], "clq", CLUBS)
    stored(path, clq + europe.parse_matches([pm()], "cl", CLUBS) + el)

    def fetch(league, season):
        asked.append(season)
        if league == europe.COMPETITIONS["el"]:
            raise FetchError("down")
        return [pm(status="finished", score=(1, 1))] if league == europe.COMPETITIONS["cl"] else []

    assert europe.update_europe(path, key="k", now=NOW - timedelta(hours=1), fetch=fetch) == 0 and not asked
    assert europe.update_europe(path, key="k", now=NOW, fetch=fetch) == 1
    assert asked == ["2026/2027"] * 3
    matches = europe.load_europe(path)["matches"]
    assert [(m["comp"], m["home_goals"]) for m in matches] == [("clq", 3), ("cl", 1), ("el", None)]
    before = path.read_bytes()
    assert europe.update_europe(path, key="k", now=NOW, fixture_check=True, fetch=fetch) == 0
    assert path.read_bytes() == before                       # nothing new: no commit, no deploy


def test_every_match_is_kept_beside_ours_and_hand_entries_live_through_a_refresh(tmp_path):
    path = tmp_path / "europe.json"
    stored(path, europe.parse_matches([pm()], "cl", CLUBS))
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(names={"t_y": ["Y", "SWE"]}, champion={"cl": "t_y"})
    path.write_text(json.dumps(data), encoding="utf-8")
    lists = {europe.COMPETITIONS["cl"]: [pm(status="finished", score=(1, 1)), pm("t_y", "t_x", "live", (1, 0)), pm("t_y", "t_z", "postponed")]}
    assert europe.update_europe(path, key="k", now=NOW, fetch=lambda league, _: lists.get(league, [])) == 2
    data = europe.load_europe(path)
    assert data["all"]["cl"] == [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 1], ["2027-01-19T17:45:00Z", "t_y", "t_x", None, None]]
    assert data["names"]["t_y"] == ["t_y", "SWE"] and data["champion"] == {"cl": "t_y"}      # the country is ours, the name theirs
    assert europe.open_kickoffs(data) == [datetime(2027, 1, 19, 17, 45, tzinfo=timezone.utc)]


def test_a_new_season_waits_for_its_lists(tmp_path):
    path = tmp_path / "europe.json"
    old = europe.parse_matches([pm(status="finished", score=(1, 1))], "cl", CLUBS)
    stored(path, old)
    summer = datetime(2027, 7, 2, 6, 5, tzinfo=timezone.utc)
    assert europe.update_europe(path, key="k", now=summer, fixture_check=True, fetch=lambda *a: []) == 0
    assert europe.load_europe(path)["season"] == 2026
    new = [pm(at="2027-09-15T19:00:00Z")]
    assert europe.update_europe(path, key="k", now=summer, fixture_check=True, fetch=lambda *a: new) == 3
    assert europe.load_europe(path)["season"] == 2027


def test_the_payload_has_norwegian_time_and_the_run_is_booked(tmp_path):
    path = tmp_path / "europe.json"
    assert europe.europe_payload(path) is None
    stored(path, europe.parse_matches([pm(at="2027-01-19T23:30:00Z")], "cl", CLUBS))
    row = europe.europe_payload(path)["matches"][0]
    assert (row["date"], row["time"]) == ("2027-01-20", "00:30")
    kickoff = datetime(2027, 1, 19, 17, 45, tzinfo=timezone.utc)
    assert rs.next_run([], kickoff + timedelta(minutes=30), europe=[kickoff]) == kickoff + timedelta(minutes=115)
