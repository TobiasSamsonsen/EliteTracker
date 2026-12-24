"""Tests for Match of the Week V3 excitement scoring and all-time exciting matches."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from elitetracker.model.excitement import (
    RIVALRY,
    card_drama,
    comeback_scores,
    events_inputs,
    goal_moment,
    exciting_matches_payload,
    match_shot_drama,
    missing_fill,
    missing_momentum_baseline,
    moment_score,
    momentum_drama_score,
    rivalry,
    score_historical_match,
    screamer_score,
)
from elitetracker.model.probabilities import MatchProbabilities
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import _results_payload
from elitetracker.public_ids import TEAM_SLUGS, publish

REPO = Path(__file__).resolve().parents[1]


def _flat_grid(p_each: float = 1.0 / 81.0) -> list[list[float]]:
    return [[p_each for _ in range(9)] for _ in range(9)]


def test_rivalry_matches_frontend_helpers_and_resolves_fotmob_ids():
    js = (REPO / "public" / "app" / "helpers.js").read_text(encoding="utf-8")
    js_pairs = {
        tuple(m.group(1).split("|")): float(m.group(2))
        for m in re.finditer(r"\['([a-z0-9-]+\|[a-z0-9-]+)',\s*([0-9.]+)\]", js)
    }
    assert js_pairs == RIVALRY
    assert rivalry("lillestrom", "valerenga") == 1.0
    assert rivalry("valerenga", "lillestrom") == 1.0
    # Raw FotMob IDs resolve through TEAM_SLUGS
    lsk_id = next(k for k, v in TEAM_SLUGS.items() if v == "lillestrom")
    vif_id = next(k for k, v in TEAM_SLUGS.items() if v == "valerenga")
    assert rivalry(lsk_id, vif_id) == 1.0
    assert rivalry("tromso", "viking") == 0.0


def test_match_shot_drama_excludes_own_goals_and_scores_screamers():
    shots = [
        [20, 0, 0.0, 1, 1],     # own goal (must be ignored for screamers)
        [35, 0, 0.035, 1, 0],   # low-xG screamer
        [89, 1, 0.05, 1, 0],    # late low-xG winner
        [90, 0, 0.55, 0, 0],    # late miss
    ]
    res = match_shot_drama(shots, (1.4, 1.2))
    assert res is not None
    shot_swing, low_xg, cb = res
    assert shot_swing > 0.45
    assert low_xg == [0.035]  # 0.05 is not under SCREAMER_XG
    assert cb > 0.0
    assert match_shot_drama([], (1.0, 1.0)) is None
    assert match_shot_drama(shots, None) is None


def test_comeback_scores_distinguish_deficits_equalisers_and_turns():
    def goals(*sides):
        return [[10 * (i + 1), s, 0.2, 1, 0] for i, s in enumerate(sides)]

    # 0-1 -> 1-1: single equaliser only (small)
    n11, h11, a11 = comeback_scores(goals(1, 0))
    assert n11 == 0.05 and h11 == 0.05 and a11 == 0.0

    # 0-3 -> 4-3: huge 3-goal comeback win
    n03_43, h03_43, a03_43 = comeback_scores(goals(1, 1, 1, 0, 0, 0, 0))
    assert n03_43 == 0.99 and h03_43 == 0.99 and a03_43 == 0.0

    # 4-3 where max deficit was only 0 (home never trailed): much lower than 0-3 -> 4-3
    n43_0, _, _ = comeback_scores(goals(0, 1, 0, 1, 0, 1, 0))
    assert n43_0 == 0.15 and n43_0 < n03_43

    # 1-0 -> 1-2 -> 3-2 (2 turns + comeback win) beats 0-3 -> 3-3 (draw) thanks to winner bonus
    n12_32, _, _ = comeback_scores(goals(0, 1, 1, 0, 0))
    n03_33, h03_33, a03_33 = comeback_scores(goals(1, 1, 1, 0, 0, 0))
    assert n12_32 == 0.56 and n03_33 == 0.53
    assert n12_32 > n03_33
    assert h03_33 == 0.53 and a03_33 == 0.0

    # 2-0 -> 2-2 -> 3-2: mid-match 2-goal comeback erased to level gets partial credit
    n_mid, h_mid, a_mid = comeback_scores(goals(0, 0, 1, 1, 0))
    assert n_mid == 0.17 and a_mid == 0.17 and h_mid == 0.0


def test_score_historical_match_draw_neutral_and_team_positive():
    even_probs = MatchProbabilities(home_win=0.38, draw=0.26, away_win=0.36)
    fav_probs = MatchProbabilities(home_win=0.78, draw=0.14, away_win=0.08)
    grid = _flat_grid()

    # Even draw vs heavy-favourite draw: heavy-favourite draw scores higher on shock
    even_draw, h_even, a_even = score_historical_match(1, 1, even_probs, grid, xg_pair=(1.2, 1.2), last_scorer=0)
    shock_draw, h_fav, a_dog = score_historical_match(1, 1, fav_probs, grid, xg_pair=(1.2, 1.2), last_scorer=1)
    assert shock_draw > even_draw
    # In even 1-1 where home equalised (last_scorer=0), home salvaged it (positive), away blew a 0-1 lead (None)
    assert h_even is not None and a_even is None
    # In heavy-favourite draw where underdog equalised, favourite is excluded (None) while underdog gets positive score
    assert h_fav is None
    assert a_dog is not None and a_dog > even_draw

    # Away upset: home lost -> None; away won -> positive score
    neutral_up, h_loss, a_win = score_historical_match(1, 2, fav_probs, grid, xg_pair=(1.5, 1.3))
    assert h_loss is None
    # The away club's own score takes half the crowd part (missing here: the typical crowd).
    from elitetracker.model.excitement import AWAY_CROWD_SHARE, CROWD_WEIGHT, MISSING_CROWD_BASELINE
    gap = CROWD_WEIGHT * (1 - AWAY_CROWD_SHARE) * MISSING_CROWD_BASELINE
    assert a_win is not None and abs((neutral_up - a_win) - gap) < 0.002


def test_score_historical_match_renormalises_missing_cards_and_shots():
    probs = MatchProbabilities(home_win=0.45, draw=0.25, away_win=0.30)
    grid = _flat_grid()
    no_extras, _, _ = score_historical_match(2, 2, probs, grid, xg_pair=(2.0, 2.0))
    with_quiet_extras, _, _ = score_historical_match(
        2, 2, probs, grid, xg_pair=(2.0, 2.0), cards=(1, 1, 0, 0), shot_swing=0.0, low_xg_goals=[],
    )
    with_fiery_extras, _, _ = score_historical_match(
        2, 2, probs, grid, xg_pair=(2.0, 2.0), cards=(4, 3, 1, 0), shot_swing=1.6, low_xg_goals=[0.02],
    )
    assert 0.0 <= no_extras <= 1.0
    assert with_fiery_extras > no_extras > with_quiet_extras
    assert card_drama((1, 1, 0, 0)) == 0.0
    assert card_drama((4, 3, 1, 0)) == 1.0
    assert moment_score(0.45) == 0.0 and moment_score(1.65) == 1.0
    assert screamer_score([0.015]) == 1.0 and screamer_score([0.05]) == 0.0
    assert abs(screamer_score([0.0325]) - 0.5) < 1e-9


def test_results_payload_attaches_optional_cards_and_shot_drama():
    m = Match(
        match_id="m1", date="2026-05-01", time="18:00", round=5,
        home="Viking", away="Brann", home_id="8478", away_id="8468",
        home_goals=3, away_goals=2, played=True,
    )
    plain = _results_payload([m])[0]
    assert "cards" not in plain and "shot_swing" not in plain and "low_xg_goals" not in plain

    enriched = _results_payload(
        [m],
        shots={"m1": (1.8, 1.5)},
        refs={"m1": {"referee": "Ref", "yellow": [3, 2], "red": [0, 1]}},
        raw_shots={"m1": [[15, 0, 0.04, 1, 0], [88, 0, 0.12, 1, 0]]},
    )[0]
    assert enriched["cards"] == [3, 2, 0, 1]
    assert enriched["shot_swing"] >= 0.0
    assert enriched["low_xg_goals"] == [0.04]
    assert "comeback" in enriched and enriched["comeback"] >= 0.0


def test_exciting_matches_payload_builds_and_publishes():
    root = REPO / "data" / "normalized"
    if not root.exists():
        return
    payload = exciting_matches_payload(root)
    assert payload["leagues"] == ["eliteserien", "obosligaen"]
    assert len(payload["matches"]) > 100
    # Sorted descending by neutral score
    scores = [row[9] for row in payload["matches"][:50]]
    assert scores == sorted(scores, reverse=True)
    # Publishes cleanly with public IDs
    pub = publish({"teams": payload["teams"], "matches": payload["matches"][:5]}, root)
    assert all(not str(row[5]).isdigit() for row in pub["matches"])


def test_goalless_draw_dampens_tightness_and_zeros_impossible_baselines():
    probs = MatchProbabilities(home_win=0.36, draw=0.28, away_win=0.36)
    grid = _flat_grid()
    nil_nil, _, _ = score_historical_match(0, 0, probs, grid, tension=0.5, impact_val=0.5, quality=0.5)
    two_two, _, _ = score_historical_match(2, 2, probs, grid, tension=0.5, impact_val=0.5, quality=0.5)
    assert nil_nil < two_two - 0.14
    # Without the data a clean sheet still expects no comeback, and a 0-0 no
    # screamer: the fill-ins learn what a scoreline makes impossible.
    assert missing_fill(1, 0)["comeback"] < 0.01
    assert missing_fill(0, 0)["screamer"] < 0.01 and missing_fill(0, 0)["comeback"] < 0.01


def test_a_missing_part_is_its_expected_value_given_the_parts_the_match_has():
    # Only what is missing is filled, and from the parts the match has.
    full = dict(xg_pair=(1.5, 1.4), cards=(3, 2, 0, 0), shot_swing=0.5, low_xg_goals=[], comeback=0.2)
    assert set(missing_fill(2, 1, **full)) == {"momentum"}
    assert missing_fill(2, 1, **full, momentum_drama=0.4) == {}
    assert set(missing_fill(3, 2, cards=(2, 2, 0, 0), comeback=0.5)) == {"chances", "xg_tight", "moment", "screamer",
                                                                        "momentum"}
    # A 3-3 expects more chances, cards and comeback than a 1-0 (momentum, live-weighted, need not).
    open_game, tight_win = missing_fill(3, 3), missing_fill(1, 0)
    assert all(open_game[part] > tight_win[part] for part in ("chances", "cards", "comeback", "screamer"))


def test_goal_order_and_cards_from_match_events():
    # 0-2 down, 3-2 up: a comeback; a second yellow counts once, as a red.
    entry = {"goals": [[10.0, 1], [30.0, 1], [50.0, 0], [70.0, 0], [88.0, 0]],
             "cards": [[20.0, 0, "Yellow"], [40.0, 1, "Yellow"], [60.0, 1, "YellowRed"], [65.0, 0, "Red"]]}
    cards, comeback, last = events_inputs(entry)
    assert cards == (1, 0, 1, 1)
    assert comeback[0] > 0.5 and comeback[1] > comeback[2] and last == 0
    assert events_inputs({"goals": [], "cards": [], "awarded": True}) == (None, None, None)
    assert events_inputs(None) == (None, None, None)


def test_goal_minutes_stand_in_for_the_shot_swing():
    winner, early = goal_moment([[39.0, 0], [89.0, 1], [90.01, 0]]), goal_moment([[10.0, 0], [20.0, 1], [30.0, 0]])
    assert winner > 0.7 and early < 0.2
    assert goal_moment([]) == 0.0 and goal_moment(None) is None
    assert goal_moment([[5.0, 0], [9.0, 0], [15.0, 0], [90.0, 0]]) < 0.5  # the last of a 4-0 decides nothing
    known = dict(cards=(2, 2, 0, 0), comeback=0.1)
    assert missing_fill(2, 1, **known, goal_drama=winner)["moment"] > missing_fill(2, 1, **known, goal_drama=early)["moment"] + 0.3


def test_a_goal_fest_keeps_its_hold_and_a_close_match_is_as_before():
    from elitetracker.model.excitement import GOAL_FEST_FROM, GOAL_FEST_FULL
    probs = MatchProbabilities(home_win=0.8, draw=0.12, away_win=0.08)
    score = {hg: score_historical_match(hg, 0, probs, _flat_grid())[0] for hg in (6, 7, 8, 9)}
    assert score[6] < score[7] < score[8] < score[9]
    js = (REPO / "public" / "app" / "hero-model.js").read_text(encoding="utf-8")
    assert f"const GOAL_FEST_FROM = {GOAL_FEST_FROM:.0f};" in js and f"const GOAL_FEST_FULL = {GOAL_FEST_FULL:.0f};" in js


def test_an_awarded_result_scores_as_it_was_played():
    def game(mid, hg, ag):
        return Match(match_id=mid, date="2025-11-22", time="18:00", round=29, home="Vålerenga", away="Kristiansund",
                     home_id="8007", away_id="8605", home_goals=hg, away_goals=ag, played=True)
    awarded, walkover, plain = _results_payload([game("4695581", 3, 0), game("2948710", 0, 3), game("x", 3, 3)])
    assert (awarded["home_goals"], awarded["away_goals"]) == (3, 0) and awarded["played_score"] == [3, 3]
    assert awarded["fill"] == plain["fill"]
    assert walkover["played_score"] is None and "played_score" not in plain

    root = REPO / "data" / "normalized"
    if root.exists():
        rows = {row[0]: row for row in exciting_matches_payload(root)["matches"]}
        assert "2948710" not in rows
        assert rows["4695581"][7:9] == [3, 3] and len(rows["4695581"][22]) == 6


def test_v3_live_momentum_mutual_chances_and_margin_baselines():
    # Oscillating momentum curve: 5-min alternating waves of +55 and -55
    waves_mom = [[m, 55.0 if (m // 5) % 2 == 0 else -55.0] for m in range(90)]
    close_shots = [[20, 0, 0.3, 1, 0], [50, 1, 0.3, 1, 0], [88, 0, 0.3, 1, 0]]
    blowout_shots = [[5, 0, 0.3, 1, 0], [10, 0, 0.3, 1, 0], [15, 0, 0.3, 1, 0], [20, 0, 0.3, 1, 0], [25, 0, 0.3, 1, 0]]
    close_m = momentum_drama_score(waves_mom, shots=close_shots, home_goals=2, away_goals=1)
    blowout_m = momentum_drama_score(waves_mom, shots=blowout_shots, home_goals=5, away_goals=0)
    assert close_m is not None and blowout_m is not None
    assert close_m > blowout_m + 0.4

    # Trailing late siege (m >= 75, home up 1-0, away pushing at -60) beats 3-0 late cruise
    late_mom = [[m, -60.0 if m >= 75 else 0.0] for m in range(90)]
    siege_m = momentum_drama_score(late_mom, shots=[[30, 0, 0.3, 1, 0]], home_goals=1, away_goals=0)
    cruise_m = momentum_drama_score(late_mom, shots=blowout_shots[:3], home_goals=3, away_goals=0)
    assert siege_m > cruise_m

    # Sterile 0-0 (low xG) is damped relative to an open high-xG 0-0
    sterile_00 = momentum_drama_score(waves_mom, shots=[], home_goals=0, away_goals=0, xg_pair=(0.5, 0.4))
    open_00 = momentum_drama_score(waves_mom, shots=[], home_goals=0, away_goals=0, xg_pair=(1.8, 1.5))
    assert open_00 > sterile_00 + 0.2

    # Margin-aware neutral baselines
    assert missing_momentum_baseline(0, 0) == 0.45
    assert missing_momentum_baseline(2, 1) == 0.55
    assert missing_momentum_baseline(2, 0) == 0.36
    assert missing_momentum_baseline(4, 0) == 0.20

    # Mutual-xG chances cleanup: balanced 2.0-2.0 beats one-sided 3.9-0.1 at identical scoreline & total xG
    probs = MatchProbabilities(home_win=0.40, draw=0.28, away_win=0.32)
    grid = _flat_grid()
    balanced, _, _ = score_historical_match(2, 1, probs, grid, xg_pair=(2.0, 2.0), momentum_drama=0.5)
    onesided, _, _ = score_historical_match(2, 1, probs, grid, xg_pair=(3.9, 0.1), momentum_drama=0.5)
    assert balanced > onesided

    # Explicit momentum_drama moves the score either side of its expected value when missing
    rest = dict(xg_pair=(1.5, 1.4), cards=(3, 2, 0, 0), shot_swing=0.5, low_xg_goals=[], comeback=0.2)
    high_mom, _, _ = score_historical_match(2, 1, probs, grid, **rest, momentum_drama=0.9)
    none_mom, _, _ = score_historical_match(2, 1, probs, grid, **rest, momentum_drama=None)
    low_mom, _, _ = score_historical_match(2, 1, probs, grid, **rest, momentum_drama=0.1)
    assert high_mom > none_mom > low_mom


def test_a_medal_is_a_race_only_where_no_band_line_sits():
    from elitetracker.model.excitement import STAKE_TONE_WEIGHT as weight
    from elitetracker.pipeline import LEAGUE_SPECS, bands_for, medal_bands

    def medals(season, slug="eliteserien"):
        return [b.label for b in medal_bands(slug, bands_for(LEAGUE_SPECS[slug], season))]
    assert medals(2019) == ["Silver"]             # 2nd and 3rd share the Europa League; 4th gets nothing
    assert medals(2020) == ["Silver", "Bronze"]   # 2nd to 4th share a band
    assert medals(2023) == ["Silver"]
    assert medals(2024) == ["Bronze"]             # 2nd is the Champions League place, 3rd and 4th share a band
    assert medals(2025) == []                     # 2nd, 3rd and 4th each lead somewhere else
    assert medals(2026) == ["Bronze"]
    assert medals(2026, "obosligaen") == []
    # The title first, then the Champions League place, then Europe, then the medals.
    assert weight["champion"] == max(weight.values())
    assert weight["champion"] > weight["top"] > weight["europe"] > weight["silver"] > weight["bronze"]


def test_stake_tone_weights_match_the_frontend():
    from elitetracker.model.excitement import STAKE_TONE_WEIGHT
    js = (REPO / "public" / "app" / "hero-model.js").read_text(encoding="utf-8")
    line = re.search(r"const STAKE_TONE_WEIGHT = \{(.*?)\};", js).group(1)
    assert {k: float(v) for k, v in re.findall(r"(\w+): ([0-9.]+)", line)} == STAKE_TONE_WEIGHT


def test_medal_lines_keep_a_band_edge_s_higher_weight():
    from elitetracker.model.excitement import STAKE_TONE_WEIGHT, _weighted_cuts
    from elitetracker.pipeline import LEAGUE_SPECS, MEDAL_BANDS, bands_for

    # 2019: CL 1st, EL 2nd-3rd, so 2|3 is a medal line only.
    bands = bands_for(LEAGUE_SPECS["eliteserien"], 2019)
    plain = dict(_weighted_cuts(bands, 16))
    medals = dict(_weighted_cuts((*bands, *MEDAL_BANDS), 16))
    assert 2 not in plain and medals[2] == STAKE_TONE_WEIGHT["silver"]
    # A medal line that is also a band edge keeps the band's higher weight.
    assert medals[1] == plain[1] and medals[3] == plain[3]


def test_rivalry_table_keeps_derbies_and_real_rivalries_only():
    from elitetracker.model.excitement import DERBIES

    assert rivalry("bodo-glimt", "rosenborg") == 0.0  # never in a title race together
    assert rivalry("viking", "sandnes-ulf") > 0 and ("sandnes-ulf", "viking") in DERBIES
    assert rivalry("viking", "bodo-glimt") > 0 and ("bodo-glimt", "viking") not in DERBIES
    assert DERBIES <= set(RIVALRY)
    js = (REPO / "public" / "app" / "helpers.js").read_text(encoding="utf-8")
    block = js[js.index("const DERBIES"):js.index("]);", js.index("const DERBIES"))]
    assert {tuple(p.split("|")) for p in re.findall(r"'([a-z0-9-]+\|[a-z0-9-]+)'", block)} == DERBIES


def test_league_stakes_and_quality_range_match_the_frontend():
    import re
    from pathlib import Path
    from elitetracker.model.excitement import LEAGUE_QUALITY_WEIGHT, LEAGUE_STAKES_WEIGHT, QUALITY_FLOOR
    js = (Path(__file__).resolve().parents[1] / "public" / "app" / "hero-model.js").read_text(encoding="utf-8")
    assert LEAGUE_STAKES_WEIGHT == {"obosligaen": 0.80}
    assert re.search(r"LEAGUE_STAKES_WEIGHT = \{ obosligaen: 0\.80 \}", js)
    assert f"const QUALITY_FLOOR = {QUALITY_FLOOR:.0f};" in js
    assert LEAGUE_QUALITY_WEIGHT == {"obosligaen": 0.90} and "LEAGUE_QUALITY_WEIGHT = { obosligaen: 0.90 }" in js


def test_the_league_s_two_best_meeting_is_full_marks():
    from elitetracker.model.excitement import QUALITY_FLOOR, club_quality, top_mark
    top = top_mark([1650.0, 1895.0, 1839.0, 1708.0])
    assert top == 1867.0
    assert club_quality(1839.0, 1895.0, top) == 1.0
    assert 0.8 < club_quality(1708.0, 1839.0, top) < 0.85
    assert club_quality(1480.0, 1500.0, top_mark([1500.0, 1480.0, 1400.0])) == 1.0  # a weaker league's best two
    assert club_quality(QUALITY_FLOOR, QUALITY_FLOOR, top) == 0.0


def test_crowd_score_blends_size_and_fill_and_skips_covid_seasons():
    from elitetracker.model.excitement import MISSING_FILL, crowd_score
    assert crowd_score(15000, 15000, 2019) == 1.0
    assert crowd_score(1000, 4000, 2019) == 0.0  # 1,000 is the size floor, 25 % the fill floor
    assert crowd_score(15000, None, 2019) == round(0.5 + 0.5 * MISSING_FILL, 4)  # no capacity: typical fill
    assert crowd_score(3000, 3000, 2024) == round(0.5 * (math.log(3) / math.log(15)) + 0.5, 4)
    assert crowd_score(600, 21000, 2021) is None
    assert crowd_score(None, 10000, 2019) is None


def test_crowd_counts_in_full_for_the_home_club_and_half_for_the_away_club():
    from elitetracker.model.excitement import AWAY_CROWD_SHARE, CROWD_WEIGHT, TENSION_WEIGHT
    weight = (1 - TENSION_WEIGHT) * CROWD_WEIGHT
    probs = MatchProbabilities(home_win=0.4, draw=0.3, away_win=0.3)
    grid = [[0.05] * 5 for _ in range(5)]
    def run(crowd, hg, ag):
        return score_historical_match(hg, ag, probs, grid, tension=0.3, impact_val=0.3, quality=0.5, crowd=crowd)
    full, empty = run(1.0, 2, 1), run(0.0, 2, 1)
    assert abs((full[0] - empty[0]) - weight) < 0.0015
    assert abs((full[1] - empty[1]) - weight) < 0.0015
    away_full, away_empty = run(1.0, 1, 2), run(0.0, 1, 2)
    assert abs((away_full[2] - away_empty[2]) - weight * AWAY_CROWD_SHARE) < 0.0015


def test_quality_and_crowd_give_way_to_the_pitch():
    from elitetracker.model.excitement import DERBY_WEIGHT, IMPACT_WEIGHT, MATCH_PARTS, PITCH_SCALE, QUALITY_WEIGHT
    # The parts beside tension and the crowd add up to what they are divided by.
    assert abs(IMPACT_WEIGHT + QUALITY_WEIGHT + DERBY_WEIGHT + PITCH_SCALE * 0.69 - MATCH_PARTS) < 1e-9
    js = (Path(__file__).resolve().parents[1] / "public" / "app" / "hero-model.js").read_text(encoding="utf-8")
    assert "const QUALITY_WEIGHT = 0.03;" in js and "const PITCH_SCALE = 0.72 / 0.69;" in js
    assert "const CROWD_WEIGHT = 0.03;" in js


def test_stadium_capacity_reads_the_researched_table_by_season():
    from elitetracker.model.excitement import stadium_capacity
    assert stadium_capacity("7036", 2024) == 4000  # Bryne stadion, NIFS lists 10,000
    assert stadium_capacity("7036", 2025) == 5000
    assert stadium_capacity(None, 2025) is None


def test_tension_needs_a_swing_and_grows_as_the_season_runs_out():
    from elitetracker.model.excitement import TENSION_WEIGHT, tension_score
    assert tension_score(0.30, 1) == 1.0 and tension_score(0.90, 1) == 1.0
    assert abs(tension_score(0.30, 4) - 0.575) < 1e-9
    assert abs(tension_score(0.30, 30) - 0.305) < 0.001  # a big match in the first round still counts
    assert tension_score(0.0, 1) == 0.0  # nothing on it: no tension, however late
    assert tension_score(0.45, 1) > tension_score(0.22, 1) > tension_score(0.22, 15)

    probs = MatchProbabilities(home_win=0.4, draw=0.3, away_win=0.3)
    calm = score_historical_match(2, 1, probs, _flat_grid())
    tense = score_historical_match(2, 1, probs, _flat_grid(), tension=1.0)
    # In the neutral post-match score and in the winner's own.
    assert abs(tense[0] - calm[0] - TENSION_WEIGHT) < 0.0015
    assert abs(tense[1] - calm[1] - TENSION_WEIGHT) < 0.0015


def test_matches_left_counts_the_match_itself_for_the_club_with_fewest():
    from elitetracker.model.excitement import matches_left

    def game(mid, date, home, away, played=True):
        return Match(match_id=mid, date=date, time="18:00", round=1, home=home, away=away, home_id=home, away_id=away,
                     home_goals=1 if played else None, away_goals=0 if played else None, played=played)
    # Three clubs, four matches each; b's match against c is put off.
    left = matches_left([game("1", "2026-04-01", "a", "b"), game("2", "2026-04-08", "c", "a"),
                         game("3", "2026-04-15", "b", "a"), game("4", "2026-04-22", "b", "c", played=False)])
    assert left == {"1": 4, "2": 3, "3": 2}


def test_tension_constants_match_the_frontend():
    from elitetracker.model import excitement
    js = (REPO / "public" / "app" / "hero-model.js").read_text(encoding="utf-8")
    for name in ("TENSION_SWING", "TENSION_FLOOR", "TENSION_WEIGHT", "IMPACT_SWING", "IMPACT_WEIGHT", "DERBY_WEIGHT"):
        assert f"const {name} = {getattr(excitement, name):.2f};" in js
