"""Can a side's cards be predicted from the referee's rate AND the teams' own stats? (2026-12-04)

Walk-forward re-test of referee_card_forecast.py / referee_card_rate.py, which used a static club
rate (fit seasons only) and the referee's rate on top of strength alone. Here every rate is built
from matches strictly before the scored one (exponentially decayed, shrunk to the league), and the
terms are combined in one Poisson regression, refitted before each scored season on all earlier ones:
  log mu = b0 + a*away + u*gap + c1*log(club cards rate) + c2*log(opponent's cards-drawn rate)
           + c3*log(club fouls rate) + c4*log(opponent fouls-drawn rate) + r*log(referee rate)
Each term enters as a log factor relative to the league, so a coefficient of 1 means "take the
rate at face value" and 0 means "ignore it". Scored 2022-2026, Poisson deviance per side and per
match total, paired against the shipped base (away + gap), t from per-match differences.
"""
from __future__ import annotations
import json, math, sys
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
D = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
L = D["leagues"]
LEAGUE = sys.argv[2] if len(sys.argv) > 2 else "eliteserien"
rows = sorted((m for m in D["matches"] if L[m[3]] == LEAGUE), key=lambda m: m[1])
HALF = float(sys.argv[1]) if len(sys.argv) > 1 else 38.0   # decay half-life in a club's matches
S_CLUB, S_REF = 15.0, 40.0                                   # shrink, in league-average matches

def cards(m): return (m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0)
def fouls(m): return m[15], m[16]

class Rate:
    """Decayed sum and weight per key."""
    def __init__(s): s.v, s.w = defaultdict(float), defaultdict(float)
    def add(s, k, x, d):
        s.v[k] = s.v[k] * d + x; s.w[k] = s.w[k] * d + 1
    def get(s, k, prior, shrink): return (s.v[k] + shrink * prior) / (s.w[k] + shrink)

dec = 0.5 ** (1 / HALF)
cc, cd, fc, fd, rr = Rate(), Rate(), Rate(), Rate(), Rate()
lc_s = lf_s = n_s = 0.0            # league running totals (per side)
feats = []                         # per match: (season, [X_home, X_away], [y_home, y_away])
for m in rows:
    lc = lc_s / n_s if n_s else 1.6
    lf = lf_s / n_s if n_s else 11.0
    h, a, ref = str(m[5]), str(m[6]), m[4]
    gap = (m[9] or 0) - (m[10] or 0)
    hc, ac = cards(m); hf, af = fouls(m)
    refr = rr.get(ref, 2 * lc, S_REF) / (2 * lc)
    X, Y = [], []
    for club, opp, away, und, y in ((h, a, 0, -gap, hc), (a, h, 1, gap, ac)):
        X.append([1, away, und,
                  math.log(cc.get(club, lc, S_CLUB) / lc),
                  math.log(cd.get(opp, lc, S_CLUB) / lc),
                  math.log(fc.get(club, lf, S_CLUB) / lf),
                  math.log(fd.get(opp, lf, S_CLUB) / lf),
                  math.log(refr)])
        Y.append(y)
    feats.append((m[2], X, Y))
    # update after the match
    cc.add(h, hc, dec); cc.add(a, ac, dec); cd.add(h, ac, dec); cd.add(a, hc, dec)
    rr.add(ref, hc + ac, 0.5 ** (1 / 60))
    if hf is not None and af is not None:
        fc.add(h, hf, dec); fc.add(a, af, dec); fd.add(h, af, dec); fd.add(a, hf, dec)
        lf_s += hf + af
    lc_s += hc + ac; n_s += 2

def poisson_fit(X, y, ridge=1e-6):
    X, y = np.asarray(X, float), np.asarray(y, float)
    b = np.zeros(X.shape[1]); b[0] = math.log(y.mean())
    for _ in range(50):
        mu = np.exp(X @ b)
        g = X.T @ (y - mu) - ridge * b
        H = (X * mu[:, None]).T @ X + ridge * np.eye(len(b))
        step = np.linalg.solve(H, g); b += step
        if np.abs(step).max() < 1e-9: break
    return b

def dev(y, mu): return 2 * ((y * np.log(np.where(y > 0, y / mu, 1)) ) - (y - mu))

MODELS = {
    "base: away + gap (shipped)":            [0, 1, 2],
    "+ referee rate":                        [0, 1, 2, 7],
    "+ club cards rate":                     [0, 1, 2, 3],
    "+ club cards + opp cards drawn":        [0, 1, 2, 3, 4],
    "+ club & opp fouls rates":              [0, 1, 2, 5, 6],
    "+ club & opp cards + referee":          [0, 1, 2, 3, 4, 7],
    "+ all team terms":                      [0, 1, 2, 3, 4, 5, 6],
    "+ all team terms + referee":            [0, 1, 2, 3, 4, 5, 6, 7],
}
seasons = sorted({s for s, *_ in feats})
test_seasons = [s for s in seasons if s >= 2022]
res = {k: {"side": [], "tot": [], "coef": None, "season": []} for k in MODELS}
for s in test_seasons:
    tr = [f for f in feats if f[0] < s]; te = [f for f in feats if f[0] == s]
    Xtr = np.array([x for f in tr for x in f[1]]); ytr = np.array([y for f in tr for y in f[2]])
    for k, cols in MODELS.items():
        b = poisson_fit(Xtr[:, cols], ytr); res[k]["coef"] = b
        for f in te:
            mu = np.exp(np.array(f[1])[:, cols] @ b); y = np.array(f[2], float)
            res[k]["side"].append(dev(y, mu).sum()); res[k]["season"].append(s)
            res[k]["tot"].append(float(dev(np.array([y.sum()]), np.array([mu.sum()]))[0]))
base = res["base: away + gap (shipped)"]
n = len(base["side"])
print(f"half-life {HALF:g} club matches; scored {test_seasons[0]}-{test_seasons[-1]}, {n} matches (walk-forward, refit per season)")
print(f"{'model':36s} {'dev/side':>9s} {'d':>7s} {'t':>6s} {'dev/total':>10s} {'d':>7s} {'t':>6s}   last-fit coefs")
for k, r in res.items():
    out = []
    for key in ("side", "tot"):
        d = np.array(r[key]) - np.array(base[key])
        t = d.mean() / (d.std(ddof=1) / math.sqrt(n)) if d.any() else 0.0
        out += [sum(r[key]), d.sum(), t]
    print(f"{k:36s} {out[0]:9.1f} {out[1]:+7.1f} {out[2]:+6.2f} {out[3]:10.1f} {out[4]:+7.1f} {out[5]:+6.2f}   " + " ".join(f"{c:+.2f}" for c in r["coef"][1:]))

print()
print("per-season deviance per side, vs base (negative = better)")
ss = np.array(base["season"])
print(f"{'model':36s} " + " ".join(f"{s:>7d}" for s in test_seasons))
for k, r in res.items():
    d = np.array(r["side"]) - np.array(base["side"])
    print(f"{k:36s} " + " ".join(f"{d[ss == s].sum():+7.1f}" for s in test_seasons))

# Shipped constants: one refit on every season (the match view's expected cards, public/app/match.js).
SHIP = MODELS["+ club & opp cards + referee"]
Xall = np.array([x for f in feats for x in f[1]]); yall = np.array([y for f in feats for y in f[2]])
b = poisson_fit(Xall[:, SHIP], yall)
print()
print(f"refit on all {LEAGUE} seasons ({len(feats)} matches): b0 {b[0]:.4f} away {b[1]:.4f} underdog {b[2]:.4f} "
      f"club {b[3]:.4f} opp-drawn {b[4]:.4f} referee {b[5]:.4f}")
if len(sys.argv) > 3:   # score this league with the Eliteserien constants, against its own base
    es = [float(v) for v in sys.argv[3].split(",")]
    bb = poisson_fit(Xall[:, [0, 1, 2]], yall)
    d0 = sum(dev(np.array(f[2], float), np.exp(np.array(f[1])[:, [0, 1, 2]] @ bb)).sum() for f in feats)
    d1 = sum(dev(np.array(f[2], float), np.exp(np.array(f[1])[:, SHIP] @ np.array(es))).sum() for f in feats)
    print(f"{LEAGUE} with Eliteserien constants: deviance {d1:.1f} against its own fitted base {d0:.1f}")
