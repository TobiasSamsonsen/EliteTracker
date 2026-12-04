"""Shorter referee half-lives (2026-12-04): the expected-cards deviance against half-life 60, walk-forward
2022-2026 (club 38/15), and the unshrunk display rate's squared error against the next match's total cards (and fouls).
Shipped: REF_DISPLAY_HALF = 25 for the displayed referee rates; the model keeps 60."""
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


seasons = [2022, 2023, 2024, 2025, 2026]
print("model (club 38/15), ref shrink 40 / 10; deviance per side 2022-2026 vs ref half 60, t")
base = {}
for rs in (40, 10):
    ref = score(features(38, 15, 60, rs), seasons)
    for rh in (8, 12, 17, 25, 34, 60, 1e9):
        d = score(features(38, 15, rh, rs), seasons)
        diff = d - ref
        t = diff.sum() / (diff.std(ddof=1) * math.sqrt(len(diff))) if diff.any() else 0
        per = [round(float(diff[np.repeat([m[2] for m in rows], 2)[np.repeat([m[2] for m in rows], 2) >= 2022] == s].sum()), 1) for s in seasons]
        print(f"  shrink {rs:>3} half {rh:>6g}: {d.sum():.1f} ({diff.sum():+.1f}, t {t:+.2f}) by season {per}")

# Display check: his unshrunk decayed rate before each match vs that match's total cards (min 10 prior matches)
print("display rate (unshrunk) vs next match total, matches with 10+ prior for the referee, 2022-2026")
for rh in (8, 12, 17, 25, 34, 60, 1e9):
    rd = 0.5 ** (1 / rh); rv, rw, cnt = {}, {}, {}; se = []; 
    for m in rows:
        r = m[4]; tot = (m[11] or 0)+(m[13] or 0)+(m[12] or 0)+(m[14] or 0)
        if cnt.get(r, 0) >= 10 and m[2] >= 2022: se.append((tot - rv[r]/rw[r])**2)
        rv[r] = rv.get(r, 0)*rd + tot; rw[r] = rw.get(r, 0)*rd + 1; cnt[r] = cnt.get(r, 0) + 1
    print(f"  half {rh:>6g}: MSE {np.mean(se):.4f} over {len(se)}")

print("display rate (unshrunk) vs next match total fouls, matches with fouls and 10+ prior for the referee, 2022-2026")
frows = [m for m in rows if m[15] is not None and m[16] is not None]
for rh in (8, 12, 17, 25, 34, 60, 1e9):
    rd = 0.5 ** (1 / rh); rv, rw, cnt = {}, {}, {}; se = []
    for m in frows:
        r = m[4]; tot = m[15] + m[16]
        if cnt.get(r, 0) >= 10 and m[2] >= 2022: se.append((tot - rv[r]/rw[r])**2)
        rv[r] = rv.get(r, 0)*rd + tot; rw[r] = rw.get(r, 0)*rd + 1; cnt[r] = cnt.get(r, 0) + 1
    print(f"  half {rh:>6g}: fouls MSE {np.mean(se):.3f} over {len(se)}")
