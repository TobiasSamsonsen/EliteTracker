"""The entertainment rating of the European matches, before kick-off and after: the Norwegian matches' scorer and scale
(`model/excitement.py`, `hero-model.js`), with what is on the match and how good the clubs are measured in Europe. Display only.

Stakes. In the league phase a match moves both clubs' chances of the top 24 and the top 8 (`simulation.europe.league_stakes`,
for a played match from its round's eve); in a tie, their chance of going through. Strength is against the competition's own two
best clubs, over a floor all three share. PitchAPI has no attendance, so the crowd takes the typical figure.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from elitetracker.model import excitement as ex
from elitetracker.model.probabilities import MatchProbabilities
from elitetracker.simulation import europe as sim

# The owner's division weights (Eliteserien 1, OBOS-ligaen 0.80 and 0.90), carried over to the three competitions. Judgement.
STAKES_WEIGHT = {"cl": 1.0, "el": 0.90, "ecl": 0.80}
QUALITY_WEIGHT = {"cl": 1.0, "el": 0.95, "ecl": 0.90}
# The league phase's two lines as the Norwegian bands they feel like (`STAKE_TONE_WEIGHT`): out of Europe or not weighs as the
# drop does (0.70), the round saved by the top 8 as a silver race (0.55).
LINE_TONE = {24: "relegation", 8: "silver"}
# A league phase is 6 or 8 matches where a season is 30, so each one moves a club's chances further and leaves fewer to put it
# right. Left as it is, every other match would be a title decider: a swing counts for this much of a Norwegian one, and the
# matches left are counted in a season's.
SWING_SHARE = 0.60
SEASON = 30
MIN_MOVE = 0.05                      # a line no result moves this far is not a race for the club
# A tie nearly always has full tension by the swing alone, so the round says how much that is.
STAGE_WEIGHT = {"playoff": 0.40, "r16": 0.50, "qf": 0.65, "sf": 0.80, "final": 1.0}
PRE_TENSION_WEIGHT, DEAD_MATCH_CUT = 0.50, 0.40                      # hero-model.js


def score_grid(goals: tuple[float, float]) -> list[list[float]]:
    a, b = ([math.exp(-m) * m ** k / math.factorial(k) for k in range(sim.GOALS + 1)] for m in goals)
    total = sum(a) * sum(b)
    return [[p * q / total for q in b] for p in a]


def moves(races: list[tuple[int, float, float, list[float]]], chances: list[float], outcome: int | None = None) -> tuple[float, float]:
    """`(expected swing, what the result did)`, as `excitement.expected_swing` and `_load_eve_stakes` count them. `races`: (side,
    weight, chance now, chance after a home win, a draw and an away win); both sides' race for one line counts as a six-pointer."""
    swing, real = {}, {}
    for side, weight, now, after in races:
        swing[side] = max(swing.get(side, 0.0), weight * sum(p * abs(v - now) for p, v in zip(chances, after)))
        if outcome is not None:
            real[side] = max(real.get(side, 0.0), weight * abs(after[outcome] - now))
    expected = ex._combine_pair(list(swing.values())) * (ex.SIX_POINTER_BONUS if len(swing) == 2 else 1.0)
    return expected * SWING_SHARE, min(1.0, SWING_SHARE * ex._combine_pair(list(real.values())) / ex.IMPACT_SWING)


def league_races(stakes: list[dict[int, list[float]]]) -> list[tuple[int, float, float, list[float]]]:
    """`simulation.europe.league_stakes`' entry for one match -> the lines both clubs or one of them still play for."""
    out = []
    for cut, tone in LINE_TONE.items():
        for side in (0, 1):
            now, *after = stakes[side][cut]
            if max(abs(v - now) for v in after) >= MIN_MOVE:
                out.append((side, ex.STAKE_TONE_WEIGHT[tone], now, after))
    return out


def tie_races(goals: tuple[float, float], lead: int = 0, later: tuple[float, float] | None = None) -> list[tuple[int, float, float, list[float]]]:
    """Both sides' chance of going through. `lead`: the home side's from the first leg. `later`: the second leg's expected goals,
    this match's home side first, when this is the first leg. A level tie is an even one."""
    grid = np.array(score_grid(goals))
    margin = np.subtract.outer(np.arange(len(grid)), np.arange(len(grid))) + lead
    if later:
        rest = np.array(score_grid(later))
        gap = np.subtract.outer(np.arange(len(rest)), np.arange(len(rest)))
        through = np.array([[float((rest * ((gap + m > 0) + 0.5 * (gap + m == 0))).sum()) for m in line] for line in margin])
    else:
        through = (margin > 0) + 0.5 * (margin == 0)
    parts = [np.tril(np.ones_like(grid), -1), np.eye(len(grid)), np.triu(np.ones_like(grid), 1)]
    now = float((grid * through).sum())
    after = [float((grid * through * part).sum() / (grid * part).sum()) for part in parts]
    return [(0, 1.0, now, after), (1, 1.0, 1 - now, [1 - v for v in after])]


def quality(comp: str, pair: tuple[float, float], clubs: list[float], floor: float) -> float:
    top = ex.top_mark(clubs)
    return QUALITY_WEIGHT[comp] * ex.clamp01((sum(pair) / 2 - floor) / max(0.1, top - floor))


def before(odds: list[float], goals: tuple[float, float], strength: float, swing: float, left: float, weight: float) -> float:
    """`scoreFixtures` in hero-model.js; no two of these clubs are rivals."""
    threat = ex.clamp01(math.sqrt(goals[0] * goals[1]) - 0.9)
    football = 0.36 * (1 - abs(odds[0] - odds[2])) + 0.24 * threat + 0.24 * strength
    late = ex.TENSION_FLOOR + (1 - ex.TENSION_FLOOR) / math.sqrt(max(1, left))
    alive = 1 - DEAD_MATCH_CUT * late * (1 - ex.clamp01(swing / ex.TENSION_SWING))
    return round(PRE_TENSION_WEIGHT * weight * ex.tension_score(swing, left) + (1 - PRE_TENSION_WEIGHT) * football * alive, 3)


def cards(lineups: dict[str, Any] | None) -> tuple[int, int, int, int] | None:
    """Yellows and reds a side; a second yellow is a red alone, as in referees.json."""
    if not lineups:
        return None
    yellow, red = [0, 0], [0, 0]
    for i, side in enumerate(("home", "away")):
        for row in [*(lineups.get(side) or {}).get("starters", []), *(lineups.get(side) or {}).get("subs", [])]:
            got = row[12] if len(row) > 12 and row[12] else {}
            y, r = len(got.get("y", [])), len(got.get("r", []))
            red[i] += min(r, 1)
            yellow[i] += 0 if r and y > 1 else y
    return yellow[0], yellow[1], red[0], red[1]


def after(score: list[int], odds: list[float], goals: tuple[float, float], details: dict[str, Any] | None, strength: float,
          swing: float, did: float, left: float, weight: float) -> float:
    extras = (details or {}).get("extras") or {}
    shots = [[s[0], s[1], s[4], s[6], s[7]] for s in extras.get("shots") or []]
    xg = tuple(sum(s[2] or 0 for s in shots if s[1] == side and not s[4]) for side in (0, 1)) if shots else None
    drama = ex.match_shot_drama(shots, xg)
    return ex.score_historical_match(
        *score, MatchProbabilities(*odds), score_grid(goals), xg_pair=xg, impact_val=weight * did, quality=strength,
        cards=cards((details or {}).get("lineups")), shot_swing=drama[0] if drama else None, low_xg_goals=drama[1] if drama else None,
        comeback=drama[2] if drama else None, tension=weight * ex.tension_score(swing, left),
        momentum_drama=ex.momentum_drama_score(extras.get("momentum"), shots=shots, home_goals=score[0], away_goals=score[1], xg_pair=xg))[0]
