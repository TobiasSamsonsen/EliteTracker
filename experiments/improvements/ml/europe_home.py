"""The constants that follow each league by itself, chosen on league matches. Protocol: v10.md. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/europe_home.py FOLDER [WORKERS]      # FOLDER holds data/raw/europe_*.json
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import europe_rating as er  # noqa: E402

OUT = Path("experiments/improvements/out/ml/v10/europe_home.json")
GRID = dict(q=(3e-5, 9.5e-5, 2e-4, 4e-4, 8e-4), keep=(.8, .88, .94, .98, 1), new_season=(.005, .012, .0217, .035, .06), s_start=(.4, .6, .9), s_new=(.2, .3, .4, .52),
            low=(-.55, -.25, 0, .15, .3, .45, .6), top=(.4, .66, .9), s_top=(.257, .4), r=(1, 1.4, 2, 2.96), h=(.2, .3, .4, .544), cap=(2.5,), xg=(.4, .56, .75), r_xg=(.5, .7, .85, 1))
S = {}


def start(folder):
    st, matches, coef, country, xg = er.sources(folder)
    S.update(st=st, matches=matches, coef=coef, country=country, xg=xg)
    S["y"] = {m["id"]: 0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m in matches}


def chances(m, v, y, train):
    """The gap and its variance -> each match's loss, the five numbers that make chances of it fitted on `train`."""
    st, k = S["st"], np.flatnonzero(train)[::7]
    w = st.newton(lambda w: st.loss(st.odds(m[k], v[k], w), y[k]), st.START, np.array([.01, .01, .01, .01, .01]), steps=6)
    return st.loss(st.odds(m, v, w), y)


def told(change):
    """Every league match from 2016: loss, season, whether a side is new in the league, country."""
    rows, seen, new = [], {}, []
    S["st"].home(S["matches"], change, S["xg"], rows)
    first = {}
    for m, _, _ in rows:
        first.setdefault(m["country"], m["season"])
        for c in (m["h"], m["a"]):
            seen.setdefault(c, m["season"])
    s = np.array([m["season"] for m, _, _ in rows])
    new = np.array([[seen[c] == m["season"] > first[m["country"]] for c in (m["h"], m["a"])] for m, _, _ in rows])
    g, v, y = np.array([r[1] for r in rows]), np.array([r[2] for r in rows]), np.array([S["y"][m["id"]] for m, _, _ in rows])
    beyond = np.array([m["hg"] - m["ag"] for m, _, _ in rows]) - 2 * 1.33 * np.sinh(g / 2)
    return chances(g, v, y, (s >= 2015) & (s < 2023)), s, new, beyond, np.array([m["country"] for m, _, _ in rows])


def cost(change):
    l, s, *_ = told(change)
    return float(l[(s >= 2018) & (s < 2023)].mean())


def abroad(change):
    st = S["st"]
    r = st.run(S["matches"], S["coef"], S["country"], st.home(S["matches"], change, S["xg"]))
    s = np.array([m["season"] for m in S["matches"] if m["comp"]])
    return chances(r["m"], r["v"], np.array([S["y"][i] for i in r["id"].tolist()]), s >= 2015), s


def main(folder, workers=14):
    start(folder)
    with ProcessPoolExecutor(int(workers), initializer=start, initargs=(folder,)) as pool:
        now = {k: S["st"].HOME[k] for k in GRID}
        best = cost(now)
        print("constants as they are:", round(best, 5), flush=True)
        for sweep in range(3):
            moves = [{**now, k: v} for k, vs in GRID.items() for v in vs if v != now[k]]
            got = list(pool.map(cost, moves))
            gains = {}
            for c, m in zip(got, moves):
                k = next(k for k in GRID if m[k] != now[k])
                if c < best - 1e-6 and c < gains.get(k, (9,))[0]:
                    gains[k] = (c, m[k])
            if not gains:
                break
            tries = [{**now, **{k: v for k, (c, v) in sorted(gains.items(), key=lambda t: t[1][0])[:n]}} for n in range(1, len(gains) + 1)]      # the best one, the best two, ... together
            got = list(pool.map(cost, tries))
            i = int(np.argmin(got))
            best, now = got[i], tries[i]
            print("sweep", sweep + 1, round(best, 5), {k: v for k, v in now.items() if v != S["st"].HOME[k]}, flush=True)
    OUT.write_text(json.dumps(now, indent=1))
    old, new = told(None), told(now)
    s, fresh = old[1], old[2]
    for lab, k in (("2018/19-2022/23 (chosen on)", (s >= 2018) & (s < 2023)), ("2023/24 on (judged)", s >= 2023), ("  with a new club, judged", (s >= 2023) & fresh.any(1))):
        d = (new[0] - old[0])[k]
        print(f"league matches {lab}: {k.sum()}, {old[0][k].mean():.4f} -> {new[0][k].mean():.4f}, {d.mean():+.5f} (t {d.mean() / d.std() * len(d) ** .5:+.1f}); leagues better {sum((new[0] - old[0])[k & (old[4] == n)].mean() < 0 for n in set(old[4][k]))} of {len(set(old[4][k]))}")
    for lab, t in (("as they are", old), ("new", new)):
        j = (s >= 2018) & (fresh.sum(1) == 1)
        print(f"{lab}: a new club's goal difference beyond the foretold, a match: {np.where(fresh[j, 0], t[3][j], -t[3][j]).mean():+.2f}")
    (a, sa), (b, _) = abroad(None), abroad(now)
    for lab, k in (("2018/19 on", sa >= 2018), ("2023/24 on", sa >= 2023)):
        d = (b - a)[k]
        print(f"European matches {lab}: {k.sum()}, {a[k].mean():.4f} -> {b[k].mean():.4f}, {d.mean():+.5f} (t {d.mean() / d.std() * len(d) ** .5:+.1f})")


if __name__ == "__main__":
    main(*sys.argv[1:3])
