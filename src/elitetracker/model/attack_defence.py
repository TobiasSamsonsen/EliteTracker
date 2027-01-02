"""Online attack, defence, finishing and keeping ratings on the log-goals scale.

Each club carries four ratings:

    attack   -- ability to create chances (updated via the blended signal)
    defence  -- ability to prevent chances (updated via the blended signal)
    finishing -- conversion quality: season-level log(total goals / total xG),
                 carried forward with regression, not updated match-by-match
    keeping  -- the keeper: log(xG on target faced / goals let in) over the
                club's last matches with xG on target, against its division
                (elo-v14.0)

A fixture's expected goals are

    home: exp(base + home_advantage + attack[home] - defence[away] + finishing[home] - keeping[away])
    away: exp(base                  + attack[away] - defence[home] + finishing[away] - keeping[home])

After the match, attack and defence move by a step proportional to the
observed signal above or below expectation: the scorer's attack and the
conceder's defence move together, the way a Poisson regression's gradient
does.  That is Elo's idea applied to goals instead of results, with two
numbers per club instead of one, so a club that scores freely and concedes
freely is described as exactly that.

Where fotmob has expected goals (Eliteserien from 2020) the observed goals
are blended with xG, so a lucky win moves the ratings less than a deserved
one -- and because xG is the less noisy signal, those matches earn a bigger
step.  Finishing quality is computed at the season level: each team's
cumulative log(goals / xG) over the full season is stored and carried into
the next season with regression, avoiding the noise of match-level updates.

Two season-start corrections (elo-v13.0): the offseason pull aims at the
division mean shifted by the club's squad market value from the season
before, and a club's first matches of a season take a bigger step. From
elo-v14.0 each division has its own pull (OBOS-ligaen's is stronger); from
elo-v15.0 a club relegated into OBOS-ligaen keeps only half its distance
from the division's mean, so its squad value counts for more.

Keeping (elo-v14.0) is the fourth part: the chances are learnt mostly from xG
(alpha 0.9), so the goals a keeper lets in are left out of the defence rating
and carried by the keeping term instead, over a window that forgets a keeper
who has left.

Scorelines come from the three rates through a Poisson grid with Dixon and
Coles' low-score correction.  The grid's own win/draw/loss odds are blended
75/25 with the Elo odds for the shipped outcome probabilities.
"""

from __future__ import annotations

import bisect
import math
from collections import deque
from dataclasses import dataclass, field

from elitetracker.model.career import SeasonSlice, spared, team_ids
from elitetracker.model.elo import EASED_FROM, model_xg
from elitetracker.model.europe_rating import EuropeanEvent, share_of
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN, MatchProbabilities
from elitetracker.normalize.matches import Match, on_pitch

GOAL_CAP = 8  # P(9+) is under 1e-4 at Norwegian scoring rates; the grid is renormalised
OUTCOME_BLEND = 0.25  # weight on the Elo odds when the two models' outcome odds are blended
KEEPING_LEAGUE_ROWS = 240  # the division's last club matches with xG on target that keeping is set against
XT_SCALE_MIN = 60  # matches with both xG and xT before xT's scale is trusted (`ADConfig.xt_weight`)
SHOT_SCALE_MIN = 60  # matches with shot counts before goals per shot is trusted (`ADConfig.shots_weight`)
SHOT_SCALE_FADE = 0.5 ** (1 / 60)  # what a match's shots and goals keep in that rate for each match after it


@dataclass(frozen=True)
class ADConfig:
    # Fitted walk-forward on 2016-2026 (PROJECT_STATUS.md, "attack/defence"):
    # the step is the one knob that matters; everything else is flat around
    # these values.
    k: float = 0.015             # rating step per goal of surprise
    home: float = 0.22           # home advantage in log goals (exp(0.22) = 1.25x)
    # When > 0, the AD home term scales with the Elo rating gap, matching
    # the Elo home advantage's gap-scaling.  effective_home = home * (1 + home_beta * gap).
    home_beta: float = 0.0       # 0.0 reproduces the constant
    base: float = 0.37           # log of the average goals per side (exp(0.37) = 1.45)
    cap: float = 4.0             # the largest surprise one match may carry, in goals
    season_regression: float = 0.88
    eliteserien_regression: float = 0.97   # Eliteserien's from EASED_FROM on (v10.1, `EloConfig.eliteserien_regression`)
    division_gap: float = 0.25   # OBOS clubs start this far below in both ratings
    newcomer: float = 0.15       # a club with no history starts this far below its division
    rho: float = -0.05           # Dixon-Coles low-score correction
    # Weight on the shot-based signal where there is one. 0.9 from elo-v14.0
    # (0.75 before): with the chances learnt mostly from xG, the goals a keeper
    # lets in stay out of the defence rating and `keeping` carries them.
    alpha: float = 0.9
    signal: str = "xg"           # "xg" or "xgot" (xG on target measured worse)
    k_shots: float | None = 0.05 # step for xG-backed matches: a cleaner signal earns a bigger move
    # Season-level finishing quality.  Regressed toward 0 at each offseason.
    # Fitted walk-forward: reg=0.70 gives -0.00039 log loss vs no finishing (t=-1.04).
    finishing_regression: float = 0.70
    # Gap-dependent blend sharpening.  When > 0, the Elo weight in the
    # outcome blend shrinks as the rating gap grows (more grid weight for
    # heavy favourites).  weight = clamp(OUTCOME_BLEND - gamma * |gap|, 0.05, 0.50).
    blend_gamma: float = 0.0      # 0.0 reproduces the constant
    # The fixed-step online update lags, so the ratings sit too close together
    # and the grid under-prices favourites (priced 0.60-0.70 at home, they win
    # 0.72). At prediction time each side's attack - defence + finishing is
    # stretched by `spread`. Chosen walk-forward (every season 2019-2026 picked
    # 1.10 from prior seasons, grid capped there): -0.0011 log loss out of sample
    # (t -3.0), Brier t -2.6, RPS t -2.3, negative in both halves. 1.0 is elo-v11.
    spread: float = 1.10
    # elo-v19.1: the scoreline grid's own stretch of how many goals a match
    # has. Each side's stretched term splits into the match's level
    # (home_side + away_side) / 2 and its tilt (home_side - away_side) / 2;
    # `spread` stretches both for the odds, which keep it, while the
    # scorelines stretch the level by `total_spread` instead
    # (`scoreline_rates`). At 1.10 the expected totals were too spread (a
    # Poisson slope of goals on expected total 0.51; quintiles 2.49 -> 2.84
    # scored, 3.85 -> 3.39). Walk-forward 2019+ (picks 0.6-0.8): total-goals
    # log loss -0.0096 (t -5.4, both halves), exact score -0.0105 (t -5.7);
    # 0.80 is the picks shrunk toward 1.10. Equal to `spread`: elo-v19.0.
    # See PROJECT_STATUS.md, "The total's own spread".
    total_spread: float = 0.80
    # The offseason pull aims at the division mean shifted by value_pull * v,
    # v = log(squad value / the division's geometric mean) from Transfermarkt's
    # page for the season before (set before the season starts, so no
    # hindsight); clubs without one (up from the third tier) keep the plain
    # mean. Walk-forward over 0.05-0.3: -0.00127 log loss out of sample
    # (t -2.84), Brier t -2.74, RPS t -2.62, both halves negative; nearly all of
    # it in OBOS-ligaen seasons without xG (Eliteserien +0.0004). The pick sits
    # at 0.3-0.4; 0.2 is the shrunk value. 0.0 is elo-v12. The same pull on the
    # Elo ratings added nothing on top (-0.0003, t -1.7, null on xG matches).
    value_pull: float = 0.2
    # A club's n-th match of a season steps by k * (1 + early_boost *
    # exp(-n / early_tau)), so its ratings catch up with a winter of transfers
    # sooner. Walk-forward over 0.2-1.0 x 3-5 matches: -0.0008 (t -1.5), Brier
    # and RPS negative, both halves; on top of value_pull -0.0004 (t -1.8).
    # Shipped at half the pick (1.0). 0.0 is elo-v12.
    early_boost: float = 0.5
    early_tau: float = 3.0
    # OBOS-ligaen's own offseason pull (elo-v14.0): its squads turn over more
    # between seasons and the squad value says more, so its ratings regress
    # further and lean harder on value; Eliteserien keeps season_regression
    # and value_pull. Swept per division on 2021-2026: OBOS-ligaen better in
    # every cell of 0.70-0.88 x 0.2-0.5, -0.00227 at (0.75, 0.3) (t -3.00; the
    # walk-forward wants 0.70 / 0.4); Eliteserien flat within +-0.0001.
    obos_season_regression: float = 0.75
    obos_value_pull: float = 0.3
    # A club relegated into OBOS-ligaen keeps this much of its distance from
    # the division's mean, its value shift (1 - this) * obos_value_pull * v
    # (elo-v15.0, with the Elo replay's `EloConfig.relegated_regression`).
    # obos_season_regression is elo-v14.0.
    relegated_regression: float = 0.5
    # The other side's keeper (elo-v14.0): log(xG on target faced / goals let
    # in) over a club's last `keeping_window` matches with xG on target
    # (fotmob: Eliteserien from 2020), against its division's last
    # KEEPING_LEAGUE_ROWS, times `keeping_weight`, once the window is half
    # full; it lowers the other side's expected goals. Eliteserien 2021-2026
    # -0.00256 log loss (t -2.86) with alpha 0.9; the flat window beats a
    # decayed or tapered one (it forgets a keeper who has left). 0 is elo-v13.
    keeping_window: int = 45
    keeping_weight: float = 0.75
    # elo-v19.0: a red card's man advantage taken out of what the ratings learn
    # from: the home side's observation x exp(-man_advantage * f), the away
    # side's x exp(man_advantage * f), f the home side's net man advantage
    # (`man_advantage`). The Elo ratings are left alone: shifting their
    # update made Elo's own odds worse. On 5,255 matches with card data
    # -0.00011 log loss (t -0.75), Brier t -0.89, RPS t -0.95; halves
    # +0.15 / -0.89, walk-forward ~0. Shipped on the owner's call; see
    # PROJECT_STATUS.md, "Red cards". 0 is elo-v18.0.
    man_advantage: float = 0.25
    # elo-v20.0: PitchAPI's expected threat (xT) in the xG the ratings learn
    # from, Eliteserien 2021 on: the shot signal is (1 - xt_weight) * xG +
    # xt_weight * xT, xT in xG units by the ratio of the two over the
    # matches before (from the XT_SCALE_MIN-th match with both). Eliteserien
    # 2021-2026, weights picked out of sample: -0.00293 log loss (t -1.36),
    # Brier t -1.66, RPS t -1.83; 2022 the one season worse. Shipped at 0.3
    # on the owner's call; see PROJECT_STATUS.md, "Team stats as separate
    # signals". 0 is elo-v19.1.
    xt_weight: float = 0.3
    # v10.0: shots in the xG the ratings learn from, OBOS-ligaen's matches with
    # xG (2023 on; Sofascore's xG there is a rougher number): the shot signal is
    # (1 - shots_weight) * xG + shots_weight * shots, NIFS's team totals in goals
    # by the division's goals per shot over the matches before (half-life 60
    # matches: NIFS counts more shots from 2026 on). OBOS-ligaen 2024-2026
    # -0.0035 log loss (t -2.0) at these constants, the weight chosen with those
    # seasons in view; refitted each winter on the seasons before -0.0041
    # (t -3.0). PROJECT_STATUS.md, "v10.0". 0 is v9.1.
    shots_weight: float = 0.5

    def offseason(self, league: str, season: int) -> tuple[float, float]:
        """(season regression, value pull) for one division's offseason pull."""
        if league == "obosligaen":
            return self.obos_season_regression, self.obos_value_pull
        return self.eliteserien_regression if season >= EASED_FROM else self.season_regression, self.value_pull


def man_advantage(reds: list[list[int]] | list[tuple[int, int]]) -> float:
    """The home side's net man advantage over a match, as a share of its 90
    minutes, from its red cards `[minute, side]` (side 0 the home side's):
    each away red adds the share of the match left after it, each home red
    takes it off. 0.0 without a red."""
    return sum((1.0 if side else -1.0) * (90 - min(90, minute)) / 90 for minute, side in reds)


def tau(home_goals: int, away_goals: int, lam: float, mu: float, rho: float) -> float:
    if home_goals == 0 and away_goals == 0:
        return 1.0 - lam * mu * rho
    if home_goals == 0 and away_goals == 1:
        return 1.0 + lam * rho
    if home_goals == 1 and away_goals == 0:
        return 1.0 + mu * rho
    if home_goals == 1 and away_goals == 1:
        return 1.0 - rho
    return 1.0


def score_grid(lam: float, mu: float, rho: float, cap: int = GOAL_CAP) -> list[list[float]]:
    """P(home scores i, away scores j) for i, j in 0..cap, renormalised."""
    p_home = [math.exp(-lam) * lam ** i / math.factorial(i) for i in range(cap + 1)]
    p_away = [math.exp(-mu) * mu ** j / math.factorial(j) for j in range(cap + 1)]
    grid = [[p_home[i] * p_away[j] * max(tau(i, j, lam, mu, rho), 0.0) for j in range(cap + 1)] for i in range(cap + 1)]
    total = sum(map(sum, grid))
    return [[value / total for value in row] for row in grid]


def scoreline_rates(lam: float, mu: float, config: ADConfig, elo_gap: float = 0.0) -> tuple[float, float]:
    """The rates behind the published scorelines, from the rates behind the
    odds (`AttackDefence.rates` at `elo_gap`): the match's level stretched
    by `total_spread` instead of `spread`, both sides by the same factor, so
    the split between them stays. The table stakes cancel in the level."""
    if config.total_spread == config.spread:
        return lam, mu
    home = config.home * (1.0 + config.home_beta * elo_gap)
    level = (math.log(lam) + math.log(mu)) / 2 - config.base - home / 2
    shift = math.exp((config.total_spread / config.spread - 1.0) * level)
    return lam * shift, mu * shift


def outcome_probabilities(grid: list[list[float]]) -> MatchProbabilities:
    home = sum(grid[i][j] for i in range(len(grid)) for j in range(i))
    draw = sum(grid[i][i] for i in range(len(grid)))
    return MatchProbabilities(home_win=home, draw=draw, away_win=1.0 - home - draw)


def gap_blend_weight(gap: float, gamma: float, base: float = OUTCOME_BLEND) -> float:
    """Blend weight (on Elo odds) that shrinks toward the grid as the gap grows.

    When gamma is 0.0 this returns the constant base weight.  When positive,
    heavy-favourite matches get more grid weight, which is where the model's
    under-confidence concentrates.
    """
    if gamma == 0.0:
        return base
    return max(0.05, min(0.50, base - gamma * abs(gap)))


def blend_outcomes(elo: MatchProbabilities, grid: list[list[float]], weight: float | None = None) -> MatchProbabilities:
    """The shipped outcome odds: a geometric blend of the Elo odds and the grid's own."""
    own = outcome_probabilities(grid)
    w = weight if weight is not None else OUTCOME_BLEND
    raw = [e ** w * g ** (1.0 - w) for e, g in zip((elo.home_win, elo.draw, elo.away_win), (own.home_win, own.draw, own.away_win))]
    total = sum(raw)
    return MatchProbabilities(*(value / total for value in raw))


def _outcome(home_goals: int, away_goals: int) -> str:
    return HOME_WIN if home_goals > away_goals else DRAW if home_goals == away_goals else AWAY_WIN


def conditional_scorelines(grid: list[list[float]], odds: MatchProbabilities) -> dict[tuple[int, int], float]:
    """P(scoreline) with who-wins taken from `odds` and how-many from the grid.

    Each outcome's cells are rescaled so they sum to that outcome's odds, so
    the scoreline distribution agrees with the rating-implied result odds
    exactly and the goals model only decides the margin and the total.
    """
    own = outcome_probabilities(grid)
    scale = {o: (odds.of(o) / own.of(o) if own.of(o) > 0 else 0.0) for o in (HOME_WIN, DRAW, AWAY_WIN)}
    return {
        (i, j): grid[i][j] * scale[_outcome(i, j)]
        for i in range(len(grid)) for j in range(len(grid))
    }


def top_scorelines(grid: list[list[float]], odds: MatchProbabilities, n: int = 5) -> list[tuple[tuple[int, int], float]]:
    return sorted(conditional_scorelines(grid, odds).items(), key=lambda cell: cell[1], reverse=True)[:n]


@dataclass
class AttackDefence:
    """The live model: feed it matches in kickoff order, ask it about fixtures."""

    config: ADConfig = field(default_factory=ADConfig)
    # (season, team_id) -> league slug, for the offseason pull toward the division mean.
    divisions: dict[tuple[int, str], str] = field(default_factory=dict)
    # match_id -> (home_xg, away_xg, home_xgot, away_xgot) where fotmob has shot data.
    shots: dict[str, tuple[float, ...]] = field(default_factory=dict)
    # season -> team_id -> Transfermarkt squad value (EUR), for `value_pull`.
    values: dict[int, dict[str, float]] = field(default_factory=dict)
    # match_id -> the home side's man advantage (`man_advantage`), matches with a red card.
    reds: dict[str, float] = field(default_factory=dict)
    # match_id -> (home_xt, away_xt), PitchAPI's expected threat (`xt_weight`).
    threat: dict[str, tuple[float, float]] = field(default_factory=dict)
    # Model xG and xT summed over the matches with both so far, and their count: xT's scale.
    _threat_sums: list = field(default_factory=lambda: [0.0, 0.0, 0])
    # match_id -> (home shots, away shots), OBOS-ligaen (`shots_weight`).
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)
    # Shots and goals over the matches with counts so far, fading, and their number: goals per shot.
    _count_sums: list = field(default_factory=lambda: [0.0, 0.0, 0])
    attack: dict[str, float] = field(default_factory=dict)
    defence: dict[str, float] = field(default_factory=dict)
    # Season-level finishing: log(total goals / total xG) per team, carried across seasons.
    finishing: dict[str, float] = field(default_factory=dict)
    # Per-season accumulators for computing finishing at the season boundary.
    _season_goals: dict[str, float] = field(default_factory=dict)
    _season_xg: dict[str, float] = field(default_factory=dict)
    season: int | None = None
    # Matches each club has played this season, for `early_boost`.
    _played: dict[str, int] = field(default_factory=dict)
    # Keeping: each club's last `keeping_window` (goals let in, xG on target
    # faced), each division's last KEEPING_LEAGUE_ROWS, and the division a
    # club last played a match with xG in (its reference).
    _keeping: dict[str, deque] = field(default_factory=dict)
    _keeping_league: dict[str, deque] = field(default_factory=dict)
    _keeping_division: dict[str, str] = field(default_factory=dict)
    # The clubs' matches in UEFA's competitions, oldest first (v10.0), and how many have been counted.
    europe: list[EuropeanEvent] = field(default_factory=list)
    _abroad: int = 0

    @classmethod
    def from_slices(cls, slices: list[SeasonSlice], config: ADConfig | None = None, shots=None,
                    values=None, reds=None, threat=None, counts=None, europe=None) -> "AttackDefence":
        divisions = {(s.season, t): s.league for s in slices for m in s.matches for t in team_ids(m)}
        return cls(config=config or ADConfig(), divisions=divisions, shots=dict(shots or {}),
                   values=dict(values or {}), reds=dict(reds or {}), threat=dict(threat or {}), counts=dict(counts or {}),
                   europe=sorted(europe or (), key=lambda event: event.day))

    def replay(self, matches: list[Match]) -> "AttackDefence":
        """Apply every played match in kickoff order; returns self."""
        for match in sorted((m for m in matches if m.played), key=Match.sort_key):
            self.observe(match)
        return self

    def copy(self) -> "AttackDefence":
        """An independent state to replay a different continuation from."""
        return AttackDefence(
            config=self.config, divisions=self.divisions, shots=self.shots, values=self.values, reds=self.reds,
            threat=self.threat, _threat_sums=list(self._threat_sums),
            counts=self.counts, _count_sums=list(self._count_sums),
            attack=dict(self.attack), defence=dict(self.defence), finishing=dict(self.finishing),
            _season_goals=dict(self._season_goals), _season_xg=dict(self._season_xg),
            season=self.season, _played=dict(self._played),
            _keeping={t: deque(rows, maxlen=rows.maxlen) for t, rows in self._keeping.items()},
            _keeping_league={lg: deque(rows, maxlen=rows.maxlen) for lg, rows in self._keeping_league.items()},
            _keeping_division=dict(self._keeping_division),
            europe=self.europe, _abroad=self._abroad,
        )

    def rates_against_average(self, team_id: str, league: str, season: int) -> tuple[float, float]:
        """Goals for and against per match a club would expect against an average
        side of `league`, at a neutral ground -- the readable form of its ratings."""
        # Before the season's first match the ratings are last season's until
        # the offseason pull has run (rates() would run it too).
        self.start_season(season)
        cfg = self.config
        peers = [t for (year, t), lg in self.divisions.items() if year == season and lg == league and t in self.attack]
        mean_attack = sum(self.attack[t] for t in peers) / len(peers) if peers else 0.0
        mean_defence = sum(self.defence[t] for t in peers) / len(peers) if peers else 0.0
        # The average side finishes as the division's average does (the offseason
        # pull regresses finishing toward that mean, which is not 0), so what a
        # club concedes to it carries the same term what it scores does.
        mean_finishing = sum(self.finishing.get(t, 0.0) for t in peers) / len(peers) if peers else 0.0
        mean_keeping = sum(self.keeping(t) for t in peers) / len(peers) if peers else 0.0
        scored = math.exp(cfg.base + cfg.spread * (self.attack.get(team_id, mean_attack) - mean_defence
                                                   + self.finishing.get(team_id, 0.0) - mean_keeping))
        conceded = math.exp(cfg.base + cfg.spread * (mean_attack + mean_finishing - self.defence.get(team_id, mean_defence)
                                                     - self.keeping(team_id)))
        return scored, conceded

    # -- seasons ---------------------------------------------------------
    def _start_season(self, season: int) -> None:
        cfg = self.config
        active: dict[str, list[str]] = {}
        for (year, team), league in self.divisions.items():
            if year == season:
                active.setdefault(league, []).append(team)
        prev_season = self.season
        first = prev_season is None
        before = bisect.bisect_left(self.europe, f"{season}-01-01", key=lambda event: event.day)
        if first:
            self._abroad = before                    # nothing before the first season is rated
        self._count_abroad(before)
        self.season = season
        self._played = {}

        # Compute season-level finishing from the previous season's accumulators.
        # Skip when finishing_regression >= 1.0 (disabled — the elo-v8 baseline).
        if prev_season is not None and self._season_xg and cfg.finishing_regression < 1.0:
            for team in list(self._season_goals):
                total_goals = self._season_goals[team]
                total_xg = self._season_xg[team]
                if total_xg > 0 and total_goals > 0:
                    self.finishing[team] = math.log(total_goals / total_xg)
            self._season_goals.clear()
            self._season_xg.clear()

        for league, teams in active.items():
            known = [t for t in teams if t in self.attack]
            regression, pull = cfg.offseason(league, season)
            # Clubs coming down from Eliteserien keep less (elo-v15.0).
            down = {t for t in known if self.divisions.get((prev_season, t)) == "eliteserien"} \
                if league == "obosligaen" and not first else set()
            # Those that were in Europe are left alone, the division's mean held (v10.1).
            alone = spared(self.europe, league, season).intersection(known)
            if known and not first and regression < 1.0:
                for ratings in (self.attack, self.defence):
                    mean = sum(ratings[t] for t in known) / len(known)
                    for t in known:
                        keep = 1.0 if t in alone else cfg.relegated_regression if t in down else regression
                        ratings[t] = mean + keep * (ratings[t] - mean)
                    if alone:
                        lift = mean - sum(ratings[t] for t in known) / len(known)
                        for t in known:
                            ratings[t] += lift
                # Finishing regresses toward the division's mean finishing, so
                # a league-wide year over or under xG carries over. Toward 0
                # (or centred on the division) was measured worse: +0.00005 /
                # +0.00020 log loss, OBOS-ligaen 2021+ +0.00076 (t +2.13);
                # PROJECT_STATUS.md, "IMPROVEMENTS2.md, phases 1 and 2".
                fin_known = [t for t in teams if t in self.finishing]
                if fin_known:
                    mean_f = sum(self.finishing[t] for t in fin_known) / len(fin_known)
                    for t in fin_known:
                        self.finishing[t] = mean_f + cfg.finishing_regression * (self.finishing[t] - mean_f)
            # Newcomers: below their division; in the first season the division
            # itself is placed, since nothing has been learned yet.
            level = -cfg.division_gap if league == "obosligaen" else 0.0
            for t in teams:
                if t not in self.attack:
                    if known:
                        self.attack[t] = sum(self.attack[x] for x in known) / len(known) - cfg.newcomer
                        self.defence[t] = sum(self.defence[x] for x in known) / len(known) - cfg.newcomer
                    else:
                        self.attack[t] = level
                        self.defence[t] = level
                    self.finishing.setdefault(t, 0.0)
            if known and not first and pull:
                self._pull_toward_value(season, teams, regression, pull, down, alone)

    def _pull_toward_value(self, season: int, teams: list[str], regression: float, pull: float,
                           down: set[str] = frozenset(), alone: set[str] = frozenset()) -> None:
        """Move the pull's target by `pull` * relative squad value (the
        division's value_pull). Each club with last season's value is shifted
        by (1 - regression) * pull * v after the pull toward the mean, which is
        the same as pulling it toward mean + pull * v in the first place; a
        club in `down` (relegated) by (1 - relegated_regression) * pull * v, and one
        in `alone` (`spared`) not at all, the others' shifts centred on 0 again."""
        page = self.values.get(season - 1, {})
        logs = {t: math.log(page[t]) for t in teams if page.get(t) and t in self.attack}
        if not logs:
            return
        mean = sum(logs.values()) / len(logs)
        shifts = {t: 0.0 if t in alone else (1.0 - (self.config.relegated_regression if t in down else regression)) * pull * (value - mean)
                  for t, value in logs.items()}
        centre = sum(shifts.values()) / len(shifts) if alone else 0.0
        for t, shift in shifts.items():
            self.attack[t] += shift - centre
            self.defence[t] += shift - centre

    def start_season(self, season: int) -> None:
        """Apply the offseason pull and place newcomers, once, for `season`."""
        if season != self.season:
            self._start_season(season)

    def through(self, day: str) -> "AttackDefence":
        """Count the matches in Europe to the end of that day (`observe` counts those before each league match)."""
        self.start_season(int(day[:4]))
        self._count_abroad(bisect.bisect_right(self.europe, day, key=lambda event: event.day))
        return self

    def _count_abroad(self, upto: int) -> None:
        for event in self.europe[self._abroad:upto]:
            if event.team_id in self.attack:
                attack, defence = self.abroad_step(event)
                self.attack[event.team_id] += attack
                self.defence[event.team_id] += defence
        self._abroad = max(self._abroad, upto)

    def abroad_step(self, event: EuropeanEvent) -> tuple[float, float]:
        """What one match in Europe adds to the club's attack and defence: `share_of` a league match's step for
        the goals and chances beyond those expected against that opponent. No early-season boost."""
        cfg, share = self.config, share_of(event)
        seen, step = event.goals, cfg.k
        if event.xg and cfg.alpha:
            seen = tuple((1 - cfg.alpha) * goals + cfg.alpha * xg for goals, xg in zip(event.goals, event.xg))
            step = cfg.k_shots or cfg.k
        scored, conceded = (max(-cfg.cap, min(cfg.cap, a - b)) for a, b in zip(seen, event.expected))
        return share * step * scored, -share * step * conceded

    def _ensure(self, on: str, *teams: str) -> None:
        self.start_season(int(on[:4]))
        for t in teams:
            self.attack.setdefault(t, 0.0)
            self.defence.setdefault(t, 0.0)
            self.finishing.setdefault(t, 0.0)

    # -- prediction ------------------------------------------------------
    def keeping(self, team_id: str) -> float:
        """The club's keeping on the log-goals scale (positive: lets in fewer
        than the xG on target it faces, against its division); 0 until its
        window is half full or without xG on target."""
        cfg = self.config
        rows = self._keeping.get(team_id)
        reference = self._keeping_league.get(self._keeping_division.get(team_id, ""))
        if not cfg.keeping_weight or not rows or len(rows) < cfg.keeping_window // 2 or not reference:
            return 0.0
        let_in, faced = sum(r[0] for r in rows), sum(r[1] for r in rows)
        league_let_in, league_faced = sum(r[0] for r in reference), sum(r[1] for r in reference)
        if min(let_in, faced, league_let_in, league_faced) <= 0:
            return 0.0
        return cfg.keeping_weight * (math.log(faced / let_in) - math.log(league_faced / league_let_in))

    def rates(self, home_id: str, away_id: str, on: str, elo_gap: float = 0.0,
              stakes: float = 0.0) -> tuple[float, float]:
        """`stakes`: log goals added to the home side's rate and taken off the
        away side's, the table-stakes term (`model.stakes`, elo-v16.0)."""
        return self.rates_at(home_id, away_id, on, [(elo_gap, stakes)])[0]

    def rates_at(self, home_id: str, away_id: str, on: str,
                 at: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """`rates` at each (elo_gap, stakes) of `at`, each side's ratings read
        once: the run-in prices a fixture at every pressure gap."""
        self._ensure(on, home_id, away_id)
        cfg = self.config
        home_side = self.attack[home_id] - self.defence[away_id] + self.finishing.get(home_id, 0.0) - self.keeping(away_id)
        away_side = self.attack[away_id] - self.defence[home_id] + self.finishing.get(away_id, 0.0) - self.keeping(home_id)
        out = []
        for elo_gap, stakes in at:
            effective_home = cfg.home * (1.0 + cfg.home_beta * elo_gap)
            lam = math.exp(cfg.base + effective_home + cfg.spread * home_side)
            mu = math.exp(cfg.base + cfg.spread * away_side)
            if stakes:
                lam, mu = lam * math.exp(stakes), mu * math.exp(-stakes)
            out.append((lam, mu))
        return out

    def _learning_rates(self, home_id: str, away_id: str, on: str) -> tuple[float, float]:
        """The rates the online update measures surprise against: unstretched,
        so `spread` changes predictions and never what the ratings learn."""
        self._ensure(on, home_id, away_id)
        cfg = self.config
        lam = math.exp(cfg.base + cfg.home + self.attack[home_id] - self.defence[away_id]
                        + self.finishing.get(home_id, 0.0) - self.keeping(away_id))
        mu = math.exp(cfg.base + self.attack[away_id] - self.defence[home_id]
                       + self.finishing.get(away_id, 0.0) - self.keeping(home_id))
        return lam, mu

    def grid(self, home_id: str, away_id: str, on: str, elo_gap: float = 0.0,
             stakes: float = 0.0) -> list[list[float]]:
        lam, mu = self.rates(home_id, away_id, on, elo_gap=elo_gap, stakes=stakes)
        return score_grid(lam, mu, self.config.rho)

    def predict(self, home_id: str, away_id: str, on: str, elo_gap: float = 0.0,
                stakes: float = 0.0) -> MatchProbabilities:
        return outcome_probabilities(self.grid(home_id, away_id, on, elo_gap=elo_gap, stakes=stakes))

    # -- learning --------------------------------------------------------
    def observed(self, match: Match) -> tuple[float, float, float]:
        """(home, away, step): goals blended with the shot-based signal where
        there is one, and the step that observation earns; a red card's man
        advantage taken out (`ADConfig.man_advantage`)."""
        home, away, k = self._observed(match)
        f = self.reds.get(match.match_id, 0.0)
        if f and self.config.man_advantage:
            shift = math.exp(self.config.man_advantage * f)
            home, away = home / shift, away * shift
        return home, away, k

    def _observed(self, match: Match) -> tuple[float, float, float]:
        goals = (float(match.home_goals), float(match.away_goals))
        shots = self.shots.get(match.match_id)
        cfg = self.config
        if not shots or cfg.alpha == 0.0:
            return goals[0], goals[1], cfg.k
        signal = self.shot_signal(match)
        a = cfg.alpha
        return (1 - a) * goals[0] + a * signal[0], (1 - a) * goals[1] + a * signal[1], cfg.k_shots or cfg.k

    def shot_signal(self, match: Match) -> tuple[float, float] | None:
        """The shot-based signal the ratings learn from (before the goals are
        blended in): model xG, or xG on target with `signal` "xgot", with xT as
        `xt_weight` of it once xT's scale is known and shots as `shots_weight`
        of it once a shot's worth is. None without shot data."""
        shots = self.shots.get(match.match_id)
        if not shots:
            return None
        cfg = self.config
        signal = shots[2:4] if cfg.signal == "xgot" and len(shots) >= 4 else model_xg(shots)
        xt = self.threat.get(match.match_id)
        sum_xg, sum_xt, n = self._threat_sums
        if cfg.xt_weight and xt and n >= XT_SCALE_MIN and sum_xt > 0:
            w, scale = cfg.xt_weight, sum_xg / sum_xt
            signal = ((1 - w) * signal[0] + w * scale * xt[0], (1 - w) * signal[1] + w * scale * xt[1])
        count = self.counts.get(match.match_id)
        total, goals, n = self._count_sums
        if cfg.shots_weight and count and n >= SHOT_SCALE_MIN:
            w, scale = cfg.shots_weight, goals / total
            signal = ((1 - w) * signal[0] + w * scale * count[0], (1 - w) * signal[1] + w * scale * count[1])
        return signal

    def _early(self, team_id: str) -> float:
        cfg = self.config
        if not cfg.early_boost:
            return 1.0
        return 1.0 + cfg.early_boost * math.exp(-self._played.get(team_id, 0) / cfg.early_tau)

    def observe(self, match: Match) -> None:
        match = on_pitch(match)  # an awarded result's on-pitch score; a walkover is skipped
        if match is None:
            return
        home, away = team_ids(match)
        self.start_season(int(match.date[:4]))
        self._count_abroad(bisect.bisect_left(self.europe, match.date, key=lambda event: event.day))
        lam, mu = self._learning_rates(home, away, match.date)
        obs_home, obs_away, k = self.observed(match)
        cfg = self.config
        home_surprise = max(-cfg.cap, min(cfg.cap, obs_home - lam))
        away_surprise = max(-cfg.cap, min(cfg.cap, obs_away - mu))
        # Each club's own two ratings take its own step (see `early_boost`).
        k_home, k_away = k * self._early(home), k * self._early(away)
        self.attack[home] += k_home * home_surprise
        self.defence[away] -= k_away * home_surprise
        self.attack[away] += k_away * away_surprise
        self.defence[home] -= k_home * away_surprise
        self._played[home] = self._played.get(home, 0) + 1
        self._played[away] = self._played.get(away, 0) + 1
        self._count_threat(match)
        self._count_shots(match)
        # Accumulate season-level goals and xG for finishing calculation.
        if cfg.finishing_regression < 1.0:
            shots = self.shots.get(match.match_id)
            if shots and match.home_goals is not None and match.away_goals is not None:
                home_xg, away_xg = shots[0], shots[1]
                self._season_goals[home] = self._season_goals.get(home, 0.0) + match.home_goals
                self._season_xg[home] = self._season_xg.get(home, 0.0) + home_xg
                self._season_goals[away] = self._season_goals.get(away, 0.0) + match.away_goals
                self._season_xg[away] = self._season_xg.get(away, 0.0) + away_xg
        self._record_keeping(match)

    def _count_threat(self, match: Match) -> None:
        """Add a match with both xG and xT to xT's scale (after it is observed)."""
        xt, shots = self.threat.get(match.match_id), self.shots.get(match.match_id)
        if xt and shots:
            xg = model_xg(shots)
            self._threat_sums[0] += xg[0] + xg[1]
            self._threat_sums[1] += xt[0] + xt[1]
            self._threat_sums[2] += 1

    def _count_shots(self, match: Match) -> None:
        """Add a match with shot counts to goals per shot (after it is observed)."""
        count = self.counts.get(match.match_id)
        if count:
            total, goals, n = self._count_sums
            self._count_sums[:] = [total * SHOT_SCALE_FADE + count[0] + count[1],
                                   goals * SHOT_SCALE_FADE + match.home_goals + match.away_goals, n + 1]

    def _record_keeping(self, match: Match) -> None:
        """After a match with xG: each side's division, and where there is xG
        on target, the goals it let in against what it faced."""
        shots = self.shots.get(match.match_id)
        if not shots:
            return
        home, away = team_ids(match)
        league = self.divisions.get((int(match.date[:4]), home), "")
        for team, let_in, faced in ((home, match.away_goals, shots[3] if len(shots) >= 4 else None),
                                    (away, match.home_goals, shots[2] if len(shots) >= 4 else None)):
            self._keeping_division[team] = league
            if faced is None:
                continue
            self._keeping.setdefault(team, deque(maxlen=self.config.keeping_window)).append((let_in, faced))
            self._keeping_league.setdefault(league, deque(maxlen=KEEPING_LEAGUE_ROWS)).append((let_in, faced))
