"""One rating for every club in Europe (v10.0): the filters, the results and their refresh, and the Norwegian clubs' matches in the
replays. `tests/test_rerate.py` holds the what-if page's port of the last."""

import gzip
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from elitetracker import europe_view, pipeline, refresh
from elitetracker.model import europe_odds, europe_rating as rating
from elitetracker.model.attack_defence import ADConfig, AttackDefence
from elitetracker.model.career import SeasonRecord, SeasonSlice, TeamCareer, build_careers, europe_points, replay
from elitetracker.model.elo import era_config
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
    shown = rating.on_the_scale(s, {"5": 1700.0, "6": 1500.0})
    assert (shown["5"], shown["6"]) == (1700.0, 1500.0)                    # the site's own, as they are
    assert shown["1"] - shown["2"] == pytest.approx(rating.POINTS_PER_STRENGTH * (s["1"] - s["2"]))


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


def event(day, club, beyond=0.4, goals=(2.0, 0.0), expected=(1.0, 1.5), xg=None):
    return rating.EuropeanEvent(day, club, beyond, goals, expected, xg)


SLICES = [SeasonSlice("eliteserien", "Eliteserien", 2025, [match("2025-04-01", "A", "B", (1, 0), 1), match("2025-05-01", "B", "A", (1, 1), 2)]),
          SeasonSlice("eliteserien", "Eliteserien", 2026, [match("2026-04-01", "A", "B", (2, 2), 3)])]
SEEDS = {"A": 1600.0, "B": 1500.0}


def test_a_match_in_europe_moves_its_club_before_the_next_league_match():
    def rated(europe):
        return {m.match_id: before for _, _, _, matches in replay(SLICES, SEEDS, europe=europe) for m, before in matches}

    without, with_one = rated([]), rated([event("2025-04-10", "A"), event("2025-04-10", "someone else")])
    step = europe_points(event("2025-04-10", "A"), era_config(2025))
    assert step == pytest.approx(rating.EUROPE_SHARE * era_config(2025).k_factor * 0.4)
    assert with_one["1"] == without["1"]
    assert with_one["2"] == (without["2"][0], pytest.approx(without["2"][1] + step))
    assert rated([event("2025-05-01", "A")])["2"] == without["2"]           # the same day is not before


def test_a_career_has_a_point_for_it_and_the_winter_comes_first():
    seeds = {t: TeamRating(t, t, r) for t, r in SEEDS.items()}
    career = build_careers(SLICES, seeds, europe=[event("2025-12-10", "A"), event("2026-02-20", "A")])["A"]
    assert [day for day, _ in career.points] == ["2025-04-01", "2025-05-01", "2025-12-10", "2026-02-19", "2026-02-20", "2026-04-01"]
    assert career.seasons[0].rating_end == career.points[2][1]               # December's counts in the season it was played
    assert career.points[3][1] == career.seasons[1].rating_start
    other = build_careers(SLICES, seeds, europe=[event("2026-02-20", "A")])["B"]
    assert [day for day, _ in other.points][-2:] == ["2026-03-31", "2026-04-01"]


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
    data["next"] |= {"cl": "2026-09-17T17:00:00Z", "ENG": "2026-09-17T17:00:00Z", "SWE": None}
    assert live.due(data, NOW) == ["cl"]                                     # the league was asked yesterday
    data["asked"]["ENG"] = "2026-09-15T06:00Z"
    assert live.due(data, NOW) == ["cl", "ENG"]
    data["asked"]["cl"] = "2026-09-18T06:00Z"                                # asked after the match, still no result: not again at once
    assert live.due(data, NOW) == ["ENG"]
    data["asked"]["SWE"] = "2026-09-10T06:00Z"                               # a finished season: once a week
    assert live.due(data, NOW) == ["SWE", "ENG"]


def test_a_refresh_keeps_what_it_holds(tmp_path):
    path = tmp_path / "r.json"
    data = results_file(path, pages={"cl:2026": live.pack([["2026-09-10", "1", "2", 1, 0, (2.0, 0.4), False, [31, 12]]])}, clubs={"1": ["n1", "NOR"]})
    data["next"] |= dict.fromkeys(["cl", "el", "ENG"], "2026-09-17T17:00:00Z")
    data["asked"]["ENG"] = "2026-09-01T06:00Z"
    path.write_text(json.dumps(data), encoding="utf-8")
    asked = []

    def get(league, season):
        asked.append((league, season))
        if league == live.UEFA["el"]:
            raise FetchError("https://x: HTTP 403")
        return [page_row(1, 2, "1 - 0", day="2026-09-10"), page_row(2, 3, "0 - 0")], {}, {}

    assert live.update_results(path, now=NOW, only=tuple(live.UEFA), get=get) == 1
    assert asked == [("42", "2026/2027"), ("73", "2026/2027")]               # refused: nothing more is asked for
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["pages"]["cl:2026"]["rows"][0][5:] == [[2.0, 0.4], 0, [31, 12]]      # its xG and touches stay
    assert held["clubs"]["1"] == ["n1", "NOR"] and held["clubs"]["3"] == ["n3", None]
    data = held | {"asked": held["asked"] | {"cl": "2026-09-01T06:00Z"}, "next": held["next"] | {"cl": "2026-09-17T17:00:00Z"}}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert live.update_results(path, now=NOW, only=("cl",), get=lambda *_: ([], {}, {})) == 0
    assert len(json.loads(path.read_text(encoding="utf-8"))["pages"]["cl:2026"]["rows"]) == 2       # an empty page takes nothing away


def table(*rows):
    return [{"data": {"table": {"all": [], "xg": [{"id": i, "played": n, "xg": xg, "xgConceded": against} for i, n, xg, against in rows]}}}]


def test_a_leagues_table_gives_its_clubs_xg():
    assert live.totals(table((1, 2, 3.21, 1.0), (2, 2, 1.0, 3.21))) == {"1": (2, 3.21, 1.0), "2": (2, 1.0, 3.21)}
    assert live.totals([{"data": {"tables": [{"table": {"xg": []}}, {"table": {}}]}}]) == {} == live.totals(None)
    assert live.totals([*table((1, 32, 50.6, 41.0)), *table((1, 22, 34.0, 30.0))]) == {"1": (32, 50.6, 41.0)}      # a league split in two: the season so far


def test_a_new_matchs_xg_is_what_the_totals_grew_by():
    def row(day, home, away, xg=None):
        return [day, home, away, 1, 0, xg, False, None]
    first = [row("2026-08-01", "1", "2"), row("2026-08-01", "3", "4")]
    held = live.new_xg(first, {"1": (1, 1.5, 0.5), "2": (1, 0.5, 1.5), "3": (1, 2.0, 1.0), "4": (1, 1.0, 2.0)}, None)
    assert [r[5] for r in first] == [None, None] and held["1"] == [1, 1, 1.5, 0.5]                      # read for the first time: nothing to compare with
    # 1 has played twice since, 2 and 3 once and 4 twice: 2's match and 3's first, then the other one.
    rows = [*first, row("2026-08-08", "2", "1"), row("2026-08-08", "4", "3"), row("2026-08-11", "1", "4")]
    now = {"1": (3, 4.0, 1.85), "2": (2, 1.25, 2.25), "3": (2, 2.4, 2.9), "4": (3, 3.5, 4.15)}
    held = live.new_xg(rows, now, held)
    assert [[round(v, 2) for v in r[5]] for r in rows[2:]] == [[0.75, 0.75], [1.9, 0.4], [1.75, 0.6]]
    # A table behind the matches gives nothing, and the next one both.
    rows.append(row("2026-08-15", "1", "3"))
    same = live.new_xg(rows, now, held)
    assert rows[-1][5] is None and same == held
    live.new_xg(rows, now | {"1": (4, 5.0, 2.05), "3": (3, 2.6, 3.9)}, same)
    assert [round(v, 2) for v in rows[-1][5]] == [1.0, 0.2]
    # The two clubs' tables far apart: an older match was corrected, and the new one stays without.
    rows = [row("2026-08-01", "1", "2")]
    live.new_xg(rows, {"1": (1, 1.5, 0.5), "2": (1, 0.5, 2.6)}, {})
    assert rows[0][5] is None


def test_a_new_matchs_touches_are_what_each_clubs_total_grew_by():
    def row(day, home, away):
        return [day, home, away, 1, 0, None, False, None]
    rows = [row("2026-08-01", "1", "2"), row("2026-08-01", "3", "4")]
    held = live.new_touches(rows, {"1": (1, 30), "2": (1, 12), "3": (1, 20), "4": (1, 21)}, None)
    assert [r[7] for r in rows] == [None, None] and held["1"] == [1, 1, 30]                            # read for the first time
    # 1 has played twice and cannot tell them apart: its opponents' sides are kept until it can.
    rows += [row("2026-08-08", "2", "1"), row("2026-08-08", "4", "3"), row("2026-08-11", "1", "4")]
    held = live.new_touches(rows, {"1": (3, 80), "2": (2, 30), "3": (2, 38), "4": (3, 81)}, held)
    assert [r[7] for r in rows[2:]] == [[18, None], [None, 18], None]
    # A list behind the matches gives nothing, and the next one both sides; more than a match can have is not believed.
    rows.append(row("2026-08-15", "3", "2"))
    same = live.new_touches(rows, {"1": (3, 80), "2": (2, 30), "3": (2, 38), "4": (3, 81)}, held)
    assert rows[-1][7] is None and same == held
    live.new_touches(rows, {"1": (3, 80), "2": (3, 52), "3": (3, 63), "4": (3, 81)}, same)
    assert rows[-1][7] == [25, 22]
    rows.append(row("2026-08-20", "3", "2"))
    live.new_touches(rows, {"2": (4, 252), "3": (4, 70)}, {"2": [3, 3, 52], "3": [3, 3, 63]})
    assert rows[-1][7] == [7, None]
    half = live.results_of({"pages": {"ENG:2026": live.pack(rows)}})
    assert [r.touches for r in half][-2:] == [(25, 22), None]                                          # half a match is none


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


def test_the_touches_come_from_the_list_the_leagues_page_links_to(monkeypatch):
    asked = []
    listed = {"TopLists": [{"StatList": [{"TeamId": 1, "MatchesPlayed": 2, "StatValue": 61.0}]}]}
    page = {"fixtures": {"allMatches": []}, "table": [], "stats": {"teams": [{"name": "corner_taken_team", "fetchAllUrl": "https://x/corners"}, {"name": live.TOUCHES_LIST, "fetchAllUrl": "https://x/touches"}]}}
    monkeypatch.setattr(live.time, "sleep", lambda s: asked.append("wait") or (4 <= s <= 8 or pytest.fail("too soon")))
    monkeypatch.setattr(live.fotmob, "_download", lambda url: asked.append(url) or "")
    monkeypatch.setattr(live.fotmob, "_page_props", lambda *_: page)
    monkeypatch.setattr(live.fotmob, "_assert_season", lambda *_: None)
    monkeypatch.setattr(live.fotmob, "download_bytes", lambda url: asked.append(url) or gzip.compress(json.dumps(listed).encode()))
    assert live.fetch("47", "2026/2027") == ([], {}, {"1": (2, 61)})
    assert asked == ["wait", "https://www.fotmob.com/leagues/47/matches/x?season=2026/2027", "wait", "https://x/touches"]

    def fails(code):
        def get(url):
            raise FetchError(f"{url} returned HTTP {code}")
        return get
    monkeypatch.setattr(live.fotmob, "download_bytes", fails(500))
    assert live.fetch("47", "2026/2027") == ([], {}, {})                     # the page's matches are not lost with them
    monkeypatch.setattr(live.fotmob, "download_bytes", fails(429))
    with pytest.raises(FetchError):                                          # a refusal stops the run
        live.fetch("47", "2026/2027")
    page["stats"] = None
    assert live.fetch("47", "2026/2027") == ([], {}, {})


def test_a_refresh_reads_a_leagues_xg_from_its_table(tmp_path):
    path = tmp_path / "r.json"
    results_file(path, asked=dict.fromkeys([*live.UEFA, "SWE"], "2026-09-17T06:00Z"), next={"ENG": "2026-09-17T17:00:00Z"} | dict.fromkeys([*live.UEFA, "SWE"], "2026-10-01T17:00:00Z"))
    page = [page_row(1, 2, "1 - 0")], {"1": (1, 1.8, 0.3), "2": (1, 0.3, 1.8)}, {"1": (1, 33), "2": (1, 9)}
    assert live.update_results(path, now=NOW, get=lambda *_: page) == 1
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["pages"]["ENG:2026"]["rows"] == [[0, 1, 2, 1, 0, [1.8, 0.3], 0, [33, 9]]] and held["touches"] == {"ENG:2026": {"1": [1, 1, 33], "2": [1, 1, 9]}} and held["xg"] == {"ENG:2026": {"1": [1, 1, 1.8, 0.3], "2": [1, 1, 0.3, 1.8]}}


def test_uefas_matches_get_their_xg_from_their_own_pages_over_ninety_minutes(tmp_path):
    results_file(tmp_path / "europe_results.json", clubs={"1": ["n1", "ENG"], "2": ["n2", "SWE"]},
                 pages={"cl:2026": live.pack([["2027-02-24", "1", "2", 1, 1, None, False, None], ["2027-02-25", "2", "1", 1, 0, None, False, None]])})
    (tmp_path / "europe.json").write_text(json.dumps({"season": 2026, "names": {"t_a": ["n1", "ENG"], "t_b": ["n2", "SWE"]}, "all": {
        "cl": [["2027-02-24T20:00:00Z", "t_a", "t_b", 2, 1, "m_x"], ["2027-02-25T20:00:00Z", "t_b", "t_a", None, None, "m_y"]]}}), encoding="utf-8")
    (tmp_path / "europe").mkdir()
    (tmp_path / "europe" / f"{match_key('m_x')}.json").write_text(json.dumps({"extras": {"shots": [
        [12, 0, 0, 0, 0.5], [90, 1, 0, 0, 0.25], [105, 0, 0, 0, 0.9], [120, 1, 0, 0, 0.79]]}}), encoding="utf-8")       # the last two: extra time and a shoot-out
    assert live.fill_uefa(tmp_path) == 1 and live.fill_uefa(tmp_path) == 0
    rows = json.loads((tmp_path / "europe_results.json").read_text(encoding="utf-8"))["pages"]["cl:2026"]["rows"]
    assert rows == [[0, 1, 2, 1, 1, [0.5, 0.25]], [1, 2, 1, 1, 0]]
    page = tmp_path / "europe" / f"{match_key('m_x')}.json"
    extras = {"shots": [[12, 0, 0, 0, 0.5]], "stats": {"touches_opp_box": [31, 14]}}
    page.write_text(json.dumps({"extras": extras}), encoding="utf-8")
    assert live.page_touches(tmp_path, "m_x") == [31, 14]
    page.write_text(json.dumps({"extras": extras | {"shots": [[105, 0, 0, 0, 0.5]]}}), encoding="utf-8")
    assert live.page_touches(tmp_path, "m_x") is None                         # extra time's are in them


def test_the_page_has_our_clubs_as_this_seasons_table_has_them(monkeypatch):
    """After New Year a club's last match is last season's, and only a club that has played in Europe since has a newer point."""
    record = lambda season, league, start, end: SeasonRecord(season, league, league, 1, 0, 0, 0, start, end)
    careers = {"1": TeamCareer("1", "Glimt", [("2026-12-13", 1939.2), ("2027-01-18", 1904.4), ("2027-01-19", 1915.9)], [record(2026, "eliteserien", 1900.0, 1939.2), record(2027, "eliteserien", 1904.4, 1915.9)]),
               "2": TeamCareer("2", "Viking", [("2026-12-13", 1875.0)], [record(2026, "eliteserien", 1800.0, 1875.0), record(2027, "eliteserien", 1848.0, 1848.0)]),
               "3": TeamCareer("3", "Gone down", [("2026-12-13", 1500.0)], [record(2026, "eliteserien", 1550.0, 1500.0), record(2027, "obosligaen", 1510.0, 1510.0)])}
    monkeypatch.setattr(pipeline, "current_season", lambda root: 2027)
    assert pipeline.eliteserien_ratings(careers) == {"1": ("Glimt", 1915.9), "2": ("Viking", 1848.0)}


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


def test_the_page_shows_ours_as_the_site_does_and_every_league(data_dir):
    folder, slices = data_dir
    live.update_ratings(folder, live.world(folder, slices, {}, {}), now=NOW)
    page = europe_view.ratings_payload(folder, {"5": ("Femmeren", 1711.4), "6": ("n6", 1500.0), "7": ("n7", 1490.0), "8": ("n8", 1480.0)})
    clubs = {c[0]: c for c in page["clubs"]}
    assert clubs["Femmeren"] == ["Femmeren", "NOR", 1711, "5", None]
    assert [c[2] for c in page["clubs"]] == sorted((c[2] for c in page["clubs"]), reverse=True) and page["clubs"][0][0] == "n1"
    assert [row[:2] + row[3:] for row in page["leagues"]] == [["AAA", "A-ligaen", 4, 0], ["NOR", "Eliteserien", 4, page["clubs"].index(clubs["Femmeren"])]]
    assert page["leagues"][1][2] == round((1711.4 + 1500 + 1490 + 1480) / 4)
    assert europe_view.ratings_payload(folder / "nothing", {"5": ("n5", 1700.0)}) is None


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
