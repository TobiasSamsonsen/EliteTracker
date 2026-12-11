"""Unit tests for the chronological, leak-free player strength & starting-XI tracker."""

from elitetracker.model.player_strength import PlayerStrengthConfig, replay_player_strength
from elitetracker.normalize.matches import Match


def _match(mid, dt, home="A", away="B", played=True):
    return Match(
        match_id=mid,
        date=dt,
        time="18:00",
        home=home,
        away=away,
        home_goals=1 if played else None,
        away_goals=0 if played else None,
        played=played,
        kickoff_utc=f"{dt}T17:00:00Z",
        round=1,
        home_id=home,
        away_id=away,
    )


def _side(prefix, rating, vaep, xt, mins=90, star_override=None):
    starters = []
    for i in range(11):
        pid = f"{prefix}_{i}"
        pos = 11 if i == 0 else 2
        r, v, x = rating, vaep, xt
        if star_override and i == 1:
            pid, r, v, x = star_override
        starters.append([pid, f"Player {pid}", pos, str(i + 1), r, mins, 0, 0, 0.1, 0.1, v, x])
    return {"formation": "4-3-3", "coach": "Coach", "confirmed": True, "starters": starters, "subs": []}


def test_strict_no_leakage_match_stats_only_affect_future_matches():
    m1 = _match("1", "2025-04-01")
    m2 = _match("2", "2025-04-08")
    m3 = _match("3", "2025-04-15")
    lin_a = {
        "1": {"home": _side("h", 7.0, 0.2, 0.1), "away": _side("a", 6.5, 0.0, 0.0)},
        "2": {"home": _side("h", 9.5, 2.0, 1.0), "away": _side("a", 6.5, 0.0, 0.0)},
        "3": {"home": _side("h", 7.0, 0.2, 0.1), "away": _side("a", 6.5, 0.0, 0.0)},
    }
    lin_b = {
        "1": lin_a["1"],
        "2": {"home": _side("h", 5.0, -1.0, 0.0), "away": _side("a", 6.5, 0.0, 0.0)},
        "3": lin_a["3"],
    }
    snaps_a, _ = replay_player_strength([m1, m2, m3], lin_a)
    snaps_b, _ = replay_player_strength([m1, m2, m3], lin_b)
    # Match 2's pre-match snapshot must be identical regardless of match 2's own stats
    assert snaps_a["2"] == snaps_b["2"]
    # Match 3's pre-match snapshot must reflect match 2's difference
    assert snaps_a["3"].home_rating > snaps_b["3"].home_rating
    assert snaps_a["3"].home_vaep90 > snaps_b["3"].home_vaep90


def test_shrinkage_unseen_penalty_and_rotation_delta():
    cfg = PlayerStrengthConfig(unseen_penalty=0.5, prior_mins=540.0, club_decay=0.5)
    # Build 12 matches so players and club baseline settle
    matches = [_match(str(i), f"2025-04-{i:02d}") for i in range(1, 14)]
    lineups = {}
    for i in range(1, 13):
        lineups[str(i)] = {
            "home": _side("h", 7.0, 0.2, 0.1, star_override=("h_1", 8.5, 0.8, 0.4)),
            "away": _side("a", 6.8, 0.1, 0.05),
        }
    # Match 13: home rests star h_1 and starts debutant h_debut
    lineups["13"] = {
        "home": _side("h", 7.0, 0.2, 0.1, star_override=("h_debut", 6.0, 0.0, 0.0)),
        "away": _side("a", 6.8, 0.1, 0.05),
    }
    snaps, _ = replay_player_strength(matches, lineups, config=cfg)
    assert snaps["13"].home_delta_rating < 0.0
    assert snaps["13"].home_delta_vaep90 < 0.0
    assert snaps["13"].home_delta_composite < 0.0
    assert snaps["13"].home_regularity is not None and snaps["13"].away_regularity is not None
    assert snaps["13"].home_regularity < snaps["13"].away_regularity


def test_season_carry_loosens_prior_across_seasons():
    m1 = _match("1", "2025-11-01")
    m2 = _match("2", "2026-04-01")
    lin = {
        "1": {"home": _side("h", 8.5, 0.8, 0.4), "away": _side("a", 6.5, 0.0, 0.0)},
        "2": {"home": _side("h", 7.0, 0.2, 0.1), "away": _side("a", 6.5, 0.0, 0.0)},
    }
    snaps_keep, _ = replay_player_strength([m1, m2], lin, config=PlayerStrengthConfig(season_carry=1.0))
    snaps_carry, _ = replay_player_strength([m1, m2], lin, config=PlayerStrengthConfig(season_carry=0.5))
    # With season_carry < 1.0, the 2025 performance is shrunk closer to the prior in 2026
    assert snaps_carry["2"].home_rating < snaps_keep["2"].home_rating


def test_add_player_ext_sums_cards_captaincy_and_stat_pairs():
    from elitetracker.pipeline import _add_player_ext

    t: dict = {}
    _add_player_ext(t, {"c": 1, "y": ["30", "61"], "r": ["61"], "s": {"tkl": 2, "pas": [20, 25], "gpr": 0.4}}, 90)
    _add_player_ext(t, {"y": ["10"], "s": {"tkl": 1, "pas": [5, 10], "gpr": -0.1}}, 45)
    _add_player_ext(t, {"on": "80"}, 10)  # no stats: cards/captaincy only, minutes not counted
    assert t["ext"] == {"m": 135, "yc": 3, "rc": 1, "capt": 1, "gpr": 0.3, "tkl": 3, "pas": [25, 35]}
