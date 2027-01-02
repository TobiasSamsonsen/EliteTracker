"""`europe_weight.py` again on the seasons the model works with: those with xG, and those with xG and xT (January 2027).

The owner: test it on the xG seasons only, as that is what the model is working with. Before, most of the leagues and years abroad had goals alone.

Written before any score was seen:
- A league's year is scored only if nine in ten of its matches have xG, and as many the year before, so that the ratings that are pulled were made of xG too. 2022 on,
  the live constants' years. The years before only warm the ratings up, and the knobs are as live in them.
- `xG + xT`: the same with xT (PitchAPI, `europe_advanced.jsonl`) in both years. The goals model reads it as it does in Eliteserien.
- **Chosen** on 2022-2024 abroad, **judged** on 2025-2026; `xG + xT` is nearly all from 2025 on, so it judges too. Norway beside them: Eliteserien 2021 on with xG, 2022 on with xT; OBOS-ligaen 2024 on.
- **The proposal of `europe_weight.py`** (no pull for the clubs that were in Europe, all else as live) stands if it is below 0 abroad in 2025-2026 and with xT, and not above 0 in
  Eliteserien's xG seasons. The share of 0.5 stands unless what 2022-2024 picks beats it in both.

    PYTHONPATH=src python experiments/improvements/europe_weight_xg.py FOLDER       # FOLDER holds data/raw/europe_*.json

It stretches the pulls and the share that v10.0 shipped: run it on commit f1d4b94. v10.1 changed them.
"""
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np

import europe_weight as w
from europe_weight import PULLS, SHARES, Knobs, told
from elitetracker.sources import europe_results as er

ENOUGH, FROM, WARM = 0.9, 2022, 2018


class Place(w.Place):
    def __init__(self, *args):
        super().__init__(*args)
        have = defaultdict(lambda: [0, 0, 0])
        for s in self.slices:
            for m in s.matches:
                if m.played:
                    v = have[s.season, s.league]
                    v[0] += 1
                    v[1] += m.match_id in self.args["shots"]
                    v[2] += m.match_id in self.args["threat"]
        self.full = [{k for k, v in have.items() if v[i] >= ENOUGH * v[0]} for i in (1, 2)]
        both = lambda years, y, d: (y, d) in years and (y - 1, d) in years
        self.xg, self.xt = (np.array([both(f, y, d) for _, y, d in self.rows]) for f in self.full)
        if self.abroad:
            self.xg &= self.season >= FROM
        self.xt &= self.xg

    def known(self, season, division):
        return (season, division) in self.full[0]


def threat(folder):
    """A result -> its xT: PitchAPI's match found by its two clubs and its day."""
    raw = Path(folder) / "data/raw"
    read = lambda name: json.loads((raw / name).read_text(encoding="utf-8"))
    lists, pages = read("europe_home_xg.json")["lists"], read("europe_pitchapi.json")
    clubs = pages["map"] | er._read(Path("data") / er.RESULTS_PATH.name)["pitchapi"]["clubs"]
    where = {r[0]: (r[1][:10], clubs.get(r[2]), clubs.get(r[3])) for part in (lists, pages["pages"]) for rows in part.values() for r in rows}
    found = defaultdict(list)
    for mid, got in map(json.loads, (raw / "europe_advanced.jsonl").open(encoding="utf-8")):
        pair = (got or {}).get("xt")
        if mid in where and pair and None not in pair:
            day, home, away = where[mid]
            found[home, away].append((date.fromisoformat(day), tuple(max(0.0, float(v)) for v in pair)))
    return lambda r: next((xt for day, xt in found.get((r.home, r.away), ()) if abs((day - date.fromisoformat(r.day)).days) <= 2), None)


def load(folder):
    places = w.abroad(Place, WARM, threat(folder))
    w.PLACES = {n: p for n, p in places.items() if p.xg.any()} | {"NOR": w.norway(Place)}


def main(folder):
    load(folder)
    P = w.PLACES
    w.NAMES = names = sorted(n for n in P if n != "NOR")
    nor = P["NOR"]
    season, touched, xg, xt = (np.concatenate([getattr(P[n], f) for n in names]) for f in ("season", "touched", "xg", "xt"))
    nation = np.concatenate([[n] * len(P[n].rows) for n in names])
    top = nor.league == "eliteserien"
    sets = {"chosen on 2022-2024": xg & (season <= 2024), "judged on 2025-2026": xg & (season >= 2025), "xG + xT": xt}
    home = {"Eliteserien xG": top & nor.xg, "Eliteserien xG + xT": top & nor.xt}
    for label, k in sets.items():
        winters = sum(1 for n in names for year, t in P[n].been if (year, t) in P[n].division and k[nation == n][P[n].season == year].any())
        print(f"{label}: {k.sum()} matches, {(k & touched).sum()} with a club from Europe, {len(np.unique(nation[k]))} leagues, {winters} club close seasons after Europe, years {np.unique(season[k])}")
    print({label: int(k.sum()) for label, k in home.items()}, "OBOS-ligaen", int((~top & nor.xg).sum()))

    share = {s: Knobs(s, s) for s in SHARES}
    grid = {(p, e): Knobs(pull=p, europe=e) for p in PULLS for e in (None, *PULLS)}
    alone = {"no pull for the clubs in Europe": Knobs(europe=0.0), "half the pull for them": Knobs(europe=0.06), "no pull for good clubs not in Europe": Knobs(europe=0.0, good=True)}
    spared = {s: Knobs(s, s, europe=0.0) for s in SHARES}
    obos = {b: Knobs(obos=(0.12, b)) for b in PULLS}
    with ProcessPoolExecutor(w.WORKERS, initializer=load, initargs=(folder,)) as pool:
        L = w.sweep(pool, [Knobs(), *share.values(), *grid.values(), *alone.values(), *spared.values()])
        O = w.sweep(pool, [Knobs(), *obos.values()], ["NOR"])
    a0, n0 = L[Knobs()]
    A, N = (lambda k: L[k][0] - a0), (lambda k: L[k][1] - n0)

    rng = np.random.default_rng(0)
    few = SHARES[:6]
    for title, family in (("the share, pulls as live", share), ("the share, no pull for the clubs in Europe", spared)):
        print(f"\n== {title}; abroad on the matches with a club from Europe, against live")
        for s, k in family.items():
            print(f"  {s:<5}" + " | ".join([f"{label} {told(A(k)[m & touched])}" for label, m in sets.items()] + [f"{label} {told(N(k)[m])}" for label, m in home.items()]))
        for label, m in (("every xG season", xg), *sets.items()):
            there = np.unique(nation[m])
            total = {n: np.array([A(family[s])[m & touched & (nation == n)].sum() for s in few]) for n in there}
            draws = [w.lowest(few, sum(total[n] for n in rng.choice(there, len(there)))) for _ in range(2000)]
            print(f"  lowest point, {label}: {w.lowest(few, sum(total.values())):.2f}, 95 % {np.quantile(draws, .025):.2f} to {np.quantile(draws, .975):.2f}")

    for label, f in [*((f"abroad, {n}", lambda k, m=m: A(k)[m]) for n, m in sets.items()), *((n, lambda k, m=m: N(k)[m]) for n, m in home.items())]:
        print(f"\n== the pull, {label}: log loss x 100,000 against live\n  down: the others, across: the clubs from Europe\n         same " + "".join(f"{e:>8.0%}" for e in PULLS))
        for p in PULLS:
            print(f"  {p:>4.0%}" + "".join(f"{1e5 * f(grid[p, e]).mean():>8.0f}" for e in (None, *PULLS)))
    chosen = sets["chosen on 2022-2024"]
    one = min(PULLS, key=lambda p: A(grid[p, None])[chosen].sum())
    two = min(((p, e) for p in PULLS for e in PULLS), key=lambda q: A(grid[q])[chosen].sum())
    print(f"\n  chosen abroad: one pull {one:.0%}; two {two[0]:.0%}, and {two[1]:.0%} for the clubs from Europe")

    for name, k in [(f"one pull, {one:.0%}", grid[one, None]), (f"two pulls, {two[0]:.0%} and {two[1]:.0%}", grid[two]), *alone.items()]:
        a, n = A(k), N(k)
        print(f"\n{name}")
        for label, m in sets.items():
            there = np.unique(nation[m])
            print(f"  {label}: {told(a[m])}, with a club from Europe {told(a[m & touched])}, better in {sum(a[m & (nation == c)].mean() < 0 for c in there)} of {len(there)} leagues")
        for label, m in home.items():
            print(f"  {label}: {told(n[m])}, its clubs from Europe {told(n[m & nor.touched])} | " + " ".join(f"{y}: {1e5 * n[m & (nor.season == y)].mean():+.0f}" for y in np.unique(nor.season[m])))
    print("\n== OBOS-ligaen's pull in the goals model, its xG seasons")
    for b, k in obos.items():
        d = (O[k][1] - O[Knobs()][1])[~top & nor.xg]
        print(f"  {b:.0%}: {told(d)} | " + " ".join(f"{y}: {1e5 * d[nor.season[~top & nor.xg] == y].mean():+.0f}" for y in np.unique(nor.season[~top & nor.xg])))


if __name__ == "__main__":
    main(sys.argv[1])
