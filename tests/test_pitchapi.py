"""Offline unit tests for PitchAPI client, parsers, and incremental updaters."""

import json
from datetime import datetime, timedelta, timezone

from elitetracker.normalize.matches import Match
from elitetracker.sources import pitchapi
from elitetracker.sources.fotmob import load_red_cards, load_referees, load_shots, load_xg


def _match(mid="5105001", home="Tromsø", away="Start", played=False, kickoff="2026-12-06T16:00:00Z", hg=None, ag=None):
    return Match(
        match_id=mid,
        date=kickoff[:10],
        time="17:00",
        home=home,
        away=away,
        home_goals=hg,
        away_goals=ag,
        played=played,
        kickoff_utc=kickoff,
        round=29,
        home_id="8608",
        away_id="9919",
    )


def _sample_bundle():
    return {
        "match": {
            "id": "m_3D7DUT",
            "home_team": {"id": "t_home", "name": "Tromsø"},
            "away_team": {"id": "t_away", "name": "Start"},
            "referee": "Tore Hansen",
            "round_name": "29",
        },
        "shots": {
            "periods": [
                {
                    "period": "FirstHalf",
                    "shots": [
                        {
                            "minute": 12,
                            "team_id": "t_home",
                            "x": 94.0,
                            "y": 34.0,
                            "expected_goals": 0.79,
                            "expected_goals_on_target": 0.91,
                            "event_type": "Goal",
                            "situation": "Penalty",
                            "shot_type": "RightFoot",
                            "is_on_target": True,
                            "is_own_goal": False,
                            "player": {"id": "p_1", "name": "Home Striker"},
                        },
                        {
                            "minute": 40,
                            "team_id": "t_away",
                            "x": 85.2,
                            "y": 40.1,
                            "expected_goals": 0.14,
                            "expected_goals_on_target": None,
                            "event_type": "Miss",
                            "situation": "RegularPlay",
                            "shot_type": "Header",
                            "is_on_target": False,
                            "is_own_goal": False,
                            "player": {"id": "p_2", "name": "Away Mid"},
                        },
                    ],
                },
                {
                    "period": "SecondHalf",
                    "shots": [
                        {
                            "minute": 70,
                            "team_id": "t_home",
                            "x": 97.5,
                            "y": 36.2,
                            "expected_goals": 0.31,
                            "expected_goals_on_target": 0.45,
                            "event_type": "AttemptSaved",
                            "situation": "FromCorner",
                            "shot_type": "LeftFoot",
                            "is_on_target": True,
                            "is_own_goal": False,
                            "player": {"id": "p_1", "name": "Home Striker"},
                        }
                    ],
                },
            ]
        },
        "events": {
            "events": [
                {"event_type": "yellowcard", "minute": 15, "team_id": "t_home", "player": {"id": "p_1"}},
                # Second yellow emitted as both yellowcard and redcard at same minute+player:
                {"event_type": "yellowcard", "minute": 62, "team_id": "t_away", "player": {"id": "p_2"}},
                {"event_type": "redcard", "minute": 62, "team_id": "t_away", "player": {"id": "p_2"}},
                {"event_type": "yellowcard", "minute": 80, "team_id": "t_away", "player": {"id": "p_3"}},
            ]
        },
        "stats": {
            "periods": [
                {
                    "period": "All",
                    "groups": [
                        {
                            "group_name": "Discipline",
                            "items": [
                                {"key": "fouls", "home": "9", "away": "14"},
                                {"key": "yellow_cards", "home": "1", "away": "1"},
                                {"key": "red_cards", "home": "0", "away": "1"},
                            ],
                        },
                        {
                            "group_name": "Top stats",
                            "items": [
                                {"key": "BallPossesion", "home": "62", "away": "38"},
                                {"key": "ShotsOnTarget", "home": "2", "away": "0"},
                                {"key": "big_chance", "home": "2", "away": "0"},
                                {"key": "corners", "home": "6", "away": "3"},
                                {"key": "accurate_passes", "home": "548 (85%)", "away": "301 (76%)"},
                            ],
                        },
                    ],
                }
            ]
        },
        "momentum": {
            "points": [
                {"minute": 0, "value": 0},
                {"minute": 1, "value": -22},
                {"minute": 90.5, "value": 47},
            ]
        },
        "advanced": {
            "teams": [
                {
                    "team": {"id": "t_home", "name": "Tromsø"},
                    "actions": 932,
                    "possession_value": {"xt_total": 1.9236, "vaep_total": 4.2702, "vaep_offensive": 4.3143, "vaep_defensive": -0.0441, "pv_total": 4.1798},
                    "defending": {"ppda": 19.62, "high_turnovers": 12, "counterpress_regains_5s": 8},
                    "territory": {"field_tilt": 68.0, "possession_pct": 61.9, "final_third_entries": 76, "box_entries": 25},
                    "passing": {"progressive_passes": 71, "passes_into_box": 24},
                    "carrying": {"progressive_carries": 15},
                    "creation": {"sca": 45, "gca": 7, "xag": 2.3403},
                    "tempo": {"passes_per_sequence": 4.7, "direct_speed": 1.74, "buildup_attacks": 8, "direct_attacks": 9},
                },
                {
                    "team": {"id": "t_away", "name": "Start"},
                    "actions": 540,
                    "possession_value": {"xt_total": 0.45, "vaep_total": -0.12, "vaep_offensive": 0.3, "vaep_defensive": -0.42, "pv_total": 0.1},
                    "defending": {"ppda": 24.1, "high_turnovers": 4, "counterpress_regains_5s": 2},
                    "territory": {"field_tilt": 32.0, "possession_pct": 38.1, "final_third_entries": 31, "box_entries": 8},
                    "passing": {"progressive_passes": 28, "passes_into_box": 7},
                    "carrying": {"progressive_carries": 6},
                    "creation": {"sca": 11, "gca": 0, "xag": 0.3},
                    "tempo": {"passes_per_sequence": 3.1, "direct_speed": 2.1, "buildup_attacks": 3, "direct_attacks": 6},
                },
            ]
        },
        "lineups": {
            "home": {
                "formation": "3-5-2",
                "confirmed": True,
                "coach": {"name": "Jørgen Vik"},
                "starters": [{"player_id": "p_1", "name": "Home Striker", "position_id": 105, "shirt_number": "9"}],
                "subs": [{"player_id": "p_sub", "name": "Bench Guy", "position_id": 2, "shirt_number": "14"}],
            },
            "away": {
                "formation": "4-3-3",
                "confirmed": True,
                "coach": {"name": "Away Coach"},
                "starters": [{"player_id": "p_2", "name": "Away Mid", "position_id": 75, "shirt_number": "8"}],
                "subs": [],
            },
        },
        "players": [
            {
                "player": {"id": "p_1", "name": "Home Striker"},
                "stats": [
                    {
                        "key": "top_stats",
                        "stats": {
                            "Rating": {"key": "rating_title", "stat": {"type": "double", "value": 8.4}},
                            "Minutes": {"key": "minutes_played", "stat": {"type": "integer", "value": 90}},
                            "Goals": {"key": "goals", "stat": {"type": "integer", "value": 1}},
                            "Assists": {"key": "assists", "stat": {"type": "integer", "value": 0}},
                            "xG": {"key": "expected_goals", "stat": {"type": "double", "value": 1.1}},
                            "xA": {"key": "expected_assists", "stat": {"type": "double", "value": 0.12}},
                        },
                    }
                ],
            }
        ],
        "advanced_players": {
            "players": [
                {
                    "player": {"id": "p_1", "name": "Home Striker"},
                    "minutes_played": 90,
                    "possession_value": {"vaep_total": 1.0827, "xt_total": 0.049},
                }
            ]
        },
    }


def test_api_key_respects_env_and_skips_dotenv_in_pytest(monkeypatch, tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("PITCH_API_KEY=from_file\n", encoding="utf-8")
    monkeypatch.delenv("PITCH_API_KEY", raising=False)
    monkeypatch.delenv("PITCHAPI_API_KEY", raising=False)
    # Under pytest, .env must not be read automatically
    assert pitchapi.api_key(dotenv) is None
    monkeypatch.setenv("PITCH_API_KEY", "pk_test_123")
    assert pitchapi.api_key(dotenv) == "pk_test_123"
    # Empty string explicitly disables PitchAPI
    monkeypatch.setenv("PITCH_API_KEY", "")
    assert pitchapi.api_key(dotenv) is None


def test_apply_results_updates_scores_awarded_and_flags_missing_overdue():
    m1 = _match("1", "Tromsø", "Start", played=False, kickoff="2026-12-06T16:00:00Z")
    m2 = _match("2", "Brann", "Molde", played=False, kickoff="2026-12-06T16:00:00Z")
    m3 = _match("3", "Viking", "KFUM", played=False, kickoff="2026-12-13T16:00:00Z")
    pitch_ms = [
        {"id": "m_1", "status": "awarded", "time_utc": "2026-12-06T16:00:00Z", "home_team": {"name": "Tromsø"}, "away_team": {"name": "Start"}, "score_home": 3, "score_away": 0},
        {"id": "m_3", "status": "not_started", "time_utc": "2026-12-13T18:00:00Z", "home_team": {"name": "Viking"}, "away_team": {"name": "KFUM"}, "score_home": None, "score_away": None},
    ]
    updated, newly, missing = pitchapi.apply_results(
        [m1, m2, m3],
        pitch_ms,
        is_overdue=lambda m: m.match_id in ("1", "2"),
    )
    by_id = {m.match_id: m for m in updated}
    assert newly == 1
    assert by_id["1"].played and (by_id["1"].home_goals, by_id["1"].away_goals) == (3, 0)
    assert by_id["1"].round == 29 and by_id["1"].home_id == "8608"
    assert by_id["3"].time == "19:00"  # 18:00 UTC -> 19:00 Europe/Oslo in December
    assert [m.match_id for m in missing] == ["2"]


def test_parsers_match_fotmob_schemas_and_dedupe_second_yellow():
    b = _sample_bundle()
    assert pitchapi.parse_xg_details("t_home", b["shots"], b["events"]) == (1.1, 0.14, 1.36, 0.0, 0.31, 0.14, 62)
    assert pitchapi.parse_reds("t_home", b["events"]) == [[62, 1]]
    assert pitchapi.parse_shots("t_home", b["shots"]) == [
        [12, 0, 0.79, 1, 0],
        [40, 1, 0.14, 0, 0],
        [70, 0, 0.31, 0, 0],
    ]
    ref = pitchapi.parse_referee(b["match"], b["shots"], b["events"], b["stats"])
    assert ref == {
        "referee": "Tore Hansen",
        "yellow": [1, 1],
        "red": [0, 1],
        "fouls": [9, 14],
        "penalties": [1, 0],
        # Second yellow at 62' for p_2 must appear once as "R", not "Y" + "R"
        "cards_at": [[15, 0, "Y"], [62, 1, "R"], [80, 1, "Y"]],
    }


def test_parse_match_extras_and_lineups():
    b = _sample_bundle()
    extras = pitchapi.parse_match_extras(
        "t_home",
        shots_data=b["shots"],
        stats_data=b["stats"],
        momentum_data=b["momentum"],
        advanced_data=b["advanced"],
    )
    assert extras["momentum"] == [[0, 0], [1, -22], [90.5, 47]]
    assert len(extras["shots"]) == 3
    assert extras["shots"][0][-1] == "Home Striker"
    assert extras["stats"]["possession"] == [62, 38]
    assert extras["stats"]["accurate_passes"] == [548, 301]
    assert extras["advanced"]["ppda"] == [19.62, 24.1]
    assert extras["advanced"]["xt"] == [1.9236, 0.45]

    # Graceful when /advanced is unavailable (None)
    extras_no_adv = pitchapi.parse_match_extras("t_home", momentum_data=b["momentum"], advanced_data=None)
    assert "momentum" in extras_no_adv and "advanced" not in extras_no_adv

    lin = pitchapi.parse_lineups(b["lineups"], b["players"], b["advanced_players"])
    assert lin["home"]["formation"] == "3-5-2"
    assert lin["home"]["coach"] == "Jørgen Vik"
    assert lin["home"]["starters"][0] == ["p_1", "Home Striker", 105, "9", 8.4, 90, 1, 0, 1.1, 0.12, 1.0827, 0.049]
    assert lin["home"]["subs"][0][0] == "p_sub"


def test_update_eliteserien_details_writes_all_files_and_skips_missing(tmp_path, capsys):
    now = datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc)
    m_ok = _match("5105001", "Tromsø", "Start", played=True, kickoff="2026-12-06T16:00:00Z", hg=2, ag=0)
    m_missing = _match("5105002", "Brann", "Molde", played=True, kickoff="2026-12-06T16:00:00Z", hg=1, ag=1)
    season_ms = [
        {"id": "m_3D7DUT", "status": "finished", "home_team": {"id": "t_home", "name": "Tromsø"}, "away_team": {"id": "t_away", "name": "Start"}},
    ]
    calls = []
    added = pitchapi.update_eliteserien_details(
        [m_ok, m_missing],
        2026,
        data_dir=tmp_path,
        now=now,
        delay=0,
        season_matches=season_ms,
        fetch_bundle=lambda pid: (calls.append(pid), _sample_bundle())[1],
    )
    assert added == 1 and calls == ["m_3D7DUT"]
    out = capsys.readouterr().out
    assert "[latency] 5105001 (Tromsø-Start) +150m via PitchAPI: xg=1.10-0.14 ready=[shots,momentum,advanced,lineups]" in out
    assert "[latency] 5105002 (Brann-Molde) +150m: PitchAPI not ready (status=missing), leaving for FotMob" in out
    assert "5105001" in load_xg(tmp_path / "xg.json")["matches"]
    assert "5105001" in load_xg(tmp_path / "xg.json")["pending"]
    assert "5105002" not in load_xg(tmp_path / "xg.json")["matches"]  # left for FotMob fallback
    assert "5105001" in load_shots(tmp_path / "shots.json")["matches"]
    assert load_red_cards(tmp_path / "red_cards.json")["5105001"] == [[62, 1]]
    assert load_referees(tmp_path / "referees.json")["matches"]["5105001"]["referee"] == "Tore Hansen"
    assert "5105001" in pitchapi.load_match_extras(tmp_path / "match_extras.json")["matches"]
    assert "5105001" in pitchapi.load_lineups(tmp_path / "lineups.json")["matches"]

    # Immediate rerun before +3h refetch window makes 0 calls
    calls.clear()
    assert pitchapi.update_eliteserien_details(
        [m_ok], 2026, data_dir=tmp_path, now=now + timedelta(hours=1), delay=0,
        season_matches=season_ms, fetch_bundle=lambda pid: (calls.append(pid), _sample_bundle())[1],
    ) == 0
    assert calls == []

    # +3h refetch logs old -> new xG
    assert pitchapi.update_eliteserien_details(
        [m_ok], 2026, data_dir=tmp_path, now=now + timedelta(hours=3), delay=0,
        season_matches=season_ms, fetch_bundle=lambda pid: _sample_bundle(),
    ) == 1
    assert "xg=1.10-0.14 -> 1.10-0.14" in capsys.readouterr().out


def test_upcoming_referee_fetcher_uses_pitchapi_and_falls_back_to_fotmob():
    m1 = _match("1", "Tromsø", "Start", played=False)
    m2 = _match("2", "Brann", "Molde", played=False)
    season_ms = [{"id": "m_1", "home_team": {"name": "Tromsø"}, "away_team": {"name": "Start"}}]
    fb_calls = []

    def fallback(mid):
        fb_calls.append(mid)
        return {"content": {"matchFacts": {"infoBox": {"Referee": {"text": "Fallback Ref"}}}}}

    fetcher = pitchapi.upcoming_referee_fetcher(
        [m1, m2],
        2026,
        key="k",
        season_matches=season_ms,
        fotmob_fallback=fallback,
        fetch_match=lambda pid: {"referee": "Pitch Ref"},
    )
    assert fetcher("1")["content"]["matchFacts"]["infoBox"]["Referee"]["text"] == "Pitch Ref"
    assert fb_calls == []
    # m2 is absent from PitchAPI -> falls back to FotMob
    assert fetcher("2")["content"]["matchFacts"]["infoBox"]["Referee"]["text"] == "Fallback Ref"
    assert fb_calls == ["2"]


def test_momentum_drama_and_club_coaches_diacritic_dedupe():
    from elitetracker.model.career import SeasonSlice
    from elitetracker.model.excitement import momentum_drama_score
    from elitetracker.pipeline import club_coaches

    # Quiet flat momentum vs volatile flipping momentum
    quiet = [[i, 5] for i in range(90)]
    wild = [[i, 60 if i % 4 < 2 else -60] for i in range(90)]
    assert momentum_drama_score(quiet) < momentum_drama_score(wild)
    assert momentum_drama_score([]) is None

    # Diacritic variant ("Azar Karadas" vs "Azar Karadaş") must not emit a coaching change
    m1 = _match("1", "Start", "Tromsø", played=True, kickoff="2026-03-15T16:00:00Z", hg=1, ag=0)
    m2 = _match("2", "Start", "Tromsø", played=True, kickoff="2026-04-15T16:00:00Z", hg=2, ag=1)
    m3 = _match("3", "Start", "Tromsø", played=True, kickoff="2026-05-15T16:00:00Z", hg=0, ag=1)
    sl = SeasonSlice(2026, "eliteserien", "Eliteserien", [m1, m2, m3])
    lin = {
        "1": {"home": {"coach": "Azar Karadas"}, "away": {"coach": "Jørgen Vik"}},
        "2": {"home": {"coach": "Azar Karadaş"}, "away": {"coach": "Jørgen Vik"}},
        "3": {"home": {"coach": "New Coach"}, "away": {"coach": "Jørgen Vik"}},
    }
    coaches = club_coaches([sl], lin)
    assert coaches["8608"] == [["2026-03-15", "Azar Karadas"], ["2026-05-15", "New Coach"]]
    assert coaches["9919"] == [["2026-03-15", "Jørgen Vik"]]



def test_parse_lineups_enrichment_from_events_and_player_stats():
    b = _sample_bundle()
    b["lineups"]["home"]["starters"][0].update({"is_captain": True, "pitch_x": 0.8, "pitch_y": 0.5})
    b["lineups"]["home"]["subs"][0].update({"pitch_x": 0, "pitch_y": 0})
    b["players"][0]["stats"].append({
        "key": "duels",
        "stats": {
            "Duels won": {"key": "duel_won", "stat": {"value": 5}},
            "Aerials": {"key": "aerials_won", "stat": {"value": 1, "total": 4}},
            "Unknown": {"key": "not_kept", "stat": {"value": 9}},
        },
    })
    events = {"events": [
        {"event_type": "goal", "minute": 12, "minute_added": 0, "player": {"id": "p_1"}, "is_own_goal": False, "is_penalty": True},
        {"event_type": "yellowcard", "minute": 45, "minute_added": 2, "player": {"id": "p_1"}},
        {"event_type": "substitution", "minute": 70, "minute_added": 0, "player": {"id": "p_1"}, "sub_in_player": {"id": "p_sub"}},
        {"event_type": "goal", "minute": 80, "player": {"id": "p_2"}, "is_own_goal": True},
    ]}
    lin = pitchapi.parse_lineups(b["lineups"], b["players"], b["advanced_players"], events)
    assert lin["v"] == pitchapi.LINEUPS_FORMAT
    striker = lin["home"]["starters"][0]
    assert striker[:12] == ["p_1", "Home Striker", 105, "9", 8.4, 90, 1, 0, 1.1, 0.12, 1.0827, 0.049]
    assert striker[12] == {
        "c": 1, "xy": [0.8, 0.5], "g": ["12"], "pen": ["12"], "y": ["45+2"], "off": "70", "for": "p_sub",
        "s": {"dw": 5, "aer": [1, 4]},
    }
    assert lin["home"]["subs"][0][12] == {"on": "70", "for": "p_1"}
    assert lin["away"]["starters"][0][12] == {"og": ["80"]}

    # Without /events the rows keep the old 12-field shape and no format marker.
    plain = pitchapi.parse_lineups(b["lineups"], b["players"], b["advanced_players"])
    assert "v" not in plain and len(plain["home"]["starters"][0]) == 12


def test_player_events_drop_a_goal_repeated_with_the_same_score():
    # /events can list one goal twice, a minute apart, both with the score before it.
    events = {"events": [
        {"event_type": "goal", "minute": 61, "player": {"id": "p_og"}, "score_home": 0, "score_away": 0, "is_own_goal": True},
        {"event_type": "goal", "minute": 90, "minute_added": 3, "player": {"id": "p_9"}, "score_home": 1, "score_away": 0},
        {"event_type": "goal", "minute": 90, "minute_added": 4, "player": {"id": "p_9"}, "score_home": 1, "score_away": 0},
        # A real brace a minute apart has a new score each time.
        {"event_type": "goal", "minute": 10, "player": {"id": "p_7"}, "score_home": 2, "score_away": 0},
        {"event_type": "goal", "minute": 11, "player": {"id": "p_7"}, "score_home": 3, "score_away": 0},
    ]}
    ev = pitchapi._player_events(events)
    assert ev["p_9"] == {"g": ["90+3"]}
    assert ev["p_og"] == {"og": ["61"]}
    assert ev["p_7"] == {"g": ["10", "11"]}


def test_update_player_info_fetches_only_missing_players(tmp_path):
    lineups = {"matches": {"1": {"home": {"starters": [["p_1", "A"]], "subs": [["p_2", "B"]]}, "away": {"starters": [["p_3", "C"]], "subs": []}}}, "none": []}
    lin_path = tmp_path / "lineups.json"
    pitchapi.save_lineups(lineups, lin_path)
    info_path = tmp_path / "player_info.json"
    info_path.write_text('{"p_1":["A. One","NOR"]}\n', encoding="utf-8")
    asked = []

    def fetch(pid):
        asked.append(pid)
        return {"id": pid, "name": pid.upper(), "short_name": None, "country_code": "SWE"}

    added = pitchapi.update_player_info(key="k", lineups_path=lin_path, info_path=info_path, delay=0, fetch=fetch)
    assert added == 2 and asked == ["p_2", "p_3"]
    assert json.loads(info_path.read_text(encoding="utf-8")) == {"p_1": ["A. One", "NOR"], "p_2": ["P_2", "SWE"], "p_3": ["P_3", "SWE"]}
    assert b"\r\n" not in info_path.read_bytes()
