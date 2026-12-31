"""Box share (v10.0): how much of the play in the two penalty areas a club has had lately, on the odds.

A match's box share is the home side's share of the touches in the opponents' box, beyond half, less the usual
edge at home and allowing for the opponent. A club's form is the mean of its last matches (half-life SHORT_HALF_LIFE),
held toward 0. It says more about the coming match than the goals and xG the ratings learn from have caught up
with: the home side's form less the away side's, beyond what the model's own expected goal difference already
implies, moves the odds by GOALS_PER_SHARE goals a unit. The number is learnt on 40 leagues abroad (t +19.7), where
it held in every season, and half of it is used, the amount Eliteserien's own seasons pick.

Eliteserien only: OBOS-ligaen has no such counts. The touches come with PitchAPI's team statistics
(`data/match_extras.json`), for a match it lacks from fotmob's page (`data/box_touches.json`). It never moves the
ratings, only the odds, as the table stakes and the lineups do. PROJECT_STATUS.md, "v10.0".
"""

from __future__ import annotations

from itertools import groupby
from typing import Iterable

from elitetracker.model.career import team_ids
from elitetracker.normalize.matches import Match

LEAGUE = "eliteserien"
FIRST_SEASON = 2021                      # the first with touches in the box
SHORT_HALF_LIFE, LONG_HALF_LIFE = 8, 50  # matches: a club's form; what its opponents are allowed for
HOME_HALF_LIFE = 300                     # league matches: the usual home edge
PRIOR_MATCHES = 1.5                      # matches of an even share a mean is held toward
SEASON_KEEPS = 0.8                       # what the matches of earlier seasons count after a winter
GOALS_PER_SHARE = 0.5 * 2.8578           # half of what it is worth abroad
USUAL, PER_EXPECTED_GOAL = -0.0349, 0.1048  # the form gap a match with this expected goal difference has anyway
POINTS_PER_GOAL = 210.0                  # rating points to a goal of expected difference
GOALS_PER_POINT = 0.0517 / 31            # log goals a side per rating point, as v9.1's table stakes

_SHORT, _LONG, _HOME = (0.5 ** (1 / n) for n in (SHORT_HALF_LIFE, LONG_HALF_LIFE, HOME_HALF_LIFE))


class BoxShare:
    """Every club's form, fed the league's matches one day at a time."""

    def __init__(self) -> None:
        self.clubs: dict[str, list[float]] = {}  # short sum and weight, long sum and weight
        self.home = [0.0, 0.0]
        self.season: int | None = None

    def copy(self) -> "BoxShare":
        other = BoxShare()
        other.clubs, other.home, other.season = {t: list(v) for t, v in self.clubs.items()}, list(self.home), self.season
        return other

    def start_season(self, season: int) -> None:
        if season != self.season:
            self.season = season
            for sums in self.clubs.values():
                sums[:] = [value * SEASON_KEEPS for value in sums]

    def form(self, team: str) -> float | None:
        """The club's form; None before its first match with a count."""
        total, weight, _, _ = self.clubs.get(team, (0.0, 0.0, 0.0, 0.0))
        return total / (weight + PRIOR_MATCHES) if weight >= 0.5 else None

    def gap(self, home: str, away: str) -> float | None:
        a, b = self.form(home), self.form(away)
        return None if a is None or b is None else a - b

    def _usual(self, team: str) -> float:
        _, _, total, weight = self.clubs.get(team, (0.0, 0.0, 0.0, 0.0))
        return total / (weight + PRIOR_MATCHES) if weight >= 0.5 else 0.0

    def observe(self, match: Match, touches: tuple[float, float] | None) -> None:
        """A match without a count still lets the older ones fade."""
        seen: dict[str, float] = {}
        if touches:
            home, away = team_ids(match)
            more = (touches[0] + 2) / (touches[0] + touches[1] + 4) - 0.5
            edge = self.home[0] / self.home[1] if self.home[1] else 0.0
            seen = {home: more - edge + self._usual(away), away: edge - more + self._usual(home)}
            self.home = [self.home[0] * _HOME + more, self.home[1] * _HOME + 1]
        else:
            self.home = [value * _HOME for value in self.home]
        for team in team_ids(match):
            short, n_short, long, n_long = self.clubs.setdefault(team, [0.0, 0.0, 0.0, 0.0])
            new = [seen[team], 1.0] * 2 if touches else [0.0] * 4
            self.clubs[team] = [short * _SHORT + new[0], n_short * _SHORT + new[1], long * _LONG + new[2], n_long * _LONG + new[3]]


def replay(matches: Iterable[tuple[int, Match]], touches: dict[str, tuple[float, float]],
           gaps: dict[str, float] | None = None, state: BoxShare | None = None) -> BoxShare:
    """Eliteserien's played matches, (season, match), one day at a time, onto a copy of `state` when given. `gaps`
    is filled with each match's form gap (home less away) as it stood before its day."""
    state = state.copy() if state else BoxShare()
    played = sorted(((season, match) for season, match in matches if match.played and season >= FIRST_SEASON),
                    key=lambda row: Match.sort_key(row[1]))
    for _, day in groupby(played, key=lambda row: row[1].date):
        day = list(day)
        state.start_season(day[0][0])
        for _, match in day:
            gap = state.gap(*team_ids(match))
            if gaps is not None and gap is not None:
                gaps[match.match_id] = gap
        for _, match in day:
            state.observe(match, touches.get(match.match_id))
    return state


def points(gap: float, expected_goals: float) -> float:
    """Rating points for the home side: `gap` from `BoxShare.gap`, `expected_goals` the model's goal difference."""
    return POINTS_PER_GOAL * GOALS_PER_SHARE * (gap - USUAL - PER_EXPECTED_GOAL * expected_goals)
