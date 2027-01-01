"""Prices that stand still since July against prices of the day, in the European odds (research only; `europe_better.md`, R4).

    PYTHONPATH=src python experiments/improvements/ml/europe_prices.py FOLDER JULY      # JULY: what `fetch_europe_values.py --june` wrote
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_k, "2")
import numpy as np  # noqa: E402

sys.path.insert(0, "experiments/improvements")
import europe_state as st  # noqa: E402
import europe_strengths as es  # noqa: E402

YEARS = range(2018, 2026)
CALENDAR = {"NOR", "SWE", "FIN", "ISL", "IRL", "KAZ", "EST", "LVA", "LTU", "GEO", "BLR", "FRO"}


def scored(a):
    """One season's odds by the weights taught on `x` before it, with `now` as what is known in it."""
    D, x, now, T = a
    w, _ = es.one(({**D, "x": x}, T))
    k = D["season"] == T
    return k, es.price(w, D["gap"][k], D["var"][k], D["level"][k], now[k], D["proper"][k])


def main(folder, july):
    sys.stdout.reconfigure(encoding="utf-8")
    D = es.known(folder)
    held, prices = {}, json.loads(Path(july).read_text(encoding="utf-8"))
    for page in json.loads((Path(folder) / "data/raw/europe_matches.json").read_text(encoding="utf-8"))["pages"].values():
        held |= {(r[1][:10], str(r[2]), str(r[3])): prices[str(r[0])] for r in page if r[1] and str(r[0]) in prices}
    still = np.array([[np.nan if v is None else v for v in held.get(k, (None, None))] for k in D["key"]], float)
    line = np.array([D["lines"][max(t, 2016)] for t in D["season"]])
    beyond = lambda worth: np.nan_to_num(worth - line[:, :1] * D["base"] - line[:, 1:])
    with_ = lambda worth: np.column_stack([D["x"][:, 0], (lambda e: (e[:, 0] - e[:, 1]) / es.SCALE["value"])(beyond(worth)), D["x"][:, 2:]])
    fresh, old, none = with_(D["worth"]), with_(still), with_(np.full_like(still, np.nan))
    assert np.allclose(fresh[D["season"] >= 2018], D["x"][D["season"] >= 2018])
    small = {k: D[k] for k in ("gap", "var", "level", "proper", "y", "scored", "season")}
    jobs = {"fresh": (fresh, fresh), "July's, weights from fresh": (fresh, old), "July's all the way": (old, old), "no prices": (none, none)}
    loss = {}
    with ProcessPoolExecutor(6) as pool:
        got = {lab: [pool.submit(scored, (small, x, now, T)) for T in YEARS] for lab, (x, now) in jobs.items()}
        for lab, runs in got.items():
            loss[lab] = np.full(len(D["y"]), np.nan)
            for k, p in (r.result() for r in runs):
                loss[lab][k] = st.loss(p, D["y"][k])
    s, spring = D["season"], np.array([k[0][5:7] < "07" for k in D["key"]])
    groups = {"all 2018-2025": s >= 2018, "proper 2018-2025": D["proper"], "  from January on": D["proper"] & spring, "    2018-2024": D["proper"] & spring & (s < 2025), "    2025": D["proper"] & spring & (s == 2025),
              "  before January": D["proper"] & ~spring, "Norwegian clubs, proper": D["proper"] & D["nor"]}
    for g, k in groups.items():
        k = k & (s >= 2018) & (s <= 2025)
        line_ = [f"{g:26s} n {k.sum():5d} fresh {loss['fresh'][k].mean():.4f}"]
        for lab in list(jobs)[1:]:
            d = loss[lab][k] - loss["fresh"][k]
            line_.append(f"{lab} {d.mean():+.4f} (t {d.mean() / d.std() * len(d) ** .5:+.1f})")
        print(" | ".join(line_))
    country = {}
    for m in D["met"]:
        for c, side in ((m.result.home, m.home), (m.result.away, m.away)):
            country.setdefault(c, None)
    from elitetracker.sources import europe_results as live
    for v in json.loads(Path("data/europe_ratings.json").read_text(encoding="utf-8")).get("clubs", {}).items():
        country[v[0]] = v[1]
    move, seen = [], set()
    for i in np.flatnonzero(D["proper"] & spring & (s >= 2018) & (s <= 2025)):
        for j, c in enumerate(D["key"][i][1:]):
            if (s[i], c) not in seen and not np.isnan(still[i, j]) and not np.isnan(D["worth"][i, j]):
                seen.add((s[i], c))
                move.append((c, s[i], D["worth"][i, j] - still[i, j]))
    v = np.array([m[2] for m in move])
    print(f"from July to a club's first match after New Year: {len(v)} clubs, mean {v.mean():+.3f}, spread {v.std():.3f}; by season", {int(t): round(float(np.mean([m[2] for m in move if m[1] == t])), 3) for t in YEARS})
    print("a club's entry in the ratings file:", list(country.items())[:2])
    json.dump([(c, int(t), float(x)) for c, t, x in move], open("experiments/improvements/out/ml/better/price_moves.json", "w"))


if __name__ == "__main__":
    main(*sys.argv[1:])
