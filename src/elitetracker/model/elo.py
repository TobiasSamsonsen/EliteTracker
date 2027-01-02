"""The ELO rating system: expectation, outcome, and rating updates.

Kept deliberately plain. The three steps are separate functions so each can be
tested on its own and so a later model can reuse the pieces it still agrees
with. Any change to how ratings are produced must bump MODEL_VERSION.

Defaults are fitted by walk-forward backtest over every season held (see
`model.backtest`), not by eyeballing one season:

* HOME_ADVANTAGE 60. The marginal 2026 home edge of 0.61 implies ~75, but a
  full-season sweep prefers 60: against the 0.61-implied value it is worth
  ~0.001 log loss on both the 2016+ and 2019+ windows (K is flat across 18-24,
  so K stays at 20). The full-season prediction is the more honest target.
* SEASON_REGRESSION 0.88. At each close season every rating is pulled 12% toward
  its own division's mean, so a club does not carry one freak year into the next
  and the Eliteserien/OBOS gap is preserved. Eliteserien 3% from 2021 on, its clubs
  that were in Europe not at all (v10.1, `eliteserien_regression`). Re-fit by walk-forward backtest on
  the per-division scheme (the 0.95 figure was fit on the old combined-pool
  pull).
* The draw model was originally set from 255 matches of a single part-season,
  which made it far too narrow. Refitting over 5,543 replayed matches moved it
  to 0.26/375 and cut the calibration error by more than half. That is the
  whole of elo-v3.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

# Versions are elo-vMAJOR.MINOR, bumped once per release (a change set that is
# deployed), never per working step; rejected or unreleased work takes no
# number. A release takes the largest bump any of its changes needs:
#
#   MAJOR (elo-v14.0)  the ratings or the match odds change: a new model term,
#                      a refit constant, new data the model reads.
#   MINOR (elo-v13.1)  ratings and match odds are unchanged, but the season
#                      simulation's published chances move: a simulation rule
#                      (tiebreak, play-offs, strength shock), the run count, the
#                      random stream.
#   none               nothing the model publishes changes: new fields derived
#                      from unchanged numbers, presentation, documentation, data
#                      parsed but not read.
#
# The rules were written down in October 2026; the numbers before them are kept
# as published (they are in archived reports and careers.json). Where the
# history departs from the rules -- elo-v4 never shipped, elo-v11.1 refit K and
# was numbered as a minor, three early run-count changes were never bumped --
# see PROJECT_STATUS.md, "Model versions".
#
# elo-v1: seeded from the final tables, Elo replay, match odds, season Monte
# Carlo.
#
# elo-v2: ratings are no longer seeded from the previous season's table each
# year. They are seeded once, from the 2014 final tables, and every played
# match from 2015 onward is replayed in order, so a club carries its rating
# across seasons and across divisions.
#
# elo-v3: the draw model is refitted. Ratings are byte-identical to elo-v2 --
# only the mapping from a rating gap to win/draw/loss probabilities changes.
#
# elo-v4: player availability (injuries/suspensions/transfers) -- investigated
# by full backtest and rejected; see PROJECT_STATUS.md. Never shipped.
#
# elo-v5: home advantage refit 75 -> 60 and cross-season regression (5% toward
# the pool mean each close season) added. Both fitted by walk-forward backtest;
# ratings and therefore every probability change.
#
# elo-v6: offseason regression is now applied per division (each team pulled
# toward its own division's mean, not the combined pool mean), which stops the
# inter-division gap being compressed every close season; the seed ladder
# (spread + division offset) and the regression factor were jointly re-fit by
# walk-forward backtest on the per-division scheme. Ratings and therefore every
# probability change.
#
# elo-v7: an online attack/defence goals model (model/attack_defence.py) joins
# the Elo replay. It updates on xG where fotmob has it (Eliteserien from 2020),
# with a faster step for those matches. Outcome odds are a 50/50 geometric blend
# of the Elo odds and the goals model's own; scorelines come from its Poisson
# grid conditioned on those odds, replacing the gap-binned empirical table.
# Ratings and careers (the displayed ladder) are unchanged; odds, scorelines and
# the finishing-position matrix are not.
#
# elo-v8: xG-informed Elo ratings. The rating update's "actual" score blends
# the binary match result with an xG-implied expected score (the Poisson
# expectation under the two sides' expected goals). alpha=0.45 means 45% weight
# on the xG signal, 55% on the result; a lucky win moves ratings less than a
# deserved one. Fitted walk-forward on 2021-2026 (Eliteserien, where fotmob has
# xG): alpha=0.45, K=20 beats plain Elo by -0.00235 log loss (t=-2.58). Stacked
# on elo-v7's attack/defence blend the combined model reaches -0.00580 vs plain
# Elo (t=-3.38). The ratings themselves now carry the xG signal; the attack/
# defences layer still adds its own on top for odds and scorelines.
#
# elo-v9: season-level finishing quality in the attack/defence model. Each
# team's log(total goals / total xG) over a full season is stored and carried
# into the next season with regression (0.70 toward the mean).  Match-level
# goals/xG was too noisy to be useful (every config made things worse); the
# season-level signal is clean and persistent (r=0.533 odd/even).  Improves
# predictions modestly: -0.00039 log loss vs no finishing (t=-1.04) and
# -0.00243 vs Elo-only (t=-1.82).  The effect is strongest in the first
# season with xG data (2021: d=-0.00320, t=-1.70); after that the attack/
# defence model captures the signal through the blended observation.
#
# elo-v10: era-switched Elo.  Warmup years (all seasons before 2022) use the
# legacy config (K=20, xg_alpha=0.45); from 2022 a faster, more xG-responsive
# config (K=35, xg_alpha=0.50) takes over.  (This was written as an
# Eliteserien-only switch, but the code has always switched both divisions
# together, and elo-v11 measured that as the better of the two.)
# Fitted walk-forward on Eliteserien 2022+: era-switch K=35 a=0.50 beats
# shipped K=20 a=0.45 by -0.00400 log loss (train t=-2.62); holdout
# 2025-2026 delta=-0.00551 (t=-1.66, directionally right but not yet
# significant at |t|>=2).  Regression, draw model, home advantage unchanged.
# elo-v11: expected goals for OBOS-ligaen.  fotmob has no shotmap for the
# second division, so every OBOS match was rated on goals alone; Sofascore has
# xG for it from 2023, and 876 matches of it are now in data/xg.json.  Both
# xG-driven parts of the model switch on for those matches: the attack/defence
# observation (0.75 xG + 0.25 goals, the faster step) and the xG-informed Elo
# update.  Worth -0.01325 log loss on OBOS matches from 2023 (t=-3.41,
# negative in all four seasons) and -0.00247 across both divisions 2016+
# (t=-3.53) -- five times the gain xG bought on Eliteserien.
#
# Shipped with it: the served ratings are now the model's own.  The report
# built its current season with a second replay loop that passed neither xG nor
# the era config, so the live table sat a mean 12 Elo (max 38) away from the
# rating the backtest measured; `model/ratings.py` now delegates to
# `career.replay`.  The era switch moved from a per-season test over the
# league list to `era_config(league, season)`, applied per match -- the
# per-division form it was documented as (OBOS on the slow K) was measured with
# the new corpus and is worse.
#
# Everything else in the refit was swept against the doubled corpus and did not
# move: K and alpha in both divisions, the era boundary, the draw model (also
# per division), home advantage (both models'), the blend weight, the
# attack/defence steps, the seed ladder, the newcomer floor and the finishing
# regression.  See PROJECT_STATUS.md.
# elo-v11.1: re-sweep with xG data loaded in the backtest (the previous sweep
# never passed xG to walk_forward, so the xG-informed Elo update was never
# tested).  K=30 and xg_alpha=0.30 beat the shipped 35/0.50 by -0.00073 log
# loss on the xG window (Elite 2020+, OBOS 2023+; t=-0.98, not yet significant
# at |t|>=2 but consistent across divisions).  Also fixed backtest_cli.py to
# load shot_table() so future sweeps test the actual shipped model.
# elo-v12.0: three changes, judged on log loss, Brier and the ranked probability
# score, each chosen walk-forward (from prior seasons only) and shipped at a
# value shrunk toward no change:
#   * an xG margin-of-victory term in the rating update (`xg_margin` 0.05),
#   * the goals model's attack-defence stretched by `ADConfig.spread` 1.10 at
#     prediction time, correcting its under-priced favourites,
#   * a per-run strength shock in the season Monte Carlo
#     (`simulation.season.STRENGTH_SD` 0.15), so finishing odds carry the
#     uncertainty of the ratings.
# See PROJECT_STATUS.md, "elo-v12.0".
#
# elo-v12.1: clubs level on points, goal difference and goals scored are
# separated head-to-head (`model.table`), as the league does. Ratings and match
# odds are unchanged; the simulation's last tiebreak follows the live table.
#
# elo-v12.2: the season Monte Carlo runs on NumPy arrays (`simulation.season`).
# Same model and the same draws per run, from a different random stream, so
# every finishing chance moves by Monte Carlo noise only (measured at 200,000
# runs against the pure-Python loop: worst cell 0.34 pp, median 0.01 pp).
#
# elo-v13.0: the IMPROVEMENTS.md sweep (October 2026), each change chosen
# walk-forward and shipped shrunk toward no change; see PROJECT_STATUS.md,
# "elo-v13.0".
#   * the xG margin is signed by the xG ratio, not by who won: the old term
#     paid a lucky 1-0 winner more the worse it was outplayed. It is smoothed
#     (`xg_margin_smoothing`) and now applies to every xG match, draws and
#     0.0 xG included (`xg_margin` 0.10),
#   * `xg_implied_score` sums the Poisson grid to 12 goals by a recurrence and
#     normalises it, instead of a double loop that stopped at 9 goals and lost
#     up to 3 points of the score at 4-5 xG,
#   * the goals model's offseason pull aims at a target shifted by squad
#     market value from the season before (`ADConfig.value_pull`), and a
#     club's first matches of a season take a bigger step (`early_boost`),
#   * the season Monte Carlo's strength shock is re-fit, 0.15 -> 0.20
#     (`simulation.season.STRENGTH_SD`),
#   * an Eliteserien home side whose visitor plays on the other surface gets 10
#     rating points on the prediction (`normalize.surfaces`): -0.00031 log loss
#     on Eliteserien (t -2.98), both halves; the ratings never see it,
#   * the play-offs are simulated in every run (`simulation.playoffs`):
#     OBOS-ligaen's 3rd-6th for a two-legged final against Eliteserien's 14th,
#     OBOS-ligaen's 14th against a second-tier side, so the promotion and
#     relegation chances count them.
# (Worked on as "elo-v13.0" and "elo-v13.1" before the version rules above; one
# release, so one number.)
#
# elo-v14.0: keeping, and every setting re-swept on 2021-2026 (October 2026);
# see PROJECT_STATUS.md, "Keeping and finishing from xG on target".
#   * the goals model has a fourth part, the keeper: log(xG on target faced /
#     goals let in) over a club's last 45 matches, against its division,
#     x 0.75, lowering the other side's expected goals
#     (`ADConfig.keeping_window`, `keeping_weight`), with the chances learnt
#     90 % from xG (`alpha`, 0.75 before) so the defence rating leaves the
#     keeper to it: Eliteserien 2021+ -0.00256 log loss (t -2.86),
#   * the goals model's offseason pull per division: OBOS-ligaen's ratings
#     regress further and lean harder on squad value (0.75 / 0.3; Eliteserien
#     keeps 0.88 / 0.2),
#   * the surface edge 10 -> 20 rating points.
#   Together: all matches 2021-2026 -0.00262 log loss (t -3.74), 2016-2026
#   -0.00190 (t -4.05), both divisions, Brier and RPS alike.
#
# elo-v15.0: clubs relegated into OBOS-ligaen placed by their squad value
# (October 2026); see PROJECT_STATUS.md, "Clubs changing division placed by
# their own squad value".
#   * at the offseason a club coming down keeps half its distance from
#     OBOS-ligaen's mean (0.88 / 0.75 before) in Elo and the goals model, and
#     its target moves by its log squad value against the division's: 75 Elo
#     points per log value (`EloConfig.relegated_regression`,
#     `relegated_value_pull`; the Elo replay reads squad values for the first
#     time), the goals model's own value_pull (`ADConfig.relegated_regression`).
#
# elo-v16.0: the IMPROVEMENTS2.md pass (October 2026); see PROJECT_STATUS.md,
# "IMPROVEMENTS2.md, phases 1 and 2".
#   * the xG margin is no longer clamped: the observed score plus the margin
#     went past 1 (or below 0) in a fifth of the xG matches, so a dominant win
#     earned almost none of it. Elo's own odds -0.00067 out of sample (t -2.95),
#   * the margin 0.10 -> 0.12 (the walk-forward picks 0.15),
#   * late-season table stakes on the prediction, in both models
#     (`model.stakes`): from 24 matches played, a side near a line of the
#     table is priced up, one with nothing to play for down; the ratings never
#     see it. The season simulation reads it from each run's own table.
#   Together, both divisions 2016+: -0.00056 log loss (t -2.44), out of
#   sample -0.00072 (t -2.79); the gap to the closing line +0.00903 -> +0.00835.
#
# elo-v16.1 (minor): the prediction's expected points are the median of the
# simulated seasons' final points, not the mean (the mean breaks ties in the
# order). Ratings and match odds are unchanged; see PROJECT_STATUS.md, "xPts and
# the expected place as medians".
#
# elo-v17.0 (major): the published fixtures' table stakes are priced for a
# side's next match only (the table as it stands is that match's table); the
# later run-in fixtures keep the plain odds until they come up, where they had
# today's point gaps with October's matches left. The season simulation's
# tiebreak between clubs level on points, goal difference and goals scored now
# favours the club higher in today's table (it favoured the lower one). Batch 3
# (also in this release): the one play-off tie both divisions play is the same draw
# in both reports, and a finished season's play-offs are taken as they went; the
# average club's displayed rates carry the division's mean finishing and keeping;
# `era_config` keeps settings changed on its base. See PROJECT_STATUS.md, "Model
# and simulation audit, batch 2" and "Engine, play-offs and payload audit, batch 3".
# elo-v19.0: penalty xG counts 1.5 times in the xG the model learns from
# (`PENALTY_XG_WEIGHT`, `model_xg`; npxG filled into xg.json for Eliteserien
# 2020-2026). See PROJECT_STATUS.md, "Penalty xG at 1.5".
#
# elo-v19.1: the published scorelines take their own grid, the match's level
# (how many goals) stretched by `ADConfig.total_spread` 0.80 instead of
# `spread` 1.10 (`attack_defence.scoreline_rates`): the expected totals were
# too spread. Ratings and match odds unchanged; the season simulation draws
# its scorelines from that grid, so goal difference and its tiebreak move.
#
# v9.0: the starting XIs on the odds. Once both sides' lineups are confirmed (PitchAPI, about an hour
# before kick-off), missing regulars and the rating gap to their stand-ins move the prediction through the
# stakes term (`model.lineup`, `pipeline.fixture_lineups`; the backtest `pipeline.lineup_table`). Ratings
# untouched. See PROJECT_STATUS.md, "v9.0: the starting XIs on the odds".
#
# v10.0: new data in three places. In OBOS-ligaen half of the xG the goals model learns from is shots
# (`ADConfig.shots_weight`); the clubs' share of the play lately, touches in the box in Eliteserien and shots
# in OBOS-ligaen, moves the odds (`model.box_share`); and a club's matches in Europe move its ratings, half as much as a league match,
# against opponents rated by one rating of every club in Europe (`model.europe_rating`). See
# PROJECT_STATUS.md, "v10.0". Part two, later the same day: touches in the box stand for half of a match's xG in
# that rating, where they are counted (`europe_rating.seen_play`), and the odds of UEFA's matches rest on it
# ("v10.0, part two").
#
# v10.1: a match in Europe counts 0.75 of a league match in the ratings (0.5 before); from the winter after
# Eliteserien's first season with xG its clubs are pulled 3 % toward the mean (12 % before), those that were in
# Europe not at all (`eliteserien_regression`, `career.spared`, `ADConfig.eliteserien_regression`). PROJECT_STATUS.md, "v10.1".
MODEL_VERSION = "v10.1"  # MAJOR.MINOR (AGENTS.md); before December 2026 elo-vN (PROJECT_STATUS.md maps them)

# A 400-point rating gap means the stronger side is expected to score 10 times
# as often as the weaker one; this is the constant that defines the ELO scale.
_RATING_SCALE = 400.0


@dataclass(frozen=True)
class EloConfig:
    """Tunable model parameters. Every prediction takes one of these."""

    k_factor: float = 20.0
    home_advantage: float = 60.0
    # When > 0, home advantage scales with the rating gap: the home side
    # gets more advantage when it is already favoured, less when the away
    # side is.  effective_home = home_advantage * (1 + beta * gap) where
    # gap = (home - away) / 400.  0.0 reproduces the constant.
    home_advantage_beta: float = 0.0
    # Peak draw probability, reached when two sides are exactly level, and the
    # rating gap over which the chance of a draw decays.
    #
    # Fitted by walk-forward backtest on 2019-2026 (3,623 scored matches). Against
    # the previous 0.22/250 this is worth -0.0158 log loss (paired t = -4.98) and
    # halves the calibration error, 0.0396 -> 0.0154. It holds in both halves of
    # the period, -0.0202 on 2019-2022 and -0.0109 on 2023-2026.
    #
    # The hit rate does not move: every bit of the gain is better-calibrated
    # probabilities, none of it is better discrimination between teams.
    draw_base: float = 0.26
    draw_scale: float = 375.0
    # Pull every rating toward its own division's mean at each offseason. 1.0 is
    # a no-op (a club carries its full rating into the next year); smaller values
    # mean-revert. Applied per division now, so the inter-division gap is
    # preserved. Re-fit by walk-forward backtest on the per-division scheme.
    season_regression: float = 0.88
    # Eliteserien's own, from EASED_FROM on (v10.1). Flat from 0.94 to 1.0 on its xG seasons: -0.00016 to -0.00017 log loss
    # with the clubs in Europe spared (`career.spared`) and their matches there at 0.75 (t -0.4); abroad the same way, there
    # with a t of -2 to -3 for the sparing. In the seasons with goals alone 0.88 was better, and stays.
    eliteserien_regression: float = 0.97
    # A club relegated into OBOS-ligaen (elo-v15.0) is placed more by what its
    # squad is worth than by the Eliteserien rating it brings: it keeps
    # `relegated_regression` of its distance from the division's mean instead
    # of season_regression, and its target moves by `relegated_value_pull`
    # rating points per log of its squad value against the division's
    # (geometric mean, Transfermarkt, the season before). With the goals
    # model's own (`ADConfig.relegated_regression`): 2016+ -0.00047 log loss
    # (t -2.43), Brier t -2.67, RPS t -2.71, both halves; promoted clubs gain
    # nothing from it. A stronger pull without the value does nothing (t -0.2).
    # PROJECT_STATUS.md, "Clubs changing division placed by their own squad
    # value". season_regression and 0.0 are elo-v14.0.
    relegated_regression: float = 0.5
    relegated_value_pull: float = 75.0
    # Weight on the xG-implied expected score in the rating update. 0.0 is pure
    # Elo (binary result only); 0.45 means 45% of the observation is the Poisson
    # expectation under the two sides' expected goals, so a lucky win moves
    # ratings less than a deserved one. Only active where xG data is available
    # (Eliteserien 2020+); falls back to binary result elsewhere.
    # Fitted walk-forward on 2021-2026: alpha=0.45 beats plain Elo by -0.00235
    # log loss (t=-2.58) and stacks on elo-v7's attack/defence blend for -0.00580
    # vs plain Elo (t=-3.38).
    xg_alpha: float = 0.45
    # Margin of victory measured in xG, added to the observed score of the side
    # that created more wherever there is xG, draws included:
    # gamma * ln(1 + |r|) toward the side r favours, r = ln((home_xg + c) /
    # (away_xg + c)). The 538 damped-log form on the xG ratio; goal margins
    # were rejected in elo-v3 (Norwegian margins are mostly noise). elo-v12.0
    # signed it by the goals winner, which paid a lucky 1-0 win more the worse
    # the winner was outplayed, and skipped draws and 0.0 xG. Signed by xG,
    # judged on Elo's own odds (the displayed ratings), walk-forward over gamma
    # 0.03-0.12 x c 0.15-0.35: -0.00105 log loss out of sample (t -2.91), Brier
    # t -2.95, RPS t -2.79, both halves negative; shipped at 0.10 in elo-v13.0.
    #
    # Until elo-v16.0 the score was then clamped to [0, 1], which cut the
    # margin off a dominant win (the score passed 1 in 14.9 % of xG matches,
    # below 0 in 5.9 %). Unclamped, Elo's own odds -0.00067 out of sample
    # (t -2.95), the blend -0.00010 (t -1.86); with no clamp the walk-forward
    # picks gamma 0.15 every season, 0.12 the shrunk value. See
    # PROJECT_STATUS.md, "IMPROVEMENTS2.md, phases 1 and 2".
    xg_margin: float = 0.12
    # c above: keeps r finite at 0.0 xG and damps the ratio of two small values.
    xg_margin_smoothing: float = 0.25

    def offseason(self, league: str, season: int) -> float:
        """What a rating keeps of its distance from the division's mean in the winter before `season`."""
        return self.eliteserien_regression if league == "eliteserien" and season >= EASED_FROM else self.season_regression


# Era-switch constants.  Warmup seasons use the legacy config above; from the
# boundary season on, the modern one takes over -- in *both* divisions.  The
# per-division variant (OBOS kept on the slow K) was measured with the OBOS xG
# corpus in hand and is worse: +0.00027 log loss on both divisions 2016+
# (t=+2.11).  K is flat from 35 to 50 (|t| < 1.1) and alpha flat 0.30-0.60, so
# the fitted pair stands for both.
MODERN_K: float = 30.0
MODERN_XG_ALPHA: float = 0.30
MODERN_CONFIG = EloConfig(k_factor=MODERN_K, xg_alpha=MODERN_XG_ALPHA)  # xg_margin: the default
BOUNDARY_SEASON: int = 2022
# The winter after Eliteserien's first season with xG: its ratings are surer from then on, and pulled less (v10.1).
EASED_FROM: int = 2021


def era_config(
    season: int, base: EloConfig | None = None, modern: EloConfig | None = None
) -> EloConfig:
    """The Elo config one match is rated with: modern from the boundary season
    on, the legacy `base` before it.

    Every replay takes a `config_for(season)` of this shape. The shipped
    rule applies to both divisions together, which is what the
    backtest prefers. Without a `modern` config it is `base` with the modern
    K and xG weight, so a setting changed on `base` (the offseason regression
    of `build_site --regression`, say) holds in every season; with the
    defaults it is `MODERN_CONFIG`.
    """
    config = base or EloConfig()
    if season >= BOUNDARY_SEASON:
        return modern or replace(config, k_factor=MODERN_K, xg_alpha=MODERN_XG_ALPHA)
    return config


def effective_home_advantage(config: EloConfig, home_rating: float, away_rating: float) -> float:
    """Home advantage scaled by the rating gap.

    When home_advantage_beta is 0.0 this returns the constant.  When positive,
    a home favourite gets more advantage and an away favourite gets less,
    which is where the model's home-win calibration gap concentrates.
    """
    if config.home_advantage_beta == 0.0:
        return config.home_advantage
    gap = (home_rating - away_rating) / _RATING_SCALE
    return config.home_advantage * (1.0 + config.home_advantage_beta * gap)


def expected_score(rating: float, opponent_rating: float) -> float:
    """Expected points share (1 = win, 0.5 = draw) for `rating` against `opponent_rating`.

    Any home advantage must already be folded into the ratings passed in.
    """
    return 1.0 / (1.0 + 10.0 ** ((opponent_rating - rating) / _RATING_SCALE))


# elo-v19.0: a penalty's xG counts 1.5 times in the xG the model learns from
# (the Elo update and the goals model's observation). Winning penalties is
# skill, and full weight under-reads it: x0 / x1.5 on Eliteserien 2016+
# +0.00302 / -0.00056 log loss; finer sweep in PROJECT_STATUS.md, "Penalty
# xG at 1.5". Displayed xG stays as the source gives it.
PENALTY_XG_WEIGHT = 1.5


def model_xg(values: tuple[float, ...] | list[float]) -> tuple[float, float]:
    """The two sides' xG as the model reads it from a `shot_table` entry:
    with npxG known (values 5 and 6, fotmob's `parse_match_details`), the
    penalty part, xG less npxG, weighted by `PENALTY_XG_WEIGHT`; else the
    stored xG (OBOS-ligaen's Sofascore pairs carry no npxG)."""
    home, away = values[0], values[1]
    if len(values) >= 6:
        home = values[4] + PENALTY_XG_WEIGHT * (home - values[4])
        away = values[5] + PENALTY_XG_WEIGHT * (away - values[5])
    return home, away


# Goals counted per side in `xg_implied_score`; the mass beyond is divided out.
_XG_GOAL_CAP = 12


def xg_implied_score(home_xg: float, away_xg: float) -> float:
    """P(home_win) + 0.5*P(draw) under independent Poisson(home_xg) vs Poisson(away_xg).

    This is the expected points a side would earn if the match were replayed
    many times at the two xG rates. Used by elo-v8 to blend into the rating
    update so a lucky win moves ratings less than a deserved one.

    One pass over k = 0..12 with the Poisson recurrence p(k) = p(k-1) * xg / k,
    keeping P(away < k) as it goes, then normalised by the mass the cap keeps:
    within 1e-6 of the untruncated sum at ordinary xG, 2e-4 at 4+ a side
    (elo-v13.0; the double loop it replaced stopped at 9 goals unnormalised and
    put 5.0 v 0.3 xG at 0.957 instead of 0.989).
    """
    p_home_k, p_away_k = math.exp(-home_xg), math.exp(-away_xg)
    away_below = home = draw = home_mass = 0.0
    for k in range(_XG_GOAL_CAP + 1):
        if k:
            p_home_k *= home_xg / k
            p_away_k *= away_xg / k
        home += p_home_k * away_below
        draw += p_home_k * p_away_k
        away_below += p_away_k
        home_mass += p_home_k
    return (home + 0.5 * draw) / (home_mass * away_below)


def actual_score(home_goals: int, away_goals: int) -> float:
    """The home side's realised score: 1 for a win, 0.5 for a draw, 0 for a loss."""
    if home_goals > away_goals:
        return 1.0
    if home_goals < away_goals:
        return 0.0
    return 0.5


def update(rating: float, expected: float, actual: float, k_factor: float) -> float:
    """Move a rating toward the surprise in the result."""
    return rating + k_factor * (actual - expected)


def updated_pair(
    home_rating: float,
    away_rating: float,
    home_goals: int,
    away_goals: int,
    config: EloConfig,
    home_xg: float | None = None,
    away_xg: float | None = None,
) -> tuple[float, float]:
    """Return both sides' ratings after one match.

    Ratings are zero-sum: whatever the home side gains, the away side loses.
    When xG data is provided and config.xg_alpha > 0, the observation blends
    the binary result with the xG-implied expected score (elo-v8) and moves
    toward the side the xG ratio favours (`xg_margin`, elo-v13.0).
    """
    expected_home = expected_score(home_rating + effective_home_advantage(config, home_rating, away_rating), away_rating)
    scored_home = actual_score(home_goals, away_goals)
    if home_xg is not None and away_xg is not None and config.xg_alpha > 0.0:
        scored_home = (1.0 - config.xg_alpha) * scored_home + xg_score_part(home_xg, away_xg, config)
    change = config.k_factor * (scored_home - expected_home)
    return home_rating + change, away_rating - change


def xg_score_part(home_xg: float, away_xg: float, config: EloConfig) -> float:
    """What the two sides' xG add to the home side's observed score in
    `updated_pair`: the xG-implied score at weight `xg_alpha`, plus the xG
    margin. The result keeps the other 1 - xg_alpha."""
    part = config.xg_alpha * xg_implied_score(home_xg, away_xg)
    if config.xg_margin:
        c = config.xg_margin_smoothing
        ratio = math.log((home_xg + c) / (away_xg + c))
        # Not clamped to [0, 1] (elo-v16.0): the step stays zero-sum either way.
        part += math.copysign(config.xg_margin * math.log(1.0 + abs(ratio)), ratio)
    return part


def draw_probability(rating_difference: float, config: EloConfig) -> float:
    """Chance of a draw given the effective rating gap (home advantage included).

    A bell curve centred on an even match: evenly matched sides draw most often
    and the chance falls away as the mismatch grows.
    """
    return config.draw_base * math.exp(-((rating_difference / config.draw_scale) ** 2))
