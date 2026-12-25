"""The slices one page reads (slices.py) hold what the whole files hold, in their shape."""

import json

from elitetracker import slices

EXTRAS = {"season": 2026, "matches": {"m1": {"stats": [1]}}, "styles": {"viking": {"ppda": 9}}, "league_avg": {"ppda": 11}}
LINEUPS = {"season": 2026, "matches": {"m1": {"v": 2, "home": {"coach": "A", "starters": [["p1", "Ola", 7, {"xy": [0.1, 0.5], "s": {"pas": 3}}]]}},
                                       "m2": {"v": 2, "home": {"starters": []}}}}


def _row(match_id, season, home, away, score):
    return [match_id, f"{season}-05-01", season, 0, 1, home, away, 2, 1, score, *[0] * 12, [12, -40]]


EXCITING = {"leagues": ["eliteserien"], "teams": {"viking": "Viking"}, "matches": [
    _row("a", 2025, "viking", "brann", 0.7), _row("b", 2026, "molde", "brann", 0.6), _row("c", 2026, "viking", "molde", 0.5)]}
FILES = {
    "match-extras-2026.json": EXTRAS, "lineups-2026.json": LINEUPS, "exciting-matches.json": EXCITING,
    "performance.json": {"leagues": [], "teams": {}, "matches": [["2026-05-01", 2026, 0, "viking", "molde", 2, 1, 3, 1], ["2026-05-01", 2026, 0, "molde", "brann", 2, 1, 3, 1]]},
    "h2h.json": {"names": ["Viking", "Brann", "Molde"], "matches": {"brann\tviking": [["2025-05-01"]], "brann\tmolde": [["2026-05-01"]]}},
    "careers.json": {"model": "v9", "teams": [{"team_id": "viking", "team": "Viking", "current_rating": 1500, "seasons": [{}],
                                              "points": [["2025-04-01", 1400], ["2025-10-01", 1450], ["2026-03-14", 1460], ["2026-05-01", 1500]]}]},
    "report-2027.json": {"eliteserien": {"league": {"season": 2027}, "table": [1], "fixtures": [2]}, "obosligaen": {"table": []}},
    "report.json": {"eliteserien": {"league": {"season": 2026, "seasons": [2027, 2026, 2025], "matchdays": [{"date": "2026-03-14"}]}}},
}


def test_a_page_reads_its_own_part():
    cut = lambda name: slices.slice_payload(name, FILES.get)
    assert cut("match/2026/m1.json") == {"extras": {"stats": [1]}, "lineups": LINEUPS["matches"]["m1"]}
    assert cut("match/2026/m2.json")["extras"] is None and cut("match/2026/nope.json") is None
    assert cut("styles-2026.json") == {"season": 2026, "styles": EXTRAS["styles"], "league_avg": EXTRAS["league_avg"]}
    assert cut("lineups-2026-brief.json")["matches"]["m1"]["home"] == {"coach": "A", "starters": [["p1", "Ola", 7, {"xy": [0.1, 0.5]}]]}
    assert LINEUPS["matches"]["m1"]["home"]["starters"][0][3]["s"]   # the whole file is left as it was

    season = cut("exciting-2026.json")
    assert (season["n"], season["ranks"]) == (3, [1, 2])
    assert [[row[at] for at in (0, 1, 5, 6, 9, 22)] for row in season["matches"]] == [[row[at] for at in (0, 1, 5, 6, 9, 22)] for row in EXCITING["matches"][1:]]

    club = cut("club/viking.json")
    assert [row[0] for row in club["exciting"]["matches"]] == ["a", "c"] and club["exciting"]["ranks"] == [0, 2]
    assert len(club["performance"]["matches"]) == 1
    assert list(cut("h2h/viking.json")["matches"]) == ["brann\tviking"]

    recent = cut("careers-recent.json")
    # The rating before the season's first match stays, so that match's change can be told.
    assert recent["recent"] == "2026-03-14" and recent["teams"][0]["points"] == [["2025-10-01", 1450], ["2026-03-14", 1460], ["2026-05-01", 1500]]
    assert "seasons" not in recent["teams"][0]
    assert cut("next-2027.json") == {"eliteserien": {"league": {"season": 2027}, "table": [1]}} and cut("next-2028.json") is None
    assert cut("report-2026.json") is None


def test_every_slice_is_written_beside_the_files(tmp_path):
    for name, payload in FILES.items():
        (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")
    assert slices.write_slices(tmp_path) == 14
    for name in ("match/2026/m2.json", "club/molde.json", "h2h/brann.json", "exciting-2025.json", "next-2027.json"):
        assert (tmp_path / name).exists(), name


def test_a_split_report_loses_nothing():
    report = {"eliteserien": {"table": [1], "history": {"teams": []}, "rerate": None}}
    lite, more = slices.split_report(report)
    assert lite == {"eliteserien": {"table": [1]}} and more == {"eliteserien": {"rerate": None, "history": {"teams": []}}}
