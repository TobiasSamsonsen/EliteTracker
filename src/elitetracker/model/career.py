"""One continuous rating history across every season we hold.

Ratings are seeded once, from the final tables of the season *before* the first
one we replay, and then every played match from then to now is applied in
kickoff order. Nothing is re-seeded at a season boundary: a club carries its
rating from December into March, which is the whole point of tracking a career.

Both divisions are replayed together on one scale. A club that is promoted or
relegated simply keeps its rating and starts meeting different opponents.

Clubs that appear without any previous-season record -- a side coming up from
the third tier -- start at the ladder floor and are corrected by results.

`replay` is the one loop that does this; careers, the scoreline corpus and the
backtest all read off it, so they can never disagree about a rating.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Iterable, Iterator

from elitetracker.model.elo import EASED_FROM, EloConfig, era_config, model_xg, updated_pair
from elitetracker.model.europe_rating import EuropeanEvent, share_of
from elitetracker.model.initial_ratings import TeamRating, rating_for_unseeded_team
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
    # (date, rating) after every match the club played, oldest first.
    points: list[tuple[str, float]] = field(default_factory=list)
    seasons: list[SeasonRecord] = field(default_factory=list)

    @property
    def current_rating(self) -> float:
        return self.points[-1][1] if self.points else 0.0

    @property
    def peak(self) -> tuple[str, float] | None:
        return max(self.points, key=lambda point: point[1]) if self.points else None

    @property
    def trough(self) -> tuple[str, float] | None:
        return min(self.points, key=lambda point: point[1]) if self.points else None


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


def europe_points(event: EuropeanEvent, config: EloConfig) -> float:
    """What a match in Europe moves the club's rating (v10.0): `share_of` a league match's K times the result
    beyond the one expected against that opponent."""
    return share_of(event) * config.k_factor * event.beyond


def spared(events: Iterable[EuropeanEvent], league: str, season: int) -> set[str]:
    """The clubs the winter before `season` leaves where they are (v10.1): Eliteserien's that had a match in UEFA's
    competitions the year before. Those matches have measured them against the rest of Europe already."""
    if league != "eliteserien" or season < EASED_FROM:
        return set()
    return {event.team_id for event in events if event.day[:4] == str(season - 1)}


# The division whose Elo config rates a play-off match.
PLAYOFF_CONFIG_LEAGUE = "obosligaen"


def replay(
    slices: list[SeasonSlice],
    seeds: dict[str, float],
    config: EloConfig | None = None,
    shots: dict[str, tuple[float, ...]] | None = None,
    *,
    config_for: Callable[[str, int], EloConfig] | None = None,
    values: dict[int, dict[str, float]] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
    on_europe: Callable[[EuropeanEvent, float], None] | None = None,
) -> Iterator[tuple[int, list[SeasonSlice], dict[str, float], Iterator[tuple[Match, tuple[float, float]]]]]:
    """Replay every season in order against one shared rating table.

    Yields once per season, after the offseason regression and once every club
    in it has a rating: ``(season, slices_in_season, ratings, matches)``.
    ``matches`` applies that season's played matches in kickoff order, yielding
    ``(match, (home_before, away_before))`` after each update; ``ratings`` is
    the live table. A season is always completed before the next is yielded.

    ``shots`` is an optional mapping of match_id to (home_xg, away_xg, ...)
    from fotmob; when provided and config.xg_alpha > 0, the rating update
    blends the binary result with the xG-implied score (elo-v8).

    ``config_for(league, season)`` picks the Elo config each match is rated
    with -- the shipped era switch by default, a per-division sweep when one is
    being fitted. The offseason pull is taken from the same config, per
    division, so it can differ by era too; only the seeding comes from the base
    ``config``.

    ``values`` (season -> team_id -> squad value) places a club relegated into
    OBOS-ligaen by its value from the season before (elo-v15.0); without it
    such a club still takes the relegated pull, with no value shift.

    ``playoffs`` (season -> matches) are the play-off matches after the season
    (elo-v18.0): rated in kickoff order among the season's own matches, with
    OBOS-ligaen's config (the ladder is its clubs'), but outside the slices, so
    they make no club a member of a division and no table.

    ``europe`` are the clubs' matches in UEFA's competitions (v10.0): each moves
    its own club alone (`europe_points`), before that club's next league match,
    and is not yielded; ``on_europe(event, rating_after)`` hears of it. A season
    has the ones of its calendar year, and the winter after it leaves those clubs
    alone (`spared`).
    """
    config = config or EloConfig()
    config_for = config_for or (lambda league, season: era_config(season, config))
    shots = shots or {}
    values = values or {}
    playoffs = playoffs or {}
    ratings = dict(seeds)
    seasons = sorted({slice_.season for slice_ in slices})
    previous: dict[str, str] = {}
    for season in seasons:
        in_season = [slice_ for slice_ in slices if slice_.season == season]
        active: dict[str, str] = {}
        for slice_ in in_season:
            for match in slice_.matches:
                for team_id in team_ids(match):
                    active[team_id] = slice_.league

        # Mean-revert ratings across the close season (except before the first
        # replayed year, whose ratings are the deliberate seed), toward each
        # division's own mean over the teams that will actually play. Pulling
        # per division preserves the inter-division gap and leaves dormant
        # clubs untouched.
        if season != seasons[0]:
            by_league: dict[str, list[str]] = {}
            for team_id, league in active.items():
                if team_id in ratings:
                    by_league.setdefault(league, []).append(team_id)
            for league, ids in by_league.items():
                league_config = config_for(league, season)
                regression = league_config.offseason(league, season)
                if regression >= 1.0:
                    continue
                mean = sum(ratings[team_id] for team_id in ids) / len(ids)
                relegated = relegated_values(league, ids, previous, values.get(season - 1, {}))
                alone = spared(europe, league, season).intersection(ids)
                for team_id in ids:
                    if team_id in alone:
                        continue
                    if team_id in relegated:
                        goal = mean + league_config.relegated_value_pull * relegated[team_id]
                        ratings[team_id] = goal + league_config.relegated_regression * (ratings[team_id] - goal)
                    else:
                        ratings[team_id] = mean + regression * (ratings[team_id] - mean)
                if alone:                       # the division's mean stands all the same
                    lift = mean - sum(ratings[team_id] for team_id in ids) / len(ids)
                    for team_id in ids:
                        ratings[team_id] += lift
        previous = active

        extra = [match for match in playoffs.get(season, []) if match.played]
        for match in [match for slice_ in in_season for match in slice_.matches] + extra:
            for team_id in team_ids(match):
                ratings.setdefault(team_id, rating_for_unseeded_team())

        played = sorted(
            [(match, slice_.league) for slice_ in in_season for match in slice_.matches if match.played]
            + [(match, PLAYOFF_CONFIG_LEAGUE) for match in extra],
            key=lambda pair: Match.sort_key(pair[0]),
        )

        abroad = deque(sorted((event for event in europe if event.day[:4] == str(season)), key=lambda event: event.day))

        def count_abroad(before: str | None, season: int = season, abroad: deque[EuropeanEvent] = abroad) -> None:
            while abroad and (before is None or abroad[0].day < before):
                event = abroad.popleft()
                if event.team_id in ratings:
                    ratings[event.team_id] += europe_points(event, config_for("eliteserien", season))
                    if on_europe:
                        on_europe(event, ratings[event.team_id])

        def apply(season: int = season) -> Iterator[tuple[Match, tuple[float, float]]]:
            for match, league in played:
                count_abroad(match.date)
                home, away = team_ids(match)
                before = (ratings[home], ratings[away])
                pitch = on_pitch(match)
                if pitch is None:  # a walkover: in the table, not the ratings
                    yield match, before
                    continue
                match_shots = shots.get(match.match_id)
                home_xg, away_xg = model_xg(match_shots) if match_shots and len(match_shots) >= 2 else (None, None)
                ratings[home], ratings[away] = updated_pair(
                    ratings[home], ratings[away], pitch.home_goals, pitch.away_goals,
                    config_for(league, season), home_xg, away_xg,
                )
                yield match, before
            count_abroad(None)

        matches = apply()
        yield season, in_season, ratings, matches
        for _ in matches:  # finish the season if the caller stopped early
            pass


def build_careers(
    slices: list[SeasonSlice],
    seeds: dict[str, TeamRating],
    *,
    config: EloConfig | None = None,
    shots: dict[str, tuple[float, ...]] | None = None,
    config_for: Callable[[str, int], EloConfig] | None = None,
    values: dict[int, dict[str, float]] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> dict[str, TeamCareer]:
    """Replay every season in order and record each club's rating over time
    (the play-off matches after a season and those in Europe too, `replay`'s
    `playoffs` and `europe`)."""
    config = config or EloConfig()
    careers: dict[str, TeamCareer] = {}
    first_season = min((slice_.season for slice_ in slices), default=None)

    def career_for(team_id: str, name: str) -> TeamCareer:
        if team_id not in careers:
            careers[team_id] = TeamCareer(team_id=team_id, team=name)
        # Keep the most recent spelling of a club's name.
        careers[team_id].team = name
        return careers[team_id]

    # The regressed rating is recorded as a snapshot the day before a season's
    # first match (a club's own first in Europe, when that comes sooner), so the
    # frontend sees the regression as its own event instead of folding it into
    # the first match's delta. The clubs still without theirs:
    pending: dict[str, float] = {}

    def snapshot(day: str, team_ids: list[str]) -> None:
        for team_id in team_ids:
            careers[team_id].points.append((str(date.fromisoformat(day) - timedelta(days=1)), round(pending.pop(team_id), 1)))

    def on_europe(event: EuropeanEvent, rating: float) -> None:
        if event.team_id in careers:
            if event.team_id in pending:
                snapshot(event.day, [event.team_id])
            careers[event.team_id].points.append((event.day, round(rating, 1)))

    ratings_by_id = {team_id: seed.rating for team_id, seed in seeds.items()}
    for season, in_season, ratings, matches in replay(
        slices, ratings_by_id, config, shots=shots, config_for=config_for, values=values, playoffs=playoffs,
        europe=europe, on_europe=on_europe,
    ):
        rating_start: dict[str, float] = {}
        for slice_ in in_season:
            for match in slice_.matches:
                for team_id, name in ((match.home_id, match.home), (match.away_id, match.away)):
                    key = team_id or name
                    career_for(key, name)
                    rating_start.setdefault(key, ratings[key])

        pending.clear()
        if season != first_season and config.season_regression < 1.0:
            pending.update(rating_start)
        for match, _ in matches:
            snapshot(match.date, list(pending))
            for team_id in team_ids(match):
                if team_id in careers:  # a play-off side from outside the data has none
                    careers[team_id].points.append((match.date, round(ratings[team_id], 1)))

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
