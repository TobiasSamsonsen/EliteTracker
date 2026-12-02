"""Controls for the league-wide home bias in cards (referee_bias.py, H1).

Is it the referee, or something about away sides? Away sides are more often the weaker side, and
weaker sides may make more cynical (cardable) fouls. So: the away-minus-home gap in cards per foul
split by which side was the favourite (the model's expected points), the underdog effect on its own,
the gap by season, the share of referees who show it, and a regression of each side's cards on its
fouls, being away and being the underdog together (Poisson, by iteratively reweighted least squares).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
L, REFS = DATA["leagues"], DATA["referees"]
rows = [m for m in DATA["matches"] if L[m[3]] == "eliteserien" and m[15] and m[16]]


def side(m, home):
    c = (m[11] or 0) + (m[13] or 0) if home else (m[12] or 0) + (m[14] or 0)
    f = m[15] if home else m[16]
    xp_own, xp_opp = (m[9], m[10]) if home else (m[10], m[9])
    return c, f, (xp_own or 0) - (xp_opp or 0)


def gap_stats(ms):
    d = []
    for m in ms:
        hc, hf, _ = side(m, True)
        ac, af, _ = side(m, False)
        d.append(ac / af - hc / hf)
    if len(d) < 3:
        return float("nan"), float("nan"), len(d)
    mu = sum(d) / len(d)
    sd = math.sqrt(sum((x - mu) ** 2 for x in d) / (len(d) - 1))
    return mu, mu / (sd / math.sqrt(len(d))), len(d)


print("Away-minus-home cards per foul (positive: away carded more for the same fouls)")
home_fav = [m for m in rows if (m[9] or 0) - (m[10] or 0) > 0.3]
away_fav = [m for m in rows if (m[10] or 0) - (m[9] or 0) > 0.3]
even = [m for m in rows if abs((m[9] or 0) - (m[10] or 0)) <= 0.3]
for name, ms in (("home side favourite", home_fav), ("evenly matched", even), ("AWAY side favourite", away_fav)):
    mu, z, n = gap_stats(ms)
    print(f"  {name:22s} n {n:4d}  gap {mu:+.4f}  z {z:5.2f}")

print("By season")
for season in sorted({m[2] for m in rows}):
    mu, z, n = gap_stats([m for m in rows if m[2] == season])
    print(f"  {season}  n {n:3d}  gap {mu:+.4f}  z {z:5.2f}")

by_ref = defaultdict(list)
for m in rows:
    by_ref[REFS[m[4]]].append(m)
refs = {k: v for k, v in by_ref.items() if len(v) >= 15}
positive = sum(gap_stats(v)[0] > 0 for v in refs.values())
print(f"Referees with >= 15 matches: {len(refs)}; showing away carded more per foul: {positive}"
      f" (binomial p for that many under a coin flip: "
      f"{sum(math.comb(len(refs), k) for k in range(positive, len(refs) + 1)) / 2 ** len(refs):.4f})")

# Poisson regression: cards ~ log(fouls) + away + underdog (xP gap), per side.
X, y = [], []
for m in rows:
    for home in (True, False):
        c, f, xg = side(m, home)
        X.append([1.0, math.log(f), 0.0 if home else 1.0, -xg])   # -xg: positive when the weaker side
        y.append(c)


def poisson_irls(X, y, iters=25):
    k = len(X[0])
    b = [0.0] * k
    b[0] = math.log(sum(y) / len(y))
    for _ in range(iters):
        XtWX = [[0.0] * k for _ in range(k)]
        XtWz = [0.0] * k
        for xi, yi in zip(X, y):
            eta = sum(bj * xj for bj, xj in zip(b, xi))
            mu = math.exp(eta)
            z = eta + (yi - mu) / mu
            for a in range(k):
                XtWz[a] += xi[a] * mu * z
                for c in range(k):
                    XtWX[a][c] += xi[a] * mu * xi[c]
        # solve XtWX b = XtWz (Gauss-Jordan)
        M = [row[:] + [rhs] for row, rhs in zip(XtWX, XtWz)]
        for i in range(k):
            piv = M[i][i]
            M[i] = [v / piv for v in M[i]]
            for r in range(k):
                if r != i:
                    f = M[r][i]
                    M[r] = [a - f * c for a, c in zip(M[r], M[i])]
        b = [M[i][k] for i in range(k)]
    # covariance = inverse of XtWX at the end
    A = [row[:] + [1.0 if i == j else 0.0 for j in range(k)] for i, row in enumerate(XtWX)]
    for i in range(k):
        piv = A[i][i]
        A[i] = [v / piv for v in A[i]]
        for r in range(k):
            if r != i:
                f = A[r][i]
                A[r] = [a - f * c for a, c in zip(A[r], A[i])]
    se = [math.sqrt(A[i][k + i]) for i in range(k)]
    # overdispersion (Pearson chi2 / df) to widen the standard errors honestly
    chi2 = sum((yi - math.exp(sum(bj * xj for bj, xj in zip(b, xi)))) ** 2 / math.exp(sum(bj * xj for bj, xj in zip(b, xi)))
               for xi, yi in zip(X, y))
    phi = chi2 / (len(y) - k)
    return b, [s * math.sqrt(max(phi, 1.0)) for s in se], phi


b, se, phi = poisson_irls(X, y)
print(f"Poisson regression of a side's cards (n {len(y)} team-matches, dispersion {phi:.2f}):")
for name, bi, si in zip(("intercept", "log fouls", "away side", "underdog (xP gap)"), b, se):
    print(f"  {name:18s} coef {bi:+.4f}  se {si:.4f}  z {bi / si:6.2f}  rate ratio {math.exp(bi):.3f}")
