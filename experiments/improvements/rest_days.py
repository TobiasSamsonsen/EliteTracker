"""Rest days and European weeks, a third time (December 2026), on v9.1 and with this autumn's European matches.

The two tests before it (elo-v12.0's residuals, IMPROVEMENTS.md 1.9 as a term) looked at results. This one adds two
measures with less noise -- xG, and how far the closing line stands from the model's odds, in Elo -- and compares a
European club's tired matches with its own other matches of the season (`+club`), so that a club the model rates wrongly
all year is not read as fatigue.

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/rest_days.py

Reads data/raw/fotmob_other_matches.json (cup and UEFA, to September 2026) and data/europe.json (or EUROPE=path), the
European matches of 2026/27.
"""
from __future__ import annotations

import json
import math
import os
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from elitetracker.model.backtest import shipped_cards
from elitetracker.model.career import team_ids
from elitetracker.model.stakes import STAKES_ELO
from elitetracker.pipeline import (
    NORMALIZED_DIR, lineup_table, load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table,
    stakes_table, threat_table,
)

UEFA = {"clq", "cl", "elq", "el", "eclq", "ecl"}
MAIN = {"cl", "el", "ecl"}
SLICES = load_slices(NORMALIZED_DIR)
PLAYED = sorted(((m, s.league, s.season) for s in SLICES for m in s.matches if m.played), key=lambda r: (r[0].date, r[0].match_id))
INPUTS = dict(shots=shot_table(NORMALIZED_DIR), values=market_values(NORMALIZED_DIR), playoffs=playoff_played(NORMALIZED_DIR),
              reds=red_table(NORMALIZED_DIR), threat=threat_table(NORMALIZED_DIR))
SEEDS = {t: s.rating for t, s in seed_ratings(NORMALIZED_DIR).items()}
STAKES = stakes_table(NORMALIZED_DIR)
LINEUP = lineup_table(NORMALIZED_DIR)


def odds(extra: dict[str, float] | None = None, lineups: bool = True, goals: dict | None = None) -> dict[str, tuple[float, float, float]]:
    """v9.1's walk-forward odds; `extra`: Elo to the home side per match, on the prediction only."""
    table = defaultdict(float, STAKES)
    for more in ([LINEUP] if lineups else []) + ([extra] if extra else []):
        for mid, elo in more.items():
            table[mid] += elo / STAKES_ELO
    _, card = shipped_cards(SLICES, SEEDS, score_from_season=2016, stakes=dict(table), goals=goals, **INPUTS)
    return {mid: (p.home_win, p.draw, p.away_win) for mid, (p, _) in card.predictions.items()}


def calendar() -> dict[str, list[tuple[str, str, bool]]]:
    """club -> [(date, competition, at home)], every match on file."""
    seen: dict[str, dict[str, tuple[str, bool]]] = defaultdict(dict)
    for m, league, _ in PLAYED:
        home, away = team_ids(m)
        seen[home][m.date], seen[away][m.date] = (league, True), (league, False)
    for o in json.loads(Path("data/raw/fotmob_other_matches.json").read_text(encoding="utf-8"))["matches"].values():
        if not o.get("cancelled") and o["utc"][:10] < "2026-12-30":
            seen[str(o["home"])].setdefault(o["utc"][:10], (o["comp"], True))
            seen[str(o["away"])].setdefault(o["utc"][:10], (o["comp"], False))
    for m in json.loads(Path(os.environ.get("EUROPE", "data/europe.json")).read_text(encoding="utf-8"))["matches"]:
        for side in ("home", "away"):
            if m[f"{side}_id"] and m["home_goals"] is not None:
                seen[str(m[f"{side}_id"])].setdefault(m["utc"][:10], (m["comp"], side == "home"))
    return {t: sorted((d, *v) for d, v in days.items()) for t, days in seen.items()}


def features() -> dict[str, dict[str, tuple[float, float]]]:
    """match id -> feature -> (home, away)."""
    cal = calendar()
    days = {t: [d for d, _, _ in rows] for t, rows in cal.items()}
    span: dict[tuple[str, int], tuple[str, str]] = {}
    for t, rows in cal.items():
        for d, comp, _ in rows:
            if comp in UEFA:
                key = (t, int(d[:4]))
                lo, hi = span.get(key, (d, d))
                span[key] = (min(lo, d), max(hi, d))
    out = {}
    for m, _, season in PLAYED:
        if season < 2016:
            continue
        today, sides = date.fromisoformat(m.date), []
        for t in team_ids(m):
            at = bisect_left(days[t], m.date)
            gone = [((today - date.fromisoformat(d)).days, comp, home) for d, comp, home in cal[t][max(0, at - 12):at]]
            to_come = [((date.fromisoformat(d) - today).days, comp, home) for d, comp, home in cal[t][bisect_right(days[t], m.date):][:3]]
            rest = min(14, gone[-1][0]) if gone else 14
            eu = [(n, comp, home) for n, comp, home in gone if comp in UEFA and n <= 4]
            sides.append({
                "club": float((t, season) in span),
                "UEFA 1-4 days before": float(bool(eu)),
                "  3 days or fewer": float(any(n <= 3 for n, _, _ in eu)),
                "  away trip": float(any(not home for _, _, home in eu)),
                "  at home": float(any(home for _, _, home in eu)),
                "  group/league phase": float(any(comp in MAIN for _, comp, _ in eu)),
                "  qualifying": float(any(comp not in MAIN for _, comp, _ in eu)),
                "UEFA 1-4 days after": float(any(comp in UEFA and n <= 4 for n, comp, _ in to_come)),
                "UEFA both sides": float(bool(eu) and any(comp in UEFA and n <= 4 for n, comp, _ in to_come)),
                "cup 1-4 days before": float(any(comp == "cup" and n <= 4 for n, comp, _ in gone)),
                "rest 3 days or fewer": float(rest <= 3),
                "rest 11 days or more": float(rest >= 11),
                "rest days (to 10), per day": float(min(10, rest)),
                "matches last 14 days": float(sum(n <= 14 for n, _, _ in gone)),
                "matches last 30 days": float(sum(n <= 30 for n, _, _ in gone)),
            })
        out[m.match_id] = {k: (sides[0][k], sides[1][k]) for k in sides[0]}
    return out


def elo_of(p) -> float:
    e = min(max(p[0] + 0.5 * p[1], 1e-4), 1 - 1e-4)
    return 400 * math.log10(e / (1 - e))


def fit(y: np.ndarray, *cols: np.ndarray) -> tuple[float, float]:
    """The last column's slope and its robust t (HC1), beside an intercept."""
    x = np.column_stack([np.ones(len(y)), *cols])
    inv = np.linalg.pinv(x.T @ x)
    beta = inv @ x.T @ y
    e = y - x @ beta
    v = inv @ (x.T * e ** 2) @ x @ inv * len(y) / (len(y) - x.shape[1])
    return beta[-1], beta[-1] / math.sqrt(v[-1, -1]) if v[-1, -1] > 0 else 0.0


def losses(p: dict, ids: list[str], y: dict) -> np.ndarray:
    """log loss, Brier, RPS per match."""
    out = []
    for i in ids:
        q, k = p[i], y[i]
        hit = [float(j == k) for j in range(3)]
        out.append((-math.log(q[k]), sum((a - b) ** 2 for a, b in zip(q, hit)),
                    ((q[0] - hit[0]) ** 2 + (q[2] - hit[2]) ** 2) / 2))
    return np.array(out)


def market_size() -> None:
    """The market's own reaction: how much of it the lineup term already has, and what it does to the odds and to a bet."""
    market = json.loads(Path("data/odds_closing.json").read_text(encoding="utf-8"))
    prices = json.loads(Path("data/odds_closing_prices.json").read_text(encoding="utf-8"))
    feats, early, late = features(), odds(lineups=False), odds()
    es = [(m, s) for m, lg, s in PLAYED if lg == "eliteserien" and m.match_id in early]
    y = {m.match_id: 0 if m.home_goals > m.away_goals else 1 if m.home_goals == m.away_goals else 2 for m, _ in es}
    print("\nThe close less the model, Elo to the tired side (beside 'plays in Europe this season'), seasons with lineups (2021 on)")
    for name in ("UEFA 1-4 days before", "UEFA 1-4 days after", "rest 3 days or fewer", "rest days (to 10), per day", "matches last 14 days"):
        ids = [m.match_id for m, s in es if s >= 2021 and m.match_id in market]
        d, c = (np.array([feats[i][k][0] - feats[i][k][1] for i in ids]) for k in (name, "club"))
        cells = [fit(np.array([elo_of(market[i]) - elo_of(p[i]) for i in ids]), c, d) for p in (early, late)]
        print(f"  {name:28} n {len(ids)}  before the lineups {cells[0][0]:+6.1f} ({cells[0][1]:+.1f})   with them {cells[1][0]:+6.1f} ({cells[1][1]:+.1f})")
    print("\nA fixed mark-down for UEFA 1-4 days before, Eliteserien 2016-2026: against v9.1, all matches and those it touches")
    ids = [m.match_id for m, _ in es]
    diff = {i: feats[i]["UEFA 1-4 days before"][0] - feats[i]["UEFA 1-4 days before"][1] for i in ids}
    touched = np.array([diff[i] != 0 for i in ids])
    for g in (-6, -9, -12, -16, -24):
        delta = losses(odds({i: g * v for i, v in diff.items()}), ids, y) - losses(late, ids, y)
        part = delta[touched]
        t = [part[:, k].mean() / (part[:, k].std(ddof=1) / math.sqrt(len(part))) for k in range(3)]
        half = len(part) // 2
        print(f"  {g:+} Elo  LL all {delta[:, 0].mean():+.5f}, touched (n {len(part)}) {part[:, 0].mean():+.5f} (t {t[0]:+.2f}), Brier {part[:, 1].mean():+.5f} ({t[1]:+.2f}), "
              f"RPS {part[:, 2].mean():+.5f} ({t[2]:+.2f}), halves {part[:half, 0].mean():+.5f}/{part[half:, 0].mean():+.5f}")
    print("\nOne unit at the close on the tired side, and on its opponent")
    for label, sign in (("tired side", 1), ("opponent", -1)):
        back = []
        for i in ids:
            if diff[i] and i in prices:
                k = 0 if diff[i] * sign > 0 else 2
                back.append((prices[i][k] if y[i] == k else 0.0) - 1.0)
        back = np.array(back)
        print(f"  {label:11} n {len(back)}  {100 * back.mean():+.1f} % (t {back.mean() / (back.std(ddof=1) / math.sqrt(len(back))):+.2f})")


def main() -> None:
    xg = json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"]
    market = json.loads(Path("data/odds_closing.json").read_text(encoding="utf-8"))
    feats, goals = features(), {}
    early = odds(lineups=False, goals=goals)          # as published in the week before
    late = odds()                                     # with the confirmed XIs
    rows = [(m, lg, s) for m, lg, s in PLAYED if m.match_id in early]
    y = {m.match_id: 0 if m.home_goals > m.away_goals else 1 if m.home_goals == m.away_goals else 2 for m, _, _ in rows}
    share = {i: (1.0, 0.5, 0.0)[k] for i, k in y.items()}
    es = [m for m, lg, _ in rows if lg == "eliteserien"]
    print(f"{len(rows)} matches 2016-2026, {len(es)} in Eliteserien; European calendar to {max(d for r in calendar().values() for d, c, _ in r if c in UEFA)}")

    measures = {
        "points x100": (es, lambda m: 100 * (share[m.match_id] - early[m.match_id][0] - early[m.match_id][1] / 2)),
        "goal diff x100": (es, lambda m: 100 * ((m.home_goals - m.away_goals) - (goals[m.match_id][0] - goals[m.match_id][1]))),
        "xG diff x100": ([m for m in es if m.match_id in xg], lambda m: 100 * ((xg[m.match_id][0] - xg[m.match_id][1]) - (goals[m.match_id][0] - goals[m.match_id][1]))),
        "close - model, Elo": ([m for m in es if m.match_id in market], lambda m: elo_of(market[m.match_id]) - elo_of(early[m.match_id])),
        "points - close x100": ([m for m in es if m.match_id in market], lambda m: 100 * (share[m.match_id] - market[m.match_id][0] - market[m.match_id][1] / 2)),
    }
    names = [k for k in next(iter(feats.values())) if k != "club"]
    print("\nEliteserien: what a side with the feature gets beyond the model (home less away), slope (t); then beside 'plays in Europe this season'")
    print(f"{'':28}{'sides':>6}" + "".join(f"{k + ' n ' + str(len(v[0])):>30}" for k, v in measures.items()))
    for name in names:
        cells = []
        for ms, f in measures.values():
            yv = np.array([f(m) for m in ms])
            d = np.array([feats[m.match_id][name][0] - feats[m.match_id][name][1] for m in ms])
            c = np.array([feats[m.match_id]["club"][0] - feats[m.match_id]["club"][1] for m in ms])
            (b, t), (b2, t2) = fit(yv, d), fit(yv, c, d)
            cells.append(f"{b:+7.1f} ({t:+.1f}) {b2:+7.1f} ({t2:+.1f})")
        print(f"{name:28}{sum(sum(v > 0 for v in feats[m.match_id][name]) for m in es):>6}" + "".join(f"{c:>30}" for c in cells))

    print("\nBy season, UEFA 1-4 days before: close - model in Elo, and points x100")
    for season in range(2016, 2027):
        ids = {m.match_id for m, lg, s in rows if s == season}
        parts = []
        for key in ("close - model, Elo", "points x100"):
            ms, f = measures[key]
            ms = [m for m in ms if m.match_id in ids]
            d = np.array([np.subtract(*feats[m.match_id]["UEFA 1-4 days before"]) for m in ms])
            parts.append(f"{fit(np.array([f(m) for m in ms]), d)[0]:+7.1f} ({fit(np.array([f(m) for m in ms]), d)[1]:+.1f}) of {int(abs(d).sum())}" if abs(d).sum() > 2 else "-")
        print(f"  {season}  " + "   ".join(f"{p:>22}" for p in parts))

    print("\nAs a term on the prediction (Elo to the side with it), walk-forward: each season from 2019 at the size best on 2016 up to it")
    league = {m.match_id: lg for m, lg, _ in rows}
    season_of = {m.match_id: s for m, _, s in rows}
    ids = [m.match_id for m, _, _ in rows]
    for base_name, lineups in (("before the lineups", False), ("with the lineups", True)):
        base = losses(late if lineups else early, ids, y)
        for name, sizes in (("UEFA 1-4 days before", (-45, -30, -15, 15)), ("UEFA 1-4 days after", (-45, -30, -15, 15)),
                            ("  away trip", (-45, -30, -15, 15)), ("rest 3 days or fewer", (-30, -15, 15)),
                            ("rest days (to 10), per day", (-3, 1.5, 3, 5)), ("matches last 14 days", (-15, -8, 8))):
            loss = {0: base}
            for g in sizes:
                extra = {i: g * (feats[i][name][0] - feats[i][name][1]) for i in ids}
                loss[g] = losses(odds(extra, lineups=lineups), ids, y)
            seasons = np.array([season_of[i] for i in ids])
            pick = {s: min(loss, key=lambda g: (loss[g][seasons < s, 0].mean(), g != 0)) for s in range(2019, 2027)}
            chosen = base.copy()
            for s, g in pick.items():
                chosen[seasons == s] = loss[g][seasons == s]
            keep = (seasons >= 2019) & np.array([league[i] == "eliteserien" for i in ids])
            d = (chosen - base)[keep]
            t = [d[:, k].mean() / (d[:, k].std(ddof=1) / math.sqrt(len(d))) if d[:, k].std() else 0.0 for k in range(3)]
            half = len(d) // 2
            best = min(loss, key=lambda g: loss[g][:, 0].mean())
            print(f"  {base_name:19} {name.strip():28} LL {d[:, 0].mean():+.5f} (t {t[0]:+.2f})  Brier {d[:, 1].mean():+.5f} ({t[1]:+.2f})  "
                  f"RPS {d[:, 2].mean():+.5f} ({t[2]:+.2f})  halves {d[:half, 0].mean():+.5f}/{d[half:, 0].mean():+.5f}  "
                  f"picks {' '.join(str(g) for g in pick.values())}; best in-sample {best} ({(loss[best] - base)[:, 0].mean():+.5f})", flush=True)

    market_size()

if __name__ == "__main__":
    main()
