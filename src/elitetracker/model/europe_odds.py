"""What the odds of UEFA's matches are made of beside the rating of every club in Europe (`model.europe_rating`), v11.0.

A club's strength there is its rating and two things more: a lead at home says more in a strong league (`dominance`), and a squad
can be dearer than the club's results so far (`value`). Artificial turf gives a Norwegian club more at home. `paces` follows how many
goals there are in the clubs' matches, whoever wins. The prices of the squads and the weights are made by hand, once a summer
(`experiments/improvements/europe_strengths.py` -> ``data/europe_model.json``); the rest follows from the results, so the strengths
move after every round. `simulation.europe` makes odds and goals of them.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from typing import Any, Callable, Iterable

from elitetracker.model.europe_rating import Result, Side
from elitetracker.simulation.europe import rates

# Goals in a match, in logs: what a match moves its clubs, its league, a club in Europe and a competition; what a club keeps over a
# summer; the share of xG in it. Chosen on European matches to 2024/25 (PROJECT_STATUS.md, "round five").
CLUB, LEAGUE, ABROAD, COMPETITION, KEEP, XG = 0.03, 0.003, 0.01, 0.01, 0.9, 0.5
LEAGUE_START, COMPETITION_START = 0.29, 0.27


@dataclass(frozen=True)
class Parts:
    """``data/europe_model.json``."""

    model: dict[str, float]             # goals, slope, home, shock, rho, draws (`simulation.europe`)
    dominance: float
    value: float
    turf: float
    pace: float
    line: tuple[float, float]           # a squad's usual log price by its club's strength: slope, and at 0
    worth: dict[str, list[list[Any]]]   # club -> [from day, its squad's log price, or null]

    @classmethod
    def read(cls, held: dict[str, Any]) -> Parts:
        return cls(**{k: held[k] for k in cls.__dataclass_fields__})

    def goals(self, home: float, away: float, ground: float, pace: float, turf: bool) -> list[float]:
        """The two sides' expected goals from their strengths; `ground` 0 on neutral ground, `pace` the match's own (`paces`)."""
        return [float(v) for v in rates(home - away + self.turf * turf, ground, self.model, self.pace * pace)]

    def strength(self, club: str, side: Side, day: str) -> float:
        prices = [v for since, v in self.worth.get(club, ()) if since <= day]
        return side.strength + self.dominance * side.level * side.form + (self.value * beyond(prices[-1], side.strength, self.line) if prices and prices[-1] is not None else 0.0)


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
