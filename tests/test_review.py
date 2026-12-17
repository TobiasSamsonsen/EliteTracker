"""Tests for the Season Review ('Wrapped') data bundle builder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from elitetracker.api.server import data_payload
from elitetracker.review import review_name, review_payload, write_reviews

PUBLIC_DATA = Path(__file__).resolve().parent.parent / "public" / "data"


@pytest.mark.skipif(not (PUBLIC_DATA / "report-2026.json").exists(), reason="requires built public/data/report-2026.json")
def test_review_payload_2026_has_rich_sections():
    payload = review_payload(PUBLIC_DATA, 2026)
    assert payload is not None
    assert payload["season"] == 2026
    assert "eliteserien" in payload["leagues"]
    assert "obosligaen" in payload["leagues"]

    es = payload["leagues"]["eliteserien"]
    assert es["totals"]["matches"] > 0
    assert es["totals"]["goals"] > 0
    assert len(es["totals"]["goal_bins"]) == 6
    assert es["totals"]["stoppage_goals"] > 0
    assert es["champion"]["team_id"]
    assert es["champion"]["wins"] > 0
    assert es["champion"]["clean_sheets"] >= 0
    assert es["champion"]["xg_diff"] is not None
    assert es["streaks"]["win_streak"]["length"] >= 5
    assert es["streaks"]["biggest_win"] is not None
    assert es["overachievers"] and len(es["overachievers"]["quiz_choices"]) == 3
    assert es["title_race"] and len(es["title_race"]["series"]) >= 2
    assert es["title_race"]["lead_changes"] >= 1
    assert sum(x["days"] for x in es["title_race"]["days_at_top"]) <= es["title_race"]["matchdays"]
    assert es["mountain"] and len(es["mountain"]["teams"]) == 16 and len(es["mountain"]["layers"]) == len(es["mountain"]["dates"]) >= 20
    assert es["movers"]["riser"] and es["movers"]["faller"]
    assert es["luck"]["heist"] is not None
    assert es["luck"]["heist"]["home_xg"] >= 0.5
    assert len(es["luck"]["table"]["rows"]) == 16
    assert es["luck"]["table"]["rows"][0]["diff"] > es["luck"]["table"]["rows"][-1]["diff"]
    assert len(es["luck"]["table"]["top"]) == 4 and len(es["luck"]["table"]["bottom"]) == 4
    assert es["luck"]["table"]["bottom"][-1]["diff"] <= es["luck"]["table"]["bottom"][0]["diff"]
    assert es["drama"]["wildest"] is not None
    assert es["drama"]["wildest"].get("momentum")
    assert es["drama"]["comeback"] is not None
    assert es["drama"]["comeback"]["match_id"] != es["drama"]["wildest"]["match_id"]
    assert es["drama"]["comeback"]["comeback_prob"] >= 0.5
    assert es["drama"]["upset"] is not None
    assert es["drama"]["upset"].get("goals_timeline")
    assert es["drama"]["upset"].get("cards")
    assert len(es["eras"]) == 3
    assert es["styles"] and len(es["styles"]["awards"]) >= 4
    first_style = next(iter(es["styles"]["by_team"].values()))
    assert len(first_style["radar"]) == 5
    assert es["players"] and len(es["players"]["awards"]) >= 5
    assert len({a["id"] for a in es["players"]["awards"]}) == len(es["players"]["awards"])
    assert len(es["players"]["mvp_quiz"]) == 3
    assert es["referees"] and es["referees"]["strictest"] is not None
    assert es["bottom"]["relegated"]
    assert len(es["clubs"]) == 16


def test_review_payload_degrades_gracefully_without_optional_files(tmp_path):
    report = {
        "eliteserien": {
            "league": {"slug": "eliteserien", "name": "Eliteserien", "season": 2018},
            "model": {"matches_remaining": 0},
            "table": [
                {"position": 1, "team_id": "rosenborg", "team": "Rosenborg", "played": 2, "wins": 2, "draws": 0, "losses": 0, "goals_for": 5, "goals_against": 1, "goal_difference": 4, "points": 6, "rating": 1750.0, "rating_start": 1700.0, "rating_change": 50.0},
                {"position": 2, "team_id": "molde", "team": "Molde", "played": 2, "wins": 1, "draws": 0, "losses": 1, "goals_for": 3, "goals_against": 3, "goal_difference": 0, "points": 3, "rating": 1680.0, "rating_start": 1690.0, "rating_change": -10.0},
                {"position": 3, "team_id": "brann", "team": "Brann", "played": 2, "wins": 0, "draws": 0, "losses": 2, "goals_for": 1, "goals_against": 5, "goal_difference": -4, "points": 0, "rating": 1600.0, "rating_start": 1640.0, "rating_change": -40.0},
            ],
            "results": [
                {"match_id": "m1", "date": "2018-04-01", "round": 1, "home_id": "rosenborg", "away_id": "molde", "home": "Rosenborg", "away": "Molde", "home_goals": 2, "away_goals": 1, "xg": [0.6, 2.3]},
                {"match_id": "m2", "date": "2018-04-08", "round": 2, "home_id": "rosenborg", "away_id": "brann", "home": "Rosenborg", "away": "Brann", "home_goals": 3, "away_goals": 0, "xg": [2.1, 0.4]},
            ],
        }
    }
    (tmp_path / "report-2018.json").write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "report-2018-2018-04-08.json").write_text(json.dumps(report), encoding="utf-8")
    report_2026 = json.loads(json.dumps(report).replace("2018", "2026"))
    (tmp_path / "report-2026.json").write_text(json.dumps(report_2026), encoding="utf-8")
    (tmp_path / "report-2026-2026-04-08.json").write_text(json.dumps(report_2026), encoding="utf-8")

    payload = review_payload(tmp_path, 2026)
    assert payload is not None
    es = payload["leagues"]["eliteserien"]
    assert es["champion"]["team"] == "Rosenborg"
    assert es["styles"] is None
    assert es["players"] is None
    assert es["referees"] is None
    assert es["luck"]["heist"]["match_id"] == "m1"
    assert len(es["clubs"]) == 3

    written = write_reviews(tmp_path, {2018, 2026})
    assert written == [review_name(2026)]
    assert (tmp_path / "review-2026.json").exists()
    assert not (tmp_path / "review-2018.json").exists()


@pytest.mark.skipif(not (PUBLIC_DATA / "report-2026.json").exists(), reason="requires built public/data/report-2026.json")
def test_server_serves_review_bundle():
    payload, status = data_payload(Path("data/normalized"), "review-2026.json")
    assert status == 200
    assert payload["season"] == 2026
    _missing, status_old = data_payload(Path("data/normalized"), "review-2025.json")
    assert status_old == 404


def _fake_leagues() -> dict:
    def league(slug, ratings):
        clubs = {
            f"{slug[:3]}{i}": {"team_id": f"{slug[:3]}{i}", "team": f"{slug[:3]}{i}", "position": i, "rating": r}
            for i, r in enumerate(ratings, start=1)
        }
        return {"meta": {"season": 2026, "finished": True}, "clubs": clubs}

    # Eliteserien: falling ratings. OBOS-ligaen: its top two and its 3rd (the bracket
    # winner) out-rate the rest; Eliteserien's 15th and 16th out-rate them all.
    es = [1900 - 20 * i for i in range(16)]
    es[14], es[15] = 1700, 1690
    obos = [1650, 1640, 1660] + [1500 - 10 * i for i in range(13)]
    return {"eliteserien": league("eliteserien", es), "obosligaen": league("obosligaen", obos)}


def test_next_season_favourites_follow_promotion_and_relegation():
    from elitetracker.review import _next_season_fields

    leagues = _fake_leagues()
    tie = {"settled": False, "pairs": [{"top": "eli14", "bottom": "obo3", "p": 1.0, "stay": 0.55}],
           "survival": [{"team_id": "obo14", "p": 1.0, "stay": 0.7}]}
    _next_season_fields({"eliteserien": {"relegation_playoff": tie}, "obosligaen": {"relegation_playoff": tie}}, leagues)

    obos_next = leagues["obosligaen"]["next_season"]
    assert obos_next["season"] == 2027
    favs = [c["team_id"] for c in obos_next["favourites"]]
    # Relegated Eliteserien clubs are in; the promoted top two and the bracket winner still playing are not.
    assert favs[:2] == ["eli15", "eli16"]
    assert not {"obo1", "obo2", "obo3"} & set(favs)
    assert {p["team_id"] for p in obos_next["pending"]} == {"eli14", "obo3", "obo14"}

    es_next = leagues["eliteserien"]["next_season"]
    es_favs = [c["team_id"] for c in es_next["favourites"]]
    assert es_favs == ["eli1", "eli2", "eli3"]
    assert {p["team_id"] for p in es_next["pending"]} == {"eli14", "obo3"}


def test_next_season_settled_playoff_moves_both_clubs():
    from elitetracker.review import _next_season_fields

    leagues = _fake_leagues()
    tie = {"settled": True, "pairs": [{"top": "eli14", "bottom": "obo3", "p": 1.0, "stay": 0.0}]}
    _next_season_fields({"eliteserien": {"relegation_playoff": tie}}, leagues)

    obos_favs = [c["team_id"] for c in leagues["obosligaen"]["next_season"]["favourites"]]
    assert "obo3" not in obos_favs and leagues["obosligaen"]["next_season"]["pending"] == []
    es_field_has_obo3 = any(c["team_id"] == "obo3" for c in leagues["eliteserien"]["next_season"]["favourites"])
    assert not es_field_has_obo3  # promoted, but rated below Eliteserien's top three
    # eli14 went down: it is rated above every OBOS-ligaen club left, behind eli15 and eli16.
    assert "eli14" in obos_favs
