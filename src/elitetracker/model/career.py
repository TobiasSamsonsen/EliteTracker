"""One continuous rating history across every season we hold, on one scale with every club in Europe.

A club's rating is its strength in log goals, 257 points each (`europe_rating.POINTS_PER_STRENGTH`) from 1500: what it is in the two
Norwegian divisions (`europe_rating.Divisions`, one filter over both, results, xG and touches) and what the matches in UEFA's
competitions have made of Eliteserien and of the club itself there (`EuropeanEvent.standing`). The clubs abroad are measured the same way,
so a rating here and one on the list of Europe's clubs are the same number (v10.1; an Elo of Norway's own matches before it).

The ratings start once, from the final tables of the season *before* the first one we replay, and then every played match from then to
now is applied, a day at a time. Both divisions are replayed together. A club that is promoted or relegated keeps its rating and starts
meeting different opponents; one from the third tier starts below the division it comes up to (`europe_rating.LOW`).

`replay` is the one loop that does this; careers, the scoreline corpus and the backtest all read off it, so they can never disagree
about a rating.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import groupby
from typing import Callable, Iterable, Iterator

from elitetracker.model.elo import EASED_FROM
from elitetracker.model.europe_rating import POINTS_PER_STRENGTH, RATING_ZERO, S_START, Divisions, EuropeanEvent, Form, Result
from elitetracker.model.initial_ratings import TeamRating
from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match, on_pitch


@dataclass(frozen=True)
class SeasonSlice:
    """One league's matches for one season."""

    league: str
    league_name: str
    season: int
    matches: list[Match]


@dataclass
class SeasonRecord:
    season: int
    league: str
    league_name: str
    position: int
    played: int
    points: int
    goal_difference: int
    rating_start: float
    rating_end: float

    @property
    def rating_change(self) -> float:
        return self.rating_end - self.rating_start


@dataclass
class TeamCareer:
    team_id: str
    team: str
    # (date, rating, what the day moved it) after every match the club played, oldest first, and (date, rating) the day before
    # a season's first. Between two matches a rating moves a little too, by what the others' results say.
    points: list[tuple[str, float] | tuple[str, float, float]] = field(default_factory=list)
    seasons: list[SeasonRecord] = field(default_factory=list)

    @property
    def current_rating(self) -> float:
        return self.points[-1][1] if self.points else 0.0

    @property
    def peak(self) -> tuple[str, float] | None:
        return max(self.points, key=lambda point: point[1])[:2] if self.points else None

    @property
    def trough(self) -> tuple[str, float] | None:
        return min(self.points, key=lambda point: point[1])[:2] if self.points else None


def team_ids(match: Match) -> tuple[str, str]:
    return (match.home_id or match.home, match.away_id or match.away)


def relegated_values(
    league: str, teams: list[str], previous: dict[str, str], page: dict[str, float],
) -> dict[str, float]:
    """The clubs of `teams` that come down into OBOS-ligaen (in Eliteserien by
    `previous`, team -> last season's division), each with its log squad
    value from `page` against the geometric mean of `teams`' values; 0.0 for
    one without a value."""
    if league != "obosligaen":
        return {}
    down = [t for t in teams if previous.get(t) == "eliteserien"]
    if not down:
        return {}
    logs = {t: math.log(page[t]) for t in teams if page.get(t)}
    mean = sum(logs.values()) / len(logs) if logs else 0.0
    return {t: logs[t] - mean if t in logs else 0.0 for t in down}


def spared(events: Iterable[EuropeanEvent], league: str, season: int) -> set[str]:
    """The clubs the winter before `season` leaves where they are (v10.1): Eliteserien's that had a match in UEFA's
    competitions the year before. Those matches have measured them against the rest of Europe already."""
    if league != "eliteserien" or season < EASED_FROM:
        return set()
    return {event.team_id for event in events if event.day[:4] == str(season - 1)}


S_SEED = 0.35                  # the doubt of a start from the 2014 tables
TIERS = {"eliteserien": 0, "obosligaen": 1}


class Ratings:
    """Every club's rating as it stands: its form in the two divisions and what it is in Europe."""

    def __init__(self) -> None:
        self.home = Divisions()
        self.abroad: dict[str, float] = {"": 0.0}       # club -> what it is in Europe, "" one that has not been there: Eliteserien's level

    def copy(self) -> Ratings:
        new = Ratings()
        new.home, new.abroad = self.home.copy(), self.abroad
        return new

    def points(self) -> dict[str, float]:
        level, x = self.abroad[""], self.home.x
        return {club: RATING_ZERO + POINTS_PER_STRENGTH * (float(x[i]) + self.abroad.get(club, level)) for club, i in self.home.at.items()}

    def begin(self, tiers: dict[str, int], seeds: dict[str, float] | None) -> None:
        """A season's clubs, in their divisions. `seeds`: the first season's ratings from the tables before it; None after a winter."""
        if seeds is None:
            self.home.winter()
        known = [seeds[c] for c, tier in tiers.items() if not tier and c in seeds] if seeds else []
        top = sum(known) / len(known) if known else 0.0
        for club, tier in tiers.items():
            if seeds is None:
                self.home.enter(club, tier)
            elif club in seeds:                          # from the first division's mean, wherever the club is now
                self.home.enter(club, tier, (seeds[club] - top) / POINTS_PER_STRENGTH + tier * float(self.home.x[0]), S_SEED)
            else:
                self.home.enter(club, tier, 0.0, S_START)


def result_of(match: Match, shots: dict[str, tuple[float, ...]], touches: dict[str, tuple[float, float]]) -> Result | None:
    """A match as the filter reads it; None for a walkover, which is in the table and not in the ratings."""
    pitch, xg = on_pitch(match), shots.get(match.match_id) or ()
    return pitch and Result(match.date, *team_ids(match), pitch.home_goals, pitch.away_goals, int(match.date[:4]),
                            xg=(xg[0], xg[1]) if len(xg) >= 2 and None not in xg[:2] else None, touches=touches.get(match.match_id))


def play_season(
    state: Ratings, ratings: dict[str, float], matches: list[Match], *,
    shots: dict[str, tuple[float, ...]], touches: dict[str, tuple[float, float]], europe: Iterable[EuropeanEvent] = (),
    on_europe: Callable[[EuropeanEvent, float], None] | None = None, on_match: Callable[[str, float, float, float], None] | None = None,
    on_day: Callable[[str, Divisions], None] | None = None,
) -> Iterator[tuple[Match, tuple[float, float]]]:
    """A season's matches onto `state`, a day at a time. Yields each match with its clubs' ratings before the day; by then `ratings` has them
    after it. A match in Europe counts before the next day with a league match. A play-off match, whose clubs are of two divisions, is rated
    as the lower one's."""
    abroad = deque(sorted(europe, key=lambda event: event.day))

    def count_abroad(before: str | None) -> None:
        while abroad and (before is None or abroad[0].day < before):
            event = abroad.popleft()
            if event.standing is not None:
                state.abroad = event.standing
                ratings.update(state.points())
            if on_europe and event.team_id in ratings:
                on_europe(event, ratings[event.team_id])

    for day, batch in groupby(sorted(matches, key=Match.sort_key), key=lambda match: match.date):
        batch = list(batch)
        count_abroad(day)
        before = {club: ratings[club] for match in batch for club in team_ids(match)}
        played = [(result, max(state.home.tier[club] for club in team_ids(match)), match)
                  for match in batch if (result := result_of(match, shots, touches))]
        if played:
            told = state.home.play(day, [(result, tier) for result, tier, _ in played])
            ratings.update(state.points())
            if on_day:
                on_day(day, state.home)
            if on_match:
                for (_, _, match), one in zip(played, told):
                    on_match(match.match_id, *one)
        for match in batch:
            home, away = team_ids(match)
            yield match, (before[home], before[away])
    count_abroad(None)


def replay(
    slices: list[SeasonSlice],
    seeds: dict[str, float],
    *,
    shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
    on_europe: Callable[[EuropeanEvent, float], None] | None = None,
    on_match: Callable[[str, float, float, float], None] | None = None,
    on_day: Callable[[str, Divisions], None] | None = None,
    starts: dict[int, Ratings] | None = None,
) -> Iterator[tuple[int, list[SeasonSlice], dict[str, float], Iterator[tuple[Match, tuple[float, float]]]]]:
    """Replay every season in order against one shared rating table.

    Yields once per season, after the winter and once every club in it has a rating: ``(season, slices_in_season, ratings, matches)``.
    ``matches`` applies that season's played matches a day at a time, in kickoff order, yielding ``(match, (home_before, away_before))``
    once the day is in; ``ratings`` is the live table. A season is always completed before the next is yielded.

    ``shots`` maps a match to (home_xg, away_xg, ...) and ``touches`` to the touches in the other side's box; a match without is rated on
    its goals. ``playoffs`` (season -> matches) are the play-off matches after the season, rated as OBOS-ligaen's: they make no club a
    member of a division and no table. ``europe`` are the clubs' matches in UEFA's competitions, each with where the Norwegian clubs
    stand in Europe after its day (v10.0); they are not yielded, and ``on_europe(event, rating_after)`` hears of them.

    ``on_match(match_id, half, seen, expected)`` is told what a match did to the gap between its two clubs (`Divisions.play`).
    ``on_day(day, divisions)`` sees the filter after each day.
    ``starts``, when given, is filled with the state each season begins in.
    """
    shots, touches, playoffs, europe = shots or {}, touches or {}, playoffs or {}, sorted(europe, key=lambda event: event.day)
    state = Ratings()
    if europe and europe[0].standing is not None:        # the level Eliteserien is given before its clubs have met anyone
        state.abroad = {"": europe[0].standing[""]}
    first = min((slice_.season for slice_ in slices), default=None)
    for season in sorted({slice_.season for slice_ in slices}):
        in_season = [slice_ for slice_ in slices if slice_.season == season]
        tiers = {club: TIERS.get(slice_.league, 0) for slice_ in in_season for match in slice_.matches for club in team_ids(match)}
        state.begin(tiers, seeds if season == first else None)
        extra = [match for match in playoffs.get(season, []) if match.played]
        for match in extra:                              # a side from below the two divisions
            for club in team_ids(match):
                if club not in state.home:
                    state.home.enter(club, TIERS["obosligaen"])
        if starts is not None:
            starts[season] = state.copy()
        ratings = state.points()
        matches = play_season(state, ratings, [match for slice_ in in_season for match in slice_.matches if match.played] + extra, shots=shots, touches=touches,
                              europe=[event for event in europe if event.day[:4] == str(season)], on_europe=on_europe, on_match=on_match, on_day=on_day)
        yield season, in_season, ratings, matches
        for _ in matches:  # finish the season if the caller stopped early
            pass


def home_forms(
    slices: list[SeasonSlice], seeds: dict[str, float], *, shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None, playoffs: dict[int, list[Match]] | None = None,
) -> dict[str, Form]:
    """Each club's form at home after every day with a match, as `europe_rating.league_forms` has the leagues abroad after a club's own: what
    the run that places every club in Europe (`europe_rating.europe`) reads for the Norwegian ones. Nothing of Europe is in it."""
    forms: dict[str, Form] = {}
    clubs: set[str] = set()

    def on_day(day: str, home: Divisions) -> None:
        for club in clubs:
            for part, value in zip(forms.setdefault(club, ([], [], [])), (day, home.form(club), home.doubt(club))):
                part.append(value)

    starts: dict[int, Ratings] = {}
    for season, in_season, _, _ in replay(slices, seeds, shots=shots, touches=touches, playoffs=playoffs, on_day=on_day, starts=starts):
        clubs = {club for slice_ in in_season for match in slice_.matches for club in team_ids(match)}
        if forms:                                        # New Year is the winter: the ratings stand there from then on
            on_day(f"{season}-01-01", starts[season].home)
    return forms


def build_careers(
    slices: list[SeasonSlice],
    seeds: dict[str, TeamRating],
    *,
    shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> dict[str, TeamCareer]:
    """Replay every season in order and record each club's rating over time
    (the play-off matches after a season and those in Europe too, `replay`'s
    `playoffs` and `europe`)."""
    careers: dict[str, TeamCareer] = {}
    first_season = min((slice_.season for slice_ in slices), default=None)

    def career_for(team_id: str, name: str) -> TeamCareer:
        if team_id not in careers:
            careers[team_id] = TeamCareer(team_id=team_id, team=name)
        # Keep the most recent spelling of a club's name.
        careers[team_id].team = name
        return careers[team_id]

    # The rating after the winter is recorded as a snapshot the day before a season's
    # first match (a club's own first in Europe, when that comes sooner), so the
    # frontend sees the winter as its own event. The clubs still without theirs:
    pending: dict[str, float] = {}

    def snapshot(day: str, team_ids: list[str]) -> None:
        for team_id in team_ids:
            careers[team_id].points.append((str(date.fromisoformat(day) - timedelta(days=1)), round(pending.pop(team_id), 1)))

    def on_europe(event: EuropeanEvent, rating: float) -> None:
        if event.team_id in careers:
            if event.team_id in pending:
                snapshot(event.day, [event.team_id])
            careers[event.team_id].points.append((event.day, round(rating, 1), round(POINTS_PER_STRENGTH * event.moved, 1)))

    ratings_by_id = {team_id: seed.rating for team_id, seed in seeds.items()}
    for season, in_season, ratings, matches in replay(
        slices, ratings_by_id, shots=shots, touches=touches, playoffs=playoffs, europe=europe, on_europe=on_europe,
    ):
        rating_start: dict[str, float] = {}
        for slice_ in in_season:
            for match in slice_.matches:
                for team_id, name in ((match.home_id, match.home), (match.away_id, match.away)):
                    key = team_id or name
                    career_for(key, name)
                    rating_start.setdefault(key, ratings[key])

        pending.clear()
        if season != first_season:
            pending.update(rating_start)
        for match, before in matches:
            snapshot(match.date, list(pending))
            for team_id, was in zip(team_ids(match), before):
                if team_id in careers:  # a play-off side from outside the data has none
                    careers[team_id].points.append((match.date, round(ratings[team_id], 1), round(ratings[team_id] - was, 1)))

        for slice_ in in_season:
            for position, row in enumerate(table_from_matches(slice_.matches), 1):
                careers[row.team_id].seasons.append(
                    SeasonRecord(
                        season=slice_.season,
                        league=slice_.league,
                        league_name=slice_.league_name,
                        position=position,
                        played=row.played,
                        points=row.points,
                        goal_difference=row.goal_difference,
                        rating_start=round(rating_start[row.team_id], 1),
                        rating_end=round(ratings[row.team_id], 1),
                    )
                )

    return careers
