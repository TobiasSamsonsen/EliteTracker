"""One rating for every club in Europe (v10.0): the filters, the results and their refresh, and the Norwegian clubs' matches in the
replays. `tests/test_rerate.py` holds the what-if page's port of the last."""

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from elitetracker import europe_view, pipeline, refresh
from elitetracker.model import europe_odds, europe_rating as rating
from elitetracker.model.attack_defence import ADConfig, AttackDefence
from elitetracker.model.career import SeasonRecord, SeasonSlice, TeamCareer, build_careers, replay, spared
from elitetracker.model.initial_ratings import TeamRating
from elitetracker.normalize.matches import Match, dump
from elitetracker.sources import europe_results as live
from elitetracker.sources.europe_details import match_key
from elitetracker.sources.fotmob import FetchError

NOW = datetime(2026, 9, 18, 12, 0, tzinfo=timezone.utc)
R = rating.Result


def league(country, clubs, season, start="{}-08-01", strong=None):
    """A double round, one match a day: the strong club wins 3-0, the others draw 1-1."""
    day, out = datetime.fromisoformat(start.format(season)), []
    for home in clubs:
        for away in clubs:
            if home != away:
                score = (3, 0) if home == strong else (0, 3) if away == strong else (1, 1)
                out.append(R(day.date().isoformat(), home, away, *score, season, country))
                day += timedelta(days=1)
    return out


@pytest.fixture()
def world():
    """Two leagues of four, A's a class better by its clubs' matches in Europe."""
    results = league("AAA", ["1", "2", "3", "4"], 2024, strong="1") + league("BBB", ["5", "6", "7", "8"], 2024, strong="5")
    results += [R(f"2025-0{3 + i // 28}-{1 + i % 28:02d}", a, b, 3, 0, 2024, None, "cl") for i, (a, b) in enumerate([(a, b) for a in "1234" for b in "5678"])]
    country = {c: "AAA" if c in "1234" else "BBB" for c in "12345678"}
    return sorted(results, key=lambda r: (r.day, r.home)), country, {"AAA": 10.0, "BBB": 10.0}


def test_the_leagues_meet_through_europe(world):
    results, country, coefficients = world
    forms = rating.league_forms(results)
    assert forms["1"][1][-1] > 0 > forms["2"][1][-1]                       # each against its own league's mean
    found = rating.europe(results, country, forms, coefficients)
    assert found.levels["AAA"] > found.levels["BBB"]
    s = rating.strengths(results, country, forms, found)
    assert s["1"] > s["2"] > s["6"] and s["1"] > s["5"]
    assert rating.points(0.0) == 1500 and rating.points(s["1"]) - rating.points(s["5"]) == pytest.approx(rating.POINTS_PER_STRENGTH * (s["1"] - s["5"]))
    whole = rating.strengths(results, country, forms, rating.europe(results, country, forms, coefficients, 1.0), 1.0)
    assert whole["1"] - whole["2"] > s["1"] - s["2"]                       # all of a lead at home, as the ratings have it


def test_the_ratings_run_has_faster_levels_that_start_further_apart(world):
    """v10.2: the ratings' run alone; without `levels` the run is the odds', as before."""
    results, country, _ = world
    forms, uneven = rating.league_forms(results), {"AAA": 10.0, "BBB": 20.0}
    apart = lambda levels, rows: (lambda f: f.levels["BBB"] - f.levels["AAA"])(rating.europe(rows, country, forms, uneven, 1.0, levels=levels))
    odds, rated = (rating.Q_LEVEL, rating.LEVEL_COEFFICIENT), rating.RATED_LEVELS
    unplayed = [r if r.comp is None else R(r.day, r.home, r.away, None, None, r.season, None, r.comp) for r in results]
    assert apart(rated, unplayed) == pytest.approx(2 * apart(odds, unplayed)) and apart(odds, unplayed) > 0
    assert apart(rated, results) - apart(rated, unplayed) < apart(odds, results) - apart(odds, unplayed) < 0      # the surprise moves them more
    assert rating.europe(results, country, forms, uneven).levels == rating.europe(results, country, forms, uneven, levels=odds).levels


def test_a_gap_is_from_before_its_match(world):
    results, country, coefficients = world
    gaps = {(r.day, r.home): g for r, g in rating.europe(results, country, rating.league_forms(results), coefficients).gaps}
    upset = [R(r.day, r.home, r.away, 0, 9, r.season, r.country, r.comp) if r.comp and r.day == "2025-03-10" else r for r in results]
    again = {(r.day, r.home): g for r, g in rating.europe(upset, country, rating.league_forms(upset), coefficients).gaps}
    assert all(gaps[k] == again[k] for k in gaps if k[0] <= "2025-03-10")
    assert any(gaps[k] != again[k] for k in gaps if k[0] > "2025-03-10")


def test_a_season_just_begun_keeps_the_last_ones_clubs(world):
    results, country, coefficients = world
    results = [*results, R("2025-08-01", "1", "2", 1, 0, 2025, "AAA")]
    forms = rating.league_forms(results)
    assert set(rating.strengths(results, country, forms, rating.europe(results, country, forms, coefficients))) == set("12345678")


def test_a_second_division_stands_under_the_first(world):
    results, country, coefficients = world
    below = league("AAA2", ["a", "b", "c", "d"], 2024, strong="a")
    forms = rating.league_forms(results)
    found = rating.europe(results, country, forms, coefficients)
    second = rating.second_strengths(results, {"AAA": below}, forms, found)
    assert set(second) == set("abcd") and {n for n, _ in second.values()} == {"AAA"}
    mean = lambda values: sum(values) / len(values)
    under = rating.second_forms([r for r in results if r.country == "AAA"], below, forms)
    assert mean([forms[c][1][-1] for c in "1234"]) - mean(list(under.values())) == pytest.approx(rating.APART, abs=0.02)
    assert second["a"][1] > second["b"][1]
    # The worst of the first goes down and wins everything there, and the best of the second comes up and holds its own: the two are far apart.
    top = [r for r in results if r.country == "AAA"] + league("AAA", ["1", "2", "3", "a"], 2025)
    moved = below + league("AAA2", ["4", "b", "c", "d"], 2025, strong="4")
    forms = rating.league_forms(top)
    again = rating.second_forms(top, moved, forms)
    assert set(again) == set("4bcd") and again["4"] > again["b"]


def test_a_country_without_a_league_has_its_clubs_in_europe(world):
    results, country, coefficients = world
    results = sorted([*results, R("2025-04-02", "9", "5", 0, 2, 2024, None, "ecl")], key=lambda r: r.day)
    forms = rating.league_forms(results)
    found = rating.europe(results, country | {"9": "CCC"}, forms, coefficients)
    assert "9" in rating.strengths(results, country | {"9": "CCC"}, forms, found)


def test_the_expected_score_is_fair_both_ways():
    lam, mu, score = rating.expected(0.6)
    assert lam > rating.MU > mu and score > 0.5
    assert rating.expected(-0.6) == pytest.approx((mu, lam, 1 - score))
    assert rating.european_event("2026-08-01", "A", 0.0, (1, 1), None).beyond == pytest.approx(0.0)


# -- the replays -----------------------------------------------------------
def match(day, home, away, score, number):
    return Match(match_id=str(number), date=day, time=None, home=home, away=away, home_goals=score[0], away_goals=score[1], played=True,
                 home_id=home, away_id=away)


def event(day, club, beyond=0.4, goals=(2.0, 0.0), expected=(1.0, 1.5), xg=None, standing=None, moved=0.0):
    return rating.EuropeanEvent(day, club, beyond, goals, expected, xg, standing, moved)


SLICES = [SeasonSlice("eliteserien", "Eliteserien", 2025, [match("2025-04-01", "A", "B", (1, 0), 1), match("2025-05-01", "B", "A", (1, 1), 2)]),
          SeasonSlice("eliteserien", "Eliteserien", 2026, [match("2026-04-01", "A", "B", (2, 2), 3)])]
SEEDS = {"A": 1600.0, "B": 1500.0}


def test_a_match_in_europe_moves_its_club_before_the_next_league_match():
    def rated(europe):
        return {m.match_id: before for _, _, _, matches in replay(SLICES, SEEDS, europe=europe) for m, before in matches}

    first = event("2025-03-01", "A", standing={"": 0.1})
    without, with_one = rated([first]), rated([first, event("2025-04-10", "A", standing={"": 0.1, "A": 0.2})])
    assert with_one["1"] == without["1"]
    assert with_one["2"] == (without["2"][0], pytest.approx(without["2"][1] + 0.1 * rating.POINTS_PER_STRENGTH))
    assert rated([first, event("2025-05-01", "A", standing={"": 0.1, "A": 0.2})])["2"] == without["2"]           # the same day is not before
    assert rated([first, event("2025-04-10", "A")])["2"] == without["2"]                                          # a match alone says nothing of where it stands


def test_a_career_has_a_point_for_it_and_the_winter_comes_first():
    seeds = {t: TeamRating(t, t, r) for t, r in SEEDS.items()}
    career = build_careers(SLICES, seeds, europe=[event("2025-12-10", "A"), event("2026-02-20", "A")])["A"]
    assert [point[0] for point in career.points] == ["2025-04-01", "2025-05-01", "2025-12-10", "2026-02-19", "2026-02-20", "2026-04-01"]
    assert career.seasons[0].rating_end == career.points[2][1]               # December's counts in the season it was played
    assert career.points[3][1] == career.seasons[1].rating_start
    other = build_careers(SLICES, seeds, europe=[event("2026-02-20", "A")])["B"]
    assert [point[0] for point in other.points][-2:] == ["2026-03-31", "2026-04-01"]


def test_the_goals_model_takes_it_once_and_in_time():
    abroad = [event("2025-04-10", "A"), event("2025-12-10", "A", xg=(1.0, 0.5)), event("2026-02-20", "A")]
    ad = AttackDefence.from_slices(SLICES, ADConfig(), europe=abroad)
    plain = AttackDefence.from_slices(SLICES, ADConfig())
    first, second = SLICES[0].matches
    for model in (ad, plain):
        model.observe(first)
    assert ad.attack == plain.attack
    assert ad.copy().through("2025-04-09").attack == plain.attack
    then = ad.copy().through("2025-04-10")
    attack, defence = ad.abroad_step(abroad[0])
    assert attack == pytest.approx(rating.EUROPE_SHARE * ADConfig().k * 1.0) and defence == pytest.approx(rating.EUROPE_SHARE * ADConfig().k * 1.5)
    assert (then.attack["A"], then.defence["A"]) == (pytest.approx(plain.attack["A"] + attack), pytest.approx(plain.defence["A"] + defence))
    assert then.attack["B"] == plain.attack["B"]
    late = then.copy().replay([second]).through("2025-12-31")
    assert late.attack == ad.replay([second]).through("2025-12-31").attack   # counted before or with the next match, once
    assert late.copy().through("2026-03-01").attack["A"] != late.copy().through("2026-02-19").attack["A"]


# -- the results and their refresh -----------------------------------------
def page_row(home, away, score=None, day="2026-09-17", reason="FT", **status):
    done = score is not None
    return {"home": {"id": home, "name": f"n{home}"}, "away": {"id": away, "name": f"n{away}"}, "round": "1",
            "status": {"utcTime": f"{day}T17:00:00Z", "finished": done, **({"scoreStr": score, "reason": {"short": reason}} if done else {}), **status}}


def test_a_page_gives_its_results_and_the_next_kick_off():
    rows, names, coming = live.parse([page_row(1, 2, "2 - 1"), page_row(3, 4, "3 - 0", awarded=True), page_row(5, 6, day="2026-09-24"),
                                      page_row(7, 8, "1 - 0", cancelled=True)], False)
    assert [r[:5] for r in rows] == [["2026-09-17", "1", "2", 2, 1]]
    assert names["5"] == "n5" and coming == "2026-09-24T17:00:00Z"


def test_extra_time_counts_as_it_stood_after_ninety_minutes():
    legs = [page_row(1, 2, "2 - 1", day="2026-08-06"), page_row(2, 1, "3 - 1", day="2026-08-13", reason="AET")]
    assert [r[3:5] for r in live.parse(legs, True)[0]] == [[2, 1], [2, 1]]      # level over the two, the fourth goal after
    assert live.parse([page_row(1, 2, "1 - 1", reason="Pen")], True)[0][0][3:5] == [1, 1]
    assert live.parse([page_row(1, 2, "1 - 1", reason="Pen")], False)[0] == []   # a league has none


def test_a_page_is_packed_and_read_back():
    rows = [["2026-09-20", "3", "4", 0, 0, None, True, None], ["2026-09-17", "1", "2", 2, 1, (1.234, 0.5), False, None]]
    packed = live.pack(rows)
    assert packed == {"from": "2026-09-17", "rows": [[0, 1, 2, 2, 1, [1.23, 0.5]], [3, 3, 4, 0, 0, None, 1]]}
    first, final = live.results_of({"pages": {"cl:2026": packed}})
    assert (first.day, first.comp, first.country, first.xg, first.neutral) == ("2026-09-17", "cl", None, (1.23, 0.5), False)
    assert (final.day, final.neutral, final.xg) == ("2026-09-20", True, None)


def results_file(path, **more):
    data = {"countries": {"ENG": ["Premier League", 47, "autumn"], "SWE": ["Allsvenskan", 67, "spring"]},
            "asked": dict.fromkeys([*live.UEFA, "ENG", "SWE"], "2026-09-17T06:00Z"), "next": dict.fromkeys([*live.UEFA, "ENG", "SWE"], "2026-10-01T17:00:00Z"),
            "clubs": {}, "pages": {}} | more
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def test_only_pages_with_something_new_are_due(tmp_path):
    data = results_file(tmp_path / "r.json")
    assert live.due(data, NOW) == []
    data["next"] |= {"clq": "2026-09-17T17:00:00Z", "cl": "2026-09-17T17:00:00Z", "ENG": "2026-09-17T17:00:00Z", "SWE": None}
    assert live.due(data, NOW) == ["clq"]                                    # the league was asked yesterday, and the league phase is not asked for
    data["asked"]["ENG"] = "2026-09-15T06:00Z"
    assert live.due(data, NOW) == ["clq", "ENG"]
    data["asked"]["clq"] = "2026-09-18T06:00Z"                               # asked after the match, still no result: not again at once
    assert live.due(data, NOW) == ["ENG"]
    data["asked"]["SWE"] = "2026-09-10T06:00Z"                               # a finished season: once a week
    assert live.due(data, NOW) == ["SWE", "ENG"]
    data["asked"]["ENG"] = "2026-09-17T12:00Z"                               # a day old: soon enough for PitchAPI's list, not for fotmob's page
    assert live.due(data | {"pitchapi": {"leagues": {"ENG": "l_e"}}}, NOW) == ["SWE", "ENG"]
    assert live.due(data | {"pitchapi": {"leagues": {"ENG": "l_e"}}}, NOW, pitch=False) == ["SWE"]


def test_a_refresh_keeps_what_it_holds(tmp_path):
    path = tmp_path / "r.json"
    data = results_file(path, pages={"clq:2026": live.pack([["2026-09-10", "1", "2", 1, 0, (2.0, 0.4), False, [31, 12]]])}, clubs={"1": ["n1", "NOR"]})
    data["next"] |= dict.fromkeys(["clq", "elq", "ENG"], "2026-09-17T17:00:00Z")
    data["asked"]["ENG"] = "2026-09-01T06:00Z"
    path.write_text(json.dumps(data), encoding="utf-8")
    asked = []

    def get(league, season):
        asked.append((league, season))
        if league == live.UEFA["elq"]:
            raise FetchError("https://x: HTTP 403")
        return [page_row(1, 2, "1 - 0", day="2026-09-10"), page_row(2, 3, "0 - 0")]

    assert live.update_results(path, now=NOW, get=get) == 1
    assert asked == [(live.UEFA["clq"], "2026/2027"), (live.UEFA["elq"], "2026/2027")]       # refused: nothing more is asked for
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["pages"]["clq:2026"]["rows"][0][5:] == [[2.0, 0.4], 0, [31, 12]]             # its xG and touches stay
    assert held["clubs"]["1"] == ["n1", "NOR"] and held["clubs"]["3"] == ["n3", None]
    data = held | {"asked": held["asked"] | {"clq": "2026-09-01T06:00Z"}, "next": held["next"] | {"clq": "2026-09-17T17:00:00Z"}}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert live.update_results(path, now=NOW, only=("clq",), get=lambda *_: []) == 0
    assert len(json.loads(path.read_text(encoding="utf-8"))["pages"]["clq:2026"]["rows"]) == 2       # an empty page takes nothing away


# -- PitchAPI --------------------------------------------------------------
def list_row(match, home, away, score=None, day="2026-09-17", status="finished"):
    return {"id": match, "time_utc": f"{day}T17:00:00Z", "home_team": {"id": f"t{home}", "name": f"N{home}"}, "away_team": {"id": f"t{away}", "name": f"N{away}"},
            "status": status if score or status != "finished" else "not_started", "score_home": score and score[0], "score_away": score and score[1]}


def match_pages(match, home, xg, touches):
    """A match's two addresses: each side's shots, the away side's first, and its touches."""
    shots = [{"team_id": "other", "expected_goals": xg[1]}, {"team_id": f"t{home}", "expected_goals": xg[0] - 0.1}, {"team_id": f"t{home}", "expected_goals": 0.1}]
    return {f"/v1/matches/{match}/shots": {"periods": [{"period": "FirstHalf", "shots": shots[:2]}, {"period": "SecondHalf", "shots": shots[2:]}]},
            f"/v1/matches/{match}/stats": {"periods": [{"period": "All", "groups": [{"items": [{"key": "touches_opp_box", "home": touches[0], "away": touches[1]}]}]}]}}


def england(path, **more):
    """England due, its clubs 1 to 3 known at PitchAPI, and a match held that PitchAPI lacks."""
    return results_file(path, asked=dict.fromkeys([*live.UEFA, "SWE"], "2026-09-17T06:00Z") | {"ENG": "2026-09-17T12:00Z"},
                        next={"ENG": "2026-09-17T17:00:00Z"} | dict.fromkeys([*live.UEFA, "SWE"], "2026-10-01T17:00:00Z"),
                        pitchapi={"leagues": {"ENG": "l_e"}, "clubs": {"t1": "1", "t2": "2", "t3": "3"}},
                        pages={"ENG:2026": live.pack([["2026-09-01", "3", "1", 2, 2, [1.1, 0.9], False, [20, 21]]])}, **more)


LIST = "/v1/leagues/l_e/matches?season=2026/2027&status=all"
no_page = lambda *_: pytest.fail("fotmob asked")


def test_a_leagues_results_xg_and_touches_come_from_pitchapi(tmp_path):
    path = tmp_path / "r.json"
    england(path)
    there = {LIST: {"matches": [list_row("m1", 1, 2, (1, 0)), list_row("m2", 2, 3, (0, 3), status="awarded"), list_row("m3", 2, 3, (1, 1), status="canceled"),
                                list_row("m4", 3, 2, day="2026-09-26"), {**list_row("m5", 1, 3), "time_utc": None}]}, **match_pages("m1", 1, (1.8, 0.3), (33, 9))}
    asked = []
    assert live.update_results(path, now=NOW, ask=lambda a: asked.append(a) or there[a], get=no_page) == 2         # a result and its xG
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["pages"]["ENG:2026"] == {"from": "2026-09-01", "rows": [[0, 3, 1, 2, 2, [1.1, 0.9], 0, [20, 21]], [16, 1, 2, 1, 0, [1.8, 0.3], 0, [33, 9]]]}
    assert asked == [LIST, "/v1/matches/m1/shots", "/v1/matches/m1/stats"]
    assert held["waiting"] == {} and held["next"]["ENG"] == "2026-09-26T17:00:00Z" and held["asked"]["ENG"] == "2026-09-18T12:00Z"


def test_a_match_waits_for_its_shots_a_week(tmp_path):
    path = tmp_path / "r.json"
    england(path)
    there = {LIST: {"matches": [list_row("m1", 1, 2, (1, 0))]}}
    assert live.update_results(path, now=NOW, ask=there.get, get=no_page) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["waiting"] == {"m1": ["ENG:2026", "2026-09-17", "1", "t1"]}
    later = NOW + timedelta(hours=6)                                          # the list is not due, the match is asked about
    asked = []
    there |= match_pages("m1", 1, (1.8, 0.3), (33, 9))
    assert live.update_results(path, now=later, ask=lambda a: asked.append(a) or there.get(a), get=no_page) == 1 and LIST not in asked
    assert json.loads(path.read_text(encoding="utf-8"))["pages"]["ENG:2026"]["rows"][1][5:] == [[1.8, 0.3], 0, [33, 9]]
    england(path)
    there.pop("/v1/matches/m1/stats")                                         # shots and no touches yet: its xG at once, and it waits on
    assert live.update_results(path, now=NOW, ask=there.get, get=no_page) == 2 and live.update_results(path, now=later, ask=there.get, get=no_page) == 0
    assert "m1" in json.loads(path.read_text(encoding="utf-8"))["waiting"]
    data = england(path) | {"waiting": {"m1": ["ENG:2026", "2026-09-01", "3", "t3"]}, "next": dict.fromkeys([*live.UEFA, "ENG", "SWE"], "2026-10-01T17:00:00Z")}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert live.update_results(path, now=NOW, ask=lambda _: None, get=no_page) == 0
    assert json.loads(path.read_text(encoding="utf-8"))["waiting"] == {}      # 17 days old: given up


def test_a_club_new_to_a_league_is_told_by_its_matches():
    raw = [list_row("m1", 1, 8, (1, 0)), list_row("m2", 8, 9, day="2026-09-26"), list_row("m3", 2, 7, day="2026-09-27")]
    page = [page_row(1, 80, "1 - 0"), page_row(80, 90, day="2026-09-26"), page_row(2, 70, day="2026-09-28")]
    assert live.told(raw, page, {"t1": "1", "t2": "2"}) == {"t8": ["80", "n80"], "t9": ["90", "n90"]}          # 9 by 8, and 7's kick-off is another


def test_fotmob_gives_the_results_when_pitchapi_has_not_answered_for_three_days(tmp_path):
    path = tmp_path / "r.json"
    data = england(path)
    pages = []
    get = lambda league, season: pages.append(league) or [page_row(1, 2, "1 - 0"), page_row(3, 1, "2 - 2", day="2026-09-01")]

    def down(address):
        raise FetchError(f"{address}: HTTP 500")
    assert live.update_results(path, now=NOW, ask=down, get=get) == 0 and pages == []                          # asked yesterday: PitchAPI again next run
    data["asked"]["ENG"] = "2026-09-15T06:00Z"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert live.update_results(path, now=NOW, ask=down, get=get) == 1 and pages == ["47"]
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["pages"]["ENG:2026"]["rows"] == [[0, 3, 1, 2, 2, [1.1, 0.9], 0, [20, 21]], [16, 1, 2, 1, 0]]
    # It answers again: the match gets its xG although its result is held.
    held["asked"]["ENG"], held["next"]["ENG"] = "2026-09-17T06:00Z", "2026-09-17T17:00:00Z"
    path.write_text(json.dumps(held), encoding="utf-8")
    there = {LIST: {"matches": [list_row("m1", 1, 2, (1, 0))]}, **match_pages("m1", 1, (1.8, 0.3), (33, 9))}
    assert live.update_results(path, now=NOW, ask=there.get, get=no_page) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["pages"]["ENG:2026"]["rows"][1] == [16, 1, 2, 1, 0, [1.8, 0.3], 0, [33, 9]]


def test_pitchapi_is_left_alone_after_a_refusal_and_after_three_failures():
    page = live.pack([["2026-09-17", str(i), "99", 1, 0, None, False, None] for i in range(1, 9)])
    for code, tries in ((429, 1), (500, live.FAILURES)):
        data = {"pages": {"ENG:2026": page}, "waiting": {f"m{i}": ["ENG:2026", "2026-09-17", str(i), f"t{i}"] for i in range(1, 9)}}
        asked = []

        def ask(address):
            asked.append(address)
            raise FetchError(f"{address}: HTTP {code}")
        assert live.fill(data, ask, NOW) == 0 and len(asked) == tries and len(data["waiting"]) == 8            # all asked about again


def test_the_touches_stand_for_half_of_the_xg_once_the_league_has_shown_what_one_is_worth():
    rows = [R(f"2026-0{1 + i // 28}-{1 + i % 28:02d}", "1", "2", 1, 1, 2026, "AAA", None, (1.0, 1.0), False, (20, 20)) for i in range(rating.TOUCHES_KNOWN)]
    rows += [R("2026-03-01", "1", "2", 1, 1, 2026, "AAA", None, (1.0, 1.0), False, (40, 10)), R("2026-03-02", "1", "2", 1, 1, 2026, "AAA", None, (1.0, 1.0))]
    play = rating.seen_play(rows)
    assert play[:-2] == [(1.0, 1.0)] * rating.TOUCHES_KNOWN                                            # not known yet what a touch is worth
    assert play[-2] == pytest.approx((1.5, 0.75)) and play[-1] == (1.0, 1.0)                           # 0.05 xG each, and a match without them
    even = [*rows[:-2], R("2026-03-01", "1", "2", 1, 1, 2026, "AAA", None, (1.0, 1.0))]
    assert rating.league_forms(rows[:-1])["1"][1][-1] > rating.league_forms(even)["1"][1][-1]


def test_a_match_to_come_is_foretold_and_teaches_nothing(world):
    results, country, coefficients = world
    forms = rating.league_forms(results)
    ahead = [*results, R("2025-06-01", "1", "5", None, None, 2024, None, "cl")]
    before, after = rating.europe(results, country, forms, coefficients), rating.europe(ahead, country, forms, coefficients)
    last = after.meetings[-1]
    assert after.levels == before.levels and after.beyond == before.beyond
    assert last.home == after.side("1", "2025-06-01") and last.doubt > 0
    assert last.gap > last.home.strength - last.away.strength > 0                  # at home


def test_uefas_matches_come_from_the_european_pages_over_ninety_minutes(tmp_path):
    results_file(tmp_path / "europe_results.json", clubs={"1": ["n1", "ENG"], "2": ["n2", "SWE"]}, pitchapi={"leagues": {}, "clubs": {"t_b": "2"}})
    held = {"season": 2026, "clubs": {}, "names": {"t_a": ["n1", "ENG"], "t_b": ["called another thing", "SWE"]}, "all": {
        "cl": [["2027-02-24T20:00:00Z", "t_a", "t_b", 3, 1, "m_x"], ["2027-02-25T20:00:00Z", "t_b", "t_a", 1, 0, "m_y"], ["2027-03-01T20:00:00Z", "t_b", "t_a", None, None, "m_z"]]}}
    (tmp_path / "europe.json").write_text(json.dumps(held), encoding="utf-8")
    (tmp_path / "europe").mkdir()
    page = tmp_path / "europe" / f"{match_key('m_x')}.json"
    shots = [[12, 0, 0, 0, 0.5], [90, 1, 0, 0, 0.25], [105, 0, 0, 0, 0.9], [120, 1, 0, 0, 0.79]]       # the last two: extra time and a shoot-out
    page.write_text(json.dumps({"extras": {"shots": shots, "stats": {"touches_opp_box": [31, 14]}}, "ninety": [1, 1]}), encoding="utf-8")
    rows = lambda: json.loads((tmp_path / "europe_results.json").read_text(encoding="utf-8"))["pages"]["cl:2026"]["rows"]
    soon = datetime(2027, 2, 26, 8, 0, tzinfo=timezone.utc)
    assert live.update_proper(tmp_path, soon) == 1 and live.update_proper(tmp_path, soon) == 0
    assert rows() == [[0, 1, 2, 1, 1, [0.5, 0.25]]]                            # after 90 minutes, without the touches of 120; the other waits for its page
    assert live.update_proper(tmp_path, soon + timedelta(days=1)) == 1 and rows()[1] == [1, 2, 1, 1, 0]
    page.write_text(json.dumps({"extras": {"shots": shots[:2], "stats": {"touches_opp_box": [31, 14]}}}), encoding="utf-8")
    assert live.update_proper(tmp_path, soon) == 0 and len(rows()) == 2         # fewer than are held: left as they are
    assert live.update_proper(tmp_path, soon + timedelta(days=1)) == 1 and rows()[0] == [0, 1, 2, 3, 1, [0.5, 0.25], 0, [31, 14]]


def test_the_page_has_our_clubs_as_this_seasons_table_has_them(monkeypatch):
    """After New Year a club's last match is last season's, and only a club that has played in Europe since has a newer point."""
    record = lambda season, league, start, end: SeasonRecord(season, league, league, 1, 0, 0, 0, start, end)
    careers = {"1": TeamCareer("1", "Glimt", [("2026-12-13", 1939.2), ("2027-01-18", 1904.4), ("2027-01-19", 1915.9)], [record(2026, "eliteserien", 1900.0, 1939.2), record(2027, "eliteserien", 1904.4, 1915.9)]),
               "2": TeamCareer("2", "Viking", [("2026-12-13", 1875.0)], [record(2026, "eliteserien", 1800.0, 1875.0), record(2027, "eliteserien", 1848.0, 1848.0)]),
               "3": TeamCareer("3", "Gone down", [("2026-12-13", 1500.0)], [record(2026, "eliteserien", 1550.0, 1500.0), record(2027, "obosligaen", 1510.0, 1510.0)])}
    monkeypatch.setattr(pipeline, "current_season", lambda root: 2027)
    assert pipeline.league_ratings(careers, "eliteserien") == {"1": ("Glimt", 1915.9), "2": ("Viking", 1848.0)}


@pytest.fixture()
def data_dir(tmp_path, world):
    """The two leagues as files, B Norway's, with one match of club 5 in Europe on 17 September 2026."""
    results, country, coefficients = world
    pages: dict[str, list] = {}
    for r in results:
        if r.country != "BBB":
            pages.setdefault(f"{r.comp or r.country}:{r.season}", []).append([r.day, r.home, r.away, r.home_goals, r.away_goals, None, False, None])
    clubs = {c: [f"n{c}", "NOR" if n == "BBB" else n] for c, n in country.items()}
    (tmp_path / "europe_history.json").write_text(json.dumps({"countries": {}, "coefficients": {"AAA": 10.0, "NOR": 10.0}, "clubs": clubs,
                                                              "pages": {k: live.pack(v) for k, v in pages.items()}}), encoding="utf-8")
    results_file(tmp_path / "europe_results.json", countries={"AAA": ["A-ligaen", 1, "autumn"]}, clubs=clubs,
                 pages={"cl:2026": live.pack([["2026-09-17", "1", "5", 2, 1, None, False, None]])})
    ours = [Match(match_id=f"m{i}", date=r.day, time=None, home=f"n{r.home}", away=f"n{r.away}", home_goals=r.home_goals, away_goals=r.away_goals,
                  played=True, home_id=r.home, away_id=r.away) for i, r in enumerate(results) if r.country == "BBB"]
    return tmp_path, [(2024, ours)]


def test_a_norwegian_clubs_match_is_added_once_and_gets_its_xg_later(data_dir):
    folder, slices = data_dir
    ratings = folder / "europe_ratings.json"
    assert live.update_ratings(folder, live.world(folder, slices, {}, {}), now=NOW) == 17            # sixteen of spring 2025, and the new one
    first = json.loads(ratings.read_text(encoding="utf-8"))
    row = first["matches"][-1]
    assert row[:5] == ["2026-09-17", "5", "cl", "1", "n1"] and row[5] < 0 and row[6:] == [1, 2]      # from the club's side, away
    assert first["countries"] == {"AAA": "A-ligaen", "NOR": "Eliteserien"}
    # PitchAPI's page of the match: club 1 at home (side 0) with 2.0 xG, ours with 0.6.
    (folder / "europe.json").write_text(json.dumps({"season": 2026, "clubs": {"t_five": "5"},
                                                    "all": {"cl": [["2026-09-17T17:00:00Z", "t_one", "t_five", 2, 1, "m_x"]]}}), encoding="utf-8")
    (folder / "europe").mkdir()
    (folder / "europe" / f"{match_key('m_x')}.json").write_text(json.dumps({"extras": {"shots": [[1, 0, 0, 0, 2.0], [5, 1, 0, 0, 0.35], [9, 1, 0, 0, 0.25]]}}), encoding="utf-8")
    assert live.ratings_due(folder, NOW)
    # An old match's result corrected: the gaps written stay.
    history = json.loads((folder / "europe_history.json").read_text(encoding="utf-8"))
    history["pages"]["AAA:2024"]["rows"][0][3:5] = [0, 9]
    (folder / "europe_history.json").write_text(json.dumps(history), encoding="utf-8")
    assert live.update_ratings(folder, live.world(folder, slices, {}, {}), now=NOW) == 0
    second = json.loads(ratings.read_text(encoding="utf-8"))
    assert second["matches"][-1] == [*row, 0.6, 2.0]
    assert second["matches"][:-1] == first["matches"][:-1] and second["clubs"] != first["clubs"]
    assert not live.ratings_due(folder, NOW)
    last = live.events(ratings)[-1]
    assert (last.team_id, last.goals, last.xg) == ("5", (1.0, 2.0), (0.6, 2.0)) and last.expected[0] < last.expected[1]


def test_the_strengths_move_with_the_results_and_a_begun_match_keeps_its_odds(data_dir):
    """Every league-phase club as it stands now; a match that has begun as it stood before its day, whatever comes later."""
    folder, slices = data_dir
    path = folder / "europe_strength.json"
    made = {"season": 2026, "model": {"goals": 0.09, "slope": 0.57, "home": 0.3, "shock": 0.3, "rho": 0.0, "draws": 0.0}, "dominance": 0.2, "value": 0.15, "turf": 0.5,
            "pace": 0.5, "line": [2.4, 12.8], "worth": {"1": [["2026-08-01", 14.0], ["2026-09-18", 20.0]]}}
    rows = [["2026-09-17T17:00:00Z", "t_one", "t_five", None, None, "m_x"], ["2026-09-30T17:00:00Z", "t_five", "t_one", None, None, "m_y"]]
    def listed():
        (folder / "europe.json").write_text(json.dumps({"season": 2026, "clubs": {"t_five": "5"}, "names": {"t_one": ["n1", "AAA"], "t_five": ["n5", "NOR"]}, "all": {"cl": rows}}), encoding="utf-8")
    world = lambda: live.world(folder, slices, {}, {})
    at = lambda day: datetime.fromisoformat(f"{day}T20:00:00+00:00")
    listed()
    results_file(folder / "europe_results.json", clubs={c: [f"n{c}", "AAA"] for c in "1234"}, pages={"cl:2026": live.pack([])})
    assert not live.strengths_due(folder, NOW) and live.update_strengths(folder, world(), now=NOW) == 0          # without the weights there are no odds
    (folder / "europe_model.json").write_text(json.dumps(made), encoding="utf-8")
    assert live.strengths_due(folder, at("2026-09-16")) and live.update_strengths(folder, world(), now=at("2026-09-16")) == 1
    eve = json.loads(path.read_text(encoding="utf-8"))
    assert eve["played"] == {} and eve["clubs"]["t_one"]["s"] > eve["clubs"]["t_five"]["s"] and eve["clubs"]["t_one"]["nat"] == "AAA"
    # It has begun: its odds are kept, without its result.
    assert live.strengths_due(folder, at("2026-09-17")) and live.update_strengths(folder, world(), now=at("2026-09-17")) == 1
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["played"]["m_x"][2:] == [eve["clubs"]["t_one"]["s"], eve["clubs"]["t_five"]["s"]] and held["played"]["m_x"][0] > held["played"]["m_x"][1]
    assert not live.strengths_due(folder, at("2026-09-17")) and live.update_strengths(folder, world(), now=at("2026-09-17")) == 0
    # The away side wins 0-5: it is stronger from then on, the odds kept stay, and the dearer squad counts from its day.
    results_file(folder / "europe_results.json", clubs={c: [f"n{c}", "AAA"] for c in "1234"}, pages={"cl:2026": live.pack([["2026-09-17", "1", "5", 0, 5, None, False, None]])})
    rows[0][3:5] = [0, 5]
    listed()
    assert live.update_strengths(folder, world(), now=at("2026-09-17")) == 1
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["played"] == held["played"] and after["asof"] == "2026-09-17"
    assert after["clubs"]["t_five"]["s"] > held["clubs"]["t_five"]["s"]
    made["worth"] = {"1": [*made["worth"]["1"][:1], ["2026-09-18", None]]}
    (folder / "europe_model.json").write_text(json.dumps(made), encoding="utf-8")
    live.update_strengths(folder, world(), now=at("2026-09-17"))
    assert json.loads(path.read_text(encoding="utf-8"))["clubs"]["t_one"]["s"] < after["clubs"]["t_one"]["s"]


def test_goals_a_match_follow_the_clubs_and_what_is_said_comes_before_the_day():
    rows = [R(f"2026-01-{1 + i:02d}", *(("1", "2") if i % 2 else ("3", "4")), *((4, 3) if i % 2 else (0, 0)), 2026, "AAA") for i in range(28)]
    rows += [R("2026-02-01", "1", "3", 2, 2, 2026, None, "cl"), R("2026-02-01", "2", "4", None, None, 2026, None, "cl")]
    said, now = europe_odds.paces(rows, {})
    more, _ = europe_odds.paces([*rows[:-2], R("2026-02-01", "1", "3", 9, 9, 2026, None, "cl"), rows[-1]], {})
    assert said == more and now("1", "cl") > now("3", "cl")                       # a match's own goals are not in what is said of it


def test_the_refresh_works_the_ratings_and_the_strengths_out(data_dir, capsys, monkeypatch):
    """The whole step as a run takes it, whose errors are only said: none is."""
    folder, slices = data_dir
    root = folder / "normalized"
    root.mkdir()
    dump(slices[0][1], root / "eliteserien_2024_matches.json")
    (folder / "xg.json").write_text(json.dumps({"matches": {}}), encoding="utf-8")
    for league_ in ("eliteserien", "obosligaen"):
        (root / f"{league_}_2014_standings.json").write_text("[]", encoding="utf-8")
    due = lambda *a: not (folder / "europe_ratings.json").exists()
    monkeypatch.setattr(live, "ratings_due", due)
    refresh.refresh_ratings(root, NOW, fotmob=False)
    said = capsys.readouterr().out
    assert "::warning::" not in said and "17 match(es) of ours added" in said and (folder / "europe_ratings.json").exists()


def test_the_qualifyings_matches_have_odds_from_the_draw_and_keep_them(data_dir):
    folder, slices = data_dir
    path = folder / "europe_strength.json"
    (folder / "europe_model.json").write_text(json.dumps({"season": 2026, "model": {"goals": 0.09, "slope": 0.57, "home": 0.3, "shock": 0.3, "rho": 0.0, "draws": -0.05, "lead": -0.1},
                                                          "dominance": 0.2, "value": 0.15, "turf": 0.5, "pace": 0.5, "line": [2.4, 12.8], "worth": {}}), encoding="utf-8")
    leaf = lambda v: [[-1], [v], [0], [0], [0]]
    (folder / "europe_trees.json").write_text(json.dumps({"season": 2026, "names": list(europe_odds.NAMES), "start": [0.0, 0.0, 0.0], "trees": [leaf(0.6), leaf(0.0), leaf(0.0)]}), encoding="utf-8")
    row = lambda utc, home, away, hg=None, ag=None, match="q1": [utc, home, away, hg, ag, match, "q1", None, None]
    def listed(*rows):
        (folder / "europe_qualifying.json").write_text(json.dumps({"season": 2027, "checked": "x", "clubs": ["5"], "names": {}, "matches": {"cl": list(rows)}}), encoding="utf-8")
    def update(now):
        due = live.strengths_due(folder, now)
        return due, live.update_strengths(folder, live.world(folder, slices, {}, {}), now=now), json.loads(path.read_text(encoding="utf-8"))["qualifying"]
    at = lambda day: datetime.fromisoformat(f"{day}T20:00:00+00:00")
    listed(row("2027-07-07T18:00:00Z", "1", "5"), row("2027-07-14T18:00:00Z", "5", "1", match="q2"))
    due, new, odds = update(at("2027-07-01"))
    assert due and new == 1 and set(odds) == {"q1", "q2"} and all(sum(v[2:]) == pytest.approx(1, abs=0.002) for v in odds.values())
    assert odds["q1"][0] > odds["q1"][1] and odds["q1"][2] > 0.5
    # The first leg is over: its odds stay, and its lead is in the second's.
    listed(row("2027-07-07T18:00:00Z", "1", "5", 3, 0), row("2027-07-14T18:00:00Z", "5", "1", match="q2"))
    data = json.loads((folder / "europe_results.json").read_text(encoding="utf-8"))
    data["pages"]["clq:2027"] = live.pack([["2027-07-07", "1", "5", 3, 0, None, False, None]])
    (folder / "europe_results.json").write_text(json.dumps(data), encoding="utf-8")
    _, new, after = update(at("2027-07-08"))
    assert new == 1 and after["q1"] == odds["q1"] and after["q2"] != odds["q2"]
    assert update(at("2027-07-08"))[:2] == (False, 0)


def test_what_the_trees_read_is_from_before_the_match():
    rows = [R("2026-07-07", "1", "2", 3, 1, 2026, None, "clq", (2.0, 0.5)), R("2026-07-10", "2", "9", 2, 2, 2026, "AAA"), R("2026-07-14", "2", "1", 5, 0, 2026, None, "clq")]
    read = europe_odds.records(rows)
    lead, second, (two, one) = read["2026-07-14", "2", "1"]
    assert (lead, second) == (-2.0, 1.0) and read["2026-07-07", "1", "2"][:2] == (0.0, 0.0)
    assert one[:5] == pytest.approx([2, 2, 1.5, 4, 2]) and one[5:] == [7.0, 1.0, 1.0]
    assert two[0] == pytest.approx(-2 * 0.8) and two[5:] == [4.0, 2.0, 1.0]
    last = rows[-1]
    assert europe_odds.records([*rows[:-1], R(last.day, "2", "1", 0, 7, 2026, None, "clq")]) == read
    assert europe_odds.records([R("2026-10-01", "1", "2", 1, 0, 2020, None, "cl"), R("2026-10-15", "2", "1", 1, 0, 2020, None, "cl")])["2026-10-15", "2", "1"][1] == 0      # a group


def test_the_trees_are_read_as_they_were_taught():
    nan = float("nan")
    row = lambda gap: [gap, *[0.0] * (len(europe_odds.NAMES) - 1)]
    split = [[0, -1, -1], [0.5, -1.0, 1.0], [1, 0, 0], [2, 0, 0], [0, 0, 0]]          # under 0.5 to the left, an unknown to the right
    leaf = [[-1], [0.0], [0], [0], [0]]
    trees = europe_odds.Trees({"names": list(europe_odds.NAMES), "start": [0.0, 0.0, 0.0], "trees": [split, leaf, leaf]})
    home = trees.odds([row(0.4), row(0.5), row(nan)])[:, 0]
    assert home == pytest.approx([math.exp(-1) / (math.exp(-1) + 2), math.e / (math.e + 2), math.e / (math.e + 2)])
    held = json.loads((Path(__file__).parents[1] / "data" / "europe_trees.json").read_text(encoding="utf-8"))
    assert europe_odds.Trees(held).odds([row(1.0), row(-1.0)])[:, 0].tolist() == sorted(europe_odds.Trees(held).odds([row(1.0), row(-1.0)])[:, 0], reverse=True)
    with pytest.raises(AssertionError):
        europe_odds.Trees(held | {"names": held["names"][::-1]})


def test_the_page_has_our_clubs_by_the_rating_the_site_shows(data_dir):
    folder, slices = data_dir
    live.update_ratings(folder, live.world(folder, slices, {}, {}), now=NOW)
    page = europe_view.ratings_payload(folder, {"5": ("Femmeren", 1711.4), "6": ("n6", 1500.0), "7": ("n7", 1490.0), "8": ("n8", 1480.0)})
    clubs = {c[0]: c for c in page["clubs"]}
    strength = {c: v[2] for c, v in json.loads((folder / "europe_ratings.json").read_text(encoding="utf-8"))["clubs"].items()}
    assert clubs["Femmeren"] == ["Femmeren", "NOR", 1711, "5", None]
    assert clubs["n1"][2] == round(1500 + rating.POINTS_PER_STRENGTH * strength["1"])
    assert [c[2] for c in page["clubs"]] == sorted((c[2] for c in page["clubs"]), reverse=True)
    assert sorted(row[:2] + row[3:4] for row in page["leagues"]) == [["AAA", "A-ligaen", 4], ["NOR", "Eliteserien", 4]]
    assert next(row for row in page["leagues"] if row[0] == "NOR")[2] == round((1711.4 + 1500 + 1490 + 1480) / 4)
    assert europe_view.ratings_payload(folder / "nothing", {"5": ("n5", 1700.0)}) is None


def test_what_a_match_in_europe_moved_its_clubs(data_dir):
    """The Norwegian clubs' standing after each day one of them played, and the season's matches with both clubs' rating and its change."""
    folder, slices = data_dir
    (folder / "europe.json").write_text(json.dumps({"season": 2026, "clubs": {"t_five": "5"}, "names": {"t_one": ["n1", "AAA"], "t_five": ["n5", "NOR"]},
                                                    "all": {"cl": [["2026-09-17T17:00:00Z", "t_one", "t_five", 2, 1, "m_x"], ["2026-09-30T17:00:00Z", "t_five", "t_one", None, None, "m_y"]]}}), encoding="utf-8")
    home = {c: (["2024-08-30"], [v], [0.05]) for c, v in {"5": 0.4, "6": 0.1, "7": -0.2, "8": -0.3}.items()}
    known = live.world(folder, slices, {}, {}, home)
    live.update_ratings(folder, known, now=NOW)
    held = json.loads((folder / "europe_ratings.json").read_text(encoding="utf-8"))
    after, moved = held["standing"]["2026-09-17"]
    assert list(held["rated"]) == [match_key("m_x")] and set(moved) == {"5"}
    one, up, five, down = held["rated"][match_key("m_x")]
    assert up * down < 0 and down == pytest.approx(rating.POINTS_PER_STRENGTH * moved["5"], abs=0.1)
    # Nobody here has played at home for two years, so each met the other as a good club of its league; the list goes by what was last seen.
    assert one == pytest.approx(rating.points(held["clubs"]["1"][2] - known.forms["1"][1][-1] + rating.E_TOP), abs=0.1)
    day = next(iter(held["standing"]))
    assert all(v == pytest.approx(held["standing"][day][0][c] - held["standing"][day][0][""], abs=1e-4) for c, v in held["standing"][day][1].items())   # the first day places the league
    last = live.events(folder / "europe_ratings.json")[-1]
    assert (last.standing, last.moved) == (after, moved["5"])

    page = {"comp": "cl", "season": 2026, "clubs": [{"name": "n1", "id": None}, {"name": "n5", "id": "5"}], "ties": {}, "table": [dict.fromkeys(("place", "played", "won", "drawn", "lost", "gf", "ga", "points"), 1)] * 2,
            "matches": [{"id": match_key("m_x"), "r": 1, "date": "2026-09-17", "time": "19:00", "score": [2, 1], "h": 0, "a": 1}], "rounds": 8}
    shown = europe_view.match_payloads(page, folder, {"clubs": [["n1", "AAA", 1800, None], ["n5", "NOR", 1700, "5"]]})[match_key("m_x")]
    assert (shown["home"]["rating"], shown["home"]["change"], shown["home"]["rank"]) == (round(one), round(up), 1)
    assert (shown["away"]["rating"], shown["away"]["change"], shown["away"]["rank"]) == (round(five), round(down), 2)


def test_a_second_division_is_on_the_page_and_moves_nothing_else(data_dir):
    folder, slices = data_dir
    paths = [folder / name for name in ("europe_ratings.json", "europe_strength.json")]
    def work_out():
        known = live.world(folder, slices, {}, {})
        live.update_ratings(folder, known, now=NOW)
        live.update_strengths(folder, known, now=NOW)
        return [json.loads(path.read_text(encoding="utf-8")) if path.exists() else None for path in paths]
    before = work_out()
    data = json.loads((folder / "europe_results.json").read_text(encoding="utf-8"))
    data["countries"]["AAA2"] = ["B-ligaen", 999, "autumn"]
    data["clubs"] |= {c: [f"n{c}", "AAA"] for c in ("101", "102", "103", "104")}
    data["pages"]["AAA2:2025"] = live.pack([[r.day, r.home, r.away, r.home_goals, r.away_goals, None, False, None] for r in league("AAA2", ["101", "102", "103", "104"], 2025, strong="101")])
    (folder / "europe_results.json").write_text(json.dumps(data), encoding="utf-8")
    after = work_out()
    second = after[0].pop("second")
    assert after == before and second["countries"] == {"AAA": "B-ligaen"} and next(iter(second["clubs"])) == "101"

    ours = {"5": ("Femmeren", 1711.4), "6": ("n6", 1500.0), "7": ("n7", 1490.0), "8": ("n8", 1480.0)}
    page = europe_view.ratings_payload(folder, ours, {"20": ("Obosen", 1400.0)})
    clubs = {c[0]: c for c in page["clubs"]}
    assert clubs["n101"][1::4] == ["AAA", 2] and clubs["Obosen"] == ["Obosen", "NOR", 1400, "20", None, 2] and len(clubs["n1"]) == 5
    assert sorted((row[0], row[1], row[3], *row[5:]) for row in page["leagues"]) == [("AAA", "A-ligaen", 4), ("AAA", "B-ligaen", 4, 2), ("NOR", "Eliteserien", 4), ("NOR", "OBOS-ligaen", 1, 2)]
    assert all(page["clubs"][row[4]][1] == row[0] for row in page["leagues"])


def test_every_country_has_its_flag() -> None:
    root = Path(__file__).resolve().parents[1]
    held = json.loads((root / "data" / "europe_ratings.json").read_text(encoding="utf-8"))
    assert all((root / "public" / "logos" / "flags" / f"{country}.webp").exists() for country in held["countries"])


def test_the_pages_crests_are_files_the_site_has() -> None:
    from elitetracker import europe_view
    from elitetracker.sources.europe_details import CREST_DIR

    root = Path(__file__).resolve().parents[1] / "data"
    held = json.loads((root / "europe_ratings.json").read_text(encoding="utf-8"))["clubs"]
    payload = europe_view.ratings_payload(root, {club: (name, 1650.0) for club, (name, country, _) in held.items() if country == "NOR"})
    crests = [club[4] for club in payload["clubs"] if club[4]]
    assert len(crests) > 200 and all(crest.startswith("europe/") for crest in crests)
    assert all((CREST_DIR / f"{crest.removeprefix('europe/')}.webp").exists() for crest in crests)
    ratings = [club[2] for club in payload["clubs"]]
    assert ratings == sorted(ratings, reverse=True)


def test_the_winter_leaves_the_clubs_that_were_in_europe_alone():
    def season(year):
        return SeasonSlice("eliteserien", "Eliteserien", year, [match(f"{year}-04-01", "A", "B", (1, 0), f"{year}1"), match(f"{year}-04-02", "C", "D", (2, 0), f"{year}2")])

    slices = [season(2024), season(2025), season(2026)]
    values = {2024: {"A": 4e6, "B": 1e6, "C": 2e6, "D": 1e6}, 2025: {"A": 4e6, "B": 1e6, "C": 2e6, "D": 1e6}}
    abroad = [event("2024-08-01", "A", beyond=0.0)]
    ad = AttackDefence.from_slices(slices, ADConfig(), values=values, europe=abroad)
    ad.replay(slices[0].matches).through("2024-12-31")
    before = dict(ad.attack)
    ad.start_season(2025)
    moved = {club: ad.attack[club] - before[club] for club in "ABCD"}
    assert sum(moved.values()) == pytest.approx(0.0)
    level = sum(before.values()) / 4
    logs = {club: math.log(value) for club, value in values[2024].items()}
    middle = sum(logs.values()) / 4
    for club in "BCD":                                                   # the pull and the squad's value, beside the spared club
        asked = 0.03 * (level + 0.2 * (logs[club] - middle) - before[club])
        assert moved[club] - moved["A"] == pytest.approx(asked)


def test_the_winters_before_xg_pull_every_club():
    assert spared([event("2019-08-01", "A")], "eliteserien", 2020) == set()
    assert spared([event("2020-09-01", "A"), event("2019-08-01", "B")], "eliteserien", 2021) == {"A"}
    assert spared([event("2020-09-01", "A")], "obosligaen", 2021) == set()


def test_a_match_in_europe_counts_half_before_xg_and_three_quarters_since():
    assert (rating.share_of(event("2019-12-12", "A")), rating.share_of(event("2020-09-17", "A"))) == (0.5, 0.75)
