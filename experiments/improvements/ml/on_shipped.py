"""The shots correction on top of v9.1 as it is published, and on the mean of eight fits. Made after 2025-2026 had been scored: a check, not a test.
v9.1's constants were fitted on these seasons, so its own replay is flattered and a gain on top of it is a cautious figure. No odds. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/on_shipped.py"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import base  # noqa: E402
import final as F  # noqa: E402
import learn as L  # noqa: E402
import market_oos as mo  # noqa: E402

mo.no_odds()
D = L.load()
e = mo.Engine(mo.load_world(), vlag=1, shipped=True)
at = {k: i for i, k in enumerate(e.ids)}
has = np.array([i in at and e.y[at[i]] >= 0 for i in D["id"].tolist()])
rows = np.array([at[i] for i in D["id"][has].tolist()])
q = e.odds(mo.SHIPPED)[rows]
h, a = base.rates(e, mo.SHIPPED)
total = (h + a)[rows]
d, slope = base.implied(q, total)
for k, v in (("", q), ("_total", total), ("_diff", d), ("_slope", slope)):
    D["shipped" + k] = np.full((len(has), *v.shape[1:]), np.nan)
    D["shipped" + k][has] = v
np.savez("experiments/improvements/out/ml/shipped_base.npz", **{k: D[k] for k in D if k.startswith("shipped")})
s, y, o = D["season"], D["y"], D["obos"]
tilt = np.isin(D["kind"], ("tilt", "both"))
groups = {"50 shot features": np.nonzero(tilt & (D["family"] == "shots"))[0], "six families": np.nonzero(tilt & np.isin(D["family"], ["ratings of other kinds", "shots", "the eleven's ability", "who is missing", "the eleven's legs and habits", "table and season"]))[0],
          "every family": np.nonzero(tilt)[0]}
for arm, first in (("shipped", 2016), ("average", 2018), ("full", 2017)):
    for name, cols in groups.items():
        p = D[arm].copy()
        for T in range(2020, 2027):
            te, add = F.ridge(D, cols, arm, first, T)
            p[te] = L.moved(D[arm][te], D[arm + "_diff"][te], D[arm + "_total"][te], add)
        out = f"{arm:8s}+ {name:17s}"
        for lab, years in (("2020-2024", range(2020, 2025)), ("2025-2026", (2025, 2026)), ("2020-2026", range(2020, 2027))):
            k = np.isin(s, list(years)) & ~np.isnan(D[arm][:, 0]) & ~np.isnan(p[:, 0])
            v = (L.ll(p, y) - L.ll(D[arm], y))
            out += f" | {lab} {v[k].mean():+.4f} (t {L.tval(v[k]):+.1f}) ES {v[k & ~o].mean():+.4f} OB {v[k & o].mean():+.4f}"
        Y = np.eye(3)[y]
        b = ((p - Y) ** 2).sum(1) - ((D[arm] - Y) ** 2).sum(1)
        c = lambda z: ((np.cumsum(z, 1) - np.cumsum(Y, 1))[:, :2] ** 2).sum(1) / 2
        print(out + f" | Brier t {L.tval(b[k]):+.1f} RPS t {L.tval((c(p) - c(D[arm]))[k]):+.1f} | " + " ".join(f"{v[k & (s == T)].mean():+.4f}" for T in range(2020, 2027)), flush=True)
