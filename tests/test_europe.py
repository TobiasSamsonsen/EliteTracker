import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from elitetracker import europe_view
from elitetracker import refresh_schedule as rs
from elitetracker.sources import europe, europe_details
from elitetracker.sources.fotmob import FetchError
from elitetracker.sources.pitchapi import PitchAPIError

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
    stored(path, europe.parse_matches([pm()], "cl", CLUBS) + el)

    def fetch(league, season):
        asked.append(season)
        if league == europe.COMPETITIONS["el"]:
            raise FetchError("down")
        return [pm(status="finished", score=(1, 1))] if league == europe.COMPETITIONS["cl"] else []

    assert europe.update_europe(path, key="k", now=NOW - timedelta(hours=1), fetch=fetch) == 0 and not asked
    assert europe.update_europe(path, key="k", now=NOW, fetch=fetch) == 1
    assert asked == ["2026/2027"]                           # the Champions League's list alone: only its match is over
    matches = europe.load_europe(path)["matches"]
    assert [(m["comp"], m["home_goals"]) for m in matches] == [("cl", 1), ("el", None)]
    before = path.read_bytes()
    assert europe.update_europe(path, key="k", now=NOW, fixture_check=True, fetch=fetch) == 0
    assert path.read_bytes() == before                       # nothing new: no commit, no deploy
    assert len(asked) == 4                                   # the twice-daily check reads all three


def test_a_result_long_overdue_waits_for_the_check_and_a_competition_that_is_over_is_left_alone(tmp_path):
    path, asked = tmp_path / "europe.json", []
    stored(path, europe.parse_matches([pm()], "cl", CLUBS))
    fetch = lambda league, season: asked.append(league) or []
    late = datetime(2027, 1, 20, 9, 0, tzinfo=timezone.utc)
    assert europe.update_europe(path, key="k", now=late, fetch=fetch) == 0 and not asked
    europe.update_europe(path, key="k", now=late, fixture_check=True, fetch=fetch)
    assert len(asked) == 3
    rows = json.loads((Path(__file__).parent / "fixtures" / "champions-league-2025.json").read_text(encoding="utf-8"))
    data = {"season": 2025, "checked": "x", "clubs": CLUBS, "matches": [], "all": {"cl": rows}, "names": {}}
    june = datetime(2026, 6, 10, 6, 5, tzinfo=timezone.utc)
    assert europe.lists_due(data, june, True) == ["el", "ecl"] and europe.lists_due(data, june, False) == []


def test_every_match_is_kept_beside_ours_and_hand_entries_live_through_a_refresh(tmp_path):
    path = tmp_path / "europe.json"
    stored(path, europe.parse_matches([pm()], "cl", CLUBS))
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(names={"t_y": ["Y", "SWE"]}, champion={"cl": "t_y"})
    path.write_text(json.dumps(data), encoding="utf-8")
    lists = {europe.COMPETITIONS["cl"]: [pm(status="finished", score=(1, 1)), pm("t_y", "t_x", "live", (1, 0)), pm("t_y", "t_z", "postponed")]}
    assert europe.update_europe(path, key="k", now=NOW, fetch=lambda league, _: lists.get(league, [])) == 2
    data = europe.load_europe(path)
    assert data["all"]["cl"] == [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 1, "m"], ["2027-01-19T17:45:00Z", "t_y", "t_x", None, None, "m"]]
    assert data["names"]["t_y"] == ["t_y", "SWE"] and data["champion"] == {"cl": "t_y"}      # the country is ours, the name theirs
    assert europe.open_kickoffs(data) == [datetime(2027, 1, 19, 17, 45, tzinfo=timezone.utc)]


def test_a_new_season_waits_for_its_lists(tmp_path):
    path = tmp_path / "europe.json"
    old = europe.parse_matches([pm(status="finished", score=(1, 1))], "cl", CLUBS)
    stored(path, old)
    asked, summer = [], datetime(2027, 8, 21, 6, 5, tzinfo=timezone.utc)
    for now, check in ((datetime(2027, 7, 2, 6, 5, tzinfo=timezone.utc), True), (summer, False)):
        assert europe.update_europe(path, key="k", now=now, fixture_check=check, fetch=lambda *a: asked.append(a) or []) == 0 and not asked
    assert europe.update_europe(path, key="k", now=summer, fixture_check=True, fetch=lambda *a: []) == 0
    assert europe.load_europe(path)["season"] == 2026
    new = [pm(at="2027-09-15T19:00:00Z")]
    assert europe.update_europe(path, key="k", now=summer, fixture_check=True, fetch=lambda *a: new) == 3
    assert europe.load_europe(path)["season"] == 2027
    stored(path, old)                                        # a year without a Norwegian club turns the page all the same
    europe.update_europe(path, key="k", now=summer, fixture_check=True, fetch=lambda *a: [pm(home="t_y", at="2027-09-15T19:00:00Z")])
    assert europe.load_europe(path)["season"] == 2027 and europe.load_europe(path)["matches"] == []


def test_the_payload_has_norwegian_time_and_the_run_is_booked(tmp_path):
    path = tmp_path / "europe.json"
    assert europe_view.europe_payload(path) is None
    stored(path, europe.parse_matches([pm(at="2027-01-19T23:30:00Z")], "cl", CLUBS))
    row = europe_view.europe_payload(path)["matches"][0]
    assert (row["date"], row["time"]) == ("2027-01-20", "00:30") and "short" not in row
    stored(path, europe.parse_matches([{**pm(), "away_team": {"id": "t_x", "name": "Paris Saint-Germain"}}], "cl", CLUBS))
    assert europe_view.europe_payload(path)["matches"][0]["short"] == "PSG"
    kickoff = datetime(2027, 1, 19, 17, 45, tzinfo=timezone.utc)
    assert rs.next_run([], kickoff + timedelta(minutes=30), europe=[kickoff]) == kickoff + timedelta(minutes=115)


def bundle(shots=True):
    side = {"formation": "4-3-3", "starters": [{"player_id": "p", "name": "A B"}], "subs": []}
    rows = [{"minute": 3, "team_id": "t_g", "expected_goals": 0.4, "event_type": "Goal"}] if shots else []
    return {"match": {"referee": "R", "stadium": "S"}, "shots": {"periods": [{"shots": rows}]}, "lineups": {"home": side, "away": side}, "events": {"events": []}}


def test_a_played_match_is_read_once_and_an_unfinished_one_again(tmp_path):
    rows = [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 0, "m1"], ["2027-01-19T20:00:00Z", "t_y", "t_x", 0, 0, "m2"], ["2027-01-27T20:00:00Z", "t_y", "t_g", None, None, "m3"]]
    data, asked = {"all": {"cl": rows}}, []

    def fetch(pitch_id, shots=("m1",)):
        asked.append(pitch_id)
        return bundle(pitch_id in shots)

    assert europe_details.update_details(data, tmp_path, key=None, now=NOW) == 0
    assert europe_details.update_details(data, tmp_path, key="k", now=NOW, fetch=fetch) == 1
    assert asked == ["m2", "m1"]                                # the newest first, and none that is not played
    assert europe_details.load_details(tmp_path, "m1")["extras"]["shots"][0][4] == 0.4
    assert "ninety" not in europe_details.load_details(tmp_path, "m1")
    asked.clear()
    assert europe_details.update_details(data, tmp_path, key="k", now=NOW + timedelta(days=2), fetch=fetch) == 1 and asked == ["m2"]
    asked.clear()
    assert europe_details.update_details(data, tmp_path, key="k", now=NOW, fetch=fetch) == 0 and not asked


def test_the_other_eight_requests_wait_for_the_shots(tmp_path):
    data, asked = {"all": {"cl": [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 0, "m1"]]}}, []
    ask = lambda now, shots: europe_details.update_details(data, tmp_path, key="k", now=now, has_shots=lambda _: shots,
                                                           fetch=lambda pitch_id: asked.append(pitch_id) or bundle(shots))
    assert ask(NOW, False) == 0 and not asked
    assert ask(NOW + timedelta(days=8), False) == 0 and not asked      # let go: a page that never came is not asked for for ever
    assert ask(NOW, True) == 1 and asked == ["m1"]


def test_a_refusal_stops_the_round(tmp_path):
    asked = []

    def refused(pitch_id):
        asked.append(pitch_id)
        raise PitchAPIError("no", status=429)

    rows = [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 0, f"m{n}"] for n in range(3)]
    assert europe_details.update_details({"all": {"cl": rows}}, tmp_path, key="k", now=NOW, fetch=refused) == 0 and len(asked) == 1


def test_three_failures_in_a_row_end_the_round(tmp_path):
    asked = []

    def down(pitch_id):
        asked.append(pitch_id)
        raise PitchAPIError("unreachable")

    rows = [["2027-01-19T17:45:00Z", "t_g", "t_x", 1, 0, f"m{n}"] for n in range(18)]
    assert europe_details.update_details({"all": {"cl": rows}}, tmp_path, key="k", now=NOW, fetch=down) == 0 and len(asked) == 3


def test_a_crest_is_fetched_once_from_the_providers_own_host(tmp_path):
    match = pm()
    match["home_team"]["image_url"] = europe_details.CREST_HOST + "ours.webp"
    match["away_team"]["image_url"] = europe_details.CREST_HOST + "x.webp"
    other = pm("t_y", "t_z")
    other["home_team"]["image_url"] = "https://elsewhere.example/y.webp"
    other["away_team"]["image_url"] = europe_details.CREST_HOST + "z.webp"
    asked = []

    def fetch(url):
        asked.append(url.rsplit("/", 1)[-1])
        return b"RIFF0000WEBPVP8X" if "x.webp" in url else b"<html>"

    assert europe_details.update_crests([match, other], {"t_g"}, tmp_path, fetch) == 1
    assert asked == ["x.webp", "z.webp"] and [p.stem for p in tmp_path.iterdir()] == [europe_details.crest_key("t_x")]
    assert europe_details.update_crests([match], {"t_g"}, tmp_path, fetch) == 0
