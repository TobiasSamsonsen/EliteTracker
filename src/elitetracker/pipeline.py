"""End-to-end: normalized data in, league reports out.

This is the seam the backend API sits on. It reads only local files, so it runs
without network access and is safe to call on every server start.

Ratings come from one continuous replay of every season we hold (see
`model.career`), so the number shown against a club in 2019 and the number
shown in 2026 are on the same scale and connected by its results in between.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from elitetracker.model.attack_defence import ADConfig, AttackDefence, KEEPING_LEAGUE_ROWS, OUTCOME_BLEND, man_advantage
from elitetracker.model.career import TIERS, Ratings, SeasonSlice, TeamCareer, build_careers, replay, result_of, team_ids
from elitetracker.model.elo import MODEL_VERSION, EloConfig
from elitetracker.model.initial_ratings import SeedingConfig, initial_ratings
from elitetracker.model import box_share
from elitetracker.model import europe_rating
from elitetracker.model.europe_rating import POINTS_PER_STRENGTH, EuropeanEvent
from elitetracker.model.pricing import SURFACE_LEAGUE, elo_odds, match_odds
from elitetracker.model.probabilities import MatchProbabilities, match_probabilities
from elitetracker.model.ratings import build_rating_table
from elitetracker.model import lineup as lineup_model
from elitetracker.model import stakes as table_stakes
from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match, on_pitch
from elitetracker.normalize.standings import load_standings
from elitetracker.normalize.surfaces import SURFACE_EDGE, is_grass, surface_edge
from elitetracker.sources import europe_results
from elitetracker.sources.fotmob import (
    BOX_TOUCHES_PATH, RED_CARDS_PATH, REFEREES_PATH, SQUADS_PATH, XG_PATH, load_red_cards, load_referees, load_xg,
)
from elitetracker.sources.nifs import SHOTS_FILE
# Transfermarkt squad values per club-season, for the goals model's offseason
# pull (`ADConfig.value_pull`); `research market-values` adds a season by hand.
from elitetracker.sources.transfermarkt import MARKET_VALUES_PATH
from elitetracker.simulation.history import (
    HistoryConfig,
    HistorySnapshot,
    SnapshotKey,
    as_of_date,
    build_history,
    build_snapshot,
)
from elitetracker.simulation.playoffs import LADDER_FROM, Opponent, Playoffs
from elitetracker.simulation.season import (
    SeasonProjection, SimulationConfig, bracket_winners, kept_at, play_postseason, simulate_season,
)

NORMALIZED_DIR = Path("data/normalized")

# Ratings are seeded from this season's final tables and every season after it
# is replayed. Nothing before it is used.
SEED_SEASON = 2014


@dataclass(frozen=True)
class Band:
    """A block of finishing positions that means something, e.g. relegation."""

    label: str
    first: int  # 1-indexed, inclusive
    last: int  # inclusive
    tone: str  # a hint for the UI, not a colour


@dataclass(frozen=True)
class LeagueSpec:
    slug: str
    name: str
    bands: tuple[Band, ...]


# Position meanings follow the UEFA allocation for that season. Relegation has
# been a 16-team constant since 2009; only the European blocks move, so they
# are the only rows kept per season. Cup-displaced spots (e.g. 4th in 2018 or
# 5th in 2019) depend on who wins the cup, so they are not a league position a
# club can plan for and are left out.
_CHAMPIONS = Band("Champions", 1, 1, "champion")
_BOTTOM = (Band("Relegation play-off", 14, 14, "playoff"), Band("Relegation", 15, 16, "relegation"))
_CL = "Champions League qualification"
_EL = "Europa League qualification"
_CONF = "Conference League qualification"
# Seasons that fed older access lists, written out by hand and checked against
# each season's final table. 2016 and 2018 were Rosenborg doubles, so 4th
# reached Europe only through the cup spot passing down -- left out, like 2015
# and 2021. 2020 had no cup, so its 4th was a league place outright.
_ELITESERIEN_EUROPE: dict[int, tuple[tuple[str, int, int], ...]] = {
    2015: ((_CL, 1, 1), (_EL, 2, 3)),
    2016: ((_CL, 1, 1), (_EL, 2, 3)),
    2017: ((_CL, 1, 1), (_EL, 2, 3)),
    2018: ((_CL, 1, 1), (_EL, 2, 3)),
    2019: ((_CL, 1, 1), (_EL, 2, 3)),
    2020: ((_CL, 1, 1), (_CONF, 2, 4)),
    2021: ((_CL, 1, 1), (_CONF, 2, 3)),
    2022: ((_CL, 1, 1), (_CONF, 2, 3)),
}

# From 2023 on (the 2024-25 access list) the places follow from Norway's UEFA
# association rank alone: the ranking at the end of the European season that
# finishes in the same year (Eliteserien 2026 -> June 2026 -> 2027-28). It is
# provisional until then. These are UEFA's final ranks; `refresh` fetches the
# current season's into uefa_ranks.json beside the match files, which wins.
_UEFA_RANKS = {2023: 16, 2024: 14, 2025: 11, 2026: 14}
UEFA_RANKS_FILE = "uefa_ranks.json"


def _europe_by_rank(rank: int) -> tuple[tuple[str, int, int], ...]:
    """The league places a UEFA association rank leads into Europe.

    Access list in force since 2024-25: champions and runners-up of ranks
    7-15 enter the Champions League, third-placed teams of 7-12 the Europa
    League, fourth-placed of 7-15 and third-placed of 13-50 the Conference
    League, as do runners-up from 16 down. Ranks outside 7-50 are out of
    Norway's reach and not modelled. Revisit when UEFA changes the list.
    """
    if 7 <= rank <= 12:
        return ((_CL, 1, 2), (_EL, 3, 3), (_CONF, 4, 4))
    if 13 <= rank <= 15:
        return ((_CL, 1, 2), (_CONF, 3, 4))
    if 16 <= rank <= 50:
        return ((_CL, 1, 1), (_CONF, 2, 3))
    raise ValueError(f"no access-list rule for UEFA association rank {rank}")


def uefa_ranks(root: Path = NORMALIZED_DIR) -> dict[int, int]:
    """Norway's rank per league season: the built-in table, then the file."""
    ranks = dict(_UEFA_RANKS)
    path = Path(root) / UEFA_RANKS_FILE
    if path.exists():
        ranks.update({int(season): int(rank) for season, rank in json.loads(path.read_text(encoding="utf-8")).items()})
    return ranks


def _eliteserien_bands(season: int, ranks: dict[int, int] = _UEFA_RANKS) -> tuple[Band, ...]:
    if season in _ELITESERIEN_EUROPE:
        europe = _ELITESERIEN_EUROPE[season]
    else:
        # A season UEFA has not ranked yet takes the newest rank known.
        europe = _europe_by_rank(ranks.get(season, ranks[max(ranks)]))
    return (
        _CHAMPIONS,
        *(Band(label, first, last, "top" if label == _CL else "europe") for label, first, last in europe),
        *_BOTTOM,
    )


LEAGUE_SPECS: dict[str, LeagueSpec] = {
    "eliteserien": LeagueSpec(
        slug="eliteserien",
        name="Eliteserien",
        bands=_eliteserien_bands(max(_UEFA_RANKS)),
    ),
    "obosligaen": LeagueSpec(
        slug="obosligaen",
        name="OBOS-ligaen",
        bands=(
            _CHAMPIONS,
            Band("Promotion", 1, 2, "top"),
            Band("Promotion play-off", 3, 6, "playoff"),
            *_BOTTOM,
        ),
    ),
}

# Silver and bronze in Eliteserien: not bands of the table, but races the
# excitement rating counts (`excitement.STAKE_TONE_WEIGHT`, the report's
# `medal_stakes`). The match odds leave them out: neither results nor a
# placebo-checked close made them a model term (PROJECT_STATUS.md, "Silver and
# bronze as stakes lines").
MEDAL_BANDS = (Band("Silver", 2, 2, "silver"), Band("Bronze", 3, 3, "bronze"))


def medal_bands(slug: str, bands: tuple[Band, ...]) -> tuple[Band, ...]:
    """The medals that are a race of their own in a season with these `bands`: where the
    medal's place and the one below share a band. Where they do not, the line between them
    is the band's (2nd and the Champions League from 2024), and that is what is played for."""
    if slug != "eliteserien":
        return ()
    ends = {band.last for band in bands}
    return tuple(medal for medal in MEDAL_BANDS if medal.last not in ends)


_MATCH_FILE = re.compile(r"^(?P<league>[a-z]+)_(?P<season>\d{4})_matches\.json$")


def bands_for(spec: LeagueSpec, season: int, root: Path = NORMALIZED_DIR) -> tuple[Band, ...]:
    """The position blocks that applied to `spec` in `season`.

    OBOS-ligaen's promotion structure has been constant, so it reuses its
    static spec bands. Eliteserien's European allocation drifts year to year
    with Norway's UEFA rank; a season not yet ranked takes the newest rank.
    """
    return _eliteserien_bands(season, uefa_ranks(root)) if spec.slug == "eliteserien" else spec.bands


def _matches_path(slug: str, season: int, root: Path) -> Path:
    return root / f"{slug}_{season}_matches.json"


def _standings_path(slug: str, season: int, root: Path) -> Path:
    return root / f"{slug}_{season}_standings.json"


def load_matches(path: Path) -> list[Match]:
    with path.open(encoding="utf-8") as handle:
        return [Match(**record) for record in json.load(handle)]


def season_leagues(season: int, root: Path = NORMALIZED_DIR) -> list[str]:
    """Leagues that have normalized match data for `season`, in LEAGUE_SPECS order."""
    return [slug for slug in LEAGUE_SPECS if _matches_path(slug, season, root).exists()]


def preseason_date(season: int, root: Path = NORMALIZED_DIR) -> str | None:
    """The day before either division's first played match: the date of the
    season's pre-season view, the prediction before a ball was kicked in
    either league (a rewound report is per date and carries both). None
    while nothing has been played, when the live view is the pre-season."""
    played = [
        match.date
        for slug in season_leagues(season, root)
        for match in load_matches(_matches_path(slug, season, root))
        if match.played
    ]
    if not played:
        return None
    return (date.fromisoformat(min(played)) - timedelta(days=1)).isoformat()


def available_seasons(root: Path = NORMALIZED_DIR) -> list[int]:
    """Seasons with normalized match data for at least one league, oldest first."""
    found_seasons: set[int] = set()
    for path in root.glob("*_matches.json"):
        found = _MATCH_FILE.match(path.name)
        if found and found["league"] in LEAGUE_SPECS:
            found_seasons.add(int(found["season"]))
    return sorted(season for season in found_seasons if season > SEED_SEASON)


OSLO = ZoneInfo("Europe/Oslo")


def current_season(root: Path = NORMALIZED_DIR, *, today: date | None = None) -> int:
    """The fronted season: the latest available season whose year is not in the future.

    When next season's fixture list arrives in December, the just-finished season
    remains fronted until January 1 (midnight in Norway, wherever this runs), while
    the upcoming season stays browsable and open for table tips.
    """
    seasons = available_seasons(root)
    if not seasons:
        raise FileNotFoundError(f"no normalized match data in {root}")
    year = (today or datetime.now(OSLO).date()).year
    past_or_now = [season for season in seasons if season <= year]
    return past_or_now[-1] if past_or_now else seasons[-1]


def seed_ratings(root: Path = NORMALIZED_DIR, *, seeding: SeedingConfig | None = None):
    """Starting ratings, from the final tables of the season before the replay."""
    return initial_ratings(
        load_standings(_standings_path("eliteserien", SEED_SEASON, root)),
        load_standings(_standings_path("obosligaen", SEED_SEASON, root)),
        config=seeding,
    )


# -- the model's inputs ------------------------------------------------------
# Everything the model reads from disk sits under one data directory: the
# normalized match and standings files (and the UEFA ranks) in `root`, xg.json
# and market_values.json beside it. Each input is read once per root and kept;
# `reload_inputs` drops them all, and `inputs_digest` hashes them afresh for
# the static build's reuse check -- so an input added here is added there.

def _xg_path(root: Path) -> Path:
    return Path(root).parent / XG_PATH.name


def _values_path(root: Path) -> Path:
    return Path(root).parent / MARKET_VALUES_PATH.name


def _referees_path(root: Path) -> Path:
    return Path(root).parent / REFEREES_PATH.name


@functools.cache
def load_slices(root: Path = NORMALIZED_DIR) -> list[SeasonSlice]:
    return [
        SeasonSlice(
            league=slug,
            league_name=LEAGUE_SPECS[slug].name,
            season=season,
            matches=load_matches(_matches_path(slug, season, root)),
        )
        for season in available_seasons(root)
        for slug in season_leagues(season, root)
    ]


def build_all_careers(root: Path = NORMALIZED_DIR, *, seeding: SeedingConfig | None = None) -> dict[str, TeamCareer]:
    return build_careers(load_slices(root), seed_ratings(root, seeding=seeding), shots=shot_table(root), touches=touches_table(root),
                         playoffs=playoff_played(root), europe=europe_events(root))


@functools.cache
def season_starts(root: Path = NORMALIZED_DIR, seeding: SeedingConfig | None = None) -> dict[int, Ratings]:
    """The ratings' whole state as each season begins, its winter done. Callers `copy()` before they play on it (`build_rating_table` does)."""
    starts: dict[int, Ratings] = {}
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings(root, seeding=seeding).items()}
    for _ in replay(load_slices(root), seeds, shots=shot_table(root), touches=touches_table(root), playoffs=playoff_played(root),
                    europe=europe_events(root), starts=starts):
        pass
    return starts


@functools.cache
def shot_table(root: Path = NORMALIZED_DIR) -> dict[str, tuple[float, ...]]:
    """match_id -> expected goals: fotmob for Eliteserien, Sofascore for OBOS.

    Entries are (home_xg, away_xg) and, where the source has it, xG on target,
    npxG and the first red card's minute after them (`load_xg`); everything
    downstream reads the first two.
    """
    return {match_id: tuple(values) for match_id, values in load_xg(_xg_path(root))["matches"].items()}


@functools.cache
def red_table(root: Path = NORMALIZED_DIR) -> dict[str, float]:
    """match_id -> the home side's man advantage (`attack_defence.man_advantage`)
    for every match with a red card in `data/red_cards.json`, for the goals
    model (elo-v19.0)."""
    path = Path(root).parent / RED_CARDS_PATH.name
    return {match_id: man_advantage(reds) for match_id, reds in load_red_cards(path).items() if reds}


@functools.cache
def threat_table(root: Path = NORMALIZED_DIR) -> dict[str, tuple[float, float]]:
    """match_id -> (home_xt, away_xt), PitchAPI's expected threat from
    `data/match_extras.json`, for the goals model (elo-v20.0, `ADConfig.xt_weight`)."""
    from elitetracker.sources.pitchapi import MATCH_EXTRAS_PATH, load_match_extras

    out: dict[str, tuple[float, float]] = {}
    for match_id, entry in load_match_extras(Path(root).parent / MATCH_EXTRAS_PATH.name)["matches"].items():
        pair = (entry.get("advanced") or {}).get("xt")
        if pair and pair[0] is not None and pair[1] is not None:
            out[match_id] = (max(0.0, float(pair[0])), max(0.0, float(pair[1])))
    return out


@functools.cache
def referee_table(root: Path = NORMALIZED_DIR) -> dict[str, dict[str, Any]]:
    """match_id -> {referee, yellow, red, fouls} from `data/referees.json`."""
    return load_referees(_referees_path(root)).get("matches", {})


@functools.cache
def raw_shot_table(root: Path = NORMALIZED_DIR) -> dict[str, list[list[Any]]]:
    """match_id -> [[minute, side, xg, goal, own_goal], ...] from `data/shots.json`."""
    from elitetracker.sources.fotmob import SHOTS_PATH, load_shots

    return load_shots(Path(root).parent / SHOTS_PATH.name).get("matches", {})


# FotMob transliterated Norwegian characters (ø -> oe, å -> aa) and shortened
# middle names in earlier seasons; fold known variants to one canonical name.
_REFEREE_ALIASES: dict[str, str] = {
    "Espen Eskaas": "Espen Eskås",
    "Joergen Haugen": "Jørgen Haugen",
    "Marius Hansen Groetta": "Marius Hansen Grøtta",
    "Marius Hansen Grotta": "Marius Hansen Grøtta",
    "Mathias Stoefringshaug": "Mathias Støfringshaug",
    "Mischa Huru": "Mischa Huru Kellerhals",
    "Mischa Kellerhals": "Mischa Huru Kellerhals",
    "Mischa Schaub Kellerhals": "Mischa Huru Kellerhals",
    "Mohammad Aslam": "Mohammad Usman Aslam",
    "Usman Aslam": "Mohammad Usman Aslam",
    "Ola Nielsen": "Ola Hobber Nilsen",
    "Sivert Amland": "Sivert Øksnes Amland",
    "Sivert Oeksnes Amland": "Sivert Øksnes Amland",
    "Stian Roevig Sletner": "Stian Røvig Sletner",
    "Svein Torre Sinnes": "Svein Tore Sinnes",
}


def normalize_referee_name(name: str) -> str:
    """Map FotMob's historical spelling variants to one canonical referee name."""
    cleaned = " ".join(name.split())
    return _REFEREE_ALIASES.get(cleaned, cleaned)


@functools.cache
def shot_count_table(root: Path = NORMALIZED_DIR) -> dict[str, tuple[int, int]]:
    """match_id -> (home shots, away shots) from NIFS (`data/raw/nifs_shots.json`), OBOS-ligaen, for the goals
    model (v10.0, `ADConfig.shots_weight`). Eliteserien learns from xG and xT, where shots add nothing."""
    path = Path(root).parent / "raw" / SHOTS_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    suspect = set(data.get("suspect", ()))
    return {match.match_id: (rows[0][0], rows[1][0]) for slice_ in load_slices(root) if slice_.league == "obosligaen"
            for match in slice_.matches if (rows := data["matches"].get(match.match_id)) and match.match_id not in suspect
            and rows[0][0] + rows[1][0] > 0}


@functools.cache
def touches_table(root: Path = NORMALIZED_DIR) -> dict[str, tuple[float, float]]:
    """match_id -> each side's touches in the opponents' box, Eliteserien 2021 on: PitchAPI's
    (`data/match_extras.json`), fotmob's (`data/box_touches.json`) for a match it lacks (`model.box_share`)."""
    path = Path(root).parent / BOX_TOUCHES_PATH.name
    out = {mid: tuple(pair) for mid, pair in (json.loads(path.read_text(encoding="utf-8"))["matches"] if path.exists() else {}).items()}
    for match_id, entry in match_extras_table(root).items():
        pair = (entry.get("stats") or {}).get("touches_opp_box")
        if pair and None not in pair:
            out[match_id] = tuple(pair)
    return out


@functools.cache
def box_gap_table(root: Path = NORMALIZED_DIR) -> dict[str, box_share.Gap]:
    """match_id -> the home side's share of the play lately less the away side's before every played match: what the
    backtest prices each played match with."""
    gaps: dict[str, box_share.Gap] = {}
    for slug, signal in box_share.SIGNALS.items():
        box_share.replay(_played(root, slug), _box_counts(root, slug), box_share.BoxShare(signal), gaps)
    return gaps


def _box_counts(root: Path, slug: str) -> dict[str, tuple[float, float]]:
    return touches_table(root) if slug == "eliteserien" else shot_count_table(root)


@functools.cache
def europe_events(root: Path = NORMALIZED_DIR) -> list[EuropeanEvent]:
    """The clubs' matches in UEFA's competitions (`data/europe_ratings.json`), which move their ratings (v10.0)."""
    return europe_results.events(Path(root).parent / europe_results.RATINGS_PATH.name)


@functools.cache
def _box_before(root: Path, slug: str, season: int) -> box_share.BoxShare:
    return box_share.replay([row for row in _played(root, slug) if row[0] < season], _box_counts(root, slug), box_share.BoxShare(box_share.SIGNALS[slug]))


def box_state(slug: str, season: int, matches: list[Match], root: Path = NORMALIZED_DIR) -> box_share.BoxShare | None:
    """Every club's share of the play lately after the played matches of `matches`, a view of `season`; None before there are counts."""
    if season < box_share.SIGNALS[slug].first_season:
        return None
    state = box_share.replay([(season, m) for m in matches], _box_counts(root, slug), _box_before(root, slug, season))
    state.start_season(season)
    return state


def fixture_box_gaps(slug: str, season: int, matches: list[Match], root: Path = NORMALIZED_DIR) -> dict[str, box_share.Gap]:
    """match_id -> the home side's share of the play lately less the away side's, as it stands, for every unplayed
    fixture it still says something about (`box_until`)."""
    state = box_state(slug, season, matches, root)
    until = box_until(matches) if state and matches else ""
    gaps = {m.match_id: state.gap(*team_ids(m)) for m in matches if not m.played and m.date <= until}
    return {match_id: gap for match_id, gap in gaps.items() if gap is not None}


def box_until(matches: list[Match]) -> str:
    """The last day a club's form now moves the odds: `box_share.DAYS_AHEAD` after the last match played, or after the
    first of the season before it starts."""
    last = max((m.date for m in matches if m.played), default=None) or min(m.date for m in matches)
    return (date.fromisoformat(last) + timedelta(days=box_share.DAYS_AHEAD)).isoformat()


def stakes_lines(slug: str, season: int, matches: list[Match], root: Path = NORMALIZED_DIR) -> tuple[int, ...]:
    """The lines of the table the stakes term measures from (`model.stakes`):
    the edges of the season's bands."""
    return table_stakes.lines(bands_for(LEAGUE_SPECS[slug], season, root), len(table_from_matches(matches)))


@functools.cache
def stakes_table(root: Path = NORMALIZED_DIR) -> dict[str, float]:
    """match_id -> P_home - P_away for every played match in the run-in
    (`model.stakes`), from the table before its date: what the backtest
    prices each played match with."""
    out: dict[str, float] = {}
    for slice_ in load_slices(root):
        lines = stakes_lines(slice_.league, slice_.season, slice_.matches, root)
        out.update(table_stakes.season_gaps(slice_.matches, lines))
    return out


@functools.cache
def lineup_history(root: Path = NORMALIZED_DIR) -> dict[str, dict[str, Any]]:
    """match_id -> PitchAPI lineup for every Eliteserien match on file: 2021-2024 from the archive, 2025 on from
    ``lineups.json`` (refreshed as matches are played). The lineup term's history (`model.lineup`, v9.0)."""
    from elitetracker.sources.pitchapi import LINEUPS_ARCHIVE_PATH, LINEUPS_PATH, load_lineups

    out: dict[str, dict[str, Any]] = {}
    for name in (LINEUPS_ARCHIVE_PATH.name, LINEUPS_PATH.name):
        path = Path(root).parent / name
        if path.exists():
            out.update(load_lineups(path).get("matches", {}))
    return out


def _played(root: Path, slug: str = "eliteserien") -> list[tuple[int, Match]]:
    return [(s.season, m) for s in load_slices(root) if s.league == slug for m in s.matches if m.played]


@functools.cache
def lineup_table(root: Path = NORMALIZED_DIR) -> dict[str, float]:
    """match_id -> Elo for the home side from the two XIs (`model.lineup`, v9.0), walk-forward, for every
    played Eliteserien match both of whose sides can be measured: what the backtest prices each match with."""
    from elitetracker.model import lineup

    lineups = lineup_history(root)
    out: dict[str, float] = {}

    def score(season: int, match: Match, model: lineup.LineupModel) -> None:
        home, away = lineup.xi_of(lineups[match.match_id].get("home")), lineup.xi_of(lineups[match.match_id].get("away"))
        shift = model.shift(season, match.home_id, match.away_id, home, away) if home and away else None
        if shift:
            out[match.match_id] = shift

    lineup.walk(_played(root), lineups, on_match=score)
    return out


@functools.cache
def prediction_shifts(root: Path = NORMALIZED_DIR) -> dict[str, float]:
    """match_id -> everything that moves a played match's prediction beyond the ratings, in the stakes term's
    units (P_home - P_away; `model.stakes`): the run-in's table stakes and, from v9.0, the two XIs
    (`lineup_table`, Elo over STAKES_ELO). What the shipped model's backtest prices each match with."""
    out = dict(stakes_table(root))
    for match_id, elo in lineup_table(root).items():
        out[match_id] = out.get(match_id, 0.0) + elo / table_stakes.STAKES_ELO
    return out


@functools.cache
def _lineup_model(root: Path) -> Any:
    from elitetracker.model import lineup

    return lineup.walk(_played(root), lineup_history(root))


def fixture_lineups(slug: str, season: int, matches: list[Match], root: Path = NORMALIZED_DIR) -> dict[str, float]:
    """match_id -> Elo for the home side for each unplayed Eliteserien fixture whose two XIs are confirmed
    (``lineups_confirmed.json``, refreshed in the 90 minutes before kick-off), from every lineup played so far."""
    from elitetracker.model import lineup
    from elitetracker.sources.pitchapi import CONFIRMED_LINEUPS_PATH, load_lineups

    path = Path(root).parent / CONFIRMED_LINEUPS_PATH.name
    if slug != "eliteserien" or not path.exists():
        return {}
    confirmed = load_lineups(path).get("matches", {})
    todo = [m for m in matches if not m.played and m.match_id in confirmed]
    if not todo:
        return {}
    model = _lineup_model(root)
    out: dict[str, float] = {}
    for match in todo:
        home, away = lineup.xi_of(confirmed[match.match_id].get("home")), lineup.xi_of(confirmed[match.match_id].get("away"))
        shift = model.shift(season, match.home_id, match.away_id, home, away) if home and away else None
        if shift:
            out[match.match_id] = shift
    return out


@functools.cache
def market_values(root: Path = NORMALIZED_DIR) -> dict[int, dict[str, float]]:
    """season -> team_id -> squad value in EUR, as Transfermarkt listed it that
    season. A season's pull reads the season before, so a missing file or
    season only switches the value pull off."""
    return _read_values(_values_path(root))


def _read_values(path: Path) -> dict[int, dict[str, float]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    return {int(season): {team_id: entry["total"] for team_id, entry in clubs.items() if entry.get("total")}
            for season, clubs in raw.items()}


@functools.cache
def prior_attack_defence(root: Path, season: int) -> AttackDefence:
    """Attack/defence ratings at the end of the season before `season`.

    Every season before it is replayed once and kept; callers `copy()` the
    state before replaying the season they are reporting on.
    """
    slices = load_slices(root)
    return AttackDefence.from_slices(slices, ADConfig(), shots=shot_table(root), values=market_values(root),
                                     reds=red_table(root), threat=threat_table(root), counts=shot_count_table(root),
                                     europe=europe_events(root)).replay(
        [match for slice_ in slices if slice_.season < season for match in slice_.matches]
    )


@functools.cache
def season_end_rates(root: Path) -> dict[tuple[str, int], list[tuple[float, float]]]:
    """Each division's clubs as they ended each season, in expected goals for
    and against per match against an average side (the table's `attack` and
    `defence`). Every season is replayed once, in order."""
    slices = load_slices(root)
    ad = AttackDefence.from_slices(slices, ADConfig(), shots=shot_table(root), values=market_values(root),
                                   reds=red_table(root), threat=threat_table(root), counts=shot_count_table(root),
                                   europe=europe_events(root))
    rates: dict[tuple[str, int], list[tuple[float, float]]] = {}
    for season in available_seasons(root):
        ad.replay([match for slice_ in slices if slice_.season == season for match in slice_.matches]).through(f"{season}-12-31")
        for slug in LEAGUE_SPECS:
            clubs = sorted(team for (year, team), league in ad.divisions.items()
                           if year == season and league == slug and team in ad.attack)
            rates[(slug, season)] = [ad.rates_against_average(team, slug, season) for team in clubs]
    return rates


@functools.cache
def first_xg_seasons(root: Path) -> dict[str, int]:
    """Each division's first season with xG for at least 90% of its played
    matches (Eliteserien 2020; OBOS-ligaen 2023, at 92%). Every season before
    it has none, so its ratings stand on goals alone."""
    shots = shot_table(root)
    first: dict[str, int] = {}
    for slice_ in sorted(load_slices(root), key=lambda slice_: slice_.season):
        played = [match for match in slice_.matches if match.played]
        if played and sum(match.match_id in shots for match in played) >= 0.9 * len(played):
            first.setdefault(slice_.league, slice_.season)
    return first


def attack_trend(slug: str, season: int, root: Path = NORMALIZED_DIR) -> dict[str, Any] | None:
    """The attack map's trend line, from the seasons of `slug` before `season`
    rated the same way: the sums of squares and products of each season's
    clubs, centred on that season's own mean. The page adds the clubs of the
    day it shows and fits the slope by orthogonal regression.

    Sixteen clubs leave one season's slope to chance (Eliteserien's ran from
    -0.42 to -1.29 between seasons, OBOS-ligaen's went flat mid-2026), so the
    seasons are pooled; the centring keeps a division's scoring level, which
    moves from year to year, out of the slope. Ratings from xG and ratings from
    goals alone are not one measure, so a season from the division's first xG
    season on pools only with those, and one before it only with the seasons
    before it. Only earlier seasons count, so a view never changes when a later
    season is played. None before there is one.
    """
    rates = season_end_rates(Path(root))
    first_xg = first_xg_seasons(Path(root)).get(slug)
    since = first_xg if first_xg is not None and season >= first_xg else None
    seasons = [
        year for (league, year), clubs in rates.items()
        if league == slug and year < season and len(clubs) > 1
        and (year >= since if since is not None else first_xg is None or year < first_xg)
    ]
    sxx = syy = sxy = 0.0
    for year in seasons:
        clubs = rates[(slug, year)]
        mean_for = sum(scored for scored, _ in clubs) / len(clubs)
        mean_against = sum(conceded for _, conceded in clubs) / len(clubs)
        for scored, conceded in clubs:
            sxx += (scored - mean_for) ** 2
            syy += (conceded - mean_against) ** 2
            sxy += (scored - mean_for) * (conceded - mean_against)
    if not seasons:
        return None
    return {"sxx": round(sxx, 6), "syy": round(syy, 6), "sxy": round(sxy, 6), "first": min(seasons)}


def reload_inputs() -> None:
    """Forget every input read so far: the next read takes the files as they are now."""
    for loader in (load_slices, shot_table, threat_table, shot_count_table, raw_shot_table, referee_table, stakes_table, market_values,
                   prior_attack_defence, season_end_rates, first_xg_seasons, match_performance,
                   season_starts, lineup_history, lineup_table, prediction_shifts, _lineup_model, touches_table, box_gap_table,
                   _box_before, europe_events):
        loader.cache_clear()


# `inputs_digest` runs once per view, over the same files: each file is read every time, so a changed one
# is always seen, but parsed and written out once per content. A record is kept as the JSON it is hashed as.
def _record_json(record: dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False, default=str)


@functools.lru_cache(maxsize=256)
def _match_records(blob: bytes) -> tuple[tuple[str, str, bool, str, str], ...]:
    """(match id, date, played, record, the record with its result taken out) per match of a matches file."""
    rows = []
    for record in json.loads(blob):
        match = Match(**record)
        full = asdict(match)
        hidden = {**full, "played": False, "home_goals": None, "away_goals": None}
        rows.append((match.match_id, match.date, match.played, _record_json(full), _record_json(hidden)))
    return tuple(rows)


@functools.lru_cache(maxsize=4)
def _xg_records(blob: bytes) -> tuple[tuple[str, str], ...]:
    """(match id, record) per match of xg.json."""
    return tuple((match_id, _record_json({"match_id": match_id, "xg": values}))
                 for match_id, values in sorted(json.loads(blob).get("matches", {}).items()))


def inputs_digest(root: Path = NORMALIZED_DIR, season: int | None = None, asof: str | None = None) -> str:
    """A digest of every input a view of (`season`, `asof`) reads, taken from
    the files as they are now; with no `season`, of every input of every
    season (careers.json).

    With `asof` set, only results played on or before that date count, which
    is what makes a rewound view reusable. Unplayed fixtures always count: the
    view lists future fixtures, so a rescheduled match changes it whatever the
    date. A live view (`asof=None`) sees every result of its season, so any
    change to it invalidates it -- as it must.

    A season's view reads that season and the ones before it, never later
    seasons' matches or xG (checked: building 2016 and 2018 from a root holding
    only the files up to 2018 gives the same reports but for the list of seasons
    on offer), so with `season` set the later files are left out and a new
    weekend of 2026 does not restamp 2015-2025. The seasons on offer
    (`league.seasons`, `current_season`) are stamped themselves: a new season
    file changes them once a year.
    """
    root = Path(root)
    # Seed ratings come from the 2014 tables, which every view replays from.
    extras = [hashlib.sha256(standings.read_bytes()).hexdigest() for standings in sorted(root.glob("*_standings.json"))]

    shot_dates: dict[str, str] = {}
    unplayed: set[str] = set()
    records: list[str] = []
    for path in sorted(root.glob("*_matches.json")):
        found = _MATCH_FILE.match(path.name)
        if season is not None and found and int(found["season"]) > season:
            continue
        for match_id, day, played, record, hidden in _match_records(path.read_bytes()):
            shot_dates[match_id] = day
            if not played:
                unplayed.add(match_id)
            # A rewound view shows every match after its date as unplayed,
            # whether or not it has since been played -- the result is not
            # knowable back then. Both states must therefore hash the same,
            # or every fixture would churn the stamp of every earlier rewind.
            records.append(hidden if asof and played and day > asof else record)

    # The play-off matches move the ratings and the play-off's chances: as the
    # match files, a later season's left out and a result after `asof` unplayed.
    for year, fixtures in sorted(playoff_matches(root).items()):
        if season is not None and year > season:
            continue
        for fixture in fixtures:
            record = {"playoff": year, **fixture}
            if asof and fixture["played"] and fixture["date"] > asof:
                record.update(played=False, home_goals=None, away_goals=None, eliminated=None)
            records.append(_record_json(record))

    # Only xG for matches this view knows about. xG arriving for a later match
    # (a later date, or a later season) must not invalidate an earlier view.
    scoped = season is not None
    xg_path = _xg_path(root)
    records += [
        record
        for match_id, record in (_xg_records(xg_path.read_bytes()) if xg_path.exists() else ())
        if (match_id in shot_dates if scoped else True) and (asof is None or shot_dates.get(match_id, "") <= asof)
    ]
    # xT (elo-v20.0) the same way: it can land after the match's xG.
    records += [
        _record_json({"match_id": match_id, "xt": values})
        for match_id, values in sorted(threat_table(root).items())
        if (match_id in shot_dates if scoped else True) and (asof is None or shot_dates.get(match_id, "") <= asof)
    ]
    # OBOS-ligaen's shots (v10.0) the same way.
    records += [
        _record_json({"match_id": match_id, "shots": counts})
        for match_id, counts in sorted(shot_count_table(root).items())
        if (match_id in shot_dates if scoped else True) and (asof is None or shot_dates.get(match_id, "") <= asof)
    ]
    # Eliteserien's touches in the box (v10.0) the same way.
    records += [
        _record_json({"match_id": match_id, "box": touches})
        for match_id, touches in sorted(touches_table(root).items())
        if (match_id in shot_dates if scoped else True) and (asof is None or shot_dates.get(match_id, "") <= asof)
    ]
    # The clubs' matches in Europe (v10.0): those of the season's year and before, to `asof`.
    records += [
        _record_json({"europe": asdict(event)}) for event in europe_events(root)
        if (season is None or int(event.day[:4]) <= season) and (asof is None or event.day <= asof)
    ]
    # The red cards (elo-v19.0) the same way: one can land, or be corrected, on its own.
    records += [
        _record_json({"match_id": match_id, "reds": reds})
        for match_id, reds in sorted(load_red_cards(Path(root).parent / RED_CARDS_PATH.name).items())
        if reds and (match_id in shot_dates if scoped else True) and (asof is None or shot_dates.get(match_id, "") <= asof)
    ]
    # The attendance of the season's own results (NIFS), which can land after them.
    if scoped:
        from elitetracker.model.excitement import match_crowd

        crowds = {mid: match_crowd(mid, season) for mid, day in sorted(shot_dates.items())
                  if day[:4] == str(season) and (asof is None or day <= asof)}
        records.append(_record_json({"crowds": {mid: crowd for mid, crowd in crowds.items() if crowd is not None}}))
    seasons = available_seasons(root)
    extras.append(repr(seasons))
    extras.append(repr(current_season(root) if seasons else None))

    # The lineup term (v9.0): a live view prices its coming fixtures with their confirmed XIs, measured against
    # every lineup played so far; careers.json's performance tables come from the backtest, which reads every
    # played lineup. A rewound view never knew a confirmed XI, so none of this stamps it.
    from elitetracker.sources.pitchapi import CONFIRMED_LINEUPS_PATH, LINEUPS_ARCHIVE_PATH, LINEUPS_PATH, load_lineups

    lineup_files = [hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
                    for path in (root.parent / LINEUPS_ARCHIVE_PATH.name, root.parent / LINEUPS_PATH.name)]
    if season is None:
        extras += lineup_files
    elif asof is None:
        confirmed_path = root.parent / CONFIRMED_LINEUPS_PATH.name
        confirmed = load_lineups(confirmed_path).get("matches", {}) if confirmed_path.exists() else {}
        coming = {mid: {side: entry.get(side) for side in ("home", "away")}
                  for mid, entry in sorted(confirmed.items()) if mid in unplayed}
        if coming:
            records.append(_record_json({"confirmed_lineups": coming}))
            extras += lineup_files

    # The goals model's offseason pull reads each season's squad values from
    # the season before, so only the pages before this season count.
    records += [
        _record_json({"values": year, "clubs": clubs})
        for year, clubs in sorted(_read_values(_values_path(root)).items()) if season is None or year < season
    ]

    # The European places come from Norway's UEFA rank, which the refresh
    # updates in a data file rather than in code; a new rank must rebuild.
    extras.append(repr(bands_for(LEAGUE_SPECS["eliteserien"], season, root)) if season else repr(uefa_ranks(root)))
    blob = f"[{', '.join(records)}]"
    return hashlib.sha256("\n".join(extras + [blob]).encode("utf-8")).hexdigest()


def build_history_snapshot(
    slug: str,
    season: int,
    on: str,
    *,
    root: Path = NORMALIZED_DIR,
    elo_config: EloConfig | None = None,
    seeding: SeedingConfig | None = None,
    config: HistoryConfig | None = None,
) -> HistorySnapshot:
    """One history snapshot for `(slug, season)` as of `on`, using the exact
    same inputs `build_report` passes to `build_history`."""
    elo_config = elo_config or EloConfig()
    by_league = {other: load_matches(_matches_path(other, season, root)) for other in season_leagues(season, root)}
    all_matches = [match for league_matches in by_league.values() for match in league_matches]
    matches = by_league[slug]
    return build_snapshot(
        on,
        matches,
        all_matches,
        season_starts(root, seeding)[season],
        prior=prior_attack_defence(root, season),
        elo_config=elo_config,
        config=config,
        shots=shot_table(root),
        touches=touches_table(root),
        league=slug,
        stakes_lines=stakes_lines(slug, season, matches, root),
        box_gaps=functools.partial(fixture_box_gaps, slug, season, root=root),
        europe=europe_events(root),
    )


def build_report(
    slug: str,
    season: int | None = None,
    *,
    root: Path = NORMALIZED_DIR,
    elo_config: EloConfig | None = None,
    seeding: SeedingConfig | None = None,
    simulation: SimulationConfig | None = None,
    history: HistoryConfig | None = None,
    asof: str | None = None,
    share: dict[str, SeasonProjection] | None = None,
    history_cache: dict[SnapshotKey, HistorySnapshot] | None = None,
) -> dict[str, Any]:
    """Ratings, table, odds, finishing-position matrix and its history.

    With `asof` set to an ISO date, the whole report is rewound: results after
    that day are treated as unplayed, so it shows what the site would have said
    on the evening of that date. Nothing else about the pipeline changes --
    the rewind happens once, on the fixture list, and everything downstream
    follows from it.
    """
    spec = LEAGUE_SPECS[slug]
    elo_config = elo_config or EloConfig()
    season = season or current_season(root)
    begun = season_starts(root, seeding)[season]

    # Both divisions feed the rating replay so promoted and relegated sides
    # stay on one scale; only this league is tabled and simulated (the other
    # one only as far as its side of the play-off).
    by_league = {other: load_matches(_matches_path(other, season, root)) for other in season_leagues(season, root)}

    # The slider spans every day this league actually played, taken from the
    # full fixture list so the range does not shrink as you rewind.
    matchdays = _matchdays(by_league[slug])

    if asof:
        by_league = {other: as_of_date(league_matches, asof) for other, league_matches in by_league.items()}
    all_matches = [match for league_matches in by_league.values() for match in league_matches]
    matches = by_league[slug]

    shots, touches = shot_table(root), touches_table(root)
    # The play-off matches played by then move the ratings too (elo-v18.0), so a
    # finished one reprices the matches after it; the goals model leaves them out.
    # So do those in Europe (v10.0), in both models.
    through = asof or f"{season}-12-31"
    europe = [event for event in europe_events(root) if event.day[:4] == str(season) and event.day <= through]
    rated = all_matches + playoff_played(root, asof).get(season, [])
    ratings = build_rating_table(begun, rated, shots=shots, touches=touches, europe=europe)
    prior = prior_attack_defence(root, season)
    start = prior.copy()
    start.start_season(season)
    ad = prior.copy().replay(all_matches)
    ad.start_season(season)
    ad.through(through)
    share = share if share is not None else {}
    surface = slug == SURFACE_LEAGUE
    lines = stakes_lines(slug, season, matches, root)
    bands = bands_for(spec, season, root)
    live_table = table_from_matches(matches)
    # The confirmed XIs of the fixtures about to kick off (v9.0); a rewound view never knew them.
    xi_shifts = {} if asof else fixture_lineups(slug, season, matches, root)
    projection = _base_run(slug, season, root, by_league, ratings, ad, simulation, elo_config, share, asof)
    _postseason(slug, season, root, by_league, ratings, ad, simulation, elo_config, projection, share, asof)
    stakes_inputs = (
        projection.conditionals,
        # The clubs, in the live table's order, which is the order
        # simulate_season works in (a position index is one in this list).
        [row.team_id for row in live_table],
        [game for game in matches if not game.played],
        {team.team_id: team.position_probabilities for team in projection.teams},
        bands_for(spec, season, root),
        simulation,
    )
    high_stakes = _compute_high_stakes(*stakes_inputs)
    from elitetracker.model.excitement import STAKE_TONE_WEIGHT
    medals = medal_bands(slug, bands)
    rival_watch = _rival_watch(
        projection.rivals, projection.rival_runs, stakes_inputs[1], stakes_inputs[2], stakes_inputs[3],
        bands, simulation,
    )
    fixtures = _fixtures_payload(matches, ratings, elo_config, ad, league=slug,
                                 stakes=table_stakes.fixture_gaps(matches, lines), lineups=xi_shifts,
                                 box_gaps=fixture_box_gaps(slug, season, matches, root))
    box = box_state(slug, season, matches, root)
    _add_swings(fixtures, _contender_legs(*stakes_inputs[:4], (*bands, *medals), simulation), rival_watch)

    return {
        "league": {
            "slug": spec.slug,
            "name": spec.name,
            "season": season,
            "seasons": available_seasons(root),
            "current_season": current_season(root),
            "matchdays": matchdays,
            # The slider's first stop, before its matchdays (see preseason_date).
            "preseason": preseason_date(season, root),
            "asof": asof,
            "bands": [
                {"label": band.label, "first": band.first, "last": band.last, "tone": band.tone}
                for band in bands_for(spec, season, root)
            ],
        },
        "model": {
            "version": MODEL_VERSION,
            # The compare tool adds the surface edge to a fictional Eliteserien
            # match: the edge and which of the division's clubs play on grass.
            **({"surface": {"edge": SURFACE_EDGE, "grass": sorted(
                row.team_id for row in live_table
                if is_grass(row.team_id, max((m.date for m in matches), default=f"{season}-12-31")))}}
               if surface else {}),
            "home_advantage": elo_config.home_advantage,
            "home_advantage_beta": elo_config.home_advantage_beta,
            "draw_base": elo_config.draw_base,
            "draw_scale": elo_config.draw_scale,
            # How the ratings learn (model.europe_rating): xG's share of what a match showed, the touches' share of that
            # xG, what a winter keeps of a club's distance from its division's mean, and the points a unit of strength is.
            "rating": {"xg": europe_rating.XG, "touches": europe_rating.TOUCHES, "keep": europe_rating.KEEP, "points": POINTS_PER_STRENGTH},
            "finishing_regression": ad.config.finishing_regression,
            "seed_season": SEED_SEASON,
            "simulations": projection.simulations,
            "seed": projection.seed,
            "strength_sd": projection.strength_sd,
            # The table-stakes term in the run-in (model.stakes): rating points
            # and log goals per unit of pressure difference, from `from` played.
            "stakes": {"elo": table_stakes.STAKES_ELO, "goals": table_stakes.STAKES_GOALS,
                       "tau": table_stakes.STAKES_TAU, "power": table_stakes.STAKES_POWER,
                       "last_rounds": table_stakes.STAKES_LAST_ROUNDS, "last_boost": table_stakes.STAKES_LAST_BOOST,
                       "from": table_stakes.STAKES_FROM},
            # The confirmed XIs on a fixture's odds (model.lineup, v9.0): Elo per missing regular and per
            # unit of rating gap to the stand-ins, from a side's match `from`. Eliteserien only.
            **({"lineup": {"per_regular": round(lineup_model.ELO_PER_REGULAR, 1),
                           "per_gap": round(lineup_model.ELO_PER_GAP, 1),
                           "from": lineup_model.MIN_MATCHES + 1}} if slug == "eliteserien" else {}),
            # The clubs' share of the play lately on the odds (model.box_share, v10.0): the compare tool prices with it too.
            **({"box_share": {
                "of": "touches" if slug == "eliteserien" else "shots", "half_life": box.signal.half_life, "until": box_until(matches),
                "points": round(box_share.POINTS_PER_GOAL * box.signal.goals_per_share, 2), "usual": box.signal.usual,
                "per_goal": box.signal.per_goal, "points_per_goal": box_share.POINTS_PER_GOAL,
                "goals_per_point": round(box_share.GOALS_PER_POINT, 7),
                "teams": {row.team_id: round(form, 4) for row in live_table if (form := box.form(row.team_id)) is not None},
            }} if box else {}),
            "matches_played": projection.matches_played,
            "matches_remaining": projection.matches_remaining,
            # Median points per finishing position. Not shown on the site since the
            # table's threshold lines went (December 2026): "Poengkravet" reads place_points.
            "position_points": projection.position_points,
            # The share of runs each finishing position (row) ended on each points total, the first
            # column `from` points: what a place takes. Only while there are matches left.
            **({"place_points": {"from": projection.place_points_from,
                                 "rows": [[round(share, 4) for share in row] for row in projection.place_points]}}
               if projection.matches_remaining and projection.place_points else {}),
            # The compare tool works out a fictional match in the browser, so it
            # needs the same ingredients the server uses: the draw model's
            # parameters above and both divisions' attack/defence/finishing/keeping ratings.
            "attack_defence": {
                "home": ad.config.home,
                "home_beta": ad.config.home_beta,
                "base": ad.config.base,
                "rho": ad.config.rho,
                "spread": ad.config.spread,
                "total_spread": ad.config.total_spread,
                "k": ad.config.k,
                "k_shots": ad.config.k_shots,
                "alpha": ad.config.alpha,
                "outcome_blend": OUTCOME_BLEND,
                "blend_gamma": ad.config.blend_gamma,
                "value_pull": ad.config.value_pull,
                "obos_season_regression": ad.config.obos_season_regression,
                "obos_value_pull": ad.config.obos_value_pull,
                "early_boost": ad.config.early_boost,
                "keeping_window": ad.config.keeping_window,
                "keeping_weight": ad.config.keeping_weight,
                # [attack, defence, finishing, keeping]: the compare tool lowers
                # a side's expected goals by the other side's keeping.
                "teams": {
                    team_id: [round(ad.attack[team_id], 4), round(ad.defence[team_id], 4),
                              round(ad.finishing.get(team_id, 0.0), 4), round(ad.keeping(team_id), 4)]
                    for (year, team_id) in ad.divisions if year == season and team_id in ad.attack
                },
            },
        },
        "table": _table_payload(matches, ratings, projection, begun.points(), ad, spec.slug, season, elo_config, high_stakes,
                                bands=bands_for(spec, season, root)),
        # The attack map's trend, pooled over the division's earlier seasons.
        "attack_trend": attack_trend(spec.slug, season, root),
        "fixtures": fixtures,
        "results": _results_payload(matches, shots=shots, xg_forms=_xg_forms(matches, shots, root),
                                    refs=referee_table(root), raw_shots=raw_shot_table(root),
                                    match_extras=match_extras_table(root), match_events=match_events_table(root)),
        "rerate": rerate_payload(slug, matches, rated, begun, shots, touches, start, europe),
        "high_stakes": high_stakes,
        **({"relegation_playoff": tie} if (tie := _relegation_playoff_payload(
            projection, by_league, _settled_outcome(season, root, by_league) is not None,
            bracket_matches := next((run.bracket_matches for run in (projection, *share.values()) if run.bracket_matches), None),
            _playoff_matches_asof(playoff_matches(root).get(season, []), asof, projection.tie_pairs, bracket_matches),
        )) else {}),
        "next_stakes": _next_stakes(*stakes_inputs),
        # What the excitement rating reads beside them: each club's next match on the race that
        # weighs most, where next_stakes takes the biggest swing, and on its medal race. The
        # match page shows each club's one weightiest race among all of these.
        "race_stakes": _next_stakes(*stakes_inputs, weights=STAKE_TONE_WEIGHT),
        **({"medal_stakes": _next_stakes(*stakes_inputs[:4], medals, simulation, weights=STAKE_TONE_WEIGHT)}
           if medals else {}),
        "rival_watch": rival_watch,
        # The coming round's matches between other clubs that matter most to each club.
        "round_watch": _rival_watch(
            projection.rivals, projection.rival_runs, stakes_inputs[1], stakes_inputs[2], stakes_inputs[3],
            bands, simulation, only=_coming_round(stakes_inputs[2]), min_swing=MIN_ROUND_SWING,
        ),
        "history": _history_payload(
            build_history(matches, all_matches, begun, prior=prior, elo_config=elo_config,
                          config=history, shots=shots, touches=touches, league=slug, stakes_lines=lines,
                          box_gaps=functools.partial(fixture_box_gaps, slug, season, root=root),
                          europe=europe, cache=history_cache),
            {row.team_id: row.team for row in live_table},
        ),
    }


# The second-tier side OBOS-ligaen's 14th plays to stay up. It is outside the
# data, so it is rated as the model rates any club arriving from that tier: `LOW`
# under OBOS-ligaen's mean, and its division's attack and defence less `newcomer`.
SECOND_TIER = "second-tier"
# Finished seasons' play-offs, as played (below), beside the match files.
PLAYOFF_OUTCOMES_FILE = "playoff_outcomes.json"


def _playoff_bands(slug: str, season: int, root: Path) -> tuple[Band | None, Band | None]:
    """(promotion bracket, survival tie): the play-off bands above mid-table
    and just above the relegation places."""
    bands = bands_for(LEAGUE_SPECS[slug], season, root)
    relegation = next(band for band in bands if band.tone == "relegation")
    playoff = [band for band in bands if band.tone == "playoff"]
    bracket = next((band for band in playoff if band.last < relegation.first - 1), None)
    survival = next((band for band in playoff if band.last == relegation.first - 1), None)
    return bracket, survival


def playoff_outcomes(root: Path = NORMALIZED_DIR) -> dict[int, dict[str, Any]]:
    """What the finished seasons' play-offs came to (`playoff_outcomes.json`):
    per season, the OBOS-ligaen bracket winner and whether it went up through the
    final against Eliteserien's 14th, and whether that 14th and OBOS-ligaen's 14th
    went down. Bracket winners from the season's Wikipedia articles where the
    next season's membership does not show them, and every flag checked against
    that membership (`tests/test_playoffs.py`)."""
    path = Path(root) / PLAYOFF_OUTCOMES_FILE
    if not path.exists():
        return {}
    return {int(season): outcome for season, outcome in json.loads(path.read_text(encoding="utf-8")).items()}


# The survival tie of OBOS-ligaen's 14th against the tier below, as fotmob lists
# it (`refresh.refresh_survival`), beside the match files.
SURVIVAL_FIXTURES_FILE = "survival_fixtures.json"


def survival_matches(root: Path = NORMALIZED_DIR) -> dict[int, list[dict[str, Any]]]:
    """Per season, the survival-tie matches stored by `refresh` (the semi-final too)."""
    path = Path(root) / SURVIVAL_FIXTURES_FILE
    if not path.exists():
        return {}
    return {int(season): matches for season, matches in json.loads(path.read_text(encoding="utf-8")).items()}


def save_survival_matches(stored: dict[str, list[dict[str, Any]]], root: Path = NORMALIZED_DIR) -> None:
    """Write `survival_fixtures.json` (season -> matches), LF line endings on every platform."""
    text = json.dumps(dict(sorted(stored.items())), indent=1, ensure_ascii=False) + "\n"
    (Path(root) / SURVIVAL_FIXTURES_FILE).write_bytes(text.encode("utf-8"))


def survival_winner(matches: list[dict[str, Any]], team_id: str) -> str | None:
    """Who won `team_id`'s two-legged tie among a season's survival-tie matches
    (`playoff_tie` on the legs it plays); None until both legs are in."""
    return playoff_tie([match for match in matches if team_id in _sides(match)])[1]


def obos_14th(root: Path, season: int) -> str | None:
    """OBOS-ligaen's 14th that season, once the division has a table of 14."""
    path = _matches_path("obosligaen", season, Path(root))
    table = table_from_matches(load_matches(path)) if path.exists() else []
    return table[13].team_id if len(table) >= 14 else None


# This season's play-off matches as fotmob lists them, played and to come
# (`refresh.refresh_playoffs`), beside the match files.
PLAYOFF_FIXTURES_FILE = "playoff_fixtures.json"


def playoff_matches(root: Path = NORMALIZED_DIR) -> dict[int, list[dict[str, Any]]]:
    """Per season, the play-off matches stored by `refresh` (`normalize_playoff_matches`)."""
    path = Path(root) / PLAYOFF_FIXTURES_FILE
    if not path.exists():
        return {}
    return {int(season): matches for season, matches in json.loads(path.read_text(encoding="utf-8")).items()}


def save_playoff_matches(stored: dict[str, list[dict[str, Any]]], root: Path = NORMALIZED_DIR) -> None:
    """Write `playoff_fixtures.json` (season -> matches), LF line endings on every platform."""
    text = json.dumps(dict(sorted(stored.items())), indent=1, ensure_ascii=False) + "\n"
    (Path(root) / PLAYOFF_FIXTURES_FILE).write_bytes(text.encode("utf-8"))


def _playoff_matches_asof(
    fixtures: list[dict[str, Any]], asof: str | None,
    tie_pairs: list[tuple[str, str, float, float]] | None = None,
    bracket: list[list[tuple[str, str, float, float]]] | None = None,
) -> list[dict[str, Any]]:
    """The play-off matches visible as of `asof`: every match already played by
    `asof`, plus any upcoming match whose pairing is already 100 % decided in
    the simulation (stripped of its future scoreline)."""
    if asof is None:
        return fixtures
    known_bracket = {
        (home, away)
        for round_pairs in (bracket or [])
        for home, away, share, _ in round_pairs if share >= 0.999
    }
    known_tie = {
        frozenset((top, bottom))
        for top, bottom, share, _ in (tie_pairs or []) if share >= 0.999
    }
    visible: list[dict[str, Any]] = []
    for fixture in fixtures:
        if fixture["date"] <= asof:
            visible.append(fixture)
        else:
            sides = _sides(fixture)
            if sides in known_bracket or frozenset(sides) in known_tie:
                visible.append({
                    **fixture,
                    "played": False,
                    "home_goals": None,
                    "away_goals": None,
                    "eliminated": None,
                })
    return visible


def playoff_played(root: Path = NORMALIZED_DIR, asof: str | None = None) -> dict[int, list[Match]]:
    """Per season, the play-off matches played (by `asof`, where given), as the
    rating replay takes them."""
    out: dict[int, list[Match]] = {}
    for season, fixtures in playoff_matches(root).items():
        games = [
            Match(match_id=fixture["match_id"], date=fixture["date"], time=fixture["time"], home=fixture["home"],
                  away=fixture["away"], home_goals=fixture["home_goals"], away_goals=fixture["away_goals"],
                  played=True, kickoff_utc=fixture["kickoff_utc"], home_id=fixture["home_id"],
                  away_id=fixture["away_id"])
            for fixture in fixtures if fixture["played"] and (asof is None or fixture["date"] <= asof)
        ]
        if games:
            out[season] = games
    return out


def _sides(match: dict[str, Any]) -> tuple[str, str]:
    return match["home_id"] or match["home"], match["away_id"] or match["away"]


def _went_through(match: dict[str, Any]) -> str | None:
    """Who a played single match sent through: the side fotmob did not knock
    out, else the side that scored more (level and unmarked: not known yet)."""
    if not match["played"]:
        return None
    home, away = _sides(match)
    if match.get("eliminated") in (home, away):
        return away if match["eliminated"] == home else home
    if match["home_goals"] != match["away_goals"]:
        return home if match["home_goals"] > match["away_goals"] else away
    return None


def playoff_tie(matches: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    """The two-legged tie among a season's play-off matches (the one pairing that
    meets twice) and who won it once both legs are played: the side fotmob did
    not knock out, else the side ahead on aggregate."""
    pairs: dict[frozenset, list[dict[str, Any]]] = {}
    for match in matches:
        pairs.setdefault(frozenset(_sides(match)), []).append(match)
    legs = next((legs for legs in pairs.values() if len(legs) == 2), [])
    if len(legs) < 2 or not all(leg["played"] for leg in legs):
        return legs, None
    sides = set(_sides(legs[0]))
    knocked = next((leg["eliminated"] for leg in legs if leg.get("eliminated") in sides), None)
    if knocked:
        return legs, next(side for side in sides if side != knocked)
    goals = dict.fromkeys(sides, 0)
    for leg in legs:
        home, away = _sides(leg)
        goals[home] += leg["home_goals"]
        goals[away] += leg["away_goals"]
    first, second = sorted(sides)
    return legs, None if goals[first] == goals[second] else max(sides, key=goals.get)


def playoff_first_leg(matches: list[dict[str, Any]]) -> tuple[str, str, int, int] | None:
    """The two-legged tie's first leg while only it is played, as
    `Playoffs.first_leg` (host, visitor, host's goals, visitor's goals)."""
    played = [leg for leg in playoff_tie(matches)[0] if leg["played"]]
    if len(played) != 1:
        return None
    home, away = _sides(played[0])
    return home, away, int(played[0]["home_goals"]), int(played[0]["away_goals"])


def _bracket_decided(matches: list[dict[str, Any]], runs: SeasonProjection, bracket: tuple[int, ...],
                     ladder: bool) -> tuple[tuple[int, str], ...]:
    """The ladder's matches already played, as `Playoffs.decided`: a match is
    known by its host, the higher seed (5th, then 4th, then 3rd), once the
    table is final (every run has the same club in that place)."""
    if not ladder or len(bracket) != 4 or runs.run_order is None:
        return ()
    hosts = {bracket[2]: 0, bracket[1]: 1, bracket[0]: 2}
    place_of = {}
    for place in hosts:
        clubs = runs.run_order[:, place - 1]
        if (clubs == clubs[0]).all():
            place_of[runs.club_ids[clubs[0]]] = place
    legs = playoff_tie(matches)[0]
    decided = []
    for match in matches:
        through = None if match in legs else _went_through(match)
        index = hosts.get(place_of.get(_sides(match)[0]))
        if through is not None and index is not None:
            decided.append((index, through))
    return tuple(sorted(decided))


def _settled_outcome(season: int, root: Path, by_league: dict[str, list[Match]]) -> dict[str, Any] | None:
    """The play-offs as they went, for a season that is over and has them on file."""
    outcome = playoff_outcomes(root).get(season)
    played = all(match.played for league_matches in by_league.values() for match in league_matches)
    return outcome if outcome and played else None


def _settle_playoffs(projection: SeasonProjection, slug: str, outcome: dict[str, Any]) -> None:
    """The play-off chances of a season whose play-offs are over: 1 or 0, as they went."""
    winner, down = outcome.get("bracket_winner"), set()
    if winner and outcome.get("eliteserien_14th"):
        stayed = 0.0 if outcome.get("eliteserien_14th_relegated") else 1.0
        projection.tie_pairs = [(outcome["eliteserien_14th"], winner, 1.0, stayed)]
    if slug == "obosligaen" and outcome.get("obosligaen_14th"):
        projection.survival_ties = {outcome["obosligaen_14th"]: (1.0, 0.0 if outcome.get("obosligaen_14th_relegated") else 1.0)}
    if outcome.get("eliteserien_14th_relegated"):
        down.add(("eliteserien", outcome["eliteserien_14th"]))
    if outcome.get("obosligaen_14th_relegated"):
        down.add(("obosligaen", outcome["obosligaen_14th"]))
    for team in projection.teams:
        if slug == "obosligaen":
            team.playoff_win = 1.0 if team.team_id == winner else 0.0
            team.promoted_via_playoff = 1.0 if team.team_id == winner and outcome.get("promoted") else 0.0
        team.relegated_via_playoff = 1.0 if (slug, team.team_id) in down else 0.0


def _base_run(
    slug: str, season: int, root: Path, by_league: dict[str, list[Match]], ratings: dict[str, float],
    ad: AttackDefence, simulation: SimulationConfig, elo_config: EloConfig, share: dict[str, SeasonProjection],
    asof: str | None = None,
) -> SeasonProjection:
    """One league's season simulation without its play-offs (it keeps its runs for
    them), once per view: `share` holds it for the other league's report, whose
    ties are played against these runs. The two leagues' reports of a view
    take the same ratings and goals model, so each is what its own report simulates. The live view (no
    `asof`) prices the fixtures about to kick off with their confirmed XIs, as its fixture list does."""
    if slug not in share:
        matches = by_league[slug]
        xi_shifts = {} if asof else fixture_lineups(slug, season, matches, root)
        bands = bands_for(LEAGUE_SPECS[slug], season, root)
        share[slug] = simulate_season(
            matches, ratings, ad=ad, config=simulation, elo_config=elo_config, league=slug,
            stakes_lines=stakes_lines(slug, season, matches, root),
            rival_bands=tuple((band.first, band.last) for band in bands), keep_runs=True,
            shifts={mid: elo / table_stakes.STAKES_ELO for mid, elo in xi_shifts.items()},
            box_gaps=fixture_box_gaps(slug, season, matches, root),
        )
    return share[slug]


def _postseason(
    slug: str, season: int, root: Path, by_league: dict[str, list[Match]], ratings: dict[str, float],
    ad: AttackDefence, simulation: SimulationConfig, elo_config: EloConfig, projection: SeasonProjection,
    share: dict[str, SeasonProjection], asof: str | None = None,
) -> None:
    """Play this league's post-season ties over its kept runs (or, for a finished
    season, take them as they went), writing the chances into `projection`.

    The one tie both divisions play (the OBOS-ligaen bracket winner against
    Eliteserien's 14th) is played from the two divisions' runs by the same draws
    in either report (`simulation.playoffs`): Eliteserien's relegations through
    it and OBOS-ligaen's promotions through it are the same runs. The other
    division's runs are its own report's base simulation (`share`)."""
    simulation = simulation or SimulationConfig()
    outcome = _settled_outcome(season, root, by_league)
    if outcome:
        _settle_playoffs(projection, slug, outcome)
        return
    bracket, survival = _playoff_bands(slug, season, root)
    furthest = max(bracket.last if bracket else 0, survival.first if survival else 0)
    if furthest > len(projection.club_ids):
        return  # a league too small for a play-off place plays none
    ladder = season >= LADDER_FROM
    places = lambda band: tuple(range(band.first, band.last + 1)) if band else ()
    on = max(match.date for league_matches in by_league.values() for match in league_matches)
    final = survival_opponent = None
    from_below = False
    # The play-off matches played so far (by `asof`, where rewound) go as they went in every run.
    played = [
        fixture for fixture in playoff_matches(root).get(season, [])
        if asof is None or fixture["date"] <= asof
    ]
    decided = _bracket_decided(played, projection, places(bracket), ladder) if bracket else ()
    for other in LEAGUE_SPECS:
        if other == slug or not by_league.get(other):
            continue
        other_bracket, other_survival = _playoff_bands(other, season, root)
        runs = _base_run(other, season, root, by_league, ratings, ad, simulation, elo_config, share, asof)
        if bracket and other_survival:
            # Our bracket winner meets their survival place, run by run.
            final = kept_at(runs, other_survival.first)
        if survival and other_bracket:
            # Our survival place meets their bracket winner: the same tie.
            survival_opponent = bracket_winners(
                runs, places(other_bracket), ladder, ratings, ad, elo_config, on,
                decided=_bracket_decided(played, runs, places(other_bracket), ladder))
            from_below = True
    sim_ratings, sim_ad = ratings, ad
    if survival and bracket and survival_opponent is None:
        # The bottom division (the one with a promotion bracket): its survival
        # tie is against the tier below. A top division whose partner has no
        # fixture list simply plays no survival tie.
        peers = [team for (year, team), league in ad.divisions.items() if year == season and league == slug]
        sim_ratings = {**ratings, SECOND_TIER: sum(ratings[team] for team in peers) / len(peers) + POINTS_PER_STRENGTH * europe_rating.LOW}
        sim_ad = ad.copy()
        for ratings_of in (sim_ad.attack, sim_ad.defence):
            ratings_of[SECOND_TIER] = sum(ratings_of[team] for team in peers) / len(peers) - ad.config.newcomer
        sim_ad.finishing[SECOND_TIER] = 0.0
        rng = np.random.default_rng([simulation.seed, 2])
        survival_opponent = Opponent(
            (SECOND_TIER,), np.zeros(simulation.simulations, dtype=np.intp),
            rng.normal(0.0, simulation.strength_sd, simulation.simulations),
        )
    playoffs = Playoffs(
        bracket=places(bracket), ladder=ladder, final=final,
        survival_position=survival.first if survival else None, survival=survival_opponent,
        survival_from_below=from_below, decided=decided, tie_through=playoff_tie(played)[1],
        first_leg=playoff_first_leg(played),
    )
    play_postseason(projection, playoffs, sim_ratings, sim_ad, elo_config, on)
    _apply_survival_results(projection, slug, season, root, by_league)


def _apply_survival_results(
    projection: SeasonProjection, slug: str, season: int, root: Path, by_league: dict[str, list[Match]],
) -> None:
    """A survival tie already played goes as it went in every run. Only once the
    division's table is final: its 14th is then known, and a view as of an earlier
    date does not see a result that was not in yet."""
    if slug != "obosligaen" or not all(match.played for match in by_league[slug]):
        return
    fixtures = survival_matches(root).get(season, [])
    for team_id, (share, _) in list((projection.survival_ties or {}).items()):
        winner = survival_winner(fixtures, team_id)
        if winner is None:
            continue
        stayed = winner == team_id
        projection.survival_ties[team_id] = (share, 1.0 if stayed else 0.0)
        for team in projection.teams:
            if team.team_id == team_id:
                team.relegated_via_playoff = 0.0 if stayed else share


# A pairing of the shared play-off tie is published from this share of the runs
# (10 of 50,000); rarer ones are noise and would only crowd the page's matrix.
MIN_TIE_PAIR = 0.0002


def _relegation_playoff_payload(
    projection: SeasonProjection, by_league: dict[str, list[Match]], settled: bool,
    bracket: list[list[tuple[str, str, float, float]]] | None = None,
    fixtures: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The tie between Eliteserien's 14th and OBOS-ligaen's bracket winner,
    pairing by pairing (the Explore page's matrix), and in OBOS-ligaen's report
    its 14th's survival tie against the tier below. Both divisions' reports carry
    the same pairs: they are the same runs. `bracket` is OBOS-ligaen's play-off match by
    match (from whichever division's simulation played it), each pairing with its share
    of the runs and the home side's win share; `fixtures`, the play-off's matches
    fotmob lists, played and to come (the page puts each beside its pairing).
    None where the season has no such play-off."""
    pairs = [pair for pair in projection.tie_pairs or [] if pair[2] >= MIN_TIE_PAIR]
    survival = projection.survival_ties or {}
    if not pairs and not survival:
        return None
    names = {}
    for league_matches in by_league.values():
        for match in league_matches:
            names[match.home_id or match.home] = match.home
            names[match.away_id or match.away] = match.away
    matches = [[pair for pair in match if pair[2] >= MIN_TIE_PAIR] for match in bracket or []]
    fixtures = fixtures or []
    used = ({team for top, bottom, _, _ in pairs for team in (top, bottom)} | set(survival)
            | {team for match in matches for home, away, _, _ in match for team in (home, away)}
            | {team for fixture in fixtures for team in _sides(fixture)})
    for fixture in fixtures:
        for team, name in zip(_sides(fixture), (fixture["home"], fixture["away"])):
            names.setdefault(team, name)
    return {
        "settled": settled,
        "teams": {team: names.get(team, team) for team in sorted(used)},
        "pairs": [
            {"top": top, "bottom": bottom, "p": round(share, 6), "stay": round(stay, 4)}
            for top, bottom, share, stay in sorted(pairs, key=lambda pair: -pair[2])
        ],
        **({"bracket": [
            [{"home": home, "away": away, "p": round(share, 6), "home_win": round(win, 4)}
             for home, away, share, win in sorted(match, key=lambda pair: -pair[2])]
            for match in matches
        ]} if matches and not settled else {}),
        **({"survival": [
            {"team_id": team, "p": round(share, 6), "stay": round(stay, 4)}
            for team, (share, stay) in sorted(survival.items(), key=lambda item: -item[1][0])
        ]} if survival else {}),
        **({"matches": [
            {"home": _sides(fixture)[0], "away": _sides(fixture)[1], "date": fixture["date"], "time": fixture["time"],
             "home_goals": fixture["home_goals"], "away_goals": fixture["away_goals"],
             **({"eliminated": fixture["eliminated"]} if fixture.get("eliminated") else {})}
            for fixture in fixtures
        ]} if fixtures else {}),
    }


# A club must already have at least this chance of finishing in a
# band for a remaining match to be high-stakes in it, and the gap
# between winning and losing the match must clear this bar to be
# worth a badge.
MIN_BAND_P = 0.10
MIN_SWING = 0.25
# Badges are a run-in feature. Backtested over 2015-2025 (490 rewound
# snapshots), a swing told nothing about which fixture would end up
# deciding a band until about ten rounds were left: before that, the
# badged fixtures were decisive no more often than any other.
RUN_IN_ROUNDS = 10
# The team view's next-match line is left off below this swing: a
# line saying the chance is 99% either way says nothing.
MIN_NEXT_SWING = 0.05
# A branch thinner than this is Monte Carlo noise rather than a
# probability, so the fixture is left off instead of divided into.
# The floor scales with the run count because noise falls as
# 1/sqrt(runs); it is 1% of the runs for every shipped config.
MIN_BRANCH = 500
# A match between two other clubs is listed for a club when its three results
# move a band the club has a real chance of by at least this much, and only the
# few that move it most (RIVAL_WATCH_SHOWN). Smaller than MIN_SWING: it is the
# club's rivals' match, so there is no decisiveness to claim, only a rooting interest.
MIN_RIVAL_SWING = 0.03
RIVAL_WATCH_SHOWN = 3
# The same for a club's coming round alone (`round_watch`): a single round moves less than the
# season's biggest matches, and a move under two points is within the branches' sampling noise.
MIN_ROUND_SWING = 0.02


def _contender_legs(
    conditionals: list[list[list[list[int]]]] | None,
    clubs: list[str],
    fixtures: list[Match],
    unconditional: dict[str, list[float]],
    bands: tuple[Band, ...],
    config: SimulationConfig | None = None,
):
    """Per contender and band, its swing on every fixture it has left.

    `conditionals` is `SeasonProjection.conditionals`: per unplayed
    fixture (in `fixtures` order), per outcome (0 home win, 1 draw,
    2 away win), per side (0 home, 1 away), how many runs finished that
    club in each position given that outcome. Yields (team_id, band, baseline,
    legs), one leg per fixture with the band's chance given the
    favourable result, the draw and the unfavourable result. Relegation is the one
    band a loss brings closer, so its favourable side is the loss.
    """
    if not conditionals or not clubs or not fixtures:
        return
    index_of = {team_id: index for index, team_id in enumerate(clubs)}
    # The fixtures left per club, as (conditionals index, match).
    remaining: dict[int, list[tuple[int, Match]]] = {index: [] for index in range(len(clubs))}
    names: dict[str, str] = {}
    for fixture_index, game in enumerate(fixtures):
        home_id = game.home_id or game.home
        away_id = game.away_id or game.away
        names[home_id] = game.home
        names[away_id] = game.away
        home = index_of.get(home_id)
        if home is not None:
            remaining[home].append((fixture_index, game))
        away = index_of.get(away_id)
        if away is not None:
            remaining[away].append((fixture_index, game))
    min_branch = max(MIN_BRANCH, (config or SimulationConfig()).simulations // 100)

    for club_index, team_id in enumerate(clubs):
        chances = unconditional.get(team_id) or []
        for band in bands:
            span = slice(band.first - 1, band.last)
            baseline = sum(chances[span])
            if baseline < MIN_BAND_P:
                continue  # not in contention for this band
            relegation = band.tone == "relegation"
            legs: list[dict[str, Any]] = []
            for fixture_index, game in remaining[club_index]:
                branches = conditionals[fixture_index]
                is_home = index_of[game.home_id or game.home] == club_index
                win_branch, loss_branch = (0, 2) if is_home else (2, 0)
                side = 0 if is_home else 1  # the tally's club axis: home, away
                wins = branches[win_branch][side]
                losses = branches[loss_branch][side]
                n_win = sum(wins)
                n_loss = sum(losses)
                if n_win < min_branch or n_loss < min_branch:
                    continue  # branch too thin to divide into
                win_band = sum(wins[span]) / n_win
                loss_band = sum(losses[span]) / n_loss
                # The draw is only read out, never ranked on, so a thin
                # draw branch leaves out the figure rather than the fixture.
                draws = branches[1][side]
                n_draw = sum(draws)
                draw_band = sum(draws[span]) / n_draw if n_draw >= min_branch else None
                # Relegation reads the other way round: the loss is
                # what brings it closer, so it is the favourable side.
                favourable, unfavourable = (
                    (loss_band, win_band) if relegation else (win_band, loss_band)
                )
                opponent_id = (game.away_id or game.away) if is_home else (game.home_id or game.home)
                legs.append({
                    "team": names[team_id],
                    "opponent_id": opponent_id,
                    "opponent": names[opponent_id],
                    "match_id": game.match_id,
                    "date": game.date,
                    "home_id": game.home_id or game.home,
                    "away_id": game.away_id or game.away,
                    "p_favourable": favourable,
                    "p_unfavourable": unfavourable,
                    "p_draw": draw_band,
                    "swing": favourable - unfavourable,
                })
            yield team_id, band, baseline, legs


def _stake_entry(
    team_id: str, band: Band, baseline: float, chosen: dict[str, Any], legs: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "team_id": team_id,
        "team": chosen["team"],
        "opponent_id": chosen["opponent_id"],
        "opponent": chosen["opponent"],
        "band_label": band.label,
        "band_first": band.first,
        "band_last": band.last,
        "band_tone": band.tone,
        "match_id": chosen["match_id"],
        "leg_match_ids": [leg["match_id"] for leg in legs],
        "date": chosen["date"],
        "home_id": chosen["home_id"],
        "away_id": chosen["away_id"],
        "p_baseline": round(baseline, 4),
        "p_favourable": round(chosen["p_favourable"], 4),
        "p_unfavourable": round(chosen["p_unfavourable"], 4),
        "p_draw": None if chosen["p_draw"] is None else round(chosen["p_draw"], 4),
        "swing": round(chosen["swing"], 4),
    }


def _compute_high_stakes(
    conditionals: list[list[list[list[int]]]] | None,
    clubs: list[str],
    fixtures: list[Match],
    unconditional: dict[str, list[float]],
    bands: tuple[Band, ...],
    config: SimulationConfig | None = None,
) -> list[dict[str, Any]]:
    """The remaining fixtures that swing a contender's band chance most.

    A fixture is high-stakes for a club when the chance of its band
    differs between the club winning the fixture and losing it by at
    least MIN_SWING, and only once the season is in its last
    RUN_IN_ROUNDS rounds. Per opponent pairing the higher-swing leg
    is the one named, with both legs attached.
    """
    if len(fixtures) > RUN_IN_ROUNDS * max(1, len(clubs) // 2):
        return []  # before the run-in no fixture is knowably decisive
    entries: list[dict[str, Any]] = []
    for team_id, band, baseline, legs in _contender_legs(
        conditionals, clubs, fixtures, unconditional, bands, config
    ):
        # One entry per opponent: the pairing collapses to its
        # higher-swing leg, with both legs recorded.
        pairings: dict[str, list[dict[str, Any]]] = {}
        for leg in legs:
            if leg["swing"] >= MIN_SWING:
                pairings.setdefault(leg["opponent_id"], []).append(leg)
        for pairing in pairings.values():
            chosen = max(pairing, key=lambda leg: leg["swing"])
            entries.append(_stake_entry(team_id, band, baseline, chosen, pairing))
    entries.sort(key=lambda entry: -entry["swing"])
    return entries


def _rival_watch(
    rivals: Any,
    rival_runs: Any,
    clubs: list[str],
    fixtures: list[Match],
    unconditional: dict[str, list[float]],
    bands: tuple[Band, ...],
    config: SimulationConfig | None = None,
    only: dict[str, set[str]] | None = None,
    min_swing: float = MIN_RIVAL_SWING,
) -> list[dict[str, Any]]:
    """Per club, the matches between *other* clubs that move a band it has a
    chance of most: the result that helps it, the one that hurts it, and its
    chance of the band after each (`SeasonProjection.rivals`).

    One entry per club and match, on the band the match moves most for it, the
    RIVAL_WATCH_SHOWN biggest swings per club, at least `min_swing`. With
    `only` a club looks at the matches named for it there (its coming round), and
    the relegation play-off is left out: a better chance of that is no news to cheer. A
    match whose home-win or away-win branch is thinner than the high-stakes
    floor is left off; a thin draw only leaves the draw figure out. Relegation
    is the one band a result helps by lowering it."""
    if rivals is None or rival_runs is None or not clubs or not fixtures or not bands:
        return []
    min_branch = max(MIN_BRANCH, (config or SimulationConfig()).simulations // 100)
    names: dict[str, str] = {}
    for game in fixtures:
        names[game.home_id or game.home] = game.home
        names[game.away_id or game.away] = game.away
    result_of = ("home", "draw", "away")
    entries: list[dict[str, Any]] = []
    for club_index, team_id in enumerate(clubs):
        chances = unconditional.get(team_id) or []
        best: dict[int, dict[str, Any]] = {}
        for band_index, band in enumerate(bands):
            baseline = sum(chances[band.first - 1:band.last])
            if baseline < MIN_BAND_P:
                continue
            relegation = band.tone == "relegation"
            if only is not None and band.tone == "playoff" and band.first > len(chances) / 2:
                continue
            for fixture_index, game in enumerate(fixtures):
                home_id, away_id = game.home_id or game.home, game.away_id or game.away
                if team_id in (home_id, away_id):
                    continue  # its own matches are the stakes above
                if only is not None and game.match_id not in only.get(team_id, ()):
                    continue
                runs = rival_runs[fixture_index]
                if runs[0] < min_branch or runs[2] < min_branch:
                    continue
                p = [rivals[fixture_index][k][club_index][band_index] / runs[k] if runs[k] >= min_branch else None
                     for k in range(3)]
                known = [(value, k) for k, value in enumerate(p) if value is not None]
                high, low = max(known), min(known)
                swing = high[0] - low[0]
                if swing < min_swing or swing <= best.get(fixture_index, {}).get("swing", 0.0):
                    continue
                helps, hurts = (low, high) if relegation else (high, low)
                best[fixture_index] = {
                    "team_id": team_id,
                    "team": names.get(team_id, team_id),
                    "band_label": band.label,
                    "band_first": band.first,
                    "band_last": band.last,
                    "band_tone": band.tone,
                    "match_id": game.match_id,
                    "date": game.date,
                    "home_id": home_id,
                    "away_id": away_id,
                    "home": game.home,
                    "away": game.away,
                    "p_baseline": round(baseline, 4),
                    # The chance of the band after each result of the match (a thin draw: None).
                    "p_home_win": round(p[0], 4),
                    "p_draw": None if p[1] is None else round(p[1], 4),
                    "p_away_win": round(p[2], 4),
                    "helps": result_of[helps[1]],
                    "p_helps": round(helps[0], 4),
                    "hurts": result_of[hurts[1]],
                    "p_hurts": round(hurts[0], 4),
                    "swing": round(swing, 4),
                }
        entries.extend(sorted(best.values(), key=lambda entry: -entry["swing"])[:RIVAL_WATCH_SHOWN])
    return entries



def _coming_round(fixtures: list[Match]) -> dict[str, set[str]]:
    """Per club, the unplayed matches of the round its next fixture belongs to, a week either side of
    that fixture (a match put off for months is not part of the weekend)."""
    first: dict[str, Match] = {}
    for game in sorted(fixtures, key=Match.sort_key):
        first.setdefault(game.home_id or game.home, game)
        first.setdefault(game.away_id or game.away, game)
    near = lambda a, b: abs((date.fromisoformat(a.date) - date.fromisoformat(b.date)).days) <= 7  # noqa: E731
    return {team_id: {game.match_id for game in fixtures if game.round == mine.round and near(game, mine)}
            for team_id, mine in first.items()}


def _next_stakes(
    conditionals: list[list[list[list[int]]]] | None,
    clubs: list[str],
    fixtures: list[Match],
    unconditional: dict[str, list[float]],
    bands: tuple[Band, ...],
    config: SimulationConfig | None = None,
    weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Per club, what its next fixture does to the band it rides on most
    (the biggest swing, times its tone's weight when `weights` are given).

    Unlike the badges this holds all season: it claims only the two
    conditional chances, not that the match will decide anything.
    Same entry shape as `_compute_high_stakes`, one per club at most.
    """
    first: dict[str, str] = {}
    for game in sorted(fixtures, key=Match.sort_key):
        first.setdefault(game.home_id or game.home, game.match_id)
        first.setdefault(game.away_id or game.away, game.match_id)
    best: dict[str, tuple[float, dict[str, Any]]] = {}
    for team_id, band, baseline, legs in _contender_legs(
        conditionals, clubs, fixtures, unconditional, bands, config
    ):
        for leg in legs:
            if leg["match_id"] != first.get(team_id) or leg["swing"] < MIN_NEXT_SWING:
                continue
            size = leg["swing"] * (weights.get(band.tone, 1.0) if weights else 1.0)
            if team_id not in best or size > best[team_id][0]:
                best[team_id] = (size, _stake_entry(team_id, band, baseline, leg, [leg]))
    return sorted((entry for _, entry in best.values()), key=lambda entry: -entry["swing"])


def _add_swings(fixtures: list[dict[str, Any]], contenders: Any, rival_watch: list[dict[str, Any]]) -> None:
    """Give every fixture its `swing`, how far it is expected to move the clubs' band chances
    (`excitement.expected_swing`), from the same runs as the stakes: a match far ahead then has
    its tension beside the coming one. Left out where the season was not simulated."""
    from elitetracker.model.excitement import expected_swing

    races: dict[str, list[dict[str, Any]]] = {}
    simulated = False
    for team_id, band, baseline, legs in contenders:
        simulated = True
        for leg in legs:
            if leg["swing"] >= MIN_NEXT_SWING:
                races.setdefault(leg["match_id"], []).append(_stake_entry(team_id, band, baseline, leg, [leg]))
    if not simulated:
        return
    rivals: dict[str, list[dict[str, Any]]] = {}
    for entry in rival_watch:
        rivals.setdefault(entry["match_id"], []).append(entry)
    for fixture in fixtures:
        mid = fixture["match_id"]
        odds = MatchProbabilities(fixture["home_win"], fixture["draw"], fixture["away_win"])
        fixture["swing"] = round(expected_swing(races.get(mid, []), rivals.get(mid, []), odds, fixture["home_id"]), 4)


def rewound_configs(asof: str | None) -> tuple[SimulationConfig, HistoryConfig]:
    """Simulation settings for a live view or a rewound one.

    Every simulation runs the same 50,000 runs; a rewound view only takes
    season-shape snapshots at each matchweek rather than the 20 sampled days.
    """
    if not asof:
        return SimulationConfig(), HistoryConfig()
    return SimulationConfig(), HistoryConfig(by_round=True)


def _matchdays(matches: list[Match]) -> list[dict[str, Any]]:
    """Every date this league played on, with the running match count.

    Rounds are not chronological, so a matchday here is a calendar date, which
    is what "as it looked back then" actually means.
    """
    played = sorted((m for m in matches if m.played), key=Match.sort_key)
    days: list[dict[str, Any]] = []
    running = 0
    for match in played:
        running += 1
        if days and days[-1]["date"] == match.date:
            days[-1]["matches_played"] = running
            if match.round is not None:
                days[-1]["round"] = match.round
        else:
            days.append(
                {"date": match.date, "matches_played": running, "round": match.round}
            )
    return days


def _history_payload(snapshots: list[Any], names: dict[str, str]) -> dict[str, Any]:
    """Position probabilities per team over time, shaped for a stacked area chart.

    The axis is calendar dates. Rounds are not played in order, so they cannot
    carry the timeline; `latest_round` is along only as a label.
    """
    return {
        "dates": [snapshot.date for snapshot in snapshots],
        "latest_rounds": [snapshot.latest_round for snapshot in snapshots],
        "matches_played": [snapshot.matches_played for snapshot in snapshots],
        "teams": [
            {
                "team_id": team_id,
                "team": names.get(team_id, team_id),
                # positions[i][p] = chance of finishing (p+1)th at snapshot i
                "positions": [
                    [round(value, 5) for value in snapshot.positions[team_id]]
                    for snapshot in snapshots
                ],
                "ratings": [round(snapshot.ratings[team_id], 1) for snapshot in snapshots],
            }
            for team_id in names
        ],
    }


def _table_payload(
    matches: list[Match],
    ratings: dict[str, float],
    projection: SeasonProjection,
    begun: dict[str, float],
    ad: AttackDefence,
    slug: str,
    season: int,
    elo_config: EloConfig,
    high_stakes: list[dict[str, Any]] | None = None,
    bands: tuple[Band, ...] = (),
) -> list[dict[str, Any]]:
    projections = {team.team_id: team for team in projection.teams}
    # Promotion and relegation counted to the end, play-offs included: the
    # places that go straight up or down, plus the runs a club goes through
    # the final or out through the survival tie.
    top = next((band for band in bands if band.tone == "top"), None) if slug == "obosligaen" else None
    down = next((band for band in bands if band.tone == "relegation"), None)
    within = lambda team, band: sum(team.position_probabilities[band.first - 1:band.last])
    # League-average rating for this division (not hardcoded 1500)
    league_avg_rating = sum(p.rating for p in projections.values()) / len(projections) if projections else 1500.0
    # The high-stakes matches each club has left, as match ids.
    stakes_by_team: dict[str, list[str]] = {}
    for entry in high_stakes or []:
        stakes_by_team.setdefault(entry["team_id"], []).append(entry["match_id"])
    # Pre-compute remaining fixtures per team.
    remaining: dict[str, list[tuple[str, float]]] = {team_id: [] for team_id in ratings}
    for match in matches:
        if match.played:
            continue
        home_id = match.home_id or match.home
        away_id = match.away_id or match.away
        if home_id in remaining:
            remaining[home_id].append(("home", ratings.get(away_id, 1500.0)))
        if away_id in remaining:
            remaining[away_id].append(("away", ratings.get(home_id, 1500.0)))
    payload = []
    for position, row in enumerate(table_from_matches(matches), start=1):
        team = projections[row.team_id]
        started = begun[row.team_id]
        scored, conceded = ad.rates_against_average(row.team_id, slug, season)
        # Calculate fixture difficulty: average expected points per match for a league-average team
        # against each of the team's remaining opponents.
        opp_fixtures = remaining.get(row.team_id, [])
        if opp_fixtures:
            expected_points = 0.0
            for venue, opp_rating in opp_fixtures:
                if venue == "home":
                    prob = match_probabilities(league_avg_rating, opp_rating, elo_config)
                    expected_points += prob.home_win * 3 + prob.draw * 1
                else:
                    prob = match_probabilities(opp_rating, league_avg_rating, elo_config)
                    expected_points += prob.away_win * 3 + prob.draw * 1
            expected_points /= len(opp_fixtures)
        else:
            expected_points = 0.0  # No remaining fixtures
        
        payload.append(
            {
                "position": position,
                "team_id": row.team_id,
                "team": row.team,
                "played": row.played,
                "wins": row.wins,
                "draws": row.draws,
                "losses": row.losses,
                "goals_for": row.goals_for,
                "goals_against": row.goals_against,
                "goal_difference": row.goal_difference,
                "points": row.points,
                "rating": round(ratings[row.team_id], 1),
                "rating_start": round(started, 1),
                "rating_change": round(ratings[row.team_id] - started, 1),
                "expected_points": round(team.expected_points, 1),
                # The mean beside the median: the what-if page adds its delta to it.
                "mean_points": round(team.mean_points, 1),
                # Eight simulated seasons in ten end between these.
                "points_range": list(team.points_range),
                "expected_goals_for": round(team.expected_goals_for, 1),
                "expected_goals_against": round(team.expected_goals_against, 1),
                "fixture_difficulty": round(expected_points, 2),  # Lower = harder fixtures
                "position_probabilities": [round(value, 6) for value in team.position_probabilities],
                # The high-stakes fixtures left for this club, so the
                # team view can find its entries without scanning them.
                "high_stakes_match_ids": stakes_by_team.get(row.team_id, []),
                # Expected goals for and against per match, against an average
                # side of the division: the readable form of the attack/defence ratings.
                "attack": round(scored, 2),
                "defence": round(conceded, 2),
                "finishing": round(ad.finishing.get(row.team_id, 0.0), 4),
                **({"promotion_probability": round(within(team, top) + team.promoted_via_playoff, 6),
                    "playoff_win_probability": round(team.playoff_win, 6)} if top else {}),
                **({"relegation_probability": round(within(team, down) + team.relegated_via_playoff, 6)} if down else {}),
            }
        )
    return payload


def _fixtures_payload(
    matches: list[Match], ratings: dict[str, float], elo_config: EloConfig, ad: AttackDefence,
    *, league: str = "", stakes: dict[str, float] | None = None, lineups: dict[str, float] | None = None,
    box_gaps: dict[str, box_share.Gap] | None = None,
) -> list[dict[str, Any]]:
    """Upcoming fixtures with three-way odds and the most likely scorelines,
    priced as everywhere else (`model.pricing`). `stakes` (match_id ->
    P_home - P_away, `model.stakes.fixture_gaps`) adds the table-stakes term,
    from the table as it stands, for the fixtures that are both sides' next. `lineups` (match_id -> Elo
    for the home side, `fixture_lineups`) adds the confirmed XIs' term through the same channel. `box_gaps`
    (`fixture_box_gaps`) adds the clubs' share of the play lately."""
    stakes = stakes or {}
    box_gaps = box_gaps or {}
    lineups = lineups or {}
    payload = []
    for match in matches:
        if match.played:
            continue
        home_id, away_id = team_ids(match)
        gap = stakes.get(match.match_id, 0.0)
        xi = lineups.get(match.match_id, 0.0)
        # What moved the odds beyond the ratings, in Elo points for the home side
        # (negative: for the away side); absent when it moved nothing.
        edge = surface_edge(home_id, away_id, match.date) if league == SURFACE_LEAGUE else 0.0
        total = gap + xi / table_stakes.STAKES_ELO
        priced = match_odds(elo_odds(match, ratings[home_id], ratings[away_id], elo_config, league, stakes=total),
                            ad, match, stakes=total, box_gap=box_gaps.get(match.match_id), config=elo_config)
        moved = {key: round(value, 1) for key, value in (
            ("surface_elo", edge), ("stakes_elo", table_stakes.STAKES_ELO * gap), ("lineup_elo", xi),
            ("box_elo" if league == "eliteserien" else "shot_elo", priced.box_elo)) if abs(value) >= 0.5}
        probabilities = priced.odds
        scorelines = priced.scorelines()
        payload.append(
            {
                "match_id": match.match_id,
                "date": match.date,
                "time": match.time,
                "round": match.round,
                "home": match.home,
                "away": match.away,
                "home_id": home_id,
                "away_id": away_id,
                "home_rating": round(ratings[home_id], 1),
                "away_rating": round(ratings[away_id], 1),
                **moved,
                "home_win": round(probabilities.home_win, 4),
                "draw": round(probabilities.draw, 4),
                "away_win": round(probabilities.away_win, 4),
                "scorelines": [
                    {"home_goals": hg, "away_goals": ag, "probability": round(probability, 4)}
                    for (hg, ag), probability in scorelines
                ],
            }
        )
    return payload


def rerate_payload(
    slug: str, matches: list[Match], rated: list[Match], begun: Ratings, shots: dict[str, tuple[float, ...]],
    touches: dict[str, tuple[float, float]], start: AttackDefence, europe: list[EuropeanEvent] = (),
) -> dict[str, Any]:
    """What the browser needs to replay one division's season with a result
    changed (the what-if page re-rates the clubs). `public/season-sim.js` replays
    it exactly as `career.play_season` and `AttackDefence.observe` do, and a
    golden file holds the two to each other (`tests/test_rerate.py`).

    ``rating``: the filter as the season began (`begun`) for every club that meets one of the
    division's through others, and the matches it has read since (`rated`: both divisions' and the play-offs'), each with the xG it was
    worth. ``start`` and ``matches`` are the goals model's, the division's alone (`start`: after its offseason pull). A match in
    Europe (`europe`, the season's) is a row of its own among them: null, the club and what it adds to its attack and defence;
    in the ratings it is in ``base``, what each club's form is added to.

    The keeping windows are the last matches' (goals let in, xG on target
    faced). A club whose reference division is another one (just promoted or
    relegated) reads that division's window as it stood at kickoff."""
    clubs = sorted({team for match in matches for team in team_ids(match)})
    cfg = start.config
    windows = {slug: [list(row) for row in start._keeping_league.get(slug, [])]}
    state = {}
    for team in clubs:
        reference = start._keeping_division.get(team, "")
        if reference and reference not in windows:
            windows[reference] = [list(row) for row in start._keeping_league.get(reference, [])]
        state[team] = {
            "attack": start.attack[team],
            "defence": start.defence[team],
            "finishing": start.finishing.get(team, 0.0),
            "keeping": [list(row) for row in start._keeping.get(team, [])],
            "reference": reference,
        }
    played = []
    # The goals model's own shot signal (penalty-weighted xG with xT blended in,
    # elo-v20.0) rides along: it never depends on the score, so a what-if keeps it.
    signals = start.copy()
    abroad = [event for event in europe if event.team_id in state]

    def count_abroad(before: str | None) -> None:
        while abroad and (before is None or abroad[0].day < before):
            event = abroad.pop(0)
            played.append([None, event.team_id, *(round(v, 8) for v in start.abroad_step(event))])

    for match in sorted((m for m in matches if m.played), key=Match.sort_key):
        count_abroad(match.date)
        shot = shots.get(match.match_id) or ()
        signal = signals.shot_signal(match)
        signals._count_threat(match)
        signals._count_shots(match)
        played.append([
            match.match_id, *team_ids(match), match.home_goals, match.away_goals,
            shot[0] if len(shot) >= 2 else None, shot[1] if len(shot) >= 2 else None,
            shot[2] if len(shot) >= 4 else None, shot[3] if len(shot) >= 4 else None,
            round(signal[0], 6) if signal else None, round(signal[1], 6) if signal else None,
        ])
    count_abroad(None)
    return {
        "league": slug,
        "rating": _rating_state(slug, clubs, rated, begun, shots, touches, europe),
        "ad": {
            "base": cfg.base, "home": cfg.home, "cap": cfg.cap, "k": cfg.k, "k_shots": cfg.k_shots,
            "alpha": cfg.alpha, "signal": cfg.signal, "early_boost": cfg.early_boost, "early_tau": cfg.early_tau,
            "keeping_window": cfg.keeping_window, "keeping_weight": cfg.keeping_weight,
            "league_rows": KEEPING_LEAGUE_ROWS,
        },
        "windows": windows,
        "start": state,
        "matches": played,
    }


def _rating_state(slug: str, clubs: list[str], rated: list[Match], begun: Ratings, shots: dict[str, tuple[float, ...]],
                  touches: dict[str, tuple[float, float]], europe: list[EuropeanEvent]) -> dict[str, Any]:
    """`rerate_payload`'s ``rating``. ``x`` and ``P`` (its lower half) are the distance between the divisions and then ``clubs``; a match is
    [id (null in the other division), home, away (places in ``clubs``), division, day, goals, goals, xG, xG (null without)]."""
    home, worth = begun.home, [w.copy() for w in begun.home.worth]
    rows = [(match, result) for match in sorted((m for m in rated if m.played), key=Match.sort_key) if (result := result_of(match, shots, touches))]
    ids = clubs + sorted({team for _, r in rows for team in (r.home, r.away)} - set(clubs))
    place, at = {team: i for i, team in enumerate(ids)}, [0, *(home.at[team] for team in ids)]
    own, matches = {m.match_id for m in rated if team_ids(m)[0] in clubs and team_ids(m)[1] in clubs}, []
    for match, r in rows:
        tier = max(home.tier[r.home], home.tier[r.away])
        xg = worth[tier].of(r)
        matches.append([match.match_id if match.match_id in own else None, place[r.home], place[r.away], tier, r.day, r.home_goals, r.away_goals,
                        *((round(v, 9) for v in xg) if xg else (None, None))])
    standing = next((event.standing for event in reversed(europe) if event.standing is not None), begun.abroad)
    return {
        "clubs": ids, "tier": TIERS.get(slug, 0), "day": home.clock, "goals": list(home.goals), "edge": list(home.edge),
        "x": [round(float(home.x[i]), 10) for i in at], "P": [[round(float(home.P[i, j]), 10) for j in at[:n + 1]] for n, i in enumerate(at)],
        "base": [round(europe_rating.points(standing.get(team, standing[""])), 6) for team in clubs], "points": POINTS_PER_STRENGTH,
        "drift": europe_rating.Q, "cap": europe_rating.CAP, "noise": europe_rating.NOISE, "xg": europe_rating.XG, "noise_xg": europe_rating.NOISE_XG,
        "learn": europe_rating.LEARN, "matches": matches,
    }


def _xg_forms(matches: list[Match], shots: dict[str, tuple[float, ...]], root: Path) -> dict[str, float]:
    """match_id -> `MatchPerformance.xg_form` for the played matches with xG.
    A division without any skips the replay behind it."""
    with_xg = [m.match_id for m in matches if m.played and m.match_id in shots]
    if not with_xg:
        return {}
    perf = match_performance(root)
    return {mid: perf[mid].xg_form for mid in with_xg if mid in perf and perf[mid].xg_form is not None}


def _results_payload(
    matches: list[Match],
    *, shots: dict[str, tuple[float, ...]] | None = None,
    xg_forms: dict[str, float] | None = None,
    refs: dict[str, dict[str, Any]] | None = None,
    raw_shots: dict[str, list[list[Any]]] | None = None,
    match_extras: dict[str, dict[str, Any]] | None = None,
    match_events: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Played results; `shots` (`shot_table`) adds each match's xG where known,
    `xg_forms` (`_xg_forms`) how each side's chances compared with the expected ones,
    `refs` adds card counts, `raw_shots` adds WPA `shot_swing` and `low_xg_goals`,
    `match_extras` adds `momentum_drama`, and `match_events` the cards and the
    comeback of a match without shots. `fill` carries the expected value of each
    excitement part the match lacks (`excitement.missing_fill`), which the
    browser's scorer uses in place of its fixed baselines; `crowd` is the crowd
    part where known, and `played_score` an awarded match's score on the pitch
    (None for a walkover), for the same scorer."""
    from elitetracker.model.excitement import (events_inputs, goal_moment, match_crowd, match_shot_drama, missing_fill,
                                               momentum_drama_score, nifs_shot_counts)

    shots_of = shots or {}
    refs_of = refs or {}
    raw_shots_of = raw_shots or {}
    extras_of = match_extras or {}
    events_of = match_events or {}
    shot_counts = nifs_shot_counts([matches])
    forms_of = xg_forms or {}
    payload = []
    for match in matches:
        if not match.played:
            continue
        result = {
            "match_id": match.match_id,
            "date": match.date,
            "round": match.round,
            "home": match.home,
            "away": match.away,
            "home_id": match.home_id,
            "away_id": match.away_id,
            "home_goals": match.home_goals,
            "away_goals": match.away_goals,
        }
        pitch = on_pitch(match)
        if pitch is not match:
            result["played_score"] = [pitch.home_goals, pitch.away_goals] if pitch else None
        home_goals, away_goals = (pitch.home_goals, pitch.away_goals) if pitch else (match.home_goals, match.away_goals)
        crowd = match_crowd(match.match_id, int(match.date[:4]))
        if crowd is not None:
            result["crowd"] = crowd
        # The kick-off, beside the date in the match view; left out where none was published.
        if match.time:
            result["time"] = match.time
        # Shown under the score so a rating move reads against the chances as
        # well as the result; left out where the match has no xG.
        match_xg = shots_of.get(match.match_id)
        if match_xg:
            result["xg"] = [round(match_xg[0], 2), round(match_xg[1], 2)]
            form = forms_of.get(match.match_id)
            if form is not None:
                result["xg_form"] = [round(form, 2), round(-form, 2)]
            shot_drama = match_shot_drama(raw_shots_of.get(match.match_id), (match_xg[0], match_xg[1]))
            if shot_drama is not None:
                result["shot_swing"] = shot_drama[0]
                result["low_xg_goals"] = shot_drama[1]
                result["comeback"] = shot_drama[2]
        ref_entry = refs_of.get(match.match_id)
        if ref_entry:
            yellow = ref_entry.get("yellow") or [0, 0]
            red = ref_entry.get("red") or [0, 0]
            result["cards"] = [int(yellow[0]), int(yellow[1]), int(red[0]), int(red[1])]
        mom_drama = momentum_drama_score(
            (extras_of.get(match.match_id) or {}).get("momentum"),
            shots=raw_shots_of.get(match.match_id),
            home_goals=home_goals,
            away_goals=away_goals,
            xg_pair=(match_xg[0], match_xg[1]) if match_xg else None,
        )
        if mom_drama is not None:
            result["momentum_drama"] = mom_drama
        goal_drama = None
        if "shot_swing" not in result:
            ev_cards, ev_comeback, _ = events_inputs(events_of.get(match.match_id))
            if "cards" not in result and ev_cards is not None:
                result["cards"] = list(ev_cards)
            if ev_comeback is not None:
                result["comeback"] = round(ev_comeback[0], 3)
                goal_drama = goal_moment(events_of[match.match_id]["goals"])
        fill = missing_fill(
            home_goals, away_goals, xg_pair=(match_xg[0], match_xg[1]) if match_xg else None,
            cards=result.get("cards"), shot_swing=result.get("shot_swing"), low_xg_goals=result.get("low_xg_goals"),
            comeback=result.get("comeback"), momentum_drama=result.get("momentum_drama"),
            shot_count=shot_counts.get(match.match_id) if "shot_swing" not in result else None,
            goal_drama=goal_drama,
        )
        if fill:
            result["fill"] = fill
        payload.append(result)
    return payload


def match_events_table(root: Path = NORMALIZED_DIR) -> dict[str, dict[str, Any]]:
    """match_id -> goal order and cards (``data/match_events.json``) for the
    matches without shot data; display only (the excitement scoring)."""
    from elitetracker.sources.fotmob import MATCH_EVENTS_PATH, load_match_events

    path = Path(root).parent / MATCH_EVENTS_PATH.name
    return load_match_events(path).get("matches", {}) if path.exists() else {}


def match_extras_table(root: Path = NORMALIZED_DIR) -> dict[str, dict[str, Any]]:
    """match_id -> Tier 1 PitchAPI extras from ``data/match_extras.json``."""
    from elitetracker.sources.pitchapi import MATCH_EXTRAS_PATH, load_match_extras

    path = Path(root).parent / MATCH_EXTRAS_PATH.name
    return load_match_extras(path).get("matches", {}) if path.exists() else {}


def lineups_table(root: Path = NORMALIZED_DIR) -> dict[str, dict[str, Any]]:
    """match_id -> Tier 2 PitchAPI lineups from ``data/lineups.json``."""
    from elitetracker.sources.pitchapi import LINEUPS_PATH, load_lineups

    path = Path(root).parent / LINEUPS_PATH.name
    return load_lineups(path).get("matches", {}) if path.exists() else {}


def match_extras_payload(season: int, root: Path = NORMALIZED_DIR) -> dict[str, Any] | None:
    """Per-season Eliteserien PitchAPI match extras + club play-style profiles."""
    extras = match_extras_table(root)
    if not extras:
        return None
    path = Path(root) / f"eliteserien_{season}_matches.json"
    if not path.exists():
        return None
    matches = load_matches(path)
    season_matches: dict[str, dict[str, Any]] = {}
    style_metrics = (
        "ppda", "field_tilt", "direct_speed", "xt", "vaep",
        "box_entries", "high_turnovers", "possession_pct", "passes_per_sequence",
        "counterpress_5s",
    )
    acc: dict[str, dict[str, list[float]]] = {}
    for m in matches:
        if not m.played:
            continue
        ent = extras.get(m.match_id)
        if not ent:
            continue
        season_matches[m.match_id] = ent
        adv = ent.get("advanced") or {}
        hid, aid = team_ids(m)
        for idx, tid in ((0, hid), (1, aid)):
            bucket = acc.setdefault(tid, {k: [] for k in style_metrics})
            for k in style_metrics:
                pair = adv.get(k)
                if pair and pair[idx] is not None:
                    bucket[k].append(float(pair[idx]))

    if not season_matches:
        return None

    styles: dict[str, dict[str, Any]] = {}
    for tid, bucket in acc.items():
        n = max((len(v) for v in bucket.values()), default=0)
        if n == 0:
            continue
        row: dict[str, Any] = {"n": n, "ranks": {}}
        for k in style_metrics:
            vals = bucket[k]
            row[k] = round(sum(vals) / len(vals), 2) if vals else None
        styles[tid] = row

    league_avg: dict[str, float | None] = {}
    style_bounds: dict[str, list[float]] = {}
    # The spread between clubs, so the radar can place a club by how far it sits from the average
    # (one outlier no longer squeezes the rest, as a min-max scale does).
    style_sd: dict[str, float] = {}
    for k in style_metrics:
        pairs = [(tid, s[k]) for tid, s in styles.items() if s.get(k) is not None]
        if not pairs:
            league_avg[k] = None
            continue
        vals = [v for _, v in pairs]
        mean = sum(vals) / len(vals)
        league_avg[k] = round(mean, 2)
        style_bounds[k] = [round(min(vals), 2), round(max(vals), 2)]
        style_sd[k] = round((sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5, 3)
        ordered = sorted(pairs, key=lambda x: x[1] if k == "ppda" else -x[1])
        for rank, (tid, _) in enumerate(ordered, 1):
            styles[tid]["ranks"][k] = rank

    return {
        "season": season,
        "league": "eliteserien",
        "matches": season_matches,
        "styles": styles,
        "league_avg": league_avg,
        "style_bounds": style_bounds,
        "style_sd": style_sd,
    }


def squads_payload(season: int, root: Path = NORMALIZED_DIR) -> dict[str, Any] | None:
    """The running season's Eliteserien squads and injuries, from fotmob's team pages (``squads.json``,
    refreshed daily by ``fotmob.update_squads``): club -> ``[name, shirt, line, injury, player, quality,
    roles, career]`` rows, and when the oldest of them was read. ``player`` is the PitchAPI id (None for one yet
    to play), ``quality`` and ``roles`` come from ``model.squad_depth`` for the coverage card's stand-ins,
    ``career`` is the player's career rating in the lineup term (``model.lineup``, v9.0; 0 for one it has never
    seen), which prices what a stand-in costs, as the odds do once the XIs are confirmed; fotmob's market
    values, ages and position ids stay here. None for a past season, which has no squad of its own on file."""
    from elitetracker.model.squad_depth import squad_depth

    path = Path(root).parent / SQUADS_PATH.name
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if season != current_season(root):
            return None
    except (OSError, json.JSONDecodeError, FileNotFoundError):
        return None
    raw = {tid: e["players"] for tid, e in (data.get("teams") or {}).items() if isinstance(e, dict) and e.get("players")}
    if not raw:
        return None
    path = Path(root) / f"eliteserien_{season}_matches.json"
    depth = squad_depth(raw, load_matches(path) if path.exists() else [], lineups_table(root))
    careers = _lineup_model(root)
    teams = {tid: [[*row[:4], d.get("pid"), d.get("q"), " ".join(d.get("roles") or []),
                    round(careers.rating(d["pid"]), 3) if d.get("pid") else 0.0] for row, d in zip(rows, depth[tid])]
             for tid, rows in raw.items()}
    checked = min(e["checked"] for e in data["teams"].values() if isinstance(e, dict) and e.get("checked"))
    return {"season": season, "league": "eliteserien", "checked": checked, "teams": teams}


def lineups_payload(season: int, root: Path = NORMALIZED_DIR) -> dict[str, Any] | None:
    """Per-season Eliteserien PitchAPI lineups & player ratings."""
    lineups = lineups_table(root)
    if not lineups:
        return None
    path = Path(root) / f"eliteserien_{season}_matches.json"
    if not path.exists():
        return None
    season_matches = {m.match_id: lineups[m.match_id] for m in load_matches(path) if m.played and m.match_id in lineups}
    if not season_matches:
        return None
    return {"season": season, "league": "eliteserien", "matches": season_matches}


# Season sums from the lineup rows' format-2 enrichment (``pitchapi.parse_lineups``).
# Pairs sum both parts; ``m`` counts the minutes the stats cover.
_PLAYER_EXT_SUMS = ("tch", "box", "kp", "bcc", "ft", "sh", "sot", "tkl", "int", "rec", "clr", "blk",
                    "dpast", "dw", "dl", "fls", "fld", "sav", "gc", "err", "dsp")
_PLAYER_EXT_PAIRS = ("pas", "lb", "drb", "aer", "gdw")


def _add_player_ext(t: dict[str, Any], ext: dict[str, Any], mins: int) -> None:
    e = t.setdefault("ext", {"m": 0, "yc": 0, "rc": 0, "capt": 0, "gpr": 0.0})
    e["yc"] += len(ext.get("y") or [])
    e["rc"] += 1 if ext.get("r") else 0
    e["capt"] += 1 if ext.get("c") else 0
    st = ext.get("s")
    if not isinstance(st, dict) or not st:
        return
    e["m"] += mins
    for key in _PLAYER_EXT_SUMS:
        val = st.get(key)
        if isinstance(val, (int, float)):
            e[key] = e.get(key, 0) + val
    for key in _PLAYER_EXT_PAIRS:
        val = st.get(key)
        if isinstance(val, list) and len(val) == 2 and all(isinstance(v, (int, float)) for v in val):
            pair = e.setdefault(key, [0, 0])
            pair[0] += val[0]
            pair[1] += val[1]
    if isinstance(st.get("gpr"), (int, float)):
        e["gpr"] = round(e["gpr"] + st["gpr"], 2)


def players_payload(season: int, root: Path = NORMALIZED_DIR) -> dict[str, Any] | None:
    """Per-season Eliteserien player impact & usual-strength leaderboard."""
    from elitetracker.model.player_strength import replay_player_strength

    lineups = lineups_table(root)
    if not lineups:
        return None
    slices = [s for s in load_slices(root) if s.league == "eliteserien" and s.season <= season]
    all_matches = [m for s in slices for m in s.matches if m.played]
    season_matches = [m for s in slices if s.season == season for m in s.matches if m.played and m.match_id in lineups]
    if not season_matches:
        return None

    _, usual_table = replay_player_strength(all_matches, lineups)
    totals: dict[str, dict[str, Any]] = {}
    for m in sorted(season_matches, key=Match.sort_key):
        ld = lineups[m.match_id]
        hid, aid = team_ids(m)
        for side, tid in (("home", hid), ("away", aid)):
            sd = ld.get(side) or {}
            n_start = len(sd.get("starters", []))
            for i, row in enumerate(sd.get("starters", []) + sd.get("subs", [])):
                pid, name, pos_id, _, rating, mins, goals, assists, xg, xa, vaep, xt = row[:12]
                if not pid or not mins or mins <= 0:
                    continue
                ext = row[12] if len(row) > 12 and isinstance(row[12], dict) else None
                t = totals.setdefault(pid, {
                    "id": pid, "name": name or pid, "team_id": tid,
                    "is_gk": pos_id in (0, 11), "apps": 0, "mins": 0,
                    "goals": 0, "assists": 0, "xg": 0.0, "xa": 0.0,
                    "vaep": 0.0, "xt": 0.0, "starts": 0,
                })
                t["name"] = name or t["name"]
                t["team_id"] = tid
                t["apps"] += 1
                t["mins"] += int(mins)
                t["goals"] += int(goals or 0)
                t["assists"] += int(assists or 0)
                t["xg"] += float(xg or 0.0)
                t["xa"] += float(xa or 0.0)
                t["vaep"] += float(vaep or 0.0)
                t["xt"] += float(xt or 0.0)
                if i < n_start:
                    t["starts"] += 1
                if ext is not None:
                    _add_player_ext(t, ext, int(mins))
                # The same per club, for a player who moved mid-season (the club view shows its own matches).
                c = t.setdefault("clubs", {}).setdefault(tid, {"apps": 0, "mins": 0, "starts": 0, "goals": 0,
                                                              "assists": 0, "xg": 0.0, "xa": 0.0, "rs": 0.0, "rm": 0})
                c["apps"] += 1
                c["mins"] += int(mins)
                c["starts"] += int(i < n_start)
                c["goals"] += int(goals or 0)
                c["assists"] += int(assists or 0)
                c["xg"] += float(xg or 0.0)
                c["xa"] += float(xa or 0.0)
                if isinstance(rating, (int, float)):
                    c["rs"] += rating * int(mins)
                    c["rm"] += int(mins)
                if ext is not None:
                    _add_player_ext(c, ext, int(mins))
                # Form: the last ten matches as [rating, opponent], oldest first.
                form = t.setdefault("form", [])
                form.append([rating, aid if side == "home" else hid])
                del form[:-10]

    from elitetracker.sources.pitchapi import PLAYER_INFO_PATH

    info_path = Path(root).parent / PLAYER_INFO_PATH.name
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    players_list = []
    for pid, t in totals.items():
        u = usual_table.get(pid) or {}
        players_list.append({
            "id": pid,
            "name": t["name"],
            "team_id": t["team_id"],
            "is_gk": bool(u.get("is_gk", t["is_gk"])),
            "apps": t["apps"],
            "mins": t["mins"],
            "goals": t["goals"],
            "assists": t["assists"],
            "xg": round(t["xg"], 2),
            "xa": round(t["xa"], 2),
            "vaep": round(t["vaep"], 2),
            "xt": round(t["xt"], 2),
            "rating": u.get("rating"),
            "vaep90": u.get("vaep90"),
            "xt90": u.get("xt90"),
            "composite": u.get("composite", 0.0),
            "starts": t["starts"],
            "form": t.get("form", []),
            **({"nat": info[pid][1]} if info.get(pid) and info[pid][1] else {}),
            **({"ext": t["ext"]} if "ext" in t else {}),
            # Only for a player with more than one club this season: each club's own share, rating the
            # minutes-weighted mean of his match ratings there.
            **({"clubs": {tid: {"apps": c["apps"], "mins": c["mins"], "starts": c["starts"], "goals": c["goals"],
                                "assists": c["assists"], "xg": round(c["xg"], 2), "xa": round(c["xa"], 2),
                                "rating": round(c["rs"] / c["rm"], 2) if c["rm"] else None,
                                **({"ext": c["ext"]} if "ext" in c else {})}
                          for tid, c in t["clubs"].items()}} if len(t.get("clubs", {})) > 1 else {}),
        })
    players_list.sort(key=lambda p: (-(p["composite"] if p["composite"] is not None else -99.0), -p["mins"], p["name"]))
    return {"season": season, "league": "eliteserien", "players": players_list}


def league_ratings(careers: dict[str, TeamCareer], league: str, root: Path = NORMALIZED_DIR) -> dict[str, tuple[str, float]]:
    """This season's clubs in a league, id -> (name, the rating the table shows): what places Europe's clubs beside them. The season's
    own, so from New Year on it is after the winter's pull for every club, not only for those that have played again."""
    season = current_season(root)
    return {team: (career.team, record.rating_end) for team, career in careers.items() for record in career.seasons
            if record.season == season and record.league == league}


def careers_payload(careers: dict[str, TeamCareer], *, root: Path = NORMALIZED_DIR) -> dict[str, Any]:
    """Rating history per club, one point per match.

    Not thinned: Played Results and the table's trend arrows read each match's
    rating change off these points by date, so a dropped point is a wrong delta.
    """
    teams = []
    for team_id, career in sorted(careers.items(), key=lambda kv: kv[1].team):
        points = career.points
        row = {
            "team_id": team_id,
            "team": career.team,
            "current_rating": round(career.current_rating, 1),
            "peak": career.peak,
            "trough": career.trough,
            "points": points,
            "seasons": [
                {
                    "season": record.season,
                    "league": record.league,
                    "league_name": record.league_name,
                    "position": record.position,
                    "played": record.played,
                    "points": record.points,
                    "goal_difference": record.goal_difference,
                    "rating_start": record.rating_start,
                    "rating_end": record.rating_end,
                    "rating_change": round(record.rating_change, 1),
                }
                for record in career.seasons
            ],
        }
        teams.append(row)
    return {"seed_season": SEED_SEASON, "model": MODEL_VERSION, "teams": teams}


def h2h_payload(root: Path = NORMALIZED_DIR) -> dict[str, Any]:
    """All-time head-to-head results (`h2h.json`, which the Compare page, a match page
    and the search read, so it is fetched when one of them wants it, not with the careers).

    `matches` is keyed by the sorted pair of team ids, each meeting
    [date, season, home_id, away_id, home_goals, away_goals, home_name, away_name, match_id, round],
    the names as indexes into `names` (each club's name as the source spelled it
    that season): the same meetings as ever, without the repeated strings."""
    names: list[str] = []
    index: dict[str, int] = {}

    def name_of(name: str) -> int:
        if name not in index:
            index[name] = len(names)
            names.append(name)
        return index[name]

    matches: dict[str, list[list[Any]]] = {}
    for path in sorted(root.glob("*_matches.json")):
        found = _MATCH_FILE.match(path.name)
        if not found:
            continue
        season = int(found["season"])
        for m in load_matches(path):
            if not m.played:
                continue
            key = tuple(sorted((m.home_id, m.away_id)))
            matches.setdefault(f"{key[0]}\t{key[1]}", []).append(
                [m.date, season, m.home_id, m.away_id, m.home_goals, m.away_goals, name_of(m.home), name_of(m.away), m.match_id, m.round])
    return {"names": names, "matches": matches}


def _fit_line(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Least-squares (intercept, slope); (0, 1) when there is too little to fit."""
    n = len(xs)
    if n < 20:
        return 0.0, 1.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0.0:
        return 0.0, 1.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my - slope * mx, slope


@dataclass(frozen=True)
class MatchPerformance:
    """One scored match: what it moved the home and the away side, how much more the home side got out of it than the published model
    expected before kickoff, in rating points, the published expected points, and how much better its chances were than expected (None
    without xG). The away side's two are the negatives.

    What a match moves a rating by is the margin it showed, goals and xG, beyond the one the rating expected (`Divisions.play`). The
    published odds know more than the rating, and expect another margin: ``performance`` is the margin it showed beyond that one."""

    change: float
    away_change: float
    performance: float
    home_xpts: float
    away_xpts: float
    xg_form: float | None = None

    @property
    def expected(self) -> float:
        return self.change - self.performance


@functools.cache
def match_performance(root: Path = NORMALIZED_DIR) -> dict[str, MatchPerformance]:
    """match_id -> `MatchPerformance` for every match the shipped model scored
    (both divisions, SEED_SEASON + 1 on). Read by the referee view and the
    club page's performance history; judged in PROJECT_STATUS.md, "Referee view
    metric"."""
    from elitetracker.model.backtest import shipped_cards

    slices = load_slices(root)
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings(root).items()}
    shots, touches, playoffs, europe = shot_table(root), touches_table(root), playoff_played(root), europe_events(root)
    goals: dict[str, tuple[float, float]] = {}
    _, shipped = shipped_cards(
        slices,
        seeds,
        score_from_season=SEED_SEASON + 1,
        shots=shots,
        touches=touches,
        values=market_values(root),
        stakes=prediction_shifts(root),
        playoffs=playoffs,
        goals=goals,
        reds=red_table(root),
        threat=threat_table(root),
        counts=shot_count_table(root),
        box_gaps=box_gap_table(root),
        europe=europe,
    )
    # What each match moved its two clubs, and what it said of the gap between them: points per goal of margin, and the margin it showed.
    moved: dict[str, tuple[float, float]] = {}
    said: dict[str, tuple[float, float]] = {}
    for _, _, ratings, matches in replay(slices, seeds, shots=shots, touches=touches, playoffs=playoffs, europe=europe,
                                         on_match=lambda mid, half, seen, _: said.update({mid: (POINTS_PER_STRENGTH * half, seen)})):
        for match, before in matches:
            moved[match.match_id] = tuple(ratings[team] - was for team, was in zip(team_ids(match), before))
    margin = {mid: home - away for mid, (home, away) in goals.items() if mid in said}
    level, slope = _fit_line(list(margin.values()), [said[mid][1] for mid in margin])
    out: dict[str, MatchPerformance] = {}
    for mid, expected in margin.items():
        (a_goal, seen), (probs, _), xg = said[mid], shipped.predictions[mid], shots.get(mid)
        out[mid] = MatchPerformance(
            *moved[mid],
            performance=a_goal * (seen - level - slope * expected),
            home_xpts=3.0 * probs.home_win + probs.draw,
            away_xpts=3.0 * probs.away_win + probs.draw,
            xg_form=a_goal * (xg[0] - xg[1] - expected) if xg else None,
        )
    return out


def referees_payload(root: Path = NORMALIZED_DIR) -> dict[str, Any]:
    """Per-match referee, rating change against expectation, cards and fouls (`referees.json`).

    Compact row format:
    [match_id, date, season, league_idx, ref_idx, home_id, away_id,
     home_goals, away_goals, home_xpts, away_xpts,
     home_yellow, away_yellow, home_red, away_red, home_fouls, away_fouls,
     home_rating_change, home_expected_change, home_xg, away_xg,
     home_penalties, away_penalties, card_minutes, away_rating_change].

    The three before the last are the referee pages' (null where not known): penalties taken, and every card as
    minute * 4 + side * 2 + red.

    The home side's change minus its expected one is the referee view's measure, the away side's the negative of it
    (`match_performance`).
    """
    leagues = ["eliteserien", "obosligaen"]
    refs = referee_table(root)
    if not refs:
        return {"leagues": leagues, "referees": [], "teams": {}, "seasons": [], "matches": []}

    slices = load_slices(root)
    shots = shot_table(root)
    perf = match_performance(root)
    league_index = {slug: i for i, slug in enumerate(leagues)}
    played = sorted(
        ((m, s.league, s.season) for s in slices for m in s.matches
         if m.played and m.match_id in refs and m.match_id in perf),
        key=lambda item: Match.sort_key(item[0]),
    )
    ref_names = sorted({normalize_referee_name(refs[m.match_id]["referee"]) for m, _, _ in played})
    ref_index = {name: i for i, name in enumerate(ref_names)}
    teams: dict[str, str] = {}
    seasons_seen: set[int] = set()
    rows: list[list[Any]] = []
    for match, slug, season in played:
        entry = refs[match.match_id]
        ref_name = normalize_referee_name(entry["referee"])
        one = perf[match.match_id]
        xg = shots.get(match.match_id)
        home_id, away_id = team_ids(match)
        teams[home_id] = match.home
        teams[away_id] = match.away
        seasons_seen.add(season)
        yellow = entry.get("yellow") or [0, 0]
        red = entry.get("red") or [0, 0]
        fouls = entry.get("fouls")
        rows.append([
            match.match_id,
            match.date,
            season,
            league_index.get(slug, 0),
            ref_index[ref_name],
            home_id,
            away_id,
            match.home_goals,
            match.away_goals,
            round(one.home_xpts, 3),
            round(one.away_xpts, 3),
            yellow[0],
            yellow[1],
            red[0],
            red[1],
            fouls[0] if fouls else None,
            fouls[1] if fouls else None,
            round(one.change, 2),
            round(one.expected, 2),
            round(xg[0], 2) if xg else None,
            round(xg[1], 2) if xg else None,
            *(entry.get("penalties") or [None, None]),
            # Card minutes, one int a card: minute * 4 + side * 2 + (1 for a red), None when not known.
            [m * 4 + s * 2 + (kind == "R") for m, s, kind in entry["cards_at"]] if "cards_at" in entry else None,
            round(one.away_change, 2),
        ])
    upcoming_path = Path(root).parent / "referees_upcoming.json"
    try:
        upcoming = json.loads(upcoming_path.read_text(encoding="utf-8")) if upcoming_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        upcoming = {}
    return {
        "leagues": leagues,
        "referees": ref_names,
        "teams": teams,
        "seasons": sorted(seasons_seen),
        "matches": rows,
        # The referee appointed to each match of the coming week (display only: the match view and
        # the Dommere page's appointments), spelt as the rows spell the name.
        "upcoming": {mid: normalize_referee_name(e["referee"]) for mid, e in sorted(upcoming.items()) if e.get("referee")},
    }


def performance_payload(root: Path = NORMALIZED_DIR) -> dict[str, Any]:
    """Every scored match's rating change against expectation (`performance.json`),
    which only the club page's history reads, so it is fetched when wanted.

    Compact row format, oldest first:
    [date, season, league_idx, home_id, away_id, home_goals, away_goals,
     home_rating_change, home_expected_change, away_rating_change]; the away side did as much worse than expected as the home side better.
    """
    leagues = ["eliteserien", "obosligaen"]
    league_index = {slug: i for i, slug in enumerate(leagues)}
    perf = match_performance(root)
    played = sorted(
        ((m, s.league, s.season) for s in load_slices(root) for m in s.matches if m.played and m.match_id in perf),
        key=lambda item: Match.sort_key(item[0]),
    )
    teams: dict[str, str] = {}
    rows: list[list[Any]] = []
    for match, slug, season in played:
        one = perf[match.match_id]
        home_id, away_id = team_ids(match)
        teams[home_id] = match.home
        teams[away_id] = match.away
        rows.append([
            match.date, season, league_index.get(slug, 0), home_id, away_id,
            match.home_goals, match.away_goals, round(one.change, 1), round(one.expected, 1), round(one.away_change, 1),
        ])
    return {"leagues": leagues, "teams": teams, "matches": rows}


