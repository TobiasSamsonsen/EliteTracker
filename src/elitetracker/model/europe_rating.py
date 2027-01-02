"""One rating for every club in Europe, and what each Norwegian club's European match showed (v10.0).

Two Kalman filters over the matches alone, no odds: what one showed is its goals and its xG, half of the xG by the touches in the two
boxes where they are known (`seen_play`). `league_forms` follows each top division by itself, every club
against its league's mean; `europe` follows, from UEFA's competitions, each league's level and what a club is there
beyond its form at home. A club's strength is the three together, in log goals: a gap of g between two clubs is
expected goals of MU * exp(+-g / 2) on neutral ground.

Two uses:

- `european_events`: the Norwegian clubs' European matches move their ratings here (`career.replay`,
  `AttackDefence`) by `share_of` what a league match would, from what each showed beyond the expected. Only
  the club itself moves; the opponent is not rated on this scale.
- `points`: a strength in rating points, POINTS_PER_STRENGTH each (what fits 7,085 European matches) from RATING_ZERO, the one number a
  club has everywhere on the site (v10.1). A gap means the same everywhere: 100 points are worth 100 in Europe's matches too. The Norwegian
  clubs' form is from both divisions in one filter (`Divisions`, `career.Ratings`), the leagues' abroad from `league_forms`, and a club's
  whole lead at home counts; the odds of UEFA's matches have their own run, where BETA of it does.

The leagues' constants were chosen on 36,000 league matches of 2018/19 to 2022/23 and judged on the 41,000 after them, the touches'
share and the noise beside xG on 27 leagues 2022-2024 and judged on 2025-2026, Europe's in the research on the Europe page's odds
(PROJECT_STATUS.md, "European odds"); the uses in "Should UEFA's competitions move a club's rating?", "v10.0" and "v10.0, part two".
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Callable, Container, Iterable

import numpy as np

# What a European match counts in a club's ratings beside a league match. v10.1 (0.5 before): the lowest point of the log loss over the xG seasons
# of 27 leagues abroad is 0.77 (95 % 0.51 to 1.03). PROJECT_STATUS.md, "The same on the xG seasons, and on those with xT".
EUROPE_SHARE = 0.75
EUROPE_SHARE_BEFORE, EUROPE_SHARE_FROM = 0.5, "2020"     # v10.0's, in the years before Eliteserien had xG
POINTS_PER_STRENGTH = 257.0
RATING_ZERO = 1500.0          # a club of strength 0, as good as the average of Europe's leagues by their level
MU = 1.38                      # goals a side in an even European match

# A league by itself: variance a week, what a new season keeps and adds, the first season's clubs, promoted ones (and
# how far below), clubs that were in Europe the two years before, the noise of a result beside two Poissons, the home
# edge, the largest surprise, xG's share of the margin and the noise with it.
Q, KEEP, NEW_SEASON = 0.0012, 0.97, 0.035
S_START, S_NEW, LOW, TOP, S_TOP = 0.6, 0.4, -0.3, 0.4, 0.4
NOISE, EDGE, CAP, XG, NOISE_XG = 2.0, 0.15, 2.5, 0.75, 0.435
LEARN = 0.002                  # how fast a league's goals and home edge follow its matches
# The touches in the two boxes stand in for half of a match's xG, each worth its league's xG a touch over the matches before that day
# (half-life in matches, and how many it takes to know it).
TOUCHES, TOUCH_HALF_LIFE, TOUCHES_KNOWN = 0.5, 120, 20
# Europe: how much of a lead at home is left there and how much of its doubt is counted; a club of a league without
# matches here and its league's level; one of a lower division; a club beyond its league; the leagues' levels.
BETA, BETA_VAR = 0.8, 0.8
E_TOP, E_S_TOP, LEVEL_OUT = 0.6, 0.35, -0.22
BELOW, S_BELOW = 0.02, 0.7
S_EUR, Q_EUR, KEEP_EUR = 0.198529, 0.000519031, 0.778
S_LEVEL, Q_LEVEL, LEVEL_COEFFICIENT = 0.338983, 0.000241958, 0.22037
# The ratings' own run has the levels move twice as fast and start twice as far apart (v10.2): clubs of strong leagues beat the others by more
# than foretold. The odds of UEFA's matches gain nothing by it with their weights and stay on the two above. PROJECT_STATUS.md, "v10.2".
RATED_LEVELS = (2 * Q_LEVEL, 2 * LEVEL_COEFFICIENT)
E_NOISE, E_XG, E_NOISE_XG, E_EDGE, Q_EDGE = 1.15852, 0.656, 1.02, 0.244444, 8.76539e-07
# A second division: how far its mean is below the first's and the doubt of it (328 cup ties between the two in England and Germany,
# 2019-2026, say about 0.75), what a season may move it, and the doubt a club's move adds.
APART, S_APART, Q_APART, S_MOVED = 0.7, 0.15, 0.02, 0.25


@dataclass(frozen=True)
class Result:
    """A match of a top division (`comp` None, `country` its league's) or of a UEFA competition. One there without goals is still to
    be played, or its result is not in yet: it is foretold and teaches nothing."""

    day: str
    home: str
    away: str
    home_goals: int | None
    away_goals: int | None
    season: int
    country: str | None = None
    comp: str | None = None
    xg: tuple[float, float] | None = None
    neutral: bool = False
    touches: tuple[float, float] | None = None      # in the other side's box


@dataclass(frozen=True)
class EuropeanEvent:
    """One Norwegian club's match in Europe, seen from the club: what it was expected to give and what it gave."""

    day: str
    team_id: str
    beyond: float                       # points of 1 (a win 1, a draw a half) beyond the expected
    goals: tuple[float, float]          # for and against
    expected: tuple[float, float]
    xg: tuple[float, float] | None = None
    # For the ratings: what each Norwegian club is in Europe after that day, its league's level and its own there ("" one that has
    # not been), and what the day moved this club. None where only the match itself is known.
    standing: dict[str, float] | None = None
    moved: float = 0.0


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _surprise(gap: float, goals: float, home: float, away: float, xg: tuple[float, float] | None,
              weights: tuple[float, float, float]) -> tuple[float, float]:
    """(how far the margin was from the gap's, in units of the gap; that number's variance)."""
    noise, share, noise_xg = weights
    margin, spread = float(home - away), goals * math.cosh(gap / 2)
    if xg:
        margin, noise = (1 - share) * margin + share * (xg[0] - xg[1]), noise * noise_xg
    return max(-CAP, min(CAP, (margin - 2 * goals * math.sinh(gap / 2)) / spread)), noise * 2 / spread


class Worth:
    """What a league's matches are worth in xG, one after the other: a match's own xG, or half of it by the touches in the two boxes, at what a
    touch has been worth there on the days before."""

    def __init__(self) -> None:
        self.xg, self.touches, self.known, self.day = 0.0, 0.0, 0, ""
        self.waiting: list[Result] = []

    def copy(self) -> Worth:
        new = Worth()
        new.xg, new.touches, new.known, new.day, new.waiting = self.xg, self.touches, self.known, self.day, list(self.waiting)
        return new

    def of(self, r: Result) -> tuple[float, float] | None:
        if r.day != self.day:
            fade = 0.5 ** (1 / TOUCH_HALF_LIFE)
            for w in self.waiting:
                self.xg, self.touches, self.known = self.xg * fade + sum(w.xg), self.touches * fade + sum(w.touches), self.known + 1
            self.waiting, self.day = [], r.day
        if r.xg and r.touches:
            self.waiting.append(r)
            if self.known >= TOUCHES_KNOWN and self.touches:
                return tuple((1 - TOUCHES) * x + TOUCHES * t * self.xg / self.touches for x, t in zip(r.xg, r.touches))
        return r.xg


def seen_play(rows: list[Result]) -> list[tuple[float, float] | None]:
    """`Worth` of each match of one league (or of UEFA's competitions), in order."""
    worth = Worth()
    return [worth.of(r) for r in rows]


def _update(x: np.ndarray, P: np.ndarray, H: np.ndarray, z: np.ndarray, noise: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    PH = P @ H.T
    K = np.linalg.solve(H @ PH + np.diag(noise), PH.T).T
    return x + K @ z, P - K @ PH.T


Form = tuple[list[str], list[float], list[float]]  # days, mean and variance after that day's match
Standing = Callable[..., float]     # a club (and its country, where that is not known) -> its league's level and its own in Europe, in log goals


def league_forms(results: Iterable[Result]) -> dict[str, Form]:
    """Each club of every top division against its league's mean, after each of its matches."""
    by: dict[str, list[Result]] = defaultdict(list)
    abroad: dict[str, list[str]] = defaultdict(list)
    for r in results:
        if r.comp is None:
            by[r.country].append(r)
        else:
            abroad[r.home].append(r.day)
            abroad[r.away].append(r.day)
    out: dict[str, Form] = defaultdict(lambda: ([], [], []))
    for rows in by.values():
        at: dict[str, int] = {}
        x, P = np.zeros(0), np.zeros((0, 0))
        season, first, goals, edge, clock = None, rows[0].season, 1.33, EDGE, rows[0].day
        play = iter(seen_play(rows))
        for (day, year), batch in groupby(rows, key=lambda r: (r.day, r.season)):
            batch = list(batch)
            if year != season:
                if season is not None:
                    x, P = x * KEEP, P * KEEP ** 2 + NEW_SEASON * np.eye(len(x))
                season = year
            for club in sorted({c for r in batch for c in (r.home, r.away)} - at.keys()):
                at[club] = len(x)
                europe = any(f"{int(day[:4]) - 2}{day[4:]}" < d < day for d in abroad.get(club, ()))
                mean, sd = (LOW, S_NEW) if season != first else (TOP, S_TOP) if europe else (0.0, S_START)
                x, P = np.append(x, mean), np.pad(P, (0, 1))
                P[-1, -1] = sd ** 2
            P[np.diag_indices(len(x))] += Q * max(0, _days(clock, day)) / 7
            clock = day
            H, z, noise = np.zeros((len(batch), len(x))), np.zeros(len(batch)), np.zeros(len(batch))
            for i, r in enumerate(batch):
                h, a = at[r.home], at[r.away]
                H[i, h], H[i, a] = 1, -1
                z[i], noise[i] = _surprise(x[h] - x[a] + edge, goals, r.home_goals, r.away_goals, next(play), (NOISE, XG, NOISE_XG))
            x, P = _update(x, P, H, z, noise)
            for r in batch:
                edge += LEARN * ((r.home_goals - r.away_goals) / goals - edge)
                goals += LEARN * ((r.home_goals + r.away_goals) / 2 - goals)
                for club in (r.home, r.away):
                    days, mean, var = out[club]
                    days.append(day)
                    mean.append(float(x[at[club]]))
                    var.append(float(P[at[club], at[club]]))
    return dict(out)


@dataclass(frozen=True)
class Side:
    """What is known of a club before a European match."""

    form: float                         # against its league's mean
    doubt: float                        # that number's variance
    own: float                          # in Europe beyond its league form
    level: float                        # its league's

    @property
    def strength(self) -> float:
        return BETA * self.form + self.own + self.level


@dataclass(frozen=True)
class Meeting:
    """A European match as it stood before its day."""

    result: Result
    gap: float                          # the home side's way, the home edge in it
    doubt: float                        # its variance
    home: Side
    away: Side


@dataclass
class Europe:
    meetings: list[Meeting]             # every European match, in order
    beyond: dict[str, float]            # a club in Europe beyond its league form
    levels: dict[str, float]            # country -> its league's level
    side: Callable[[str, str], Side]    # a club of theirs on a day after them all

    @property
    def gaps(self) -> list[tuple[Result, float]]:
        return [(m.result, m.gap) for m in self.meetings]


def europe(results: Iterable[Result], country: dict[str, str], forms: dict[str, Form], coefficients: dict[str, float], beta: float = BETA, both: Container[str] = (),
           on_day: Callable[[str, list[Result], Standing, Standing], None] | None = None,
           levels: tuple[float, float] = (Q_LEVEL, LEVEL_COEFFICIENT)) -> Europe:
    """UEFA's competitions on top of the leagues' forms. `coefficients`: UEFA's country coefficients the year the
    results begin, where the leagues' levels start from. ``beta``: how much of a club's lead at home counts, 1 for the ratings.
    ``levels``: what a week may move a league's level, and how far apart the coefficients start them; `RATED_LEVELS` for the ratings.
    ``both``: the countries whose forms are from two divisions, where a club that is not seen for long has not gone down.
    ``on_day(day, played, before, after)`` is told what every club was in Europe before a day's results and after them."""
    rows = [r for r in results if r.comp]
    play = iter(seen_play(rows))
    clubs = sorted({c for r in rows for c in (r.home, r.away)})
    nats = sorted({country.get(c, "?") for c in clubs})
    at, level = {c: i for i, c in enumerate(clubs)}, {n: len(clubs) + i for i, n in enumerate(nats)}
    ground, own = len(clubs) + len(nats), np.arange(len(clubs))
    dates: dict[str | None, list[str]] = defaultdict(list)
    for club, (days, _, _) in forms.items():
        dates[country.get(club)] += days
    for days in dates.values():
        days.sort()
    logs = {n: math.log(v) for n, v in coefficients.items() if v}
    middle, least = sum(logs.values()) / len(logs), min(logs.values())
    x = np.zeros(ground + 1)
    for n, i in level.items():
        x[i] = levels[1] * (logs.get(n, least) - middle) + LEVEL_OUT * (min(dates.get(n) or ["9"]) > rows[0].day)
    x[ground] = E_EDGE
    variance, drift = np.zeros(ground + 1), np.zeros(ground + 1)
    variance[own], variance[len(clubs):ground], variance[ground] = S_EUR ** 2, S_LEVEL ** 2, 0.03 ** 2
    drift[own], drift[len(clubs):ground], drift[ground] = Q_EUR, levels[0], Q_EDGE
    P = np.diag(variance)

    def form(club: str, day: str) -> tuple[float, float]:
        days, mean, var = forms.get(club, ((), (), ()))
        i, seen = bisect.bisect_left(days, day) - 1, dates.get(country.get(club), ())
        upto = bisect.bisect_left(seen, day)
        if upto and country.get(club) not in both and _days(seen[upto - 1], day) < 200 and upto - bisect.bisect_right(seen, days[i] if i >= 0 else "") > 80:
            return BELOW, S_BELOW ** 2        # 40 matches of its country's top division have been played without it
        if i >= 0 and _days(days[i], day) < 400:
            return mean[i], var[i] + 0.0009 * _days(days[i], day) / 7
        return E_TOP, E_S_TOP ** 2

    def side(club: str, day: str) -> Side:
        return Side(*form(club, day), float(x[at[club]]), float(x[level[country.get(club, "?")]]))

    def standing(x: np.ndarray) -> Standing:
        return lambda club, nat=None: float(x[level[nat or country.get(club, "?")]] + (x[at[club]] if club in at else 0.0))

    meetings, season, clock = [], rows[0].season, rows[0].day
    for day, batch in groupby(rows, key=lambda r: r.day):
        batch = list(batch)
        P[np.diag_indices(ground + 1)] += drift * _days(clock, day) / 7
        clock = day
        if batch[0].season != season:
            season = batch[0].season
            x[own] *= KEEP_EUR
            P[own, :] *= KEEP_EUR
            P[:, own] *= KEEP_EUR
            P[own, own] += (1 - KEEP_EUR ** 2) * S_EUR ** 2
        H, z, noise = np.zeros((len(batch), ground + 1)), np.zeros(len(batch)), np.zeros(len(batch))
        for i, (r, worth) in enumerate(zip(batch, play)):
            home, away = side(r.home, day), side(r.away, day)
            for club, sign in ((r.home, 1), (r.away, -1)):
                H[i, at[club]] += sign
                H[i, level[country.get(club, "?")]] += sign
            H[i, ground] = 0.0 if r.neutral else 1.0
            gap, doubt = beta * (home.form - away.form) + float(H[i] @ x), beta ** 2 * (home.doubt + away.doubt)
            meetings.append(Meeting(r, gap, doubt + float(H[i] @ P @ H[i]), home, away))
            if r.home_goals is not None:
                z[i], noise[i] = _surprise(gap, MU, r.home_goals, r.away_goals, worth, (E_NOISE, E_XG, E_NOISE_XG))
                noise[i] += BETA_VAR * doubt
        told = [i for i, r in enumerate(batch) if r.home_goals is not None]
        if told:
            was, (x, P) = x, _update(x, P, H[told], z[told], noise[told])
            if on_day:
                on_day(day, [batch[i] for i in told], standing(was), standing(x))
    return Europe(meetings, {c: float(x[i]) for c, i in at.items()}, {n: float(x[i]) for n, i in level.items()}, side)


class Divisions:
    """One filter over a country's two divisions, a day at a time: each club against the first division's mean, in log goals. A club keeps what is
    known of it when it moves, and the clubs that move tell how far apart the two are (`x[0]`, from `APART`)."""

    def __init__(self) -> None:
        self.x, self.P = np.array([APART]), np.array([[S_APART ** 2]])        # how far apart the divisions are, and then the clubs
        self.at: dict[str, int] = {}
        self.tier: dict[str, int] = {}                                         # 0 the first division, 1 the second
        self.goals, self.edge, self.clock = [1.33, 1.33], [EDGE, EDGE], ""
        self.worth = [Worth(), Worth()]

    def copy(self) -> Divisions:
        new = Divisions()
        new.x, new.P, new.at, new.tier = self.x.copy(), self.P.copy(), dict(self.at), dict(self.tier)
        new.goals, new.edge, new.clock, new.worth = list(self.goals), list(self.edge), self.clock, [w.copy() for w in self.worth]
        return new

    def __contains__(self, club: str) -> bool:
        return club in self.at

    def form(self, club: str) -> float:
        return float(self.x[self.at[club]])

    def doubt(self, club: str) -> float:
        return float(self.P[self.at[club], self.at[club]])

    def winter(self) -> None:
        """A new season: every club towards its own division's mean."""
        x, P, n = self.x, self.P, len(self.x)
        A = np.eye(n) * KEEP
        A[0, 0] = 1
        A[[self.at[c] for c, tier in self.tier.items() if tier], 0] = KEEP - 1
        self.x, self.P = A @ x, A @ P @ A.T + np.diag([Q_APART ** 2, *[NEW_SEASON] * (n - 1)])

    def enter(self, club: str, tier: int, mean: float = LOW, sd: float = S_NEW) -> None:
        """A club is in this division from now on; one nobody has seen stands `mean` from the division's mean."""
        if club not in self.at:
            n = self.at[club] = len(self.x)
            x, P = np.append(self.x, mean - tier * self.x[0]), np.pad(self.P, (0, 1))
            P[n, :n] = P[:n, n] = -tier * P[0, :n]
            P[n, n] = tier * P[0, 0] + sd ** 2
            self.x, self.P = x, P
        elif self.tier[club] != tier:
            self.P[self.at[club], self.at[club]] += S_MOVED ** 2
        self.tier[club] = tier

    def play(self, day: str, batch: list[tuple[Result, int]]) -> list[tuple[float, float, float]]:
        """A day's matches, each with the division it is played in. Returns for each what it did to the gap between its two clubs: half of
        what a margin one goal beyond the expected moves it, the margin it showed (goals and xG), and the one that was expected."""
        x, P, n = self.x, self.P, len(self.x)
        P[np.arange(1, n), np.arange(1, n)] += Q * max(0, _days(self.clock or day, day)) / 7
        self.clock = day
        H, z, noise = np.zeros((len(batch), n)), np.zeros(len(batch)), np.zeros(len(batch))
        for i, (r, tier) in enumerate(batch):
            h, a = self.at[r.home], self.at[r.away]
            H[i, h], H[i, a] = 1, -1
            z[i], noise[i] = _surprise(x[h] - x[a] + self.edge[tier], self.goals[tier], r.home_goals, r.away_goals, self.worth[tier].of(r), (NOISE, XG, NOISE_XG))
        PH = P @ H.T
        K = np.linalg.solve(H @ PH + np.diag(noise), PH.T).T
        self.x, self.P = x + K @ z, P - K @ PH.T
        told = []
        for i, (r, tier) in enumerate(batch):
            gap = float(H[i] @ x) + self.edge[tier]
            spread, expected = self.goals[tier] * math.cosh(gap / 2), 2 * self.goals[tier] * math.sinh(gap / 2)
            told.append((float(H[i] @ K[:, i]) / 2 / spread, float(z[i]) * spread + expected, expected))
        for r, tier in batch:
            goals = self.goals[tier]
            self.edge[tier] += LEARN * ((r.home_goals - r.away_goals) / goals - self.edge[tier])
            self.goals[tier] += LEARN * ((r.home_goals + r.away_goals) / 2 - goals)
        return told


def second_forms(first: list[Result], second: list[Result], forms: dict[str, Form]) -> dict[str, float]:
    """Each club of a country's latest second-division season against the first division's mean, as `league_forms` has the first's.

    Abroad only the page of Europe's clubs reads it. The first division's own ratings do not: what a promoted club did below foretells its
    first season no better than LOW does (PROJECT_STATUS.md, "Second divisions")."""
    play = sorted(((r, tier) for tier, rows in enumerate((first, second)) for r in rows), key=lambda p: (p[0].day, p[0].home))
    began, season, both = min(r.season for r, _ in play), None, Divisions()
    for day, batch in groupby(play, key=lambda p: p[0].day):
        batch = list(batch)
        year = max(r.season for r, _ in batch)
        if season is not None and year > season:
            both.winter()
        season = max(season or year, year)
        for r, tier in batch:
            for club in (r.home, r.away):
                both.enter(club, tier, *((0.0, S_START) if r.season == began else ()))
        both.play(day, batch)
    top, below = latest_clubs(first), latest_clubs(second)
    zero = sum(forms[c][1][-1] - both.form(c) for c in top) / len(top)          # the first's clubs stand where `league_forms` has them
    return {c: both.form(c) + zero for c in below - top}


def latest_clubs(rows: Iterable[Result]) -> set[str]:
    """A league's clubs now. In its first round a season has only the clubs that have played: until most have, the last one's stand."""
    seasons: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        seasons[r.season] |= {r.home, r.away}
    *before, latest = sorted(seasons)
    return seasons[before[-1]] if before and len(seasons[latest]) < 0.75 * len(seasons[before[-1]]) else seasons[latest]


def strengths(results: Iterable[Result], country: dict[str, str], forms: dict[str, Form], found: Europe, beta: float = BETA) -> dict[str, float]:
    """Every club of each league's latest season -> its strength in log goals. A league whose clubs have not met
    others in Europe has no level, and no strengths. From a country without a league here: its clubs in Europe this
    season or the last one, as its best."""
    clubs: dict[str, list[Result]] = defaultdict(list)
    abroad: dict[str, int] = {}
    for r in results:
        if r.comp is None:
            clubs[r.country].append(r)
        else:
            abroad |= {r.home: r.season, r.away: r.season}
    out = {}
    for n, rows in clubs.items():
        if n in found.levels:
            out |= {c: found.levels[n] + found.beyond.get(c, 0.0) + beta * forms[c][1][-1] for c in latest_clubs(rows)}
    newest = max(abroad.values(), default=0)
    return out | {c: found.levels[country[c]] + found.beyond[c] + beta * E_TOP for c, season in abroad.items()
                  if season >= newest - 1 and country.get(c) and country[c] not in clubs}


def second_strengths(results: Iterable[Result], second: dict[str, list[Result]], forms: dict[str, Form], found: Europe, beta: float = BETA) -> dict[str, tuple[str, float]]:
    """Every club of the second divisions (`second`, by country) -> (country, strength), as `strengths` has the first's."""
    first: dict[str, list[Result]] = defaultdict(list)
    for r in results:
        if r.comp is None and r.country in second:
            first[r.country].append(r)
    return {c: (n, found.levels[n] + found.beyond.get(c, 0.0) + beta * form) for n, rows in second.items() if rows and first[n] and n in found.levels
            for c, form in second_forms(first[n], rows, forms).items()}


def points(strength: float) -> float:
    """A strength as a rating, the number the site shows."""
    return RATING_ZERO + POINTS_PER_STRENGTH * strength


def share_of(event: EuropeanEvent) -> float:
    """What the match counts in the club's ratings beside a league match."""
    return EUROPE_SHARE if event.day >= EUROPE_SHARE_FROM else EUROPE_SHARE_BEFORE


def expected(gap: float) -> tuple[float, float, float]:
    """The gap in log goals -> goals for, goals against and the score (a win 1, a draw a half) two Poissons give."""
    lam, mu = MU * math.exp(gap / 2), MU * math.exp(-gap / 2)
    p = [math.exp(-lam) * lam ** k / math.factorial(k) for k in range(16)]
    q = [math.exp(-mu) * mu ** k / math.factorial(k) for k in range(16)]
    win = sum(p[i] * sum(q[:i]) for i in range(16))
    draw = sum(a * b for a, b in zip(p, q))
    return lam, mu, (win + draw / 2) / (sum(p) * sum(q))


def european_event(day: str, team_id: str, gap: float, goals: tuple[int, int], xg: tuple[float, float] | None) -> EuropeanEvent:
    """`gap` and the numbers from the club's side."""
    lam, mu, score = expected(gap)
    points = 1.0 if goals[0] > goals[1] else 0.5 if goals[0] == goals[1] else 0.0
    return EuropeanEvent(day, team_id, points - score, (float(goals[0]), float(goals[1])), (lam, mu), xg)
