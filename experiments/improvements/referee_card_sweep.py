"""Fine sweep of the expected-cards rate constants (2026-12-04): club half-life and shrink, referee
half-life and shrink. Tuned walk-forward on 2022-2024 (refit per season on earlier ones); the best
setting is then scored on 2025-2026, held out, against the first-pass constants (38/15/60/40).
Model: away + gap + club cards rate + opponent cards drawn + referee rate (log factors)."""
from __future__ import annotations
import itertools, json, math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
D = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
rows = sorted((m for m in D["matches"] if D["leagues"][m[3]] == "eliteserien"), key=lambda m: (m[1], str(m[0])))
SEASON = np.repeat([m[2] for m in rows], 2)
Y = np.array([c for m in rows for c in ((m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0))], float)

def features(ch, cs, rh, rs):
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

def fit(X, y):
    b = np.zeros(X.shape[1]); b[0] = math.log(y.mean())
    for _ in range(50):
        mu = np.exp(X @ b); step = np.linalg.solve((X * mu[:, None]).T @ X + 1e-6 * np.eye(len(b)), X.T @ (y - mu)); b += step
        if np.abs(step).max() < 1e-9: break
    return b

def dev(y, mu): return 2 * (np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y - mu))

def score(X, seasons):
    out = []
    for s in seasons:
        tr, te = SEASON < s, SEASON == s
        b = fit(X[tr], Y[tr]); out.append(dev(Y[te], np.exp(X[te] @ b)))
    return np.concatenate(out)

grid = list(itertools.product([19, 28, 38, 57, 76, 114], [5, 10, 15, 25, 40], [30, 60, 120, 1e9], [10, 20, 40, 80, 160]))
res = []
for g in grid:
    X = features(*g); res.append((score(X, [2022, 2023, 2024]).sum(), g, X))
res.sort(key=lambda r: r[0])
first = next(r for r in res if r[1] == (38, 15, 60, 40))
print(f"tuning 2022-2024, {len(grid)} settings; first pass (38/15/60/40) {first[0]:.1f}")
for d, g, _ in res[:10]: print(f"  club half {g[0]:>4} shrink {g[1]:>3}  ref half {g[2]:>10g} shrink {g[3]:>4}   {d:.1f}  ({d - first[0]:+.1f})")
base_X = np.array([[1, x[1], x[2]] for x in first[2]])
hb, hf, hbase = score(res[0][2], [2025, 2026]), score(first[2], [2025, 2026]), score(base_X, [2025, 2026])
n = len(hb) // 2; pm = lambda d: d.reshape(-1, 2).sum(1)
for name, a, b in (("best vs first pass", hb, hf), ("best vs away+gap", hb, hbase), ("first pass vs away+gap", hf, hbase)):
    d = pm(a) - pm(b); print(f"held out 2025-2026 ({n} matches), {name}: {d.sum():+.1f} (t {d.mean() / (d.std(ddof=1) / math.sqrt(n)):+.2f})")
bb = fit(res[0][2], Y)
print("refit on all seasons with the best setting: " + " ".join(f"{v:.4f}" for v in bb))
