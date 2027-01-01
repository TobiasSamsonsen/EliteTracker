"""UEFA's qualifying: what is asked of fotmob and when, what the ties come to, and the pages made of them."""

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

from elitetracker import europe_view
from elitetracker import refresh_schedule as rs
from elitetracker.sources import europe
from elitetracker.sources import europe_qualifying as quali
from elitetracker.sources.fotmob import FetchError

MORNING = datetime(2027, 7, 20, 6, 5, tzinfo=timezone.utc)
NAMES = {"1": "Brann", "2": "Ajax", "3": "Celtic", "4": "Viking", "5": "Paris Saint-Germain"}


def fm(home, away, utc, score=None, round_=1, reason="FT", out=None, **status):
    done = score is not None
    return {"id": f"{home}{away}{utc[8:10]}", "round": str(round_), "eliminatedTeamId": out, "home": {"id": home, "name": NAMES.get(home, home)},
            "away": {"id": away, "name": NAMES.get(away, away)},
            "status": {"utcTime": utc, "finished": done, "cancelled": False, **({"scoreStr": score, "reason": {"short": reason}} if done else {}), **status}}


def tie(home, away, first, second, round_=1, days=("07-07", "07-14"), **last):
    return [fm(home, away, f"2027-{days[0]}T17:00:00Z", first, round_), fm(away, home, f"2027-{days[1]}T17:00:00Z", second, round_, **last)]


def store(folder, pages, now=MORNING, ours=("1", "4")):
    path = folder / quali.QUALIFYING_PATH.name
    quali.update_qualifying(path, ours=ours, now=now, fixture_check=True, fetch=lambda comp, season: pages.get(comp, []), wait=lambda: None)
    return path


def test_only_settled_scores_real_clubs_and_matches_that_stand():
    rows, names = quali.parse_page([
        fm("1", "2", "2027-07-07T17:00:00Z", "2 - 1"), fm("2", "1", "2027-07-14T17:00:00Z", scoreStr="1 - 0", started=True),
        fm("3", "4", "2027-07-07T17:00:00Z", cancelled=True), fm("3", "", "2027-07-21T17:00:00Z"),
        {**fm("3", "5", "2027-07-21T17:00:00Z"), "away": {"id": "77", "name": "Winner of tie 4"}}, fm("3", "4", "2027-07-07T17:00:00Z", round_="1/2")])
    assert [r[1:5] for r in rows] == [["1", "2", 2, 1], ["2", "1", None, None]] and names == {"1": "Brann", "2": "Ajax"}


def test_who_goes_on_and_where_a_club_knocked_out_plays_next(tmp_path):
    path = store(tmp_path, {
        "cl": tie("1", "2", "1 - 0", "3 - 1") + tie("4", "3", "0 - 0", "1 - 1", reason="Pen", out="3"),
        "ecl": tie("1", "5", "2 - 0", None, round_=2, days=("07-15", "07-29"))})
    listed = quali.ties(quali.load_qualifying(path))
    first, shootout, open_ = listed
    assert (first["clubs"], first["goals"], first["winner"], first["end"]) == (["2", "1"], [3, 2], "2", None)
    assert (shootout["goals"], shootout["winner"], shootout["end"]) == ([1, 1], "4", "pen")        # level: the one not knocked out
    assert open_["winner"] is None and open_["goals"] == [0, 2]
    assert quali.standing("4", listed) == {"comp": "cl", "now": "draw", "stage": "q2"}
    assert quali.standing("3", listed) == {"comp": "el", "now": "down", "stage": None, "from": "cl"}
    assert quali.standing("1", listed) == {"comp": "ecl", "now": "tie", "stage": "q2"}
    assert quali.standing("9", listed) is None


def test_one_leg_listed_settles_nothing(tmp_path):
    path = store(tmp_path, {"ecl": tie("1", "2", "4 - 0", None)[:1]})
    assert quali.ties(quali.load_qualifying(path))[0]["winner"] is None


def test_fotmob_is_asked_in_the_summer_alone_and_only_when_something_is_due(tmp_path):
    path, asked, waits = tmp_path / "q.json", [], []
    pages = {"cl": tie("4", "3", None, None, days=("07-20", "07-27")), "ecl": tie("2", "5", None, None, days=("07-20", "07-27"))}

    def ask(now, check=False):
        asked.clear()
        quali.update_qualifying(path, ours=["1", "4"], now=now, fixture_check=check, wait=lambda: waits.append(1),
                                fetch=lambda comp, season: asked.append((comp, season)) or pages.get(comp, []))
        return [comp for comp, _ in asked]

    assert ask(datetime(2027, 6, 20, 6, 5, tzinfo=timezone.utc), True) == [] == ask(datetime(2027, 9, 16, 6, 5, tzinfo=timezone.utc), True)
    assert ask(MORNING) == [] and not path.exists()                              # a new season waits for the check
    assert ask(MORNING, True) == ["cl", "el", "ecl"] and asked[0][1] == "2027/2028" and len(waits) == 2
    before = path.read_bytes()
    assert ask(MORNING + timedelta(hours=12), True) and path.read_bytes() == before      # nothing new: no commit, no deploy
    kickoff = datetime(2027, 7, 20, 17, 0, tzinfo=timezone.utc)
    minutes = [m for m in range(0, 800, 5) if ask(kickoff + timedelta(minutes=m)) == ["cl"]]      # ours alone is asked about
    assert minutes[:6] == [115, 120, 135, 140, 165, 170] and len(minutes) == 2 * len(quali.PROBES)
    assert quali.open_kickoffs(quali.load_qualifying(path))[0] == kickoff
    assert rs.next_run([], kickoff + timedelta(minutes=70), europe=[kickoff]) == kickoff + timedelta(minutes=115)


def test_nothing_is_asked_once_every_tie_is_settled(tmp_path):
    over = {comp: tie("2", "3", "1 - 0", "0 - 0", round_="final", days=("08-19", "08-26")) for comp in quali.LEAGUES}
    path = store(tmp_path, over, now=datetime(2027, 8, 27, 6, 5, tzinfo=timezone.utc))
    assert quali.finished(quali.load_qualifying(path))
    quali.update_qualifying(path, now=datetime(2027, 8, 28, 6, 5, tzinfo=timezone.utc), fixture_check=True, fetch=lambda *a: pytest.fail("asked"))


def test_a_failed_page_keeps_what_is_stored_and_a_refusal_ends_the_round(tmp_path):
    path, asked = store(tmp_path, {"cl": tie("4", "3", None, None), "ecl": tie("1", "2", None, None)}), []

    def down(code):
        def fetch(comp, season):
            asked.append(comp)
            raise FetchError(f"x returned HTTP {code}")
        return fetch

    before = path.read_bytes()
    assert quali.update_qualifying(path, now=MORNING, fixture_check=True, fetch=down(500), wait=lambda: None) == 0 and len(asked) == 3
    asked.clear()
    assert quali.update_qualifying(path, now=MORNING, fixture_check=True, fetch=down(429), wait=lambda: None) == 0 and asked == ["cl"]
    assert path.read_bytes() == before


def test_the_summer_has_the_qualifying_alone_and_last_seasons_table_is_gone(tmp_path):
    (tmp_path / "europe.json").write_text(json.dumps({"season": 2026, "checked": "x", "clubs": {"t_v": "4"}, "names": {"t_v": ["Viking", None], "t_x": ["X", None]},
        "matches": [{"comp": "cl", "utc": "2027-01-20T20:00:00Z", "home": "Viking", "away": "X", "home_id": "4", "away_id": None, "home_goals": 1, "away_goals": 0}],
        "all": {"cl": [["2027-01-20T20:00:00Z", "t_v", "t_x", 1, 0, "m"]]}}), encoding="utf-8")
    store(tmp_path, {"cl": tie("4", "3", "2 - 0", None), "ecl": tie("1", "5", "0 - 1", "1 - 0", reason="Pen", out="1")})
    page = europe_view.competition_payload("cl", tmp_path)
    assert (page["season"], page["table"], page["matches"], page["done"]) == (2027, [], [], False)
    assert [(road["id"], road["now"], road["stage"]) for road in page["road"]] == [("4", "tie", "q1")]
    assert europe_view.competition_payload("el", tmp_path) is None
    everything = europe_view.europe_payload(tmp_path / "europe.json")
    assert everything["season"] == 2027 and [m["comp"] for m in everything["matches"]] == ["eclq", "clq", "clq", "eclq"]
    assert [(c["name"], c["now"]) for c in everything["clubs"]] == [("Viking", "tie"), ("Brann", "out")] and "place" not in everything["clubs"][0]
    assert everything["matches"][0]["short"] == "PSG" and everything["matches"][0]["home_id"] == "1"
    assert europe_view.with_places(everything, [page])["clubs"] == everything["clubs"]

    matches = europe_view.match_payloads(europe_view.competition_payload("ecl", tmp_path), tmp_path)
    second = next(m for m in matches.values() if m["leg"]["n"] == 2)
    assert second["end"] == "pen" and second["won"] == "home" and second["home"]["name"] == "Paris Saint-Germain"
    assert second["leg"]["score"] == [0, 1] and not second["leg"]["home"] and second["away"]["form"][0]["score"] == [0, 1]
    assert {m["id"] for m in everything["matches"] if m["comp"] == "eclq"} == set(matches)

    # The odds are each match's own, by fotmob's id, on the page and in the match's file.
    assert not any("p" in m for m in matches.values())
    leg = next(row for row in quali.load_qualifying(tmp_path / "europe_qualifying.json")["matches"]["ecl"])
    (tmp_path / "europe_strength.json").write_text(json.dumps({"model": {}, "clubs": {}, "qualifying": {str(leg[5]): [1.4, 1.1, 0.5, 0.2, 0.3]}}), encoding="utf-8")
    page = europe_view.competition_payload("ecl", tmp_path)
    priced = [one for tie_ in page["qualifying"]["ties"] for one in tie_["legs"] if "p" in one]
    assert [(one["p"], one["goals"]) for one in priced] == [([0.5, 0.2, 0.3], [1.4, 1.1])]
    assert europe_view.match_payloads(page, tmp_path)[priced[0]["id"]]["p"] == [0.5, 0.2, 0.3]


def test_a_page_that_has_lost_its_results_is_refused(tmp_path):
    path = store(tmp_path, {"cl": tie("4", "3", "1 - 0", "0 - 0") + tie("1", "2", "1 - 0", None)})
    before = path.read_bytes()
    store(tmp_path, {"cl": tie("4", "3", None, None)}, now=MORNING + timedelta(hours=12))
    assert path.read_bytes() == before


def test_missing_crests_come_a_few_at_a_time_and_a_refusal_ends_the_round(tmp_path):
    data = quali.load_qualifying(store(tmp_path, {"cl": tie("4", "3", None, None), "ecl": tie("2", "5", None, None)}))
    picture = io.BytesIO()
    Image.new("RGBA", (200, 200), "red").save(picture, "PNG")
    asked, waits = [], []
    get = lambda **k: quali.fetch_crests(data, tmp_path / "crests", fetch=lambda club: asked.append(club) or picture.getvalue(), wait=lambda: waits.append(1), **k)
    assert get(limit=2) == 2 and len(waits) == 1
    assert get() == 1 and "4" not in asked and len(set(asked)) == 3 and get() == 0       # ours has the site's own

    def refused(club):
        asked.append(club)
        raise FetchError("x returned HTTP 403")

    asked.clear()
    assert quali.fetch_crests(data, tmp_path / "none", fetch=refused, wait=lambda: None) == 0 and len(asked) == 1


def test_a_match_between_two_norwegian_clubs_stands_once(tmp_path):
    path = store(tmp_path, {"ecl": tie("1", "4", "2 - 1", None)})
    rows = europe_view.europe_payload(path.with_name("europe.json"))["matches"]
    assert [(m["home_id"], m["away_id"], m["home_goals"]) for m in rows] == [("1", "4", 2), ("4", "1", None)]


def test_the_seasons_file_agrees_with_the_league_phases():
    """2026/27 as read: every club that came through is in the league phase its last tie says, and nobody else is."""
    root = Path(__file__).parents[1] / "data"
    held, league = quali.load_qualifying(root / quali.QUALIFYING_PATH.name), europe.load_europe(root / "europe.json")
    if held["season"] != 2026 or league["season"] != 2026:
        pytest.skip("another season is on")
    listed = quali.ties(held)
    assert len(listed) == 214 and all(len(t["legs"]) == 2 and t["winner"] for t in listed)
    where = {name: comp for comp, rows in league["all"].items() for r in rows for name in (league["names"][r[1]][0], league["names"][r[2]][0])}
    for club, (name, _) in held["names"].items():
        now = quali.standing(club, listed)
        assert (now["comp"] if now["now"] != "out" else None) == where.get(name), name
