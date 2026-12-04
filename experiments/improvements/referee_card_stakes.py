"""Do table stakes add to the expected-cards model? (2026-12-04)

On top of the shipped expected cards (club cards + opponent cards drawn + referee + away + gap, constants
38/15/60/40), walk-forward refit per season, scored 2022-2026 (Eliteserien). Standings are rebuilt from the
referee rows before each match day (1,599 of 1,656 matches: a few missing results shift a table slightly).
Boundaries that matter: 1/2 (title), 3/4 (Europe), 13/14 (play-off), 14/15 (relegation). A club's gap to a
boundary is how many points it is above it (if inside) or below it (if outside), against what is left
(3 x remaining matches). Terms tried, one at a time and per side:
  progress      share of the season played (cards rise late?)
  live          club within reach of a boundary: min |gap| <= 3 x remaining / 3 (a third of the points left)
  dead          club cannot cross or be caught at any boundary (min |gap| > 3 x remaining)
  pressure      exp(-min |gap| / (remaining + 1)), continuous
  opp live/dead/pressure  the same for the opponent
  six-pointer   both clubs live at the same boundary and within 3 points of each other
"""
from __future__ import annotations
import json, math
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
D = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
rows = sorted((m for m in D["matches"] if D["leagues"][m[3]] == "eliteserien"), key=lambda m: (m[1], str(m[0])))
SEASON = np.repeat([m[2] for m in rows], 2)
Y = np.array([c for m in rows for c in ((m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0))], float)
BOUNDS, ROUNDS = (1, 3, 13, 14), 30

def base_features(ch=38, cs=15, rh=60, rs=40):
    cd, rd = 0.5 ** (1 / ch), 0.5 ** (1 / rh)
    cv, cw, dv, dw, rv, rw = {}, {}, {}, {}, {}, {}
    tot = n = 0; X = []
    for m in rows:
        lc = tot / n if n else 1.6
        h, a, r = str(m[5]), str(m[6]), m[4]
        gap = (m[9] or 0) - (m[10] or 0)
        hc, ac = (m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0)
        rate = lambda v, w, k, p, s: (v.get(k, 0) + s * p) / (w.get(k, 0) + s)
        lr = math.log(rate(rv, rw, r, 2 * lc, rs) / (2 * lc))
        for club, opp, aw, und in ((h, a, 0, -gap), (a, h, 1, gap)):
            X.append([1, aw, und, math.log(rate(cv, cw, club, lc, cs) / lc), math.log(rate(dv, dw, opp, lc, cs) / lc), lr])
        for club, own, drawn in ((h, hc, ac), (a, ac, hc)):
            cv[club] = cv.get(club, 0) * cd + own; cw[club] = cw.get(club, 0) * cd + 1
            dv[club] = dv.get(club, 0) * cd + drawn; dw[club] = dw.get(club, 0) * cd + 1
        rv[r] = rv.get(r, 0) * rd + hc + ac; rw[r] = rw.get(r, 0) * rd + 1
        tot += hc + ac; n += 2
    return np.array(X)

def stake_features():
    """Per side: progress, live, dead, pressure, opp live, opp dead, opp pressure, six-pointer."""
    out = []
    pts, gd, played = defaultdict(int), defaultdict(int), defaultdict(int)
    season = None; day_table = None; day = None
    clubs_by_season = defaultdict(set)
    for m in rows: clubs_by_season[m[2]] |= {str(m[5]), str(m[6])}
    for m in rows:
        if m[2] != season:
            season = m[2]; pts.clear(); gd.clear(); played.clear(); day = None
        if m[1] != day:          # table as of the start of this day
            day = m[1]
            clubs = clubs_by_season[season]
            order = sorted(clubs, key=lambda c: (-pts[c], -gd[c]))
            pos = {c: i + 1 for i, c in enumerate(order)}
            at = {i + 1: pts[c] for i, c in enumerate(order)}
        h, a = str(m[5]), str(m[6])
        def info(c):
            rem = max(ROUNDS - played[c], 0); reach = 3 * rem
            gaps = []
            for k in BOUNDS:
                g = pts[c] - at[k + 1] if pos[c] <= k else at[k] - pts[c]
                gaps.append((abs(g), k))
            g, k = min(gaps)
            return dict(rem=rem, live=float(g <= reach / 3), dead=float(g > reach), pressure=math.exp(-g / (rem + 1)), k=k, g=g)
        ih, ia = info(h), info(a)
        six = float(ih["live"] and ia["live"] and ih["k"] == ia["k"] and abs(pts[h] - pts[a]) <= 3)
        prog = (played[h] + played[a]) / (2 * ROUNDS)
        for me, op in ((ih, ia), (ia, ih)):
            out.append([prog, me["live"], me["dead"], me["pressure"], op["live"], op["dead"], op["pressure"], six])
        hg, ag = m[7], m[8]
        if hg is not None and ag is not None:
            pts[h] += 3 if hg > ag else 1 if hg == ag else 0
            pts[a] += 3 if ag > hg else 1 if hg == ag else 0
            gd[h] += hg - ag; gd[a] += ag - hg
        played[h] += 1; played[a] += 1
    return np.array(out)

def fit(X, y):
    b = np.zeros(X.shape[1]); b[0] = math.log(y.mean())
    for _ in range(60):
        mu = np.exp(X @ b); step = np.linalg.solve((X * mu[:, None]).T @ X + 1e-6 * np.eye(len(b)), X.T @ (y - mu)); b += step
        if np.abs(step).max() < 1e-9: break
    return b

def dev(y, mu): return 2 * (np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y - mu))

def score(X, seasons):
    out, coefs = [], None
    for s in seasons:
        tr, te = SEASON < s, SEASON == s
        b = fit(X[tr], Y[tr]); out.append(dev(Y[te], np.exp(X[te] @ b))); coefs = b
    return np.concatenate(out), coefs

XB, S = base_features(), stake_features()
TEST = [2022, 2023, 2024, 2025, 2026]
ss = SEASON[np.isin(SEASON, TEST)][::2]
base, _ = score(XB, TEST); bm = base.reshape(-1, 2).sum(1)
names = ["progress", "live", "dead", "pressure", "opp live", "opp dead", "opp pressure", "six-pointer"]
print(f"shipped expected cards, scored 2022-2026 ({len(bm)} matches): deviance {base.sum():.1f}")
print(f"share of sides: live {S[:, 1].mean():.2f}, dead {S[:, 2].mean():.2f}, six-pointer matches {S[::2, 7].mean():.2f}")
print(f"{'term':28s} {'d':>7s} {'t':>6s}  coef (last fit)   " + " ".join(f"{s:>6d}" for s in TEST))
sets = [[i] for i in range(8)] + [[1, 4], [2, 5], [3, 6], [1, 4, 7], [0, 2, 5]]
for cols in sets:
    X = np.hstack([XB, S[:, cols]])
    dv_, b = score(X, TEST); d = dv_.reshape(-1, 2).sum(1) - bm
    t = d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))
    print(f"{' + '.join(names[c] for c in cols):28s} {d.sum():+7.1f} {t:+6.2f}  " + " ".join(f"{v:+.3f}" for v in b[6:]).ljust(16)
          + " " + " ".join(f"{d[ss == s].sum():+6.1f}" for s in TEST))
