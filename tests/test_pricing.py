"""Match odds (`model.pricing`): one recipe for the published fixtures, the
season simulation and the backtest, and the golden numbers the browser's
ports are pinned to (`tests/fixtures/match_odds.json`, read by
tests/frontend.test.js too).

After a deliberate model change, rewrite the golden file from the repo root
with `python -m tests.test_pricing`, then bring the JS ports up to it."""

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from elitetracker.model import box_share
from elitetracker.model.attack_defence import (
    ADConfig, AttackDefence, blend_outcomes, conditional_scorelines, outcome_probabilities, score_grid, scoreline_rates,
    top_scorelines,
)
from elitetracker.model.elo import EloConfig
from elitetracker.model.pricing import SURFACE_LEAGUE, elo_odds, match_odds
from elitetracker.model.probabilities import MatchProbabilities, _draw_model_probabilities
from elitetracker.model.stakes import STAKES_ELO, STAKES_GOALS, pressure
from elitetracker.normalize.matches import Match
from elitetracker.normalize.surfaces import SURFACE_EDGE
from elitetracker.pipeline import _fixtures_payload
from elitetracker.simulation.season import _BY_OUTCOME, _CELLS, _fixtures

GOLDEN = Path(__file__).with_name("fixtures") / "match_odds.json"

# The browser's compare tool reads these from report.model; the test model
# app.js is checked against.
APP_MODEL = {
    "home_advantage": 60, "home_advantage_beta": 0, "draw_base": 0.26, "draw_scale": 375,
    "attack_defence": {"outcome_blend": 0.25, "blend_gamma": 0, "home": 0.22, "home_beta": 0, "base": 0.37,
                       "rho": -0.05, "spread": 1, "k": 0.015,
                       "teams": {"A": [0.3, 0.15], "B": [-0.2, -0.1]}},
}
# The model page's Elo settings (public/model.js).
PAGE_CONFIG = {"k_factor": 30, "home_advantage": 60, "xg_alpha": 0.3, "draw_base": 0.26, "draw_scale": 375}


def fixture(home="A", away="B", on="2026-05-01", match_id="1"):
    return Match(match_id=match_id, date=on, time=None, home=home, away=away, home_goals=None, away_goals=None,
                 played=False, home_id=home, away_id=away)


def app_state():
    """APP_MODEL as the Python model: its Elo config and attack/defence state."""
    m, ad_m = APP_MODEL, APP_MODEL["attack_defence"]
    config = EloConfig(home_advantage=m["home_advantage"], home_advantage_beta=m["home_advantage_beta"],
                       draw_base=m["draw_base"], draw_scale=m["draw_scale"])
    ad = AttackDefence(ADConfig(home=ad_m["home"], home_beta=ad_m["home_beta"], base=ad_m["base"], rho=ad_m["rho"],
                                spread=ad_m["spread"], total_spread=ad_m.get("total_spread", ad_m["spread"]),
                                blend_gamma=ad_m["blend_gamma"]))
    ad.start_season(2026)
    for team, (attack, defence) in ad_m["teams"].items():
        ad.attack[team], ad.defence[team] = attack, defence
    return config, ad


def golden() -> dict:
    """The numbers both languages are held to, worked out by the Python model."""
    config, ad = app_state()
    match = fixture()
    elo = elo_odds(match, 1700, 1300, config)
    grid = ad.grid("A", "B", match.date)
    given = MatchProbabilities(0.6, 0.25, 0.15)
    page = EloConfig(home_advantage=PAGE_CONFIG["home_advantage"], draw_base=PAGE_CONFIG["draw_base"],
                     draw_scale=PAGE_CONFIG["draw_scale"])
    page_grid = score_grid(1.6, 1.1, -0.05)
    page_elo = _draw_model_probabilities(110, page)
    page_blend = blend_outcomes(page_elo, page_grid, 0.25)
    cells = conditional_scorelines(page_grid, page_blend)
    odds = lambda p: [p.home_win, p.draw, p.away_win]
    return {
        "app": {
            "model": APP_MODEL,
            "ratings": [1700, 1300],
            "elo": odds(elo),
            "grid": {"0-0": grid[0][0], "1-1": grid[1][1]},
            "given": odds(given),
            "scorelines": [[i, j, p] for (i, j), p in top_scorelines(grid, given, 5)],
            "odds": odds(match_odds(elo, ad, match).odds),
            # elo-v19.1: the scorelines' own grid at total_spread 0.8 (the odds unchanged).
            "scoreline_grid": scoreline_case(ad, elo, match),
            # v10.0: the clubs' box share, form 0.06 at home against -0.03.
            "box_share": box_share_case(ad, elo, match),
        },
        "page": {
            "config": PAGE_CONFIG,
            "elo": [[gap, odds(_draw_model_probabilities(gap, page))] for gap in (110, -340)],
            "grid": {"rates": [1.6, 1.1, -0.05], "odds": odds(outcome_probabilities(page_grid)),
                     "0-0": page_grid[0][0], "1-1": page_grid[1][1]},
            "blend": {"gap": 110, "weight": 0.25, "odds": odds(page_blend),
                      "1-1": cells[(1, 1)], "1-0": cells[(1, 0)], "2-1": cells[(2, 1)]},
            "pressure": [[d, left, tau, power, pressure(d, left, tau, power)]
                         for d, left, tau, power in ((0, 3, 0.2, 0.25), (2, 3, 0.2, 0.25), (4, 3, 0.8, 1.0),
                                                     (6, 10, 0.8, 1.0))],
            # A published match with table stakes (Pi diff 0.4): the Elo gap and the goal rates both move.
            "stakes": stakes_case(page),
        },
    }


TOUCHES = box_share.SIGNALS["eliteserien"]


def box_share_case(ad, elo, match):
    priced = match_odds(elo, ad, match, box_gap=box_share.Gap(0.06 - -0.03, TOUCHES), config=app_state()[0])
    return {"model": {"points": box_share.POINTS_PER_GOAL * TOUCHES.goals_per_share, "usual": TOUCHES.usual,
                      "per_goal": TOUCHES.per_goal, "points_per_goal": box_share.POINTS_PER_GOAL,
                      "goals_per_point": box_share.GOALS_PER_POINT, "teams": {"A": 0.06, "B": -0.03}},
            "points": priced.box_elo, "odds": [priced.odds.home_win, priced.odds.draw, priced.odds.away_win]}


def scoreline_case(ad, elo, match):
    ad = AttackDefence(replace(ad.config, total_spread=0.8))
    ad.start_season(2026)
    for team, (attack, defence) in APP_MODEL["attack_defence"]["teams"].items():
        ad.attack[team], ad.defence[team] = attack, defence
    priced = match_odds(elo, ad, match)
    return {"total_spread": 0.8, "0-0": priced.grid[0][0], "1-1": priced.grid[1][1], "2-1": priced.grid[2][1],
            "odds": [priced.odds.home_win, priced.odds.draw, priced.odds.away_win]}


def stakes_case(page):
    """What the model page's match figure must reproduce for a match carrying stakes."""
    diff = 0.4
    rates = [1.6 * math.exp(STAKES_GOALS * diff), 1.1 * math.exp(-STAKES_GOALS * diff)]
    grid = score_grid(*rates, -0.05)
    elo = _draw_model_probabilities(110 + STAKES_ELO * diff, page)
    blended = blend_outcomes(elo, grid, 0.25)
    return {"rates": [1.6, 1.1], "rho": -0.05, "gap": 110, "stakes_elo": STAKES_ELO * diff, "weight": 0.25,
            "model": {"elo": STAKES_ELO, "goals": STAKES_GOALS},
            "odds": [blended.home_win, blended.draw, blended.away_win]}


def close(saved, worked_out, where="golden"):
    if isinstance(worked_out, dict):
        assert sorted(saved) == sorted(worked_out), where
        for key in worked_out:
            close(saved[key], worked_out[key], f"{where}.{key}")
    elif isinstance(worked_out, (list, tuple)):
        assert len(saved) == len(worked_out), where
        for index, (a, b) in enumerate(zip(saved, worked_out)):
            close(a, b, f"{where}[{index}]")
    else:
        assert saved == pytest.approx(worked_out, abs=1e-12), where


def test_the_golden_numbers_are_the_models():
    """If this fails after a deliberate change, rewrite the file (module
    docstring): the JS ports are then checked against the new numbers."""
    close(json.loads(GOLDEN.read_text(encoding="utf-8")), golden())


def test_the_surface_edge_is_eliteserien_only():
    grass_v_turf = fixture("8468", "8402", "2026-05-01")
    config = EloConfig()
    plain = elo_odds(grass_v_turf, 1500, 1500, config, "obosligaen")
    edged = elo_odds(grass_v_turf, 1500, 1500, config, SURFACE_LEAGUE)
    assert plain == elo_odds(grass_v_turf, 1500, 1500, config)
    assert edged == elo_odds(grass_v_turf, 1500 + SURFACE_EDGE, 1500, config, "obosligaen")


def test_stakes_move_the_gap_every_gap_term_reads():
    """The stakes term prices the Elo side, and the goals model and the blend
    weight read the gap it was priced at."""
    config, ad = app_state()
    ad.config = replace(ad.config, home_beta=0.4, blend_gamma=0.2)
    match = fixture()
    calm, tense = elo_odds(match, 1600, 1500, config), elo_odds(match, 1600, 1500, config, stakes=0.5)
    assert tense == elo_odds(match, 1600 + STAKES_ELO * 0.5, 1500, config)
    assert tense.rating_gap - calm.rating_gap == pytest.approx(STAKES_ELO * 0.5 / 400)
    assert match_odds(tense, ad, match, stakes=0.5).odds.home_win > match_odds(calm, ad, match, stakes=0.5).odds.home_win


@pytest.mark.parametrize("home_beta, blend_gamma", [(0.0, 0.0), (0.4, 0.2)])
def test_the_published_fixtures_and_the_season_simulation_agree(home_beta, blend_gamma):
    """The odds a fixture is published with are the odds the season is
    simulated at, whatever the gap-dependent terms are set to."""
    config, ad = app_state()
    ad.config = replace(ad.config, home_beta=home_beta, blend_gamma=blend_gamma)
    matches = [fixture("A", "B", match_id="1"), fixture("B", "A", match_id="2")]
    ratings = {"A": 1720.0, "B": 1480.0}
    published = _fixtures_payload(matches, ratings, config, ad, league="obosligaen")
    simulated = _fixtures(matches, ratings, {"A": 0, "B": 1}, config, ad, league="obosligaen")
    for row, home_win, home_or_draw in zip(published, simulated.home_win, simulated.home_or_draw):
        assert row["home_win"] == round(float(home_win), 4)
        assert row["home_win"] + row["draw"] == pytest.approx(float(home_or_draw), abs=1e-4)
    for match, home_win in zip(matches, simulated.home_win):
        elo = elo_odds(match, ratings[match.home_id], ratings[match.away_id], config, "obosligaen")
        assert float(home_win) == pytest.approx(match_odds(elo, ad, match).odds.home_win, abs=1e-12)


def test_total_spread_moves_the_scorelines_not_the_odds():
    """elo-v19.1: the published odds never read total_spread; the scoreline
    grid is the one at scoreline_rates, and the season simulation draws its
    scorelines from that same grid."""
    config, ad = app_state()
    ad.config = replace(ad.config, spread=1.1, total_spread=1.1)
    level = replace(ad.config, total_spread=0.8)
    matches = [fixture("A", "B", match_id="1"), fixture("B", "A", match_id="2")]
    ratings = {"A": 1720.0, "B": 1480.0}
    for match in matches:
        elo = elo_odds(match, ratings[match.home_id], ratings[match.away_id], config)
        before = match_odds(elo, ad, match)
        ad.config = level
        after = match_odds(elo, ad, match)
        rates = ad.rates(match.home_id, match.away_id, match.date, elo_gap=elo.rating_gap)
        assert after.odds == before.odds
        assert after.grid == score_grid(*scoreline_rates(*rates, level, elo.rating_gap), level.rho)
        assert after.grid != before.grid
        ad.config = replace(level, total_spread=1.1)
    ad.config = level
    simulated = _fixtures(matches, ratings, {"A": 0, "B": 1}, config, ad)
    for f, match in enumerate(matches):
        priced = match_odds(elo_odds(match, ratings[match.home_id], ratings[match.away_id], config), ad, match)
        published = conditional_scorelines(priced.grid, priced.odds)
        odds = [float(simulated.home_win[f]), float(simulated.home_or_draw[f] - simulated.home_win[f])]
        odds.append(1.0 - sum(odds))
        for code, cells in enumerate(_BY_OUTCOME):
            for slot, cell in enumerate(cells):
                assert odds[code] * simulated.chances[f, code, slot] == pytest.approx(published[_CELLS[cell]], abs=1e-12)


def test_a_published_fixture_names_the_terms_that_moved_its_odds():
    """The surface edge and the table stakes ride on the fixture, in Elo points
    for the home side, and only when they moved it (the card tags them)."""
    config, ad = app_state()
    ratings = {"8422": 1600.0, "A": 1500.0, "B": 1500.0}   # 8422 (Rosenborg) plays on grass
    matches = [fixture("8422", "A", match_id="grass"), fixture("A", "B", match_id="turf")]
    rows = {row["match_id"]: row for row in
            _fixtures_payload(matches, ratings, config, ad, league=SURFACE_LEAGUE, stakes={"turf": -0.5})}
    assert rows["grass"]["surface_elo"] == SURFACE_EDGE and "stakes_elo" not in rows["grass"]
    assert rows["turf"]["stakes_elo"] == -0.5 * STAKES_ELO and "surface_elo" not in rows["turf"]
    # Outside the surface league there is no edge, and no stakes means no tags.
    plain = _fixtures_payload(matches, ratings, config, ad, league="obosligaen")
    assert not any(key in row for row in plain for key in ("surface_elo", "stakes_elo"))


def test_confirmed_lineups_move_the_published_fixture_and_the_simulation_alike():
    """v9.0: a fixture's lineup shift (Elo for the home side) prices it through the stakes term, in the
    published odds, its tag and the season simulation."""
    config, ad = app_state()
    matches = [fixture("A", "B", match_id="1"), fixture("B", "A", match_id="2")]
    ratings = {"A": 1720.0, "B": 1480.0}
    plain = _fixtures_payload(matches, ratings, config, ad, league="obosligaen")
    shifted = _fixtures_payload(matches, ratings, config, ad, league="obosligaen", lineups={"1": -20.0})
    assert shifted[0]["lineup_elo"] == -20.0 and "lineup_elo" not in shifted[1]
    assert shifted[0]["home_win"] < plain[0]["home_win"] and shifted[1] == plain[1]
    simulated = _fixtures(matches, ratings, {"A": 0, "B": 1}, config, ad, league="obosligaen",
                          shifts={"1": -20.0 / STAKES_ELO})
    assert shifted[0]["home_win"] == round(float(simulated.home_win[0]), 4)
    elo = elo_odds(matches[0], 1720.0, 1480.0, config, "obosligaen", stakes=-20.0 / STAKES_ELO)
    assert shifted[0]["home_win"] == round(match_odds(elo, ad, matches[0], stakes=-20.0 / STAKES_ELO).odds.home_win, 4)


if __name__ == "__main__":
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps(golden(), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {GOLDEN}")
