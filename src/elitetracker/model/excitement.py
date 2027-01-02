"""Match excitement scoring (V3) and all-time exciting matches payload.

Display-only: nothing in the rating model or season simulation reads this.
Mirrors the frontend V3 `scoreResult` formula in `public/app/hero-model.js` so
weekly Match of the Week and all-time club/discover rankings stay consistent.
"""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path
from typing import Any, Iterable

from elitetracker.model.attack_defence import ADConfig, AttackDefence
from elitetracker.model.backtest import walk_forward
from elitetracker.model.career import replay, team_ids
from elitetracker.model.elo import EloConfig
from elitetracker.model.luck import _wpa_run
from elitetracker.model.pricing import match_odds
from elitetracker.model.probabilities import MatchProbabilities
from elitetracker.model.stakes import distance as stakes_distance, lines as stakes_lines, pressure as stakes_pressure
from elitetracker.normalize.matches import Match, on_pitch
from elitetracker.public_ids import TEAM_SLUGS

# Rivalry ratings 0-1 (mirrored in public/app/helpers.js and experiments/improvements/rivalries.py).
RIVALRY: dict[tuple[str, str], float] = {
    ("lillestrom", "valerenga"): 1.0,
    ("mjondalen", "stromsgodset"): 0.9,
    ("bodo-glimt", "tromso"): 0.85,
    ("fredrikstad", "sarpsborg-08"): 0.85,
    ("jerv", "start"): 0.8,
    ("sandnes-ulf", "viking"): 0.8,
    ("aalesund", "molde"): 0.75,
    ("haugesund", "viking"): 0.7,
    ("bryne", "viking"): 0.7,
    ("kfum", "valerenga"): 0.6,
    ("kristiansund", "molde"): 0.6,
    ("aalesund", "kristiansund"): 0.5,
    ("stabaek", "valerenga"): 0.5,
    ("brann", "viking"): 0.9,
    ("molde", "rosenborg"): 0.85,
    ("bodo-glimt", "viking"): 0.5,
    ("brann", "rosenborg"): 0.5,
    ("rosenborg", "valerenga"): 0.4,
    ("bodo-glimt", "molde"): 0.4,
    ("brann", "haugesund"): 0.4,
}
# The pairs above that are derbies (geography); the rest are rivalries (a lasting sporting reason).
DERBIES: frozenset[tuple[str, str]] = frozenset({
    ("lillestrom", "valerenga"),
    ("mjondalen", "stromsgodset"),
    ("bodo-glimt", "tromso"),
    ("fredrikstad", "sarpsborg-08"),
    ("jerv", "start"),
    ("sandnes-ulf", "viking"),
    ("aalesund", "molde"),
    ("haugesund", "viking"),
    ("bryne", "viking"),
    ("kfum", "valerenga"),
    ("kristiansund", "molde"),
    ("aalesund", "kristiansund"),
    ("stabaek", "valerenga"),
})


STAKE_TONE_WEIGHT: dict[str, float] = {
    "champion": 1.0,
    "top": 0.85,
    "relegation": 0.70,  # level with Europe; 0.78 until 2026-12-24
    "europe": 0.70,
    "playoff": 0.65,
    "silver": 0.55,  # Eliteserien's medal races (`pipeline.MEDAL_BANDS`)
    "bronze": 0.20,  # 0.50 made a bronze race one of the matches of the season
}
SIX_POINTER_BONUS = 1.15
# Tension: what is on the match, as the crowd feels it. The expected swing in both clubs' band
# chances (full at TENSION_SWING: about one club's whole season on one result) times how little
# season is left to put it right: 1 / sqrt(matches left), since the gap a club can still close grows
# with that root, over a floor of TENSION_FLOOR (0.30 in the first round, 1 in the last). A match
# with nothing on it has none, however late. The pre-match value (hero-model.js) gives it
# PRE_TENSION_WEIGHT.
TENSION_SWING = 0.30
TENSION_FLOOR = 0.15
TENSION_WEIGHT = 0.20
PROXY_SWING = 0.22  # the swing a full table-pressure proxy stands for (no report on disk)
IMPACT_SWING = 0.25
IMPACT_WEIGHT = 0.09
DERBY_WEIGHT = 0.05
# A promotion race is worth less than the same swing at the top flight's title, Europe or drop.
LEAGUE_STAKES_WEIGHT: dict[str, float] = {"obosligaen": 0.80}
# Club quality: the two clubs' mean Elo before the match, from QUALITY_FLOOR (0) to the mean of the
# league's two best on the day (1), so the best two meeting is always full marks. The floor, about
# OBOS-ligaen's 5th percentile, is shared, which keeps a typical top-flight match above a
# second-tier one.
QUALITY_FLOOR = 1320.0
# OBOS-ligaen's two best meeting is a little short of Eliteserien's.
LEAGUE_QUALITY_WEIGHT: dict[str, float] = {"obosligaen": 0.90}
# Club quality and the crowd are what set the divisions apart; the on-pitch parts are alike in both.
# Quality weighs 0.03 (was 0.06) and its share goes to the on-pitch parts, scaled from 0.69 to 0.72,
# so equal drama on the pitch sits closer across the divisions.
QUALITY_WEIGHT = 0.03
PITCH_SCALE = 0.72 / 0.69
# What the parts beside tension and the crowd add up to.
MATCH_PARTS = IMPACT_WEIGHT + QUALITY_WEIGHT + DERBY_WEIGHT + 0.72

# Empirical neutral baselines substituted when card or shot data is absent
# (OBOS-ligaen / pre-2020) so missing sparse bonus terms do not inflate base scores.
MISSING_CARDS_BASELINE = 0.20
MISSING_MOMENT_BASELINE = 0.15
MISSING_COMEBACK_BASELINE = 0.08
MISSING_SCREAMER_BASELINE = 0.05

# Low-xG goals (2026-12-13). A goal under SCREAMER_XG adds to the screamer part, rising to full
# credit at SCREAMER_FULL_XG and below; a dream goal, the tag, is one under DREAM_GOAL_XG (about one
# goal in 25; before, every goal under 0.08 counted and half the matches with shots had one).
SCREAMER_XG = 0.05
SCREAMER_FULL_XG = 0.015
DREAM_GOAL_XG = 0.03
# A goal fest keeps its hold though the result is settled: from GOAL_FEST_FROM goals up a match earns
# closeness by its goals, in full at GOAL_FEST_FULL (8-0 and 9-1 rated under a 1-0 before).
GOAL_FEST_FROM = 6.0
GOAL_FEST_FULL = 9.0
# Goal minutes stand in for the biggest shot swing where there are no shots: each goal's swing in
# expected points, for two clubs of GOAL_MOMENT_XG and a chance of GOAL_MOMENT_CHANCE.
GOAL_MOMENT_XG = (1.55, 1.25)
GOAL_MOMENT_CHANCE = 0.25
MISSING_MOMENTUM_ZERO_BASELINE = 0.45
MISSING_MOMENTUM_CLOSE_BASELINE = 0.55
MISSING_MOMENTUM_TWO_BASELINE = 0.36
MISSING_MOMENTUM_BLOWOUT_BASELINE = 0.20


# -- matches without the data -------------------------------------------------
# Only Eliteserien 2022 on has every part (xG, cards, shots, momentum). A part a
# match lacks is its expected value given the parts it has: a ridge fit on the
# full-data matches, per data tier (`excitement_fill.json`, written by
# experiments/improvements/excitement_missing.py --export; December 2026). The
# fixed baselines below are the fallback for a tier the table has no row for.
FILL_PATH = Path(__file__).with_name("excitement_fill.json")


# The repo's data/ when run from a checkout (an editable install); the working directory's data/, as
# pipeline.NORMALIZED_DIR, when the package is installed (CI's `pip install .` puts it in site-packages).
_REPO_DATA = Path(__file__).resolve().parents[3] / "data"
DATA_DIR = _REPO_DATA if _REPO_DATA.is_dir() else Path("data")
NIFS_SHOTS_PATH = DATA_DIR / "raw" / "nifs_shots.json"


CROWDS_PATH = DATA_DIR / "raw" / "nifs_crowds.json"
CAPACITY_PATH = DATA_DIR / "stadium_capacity.json"
# The crowd: half its size (log scale, 0 at 1,000, 1 at 15,000), half how full the ground was
# (0 at 25 %, 1 at 95 %). Capacity per stadium and season from the researched table
# (`data/stadium_capacity.json`), NIFS's own figure for a stadium not in it; a ground without a
# figure takes the typical fill. 2020-2021 crowds were capped by COVID rules and count as
# missing, as do matches without attendance.
CROWD_WEIGHT = 0.03
CROWD_SIZE = (1000.0, 15000.0)
CROWD_FILL = (0.25, 0.95)
CROWD_SKIP_SEASONS = frozenset({2020, 2021})
MISSING_CROWD_BASELINE = 0.37
MISSING_FILL = 0.30  # the median fill part, for a ground without a capacity
AWAY_CROWD_SHARE = 0.5  # an away club's own score: its fans are a small part of the crowd


@functools.cache
def _crowd_rows() -> tuple[dict[str, list[Any]], dict[str, int], dict[str, list[list[Any]]]]:
    if not CROWDS_PATH.exists():
        return {}, {}, {}
    data = json.loads(CROWDS_PATH.read_text(encoding="utf-8"))
    nifs_caps = {sid: max([s[0] for s in st.get("seasons", {}).values() if s and s[0]] or [0])
                 for sid, st in (data.get("stadiums") or {}).items()}
    table = (json.loads(CAPACITY_PATH.read_text(encoding="utf-8")).get("stadiums") or {}
             if CAPACITY_PATH.exists() else {})
    periods = {sid: st.get("periods") or [] for sid, st in table.items()}
    return data.get("matches") or {}, nifs_caps, periods


def stadium_capacity(sid: str | None, season: int) -> int | None:
    """A ground's capacity in a season: the researched table first, else NIFS's figure."""
    if not sid:
        return None
    _, nifs_caps, periods = _crowd_rows()
    if sid in periods:
        for start, end, capacity, *_ in periods[sid]:
            if start <= season <= end:
                return capacity or None
        return None
    return nifs_caps.get(sid) or None


def crowd_score(attendance: int | None, capacity: int | None, season: int) -> float | None:
    """The crowd part in [0, 1], or None when it is unknown (no attendance, or a COVID season)."""
    if season in CROWD_SKIP_SEASONS or not attendance or attendance <= 0:
        return None
    lo, hi = CROWD_SIZE
    size = clamp01(math.log(attendance / lo) / math.log(hi / lo))
    if not capacity:
        return round(0.5 * size + 0.5 * MISSING_FILL, 4)
    f_lo, f_hi = CROWD_FILL
    fill = clamp01((min(1.0, attendance / capacity) - f_lo) / (f_hi - f_lo))
    return round(0.5 * size + 0.5 * fill, 4)


def match_crowd(match_id: str, season: int) -> float | None:
    rows, _, _ = _crowd_rows()
    att, sid = (rows.get(str(match_id)) or [None, None])[:2]
    return crowd_score(att, stadium_capacity(sid, season), season)


NIFS_SHOTS_PER_MATCH = 20.0  # the scale the fill-in weights read: NIFS's 2015-2025 average


@functools.cache
def _nifs_rows() -> dict[str, list[list[int]]]:
    if not NIFS_SHOTS_PATH.exists():
        return {}
    return json.loads(NIFS_SHOTS_PATH.read_text(encoding="utf-8"))["matches"]


def nifs_shot_counts(seasons: list[list[Any]]) -> dict[str, tuple[float, float]]:
    """match_id -> (home shots, away shots) from NIFS (`data/raw/nifs_shots.json`,
    Eliteserien and OBOS-ligaen 2015-2026), scaled so each league season averages
    NIFS_SHOTS_PER_MATCH: NIFS counts about a third more shots from 2026 on.
    `seasons` holds each league season's matches."""
    rows = _nifs_rows()
    out: dict[str, tuple[float, float]] = {}
    for matches in seasons:
        got = [(m.match_id, rows[m.match_id]) for m in matches if m.match_id in rows]
        mean = sum(v[0][0] + v[1][0] for _, v in got) / len(got) if got else 0.0
        if mean <= 0:
            continue
        k = NIFS_SHOTS_PER_MATCH / mean
        out.update({mid: (v[0][0] * k, v[1][0] * k) for mid, v in got})
    return out


def shot_count_parts(shot_count: tuple[float, float]) -> dict[str, float]:
    """Team shot counts as fill-in features: how many, how mutual, how even."""
    h, a = shot_count
    return {"shot_total": clamp01((h + a) / 30.0), "shot_mutual": clamp01(math.sqrt(h * a) / 15.0),
            "shot_tight": clamp01(1.0 - abs(h - a) / 15.0)}


@functools.cache
def _fill_tiers() -> dict[str, dict[str, dict[str, float]]]:
    return json.loads(FILL_PATH.read_text(encoding="utf-8"))["tiers"]


def missing_fill(
    home_goals: int,
    away_goals: int,
    *,
    xg_pair: tuple[float, float] | None = None,
    cards: tuple[int, int, int, int] | list[int] | None = None,
    shot_swing: float | None = None,
    low_xg_goals: list[float] | None = None,
    comeback: float | None = None,
    momentum_drama: float | None = None,
    shot_count: tuple[float, float] | None = None,
    goal_drama: float | None = None,
) -> dict[str, float]:
    """The expected value of each part this match lacks (`chances`, `xg_tight`,
    `cards`, `moment`, `screamer`, `comeback`, `momentum`), from the parts it
    has and its scoreline; {} when it lacks none or its tier has no fit. `goal_drama`
    is `goal_moment` of the goal minutes, read where the comeback comes from them."""
    known: dict[str, float] = {}
    tier = set()
    if xg_pair:
        tot_xg = clamp01((xg_pair[0] + xg_pair[1] - 2.0) / 3.0)
        mut_xg = clamp01((math.sqrt(max(0.0, xg_pair[0] * xg_pair[1])) - 0.90) / 1.25)
        known["chances"] = 0.5 * tot_xg + 0.5 * mut_xg
        known["xg_tight"] = clamp01(1.0 - abs(xg_pair[0] - xg_pair[1]) / 1.5)
        tier.add("xg")
    if cards is not None:
        known["cards"] = card_drama(cards)
        tier.add("cards")
    if shot_swing is not None:
        known["moment"] = moment_score(shot_swing)
        known["screamer"] = screamer_score(low_xg_goals or [])
        known["comeback"] = (clamp01(comeback) if comeback is not None
                             else 0.0 if min(home_goals, away_goals) == 0 else MISSING_COMEBACK_BASELINE)
        tier.add("shots")
    elif comeback is not None:
        known["comeback"] = clamp01(comeback)
        known["goal_moment"] = goal_drama or 0.0
        tier.add("goals")
    if shot_count is not None and shot_swing is None:
        known.update(shot_count_parts(shot_count))
        tier.add("count")
    if momentum_drama is not None:
        return {}  # momentum only comes with everything else
    coefs = _fill_tiers().get("+".join(sorted(tier)))
    if not coefs:
        return {}
    low, margin = min(home_goals, away_goals), abs(home_goals - away_goals)
    features = {"bias": 1.0, "total_goals": min(home_goals + away_goals, 7) / 7.0, "min_goals": min(low, 3) / 3.0,
                "margin": min(margin, 3) / 3.0, "draw": float(margin == 0), f"cell_{min(low, 3)}_{min(margin, 3)}": 1.0,
                **known}
    return {part: round(clamp01(sum(w * features.get(name, 0.0) for name, w in weights.items())), 4)
            for part, weights in coefs.items()}


def events_inputs(entry: dict[str, Any] | None) -> tuple[tuple[int, int, int, int] | None, tuple[float, float, float] | None,
                                                         int | None]:
    """`(cards, (comeback, home_comeback, away_comeback), last_scorer)` from a
    `data/match_events.json` entry (goal order and cards), each None when absent.
    Yellows count without the first yellow of a second-yellow red, as in referees.json."""
    if not entry or entry.get("awarded"):
        return None, None, None
    cards = None
    if entry.get("cards") is not None:
        cs = entry["cards"]
        second = [sum(1 for c in cs if c[1] == side and c[2] == "YellowRed") for side in (0, 1)]
        yellow = [max(0, sum(1 for c in cs if c[1] == side and c[2] == "Yellow") - second[side]) for side in (0, 1)]
        red = [sum(1 for c in cs if c[1] == side and c[2] in ("Red", "YellowRed")) for side in (0, 1)]
        cards = (yellow[0], yellow[1], red[0], red[1])
    goals = entry.get("goals")
    if goals is None:
        return cards, None, None
    as_shots = [[minute, side, 0.0, 1, 0] for minute, side in goals]
    return cards, comeback_scores(as_shots) if as_shots else (0.0, 0.0, 0.0), (int(goals[-1][1]) if goals else None)


def goal_moment(goals: Iterable[Iterable[Any]] | None) -> float | None:
    """The biggest goal's swing in [0, 1] from the goal minutes alone, `[minute, side]` in order:
    a 90th-minute winner is 0.8, the fourth goal of a 4-0 next to nothing. None without the goals."""
    if goals is None:
        return None
    # Added time as whole minutes (90.03 is 90), which is how the shot clock reads it.
    shots = [[math.floor(minute), side, GOAL_MOMENT_CHANCE, 1, 0] for minute, side in goals]
    swings = _wpa_run(shots, *GOAL_MOMENT_XG)[2] if shots else []
    return round(moment_score(max((abs(float(s[5])) for s in swings), default=0.0)), 3)


def missing_momentum_baseline(home_goals: int, away_goals: int) -> float:
    """Margin-aware empirical neutral momentum baseline when PitchAPI data is absent."""
    if home_goals + away_goals == 0:
        return MISSING_MOMENTUM_ZERO_BASELINE
    margin = abs(home_goals - away_goals)
    if margin <= 1:
        return MISSING_MOMENTUM_CLOSE_BASELINE
    if margin == 2:
        return MISSING_MOMENTUM_TWO_BASELINE
    return MISSING_MOMENTUM_BLOWOUT_BASELINE


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def rivalry(a: str, b: str) -> float:
    """Rivalry rating in [0, 1] for two club ids (raw FotMob ids or public slugs)."""
    sa = TEAM_SLUGS.get(str(a), str(a))
    sb = TEAM_SLUGS.get(str(b), str(b))
    pair = (sa, sb) if sa <= sb else (sb, sa)
    return RIVALRY.get(pair, 0.0)


def top_mark(ratings: Iterable[float]) -> float:
    """The mean rating a match needs for full marks: that of the league's two best."""
    best = sorted(ratings, reverse=True)[:2]
    return sum(best) / len(best)


def club_quality(home: float, away: float, top: float) -> float:
    return clamp01(((home + away) / 2.0 - QUALITY_FLOOR) / max(1.0, top - QUALITY_FLOOR))


def comeback_scores(shots: list[list[Any]]) -> tuple[float, float, float]:
    """Multi-part comeback & lead-turn score in [0, 1]: `(neutral, home, away)`.

    - Every equaliser adds `+0.05` (for the scoring side in team perspective).
    - Every lead turn (flipping the leader) adds `+0.14` (for the new leader).
    - Largest deficit overcome + winner bonus:
      - Winning after trailing (`D >= 1`) adds a `+0.18` winner bonus.
      - Erasing `D >= 2` adds `min(0.72, 0.24 * (D - 1))` when finishing level
        or ahead, plus `+0.14` if the side actually turned it into a lead
        mid-match (even if pegged back later).
      - Erasing `D >= 2` to level mid-match before eventually losing adds half
        credit (`0.5 * base_def`, plus `+0.07` if it briefly led).
    """
    h = a = 0
    prev_leader = 0
    eq_h = eq_a = 0
    turn_h = turn_a = 0
    worst_h = worst_a = 0
    peak_after_h = peak_after_a = -999
    for _, side, _, goal, og in shots:
        if not goal:
            continue
        scorer = (1 - int(side)) if og else int(side)
        if scorer == 0:
            h += 1
        else:
            a += 1
        d = h - a
        if -d > worst_h:
            worst_h = -d
            peak_after_h = d
        elif worst_h > 0:
            peak_after_h = max(peak_after_h, d)
        if d > worst_a:
            worst_a = d
            peak_after_a = -d
        elif worst_a > 0:
            peak_after_a = max(peak_after_a, -d)
        if d == 0:
            if scorer == 0:
                eq_h += 1
            else:
                eq_a += 1
        leader = 1 if d > 0 else (-1 if d < 0 else 0)
        if leader != 0 and prev_leader != 0 and leader != prev_leader:
            if leader == 1:
                turn_h += 1
            else:
                turn_a += 1
        if leader != 0:
            prev_leader = leader

    def rally_bonus(deficit: int, peak_after: int, end_diff: int) -> float:
        if deficit <= 0:
            return 0.0
        winner_part = 0.18 if end_diff > 0 else 0.0
        if deficit == 1:
            return winner_part
        base_def = min(0.72, 0.24 * (deficit - 1))
        if end_diff >= 0:
            turned = 0.14 if peak_after > 0 else 0.0
            return base_def + turned + winner_part
        if peak_after >= 0:
            return 0.5 * base_def + (0.07 if peak_after > 0 else 0.0)
        return 0.0

    r_h = rally_bonus(worst_h, peak_after_h, h - a)
    r_a = rally_bonus(worst_a, peak_after_a, a - h)
    neutral = min(1.0, 0.05 * (eq_h + eq_a) + 0.14 * (turn_h + turn_a) + max(r_h, r_a))
    home_cb = min(1.0, 0.05 * eq_h + 0.14 * turn_h + r_h)
    away_cb = min(1.0, 0.05 * eq_a + 0.14 * turn_a + r_a)
    return round(neutral, 3), round(home_cb, 3), round(away_cb, 3)


def tension_score(swing: float, left: int) -> float:
    """Tension in [0, 1] from the expected band-chance swing (tone-weighted, uncapped) and the
    matches left for the club with fewest, this one included."""
    late = TENSION_FLOOR + (1.0 - TENSION_FLOOR) / math.sqrt(max(1, left))
    return clamp01(swing / TENSION_SWING) * late


def matches_left(matches: list[Match]) -> dict[str, int]:
    """match_id -> matches left before each played match of one league season, this one included,
    for whichever of its clubs has fewest."""
    rounds = 2 * (len({t for m in matches for t in team_ids(m)}) - 1)
    played: dict[str, int] = {}
    out: dict[str, int] = {}
    for m in sorted((x for x in matches if x.played), key=Match.sort_key):
        clubs = team_ids(m)
        out[m.match_id] = rounds - max(played.get(t, 0) for t in clubs)
        for t in clubs:
            played[t] = played.get(t, 0) + 1
    return out


def match_shot_drama(
    shots: list[list[Any]] | None,
    xg_pair: tuple[float, float] | None,
) -> tuple[float, list[float], float] | None:
    """Return `(shot_swing, low_xg_goals, comeback)` for a match with shot data.

    `shot_swing` is the largest absolute WPA expected-points swing among
    notable shots (`>= 0.45 xP`, `0.0` when shots exist with no large swing).
    `low_xg_goals` lists non-own-goal goals with `0 < xG < SCREAMER_XG`, sorted ascending.
    `comeback` is the neutral comeback/lead-turn score in `[0, 1]`.
    Returns `None` when shot data or match xG is unavailable.
    """
    if not shots or not xg_pair:
        return None
    _, _, swings = _wpa_run(shots, xg_pair[0], xg_pair[1], (1.0, 1.0))
    shot_swing = round(max((abs(float(s[5])) for s in swings), default=0.0), 2)
    low_xg_goals = sorted(
        round(float(xg), 3)
        for _, _, xg, goal, og in shots
        if goal and not og and xg is not None and 0.0 < float(xg) < SCREAMER_XG
    )
    neutral_cb, _, _ = comeback_scores(shots)
    return shot_swing, low_xg_goals, neutral_cb


def card_drama(cards: tuple[int, int, int, int] | list[int]) -> float:
    """Card drama in [0, 1] from `(home_y, away_y, home_r, away_r)`."""
    hy, ay, hr, ar = cards
    return clamp01((hy + ay + 3 * (hr + ar) - 2) / 6.0)


def moment_score(shot_swing: float) -> float:
    """Peak shot-swing drama in [0, 1] from `max(|swing|)` in expected points."""
    return clamp01((shot_swing - 0.45) / 1.20)


def screamer_score(low_xg_goals: list[float]) -> float:
    """Low-xG screamer bonus in [0, 1] from non-own-goal goals under SCREAMER_XG, each
    rising to full credit at SCREAMER_FULL_XG."""
    return min(1.0, sum(clamp01((SCREAMER_XG - xg) / (SCREAMER_XG - SCREAMER_FULL_XG)) for xg in low_xg_goals))


def momentum_drama_score(
    momentum: list[list[Any]] | None,
    *,
    shots: list[list[Any]] | None = None,
    home_goals: int | None = None,
    away_goals: int | None = None,
    xg_pair: tuple[float, float] | None = None,
) -> float | None:
    """Live-score-weighted momentum volatility & late-siege drama in [0, 1].

    Combines 3-minute smoothed hysteresis wave reversals (±20), live-weighted
    volatility, and live late-siege tension (minute >= 75 while within 1 goal),
    with a sterile 0-0 low-xG dampener.
    """
    if not momentum or len(momentum) < 10:
        return None
    mins = [float(t) for t, _ in momentum]
    pts = [float(v) for _, v in momentum]
    n = len(pts)

    goal_events: list[tuple[float, int]] = []
    if shots:
        for sm, side, _, goal, og in shots:
            if goal:
                scorer = (1 - int(side)) if og else int(side)
                goal_events.append((float(sm), 1 if scorer == 0 else -1))
        goal_events.sort()

    has_goals = bool(shots)
    fallback_diff = (home_goals - away_goals) if (home_goals is not None and away_goals is not None) else 0

    def diff_at(t: float) -> int:
        if not has_goals:
            return fallback_diff
        d = 0
        for gm, delta in goal_events:
            if gm <= t:
                d += delta
            else:
                break
        return d

    def live_w(d: int) -> float:
        ad = abs(d)
        if ad <= 1:
            return 1.0
        if ad == 2:
            return 0.45
        return 0.15

    diffs = [diff_at(t) for t in mins]
    ws = [live_w(d) for d in diffs]
    ma3 = [pts[0]] + [(pts[i - 1] + pts[i] + pts[i + 1]) / 3.0 for i in range(1, n - 1)] + [pts[-1]]

    side = 0
    waves = 0.0
    for v, w in zip(ma3, ws):
        if v >= 20.0:
            if side == -1:
                waves += w
            side = 1
        elif v <= -20.0:
            if side == 1:
                waves += w
            side = -1

    live_delta = sum(abs(ma3[i] - ma3[i - 1]) * min(ws[i], ws[i - 1]) for i in range(1, n))

    late_vals: list[float] = []
    for t, v, d in zip(mins, pts, diffs):
        if t >= 75.0:
            if abs(d) <= 1:
                if d == 0:
                    late_vals.append(abs(v))
                elif (d > 0 and v < 0) or (d < 0 and v > 0):
                    late_vals.append(abs(v) * 1.25)
                else:
                    late_vals.append(abs(v) * 0.75)
            else:
                late_vals.append(0.0)
    late_siege = sum(late_vals) / len(late_vals) if late_vals else 0.0

    raw = (
        0.45 * clamp01((waves - 2.0) / 8.5)
        + 0.30 * clamp01((live_delta - 650.0) / 1150.0)
        + 0.25 * clamp01((late_siege - 5.0) / 48.0)
    )
    if home_goals is not None and away_goals is not None and (home_goals + away_goals) == 0 and xg_pair is not None:
        raw *= clamp01(0.45 + 0.55 * clamp01((xg_pair[0] + xg_pair[1] - 0.8) / 1.8))
    return round(raw, 3)


# Bumped when a row of `exciting-matches.json` changes shape, so a build whose
# inputs are unchanged still writes the file again (`build_site.exciting_matches_stamp`).
EXCITING_FORMAT = 12


def goal_timeline(shots: list[list[Any]] | None, events: dict[str, Any] | None,
                  home_goals: int, away_goals: int) -> list[float] | None:
    """The goals in order as signed minutes, home positive and away negative:
    `[12, -34, 90.03]` is 1-0 on 12, 1-1 on 34 and 2-1 in the third added minute
    (FotMob's minutes, 45+2 is 45.02). From the shots (an own goal counts for the
    other side), else from `match_events.json`'s goal order. None when neither has
    the goals or they do not add up to the final score."""
    if shots:
        goals = [(float(minute), (1 - int(side)) if og else int(side)) for minute, side, _, goal, og in shots if goal]
    elif events and not events.get("awarded") and events.get("goals") is not None:
        goals = [(float(minute), int(side)) for minute, side in events["goals"]]
    else:
        return None
    if sum(1 for _, side in goals if side == 0) != home_goals or sum(1 for _, side in goals if side == 1) != away_goals:
        return None
    out: list[float] = []
    for minute, side in sorted(goals, key=lambda g: g[0]):
        value = max(1.0, round(minute, 2))
        value = int(value) if value == int(value) else value
        out.append(value if side == 0 else -value)
    return out


def _last_goal_scorer(shots: list[list[Any]] | None) -> int | None:
    """Return `0` if home scored the final goal, `1` if away did, else `None`."""
    if not shots:
        return None
    last: int | None = None
    for _, side, _, goal, og in shots:
        if goal:
            last = (1 - int(side)) if og else int(side)
    return last


def score_historical_match(
    home_goals: int,
    away_goals: int,
    probs: MatchProbabilities,
    grid: list[list[float]],
    *,
    xg_pair: tuple[float, float] | None = None,
    impact_val: float = 0.0,
    quality: float = 0.5,
    derby: float = 0.0,
    cards: tuple[int, int, int, int] | list[int] | None = None,
    shot_swing: float | None = None,
    low_xg_goals: list[float] | None = None,
    comeback: float | None = None,
    home_comeback: float | None = None,
    away_comeback: float | None = None,
    last_scorer: int | None = None,
    momentum_drama: float | None = None,
    shot_count: tuple[float, float] | None = None,
    goal_drama: float | None = None,
    crowd: float | None = None,
    tension: float = 0.0,
) -> tuple[float, float | None, float | None]:
    """V3 post-match excitement score: `(neutral, home_positive, away_positive)`.

    Team-positive scores are `None` for losses and for draws where the club was
    a clear favourite (`team_win > opp_win + 0.10`), and only award shock credit
    for upsets in that club's favour.
    """
    diff = home_goals - away_goals
    margin = abs(diff)
    tot_goals = home_goals + away_goals
    fill = missing_fill(home_goals, away_goals, xg_pair=xg_pair, cards=cards, shot_swing=shot_swing,
                        low_xg_goals=low_xg_goals, comeback=comeback, momentum_drama=momentum_drama,
                        shot_count=shot_count, goal_drama=goal_drama)

    goals_tight = clamp01(1.0 - margin / 3.0)
    xg_tight = clamp01(1.0 - abs(xg_pair[0] - xg_pair[1]) / 1.5) if xg_pair else fill.get("xg_tight", goals_tight)
    tight = (goals_tight + xg_tight) / 2.0
    if tot_goals == 0:
        tight *= 0.45
    tight = max(tight, clamp01((tot_goals - GOAL_FEST_FROM) / (GOAL_FEST_FULL - GOAL_FEST_FROM)))

    drama = 0.5 * (min(tot_goals, 6) / 6.0) + 0.5 * (min(min(home_goals, away_goals), 3) / 3.0)
    if xg_pair:
        tot_xg = clamp01((xg_pair[0] + xg_pair[1] - 2.0) / 3.0)
        mut_xg = clamp01((math.sqrt(max(0.0, xg_pair[0] * xg_pair[1])) - 0.90) / 1.25)
        chances = 0.5 * tot_xg + 0.5 * mut_xg
    else:
        chances = fill.get("chances", 0.0)

    margin_tail = 0.0
    goal_tail = 0.0
    cap_goals = min(tot_goals, 16)
    for i, row in enumerate(grid):
        for j, p in enumerate(row):
            d = i - j
            if (diff > 0 and d >= diff) or (diff < 0 and d <= diff) or (diff == 0 and d == 0):
                margin_tail += p
            if i + j >= cap_goals:
                goal_tail += p

    fav_win = max(probs.home_win, probs.away_win)
    if diff == 0:
        upset = clamp01((fav_win - 0.50) / 0.35)
        win_p = 0.5
    else:
        win_p = probs.home_win if diff > 0 else probs.away_win
        upset = clamp01((0.40 - win_p) / 0.30) if win_p < fav_win else 0.0

    thrashing = clamp01(-math.log10(max(margin_tail, 1e-6)) / 2.5) * (1.0 - 0.6 * win_p) if margin >= 2 else 0.0
    freak = clamp01(-math.log10(max(goal_tail, 1e-6)) / 3.0) if tot_goals >= 7 else 0.0
    shock = max(upset, thrashing, freak)

    c_val = card_drama(cards) if cards is not None else fill.get("cards", MISSING_CARDS_BASELINE)
    m_val = (moment_score(shot_swing) if shot_swing is not None
             else fill.get("moment", 0.05 if tot_goals == 0 else MISSING_MOMENT_BASELINE))
    s_val = (screamer_score(low_xg_goals or []) if shot_swing is not None
             else fill.get("screamer", 0.0 if tot_goals == 0 else MISSING_SCREAMER_BASELINE))

    cb_default = fill.get("comeback", 0.0 if min(home_goals, away_goals) == 0 else MISSING_COMEBACK_BASELINE)
    mom_val = (
        clamp01(momentum_drama)
        if momentum_drama is not None
        else fill.get("momentum", missing_momentum_baseline(home_goals, away_goals))
    )

    crowd_val = clamp01(crowd) if crowd is not None else MISSING_CROWD_BASELINE

    def combine(shock_val: float, cb_val: float | None, crowd_share: float = 1.0) -> float:
        cb_score = clamp01(cb_val) if cb_val is not None else cb_default
        off_pitch = IMPACT_WEIGHT * impact_val + QUALITY_WEIGHT * quality + DERBY_WEIGHT * derby
        on_pitch = (
            0.10 * tight
            + 0.10 * drama
            + 0.05 * chances
            + 0.11 * shock_val
            + 0.05 * c_val
            + 0.08 * m_val
            + 0.10 * cb_score
            + 0.02 * s_val
            + 0.08 * mom_val
        )
        parts = (off_pitch + PITCH_SCALE * on_pitch) / MATCH_PARTS
        match_val = (1.0 - CROWD_WEIGHT) * parts + CROWD_WEIGHT * crowd_share * crowd_val
        return (1.0 - TENSION_WEIGHT) * match_val + TENSION_WEIGHT * tension

    neutral = round(combine(shock, comeback), 3)

    def team_positive(is_home: bool, gf: int, ga: int, team_win: float, opp_win: float, team_cb: float | None) -> float | None:
        if gf < ga:
            return None
        if gf == ga:
            if team_win > opp_win + 0.10:
                return None
            if last_scorer is not None:
                # Exclude blown leads: a draw is only positive when this club
                # scored the equaliser to salvage the point.
                if last_scorer != (0 if is_home else 1):
                    return None
            elif opp_win < team_win + 0.15:
                return None
        if gf > ga:
            upset_for = clamp01((0.40 - team_win) / 0.30) if team_win < fav_win else 0.0
            team_shock = max(upset_for, thrashing, freak)
        else:
            upset_for = clamp01((opp_win - 0.50) / 0.35)
            team_shock = max(upset_for, freak)
        return round(combine(team_shock, team_cb, 1.0 if is_home else AWAY_CROWD_SHARE), 3)

    home_pos = team_positive(
        True, home_goals, away_goals, probs.home_win, probs.away_win,
        home_comeback if home_comeback is not None else comeback,
    )
    away_pos = team_positive(
        False, away_goals, home_goals, probs.away_win, probs.home_win,
        away_comeback if away_comeback is not None else comeback,
    )
    return neutral, home_pos, away_pos


def _weighted_cuts(bands: tuple[Any, ...], n_clubs: int) -> list[tuple[int, float]]:
    """Boundary cut positions with their highest band-tone weight."""
    by_cut: dict[int, float] = {}
    for band in bands:
        w = STAKE_TONE_WEIGHT.get(getattr(band, "tone", ""), 0.70)
        for pos in (band.first - 1, band.last):
            if 1 <= pos < n_clubs:
                by_cut[pos] = max(by_cut.get(pos, 0.0), w)
    return sorted(by_cut.items())


def _season_stakes_proxy(matches: list[Match], weighted_cuts: list[tuple[int, float]]) -> dict[str, float]:
    """Historical stakes proxy in [0, 1] per played match of one league season.

    Uses the live table immediately before each matchday's date: tone-weighted
    table-line pressure of both sides (`model.stakes.pressure`), with a 1.15x
    six-pointer bonus when both clubs press against the same cut, ramped by
    season progress so late-season title/relegation deciders score up to 1.0.
    """
    clubs = sorted({t for m in matches for t in team_ids(m)})
    if len(clubs) < 2 or not weighted_cuts:
        return {}
    max_cut = max(b for b, _ in weighted_cuts)
    rounds = 2 * (len(clubs) - 1)
    points = {c: 0 for c in clubs}
    played = {c: 0 for c in clubs}
    by_date: dict[str, list[Match]] = {}
    for m in sorted((x for x in matches if x.played), key=Match.sort_key):
        by_date.setdefault(m.date, []).append(m)

    out: dict[str, float] = {}
    for _, day_matches in sorted(by_date.items()):
        ranked = sorted(points.values(), reverse=True)
        if len(ranked) > max_cut:
            for m in day_matches:
                hid, aid = team_ids(m)
                avg_played = (played.get(hid, 0) + played.get(aid, 0)) / 2.0
                progress = clamp01((avg_played / max(1, rounds) - 0.35) / 0.50)
                if progress > 0.0 and hid in points and aid in points:
                    vh, ch = max(
                        (stakes_pressure(stakes_distance(points[hid], ranked[b - 1], ranked[b]), rounds - played[hid]) * w, b)
                        for b, w in weighted_cuts
                    )
                    va, ca = max(
                        (stakes_pressure(stakes_distance(points[aid], ranked[b - 1], ranked[b]), rounds - played[aid]) * w, b)
                        for b, w in weighted_cuts
                    )
                    avg_p = (vh + va) / 2.0
                    if ch == ca:
                        avg_p *= SIX_POINTER_BONUS
                    out[m.match_id] = clamp01(avg_p * progress)
                else:
                    out[m.match_id] = 0.0
        for m in day_matches:
            hid, aid = team_ids(m)
            played[hid] = played.get(hid, 0) + 1
            played[aid] = played.get(aid, 0) + 1
            if m.home_goals > m.away_goals:
                points[hid] = points.get(hid, 0) + 3
            elif m.home_goals < m.away_goals:
                points[aid] = points.get(aid, 0) + 3
            else:
                points[hid] = points.get(hid, 0) + 1
                points[aid] = points.get(aid, 0) + 1
    return out


def _combine_pair(values: list[float]) -> float:
    """Combine up to two clubs' values as `max + 0.5 * second` so a single-club
    late title/relegation match is not halved against a two-club ceiling."""
    if not values:
        return 0.0
    ordered = sorted(values, reverse=True)
    return ordered[0] + (0.5 * ordered[1] if len(ordered) > 1 else 0.0)


def _tone_weight(entry: dict[str, Any]) -> float:
    return STAKE_TONE_WEIGHT.get(entry.get("band_tone"), 0.70)


def _band_after(entry: dict[str, Any]) -> tuple[float, float, float]:
    """A stake entry's chance of its band after the club's own win, draw and loss."""
    win, loss = entry["p_favourable"], entry["p_unfavourable"]
    if entry.get("band_tone") == "relegation":  # the loss is what brings it closer
        win, loss = loss, win
    draw = entry["p_draw"] if entry.get("p_draw") is not None else entry["p_baseline"]
    return win, draw, loss


def expected_swing(races: list[dict[str, Any]], rivals: list[dict[str, Any]], odds: MatchProbabilities,
                   home_id: str) -> float:
    """How far a match is expected to move the clubs' band chances, weighted by the band: each
    side's biggest race as max + half the other's, times SIX_POINTER_BONUS when both race for one
    band, plus a little for the bands of clubs not playing. `races` are the two sides' stake
    entries and `rivals` the match's `rival_watch` entries. What `tension_score` reads."""
    biggest: dict[str, float] = {}
    bands: dict[str, set[str]] = {}
    for e in races:
        tid, base = e["team_id"], e["p_baseline"]
        chances = (odds.home_win, odds.draw, odds.away_win) if tid == home_id else (odds.away_win, odds.draw, odds.home_win)
        moved = sum(p * abs(after - base) for p, after in zip(chances, _band_after(e))) * _tone_weight(e)
        biggest[tid] = max(biggest.get(tid, 0.0), moved)
        bands.setdefault(tid, set()).add(e.get("band_label", ""))
    total = _combine_pair(list(biggest.values()))
    # Even if the shared band is not either side's biggest (Rosenborg - Molde 2026: Rosenborg's
    # bronze, both's Europe).
    if len(bands) == 2 and set.intersection(*bands.values()):
        total *= SIX_POINTER_BONUS
    covered = set().union(*bands.values())
    others: dict[str, float] = {}
    for e in rivals:
        if e.get("band_label", "") in covered:
            continue
        base = e["p_baseline"]
        moved = sum(p * abs((base if e.get(key) is None else e[key]) - base) for p, key in (
            (odds.home_win, "p_home_win"), (odds.draw, "p_draw"), (odds.away_win, "p_away_win"))) * _tone_weight(e)
        others[e["team_id"]] = max(others.get(e["team_id"], 0.0), moved)
    return total + min(0.08, 0.5 * sum(others.values()))


def _load_eve_stakes(
    data_root: Path,
    slices: list[Any],
    probs_by_mid: dict[str, MatchProbabilities],
    reports_dir: Path | None,
) -> dict[str, tuple[float, float]]:
    """Load exact Monte Carlo `(expected_swing, actual_impact)` per played match from
    precomputed rewound `report-<season>-<date>.json` files on disk: the tone-weighted swing
    `tension_score` reads, uncapped, and what the result did, in [0, 1]."""
    if reports_dir is None or not reports_dir.is_dir():
        return {}
    from elitetracker.pipeline import SEED_SEASON
    from elitetracker.public_ids import id_map

    pub_to_raw = {v: k for k, v in id_map(data_root).items()}

    def norm(x: Any) -> str:
        s = str(x)
        return pub_to_raw.get(s, s)

    by_season: dict[int, list[tuple[str, Match]]] = {}
    for sl in slices:
        if sl.season <= SEED_SEASON:
            continue
        for m in sl.matches:
            if m.played and m.match_id in probs_by_mid:
                by_season.setdefault(sl.season, []).append((sl.league, m))

    out: dict[str, tuple[float, float]] = {}
    for season, items in sorted(by_season.items()):
        prefix = f"report-{season}-"
        avail = sorted(p.name[len(prefix):-5] for p in reports_dir.glob(f"{prefix}*.json"))
        if not avail:
            continue
        by_eve: dict[str, list[tuple[str, Match]]] = {}
        for slug, m in items:
            eve = None
            for d in avail:
                if d < m.date:
                    eve = d
                else:
                    break
            if eve:
                by_eve.setdefault(eve, []).append((slug, m))
        for eve, group in by_eve.items():
            try:
                doc = json.loads((reports_dir / f"{prefix}{eve}.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for slug in ("eliteserien", "obosligaen"):
                sub = [m for s, m in group if s == slug]
                rep_lg = doc.get(slug) if isinstance(doc, dict) else None
                if not sub or not isinstance(rep_lg, dict):
                    continue
                target_mids = {m.match_id for m in sub}
                direct_by_mid: dict[str, list[dict[str, Any]]] = {}
                for e in ((rep_lg.get("next_stakes") or []) + (rep_lg.get("high_stakes") or [])
                          + (rep_lg.get("race_stakes") or []) + (rep_lg.get("medal_stakes") or [])):
                    mid = norm(e["match_id"])
                    if mid in target_mids:
                        direct_by_mid.setdefault(mid, []).append(e)
                swings = {norm(f["match_id"]): f["swing"] for f in rep_lg.get("fixtures") or [] if "swing" in f}
                rw_by_mid: dict[str, list[dict[str, Any]]] = {}
                for e in rep_lg.get("rival_watch") or []:
                    mid = norm(e["match_id"])
                    if mid in target_mids:
                        rw_by_mid.setdefault(mid, []).append(e)

                for m in map(on_pitch, sub):  # what the night did, not the federation's ruling
                    if m is None:
                        continue
                    probs = probs_by_mid[m.match_id]
                    home_id, _ = team_ids(m)
                    outcome = "home_win" if m.home_goals > m.away_goals else "away_win" if m.home_goals < m.away_goals else "draw"
                    per_real: dict[str, float] = {}
                    covered: set[str] = set()
                    races = [{**e, "team_id": norm(e["team_id"])} for e in direct_by_mid.get(m.match_id, [])]
                    rivals = [{**e, "team_id": norm(e["team_id"])} for e in rw_by_mid.get(m.match_id, [])]
                    for e in races:
                        tid = e["team_id"]
                        covered.add(e.get("band_label", ""))
                        after = _band_after(e)
                        won = None if outcome == "draw" else ((outcome == "home_win") == (tid == home_id))
                        p_act = after[1 if won is None else 0 if won else 2]
                        per_real[tid] = max(per_real.get(tid, 0.0), abs(p_act - e["p_baseline"]) * _tone_weight(e))

                    rw_real: dict[str, float] = {}
                    out_key = {"home_win": "p_home_win", "draw": "p_draw", "away_win": "p_away_win"}[outcome]
                    for e in rivals:
                        if e.get("band_label", "") in covered or e.get(out_key) is None:
                            continue
                        rw_real[e["team_id"]] = max(rw_real.get(e["team_id"], 0.0),
                                                    abs(e[out_key] - e["p_baseline"]) * _tone_weight(e))

                    exp_tot = swings.get(m.match_id)
                    if exp_tot is None:  # a report built before its fixtures carried `swing`
                        exp_tot = expected_swing(races, rivals, probs, home_id)
                    real_tot = _combine_pair(list(per_real.values())) + min(0.08, 0.5 * sum(rw_real.values()))
                    out[m.match_id] = (exp_tot, min(1.0, real_tot / IMPACT_SWING))
    return out


def exciting_matches_payload(root: Path | None = None, *, reports_dir: Path | None = None) -> dict[str, Any]:
    """All-time scored matches (`exciting-matches.json`) for Team History and Discover.
    An awarded result stands as it was played (3-3, not 3-0); a walkover is left out.

    Compact row format:
    [match_id, date, season, league_idx, round, home_id, away_id, hg, ag,
     score, home_pos_score, away_pos_score,
     home_xg, away_xg, yellows, reds, shot_swing, dream_goals, derby,
     comeback, home_comeback, away_comeback, goals];
    goals is `goal_timeline`: signed minutes in order, or None.
    """
    from elitetracker.pipeline import (
        LEAGUE_SPECS,
        NORMALIZED_DIR,
        SEED_SEASON,
        bands_for,
        box_gap_table,
        europe_events,
        load_slices,
        medal_bands,
        market_values,
        match_events_table,
        match_extras_table,
        playoff_played,
        raw_shot_table,
        red_table,
        shot_count_table,
        threat_table,
        referee_table,
        seed_ratings,
        shot_table,
        stakes_table,
        touches_table,
    )

    data_root = root or NORMALIZED_DIR
    leagues = ["eliteserien", "obosligaen"]
    league_index = {slug: i for i, slug in enumerate(leagues)}

    slices = load_slices(data_root)
    if not slices:
        return {"leagues": leagues, "teams": {}, "matches": []}
    try:
        seeds = {team_id: seed.rating for team_id, seed in seed_ratings(data_root).items()}
    except FileNotFoundError:
        return {"leagues": leagues, "teams": {}, "matches": []}
    shots = shot_table(data_root)
    values = market_values(data_root)
    stakes = stakes_table(data_root)
    playoffs = playoff_played(data_root)
    box_gaps = box_gap_table(data_root)
    europe = europe_events(data_root)
    touches = touches_table(data_root)
    reds = red_table(data_root)
    refs = referee_table(data_root)
    raw_shots = raw_shot_table(data_root)
    match_extras = match_extras_table(data_root)
    match_events = match_events_table(data_root)
    shot_counts = nifs_shot_counts([sl.matches for sl in slices])

    # Historical table-pressure stakes proxy & (season, league) metadata per match.
    hist_stakes: dict[str, float] = {}
    slice_meta: dict[str, tuple[int, str]] = {}
    left: dict[str, int] = {}
    for sl in slices:
        if sl.season <= SEED_SEASON:
            continue
        spec = LEAGUE_SPECS.get(sl.league)
        n_clubs = len({t for m in sl.matches for t in team_ids(m)})
        bands = bands_for(spec, sl.season, data_root) if spec else ()
        cuts = _weighted_cuts((*bands, *medal_bands(sl.league, bands)), n_clubs)
        hist_stakes.update(_season_stakes_proxy(sl.matches, cuts))
        left.update(matches_left(sl.matches))
        for m in sl.matches:
            if m.played:
                slice_meta[m.match_id] = (sl.season, sl.league)

    # Walk-forward Elo predictions & pre-match ratings across all seasons.
    elo_card = walk_forward(
        slices, seeds, EloConfig(), score_from_season=SEED_SEASON + 1,
        name="elo", shots=shots, stakes=stakes, touches=touches, playoffs=playoffs, europe=europe,
    )
    pre_elo: dict[str, tuple[float, float]] = {}
    tops: dict[str, dict[str, float]] = {}  # match_id -> each league's top_mark on the eve
    for season, season_slices, ratings, played_pairs in replay(slices, seeds, shots=shots, touches=touches, playoffs=playoffs, europe=europe):
        if season <= SEED_SEASON:
            continue
        clubs = {sl.league: {t for m in sl.matches for t in team_ids(m)} for sl in season_slices}

        def marks() -> dict[str, float]:
            return {slug: top_mark(ratings[t] for t in members) for slug, members in clubs.items()}
        latest, day, eve = marks(), None, {}
        for match, (hr, ar) in played_pairs:
            if match.date != day:
                day, eve = match.date, latest
            pre_elo[match.match_id] = (hr, ar)
            tops[match.match_id] = eve
            latest = marks()

    ad = AttackDefence.from_slices(slices, ADConfig(), shots=shots, values=values, reds=reds,
                                   threat=threat_table(data_root), counts=shot_count_table(data_root), europe=europe)
    teams: dict[str, str] = {}
    all_played = sorted((m for s in slices for m in s.matches if m.played), key=Match.sort_key)

    # Pass 1: walk-forward pricing so we have exact pre-match odds & grids for every match.
    priced_items: list[tuple[Match, int, str, Any]] = []
    probs_by_mid: dict[str, MatchProbabilities] = {}
    for match in all_played:
        if match.match_id in elo_card.predictions and match.match_id in slice_meta:
            season, slug = slice_meta[match.match_id]
            priced = match_odds(elo_card.predictions[match.match_id][0], ad, match, stakes=stakes.get(match.match_id, 0.0),
                                box_gap=box_gaps.get(match.match_id))
            played = on_pitch(match)  # an awarded result scores as it was played; a walkover was not
            if played is not None:
                priced_items.append((played, season, slug, priced))
            probs_by_mid[match.match_id] = priced.odds
        ad.observe(match)

    # Load exact Monte Carlo (expected_swing, actual_impact) from rewound eve reports when available.
    mc_stakes = _load_eve_stakes(data_root, slices, probs_by_mid, reports_dir)

    rows: list[list[Any]] = []
    for match, season, slug, priced in priced_items:
        home_id, away_id = team_ids(match)
        teams[home_id] = match.home
        teams[away_id] = match.away

        hr, ar = pre_elo.get(match.match_id, (1500.0, 1500.0))
        quality = LEAGUE_QUALITY_WEIGHT.get(slug, 1.0) * club_quality(hr, ar, tops[match.match_id][slug])
        derby = rivalry(home_id, away_id)

        xg = shots.get(match.match_id)
        xg_pair = (xg[0], xg[1]) if xg else None

        ref_entry = refs.get(match.match_id)
        cards: tuple[int, int, int, int] | None = None
        if ref_entry:
            y = ref_entry.get("yellow") or [0, 0]
            r = ref_entry.get("red") or [0, 0]
            cards = (int(y[0]), int(y[1]), int(r[0]), int(r[1]))

        m_shots = raw_shots.get(match.match_id)
        shot_drama = match_shot_drama(m_shots, xg_pair)
        shot_swing = shot_drama[0] if shot_drama is not None else None
        low_xg_goals = shot_drama[1] if shot_drama is not None else None
        neutral_cb, home_cb, away_cb = (
            comeback_scores(m_shots) if shot_drama is not None and m_shots else (None, None, None)
        )
        last_scorer = _last_goal_scorer(m_shots)
        goal_drama = None
        if shot_drama is None:
            # No shots: the goal order and cards from match_events.json, where known.
            ev_cards, ev_comeback, ev_last = events_inputs(match_events.get(match.match_id))
            if cards is None:
                cards = ev_cards
            if ev_comeback is not None:
                neutral_cb, home_cb, away_cb = ev_comeback
                last_scorer = ev_last
                goal_drama = goal_moment(match_events[match.match_id]["goals"])

        if match.match_id in mc_stakes:
            swing, imp_val = mc_stakes[match.match_id]
        else:
            imp_val = hist_stakes.get(match.match_id, 0.0)
            swing = imp_val * PROXY_SWING
        league_w = LEAGUE_STAKES_WEIGHT.get(slug, 1.0)
        tension = league_w * tension_score(swing, left[match.match_id])
        imp_val *= league_w

        mom_drama = momentum_drama_score(
            (match_extras.get(match.match_id) or {}).get("momentum"),
            shots=m_shots,
            home_goals=match.home_goals,
            away_goals=match.away_goals,
            xg_pair=xg_pair,
        )
        neutral, home_pos, away_pos = score_historical_match(
            match.home_goals,
            match.away_goals,
            priced.odds,
            priced.grid,
            xg_pair=xg_pair,
            impact_val=imp_val,
            quality=quality,
            derby=derby,
            cards=cards,
            shot_swing=shot_swing,
            low_xg_goals=low_xg_goals,
            comeback=neutral_cb,
            home_comeback=home_cb,
            away_comeback=away_cb,
            last_scorer=last_scorer,
            momentum_drama=mom_drama,
            shot_count=shot_counts.get(match.match_id) if shot_drama is None else None,
            goal_drama=goal_drama,
            crowd=match_crowd(match.match_id, season),
            tension=tension,
        )
        rows.append([
            match.match_id,
            match.date,
            season,
            league_index.get(slug, 0),
            match.round,
            home_id,
            away_id,
            match.home_goals,
            match.away_goals,
            neutral,
            home_pos,
            away_pos,
            round(xg_pair[0], 2) if xg_pair else None,
            round(xg_pair[1], 2) if xg_pair else None,
            (cards[0] + cards[1]) if cards is not None else None,
            (cards[2] + cards[3]) if cards is not None else None,
            shot_swing,
            sum(1 for xg in low_xg_goals if xg < DREAM_GOAL_XG) if low_xg_goals is not None else None,
            round(derby, 2),
            round(neutral_cb, 2) if neutral_cb is not None else None,
            round(home_cb, 2) if home_cb is not None else None,
            round(away_cb, 2) if away_cb is not None else None,
            goal_timeline(m_shots if shot_drama is not None else None, match_events.get(match.match_id),
                          match.home_goals, match.away_goals),
        ])

    rows.sort(key=lambda r: (-r[9], r[1] != "", -int(r[1].replace("-", "")) if r[1] else 0, str(r[0])))
    return {"leagues": leagues, "teams": teams, "matches": rows}
