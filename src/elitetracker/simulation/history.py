"""Re-run the projection as it stood at each point in the season.

Snapshots are taken **by date, not by round**. Rounds are not played in
chronological order: Eliteserien 2026 has round 12 scheduled after rounds 13-16
have already been played, and matches inside a single round can be spread over
weeks for cup and European commitments. Indexing on rounds would put those
snapshots in the wrong order and claim knowledge that did not exist yet.

For a given date we rewind: any match played after it is treated as unplayed,
ratings are replayed over what was actually known on the day, and the rest of
the season is simulated from there.

Rewinding marks later matches unplayed rather than dropping them, so every
snapshot still simulates a full fixture list and the distributions stay
comparable across dates.

The first snapshot is pre-season: nothing played, every club as the winter
left it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Callable, Iterable

from elitetracker.model.attack_defence import AttackDefence
from elitetracker.model.box_share import Gap
from elitetracker.model.career import Ratings
from elitetracker.model.elo import EloConfig
from elitetracker.model.europe_rating import EuropeanEvent
from elitetracker.model.ratings import build_rating_table
from elitetracker.normalize.matches import Match
from elitetracker.simulation.season import DEFAULT_SEED, DEFAULT_SIMULATIONS, SimulationConfig, simulate_season


@dataclass(frozen=True)
class HistoryConfig:
    # The same runs as the headline projection (the simulation is fast enough
    # now that the trend line need not be thinner than the table).
    simulations: int = DEFAULT_SIMULATIONS
    seed: int = DEFAULT_SEED
    # Cap the number of snapshots so a long season cannot blow up start-up time.
    max_snapshots: int = 20
    # One snapshot per matchweek instead (see `round_snapshot_dates`); the cap
    # no longer applies.
    by_round: bool = False


SnapshotKey = tuple[str, int, int]


@dataclass
class HistorySnapshot:
    date: str  # ISO YYYY-MM-DD; the state at the end of this day
    matches_played: int
    # The furthest round with any match played by this date. Informational
    # only -- rounds are not chronological, so nothing is ordered by it.
    latest_round: int | None
    # team id -> probability of finishing in each position, index 0 = 1st.
    positions: dict[str, list[float]]
    ratings: dict[str, float]


def as_of_date(matches: list[Match], on: str) -> list[Match]:
    """The fixture list as it looked at the end of `on` (ISO YYYY-MM-DD).

    ISO dates compare correctly as strings, which is the reason the normalizer
    stores them that way.
    """
    rewound = []
    for match in matches:
        if match.played and match.date > on:
            rewound.append(replace(match, home_goals=None, away_goals=None, played=False))
        else:
            rewound.append(match)
    return rewound


def snapshot_dates(matches: list[Match], max_snapshots: int) -> list[str]:
    """Dates worth sampling: pre-season, then match days, thinned to the cap."""
    played_dates = sorted({match.date for match in matches if match.played})
    if not played_dates:
        return []

    # Pre-season is the day before the first match was played, so the first
    # snapshot genuinely knows nothing about this season.
    preseason = (date.fromisoformat(played_dates[0]) - timedelta(days=1)).isoformat()

    candidates = [preseason, *played_dates]
    if len(candidates) <= max_snapshots:
        return candidates

    # Thin evenly, but never drop the first or last.
    step = (len(candidates) - 1) / (max_snapshots - 1)
    picked = sorted({candidates[round(index * step)] for index in range(max_snapshots)})
    if picked[-1] != candidates[-1]:
        picked.append(candidates[-1])
    return picked


def round_snapshot_dates(matches: list[Match]) -> list[str]:
    """Pre-season, then the first day each matchweek's worth of games was in.

    A matchweek is half the clubs' worth of matches (rounds are not played on
    one day, so the date is where the running total first reaches it); the
    last played day closes the list, so a part-played round still shows.
    """
    played = sorted((match for match in matches if match.played), key=lambda match: match.date)
    if not played:
        return []
    preseason = (date.fromisoformat(played[0].date) - timedelta(days=1)).isoformat()
    per_round = max(1, len({club for match in matches for club in (match.home_id or match.home, match.away_id or match.away)}) // 2)
    dates = [preseason]
    for k in range(1, len(played) // per_round + 1):
        day = played[k * per_round - 1].date
        if day != dates[-1]:
            dates.append(day)
    if played[-1].date != dates[-1]:
        dates.append(played[-1].date)
    return dates


def _latest_round(matches: list[Match], on: str) -> int | None:
    rounds = [
        match.round
        for match in matches
        if match.played and match.round is not None and match.date <= on
    ]
    return max(rounds) if rounds else None


def build_snapshot(
    on: str,
    league_matches: list[Match],
    all_matches: list[Match],
    start: Ratings,
    *,
    prior: AttackDefence | None = None,
    elo_config: EloConfig | None = None,
    config: HistoryConfig | None = None,
    shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None,
    league: str = "",
    stakes_lines: tuple[int, ...] = (),
    box_gaps: Callable[[list[Match]], dict[str, Gap]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> HistorySnapshot:
    """One history snapshot as of `on`, rewound from `league_matches` and `all_matches`. `box_gaps` works out the
    unplayed fixtures' box share from the rewound list. `europe`: the clubs' matches in Europe, those to `on` counted."""
    elo_config = elo_config or EloConfig()
    config = config or HistoryConfig()
    prior = prior or AttackDefence()

    rewound_all = as_of_date(all_matches, on)
    rewound_league = as_of_date(league_matches, on)

    ratings = build_rating_table(start, rewound_all, shots=shots, touches=touches, europe=[event for event in europe if event.day <= on])
    projection = simulate_season(
        rewound_league,
        ratings,
        ad=prior.copy().replay(rewound_all).through(on),
        config=SimulationConfig(simulations=config.simulations, seed=config.seed),
        elo_config=elo_config,
        tally_conditionals=False,  # a snapshot keeps only the finishing odds
        league=league,
        stakes_lines=stakes_lines,
        box_gaps=box_gaps(rewound_league) if box_gaps else None,
    )
    return HistorySnapshot(
        date=on,
        matches_played=projection.matches_played,
        latest_round=_latest_round(league_matches, on),
        positions={team.team_id: team.position_probabilities for team in projection.teams},
        ratings={team.team_id: ratings[team.team_id] for team in projection.teams},
    )


def build_history(
    league_matches: list[Match],
    all_matches: list[Match],
    start: Ratings,
    *,
    prior: AttackDefence | None = None,
    elo_config: EloConfig | None = None,
    config: HistoryConfig | None = None,
    shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None,
    league: str = "",
    stakes_lines: tuple[int, ...] = (),
    box_gaps: Callable[[list[Match]], dict[str, Gap]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
    cache: dict[SnapshotKey, HistorySnapshot] | None = None,
) -> list[HistorySnapshot]:
    """One snapshot per sampled date, oldest first.

    `all_matches` spans both divisions so ratings stay on one scale; only
    `league_matches` is simulated. `prior` is the attack/defence state at the
    end of the previous season; each snapshot replays the rewound season on a
    copy of it. When `cache` is provided, snapshots keyed by
    `(date, simulations, seed)` are reused and populated.
    """
    elo_config = elo_config or EloConfig()
    config = config or HistoryConfig()
    prior = prior or AttackDefence()

    dates = (
        round_snapshot_dates(league_matches)
        if config.by_round
        else snapshot_dates(league_matches, config.max_snapshots)
    )
    snapshots = []
    for on in dates:
        key: SnapshotKey = (on, config.simulations, config.seed)
        if cache is not None and key in cache:
            snapshots.append(cache[key])
            continue
        snap = build_snapshot(
            on,
            league_matches,
            all_matches,
            start,
            prior=prior,
            elo_config=elo_config,
            config=config,
            shots=shots,
            touches=touches,
            league=league,
            stakes_lines=stakes_lines,
            box_gaps=box_gaps,
            europe=europe,
        )
        if cache is not None:
            cache[key] = snap
        snapshots.append(snap)
    return snapshots
