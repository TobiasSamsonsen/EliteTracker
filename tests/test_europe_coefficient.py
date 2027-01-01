"""UEFA's ranking of the associations: what is stored of it, the points of a season by UEFA's rules, and where Norway can end."""

import json
from pathlib import Path

import numpy as np
import pytest

from elitetracker import europe_coefficient as coefficient
from elitetracker.simulation import europe as sim
from elitetracker.sources import uefa
from elitetracker.sources.fotmob import FetchError

DATA = Path(__file__).parents[1] / "data"
ROWS = json.loads((Path(__file__).parent / "fixtures" / "champions-league-2025.json").read_text(encoding="utf-8"))
MODEL = {"goals": 0.29, "slope": 0.4, "home": 0.3, "shock": 0.2}


def member(code, place, seasons, clubs=4):
    return {"member": {"countryCode": code, "displayName": code}, "overallRanking": {"position": place, "totalPoints": round(sum(seasons), 3)},
            "seasonRankings": [{"seasonYear": 2023 + i, "totalPoints": v, "totalPointsWithBonus": v * clubs, "numberOfTeams": clubs,
                                "numberOfTeamsStillInPlaying": 2} for i, v in enumerate(seasons)]}


def payload(norway=9.0, when="x"):
    others = [member(f"A{i:02d}", i, [20 - i / 4] * 5) for i in range(1, 50)]
    return {"data": {"lastUpdateDate": when, "members": [*others, member("NOR", 50, [1.0, 2.0, 3.0, 4.0, norway], 5)]}}


def club_list(n=320):
    return {"data": {"members": [{"member": {"countryCode": "NOR" if i == 9 else "ENG", "displayName": f"C{i}", "internationalName": f"Club {i}"},
                                  "overallRanking": {"position": i + 1, "totalPoints": 400 - i},
                                  "seasonRankings": [{"seasonYear": 2027, "totalPoints": 400 - i, "numberOfMatches": int(i < 5)}]} for i in range(n)]}}


def update(path, fetch, clubs=club_list):
    return uefa.update_coefficients(path, 2027, fetch=lambda season: fetch, fetch_clubs=lambda season: clubs())


def test_the_ranking_is_written_once_and_again_when_it_moves(tmp_path):
    path = tmp_path / "uefa.json"
    path.write_text(json.dumps({"season": 2026, "associations": {}, "history": {"2026": [14, 8.05]}}), encoding="utf-8")
    assert update(path, payload()) == 1
    held = uefa.load_coefficients(path)
    assert held["associations"]["NOR"] == {"name": "NOR", "rank": 50, "total": 19.0, "clubs": 5, "left": 2, "points": 45.0, "seasons": [1.0, 2.0, 3.0, 4.0, 9.0]}
    assert held["clubs"][0] == ["C0", "ENG", 1, 400.0, [0, 0, 0, 0, 400.0], ["Club 0"]] and held["clubs"][9][5] == []
    assert held["history"] == {"2026": [14, 8.05], "2027": [50, 9.0]}                     # last season's stays as it ended
    assert update(path, payload(when="y")) == 0   # UEFA's time alone
    assert update(path, payload(9.2)) == 1


def test_a_short_or_a_strange_list_is_refused(tmp_path):
    short, strange = payload(), payload()
    del short["data"]["members"][5:40]
    del strange["data"]["members"][0]["overallRanking"]
    for broken in (short, strange, {}):
        with pytest.raises(FetchError):
            update(tmp_path / "uefa.json", broken)
    with pytest.raises(FetchError):
        update(tmp_path / "uefa.json", payload(), lambda: club_list(40))
    assert not (tmp_path / "uefa.json").exists()


def test_a_place_in_the_league_phase_gives_what_annex_d_says():
    cl, el, ecl = (coefficient.place_points(comp) for comp in ("cl", "el", "ecl"))
    assert [cl[i - 1] for i in (1, 8, 9, 24, 25, 36)] == [12, 10.25, 10, 6.25, 6, 6]
    assert [el[i - 1] for i in (1, 8, 9, 24, 25, 36)] == [6, 4.25, 4, 0.25, 0, 0]
    assert [ecl[i - 1] for i in (1, 8, 9, 16, 24, 25)] == [4, 2.25, 2, 1.125, 0.125, 0]


def matches(until):
    rows = [dict(zip(("utc", "home", "away", "hg", "ag"), r)) for r in ROWS]
    return [m if m["utc"] < until else {**m, "hg": None, "ag": None} for m in rows]


def test_the_simulated_points_are_those_of_the_matches_left():
    """Every match gives its two sides 2 points together, and the rounds reached are 16 + 8 + 4 + 2 places."""
    listed = [m for m in matches("2026-01-01") if m["utc"] < "2026-02-01"]                 # the play-off not drawn
    state = sim.bracket("cl", listed)
    left = sum(m["hg"] is None for m in state["league"])
    each = sim.project(state, {r["club"]: 0.0 for r in state["table"]}, MODEL, runs=400)["each"]
    assert left and (each["earned"].sum(1) == 2 * (left + 2 * (8 + 8 + 4 + 2) + 1)).all()
    assert (each["rounds"].sum(1) == 16 + 8 + 4 + 2).all() and each["earned"].min() >= 0


def test_a_tie_half_played_gives_only_the_match_left():
    done = [m for m in matches("9999") if m["utc"] < "2026-03-01"]                         # the play-off, both legs
    full = sim.bracket("cl", done)
    legs = full["ties"]["playoff"][0]["legs"]
    half = sim.bracket("cl", [{**m, "hg": None, "ag": None} if m["utc"] == legs[1]["utc"] and m["home"] == legs[1]["home"] else m for m in done])
    strength = {r["club"]: 0.0 for r in full["table"]}
    settled, open_ = (sim.project(s, strength, MODEL, runs=200)["each"]["earned"].sum(1) for s in (full, half))
    assert (open_ - settled == 2).all()


def test_level_associations_are_split_by_the_newest_season():
    ranks = coefficient._ranks(np.array([[10.0, 10.0, 12.0], [9.0, 10.0, 8.0]]), np.array([[1.0, 2.0, 0.0], [1.0, 2.0, 0.0]]))
    assert ranks.tolist() == [[3, 2, 1], [2, 1, 3]]


@pytest.fixture
def stored(tmp_path):
    """The repository's own files, this season's matches and UEFA's ranking, to change in peace."""
    for name in ("uefa.json", "europe.json", "europe_qualifying.json", "europe_ratings.json", "europe_strength.json"):
        (tmp_path / name).write_bytes((DATA / name).read_bytes())
    return tmp_path


def change(folder, name, turn):
    data = json.loads((folder / name).read_text(encoding="utf-8"))
    turn(data)
    (folder / name).write_text(json.dumps(data), encoding="utf-8")


def test_the_card_has_norway_its_neighbours_and_its_clubs(stored):
    page = coefficient.coefficient_payload(stored, runs=300)
    norway = next(row for row in page["table"] if row["code"] == "NOR")
    assert (norway["rank"], norway["total"]) == (page["rank"], page["total"]) and len(page["table"]) == 9
    assert all(club["id"] for club in page["ours"]) and len(page["ours"]) == page["clubs"]
    if page["steps"][0][1] is not None:
        assert sum(p for _, p in page["steps"]) == pytest.approx(1, abs=0.001) and all(row["ends"] >= row["total"] - 0.06 for row in page["table"])


def test_the_order_of_the_clubs_is_uefas_own():
    """A fifth of the association's points at the least, and level clubs by their newest season: every place of UEFA's list."""
    held = uefa.load_coefficients(DATA / "uefa.json")
    rows = held["clubs"]
    fifth = np.array([[held["associations"][row[1]]["total"] / 5 for row in rows]])
    _, ranks = coefficient._club_order(np.array([[row[3] for row in rows]]), fifth, np.array([[row[4][-1] for row in rows]]), [row[4][:-1] for row in rows])
    assert ranks[0].tolist() == [row[2] for row in rows]


def test_the_forecast_has_norway_and_each_of_its_clubs(stored):
    page = coefficient.coefficient_payload(stored, runs=300)
    if "finish" not in page:
        pytest.skip("the European season is over, or has no odds")
    finish = page["finish"]
    assert max(finish["places"], key=lambda row: row[1])[0] == finish["place"] and finish["range"][0] <= finish["total"] <= finish["range"][1]
    assert len({row["place"] for row in page["table"]}) == len(page["table"])                    # a place each
    assert all(club["more"] >= 0 for club in page["ours"])
    for club in page["ranking"]:
        assert club["id"] and club["places"][0] <= club["places"][1] and club["ends"] >= club["total"] - 0.06


def page_has_no_ends(page):
    return page["ranking"] and not any("places" in row for row in page["ranking"]) and not any("more" in club for club in page["ours"])


def test_without_strengths_or_an_association_there_is_no_forecast_and_still_a_card(stored):
    change(stored, "europe.json", lambda d: d["names"][next(c for c in d["names"] if c not in d["clubs"])].__setitem__(1, None))
    unknown = coefficient.coefficient_payload(stored, runs=20)
    assert "finish" not in unknown and page_has_no_ends(unknown)
    (stored / "europe_strength.json").unlink()
    for page in (unknown, coefficient.coefficient_payload(stored, runs=20)):
        assert [p for _, p in page["steps"]] == [None] * 4 and "ends" not in page["table"][0] and page["ours"]
    (stored / "uefa.json").unlink()
    assert coefficient.coefficient_payload(stored) is None


def test_between_the_seasons_the_clubs_are_left_out(stored):
    """In July UEFA's list is of the new season before the matches are."""
    change(stored, "uefa.json", lambda d: d.update(season=d["season"] + 1))
    page = coefficient.coefficient_payload(stored, runs=20)
    assert "ours" not in page and page["table"] and page["next"]["rank"] >= 1
