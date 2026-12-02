"""Does the referee's own card rate sharpen the match view's expected cards? (2026-12-02)

The card shows each side's expected cards from home advantage and the strength gap only (base 1.54,
away x1.087, underdog x1.115 per expected point). Out of sample (fit 2020-2024, score 2025-2026): that,
against the same times the referee's card factor (his cards per match over the league's, from matches
before the scored one, shrunk towards 1 as if he had S more league-average matches), for several S.
The referee's rate is recomputed walk-forward inside the test seasons too, as the site would have had it.
Scored by Poisson deviance per side and on the match total (lower is better).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
L, REFS = DATA["leagues"], DATA["referees"]
rows = sorted((m for m in DATA["matches"] if L[m[3]] == "eliteserien"), key=lambda m: m[1])


def cards(m):
    return (m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0)


def fit_tilt(ms):
    """Poisson fit of a side's cards on away and the expected-points gap (Newton steps)."""
    X, y = [], []
    for m in ms:
        gap = (m[9] or 0) - (m[10] or 0)
        hc, ac = cards(m)
        X += [[1, 0, -gap], [1, 1, gap]]
        y += [hc, ac]
    b = [math.log(sum(y) / len(y)), 0.0, 0.0]
    for _ in range(30):
        A = [[0.0] * 3 for _ in range(3)]
        g = [0.0] * 3
        for xi, yi in zip(X, y):
            mu = math.exp(sum(a * c for a, c in zip(b, xi)))
            for i in range(3):
                g[i] += xi[i] * (yi - mu)
                for j in range(3):
                    A[i][j] += xi[i] * mu * xi[j]
        M = [A[i][:] + [g[i]] for i in range(3)]
        for i in range(3):
            p = M[i][i]
            M[i] = [v / p for v in M[i]]
            for r in range(3):
                if r != i:
                    f = M[r][i]
                    M[r] = [a - f * c for a, c in zip(M[r], M[i])]
        b = [b[i] + M[i][3] for i in range(3)]
    return b


fit = [m for m in rows if m[2] <= 2024]
test = [m for m in rows if m[2] >= 2025]
b0, ba, bu = fit_tilt(fit)
print(f"tilt fitted on 2020-2024 ({len(fit)} matches): base {math.exp(b0):.3f}, away x{math.exp(ba):.3f}, underdog x{math.exp(bu):.3f}")


def dev(c, mu):
    return 2 * ((c * math.log(c / mu) if c > 0 else 0.0) - (c - mu))


def score(shrink):
    ref_c, ref_n = defaultdict(float), defaultdict(int)
    tot_c, tot_n = 0.0, 0
    for m in fit:                                   # history before the test seasons
        hc, ac = cards(m)
        ref_c[REFS[m[4]]] += hc + ac; ref_n[REFS[m[4]]] += 1
        tot_c += hc + ac; tot_n += 1
    side_dev = total_dev = 0.0
    for m in test:                                  # walk forward: each match uses only what came before
        ref = REFS[m[4]]
        league = tot_c / tot_n
        factor = 1.0 if shrink is None else ((ref_c[ref] + shrink * league) / (ref_n[ref] + shrink)) / league
        gap = (m[9] or 0) - (m[10] or 0)
        ph = math.exp(b0 - bu * gap) * factor
        pa = math.exp(b0 + ba + bu * gap) * factor
        hc, ac = cards(m)
        side_dev += dev(hc, ph) + dev(ac, pa)
        total_dev += dev(hc + ac, ph + pa)
        ref_c[ref] += hc + ac; ref_n[ref] += 1
        tot_c += hc + ac; tot_n += 1
    return side_dev, total_dev


base_side, base_total = score(None)
print(f"test 2025-2026 ({len(test)} matches), deviance per side / match total (lower is better):")
print(f"  home advantage + strength only          {base_side:8.1f} / {base_total:7.1f}")
for s in (1, 5, 10, 20, 40, 80, 160):
    side, total = score(s)
    print(f"  + referee's card rate, shrink {s:>3}      {side:8.1f} / {total:7.1f}   ({side - base_side:+.1f} / {total - base_total:+.1f})")
