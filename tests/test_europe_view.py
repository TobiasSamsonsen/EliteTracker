"""The bracket and the odds of UEFA's competitions, on the Champions League of 2025/26 (club names in place of ids)."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from elitetracker import europe_view
from elitetracker.simulation import europe as sim
from elitetracker.sources import europe, europe_details

ROWS = json.loads((Path(__file__).parent / "fixtures" / "champions-league-2025.json").read_text(encoding="utf-8"))
MODEL = {"goals": 0.29, "slope": 0.4, "home": 0.3, "shock": 0.2}


def season(until="9999", listed="9999"):
    """The matches listed by one date, with the results known by another."""
    return [[u, h, a, *((hg, ag) if u < until else (None, None))] for u, h, a, hg, ag in ROWS if u < max(until, listed)]


def as_matches(rows):
    return [dict(zip(("utc", "home", "away", "hg", "ag"), r)) for r in rows]


def write(folder, rows, strengths=True, **extra):
    names = {c: [c, "NOR" if c == "Bodø/Glimt" else None] for r in rows for c in r[1:3]}
    data = {"season": 2025, "checked": "x", "clubs": {"Bodø/Glimt": "8402"}, "matches": [], "all": {"cl": rows}, "names": names, **extra}
    (folder / "europe.json").write_text(json.dumps(data), encoding="utf-8")
    if strengths:
        clubs = {c: {"s": 0.0, "nat": None} for c in names}
        (folder / "europe_strength.json").write_text(json.dumps({"model": MODEL, "clubs": clubs}), encoding="utf-8")


def test_the_bracket_is_read_from_the_matches_alone():
    state = sim.bracket("cl", as_matches(season()))
    assert [r["club"] for r in state["table"][:8]] == ["Arsenal", "Bayern München", "Liverpool", "Tottenham Hotspur", "Barcelona", "Chelsea",
                                                      "Sporting CP", "Manchester City"]
    assert next(r["place"] for r in state["table"] if r["club"] == "Bodø/Glimt") == 23
    assert {st: len(t) for st, t in state["ties"].items()} == sim.TIES
    tie = next(t for t in state["ties"]["playoff"] if "Bodø/Glimt" in t["clubs"])
    assert (tie["clubs"], tie["goals"], tie["winner"]) == (["Inter", "Bodø/Glimt"], [2, 5], "Bodø/Glimt")
    # Level after extra time: only the round after says who went on, and after the final nothing does.
    assert state["ties"]["final"][0]["winner"] is None
    assert sim.bracket("cl", as_matches(season()), "Paris Saint-Germain")["ties"]["final"][0]["winner"] == "Paris Saint-Germain"


def test_where_our_club_stands_and_what_it_waits_for(tmp_path):
    def club(rows, **extra):
        write(tmp_path, rows, strengths=False, **extra)
        return europe.standings(europe.load_europe(tmp_path / "europe.json"))[0]

    league = club(season("2026-01-01", "2026-02-01"))
    assert (league["now"], league["stage"], league["of"]) == ("league", None, 8) and league["played"] < 8
    # Placed, the play-off not drawn: 23rd meets the ninth or the tenth.
    table = sim.bracket("cl", as_matches(season()))["table"]
    draw = club(season("2026-02-01", "2026-02-01"))
    assert (draw["place"], draw["now"], draw["stage"], draw["meets"]) == (23, "draw", "playoff", [table[8]["club"], table[9]["club"]])
    assert draw["by"] == draw["points"] - table[24]["points"]
    assert club(season("2026-02-20", "2026-03-01"))["now"] == "tie"
    over = club(season())
    assert (over["now"], over["stage"]) == ("out", "r16") and "meets" not in over


def test_the_projection_keeps_to_the_places_and_to_what_is_settled():
    state = sim.bracket("cl", as_matches(season("2026-01-05", "2026-01-30")))
    flat = dict.fromkeys((r["club"] for r in state["table"]), 0.0)
    out = sim.project(state, flat, MODEL, runs=2000, follow=("Bodø/Glimt",))
    total = {k: round(sum(r[k] for r in out["reach"].values()), 6) for k in sim.REACH}
    assert total == {"top24": 24, "top8": 8, "r16": 16, "qf": 8, "sf": 4, "final": 2, "win": 1}
    strong = sim.project(state, {**flat, "Bodø/Glimt": 2.0}, MODEL, runs=2000)
    assert strong["reach"]["Bodø/Glimt"]["top24"] > out["reach"]["Bodø/Glimt"]["top24"] + 0.2
    turf = sim.project(state, flat, MODEL, runs=2000, edge={"Bodø/Glimt": 1.0})
    assert turf["reach"]["Bodø/Glimt"]["top24"] > out["reach"]["Bodø/Glimt"]["top24"]

    drawn = sim.bracket("cl", as_matches(season("2026-03-13", "2026-03-20")))
    out = sim.project(drawn, flat, MODEL, runs=2000)
    assert out["reach"]["Inter"]["r16"] == 0 and out["reach"]["Bodø/Glimt"]["r16"] == 1
    assert out["reach"]["Bodø/Glimt"]["qf"] > 0.85                       # 3-0 up after the first leg


def test_what_the_next_match_and_each_opponent_mean():
    state = sim.bracket("cl", as_matches(season("2026-01-05", "2026-01-30")))
    flat = dict.fromkeys((r["club"] for r in state["table"]), 0.0)
    out = sim.project(state, flat, MODEL, runs=4000, follow=("Bodø/Glimt",))
    swing = out["swing"]["Bodø/Glimt"]
    match = state["league"][swing["match"]]
    assert "Bodø/Glimt" in (match["home"], match["away"]) and match["hg"] is None
    assert swing["win"][0] > swing["draw"][0] >= swing["loss"][0]
    # Meeting each opponent and beating it adds up to the next round.
    through = sum(p * won for _, p, won in out["met"]["r16"]["Bodø/Glimt"])
    assert through == pytest.approx(out["reach"]["Bodø/Glimt"]["qf"], abs=1e-6)


def test_match_odds_add_up_and_home_counts():
    home, draw, away = sim.match_odds(0.0, 1, MODEL)
    assert home + draw + away == pytest.approx(1) and home > away
    assert sim.match_odds(0.0, 0, MODEL)[0] == pytest.approx(sim.match_odds(0.0, 0, MODEL)[2])


def test_the_odds_take_doubt_draws_and_open_matches():
    plain = {**MODEL, "shock": 0.0}
    home, draw, away = sim.match_odds(2.0, 1, plain)
    assert sim.score_odds(*map(float, sim.rates(2.0, 1, plain)), plain) == pytest.approx([home, draw, away])
    assert sim.match_odds(2.0, 1, {**MODEL, "shock": 1.0})[0] < home                    # less sure of the clubs, less of a favourite
    assert sim.match_odds(0.0, 1, {**plain, "rho": 0.05})[1] < sim.match_odds(0.0, 1, plain)[1]
    fewer = sim.match_odds(2.0, 1, {**plain, "draws": -0.1})
    assert fewer[1] < draw and fewer[0] / fewer[2] == pytest.approx(home / away)
    assert sim.match_odds(0.0, 1, plain, 0.3)[1] < sim.match_odds(0.0, 1, plain)[1]     # more goals, fewer draws
    assert sum(fewer) == pytest.approx(1)


def test_the_page_without_strengths_has_no_odds(tmp_path):
    write(tmp_path, season("2026-03-13", "2026-03-20"), strengths=False)
    page = europe_view.competition_payload("cl", tmp_path)
    assert "met" not in page and "spots" not in page and "enough" not in page
    assert not any("p" in m for m in page["matches"]) and "reach" not in page["table"][0]
    assert not any("p" in t or "p" in leg for t in page["ties"]["r16"] for leg in t["legs"])
    assert len(page["ties"]["playoff"]) == 8 and all("won" in t for t in page["ties"]["playoff"])
    assert europe_view.competition_payload("el", tmp_path) is None


def test_the_page_with_strengths(tmp_path):
    write(tmp_path, season("2026-01-05", "2026-01-30"))
    page = europe_view.competition_payload("cl", tmp_path)
    ours = next(i for i, c in enumerate(page["clubs"]) if c["id"])
    todo = [m for m in page["matches"] if "score" not in m]
    assert not any("p" in m for m in page["matches"] if "score" in m)              # the strengths have seen those results
    assert len(todo) == 36 and all(len(m["goals"]) == 2 for m in todo) and all(abs(sum(m["p"]) - 1) < 0.003 for m in todo)
    assert {len(v) for v in page["spots"].values()} == {4, 2, 1}
    assert str(ours) in page["met"]["playoff"] and [p for p, _ in page["enough"]["24"]] == sorted(p for p, _ in page["enough"]["24"])
    assert all("crest" in c for i, c in enumerate(page["clubs"]) if i != ours) and "crest" not in page["clubs"][ours]
    # One club without a strength: no odds at all, not a guess for the one.
    held = json.loads((tmp_path / "europe_strength.json").read_text(encoding="utf-8"))
    held["clubs"].pop("Inter")
    (tmp_path / "europe_strength.json").write_text(json.dumps(held), encoding="utf-8")
    assert "met" not in europe_view.competition_payload("cl", tmp_path)


def test_a_lead_from_the_first_leg_takes_some_of_the_gap_in_the_second(tmp_path):
    rows = season("2026-02-20", "2026-03-01")
    write(tmp_path, rows)
    legs = lambda: [leg for tie in europe_view.competition_payload("cl", tmp_path)["ties"]["playoff"] for leg in [dict(leg, first=tie["legs"][0].get("score")) for leg in tie["legs"][1:]] if "score" not in leg]
    before = legs()
    path = tmp_path / "europe_strength.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(held | {"model": MODEL | {"lead": -0.1}}), encoding="utf-8")
    after = legs()
    assert before and len({leg["p"][0] for leg in before}) == 1                                   # level clubs, each at home
    for old, new in zip(before, after):
        lead = new["first"][1] - new["first"][0]
        assert (new["p"][0] < old["p"][0]) == (lead > 0) and (new["p"][0] > old["p"][0]) == (lead < 0)
    state = sim.bracket("cl", as_matches(rows))
    flat = dict.fromkeys((r["club"] for r in state["table"]), 0.0)
    ahead = next(tie["clubs"][0] for tie in state["ties"]["playoff"] if tie["goals"][0] > tie["goals"][1] and not tie["played"])
    through = lambda model: sim.project(state, flat, model, runs=4000)["reach"][ahead]["r16"]
    assert through(MODEL | {"lead": -0.3}) < through(MODEL)


def test_strengths_for_the_places_alone(tmp_path):
    write(tmp_path, season("2026-01-05", "2026-01-30"))
    path = tmp_path / "europe_strength.json"
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"show": "places"}), encoding="utf-8")
    page = europe_view.competition_payload("cl", tmp_path)
    assert all(abs(sum(row["places"]) - 1) < 0.003 and "reach" not in row for row in page["table"]) and page["runs"]
    assert not {"spots", "met", "swing", "enough"} & page.keys()
    assert not any({"p", "goals", "fun"} & m.keys() for m in page["matches"])
    # The Overview's file has our club's row of it, and only while the league phase is on.
    club = {"id": "8402", "comp": "cl"}
    held = europe_view.with_places({"clubs": [club, club | {"comp": "el"}]}, [page])["clubs"]
    ours = next(row for c, row in zip(page["clubs"], page["table"]) if c["id"])
    assert held[0]["places"] == ours["places"] and "places" not in held[1]
    write(tmp_path, season("2026-02-01", "2026-02-01"), strengths=False)
    over = europe_view.competition_payload("cl", tmp_path)
    assert over["done"] and "runs" not in over and not any("places" in row for row in over["table"])


def test_the_committed_strengths_show_everything():
    held = json.loads((Path(__file__).parents[1] / "data" / "europe_strength.json").read_text(encoding="utf-8"))
    # The owner wants the match odds, the forecast and the entertainment ratings: ask before taking any of them off.
    assert "show" not in held and held["played"] and all(len(v) == 4 for v in held["played"].values())


def test_every_match_has_its_own_page(tmp_path):
    rows = [[*r, f"m{n}"] for n, r in enumerate(season("2026-03-13", "2026-03-20"))]
    write(tmp_path, rows)
    ours = [r for r in rows if "Bodø/Glimt" in r[1:3]]
    folder = tmp_path / europe_details.DETAILS_DIR
    folder.mkdir()
    shots = [[3, 0, 1, 1, 0.42, None, 1, 0], [9, 1, 1, 1, 0.2, None, 0, 0], [50, 1, 1, 1, 0.9, None, 0, 1]]      # the last an own goal
    (folder / f"{europe_details.match_key(ours[0][5])}.json").write_text(json.dumps({"referee": "R", "stadium": None, "extras": {"shots": shots}, "lineups": None}), encoding="utf-8")
    page = europe_view.competition_payload("cl", tmp_path)
    matches = europe_view.match_payloads(page, tmp_path)
    assert len(matches) == len(rows)
    first = matches[europe_details.match_key(ours[0][5])]
    assert first["xg"] == [0.4, 0.2] and first["referee"] == "R" and "stadium" not in first and "lineups" not in first
    assert first["home"]["form"] == [] == first["away"]["form"]                      # nothing was played before the first round
    second = next(m for m in matches.values() if m["r"] == "r16" and "score" not in m and m["away"]["id"])
    assert second["leg"]["n"] == 2 and second["leg"]["score"] == [3, 0] and not second["leg"]["home"]
    assert len(second["away"]["form"]) == 5 and second["away"]["form"][0]["score"] == [3, 0] and "p" in second


def test_the_top_scorers_level_on_goals_go_by_assists_then_minutes(tmp_path):
    rows = [[*r, f"m{n}"] for n, r in enumerate(season("2026-01-25", "2026-01-30"))]
    write(tmp_path, rows)
    folder = tmp_path / europe_details.DETAILS_DIR
    folder.mkdir()
    player = lambda key, minutes, goals, assists: [key, key.upper(), 9, None, None, minutes, goals, assists, None, None, None, None]
    ours = [(n, r) for n, r in enumerate(rows) if "Bodø/Glimt" in r[1:3] and r[3] is not None][:2]
    for n, r in ours:
        mine, other = ("home", "away") if r[1] == "Bodø/Glimt" else ("away", "home")
        lineups = {mine: {"starters": [player("a", 90, 1, 0), player("keeper", 90, None, None)], "subs": [player("b", 20, 1, 0)]},
                   other: {"starters": [player(f"c{n}", 90, 1, 1)], "subs": []}}
        (folder / f"{europe_details.match_key(f'm{n}')}.json").write_text(json.dumps({"lineups": lineups, "extras": None}), encoding="utf-8")
    page = europe_view.competition_payload("cl", tmp_path)
    us = next(i for i, c in enumerate(page["clubs"]) if c["id"])
    assert page["scorers"][:2] == [["B", us, 2, 0], ["A", us, 2, 0]]                  # level: the fewest minutes first
    assert [r[0] for r in page["scorers"][2:]] == sorted(f"C{n}" for n, _ in ours) and page["ourScorers"] == page["scorers"][:2]


def test_a_played_match_keeps_the_odds_it_had_before_kick_off(tmp_path):
    rows = [[*r, f"m{n}"] for n, r in enumerate(season("2026-01-25", "2026-01-30"))]
    write(tmp_path, rows)
    path = tmp_path / "europe_strength.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    held |= {"asof": "2026-01-05", "played": {"m0": [2.0, 0.5, 0.4, -0.4]}}
    path.write_text(json.dumps(held), encoding="utf-8")
    matches = {m["id"]: m for m in europe_view.competition_payload("cl", tmp_path)["matches"]}
    first = matches[europe_details.match_key("m0")]
    assert first["score"] and first["goals"] == [2.0, 0.5] and first["p"] == [round(v, 3) for v in sim.score_odds(2.0, 0.5, MODEL)]
    assert "p" not in matches[europe_details.match_key("m1")]                  # played by then, and not worked out before it
    after = next(n for n, r in enumerate(rows) if r[0] > "2026-01-06")
    assert "score" in matches[europe_details.match_key(f"m{after}")] and "p" in matches[europe_details.match_key(f"m{after}")]


def test_a_shoot_out_is_read_from_fotmob_once_and_only_when_a_tie_ended_level(tmp_path):
    """The final of 2025/26 ended level, and nothing after it says who won."""
    path, asked, rows = tmp_path / "europe.json", [], [[*r, f"m{i}"] for i, r in enumerate(season())]
    final = datetime.fromisoformat(rows[-1][0].replace("Z", "+00:00"))
    status = {"utcTime": rows[-1][0]}                                                  # one of the names is written another way there
    page = [{"home": {"id": 1, "name": rows[-1][1]}, "away": {"id": 2, "name": "Another name"}, "eliminatedTeamId": 2, "status": status},
            {"home": {"id": 1, "name": rows[-1][1]}, "away": {"id": 3, "name": "X"}, "eliminatedTeamId": 1, "status": {"utcTime": "2026-03-11T20:00:00Z"}}]

    def ask(after, check=False, found=page):
        asked.clear()
        return europe.update_shootouts(path, now=final + after, fixture_check=check, fetch=lambda comp, label: asked.append((comp, label)) or found)

    write(tmp_path, [[*r[:3], None, None, r[5]] if r is rows[-1] else r for r in rows], strengths=False)
    assert ask(timedelta(hours=1)) == 0 and not asked                                  # still being played; the ties before are known
    write(tmp_path, rows, strengths=False)
    assert ask(timedelta(hours=3), found=[]) == 0 and asked == [("cl", "2025/2026")]     # fotmob has it not yet
    assert ask(timedelta(hours=9)) == 0 and not asked                                  # then the twice-daily check, for three days
    assert ask(timedelta(days=4), True) == 0 and not asked
    assert ask(timedelta(hours=9), True) == 1 and len(asked) == 1
    page_ = europe_view.competition_payload("cl", tmp_path)
    assert page_["clubs"][page_["ties"]["final"][0]["won"]]["name"] == rows[-1][1]
    assert ask(timedelta(hours=10), True) == 0 and not asked
    assert europe.update_europe(path, key="k", now=final - timedelta(days=1), fixture_check=True, fetch=lambda *a: []) == 0
    assert europe.load_europe(path)["shootouts"] == {rows[-1][5]: rows[-1][1]}


@pytest.mark.parametrize("how, results", [
    ("the end is cut off", 188), ("no results", 188), ("no matches", 188), ("not matches at all", 188), ("a side is null", 188), ("a side is not known yet", 188),
    ("qualifying rounds first", 188), ("a time that is none", 188), ("a result without goals", 187), ("a league match gone", 188), ("one more result", 189)])
def test_a_strange_list_never_costs_results_or_the_pages(tmp_path, how, results):
    """The final is still to play, so the list is asked for."""
    played = [[*r, f"m{i}"] for i, r in enumerate(season())]
    rows = [*played[:-1], [*played[-1][:3], None, None, played[-1][5]]]
    match = lambda r: {"id": r[5], "status": "scheduled" if r[3] is None else "finished", "time_utc": r[0], "score_home": r[3], "score_away": r[4],
                       "home_team": {"id": r[1], "name": r[1]}, "away_team": {"id": r[2], "name": r[2]}}
    good = [match(r) for r in rows]
    late = good[-1] | {"id": "new", "time_utc": "2026-06-20T19:00:00Z"}
    raw = {"the end is cut off": good[:60], "no results": [m | {"status": "scheduled"} for m in good], "no matches": [], "not matches at all": ["x", None],
           "a side is null": [*good, late | {"home_team": None}], "a side is not known yet": [*good, late | {"home_team": {"id": "t", "name": "Winner QF1"}}],
           "qualifying rounds first": [*({**late, "id": f"q{i}", "time_utc": f"2025-07-{10 + i}T18:00:00Z"} for i in range(12)), *good],
           "a time that is none": [good[0] | {"time_utc": "soon"}, *good[1:]], "a result without goals": [good[0] | {"score_home": None}, *good[1:]],
           "a league match gone": good[1:], "one more result": [match(r) for r in played]}[how]
    write(tmp_path, rows)
    asked = []
    europe.update_europe(tmp_path / "europe.json", key="k", now=datetime(2026, 5, 1, 6, 5, tzinfo=timezone.utc), fixture_check=True,
                         fetch=lambda league, _: asked.append(league) or (raw if league == europe.COMPETITIONS["cl"] else []))
    assert len(asked) == 3
    stored = europe.load_europe(tmp_path / "europe.json")["all"]["cl"]
    assert sum(r[3] is not None for r in stored) == results and len(stored) in (188, 189)
    europe_view.check(tmp_path)


def test_a_cup_winner_known_from_the_qualifying_is_ours_in_the_league_phase(tmp_path):
    path = tmp_path / "europe.json"
    write(tmp_path, [[*r, "m"] for r in season()[:1]], strengths=False)
    home, away = season()[0][1:3]
    raw = [{"id": "m", "status": "scheduled", "time_utc": season()[0][0], "score_home": None, "score_away": None,
            "home_team": {"id": home, "name": home}, "away_team": {"id": away, "name": away}}]
    europe.update_europe(path, key="k", now=datetime(2026, 1, 5, 6, 5, tzinfo=timezone.utc), fixture_check=True, ours={home: "777"},
                         fetch=lambda league, _: raw if league == europe.COMPETITIONS["cl"] else [])
    assert [m["home_id"] for m in europe.load_europe(path)["matches"]] == ["777"]
