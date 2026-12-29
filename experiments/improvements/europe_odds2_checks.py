"""Follow-ups to `europe_odds2.py`: the two terms that helped together, and whether turf is only Bodø/Glimt or only one period."""
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_odds2 as q  # noqa: E402

GLIMT = "8402"
VARIANTS = [("simple home Elo", ["coef", "dom"], (0.0,)), ("league width", ["coef", "std"], (0.0,)), ("turf", ["coef", "dom", "turf"], (0.0,)),
            ("league width + turf", ["coef", "std", "turf"], (0.0,)), ("league width + a Norwegian home bonus", ["coef", "std", "norway"], (0.0,)),
            ("league width + turf + home bonus", ["coef", "std", "turf", "norway"], (0.0,))]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    from elitetracker.normalize.surfaces import is_grass
    rows, *_ = q.build()
    q.start(rows)
    rows, y, s = q.R["rows"], q.R["y"], q.R["s"]
    with Pool(6, q.start, (rows,)) as pool:
        done = pool.map(q.walk, VARIANTS, chunksize=1)
    test = s >= q.FIRST_TEST
    nor = test & np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    home = nor & np.array([r["ph"]["nat"] == "NOR" for r in rows])
    grass = np.array([is_grass(r["h"], r["utc"][:10]) for r in rows])
    glimt = np.array([GLIMT in (r["h"], r["a"]) for r in rows])
    base = np.zeros(len(rows))
    for k in range(q.FIRST_TEST, int(s.max()) + 1):
        f = np.array([np.mean(y[s < k] == j) for j in range(3)])
        base[s == k] = -np.log(f[y[s == k]])
    ll = {n: e.score(np.where(np.isnan(p), 1, p), y) for n, p, *_ in done}
    ref = ll["simple home Elo"]
    groups = {"all": test, "all 2018-2021": test & (s < 2022), "all 2022-2026": test & (s >= 2022), "Norway": nor, "Norway 2018-2021": nor & (s < 2022),
              "Norway 2022-2026": nor & (s >= 2022), "Norway without Glimt": nor & ~glimt, "Glimt": nor & glimt,
              "Norway home, turf": home & ~grass, "Norway home, grass": home & grass, "Norway home, turf, not Glimt": home & ~grass & ~glimt,
              "Norway league phase and on": nor & np.array([not r["comp"].endswith("q") for r in rows])}
    for g, m in groups.items():
        print(f"\n{g} (n {m.sum()}): the same odds for all {base[m].mean():.4f}")
        for n in ll:
            d, b = (ll[n] - ref)[m], (ll[n] - base)[m]
            print(f"   {n:40s} {ll[n][m].mean():.4f}  less base {b.mean():+.4f} (t {e.tstat(b):+.2f})  less simple {d.mean():+.4f} (t {e.tstat(d) if d.any() else 0:+.2f})")
    got = np.array([(1.0, 0.5, 0.0)[k] for k in y])
    print("\nNorwegian home sides' share of the points, said / was:")
    for n, p, *_ in done:
        say = p[:, 0] + p[:, 1] / 2
        print(f"   {n:40s}", *(f"{g}: {say[m].mean():.3f}/{got[m].mean():.3f} (n {m.sum()})" for g, m in
                              (("turf", home & ~grass), ("turf, not Glimt", home & ~grass & ~glimt), ("grass", home & grass))))
    p = done[3][1]
    print("\nleague width + turf, a home win said / was, all tested:")
    for lo in np.arange(0, 1, 0.1):
        m = test & (p[:, 0] >= lo) & (p[:, 0] < lo + 0.1)
        if m.sum() > 20:
            print(f"   {p[m, 0].mean():.3f} / {np.mean(y[m] == 0):.3f} (n {m.sum()})")
    print({n: w for n, _, _, w in done})


if __name__ == "__main__":
    main()
