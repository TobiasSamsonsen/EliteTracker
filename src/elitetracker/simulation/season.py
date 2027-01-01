"""Monte Carlo simulation of the remaining season.

Every unplayed match is sampled from its win/draw/loss probabilities, points are
accumulated on top of the live table, and the resulting order is recorded. Doing
that many times gives each team a distribution over finishing positions.

Runs use a seeded random number generator, so the same inputs and seed always
produce the same matrix. No network access is involved.

Two deliberate simplifications, both documented rather than hidden:

* Ratings are not updated inside a simulation: a team does not get stronger
  by winning simulated matches. What each run does draw is one strength shock
  per club, held for the rest of that run (`STRENGTH_SD`), because today's
  rating is an estimate and a club's true level drifts over a season. Without
  it every run replays the same strengths and the finishing odds come out too
  sure of themselves.
* Who wins comes from the Elo odds; how many goals from the two sides' attack
  and defence ratings (`model.attack_defence`), conditioned on that outcome.
  So goal difference moves within a simulation and tied finishes resolve on
  simulated goal difference, not today's, and a fixture between two free-scoring
  sides is simulated as one.

The run-in's table stakes (`model.stakes`) are read from each run's own
table: a fixture in it is decided once that run's results before its date
are in, at the odds its two sides' pressure in that run gives.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from elitetracker.model.attack_defence import GOAL_CAP, AttackDefence, scoreline_rates
from elitetracker.model.box_share import Gap
from elitetracker.model.career import team_ids
from elitetracker.model.elo import EloConfig
from elitetracker.model.pricing import blend_weight, elo_odds, goal_rates, with_box_share
from elitetracker.model.stakes import STAKES_FROM, boost as stakes_boost, run_pressures
from elitetracker.model.table import TableRow, table_from_matches
from elitetracker.normalize.matches import Match
from elitetracker.normalize.standings import POINTS_FOR_DRAW, POINTS_FOR_WIN
from elitetracker.simulation.playoffs import Knockout, Opponent, Playoffs, PlayoffTally, play_runs

# Chosen by measurement, not taste. Monte Carlo error falls as 1/sqrt(N), and
# the point of diminishing returns is set by the model's own accuracy: elo-v3
# has a calibration error of 1.54 percentage points, so sampling error well
# under a fifth of that is already invisible.
#
# Measured against a 4,000,000-run reference, worst single cell in the grid
# (times from the pure-Python loop this replaced; NumPy runs them about 5x
# faster, which leaves the trade-off where it was):
#
#      10,000   1.31 pp    0.07 s per league
#      50,000   0.50 pp    0.37 s     <- here
#     200,000   0.23 pp    1.43 s
#   1,000,000   0.11 pp    7.2  s
#  10,000,000   0.04 pp   72    s
#
# 50,000 keeps the worst cell at a third of the model's error while the page
# still shows whole percent, where 0.5pp is half a displayed digit. Going
# further buys precision beneath both the display and the model.
DEFAULT_SIMULATIONS = 50_000
DEFAULT_SEED = 20260809
# Runs drawn per batch of arrays (see simulate_season).
SIMULATION_CHUNK = 1_000

# Per-run strength shock, in log-odds of home win against away win: a club
# drawn +0.15 has every remaining fixture's win odds multiplied by exp(0.15)
# (1.16x) against its loss odds, draws renormalised. Fitted by backtest on the
# finished seasons 2016-2025, both divisions, simulating from the start, a
# quarter, half and three quarters in and scoring the final table (t clustered
# by season-league, 20 clusters):
#
#     sd     RPS over positions      log loss of the actual position
#     0.10   -0.00049 (t -3.0)       -0.0113 (t -2.9)
#     0.15   -0.00084 (t -2.7)       -0.0183 (t -3.0)
#     0.20   -0.00105 (t -2.3)       -0.0205 (t -2.3)
#     0.25   -0.00098 (t -1.6)       -0.0178 (t -1.6)
#
# Negative on both halves (2016-2020, 2021-2025) and in both divisions; 0.15
# is the middle of the basin. The shock does not touch single-match odds.
#
# Re-fit for elo-v13.0 the same way (10,000 runs; against sd 0.15 on the same
# model, which the correctly signed xG margin had made slightly over-sure:
# log loss of the place +0.0015, t +2.8, with no shock change):
#
#     sd     RPS over positions      log loss of the actual position
#     0.20   -0.00051 (t -3.2)       -0.0125 (t -2.6)
#     0.25   -0.00077 (t -2.4)       -0.0177 (t -2.2)
#     0.30   -0.00071 (t -1.5)       -0.0127 (t -1.2)
#
# 0.20 already beat 0.15 on elo-v12.2 with the seasons since (RPS t -2.6), so
# part of the move is the data. Against elo-v12.2 as shipped (sd 0.15), the
# whole of elo-v13.0 is RPS -0.00097 (t -2.5), log loss -0.0098 (t -2.6),
# negative in both halves and both divisions. 0.20 is the shrunk value.
#
# Re-checked on elo-v16.0 (the unclamped margin spreads the ratings again):
# 0.225 / 0.25 against 0.20, RPS -0.00016 (t -1.90) / -0.00026 (t -1.56), but
# walk-forward over 0.15-0.30 the pick wanders and 2019-2021 come out worse
# (RPS +0.00010), so 0.20 stays (experiments/improvements/season_sd_oos.py).
STRENGTH_SD = 0.20


@dataclass(frozen=True)
class SimulationConfig:
    simulations: int = DEFAULT_SIMULATIONS
    seed: int = DEFAULT_SEED
    strength_sd: float = STRENGTH_SD


@dataclass
class TeamProjection:
    team_id: str
    team: str
    rating: float
    current_position: int
    current_points: int
    current_goal_difference: int
    played: int
    # position_probabilities[0] is the chance of finishing 1st.
    position_probabilities: list[float]
    # The median of the runs' final points (a whole number); the mean, which
    # a lopsided spread drags, only breaks ties in `projections`' order.
    expected_points: float
    # Season totals averaged over the runs: goals already scored plus the
    # simulated scorelines of the remaining fixtures.
    expected_goals_for: float = 0.0
    expected_goals_against: float = 0.0
    # The mean of the runs' final points, beside the median: what a difference of
    # means (the what-if page) is added to, and what orders clubs on one median.
    mean_points: float = 0.0
    # Eight runs in ten end on this many points or between: the 10th and 90th percentiles.
    points_range: tuple[int, int] = (0, 0)
    # With play-offs (`simulation.playoffs`): the chance of winning the
    # promotion bracket, of going up through its final, and of going down
    # through the survival tie.
    playoff_win: float = 0.0
    promoted_via_playoff: float = 0.0
    relegated_via_playoff: float = 0.0


@dataclass
class SeasonProjection:
    teams: list[TeamProjection]
    simulations: int
    seed: int
    matches_remaining: int
    matches_played: int
    # position_points[0] is the median points of the team finishing 1st.
    position_points: list[int] | None = None
    # place_points[p][n] is the share of runs in which the club finishing p + 1 had `place_points_from` + n
    # points; the points outside every run are cut from both ends.
    place_points: list[list[float]] | None = None
    place_points_from: int = 0
    strength_sd: float = 0.0
    # conditionals[fixture][outcome][side][position] counts the runs in which that
    # fixture's home (side 0) or away (side 1) club finished in that position
    # *given* that fixture came out that way (0 home win, 1 draw, 2 away win).
    # Index order matches `_fixtures`, so fixture i here is the i-th unplayed
    # match in `matches`.
    conditionals: list[list[list[list[int]]]] | None = None
    # Run by run, for the other division's play-off tie: the bracket winner
    # (with a bracket) and the club at `keep_position`, each with its shock.
    bracket_winners: Opponent | None = None
    kept: Opponent | None = None
    # With `rival_bands`: rivals[fixture][outcome][club][band] counts the runs in
    # which the club finished inside that band *given* the fixture's outcome,
    # for every club and not only the two playing (the matches that matter to
    # *other* clubs); rival_runs[fixture][outcome] is how many runs had that outcome.
    rivals: np.ndarray | None = None
    rival_runs: np.ndarray | None = None
    # With `keep_runs`: the clubs in simulation order, and every run's finishing
    # order (club index per place, best first) and strength shocks, so the
    # play-offs can be played afterwards (`pipeline`, with the other division's).
    club_ids: tuple[str, ...] = ()
    run_order: np.ndarray | None = None
    run_shock: np.ndarray | None = None
    # With play-offs: the tie both divisions play, pairing by pairing (the upper
    # division's club, the lower division's bracket winner, the share of runs that
    # paired them, the share of those the upper club won), and per club the share
    # of runs it played the survival tie against the tier below and the share of
    # those it won. A finished season's play-offs fill these with what happened.
    tie_pairs: list[tuple[str, str, float, float]] | None = None
    survival_ties: dict[str, tuple[float, float]] | None = None
    # With a promotion bracket: its matches in order, each pairing by pairing (home,
    # away, the share of runs that played it, the share of those the home side won).
    bracket_matches: list[list[tuple[str, str, float, float]]] | None = None


# The score grid's cells, row-major (home goals i, away goals j), split by the
# result each one is: the same 36 home wins, 9 draws and 36 away wins for every
# fixture, so every fixture's three scoreline tables have the same lengths.
_CELLS = [(i, j) for i in range(GOAL_CAP + 1) for j in range(GOAL_CAP + 1)]
_BY_OUTCOME = [
    np.array([k for k, (i, j) in enumerate(_CELLS) if keep(i, j)])
    for keep in (lambda i, j: i > j, lambda i, j: i == j, lambda i, j: i < j)
]
# One width for every table (the 9 draws padded with scorelines of chance 0,
# which an alias table never keeps), and each table's scorelines in order.
TABLE_WIDTH = max(len(cells) for cells in _BY_OUTCOME)
SCORELINE_TABLES = np.zeros((3, TABLE_WIDTH, 2))
for _code, _cells in enumerate(_BY_OUTCOME):
    SCORELINE_TABLES[_code, :len(_cells)] = [_CELLS[k] for k in _cells]
_FACTORIAL = np.array([math.factorial(n) for n in range(GOAL_CAP + 1)], dtype=float)
# The pressure differences a run-in fixture's odds are worked out at; a run's
# odds are interpolated between them (the odds are smooth in it).
STAKES_GAPS = np.linspace(-2.0, 2.0, 41)  # B (P_home - P_away): B up to 2 in the last rounds


@dataclass
class Fixtures:
    """Everything the simulation needs per unplayed fixture, as arrays.

    Each fixture has a scoreline table per result (home win, draw, away win):
    `chances[fixture, outcome, column]` is the chance of the scoreline in
    `SCORELINE_TABLES[outcome, column]` given that result. `accept` and
    `alias` are the same tables as alias tables (Walker's method), flat by
    (fixture * 3 + outcome) * TABLE_WIDTH + column: a draw lands on a column
    uniformly, keeps it with chance `accept`, and otherwise takes the
    column's `alias`, so a scoreline costs two lookups instead of a search."""
    home: np.ndarray
    away: np.ndarray
    home_win: np.ndarray
    home_or_draw: np.ndarray
    chances: np.ndarray
    accept: np.ndarray
    alias: np.ndarray
    # The run-in (`model.stakes`): each fixture's date (as an index), the
    # fixtures in the run-in, and for each of those its home-win and
    # home-or-draw odds at every STAKES_GAPS value.
    day: np.ndarray | None = None
    stakes: np.ndarray | None = None
    stakes_home_win: np.ndarray | None = None
    stakes_home_or_draw: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self.home)


def _score_grids(lam: np.ndarray, mu: np.ndarray, rho: float) -> np.ndarray:
    """score_grid for every row of `lam` and `mu` at once, flattened to
    (rows, cells): Poisson for each side, the Dixon-Coles correction on the
    four low scores (clipped at zero), renormalised."""
    count = len(lam)
    lam = lam.reshape(count, 1)
    mu = mu.reshape(count, 1)
    goals = np.arange(GOAL_CAP + 1)
    grid = (np.exp(-lam) * lam ** goals / _FACTORIAL)[:, :, None] * (np.exp(-mu) * mu ** goals / _FACTORIAL)[:, None, :]
    lam, mu = lam[:, 0], mu[:, 0]
    grid[:, 0, 0] *= np.maximum(1.0 - lam * mu * rho, 0.0)
    grid[:, 0, 1] *= np.maximum(1.0 + lam * rho, 0.0)
    grid[:, 1, 0] *= np.maximum(1.0 + mu * rho, 0.0)
    grid[:, 1, 1] *= max(1.0 - rho, 0.0)
    grid = grid.reshape(count, (GOAL_CAP + 1) ** 2)
    return grid / grid.sum(axis=1, keepdims=True)


def _blended(grid: np.ndarray, elo: np.ndarray, weight: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """(the grid's own result odds, the outcome odds): blend_outcomes, a
    geometric blend with the Elo odds, or the Elo odds alone (no weight)."""
    own = np.stack([grid[:, cells].sum(axis=1) for cells in _BY_OUTCOME], axis=1)
    if weight is None:
        return own, elo
    odds = elo ** weight * own ** (1.0 - weight)
    return own, odds / odds.sum(axis=1, keepdims=True)


def _fixtures(
    matches: list[Match], ratings: dict[str, float], index_of: dict[str, int], config: EloConfig,
    ad: AttackDefence, blend: bool = True, league: str = "", played: np.ndarray | None = None,
    stakes: bool = False, shifts: dict[str, float] | None = None, box_gaps: dict[str, Gap] | None = None,
) -> Fixtures:
    """Every unplayed fixture's outcome odds and scoreline tables, computed
    once and all together: `model.pricing`'s match odds with the score grids
    (score_grid, blend_outcomes, conditional_scorelines) as arrays, one row
    per fixture, rather than a Python grid each. `league` is the division
    the fixtures are played in (`pricing.elo_odds`). With `stakes`, the
    fixtures both of whose sides will have played STAKES_FROM by their date
    (`played`: each club's count today) also get their odds at every
    STAKES_GAPS value, for the run-in (`model.stakes`). `shifts` (match_id -> the same term's units) adds
    what else moves a fixture's prediction: its confirmed XIs (`model.lineup`). `box_gaps` (match_id -> the
    clubs' box share, home less away) adds that term (`pricing.with_box_share`)."""
    shifts = shifts or {}
    box_gaps = box_gaps or {}
    unplayed = [match for match in matches if not match.played]

    def priced(match: Match, gaps: list[float]) -> list[tuple[tuple[float, float, float], tuple[float, float], float, float]]:
        """(Elo odds, goal rates, blend weight, rating gap) for `match` at each stakes gap."""
        home_id, away_id = team_ids(match)
        odds = [elo_odds(match, ratings[home_id], ratings[away_id], config, league, stakes=g) for g in gaps]
        odds, box = with_box_share(odds, ad, match, gaps, box_gaps.get(match.match_id), config)
        return [((o.home_win, o.draw, o.away_win), rates, blend_weight(o, ad), o.rating_gap)
                for o, rates in zip(odds, goal_rates(odds, ad, match, gaps, box))]

    home, away, lam, mu, elo, weight, goal_lam, goal_mu = [], [], [], [], [], [], [], []
    for match in unplayed:
        home_id, away_id = team_ids(match)
        ((odds, rates, w, gap),) = priced(match, [shifts.get(match.match_id, 0.0)])
        home.append(index_of[home_id])
        away.append(index_of[away_id])
        lam.append(rates[0])
        mu.append(rates[1])
        elo.append(odds)
        weight.append(w)
        scoring = scoreline_rates(*rates, ad.config, gap)
        goal_lam.append(scoring[0])
        goal_mu.append(scoring[1])
    count = len(unplayed)
    lam = np.array(lam, dtype=float)
    mu = np.array(mu, dtype=float)
    weight = np.array(weight, dtype=float).reshape(count, 1)
    grid = _score_grids(lam, mu, ad.config.rho)
    own, odds = _blended(grid, np.array(elo, dtype=float).reshape(count, 3), weight if blend else None)
    # The scorelines' own grid (`pricing.match_odds`): how many goals, not who wins.
    goals = _score_grids(np.array(goal_lam, dtype=float), np.array(goal_mu, dtype=float), ad.config.rho)
    goals_own = np.stack([goals[:, cells].sum(axis=1) for cells in _BY_OUTCOME], axis=1)
    days = {date: index for index, date in enumerate(sorted({match.date for match in unplayed}))}
    day = np.array([days[match.date] for match in unplayed], dtype=np.intp)
    run_in = np.zeros(0, dtype=np.intp)
    stakes_home_win = stakes_home_or_draw = None
    if stakes and count:
        # Each side's matches by a fixture's date: today's, plus its unplayed
        # fixtures dated before it.
        home_at, away_at = np.array(home, dtype=np.intp), np.array(away, dtype=np.intp)
        by_then = np.empty((count, 2), dtype=np.int64)
        for f in range(count):
            before = day < day[f]
            done = played + np.bincount(home_at[before], minlength=len(played)) \
                + np.bincount(away_at[before], minlength=len(played))
            by_then[f] = done[home_at[f]], done[away_at[f]]
        run_in = np.nonzero(by_then.min(axis=1) >= STAKES_FROM)[0]
        if len(run_in):
            rows = np.repeat(run_in, len(STAKES_GAPS))
            shifted = [row for f in run_in
                       for row in priced(unplayed[f], (STAKES_GAPS + shifts.get(unplayed[f].match_id, 0.0)).tolist())]
            shifted_elo = np.array([odds for odds, _, _, _ in shifted], dtype=float)
            shifted_lam = np.array([rates[0] for _, rates, _, _ in shifted], dtype=float)
            shifted_mu = np.array([rates[1] for _, rates, _, _ in shifted], dtype=float)
            shifted_weight = np.array([w for _, _, w, _ in shifted], dtype=float).reshape(len(rows), 1)
            _, shifted_odds = _blended(_score_grids(shifted_lam, shifted_mu, ad.config.rho),
                                       shifted_elo, shifted_weight if blend else None)
            shape = (len(run_in), len(STAKES_GAPS))
            stakes_home_win = shifted_odds[:, 0].reshape(shape)
            stakes_home_or_draw = (shifted_odds[:, 0] + shifted_odds[:, 1]).reshape(shape)
    # conditional_scorelines then the per-outcome tables: within an outcome the
    # cells keep the scoreline grid's own proportions, so each table is its
    # cells of that result over their total (an outcome the grid gives no
    # mass, which Poisson cells never quite are, falls back to its last scoreline).
    chances = np.zeros((count, 3, TABLE_WIDTH))
    for code, cells in enumerate(_BY_OUTCOME):
        total = goals_own[:, code:code + 1]
        chances[:, code, :len(cells)] = goals[:, cells] / np.where(total > 0, total, 1.0)
        chances[total[:, 0] <= 0, code, len(cells) - 1] = 1.0
    accept, alias = _alias_tables(chances.reshape(count * 3, TABLE_WIDTH))
    return Fixtures(
        home=np.array(home, dtype=np.intp),
        away=np.array(away, dtype=np.intp),
        home_win=odds[:, 0].copy(),
        home_or_draw=odds[:, 0] + odds[:, 1],
        chances=chances,
        accept=accept.ravel(),
        alias=alias.ravel(),
        day=day,
        stakes=run_in,
        stakes_home_win=stakes_home_win,
        stakes_home_or_draw=stakes_home_or_draw,
    )


def _alias_tables(chances: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Walker alias tables for every row of `chances` at once (rows sum to 1).

    Robin Hood pairing, in lockstep across the rows: each round closes the
    smallest open column of every row, keeping its own scaled chance and
    handing the rest of its slot to the row's largest open column. A column
    of chance 0 always hands over, so padding is never drawn."""
    rows, width = chances.shape
    scaled = chances * width
    accept = np.ones((rows, width))
    alias = np.tile(np.arange(width), (rows, 1))
    open_ = np.ones((rows, width), dtype=bool)
    every = np.arange(rows)
    for _ in range(width - 1):
        small = np.argmin(np.where(open_, scaled, np.inf), axis=1)
        large = np.argmax(np.where(open_, scaled, -np.inf), axis=1)
        accept[every, small] = scaled[every, small]
        alias[every, small] = large
        scaled[every, large] -= 1.0 - scaled[every, small]
        open_[every, small] = False
    return accept, alias


def simulate_season(
    matches: list[Match],
    ratings: dict[str, float],
    *,
    ad: AttackDefence | None = None,
    config: SimulationConfig | None = None,
    elo_config: EloConfig | None = None,
    tally_conditionals: bool = True,
    playoffs: Playoffs | None = None,
    keep_position: int | None = None,
    league: str = "",
    stakes_lines: tuple[int, ...] = (),
    rival_bands: tuple[tuple[int, int], ...] = (),
    keep_runs: bool = False,
    shifts: dict[str, float] | None = None,
    box_gaps: dict[str, Gap] | None = None,
) -> SeasonProjection:
    """`ad` is the attack/defence state as of the matches given; the outcome odds
    are its blend with the Elo odds. Without one every club is an average side,
    the Elo odds stand alone and only shape the scorelines. With
    `tally_conditionals` off the per-fixture branch tallies (`conditionals`,
    for the high-stakes swings) are skipped and left None: a fifth of the work,
    which the season-shape snapshots never read.

    `playoffs` plays the post-season ties in every run, on a random stream of
    their own, so the finishing chances are the same with them as without;
    `keep_position` records that place's club and shock per run, for the
    division whose play-off it meets. `league` is the division the season is
    played in, for its match odds (`model.pricing`); the play-off ties go
    without the surface edge.
    `stakes_lines` (`pipeline.stakes_lines`) switches on the run-in's table
    stakes, each run's from its own table; the play-off ties go without.
    `rival_bands` (first, last places) tallies, for every club, its chance of
    each band given each fixture's outcome (`rivals`): one matrix product of the
    runs' outcome and band indicators a chunk, so it costs a fraction of the
    per-fixture position tallies above. `keep_runs` keeps every run's finishing
    order and shocks (`run_order`, `run_shock`) for `play_postseason`. `shifts` as in `_fixtures`: the
    confirmed XIs' term for a fixture about to kick off; `box_gaps` too, the clubs' share of the play lately, for the matches it still says something about."""
    config = config or SimulationConfig()
    elo_config = elo_config or EloConfig()
    blend = ad is not None
    ad = ad or AttackDefence()

    current: list[TableRow] = table_from_matches(matches)
    positions = {row.team_id: index + 1 for index, row in enumerate(current)}
    by_id = {row.team_id: row for row in current}
    team_ids = list(by_id)

    missing = [team_id for team_id in team_ids if team_id not in ratings]
    if missing:
        raise KeyError(f"no rating for {missing}")

    # Runs are drawn a chunk at a time as arrays -- runs down, fixtures or
    # clubs across -- rather than one run at a time in Python: the same draws
    # and the same arithmetic per run, about 30x the throughput. A chunk keeps
    # each array to a few megabytes whatever the run count.
    count = len(team_ids)
    index_of = {team_id: index for index, team_id in enumerate(team_ids)}
    rows = [by_id[team_id] for team_id in team_ids]
    cuts = tuple(b for b in stakes_lines if b < count)
    played_now = np.array([row.played for row in rows], dtype=np.int64)
    fixtures = _fixtures(matches, ratings, index_of, elo_config, ad, blend, league, played_now, bool(cuts), shifts,
                         box_gaps)
    fixture_count = len(fixtures)
    home, away = fixtures.home, fixtures.away
    home_chance, home_or_draw_chance = fixtures.home_win, fixtures.home_or_draw
    # Fixture -> club incidence, so a chunk's per-fixture points and goals
    # become per-club totals with one matrix product each. Floats, which the
    # product runs on BLAS for (integer products do not, and were half the
    # time); the sums are small whole numbers, so they come back exact.
    at_home = np.zeros((fixture_count, count))
    at_home[np.arange(fixture_count), home] = 1.0
    away_side = np.zeros((fixture_count, count))
    away_side[np.arange(fixture_count), away] = 1.0
    to_clubs = lambda per_fixture, incidence: np.rint(per_fixture @ incidence).astype(np.int64)
    accept, alias = fixtures.accept, fixtures.alias
    scoreline_tables = SCORELINE_TABLES.reshape(3 * TABLE_WIDTH, 2)
    home_points = np.array([POINTS_FOR_WIN, POINTS_FOR_DRAW, 0], dtype=float)
    away_points = np.array([0, POINTS_FOR_DRAW, POINTS_FOR_WIN], dtype=float)
    base_points = np.array([row.points for row in rows], dtype=np.int64)
    base_goals_for = np.array([row.goals_for for row in rows], dtype=np.int64)
    base_goals_against = np.array([row.goals_against for row in rows], dtype=np.int64)

    # Clubs level on simulated points are separated on simulated goal
    # difference, then simulated goals scored. Both accrue from the scorelines
    # drawn below, so the tiebreak is the finish as simulated -- not today's
    # table, which already has this season's points baked into it. Level on
    # all three, the club higher in today's table (which carries the
    # head-to-head tiebreak) finishes higher; `public/season-sim.js` ranks the
    # same way.
    #
    # The sort key packs points | goal_difference | goals_for | index into one
    # integer, best first. Goal difference is signed, so it is shifted by a
    # fixed offset before packing; the constants below comfortably cover a full
    # season (current GD plus at most 8 * remaining matches either way).
    goals_width = 10  # 1024 slots: covers GD +/- ~500 and goals_for up to ~1000
    offset_gd = 1 << (goals_width - 1)  # 512, keeps signed GD inside [0, 1024)
    index_width = count.bit_length()
    club_index = np.arange(count, dtype=np.int64)

    # Tallies. counts[club][position]; conditionals[fixture][outcome][side]
    # [position] counts the runs in which that fixture's home (side 0) or away
    # (side 1) club finished there *given* that fixture came out that way (the
    # high-stakes swings; a fixture moves only its own two clubs' tallies, so
    # the other clubs take no cells); position_hist
    # [position][points] gives the median points per finishing position.
    counts = np.zeros(count * count, dtype=np.int64)
    points_total = np.zeros(count, dtype=np.int64)
    goals_for_total = np.zeros(count, dtype=np.int64)
    goals_against_total = np.zeros(count, dtype=np.int64)
    max_points = int(base_points.max(initial=0)) + 3 * fixture_count
    position_hist = np.zeros(count * (max_points + 1), dtype=np.int64)
    points_hist = np.zeros(count * (max_points + 1), dtype=np.int64)  # [club][points]
    conditionals = np.zeros(fixture_count * 3 * 2 * count if tally_conditionals else 0, dtype=np.int64)
    fixture_slot = np.arange(fixture_count, dtype=np.int64) * 3
    band_count = len(rival_bands)
    rival_tally = np.zeros((fixture_count * 3, count * band_count)) if rival_bands else None
    rival_runs = np.zeros(fixture_count * 3) if rival_bands else None

    # The run-in, by date: its fixtures, their rows in the stakes odds, each
    # club's matches left on that date, and how many fixtures (in date order)
    # come before it. Each run's table is built up once per chunk, a date's
    # block of fixtures at a time.
    by_day = np.argsort(fixtures.day, kind="stable")
    sorted_days = fixtures.day[by_day]
    run_in_days = []
    rounds = 2 * (count - 1)
    for date in sorted(set(fixtures.day[fixtures.stakes].tolist())):
        rows_in = np.nonzero(fixtures.day[fixtures.stakes] == date)[0]
        before = fixtures.day < date
        done = played_now + np.bincount(home[before], minlength=count) + np.bincount(away[before], minlength=count)
        members = fixtures.stakes[rows_in]
        # The clubs playing that day, and where each fixture's two sides sit among them.
        clubs = np.unique(np.concatenate([home[members], away[members]]))
        lift = np.array([stakes_boost(int(min(rounds - done[h], rounds - done[a])))
                         for h, a in zip(home[members], away[members])])
        run_in_days.append((members, rows_in, rounds - done, int(np.searchsorted(sorted_days, date)), clubs,
                            np.searchsorted(clubs, home[members]), np.searchsorted(clubs, away[members]), lift))
    gap_step = STAKES_GAPS[1] - STAKES_GAPS[0]

    rng = np.random.default_rng(config.seed)
    strength_sd = config.strength_sd
    knockout = tally = None
    # A league too small for a play-off place (test fixtures) plays none.
    if playoffs is not None and max((*playoffs.bracket, playoffs.survival_position or 0), default=0) > count:
        playoffs = None
    if keep_position is not None and keep_position > count:
        keep_position = None
    if playoffs is not None:
        knockout = Knockout(playoffs, team_ids, ratings, ad, elo_config, max(match.date for match in matches),
                            blend, config.seed)
        tally = PlayoffTally(*(np.zeros(count, dtype=np.int64) for _ in range(3)), [], [])
    kept_club: list[np.ndarray] = []
    kept_shock: list[np.ndarray] = []
    run_orders: list[np.ndarray] = []
    run_shocks: list[np.ndarray] = []
    done = 0
    while done < config.simulations:
        runs = min(SIMULATION_CHUNK, config.simulations - done)
        done += runs
        home_win = np.broadcast_to(home_chance, (runs, fixture_count))
        home_or_draw = np.broadcast_to(home_or_draw_chance, (runs, fixture_count))
        shock = np.zeros((runs, count))
        if strength_sd:
            # exp(shock) per club: a fixture's win odds scale by boost[home] /
            # boost[away], its loss odds by the inverse, and the three renormalise.
            shock = rng.normal(0.0, strength_sd, (runs, count))
            boost = np.exp(shock)
            ratio = boost[:, home] / boost[:, away]
            home_weight = home_win * ratio
            draw_weight = home_or_draw - home_win
            total = home_weight + draw_weight + (1.0 - home_or_draw) / ratio
            home_win = home_weight / total
            home_or_draw = (home_weight + draw_weight) / total
        roll = rng.random((runs, fixture_count))
        # 0 home win, 1 draw, 2 away win.
        outcome = (roll >= home_win).astype(np.int64) + (roll >= home_or_draw)
        if run_in_days:
            # The run-in, a date at a time, at the odds each run's own table
            # gives it (the same rolls; every fixture before it decided).
            # int32: the pressure's arithmetic runs twice as fast as on int64.
            table_points = np.tile(base_points.astype(np.int32), (runs, 1))
            walked = 0
            for members, rows_in, left, upto, clubs, home_at, away_at, lift in run_in_days:
                if upto > walked:
                    block = by_day[walked:upto]
                    table_points += to_clubs(home_points[outcome[:, block]], at_home[block]) \
                        + to_clubs(away_points[outcome[:, block]], away_side[block])
                    walked = upto
                pressure = run_pressures(table_points, left, cuts, clubs)
                gap = (pressure[:, home_at] - pressure[:, away_at]) * lift
                # Linear interpolation between the odds at STAKES_GAPS.
                position = (gap - STAKES_GAPS[0]) / gap_step
                below = np.minimum(position.astype(np.intp), len(STAKES_GAPS) - 2)
                share = position - below
                column = np.arange(len(members))
                tables = (fixtures.stakes_home_win[rows_in], fixtures.stakes_home_or_draw[rows_in])
                win, win_or_draw = (table[column, below] + share * (table[column, below + 1] - table[column, below])
                                    for table in tables)
                if strength_sd:
                    weighted = win * ratio[:, members]
                    total = weighted + (win_or_draw - win) + (1.0 - win_or_draw) / ratio[:, members]
                    win, win_or_draw = weighted / total, (weighted + win_or_draw - win) / total
                outcome[:, members] = (roll[:, members] >= win).astype(np.int64) + (roll[:, members] >= win_or_draw)
        # The scoreline, from the fixture's alias table for that outcome: the
        # draw's whole part picks a column, its fraction keeps it or takes the
        # alias.
        slot = rng.random((runs, fixture_count)) * TABLE_WIDTH
        column = slot.astype(np.int64)
        table = (fixture_slot + outcome) * TABLE_WIDTH
        column = np.where(slot - column < accept[table + column], column, alias[table + column])
        home_goals = scoreline_tables[outcome * TABLE_WIDTH + column, 0]
        away_goals = scoreline_tables[outcome * TABLE_WIDTH + column, 1]

        points = base_points + to_clubs(home_points[outcome], at_home) + to_clubs(away_points[outcome], away_side)
        goals_for = base_goals_for + to_clubs(home_goals, at_home) + to_clubs(away_goals, away_side)
        goals_against = base_goals_against + to_clubs(away_goals, at_home) + to_clubs(home_goals, away_side)
        packed = (
            ((points << goals_width) + (goals_for - goals_against + offset_gd)) << goals_width
        ) + goals_for
        packed = (packed << index_width) + (count - 1 - club_index)  # descending sort: the lower index wins
        order = np.argsort(-packed, axis=1)  # club per finishing position, best first
        position = np.empty_like(order)
        position[np.arange(runs)[:, None], order] = club_index

        if keep_runs:
            run_orders.append(order)
            run_shocks.append(shock)
        if rival_bands:
            happened = (outcome[:, :, None] == np.arange(3)).reshape(runs, -1).astype(np.float32)
            inside = np.stack([(position >= first - 1) & (position < last) for first, last in rival_bands],
                              axis=2).reshape(runs, -1).astype(np.float32)
            rival_tally += happened.T @ inside  # whole numbers below 2**24: exact in float32
            rival_runs += happened.sum(axis=0)
        if knockout is not None:
            knockout.play(order, shock, done - runs, tally)
        if keep_position is not None:
            kept_club.append(order[:, keep_position - 1])
            kept_shock.append(shock[np.arange(runs), order[:, keep_position - 1]])
        counts += np.bincount((club_index * count + position).ravel(), minlength=count * count)
        points_total += points.sum(axis=0)
        goals_for_total += goals_for.sum(axis=0)
        goals_against_total += goals_against.sum(axis=0)
        position_hist += np.bincount((position * (max_points + 1) + points).ravel(), minlength=position_hist.size)
        points_hist += np.bincount((club_index * (max_points + 1) + points).ravel(), minlength=points_hist.size)
        if tally_conditionals:
            branch = (fixture_slot + outcome) * 2
            for side_index, side in enumerate((home, away)):
                cells = (branch + side_index) * count + position[:, side]
                conditionals += np.bincount(cells.ravel(), minlength=conditionals.size)

    counts = counts.reshape(count, count)
    if tally_conditionals:
        conditionals = conditionals.reshape(fixture_count, 3, 2, count)
        # Each run leaves a fixture's two clubs in exactly one outcome branch,
        # so per side the three branches must sum to the run count.
        assert (conditionals.sum(axis=(1, 3)) == config.simulations).all(), "branch tally mismatch"

    halfway = (config.simulations + 1) // 2
    position_points = [
        int(np.searchsorted(np.cumsum(hist), halfway))
        for hist in position_hist.reshape(count, max_points + 1)
    ]

    median_points = [
        int(np.searchsorted(np.cumsum(hist), halfway))
        for hist in points_hist.reshape(count, max_points + 1)
    ]
    points_ranges = [
        tuple(int(np.searchsorted(np.cumsum(hist), config.simulations * share)) for share in (0.1, 0.9))
        for hist in points_hist.reshape(count, max_points + 1)
    ]
    by_place = position_hist.reshape(count, max_points + 1)
    seen = np.flatnonzero(by_place.sum(axis=0))
    lowest, highest = (int(seen[0]), int(seen[-1])) if seen.size else (0, 0)
    mean_points = {team_id: float(points_total[index]) / config.simulations for index, team_id in enumerate(team_ids)}

    simulations = config.simulations
    projections = [
        TeamProjection(
            team_id=team_id,
            team=rows[index].team,
            rating=ratings[team_id],
            current_position=positions[team_id],
            current_points=rows[index].points,
            current_goal_difference=rows[index].goal_difference,
            played=rows[index].played,
            position_probabilities=(counts[index] / simulations).tolist(),
            expected_points=float(median_points[index]),
            expected_goals_for=float(goals_for_total[index] / simulations),
            expected_goals_against=float(goals_against_total[index] / simulations),
            mean_points=mean_points[team_id],
            points_range=points_ranges[index],
            **({} if tally is None else {
                "playoff_win": float(tally.bracket_wins[index] / simulations),
                "promoted_via_playoff": float(tally.promoted[index] / simulations),
                "relegated_via_playoff": float(tally.relegated[index] / simulations),
            }),
        )
        for index, team_id in enumerate(team_ids)
    ]
    projections.sort(key=lambda projection: (-projection.expected_points, -mean_points[projection.team_id], projection.team))

    return SeasonProjection(
        teams=projections,
        simulations=simulations,
        seed=config.seed,
        matches_remaining=len(fixtures),
        matches_played=sum(1 for match in matches if match.played),
        position_points=position_points,
        place_points=(by_place[:, lowest:highest + 1] / simulations).tolist(),
        place_points_from=lowest,
        strength_sd=strength_sd,
        conditionals=conditionals.tolist() if tally_conditionals else None,
        rivals=np.rint(rival_tally).astype(np.int64).reshape(fixture_count, 3, count, band_count) if rival_bands else None,
        rival_runs=np.rint(rival_runs).astype(np.int64).reshape(fixture_count, 3) if rival_bands else None,
        bracket_winners=Opponent(tuple(team_ids), np.concatenate(tally.winner_club), np.concatenate(tally.winner_shock))
        if tally is not None and tally.winner_club else None,
        kept=Opponent(tuple(team_ids), np.concatenate(kept_club), np.concatenate(kept_shock)) if kept_club else None,
        club_ids=tuple(team_ids),
        run_order=np.concatenate(run_orders) if keep_runs else None,
        run_shock=np.concatenate(run_shocks) if keep_runs else None,
    )


def kept_at(projection: SeasonProjection, position: int) -> Opponent:
    """The club that finished `position` in every run, with its shock: what a
    division above or below plays its tie against (`keep_position`, afterwards)."""
    order, shock = projection.run_order, projection.run_shock
    club = order[:, position - 1]
    return Opponent(projection.club_ids, club, shock[np.arange(len(order)), club])


def postseason_tally(
    projection: SeasonProjection, playoffs: Playoffs, ratings: dict[str, float], ad: AttackDefence,
    elo_config: EloConfig, on: str, blend: bool = True,
) -> PlayoffTally:
    """`playoffs` played over the runs `projection` kept (`keep_runs`), without
    touching it. The draws are those `simulate_season(playoffs=...)` would make
    on the same runs."""
    count = len(projection.club_ids)
    knockout = Knockout(playoffs, list(projection.club_ids), ratings, ad, elo_config, on, blend, projection.seed)
    tally = PlayoffTally(*(np.zeros(count, dtype=np.int64) for _ in range(3)), [], [])
    play_runs(knockout, projection.run_order, projection.run_shock, SIMULATION_CHUNK, tally)
    return tally


def _bracket_matches(projection: SeasonProjection, tally: PlayoffTally) -> list[list[tuple[str, str, float, float]]]:
    """The bracket's matches from a tally, each pairing as (home, away, share of runs, home win share)."""
    ids = projection.club_ids
    matches = []
    for runs, wins in zip(tally.match_runs, tally.match_home_wins):
        homes, aways = np.nonzero(runs)
        matches.append([
            (ids[h], ids[a], float(runs[h, a] / projection.simulations), float(wins[h, a] / runs[h, a]))
            for h, a in zip(homes.tolist(), aways.tolist())
        ])
    return matches


def bracket_winners(projection: SeasonProjection, bracket: tuple[int, ...], ladder: bool,
                    ratings: dict[str, float], ad: AttackDefence, elo_config: EloConfig, on: str,
                    decided: tuple[tuple[int, str], ...] = ()) -> Opponent:
    """The promotion bracket's winner of every run (club and shock), for the
    division above to play its tie against; the bracket `play_postseason` plays
    (`decided`: its matches already played, as `Playoffs.decided`).
    Its matches are kept on `projection` (`bracket_matches`) for the division above's report."""
    tally = postseason_tally(projection, Playoffs(bracket=bracket, ladder=ladder, decided=decided),
                             ratings, ad, elo_config, on)
    projection.bracket_matches = _bracket_matches(projection, tally)
    return Opponent(projection.club_ids, np.concatenate(tally.winner_club), np.concatenate(tally.winner_shock))


def play_postseason(
    projection: SeasonProjection, playoffs: Playoffs, ratings: dict[str, float], ad: AttackDefence,
    elo_config: EloConfig, on: str, blend: bool = True,
) -> PlayoffTally:
    """Play `playoffs` over the kept runs and write each club's chances into its
    `playoff_win`, `promoted_via_playoff` and `relegated_via_playoff`."""
    tally = postseason_tally(projection, playoffs, ratings, ad, elo_config, on, blend)
    index = {team_id: i for i, team_id in enumerate(projection.club_ids)}
    for team in projection.teams:
        i = index[team.team_id]
        team.playoff_win = float(tally.bracket_wins[i] / projection.simulations)
        team.promoted_via_playoff = float(tally.promoted[i] / projection.simulations)
        team.relegated_via_playoff = float(tally.relegated[i] / projection.simulations)
    if tally.winner_club:
        projection.bracket_winners = Opponent(
            projection.club_ids, np.concatenate(tally.winner_club), np.concatenate(tally.winner_shock))
    if tally.match_runs is not None:
        projection.bracket_matches = _bracket_matches(projection, tally)
    if tally.tie_runs is not None:
        tops, bottoms = np.nonzero(tally.tie_runs)
        projection.tie_pairs = [
            (tally.ids[top], tally.ids[bottom], float(tally.tie_runs[top, bottom] / projection.simulations),
             float(tally.tie_stays[top, bottom] / tally.tie_runs[top, bottom]))
            for top, bottom in zip(tops.tolist(), bottoms.tolist())
        ]
    if tally.survival_runs is not None:
        projection.survival_ties = {
            team_id: (float(tally.survival_runs[i] / projection.simulations),
                      float(tally.survival_stays[i] / tally.survival_runs[i]))
            for team_id, i in index.items() if tally.survival_runs[i]
        }
    return tally
