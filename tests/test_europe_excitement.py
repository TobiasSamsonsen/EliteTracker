"""The entertainment rating of the European matches (`europe_excitement`)."""

import json

import pytest

from elitetracker import europe_excitement as fun
from elitetracker import europe_view
from elitetracker.model import excitement as ex
from elitetracker.simulation import europe as sim

from tests.test_europe_view import MODEL, as_matches, season, write


def test_a_line_already_settled_is_no_race():
    even, settled = [0.5, 0.8, 0.5, 0.2], [1.0, 1.0, 1.0, 1.0]
    races = fun.league_races([{24: even, 8: settled}, {24: settled, 8: settled}])
    assert races == [(0, ex.STAKE_TONE_WEIGHT["relegation"], 0.5, [0.8, 0.5, 0.2])]
    both = fun.league_races([{24: even, 8: settled}, {24: even[:1] + even[:0:-1], 8: settled}])
    one, two = fun.moves(races, [0.4, 0.2, 0.4])[0], fun.moves(both, [0.4, 0.2, 0.4])[0]
    assert two == pytest.approx(1.5 * ex.SIX_POINTER_BONUS * one)
    # What the result did: nothing after a draw that left it as it was.
    assert fun.moves(races, [0.4, 0.2, 0.4], 1)[1] == 0 < fun.moves(races, [0.4, 0.2, 0.4], 0)[1]


def test_a_tie_is_decided_by_both_legs():
    home, away = fun.tie_races((1.4, 1.4))
    assert home[2] == pytest.approx(0.5) and home[3] == pytest.approx([1, 0.5, 0]) and away[3] == pytest.approx([0, 0.5, 1])
    behind = fun.tie_races((1.4, 1.4), lead=-3)[0]
    assert behind[2] < 0.1 and behind[3][2] == 0
    first = fun.tie_races((1.4, 1.4), later=(1.4, 1.4))[0]
    assert first[2] == pytest.approx(0.5) and 0.5 < first[3][0] < 1                  # a win is not enough with a leg to come
    assert fun.moves(fun.tie_races((1.4, 1.4)), [0.4, 0.2, 0.4])[0] > fun.moves(fun.tie_races((1.4, 1.4), lead=-3), [0.4, 0.2, 0.4])[0]


def test_the_same_match_counts_for_most_in_the_champions_league():
    field = [2.0, 1.8, 0.0, -1.0]
    strength = {comp: fun.quality(comp, (1.0, 1.0), field, -1.5) for comp in sim.ROUNDS}
    assert strength["cl"] > strength["el"] > strength["ecl"]
    assert fun.quality("cl", (2.0, 1.8), field, -1.5) == 1
    pre = [fun.before([0.4, 0.25, 0.35], (1.5, 1.3), strength[c], 0.1, 8, fun.STAKES_WEIGHT[c]) for c in ("cl", "el", "ecl")]
    assert pre == sorted(pre, reverse=True) and pre[0] > pre[2]


def test_cards_from_the_lineups():
    row = lambda got: [None] * 12 + [got]
    lineups = {"home": {"starters": [row({"y": ["10", "70"], "r": ["70"]}), row({"y": ["30"]})], "subs": [row(None)]},
               "away": {"starters": [row({"r": ["88"]})], "subs": []}}
    assert fun.cards(lineups) == (1, 0, 1, 1) and fun.cards(None) is None


def test_every_match_with_odds_is_rated(tmp_path):
    rows = [[*r, f"m{n}"] for n, r in enumerate(season("2026-03-13", "2026-03-20"))]
    write(tmp_path, rows)
    path = tmp_path / "europe_strength.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    state = sim.bracket("cl", as_matches([r[:5] for r in rows]))
    first = [m for m in state["league"] if m["round"] == 1]
    ids = {(r[1], r[2], r[0]): r[5] for r in rows}
    mids = [ids[m["home"], m["away"], m["utc"]] for m in first]
    held |= {"asof": "2026-12-01", "played": {i: [1.5, 1.2] for i in mids}, "eve": {"model": MODEL, "turf": 0.0, "s": {i: [0.0, 0.0] for i in mids}}}
    path.write_text(json.dumps(held), encoding="utf-8")
    page = europe_view.competition_payload("cl", tmp_path)
    rated = [m for m in page["matches"] if "fun" in m]
    assert len(rated) == 18 and {m["r"] for m in rated} == {1}                       # the others have no odds from before them
    assert all(len(m["fun"]) == 2 and all(0 < v < 1 for v in m["fun"]) for m in rated)
    legs = [leg for ties in page["ties"].values() for tie in ties for leg in tie["legs"] if "p" in leg]
    assert legs and all(("fun" in leg) for leg in legs if "score" in leg)
    assert "fun" in europe_view.match_payloads(page, tmp_path)[rated[0]["id"]]
