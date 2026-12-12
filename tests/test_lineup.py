"""The starting XIs on the odds (`model.lineup`, v9.0) and the confirmed lineups behind it
(`pitchapi.update_confirmed_lineups`)."""

from datetime import datetime, timezone

import pytest

from elitetracker.model import lineup
from elitetracker.normalize.matches import Match
from elitetracker.sources import pitchapi

# A 4-3-3 in FotMob's position ids: keeper, back four, midfield three, front three.
SHAPE = [11, 32, 34, 36, 38, 64, 66, 68, 103, 105, 107]


def xi(prefix, swap=()):
    """An XI of `prefix`0..10, with (slot, new player) swaps."""
    players = [f"{prefix}{i}" for i in range(11)]
    for slot, pid in swap:
        players[slot] = pid
    return dict(zip(players, SHAPE))


def side(team_xi, ratings=None):
    ratings = ratings or {}
    return {"starters": [[pid, pid, pos, 1, ratings.get(pid, 7.0), 90] for pid, pos in team_xi.items()]}


def test_usual_xi_counts_recent_starts_most():
    old = xi("a", [(9, "old")])
    new = xi("a", [(9, "new")])
    assert "new" in lineup.usual_xi([old, old, new, new, new], half=1.0)
    assert lineup.usual_xi([old] * 5 + [new])["old"] == 105


def test_stand_ins_pair_by_role():
    usual = xi("a")
    today = xi("a", [(0, "gk2"), (9, "st2")])
    assert sorted(lineup.stand_ins(usual, today)) == [("a0", "gk2"), ("a9", "st2")]


def test_a_weaker_xi_than_usual_costs_its_side_elo():
    model = lineup.LineupModel()
    for _ in range(6):
        model.observe(2026, "H", "A", {"home": side(xi("h")), "away": side(xi("a"))})
    model.career["h9"] = [0.8 * 900, 900]   # a regular well above his role
    full = model.shift(2026, "H", "A", xi("h"), xi("a"))
    assert full == pytest.approx(0.0)
    weak = model.shift(2026, "H", "A", xi("h", [(9, "kid")]), xi("a"))
    gap = model.rating("h9") - model.rating("kid")
    assert weak == pytest.approx(-lineup.ELO_PER_REGULAR - lineup.ELO_PER_GAP * gap)
    away_weak = model.shift(2026, "H", "A", xi("h"), xi("a", [(9, "kid")]))
    away_gap = model.rating("a9") - model.rating("kid")   # a9 sits below his role's mean: the kid is no weaker
    assert away_weak == pytest.approx(lineup.ELO_PER_REGULAR + lineup.ELO_PER_GAP * away_gap)


def test_no_shift_before_a_sides_sixth_match():
    model = lineup.LineupModel()
    for _ in range(4):
        model.observe(2026, "H", "A", {"home": side(xi("h")), "away": side(xi("a"))})
    assert model.shift(2026, "H", "A", xi("h"), xi("a")) is None
    assert model.shift(2027, "H", "A", xi("h"), xi("a")) is None


def confirmed(team, ok=True):
    return {"confirmed": ok, "formation": "4-3-3",
            "starters": [{"player_id": pid, "name": pid, "position_id": pos, "shirt_number": n}
                         for n, (pid, pos) in enumerate(xi(team).items())]}


def test_only_both_sides_confirmed_with_eleven_count():
    assert pitchapi.parse_confirmed_lineup({"home": confirmed("h"), "away": confirmed("a", ok=False)}) is None
    short = confirmed("h")
    short["starters"] = short["starters"][:10]
    assert pitchapi.parse_confirmed_lineup({"home": short, "away": confirmed("a")}) is None
    entry = pitchapi.parse_confirmed_lineup({"home": confirmed("h"), "away": confirmed("a")})
    assert lineup.xi_of(entry["home"]) == xi("h")


def test_confirmed_lineups_are_fetched_in_the_last_ninety_minutes(tmp_path):
    def match(mid, kickoff):
        return Match(match_id=mid, date=kickoff[:10], time=None, home="Home", away="Away", home_goals=None,
                     away_goals=None, played=False, home_id="H", away_id="A", kickoff_utc=kickoff)
    matches = [match("soon", "2026-12-13T16:00:00Z"), match("later", "2026-12-13T19:00:00Z")]
    season = [{"id": "p1", "home_team": {"name": "Home"}, "away_team": {"name": "Away"}, "date": "2026-12-13"}]
    asked = []

    def fetch(pid):
        asked.append(pid)
        return {"home": confirmed("h"), "away": confirmed("a")}

    path = tmp_path / "lineups_confirmed.json"
    now = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
    assert pitchapi.update_confirmed_lineups(matches, 2026, path, key="k", season_matches=season, now=now,
                                             fetch=fetch) == 1
    assert asked == ["p1"] and set(pitchapi.load_lineups(path)["matches"]) == {"soon"}
    # Asked again on the next run; nothing changed, so nothing is written.
    assert pitchapi.update_confirmed_lineups(matches, 2026, path, key="k", season_matches=season, now=now,
                                             fetch=fetch) == 0
    # A late change replaces the first XI.
    def changed(pid):
        late = confirmed("h")
        late["starters"][9]["player_id"] = "late"
        return {"home": late, "away": confirmed("a")}

    assert pitchapi.update_confirmed_lineups(matches, 2026, path, key="k", season_matches=season, now=now,
                                             fetch=changed) == 1
    assert "late" in lineup.xi_of(pitchapi.load_lineups(path)["matches"]["soon"]["home"])
    # Predicted XIs are not taken.
    predicted = {"home": confirmed("h", ok=False), "away": confirmed("a", ok=False)}
    other = tmp_path / "other.json"
    assert pitchapi.update_confirmed_lineups(matches, 2026, other, key="k", season_matches=season, now=now,
                                             fetch=lambda pid: predicted) == 0
    assert not other.exists()


def test_played_lineups_wait_for_the_ratings(tmp_path):
    match = Match(match_id="m1", date="2026-12-13", time=None, home="Home", away="Away", home_goals=1,
                  away_goals=0, played=True, home_id="H", away_id="A", kickoff_utc="2026-12-13T16:00:00Z")
    season = [{"id": "p1", "home_team": {"name": "Home"}, "away_team": {"name": "Away"}, "date": "2026-12-13",
               "status": "finished"}]
    lineups = {"home": confirmed("h"), "away": confirmed("a")}

    def players(rated):
        rows = [{"player": {"id": pid}, "stats": [{"key": "top_stats", "stats": {
            "r": {"key": "rating_title", "stat": {"value": 7.1 if rated else None}},
            "m": {"key": "minutes_played", "stat": {"value": 90}}}}]} for pid in [*xi("h"), *xi("a")]]
        return {"players": rows}

    path = tmp_path / "lineups.json"
    soon = datetime(2026, 12, 13, 18, 30, tzinfo=timezone.utc)
    assert pitchapi.update_played_lineups([match], 2026, path, key="k", season_matches=season, now=soon,
                                          fetch=lambda pid: (lineups, players(False))) == 0
    assert pitchapi.update_played_lineups([match], 2026, path, key="k", season_matches=season, now=soon,
                                          fetch=lambda pid: (lineups, players(True))) == 1
    row = pitchapi.load_lineups(path)["matches"]["m1"]["home"]["starters"][0]
    assert row[4] == 7.1 and row[5] == 90
    # Never asked again once in.
    assert pitchapi.update_played_lineups([match], 2026, path, key="k", season_matches=season, now=soon,
                                          fetch=lambda pid: 1 / 0) == 0
