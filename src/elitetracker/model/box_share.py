"""Box share (v10.0): how much of the play a club has had lately, on the odds: the touches in the two penalty areas in
Eliteserien, the shots in OBOS-ligaen, which has no count of the touches.

A match's share is the home side's share of the count, beyond half, less the usual edge at home and allowing for the
opponent. A club's form is the mean of its last matches (half-life `Signal.half_life`), held toward 0. It says more
about the coming match than the goals and xG the ratings learn from have caught up with: the home side's form less the
away side's, beyond what the model's own expected goal difference already implies, moves the odds by
`Signal.goals_per_share` goals a unit. Those numbers are learnt on 27 leagues abroad, 2021 to 2026 (t +18.7 and +15.5),
with no Norwegian match among them; half of it is used in Eliteserien, the amount its own seasons pick. It holds for
the matches of the next `DAYS_AHEAD` days, in the season simulation too.

The touches come with PitchAPI's team statistics (`data/match_extras.json`), for a match it lacks from fotmob's page
(`data/box_touches.json`), the shots from NIFS (`data/raw/nifs_shots.json`). It never moves the ratings, only the odds,
as the table stakes and the lineups do. PROJECT_STATUS.md, "v10.0".
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import Iterable, NamedTuple

from elitetracker.model.career import team_ids
from elitetracker.normalize.matches import Match


@dataclass(frozen=True)
class Signal:
    """One division's count and what its share is worth."""

    first_season: int       # the first with the count and with xG beside it
    half_life: float        # matches: a club's form
    goals_per_share: float
    usual: float            # the form gap a match has anyway is this
    per_goal: float         # and this much more for each goal expected


SIGNALS = {
    "eliteserien": Signal(2021, 3, 0.5 * 2.4689, -0.0305, 0.0914),
    "obosligaen": Signal(2023, 3, 2.2073, -0.0253, 0.0757),
}
LONG_HALF_LIFE = 50                      # matches: what a club's opponents are allowed for
HOME_HALF_LIFE = 300                     # league matches: the usual home edge
PRIOR_MATCHES = 1.5                      # matches of an even share a mean is held toward
SEASON_KEEPS = 0.8                       # what the matches of earlier seasons count after a winter
DAYS_AHEAD = 60                          # how long a form says anything: no later match is moved by it
POINTS_PER_GOAL = 210.0                  # rating points to a goal of expected difference
GOALS_PER_POINT = 0.0517 / 31            # log goals a side per rating point, as v9.1's table stakes

_LONG, _HOME = (0.5 ** (1 / n) for n in (LONG_HALF_LIFE, HOME_HALF_LIFE))


class Gap(NamedTuple):
    """The home side's form less the away side's, and the division's numbers that price it."""

    share: float
    signal: Signal


class BoxShare:
    """Every club's form in one division, fed its matches one day at a time."""

    def __init__(self, signal: Signal) -> None:
        self.signal, self._short = signal, 0.5 ** (1 / signal.half_life)
        self.clubs: dict[str, list[float]] = {}  # short sum and weight, long sum and weight
        self.home = [0.0, 0.0]
        self.season: int | None = None

    def copy(self) -> "BoxShare":
        other = BoxShare(self.signal)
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

    def gap(self, home: str, away: str) -> Gap | None:
        a, b = self.form(home), self.form(away)
        return None if a is None or b is None else Gap(a - b, self.signal)

    def _usual(self, team: str) -> float:
        _, _, total, weight = self.clubs.get(team, (0.0, 0.0, 0.0, 0.0))
        return total / (weight + PRIOR_MATCHES) if weight >= 0.5 else 0.0

    def observe(self, match: Match, count: tuple[float, float] | None) -> None:
        """A match without a count still lets the older ones fade."""
        seen: dict[str, float] = {}
        if count:
            home, away = team_ids(match)
            more = (count[0] + 2) / (count[0] + count[1] + 4) - 0.5
            edge = self.home[0] / self.home[1] if self.home[1] else 0.0
            seen = {home: more - edge + self._usual(away), away: edge - more + self._usual(home)}
            self.home = [self.home[0] * _HOME + more, self.home[1] * _HOME + 1]
        else:
            self.home = [value * _HOME for value in self.home]
        for team in team_ids(match):
            short, n_short, long, n_long = self.clubs.setdefault(team, [0.0, 0.0, 0.0, 0.0])
            new = [seen[team], 1.0] * 2 if count else [0.0] * 4
            self.clubs[team] = [short * self._short + new[0], n_short * self._short + new[1], long * _LONG + new[2], n_long * _LONG + new[3]]


def replay(matches: Iterable[tuple[int, Match]], counts: dict[str, tuple[float, float]], state: BoxShare,
           gaps: dict[str, Gap] | None = None) -> BoxShare:
    """A division's played matches, (season, match), one day at a time, onto a copy of `state`. `gaps` is filled with
    each match's form gap as it stood before its day."""
    state = state.copy()
    played = sorted(((season, match) for season, match in matches if match.played and season >= state.signal.first_season),
                    key=lambda row: Match.sort_key(row[1]))
    for _, day in groupby(played, key=lambda row: row[1].date):
        day = list(day)
        state.start_season(day[0][0])
        for _, match in day:
            gap = state.gap(*team_ids(match))
            if gaps is not None and gap is not None:
                gaps[match.match_id] = gap
        for _, match in day:
            state.observe(match, counts.get(match.match_id))
    return state


def points(gap: Gap, expected_goals: float) -> float:
    """Rating points for the home side: `gap` from `BoxShare.gap`, `expected_goals` the model's goal difference."""
    share, signal = gap
    return POINTS_PER_GOAL * signal.goals_per_share * (share - signal.usual - signal.per_goal * expected_goals)
