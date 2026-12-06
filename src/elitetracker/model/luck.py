"""Shot-by-shot (WPA) luck for the Explore Luck table.

Each shot's luck is `(goal - xG) * delta_EP`, where `delta_EP` is how much a
goal at that minute and score difference moves each side's expected points
under a Poisson clock at the match's own (optionally finishing-scaled) xG rates.
See PROJECT_STATUS.md, "Luck: which signals take out the skill".

Display-only: nothing in the rating model or season simulation reads this.
"""

from __future__ import annotations

import functools
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from elitetracker.pipeline import NORMALIZED_DIR, load_slices, shot_table
from elitetracker.sources.fotmob import SHOTS_PATH, load_shots

LUCK_FINISHING = 0.5
T_END = 98          # 45 + 3 first-half stoppage + 45 + 5 second-half stoppage
D_MAX = 10
MAX_SHOT_XG = 0.97
SWING_THRESHOLD = 0.45
MAX_MATCH_SWINGS = 3


def shot_clock(shots: list[list[Any]]) -> list[float]:
    """Map each shot's minute onto a 0..T_END clock, spreading FotMob's lumped
    minute 45 and 90+ stoppage-time shots over 3 and 6 minutes in listed order."""
    n45 = sum(1 for s in shots if s[0] == 45)
    n90 = sum(1 for s in shots if s[0] >= 90)
    j45 = j90 = 0
    out: list[float] = []
    for s in shots:
        m = s[0]
        if m < 45:
            out.append(float(m))
        elif m == 45:
            out.append(45.0 + 3.0 * (j45 + 0.5) / n45)
            j45 += 1
        elif m < 90:
            out.append(float(m) + 2.0)
        else:
            out.append(92.0 + 6.0 * (j90 + 0.5) / n90)
            j90 += 1
    return out


@functools.lru_cache(maxsize=4096)
def _ep_tables_cached(lh_key: float, la_key: float) -> tuple[np.ndarray, np.ndarray]:
    d = np.arange(-D_MAX, D_MAX + 1)
    vh = np.zeros((T_END + 1, len(d)))
    va = np.zeros((T_END + 1, len(d)))
    vh[T_END] = np.where(d > 0, 3.0, np.where(d == 0, 1.0, 0.0))
    va[T_END] = np.where(d < 0, 3.0, np.where(d == 0, 1.0, 0.0))
    ph = 1.0 - math.exp(-lh_key / T_END)
    pa = 1.0 - math.exp(-la_key / T_END)
    up, down = ph * (1.0 - pa), pa * (1.0 - ph)
    stay = 1.0 - up - down
    for t in range(T_END - 1, -1, -1):
        for v in (vh, va):
            nxt = v[t + 1]
            v[t] = up * np.append(nxt[1:], nxt[-1]) + down * np.insert(nxt[:-1], 0, nxt[0]) + stay * nxt
    return vh, va


def ep_tables(lh: float, la: float) -> tuple[np.ndarray, np.ndarray]:
    """Home and away expected points at minute t (row) and home goal difference d
    (column d + D_MAX) under a Poisson clock at (lh, la) over T_END minutes."""
    return _ep_tables_cached(round(max(0.0, float(lh)), 6), round(max(0.0, float(la)), 6))


def _ep_tables_batch(lh: np.ndarray, la: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised DP over N (lh, la) rate pairs at once: returns `(vh, va)` of
    shape `(N, T_END + 1, 2 * D_MAX + 1)`."""
    n = len(lh)
    d = np.arange(-D_MAX, D_MAX + 1)
    width = len(d)
    vh = np.empty((n, T_END + 1, width), dtype=float)
    va = np.empty((n, T_END + 1, width), dtype=float)
    vh[:, T_END] = np.where(d > 0, 3.0, np.where(d == 0, 1.0, 0.0))
    va[:, T_END] = np.where(d < 0, 3.0, np.where(d == 0, 1.0, 0.0))
    lh_c = np.maximum(0.0, np.asarray(lh, dtype=float))
    la_c = np.maximum(0.0, np.asarray(la, dtype=float))
    ph = (1.0 - np.exp(-lh_c / T_END))[:, None]
    pa = (1.0 - np.exp(-la_c / T_END))[:, None]
    up = ph * (1.0 - pa)
    down = pa * (1.0 - ph)
    stay = 1.0 - up - down
    up0, down0, stay0 = up[:, 0], down[:, 0], stay[:, 0]
    for t in range(T_END - 1, -1, -1):
        for v in (vh, va):
            nxt = v[:, t + 1]
            v[:, t, 1:-1] = up * nxt[:, 2:] + down * nxt[:, :-2] + stay * nxt[:, 1:-1]
            v[:, t, 0] = up0 * nxt[:, 1] + (down0 + stay0) * nxt[:, 0]
            v[:, t, -1] = (up0 + stay0) * nxt[:, -1] + down0 * nxt[:, -2]
    return vh, va


def _wpa_run(
    shots: list[list[Any]],
    home_xg: float,
    away_xg: float,
    scale: tuple[float, float] = (1.0, 1.0),
    tables: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[float, float, list[list[Any]]]:
    """Run the shot-by-shot WPA clock and return `(usual_h, usual_a, swings)`.

    Each notable swing is `[minute, beneficiary_side, xg, goal, own_goal, swing]`
    (beneficiary_side 0 home, 1 away) for shots with `|swing| >= SWING_THRESHOLD`,
    capped at `MAX_MATCH_SWINGS` largest by magnitude.
    """
    vh, va = tables if tables is not None else ep_tables(home_xg * scale[0], away_xg * scale[1])
    times = shot_clock(shots)
    d = 0
    luck_h = 0.0
    luck_a = 0.0
    swings: list[list[Any]] = []
    for s, t in zip(shots, times):
        minute, side, xg, goal, own_goal = s
        if own_goal:
            if not goal:
                continue
            beneficiary_home = (side == 1)
            x = 0.0
        else:
            beneficiary_home = (side == 0)
            x = min(float(xg) * scale[side], MAX_SHOT_XG)
        step = 1 if beneficiary_home else -1
        ti = min(max(int(t), 0), T_END - 1)
        col = min(max(d, -D_MAX + 1), D_MAX - 1) + D_MAX
        dh = float(vh[ti, col + step] - vh[ti, col])
        da = float(va[ti, col + step] - va[ti, col])
        luck_h += (goal - x) * dh
        luck_a += (goal - x) * da
        sw = (goal - x) * (dh if beneficiary_home else da)
        if abs(sw) >= SWING_THRESHOLD:
            swings.append([
                int(minute),
                0 if beneficiary_home else 1,
                round(float(xg), 2),
                int(goal),
                int(own_goal),
                round(sw, 2),
            ])
        if goal:
            d += step
    pitch_h = 3.0 if d > 0 else (1.0 if d == 0 else 0.0)
    pitch_a = 3.0 if d < 0 else (1.0 if d == 0 else 0.0)
    swings.sort(key=lambda item: -abs(item[5]))
    return pitch_h - luck_h, pitch_a - luck_a, swings[:MAX_MATCH_SWINGS]


def wpa_usual_points(
    shots: list[list[Any]],
    home_xg: float,
    away_xg: float,
    scale: tuple[float, float] = (1.0, 1.0),
) -> tuple[float, float]:
    """(home, away) shot-by-shot usual points for one match.

    Each shot is `[minute, side, xg, goal, own_goal]` (side 0 home, 1 away).
    Usual points are `pitch_points - wpa_luck`, where `pitch_points` come from
    the shot sequence's own final goal difference `d` — so an administratively
    awarded result (like 4695581, 3-3 on the pitch -> 3-0 awarded) keeps valid
    on-pitch usual points while `official_points - usual_points` reflects the
    awarded points swing.
    """
    usual_h, usual_a, _ = _wpa_run(shots, home_xg, away_xg, scale)
    return usual_h, usual_a


def luck_shots_payload(root: Path = NORMALIZED_DIR) -> dict[str, Any]:
    """Precomputed shot-by-shot usual points for every Eliteserien match with
    shots and xG: `{"matches": {match_id: [plain_h, plain_a, scaled_h, scaled_a]}}`.

    Emitting both unscaled (`plain`) and finishing-scaled (`scaled`) values
    keeps `form = scaled - plain` purely equal to last season's finishing in
    `explore-luck.js`.
    """
    xg_table = shot_table(root)
    shots_path = Path(root).parent / SHOTS_PATH.name
    shots_map = load_shots(shots_path).get("matches", {})
    if not shots_map or not xg_table:
        return {"matches": {}, "swings": {}}

    slices = [s for s in load_slices(root) if s.league == "eliteserien"]
    # Per-season division-relative finishing: log(goals / xg) - log(div_goals / div_xg),
    # matching explore-luck.js `luckChances`.
    finishing: dict[int, dict[str, float]] = {}
    for s in slices:
        clubs: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        div_g = 0.0
        div_xg = 0.0
        for m in s.matches:
            if not m.played or m.home_goals is None or m.match_id not in xg_table:
                continue
            h_xg, a_xg = xg_table[m.match_id][0], xg_table[m.match_id][1]
            for tid, g, x in ((m.home_id, m.home_goals, h_xg), (m.away_id, m.away_goals, a_xg)):
                clubs[tid][0] += g
                clubs[tid][1] += x
                div_g += g
                div_xg += x
        if div_g > 0 and div_xg > 0:
            div_log = math.log(div_g / div_xg)
            finishing[s.season] = {
                tid: math.log(g / x) - div_log
                for tid, (g, x) in clubs.items()
                if g > 0 and x > 0
            }

    items: list[tuple[str, list[list[Any]], float, float, float, float]] = []
    for s in slices:
        last = finishing.get(s.season - 1, {})
        for m in s.matches:
            if not m.played or m.home_goals is None:
                continue
            xg_vals = xg_table.get(m.match_id)
            match_shots = shots_map.get(m.match_id)
            if not xg_vals or not match_shots:
                continue
            h_xg, a_xg = float(xg_vals[0]), float(xg_vals[1])
            sc_h = math.exp(LUCK_FINISHING * last.get(m.home_id, 0.0))
            sc_a = math.exp(LUCK_FINISHING * last.get(m.away_id, 0.0))
            items.append((m.match_id, match_shots, h_xg, a_xg, sc_h, sc_a))

    if not items:
        return {"matches": {}, "swings": {}}

    n = len(items)
    lh_all = np.array([it[2] for it in items] + [it[2] * it[4] for it in items], dtype=float)
    la_all = np.array([it[3] for it in items] + [it[3] * it[5] for it in items], dtype=float)
    vh_all, va_all = _ep_tables_batch(lh_all, la_all)

    out: dict[str, list[float]] = {}
    swings_out: dict[str, list[list[Any]]] = {}
    for i, (match_id, match_shots, h_xg, a_xg, sc_h, sc_a) in enumerate(items):
        plain_h, plain_a, _ = _wpa_run(match_shots, h_xg, a_xg, (1.0, 1.0), tables=(vh_all[i], va_all[i]))
        scaled_h, scaled_a, swings = _wpa_run(
            match_shots, h_xg, a_xg, (sc_h, sc_a), tables=(vh_all[n + i], va_all[n + i]),
        )
        out[match_id] = [
            round(plain_h, 4), round(plain_a, 4),
            round(scaled_h, 4), round(scaled_a, 4),
        ]
        if swings:
            swings_out[match_id] = swings
    return {"matches": out, "swings": swings_out}
