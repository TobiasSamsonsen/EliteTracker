"""Tests for shot-by-shot (WPA) luck, shot parsing, and luck-shots.json."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from elitetracker.api.server import data_payload
from elitetracker.model.luck import (
    LUCK_FINISHING,
    MAX_SHOT_XG,
    T_END,
    ep_tables,
    luck_shots_payload,
    shot_clock,
    wpa_usual_points,
)
from elitetracker.normalize.matches import Match
from elitetracker.public_ids import match_public_id
from elitetracker.sources.fotmob import (
    SHOTS_PATH,
    load_shots,
    parse_match_shots,
    save_shots,
    update_xg,
)


def _sample_payload() -> dict:
    return {
        "general": {"homeTeam": {"id": "8402"}},
        "content": {
            "shotmap": {
                "shots": [
                    {"min": 45, "isHome": True, "expectedGoals": 0.12345, "eventType": "Miss", "isOwnGoal": False},
                    {"min": 12, "teamId": 8402, "expectedGoals": 0.45, "eventType": "Goal", "isOwnGoal": False},
                    {"min": 45, "isHome": False, "expectedGoals": 0.0, "eventType": "Goal", "isOwnGoal": True},
                    {"min": 90, "isHome": False, "expectedGoals": 0.79, "eventType": "Miss", "isOwnGoal": False},
                ]
            },
            "matchFacts": {"events": {"events": []}},
        },
    }


def test_parse_match_shots_normal_own_goal_and_stable_sort() -> None:
    parsed = parse_match_shots(_sample_payload())
    assert parsed == [
        [12, 0, 0.45, 1, 0],
        [45, 0, 0.1235, 0, 0],
        [45, 1, 0.0, 1, 1],
        [90, 1, 0.79, 0, 0],
    ]
    assert parse_match_shots({"content": {"shotmap": {"shots": []}}}) is None
    assert parse_match_shots({}) is None


def test_update_xg_piggybacks_shots_without_extra_fetch(tmp_path: Path) -> None:
    xg_path = tmp_path / "xg.json"
    shots_path = tmp_path / SHOTS_PATH.name
    match = Match(
        match_id="999001",
        date="2026-05-01",
        time="18:00",
        home="Bodø/Glimt",
        away="Viking",
        home_id="8402",
        away_id="8478",
        home_goals=2,
        away_goals=0,
        played=True,
    )
    calls: list[str] = []

    def fake_payload(mid: str) -> dict:
        calls.append(mid)
        return _sample_payload()

    with patch("elitetracker.sources.fotmob.fetch_match_payload", side_effect=fake_payload):
        added = update_xg([match], path=xg_path, delay=0.0)

    assert added == 1
    assert calls == ["999001"]
    saved = load_shots(shots_path)
    assert "999001" in saved["matches"]
    assert len(saved["matches"]["999001"]) == 4


def test_shot_clock_spreads_stoppage_time_in_order() -> None:
    shots = [
        [10, 0, 0.1, 0, 0],
        [45, 0, 0.2, 0, 0],
        [45, 1, 0.3, 0, 0],
        [60, 1, 0.1, 0, 0],
        [90, 0, 0.4, 1, 0],
        [90, 1, 0.5, 0, 0],
    ]
    times = shot_clock(shots)
    assert times[0] == 10.0
    assert 45.0 < times[1] < times[2] < 48.0
    assert times[3] == 62.0
    assert 92.0 < times[4] < times[5] < T_END


def test_wpa_usual_points_own_goal_clamp_and_awarded_match() -> None:
    # Single 90' away own goal -> home wins 1-0 on pitch; own goal has x=0 so
    # home luck is positive and usual points stay strictly below 3.
    og_shots = [[90, 1, 0.0, 1, 1]]
    uh, ua = wpa_usual_points(og_shots, 1.0, 1.0)
    assert 0.0 < uh < 2.0
    assert 0.0 < ua < 2.0

    # Clamping: huge scale should clamp shot xG to MAX_SHOT_XG (0.97), not > 1.
    big_shots = [[85, 0, 0.80, 0, 0]]
    uh_clamped, _ = wpa_usual_points(big_shots, 1.0, 1.0, scale=(2.0, 1.0))
    uh_exact, _ = wpa_usual_points([[85, 0, MAX_SHOT_XG, 0, 0]], 2.0, 1.0, scale=(1.0, 1.0))
    assert uh_clamped == pytest.approx(uh_exact, abs=1e-9)

    # Awarded match (like 4695581): 3-3 on pitch -> pitch_points = (1, 1),
    # so usual points stay in [0, 3] regardless of official 3-0 score.
    draw_shots = [
        [20, 0, 0.5, 1, 0], [30, 1, 0.5, 1, 0],
        [50, 0, 0.5, 1, 0], [60, 1, 0.5, 1, 0],
        [75, 0, 0.5, 1, 0], [85, 1, 0.5, 1, 0],
    ]
    uh_d, ua_d = wpa_usual_points(draw_shots, 1.5, 1.5)
    assert 0.0 <= uh_d <= 3.0 and 0.0 <= ua_d <= 3.0


def test_luck_shots_payload_and_server_route(tmp_path: Path) -> None:
    norm = tmp_path / "normalized"
    norm.mkdir()
    # Two seasons: 2024 establishes finishing prior, 2025 uses it.
    m24 = [
        {
            "match_id": "1001", "date": "2024-04-01", "time": "18:00",
            "home": "Bodø/Glimt", "away": "Viking", "home_id": "8402", "away_id": "8478",
            "home_goals": 3, "away_goals": 0, "played": True,
        }
    ]
    m25 = [
        {
            "match_id": "2001", "date": "2025-04-01", "time": "18:00",
            "home": "Bodø/Glimt", "away": "Viking", "home_id": "8402", "away_id": "8478",
            "home_goals": 1, "away_goals": 0, "played": True,
        },
        {
            "match_id": "2002", "date": "2025-04-08", "time": "18:00",
            "home": "Brann", "away": "Viking", "home_id": "8468", "away_id": "8478",
            "home_goals": 0, "away_goals": 0, "played": True,
        },
    ]
    (norm / "eliteserien_2024_matches.json").write_text(json.dumps(m24), encoding="utf-8")
    (norm / "obosligaen_2024_matches.json").write_text("[]", encoding="utf-8")
    (norm / "eliteserien_2025_matches.json").write_text(json.dumps(m25), encoding="utf-8")
    (norm / "obosligaen_2025_matches.json").write_text("[]", encoding="utf-8")
    (tmp_path / "xg.json").write_text(
        json.dumps({"matches": {"1001": [1.5, 1.0], "2001": [1.2, 0.8], "2002": [0.9, 0.9]}, "none": []}),
        encoding="utf-8",
    )
    save_shots(
        {
            "matches": {
                "1001": [[15, 0, 0.5, 1, 0], [40, 0, 0.5, 1, 0], [70, 0, 0.5, 1, 0]],
                "2001": [[55, 0, 0.4, 1, 0], [80, 1, 0.4, 0, 0]],
                "2002": [[30, 0, 0.3, 0, 0], [60, 1, 0.3, 0, 0]],
            },
            "none": [],
        },
        tmp_path / SHOTS_PATH.name,
    )

    payload = luck_shots_payload(norm)
    assert set(payload["matches"]) == {"1001", "2001", "2002"}
    assert "swings" in payload
    for mid, sw_list in payload["swings"].items():
        assert mid in payload["matches"]
        assert 1 <= len(sw_list) <= 3
        for item in sw_list:
            assert len(item) == 6
            assert item[1] in (0, 1)
            assert abs(item[5]) >= 0.45
    for vals in payload["matches"].values():
        assert len(vals) == 4
        assert all(0.0 <= v <= 3.0 for v in vals)
    # 2024 has no prior season -> plain == scaled
    assert payload["matches"]["1001"][:2] == payload["matches"]["1001"][2:]
    # 2025 match 2002 has Brann (new, scale 1) and Viking (0 goals in 2024 -> skipped from prior -> scale 1)
    assert payload["matches"]["2002"][:2] == payload["matches"]["2002"][2:]

    srv_payload, status = data_payload(norm, "luck-shots.json")
    assert status == 200
    assert srv_payload == payload
    assert match_public_id("2001") != "2001"
