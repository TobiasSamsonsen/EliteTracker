"""Table stakes from what is still possible (December 2026, owner's request).

The shipped pressure (`model.stakes`) counts only points to the nearest line,
P = exp(-max(0, d - 1) / (tau r)): goal difference, goals scored and whether a
move is possible at all never enter. Here each side's pressure is instead the
match's leverage on its line: the chance it finishes on the good side of the
club across the line if it wins this match, minus that chance if it loses,
the largest over the season's lines.

Each remaining match of either club is drawn from the league's own goal
margins (both divisions 2016+, side-neutral), which give points and goal
difference together; level on points the goal difference decides, level on
that the goals scored as they stand now (a coin when level). When the two
clubs meet, the rival's result is the mirror. Impossible and decided lines
come out at 0; 1 point ahead with a big goal-difference cushion lower than 1
point ahead with a big deficit.

    PYTHONPATH=src python experiments/improvements/stakes_possible.py [--table|--fit]
"""
from __future__ import annotations

import functools
import math
import sys
from collections import Counter

import numpy as np

from elitetracker.model.career import team_ids
from elitetracker.model.stakes import STAKES_FROM
from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match

MAX_MARGIN = 6


@functools.cache
def margins() -> np.ndarray:
    """pmf of one club's goal margin in a match, -6..6, side-neutral."""
    from elitetracker.pipeline import load_slices
    count: Counter = Counter()
    for s in load_slices():
        if s.season < 2016:
            continue
        for m in s.matches:
            if m.played:
                d = max(-MAX_MARGIN, min(MAX_MARGIN, m.home_goals - m.away_goals))
                count[d] += 1
                count[-d] += 1
    total = sum(count.values())
    return np.array([count[d] / total for d in range(-MAX_MARGIN, MAX_MARGIN + 1)])


@functools.cache
def future(n: int) -> np.ndarray:
    """Joint pmf of (points, goal difference) over n matches: [3n + 1, 12n + 1]."""
    pmf = margins()
    out = np.zeros((1, 1))
    out[0, 0] = 1.0
    for _ in range(n):
        p, g = out.shape
        nxt = np.zeros((p + 3, g + 2 * MAX_MARGIN))
        for i, d in enumerate(range(-MAX_MARGIN, MAX_MARGIN + 1)):
            pts = 3 if d > 0 else 1 if d == 0 else 0
            nxt[pts:pts + p, i:i + g] += pmf[i] * out
        out = nxt
    return out


@functools.cache
def difference(n_own: int, n_rival: int) -> tuple[np.ndarray, int, int]:
    """pmf of (own - rival) in (points, goal difference) over their own matches,
    with the offsets of 0 points and 0 goals."""
    a, b = future(n_own), future(n_rival)
    # own - rival = own + reversed(rival)
    rb = b[::-1, ::-1]
    out = np.zeros((a.shape[0] + rb.shape[0] - 1, a.shape[1] + rb.shape[1] - 1))
    for i in range(rb.shape[0]):
        for j in np.nonzero(rb[i])[0]:
            out[i:i + a.shape[0], j:j + a.shape[1]] += rb[i, j] * a
    return out, b.shape[0] - 1, a.shape[1] // 2 + b.shape[1] // 2  # 3 n_rival points, 6 (n_own + n_rival) goals


def ahead(points: int, goals: int, scored: int, n_own: int, n_rival: int) -> float:
    if points > 3 * n_rival:
        return 1.0
    if -points > 3 * n_own:
        return 0.0
    return _ahead(points, max(-60, min(60, goals)), (scored > 0) - (scored < 0), n_own, n_rival)


@functools.cache
def _ahead(points: int, goals: int, scored: int, n_own: int, n_rival: int) -> float:
    """P(own finishes ahead of rival) from a margin of `points` and `goals`
    (goal difference) and `scored` (goals scored), with n_own and n_rival
    matches left each."""
    dist, po, go = difference(n_own, n_rival)
    rows = np.arange(dist.shape[0]) - po + points   # final points margin per row
    cols = np.arange(dist.shape[1]) - go + goals    # final goal-difference margin per column
    win_rows = dist[rows > 0].sum()
    level = dist[rows == 0]
    if not level.size:
        return float(win_rows)
    tie = level[0]
    coin = 1.0 if scored > 0 else 0.0 if scored < 0 else 0.5
    return float(win_rows + tie[cols > 0].sum() + coin * tie[cols == 0].sum())


def leverage(points: int, goals: int, scored: int, left_own: int, left_rival: int, direct: bool) -> float:
    """P(ahead | win this match) - P(ahead | lose it): own has `left_own`
    matches left with this one, the rival `left_rival` with its own (and with
    this one, when `direct`: the two meet)."""
    pmf = margins()
    win = pmf[MAX_MARGIN + 1:] / pmf[MAX_MARGIN + 1:].sum()
    loss = pmf[:MAX_MARGIN][::-1] / pmf[:MAX_MARGIN].sum()  # margins -1, -2, ...
    n_own, n_rival = left_own - 1, left_rival - (1 if direct else 0)
    if n_own < 0 or n_rival < 0:
        return 0.0
    # Win by k: +3 points, +k goal difference and about +k goals scored; meeting
    # the rival, its loss moves the gap twice (and -3 for it on a loss).
    gain, swing = (3, 2) if direct else (3, 1)
    drop = -3 if direct else 0
    pw = sum(w * ahead(points + gain, goals + swing * k, scored + k, n_own, n_rival)
             for k, w in enumerate(win, start=1))
    pl = sum(w * ahead(points + drop, goals - swing * k, scored - (k if direct else 0), n_own, n_rival)
             for k, w in enumerate(loss, start=1))
    return pw - pl


KIND = "leverage"


def chance(points: int, goals: int, scored: int, left_own: int, left_rival: int, direct: bool) -> float:
    """P(own ends ahead of the rival), this match included."""
    if not direct:
        return ahead(points, goals, scored, left_own, left_rival)
    pmf = margins()
    total = 0.0
    for i, k in enumerate(range(-MAX_MARGIN, MAX_MARGIN + 1)):
        step = 3 if k > 0 else 0 if k == 0 else -3
        total += pmf[i] * ahead(points + step, goals + 2 * k, scored + k, left_own - 1, left_rival - 1)
    return total


def uncertainty(points: int, goals: int, scored: int, left_own: int, left_rival: int, direct: bool) -> float:
    """4 p (1 - p): 1 for a coin flip, 0 when decided or out of reach."""
    if left_own < 1 or left_rival < (1 if direct else 0):
        return 0.0
    p = chance(points, goals, scored, left_own, left_rival, direct)
    return 4 * p * (1 - p)


def club_pressures(table: list, lines: tuple[int, ...], rounds: int, opponent: dict[str, str] | None = None
                   ) -> dict[str, float]:
    """Each club's leverage over the lines from a ranked table (`table_from_matches`)."""
    pos = {row.team_id: i + 1 for i, row in enumerate(table)}
    out = {}
    for row in table:
        best = 0.0
        here = pos[row.team_id]
        for b in lines:
            if b >= len(table):
                continue
            rival = table[b] if here <= b else table[b - 1]  # the first club across
            pts = row.points - rival.points
            gd = row.goal_difference - rival.goal_difference
            gf = row.goals_for - rival.goals_for
            direct = bool(opponent) and opponent.get(row.team_id) == rival.team_id
            lev = (leverage if KIND == "leverage" else uncertainty)(pts, gd, gf, rounds - row.played, rounds - rival.played, direct)
            best = max(best, lev)
        out[row.team_id] = best
    return out


def season_gaps(matches: list[Match], cuts: tuple[int, ...]) -> dict[str, float]:
    """As `model.stakes.season_gaps`, with the leverage as each side's pressure."""
    rounds = 2 * (len({t for m in matches for t in team_ids(m)}) - 1)
    played = sorted((m for m in matches if m.played), key=Match.sort_key)
    out: dict[str, float] = {}
    for day in sorted({m.date for m in played}):
        table = table_from_matches([m for m in played if m.date < day])
        if not cuts or len(table) <= max(cuts):
            continue
        done = {row.team_id: row.played for row in table}
        todays = [m for m in played if m.date == day]
        todays = [m for m in todays if all(t in done for t in team_ids(m))
                  and min(done[t] for t in team_ids(m)) >= STAKES_FROM]
        if not todays:
            continue
        opp = {}
        for m in todays:
            h, a = team_ids(m)
            opp[h], opp[a] = a, h
        pr = club_pressures(table, cuts, rounds, opp)
        for m in todays:
            h, a = team_ids(m)
            out[m.match_id] = pr[h] - pr[a]
    return out


def stakes_new() -> dict[str, float]:
    from elitetracker.pipeline import load_slices, stakes_lines
    out: dict[str, float] = {}
    for s in load_slices():
        out.update(season_gaps(s.matches, stakes_lines(s.league, s.season, s.matches)))
    return out


def show_table() -> None:
    from elitetracker.model import stakes as S
    from elitetracker.pipeline import load_slices, stakes_lines
    print("examples, 1 match left each, not meeting: leverage / uncertainty")
    for pts, gd, gf, label in ((1, 10, 5, "1 pt ahead, GD +10"), (1, -20, -5, "1 pt ahead, GD -20"),
                               (-1, 10, 5, "1 pt behind, GD +10"), (-1, -20, -5, "1 pt behind, GD -20"),
                               (-3, -3, 2, "3 behind, GD -3, more goals (Viking)"), (-3, -20, -5, "3 behind, GD -20"),
                               (-4, 0, 0, "4 behind (impossible)"), (0, 0, 0, "level"), (2, 0, 0, "2 ahead")):
        print(f"  {label:38} {leverage(pts, gd, gf, 1, 1, False):.3f} / {uncertainty(pts, gd, gf, 1, 1, False):.3f}  (shipped {S.pressure(abs(pts) if pts else 0, 1):.2f})")
    for sl in load_slices():
        if sl.season != 2026 or sl.league != "eliteserien":
            continue
        ms = sl.matches
        lines = stakes_lines(sl.league, sl.season, ms)
        table = table_from_matches([m for m in ms if m.played])
        rounds = 2 * (len(table) - 1)
        opp = {}
        for m in ms:
            if not m.played:
                h, a = team_ids(m)
                opp[h], opp[a] = a, h
        pr = club_pressures(table, lines, rounds, opp)
        old = S.fixture_gaps(ms, lines)
        print(f"\n{sl.league} 2026, the last round:")
        for row in table:
            print(f"  {row.team[:16]:16} {row.points:3}p GD {row.goal_difference:+4} GF {row.goals_for:3}  pressure {pr[row.team_id]:.2f}")
        for m in ms:
            if not m.played:
                h, a = team_ids(m)
                print(f"  {m.home} - {m.away}: new gap {pr[h] - pr[a]:+.2f}, shipped {old.get(m.match_id, 0):+.2f}")


def fit() -> None:
    """Both forms and the shipped one, each scaled by k (Elo and the goals
    model together, the shipped 30 : 0.05), against the term off: all 2016+,
    the run-in, the last two rounds, and a walk-forward over k."""
    global KIND
    from elitetracker.model.backtest import paired, restrict, shipped_cards
    from elitetracker.pipeline import (load_slices, market_values, playoff_played, red_table, seed_ratings,
                                       shot_table, stakes_table, threat_table)
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    forms = {"shipped": stakes_table()}
    for KIND in ("leverage", "uncertainty"):
        forms[KIND] = stakes_new()
    _, off = shipped_cards(slices, seeds, stakes={}, **kw)
    meta = {m.match_id: (s.league, s.season, m) for s in slices for m in s.matches if m.played}
    rounds = {(s.league, s.season): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1)
              for s in slices}
    run_in = {m for g in forms.values() for m, v in g.items() if abs(v) > 1e-9 and m in off.losses}
    last2 = {m for m in run_in if rounds[meta[m][:2]] - (meta[m][2].round or 0) + 1 <= 2}
    seasons = sorted({meta[m][1] for m in off.losses})
    print(f"run-in matches with a gap in any form: {len(run_in)}; last two rounds {len(last2)}")
    cards = {}
    for name, gaps in forms.items():
        for k in (0.5, 1.0, 1.5, 2.0, 3.0):
            _, card = shipped_cards(slices, seeds, stakes={m: k * g for m, g in gaps.items()}, **kw)
            cards[name, k] = card
            a = paired(card, off)
            b = paired(restrict(card, run_in), restrict(off, run_in))
            c = paired(restrict(card, last2), restrict(off, last2))
            print(f"  {name:11} k {k:.1f}: all {a[1]:+.5f} (t {a[2]:+.2f})  run-in {b[1]:+.5f} (t {b[2]:+.2f})"
                  f"  last two {c[1]:+.5f} (t {c[2]:+.2f})", flush=True)
    by_season = {s_: [m for m in off.losses if meta[m][1] == s_] for s_ in seasons}
    print("walk-forward (k picked on the seasons before; 2019+), against the term off:")
    for name in forms:
        diffs = []
        picks = []
        for s_ in seasons:
            if s_ < 2019:
                continue
            past = [m for t in seasons if t < s_ for m in by_season[t]]
            best = min((0.5, 1.0, 1.5, 2.0, 3.0), key=lambda k: sum(cards[name, k].losses[m] for m in past))
            picks.append(best)
            diffs += [cards[name, best].losses[m] - off.losses[m] for m in by_season[s_]]
        d = np.array(diffs)
        print(f"  {name:11} {d.mean():+.5f} (t {d.mean() / (d.std(ddof=1) / math.sqrt(len(d))):+.2f})  picks {picks}")
    for k in (1.0, 2.0):
        for name in ("leverage", "uncertainty"):
            n, diff, t = paired(cards[name, k], cards["shipped", 1.0])
            print(f"  {name} k {k} against shipped: {diff:+.5f} (t {t:+.2f})")


if __name__ == "__main__":
    if "--table" in sys.argv:
        show_table()
        KIND = "uncertainty"
        show_table()
    if "--fit" in sys.argv:
        fit()
