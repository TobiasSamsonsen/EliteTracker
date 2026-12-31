"""The other direction: does anything on file say how many goals a match will have, beyond the baseline, and do the odds gain from it?
Ridge explaining 3 % as in final.py, on the `level` features, straight on arms `full` and `average`. Seasons before T only.
Written after 2025-2026 had been scored for the other direction. Numpy only."""
import sys

sys.path.insert(0, "experiments/improvements/ml")
import numpy as np

import learn as L

D = L.load(); s, y, o, fam = D["season"], D["y"], D["obos"], D["family"]
goals, xg = D["goals"].astype(float).sum(1), D["xg"].astype(float).sum(1)
lev = np.isin(D["kind"], ("level", "both"))
SETS = {"division's level only": [], "shots": ["shots"], "crowd and ground, turf, formation": ["crowd and ground", "turf", "formation"], "ratings of other kinds": ["ratings of other kinds"], "calendar": ["calendar"], "every family": list(np.unique(fam))}
dev = lambda g, m: m - g * np.log(m)          # Poisson loss of the goals, up to a constant
for arm, first in (("full", 2017), ("average", 2018)):
    T0 = D[arm + "_total"]
    for name, fams in SETS.items():
        cols = np.nonzero(lev & np.isin(fam, fams))[0]
        add = np.full(len(y), np.nan)
        for T in range(2020, 2027):
            tr, te = np.nonzero((s < T) & (s >= first) & ~np.isnan(T0))[0], np.nonzero((s == T) & ~np.isnan(T0))[0]
            g = goals[tr] - T0[tr]; h = np.isnan(xg[tr]); r = np.where(h, g, .4 * g + .6 * (np.nan_to_num(xg[tr]) - T0[tr])); w = np.where(h, 1., 1.9)
            base = np.zeros(len(te))
            for v in (False, True):                 # each division's own level, pulled to nothing by 200 matches
                k = o[tr] == v; m = (w[k] * r[k]).sum() / (w[k].sum() + 200); r[k] -= m; base[o[te] == v] = m
            if len(cols):
                X, Z = L.table(D, tr, te, cols); u = w / w.mean() / r.var(); q = X.shape[1]
                base = base + Z @ np.linalg.solve((X * u[:, None]).T @ X + np.eye(q) * q / .03, (X * u[:, None]).T @ r)
            add[te] = base
        k0 = ~np.isnan(add); q = D[arm].copy(); q[k0] = L.moved(D[arm][k0], D[arm + "_diff"][k0], T0[k0], np.zeros(k0.sum()), add[k0])
        line = f"{arm:8s}{name:36s}"
        for lab, yrs in (("2020-2024", range(2020, 2025)), ("2025-2026", (2025, 2026))):
            k = np.isin(s, list(yrs)) & k0; v = (L.ll(q, y) - L.ll(D[arm], y))[k]; p = (dev(goals, (T0 + np.nan_to_num(add)).clip(.5)) - dev(goals, T0))[k]
            line += f" | {lab}: odds {v.mean():+.4f} (t {L.tval(v):+.1f}), goals {p.mean():+.4f} (t {L.tval(p):+.1f})"
        print(line)
