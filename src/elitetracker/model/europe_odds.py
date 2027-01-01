"""What the odds of UEFA's matches are made of beside the rating of every club in Europe (`model.europe_rating`), v10.0.

A club's strength there is its rating and two things more: a lead at home says more in a strong league (`dominance`), and a squad
can be dearer than the club's results so far (`value`). Artificial turf gives a Norwegian club more at home, and a lead from the
first leg takes some away in the second. `paces` follows how many
goals there are in the clubs' matches, whoever wins. The prices of the squads and the weights are made by hand, once a summer
(`experiments/improvements/europe_strengths.py` -> ``data/europe_model.json``); the rest follows from the results, so the strengths
move after every round. `simulation.europe` makes odds and goals of them.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Any, Callable, Iterable

import numpy as np

from elitetracker.model.europe_rating import Meeting, Result, Side
from elitetracker.simulation.europe import rates, score_odds

# Goals in a match, in logs: what a match moves its clubs, its league, a club in Europe and a competition; what a club keeps over a
# summer; the share of xG in it. Chosen on European matches to 2024/25 (PROJECT_STATUS.md, "round five").
CLUB, LEAGUE, ABROAD, COMPETITION, KEEP, XG = 0.03, 0.003, 0.01, 0.01, 0.9, 0.5
LEAGUE_START, COMPETITION_START = 0.29, 0.27


@dataclass(frozen=True)
class Parts:
    """``data/europe_model.json``."""

    model: dict[str, float]             # goals, slope, home, shock, rho, draws, lead (`simulation.europe`)
    dominance: float
    value: float
    turf: float
    pace: float
    line: tuple[float, float]           # a squad's usual log price by its club's strength: slope, and at 0
    worth: dict[str, list[list[Any]]]   # club -> [from day, its squad's log price, or null]

    @classmethod
    def read(cls, held: dict[str, Any]) -> Parts:
        return cls(**{k: held[k] for k in cls.__dataclass_fields__})

    def goals(self, gap: float, ground: float, pace: float) -> tuple[float, float]:
        """The two sides' expected goals from what parts them; `ground` 0 on neutral ground, `pace` the match's own (`paces`)."""
        home, away = rates(gap, ground, self.model, self.pace * pace)
        return float(home), float(away)

    def strength(self, club: str, side: Side, day: str) -> float:
        price = self.price(club, day)
        return side.strength + self.dominance * side.level * side.form + (0.0 if price is None else self.value * beyond(price, side.strength, self.line))

    def price(self, club: str, day: str) -> float | None:
        return next((v for since, v in reversed(self.worth.get(club, ())) if since <= day), None)


def beyond(worth: float, strength: float, line: tuple[float, float]) -> float:
    """What a squad's price says that the club's strength does not."""
    return worth - line[0] * strength - line[1]


def paces(results: Iterable[Result], gaps: dict[tuple[str, str, str], float]) -> tuple[dict[tuple[str, str, str], float], Callable[[str, str], float]]:
    """Log goals a side a European match has beside an even one without it: (day, home, away) -> as it stood before that day, and
    (club, competition) -> a club's half of it now. `gaps`: the same key -> the gap before it, since a favourite's match has more goals."""
    club: dict[str, float] = defaultdict(float)
    abroad: dict[str, float] = defaultdict(float)
    league, season, comp, out = {}, {}, defaultdict(lambda: COMPETITION_START), {}
    home_of: dict[str | None, set[str]] = defaultdict(set)
    group = lambda name: name if name in ("cl", "el", "ecl") else "qualifying"
    for day, same in groupby(results, key=lambda r: r.day):
        same = list(same)
        for r in same:
            if r.comp is None and season.get(r.country) != r.season:
                season[r.country] = r.season
                for c in home_of[r.country]:
                    club[c] *= KEEP
        said = []
        for r in same:
            if r.comp is None:
                home_of[r.country] |= {r.home, r.away}
                said.append(league.setdefault(r.country, LEAGUE_START) + club[r.home] + club[r.away])
            else:
                said.append(comp[group(r.comp)] + club[r.home] + club[r.away] + abroad[r.home] + abroad[r.away])
                out[day, r.home, r.away] = said[-1]
        for r, log_goals in zip(same, said):
            if r.home_goals is None:
                continue
            total = (r.home_goals + r.away_goals) / 2
            if r.xg:
                total = (1 - XG) * total + XG * sum(r.xg) / 2
            if r.comp is None:
                more = total - math.exp(log_goals)
                league[r.country] += LEAGUE * more
                for c in (r.home, r.away):
                    club[c] += CLUB * more
            else:
                more = total - math.exp(min(log_goals + math.log(math.cosh(gaps.get((day, r.home, r.away), 0.0) / 2)), 1.5))
                comp[group(r.comp)] += COMPETITION * more
                for c in (r.home, r.away):
                    abroad[c] += ABROAD * more
    return out, lambda c, name: comp[group(name)] / 2 + club[c] + abroad[c]


# -- the qualifying ----------------------------------------------------------------------------------
# The strengths are least sure there, and small trees taught on the European matches of earlier seasons see what they miss
# (PROJECT_STATUS.md, "v10.0, part two"): `TREES` of their chances in the odds. They are taught by hand with the weights
# (`experiments/improvements/ml/europe_qualifying.py` -> ``data/europe_trees.json``) and read here.
TREES = 0.35
STAGES = {"cl": 0, "el": 1, "ecl": 2}
MATCH = ("gap", "doubt", "ground", "pace", "turf", "lead", "second", "month", "stage")
SIDE = ("form", "own", "level", "strength", "price", "dominance", "value", "fast", "slow", "chances", "goals", "abroad", "rest", "matches", "matches_abroad")
NAMES = (*MATCH, *(f"{n} {side}" for side in ("home", "away", "apart") for n in SIDE))
# What a match moves a club's mean goal margin (fast, slow), xG margin, goals in its matches and margin in Europe.
MOVES = {"fast": 0.2, "slow": 0.04, "chances": 0.1, "goals": 0.06, "abroad": 0.2}


def records(results: Iterable[Result]) -> dict[tuple[str, str, str], tuple[float, float, list[list[float]]]]:
    """Every European match -> the home side's lead from a first leg (three goals at most), 1 if this is the second, and the two clubs' last columns of `SIDE`, all from before its day."""
    means: dict[str, dict[str, float]] = {n: {} for n in MOVES}
    last, matches, abroad, legs, out = {}, defaultdict(int), defaultdict(int), {}, {}
    nan = math.nan

    def move(name: str, club: str, value: float) -> None:
        held = means[name].get(club)
        means[name][club] = value if held is None else held + MOVES[name] * (value - held)
    for day, same in groupby(results, key=lambda r: r.day):
        same, today = list(same), date.fromisoformat(day).toordinal()
        for r in same:
            if r.comp:
                first = legs.get((r.comp, r.season, r.away, r.home)) if ties(r) else None
                out[day, r.home, r.away] = (float(max(-3, min(3, first))) if first is not None else 0.0, float(first is not None), [
                    [*(means[n].get(c, nan) for n in MOVES), float(min(60, today - last[c])) if c in last else nan, float(matches[c]), float(abroad[c])]
                    for c in (r.home, r.away)])
        for r in same:
            if r.home_goals is None:
                continue
            if r.comp and ties(r):
                legs[r.comp, r.season, r.home, r.away] = r.away_goals - r.home_goals
            for club, sign in ((r.home, 1), (r.away, -1)):
                margin = sign * (r.home_goals - r.away_goals)
                move("fast", club, margin)
                move("slow", club, margin)
                move("goals", club, r.home_goals + r.away_goals)
                if r.xg:
                    move("chances", club, sign * (r.xg[0] - r.xg[1]))
                if r.comp:
                    move("abroad", club, margin)
                    abroad[club] += 1
                matches[club] += 1
                last[club] = today
    return out


def ties(r: Result) -> bool:
    """Two legs, not a group: the qualifying, and the rounds from February."""
    return r.comp not in STAGES or 2 <= int(r.day[5:7]) <= 8


def columns(m: Meeting, prices: tuple[float | None, float | None], line: tuple[float, float], turf: bool, pace: float,
            record: tuple[float, float, list[list[float]]]) -> list[float]:
    """What the trees read of a match, in the order of `NAMES`; nan where nothing is known."""
    lead, second, past = record
    sides = []
    for side, price, rest in zip((m.home, m.away), prices, past):
        known = price is not None and not math.isnan(price)
        sides.append([side.form, side.own, side.level, side.strength, price if known else math.nan, side.level * side.form,
                      beyond(price, side.strength, line) if known else 0.0, *rest])
    return [m.gap, m.doubt, 0.0 if m.result.neutral else 1.0, pace, float(turf), lead, second, float(m.result.day[5:7]), float(STAGES.get(m.result.comp, 3)),
            *sides[0], *sides[1], *(a - b for a, b in zip(*sides))]


class Trees:
    """XGBoost's trees read without it: each a list of columns (-1 a leaf), values, the nodes below (left where the column is under the
    value) and whether an unknown goes left. They speak for home win, draw and away win in turn, from a start for each."""

    def __init__(self, held: dict[str, Any]) -> None:
        assert tuple(held["names"]) == NAMES, "the trees were taught on other columns"
        self.start = held["start"]
        self.trees = [(np.array(c), np.array(v, np.float32), np.array(left), np.array(right), np.array(unknown, bool)) for c, v, left, right, unknown in held["trees"]]

    def odds(self, rows: list[list[float]]) -> np.ndarray:
        X = np.array(rows, np.float32)
        total, every = np.tile(self.start, (len(X), 1)), np.arange(len(X))
        for n, (column, value, left, right, unknown) in enumerate(self.trees):
            at = np.zeros(len(X), int)
            while (column[at] >= 0).any():
                seen = X[every, column[at]]
                down = np.where(np.where(np.isnan(seen), unknown[at], seen < value[at]), left[at], right[at])
                at = np.where(column[at] >= 0, down, at)
            total[:, n % 3] += value[at]
        p = np.exp(total - total.max(1, keepdims=True))
        return p / p.sum(1, keepdims=True)


def qualifying_odds(parts: Parts, gap: float, ground: float, pace: float, trees: np.ndarray) -> tuple[tuple[float, float], list[float]]:
    """The two sides' expected goals and the odds, `TREES` of them the trees'. The goals keep their sum's level, and the gap that gives
    the odds' difference between the two sides."""
    model = {**parts.model, "draws": 0.0}                                      # the fewer draws are the competitions proper's
    p = np.array(score_odds(*parts.goals(gap, ground, pace), model)) ** (1 - TREES) * np.asarray(trees) ** TREES
    p /= p.sum()
    low, high = gap - 3, gap + 3
    for _ in range(25):
        middle = (low + high) / 2
        said = score_odds(*parts.goals(middle, ground, pace), model)
        low, high = (middle, high) if said[0] - said[2] < p[0] - p[2] else (low, middle)
    return parts.goals((low + high) / 2, ground, pace), [float(v) for v in p]
