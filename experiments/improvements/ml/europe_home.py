"""The constants that follow each league by itself, chosen on league matches. Protocol: v10.md. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/europe_home.py [second] FOLDER [WORKERS]      # FOLDER holds data/raw/europe_*.json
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
GRID_2 = dict(GRID, q=(4e-4, 8e-4, .0012, .0018, .0026), new_season=(.035, .06, .09, .13), keep=(.94, .97, 1), r=(1.4, 1.7, 2, 2.4, 2.96), h=(.15, .2, .25, .3))
EUROPE = dict(beta=(.4, .5, .6, .7, .8, .9, 1), beta_var=(0, .3, .8, 1.2), s_top=(.2, .35, .5), top=(.3, .45, .6, .8), lev_out=(-.4, -.22, 0), below=(-.3, .02, .3), s_below=(.4, .7), s_eur=(.14, .2, .28, .36),
              q_eur=(1e-4, 5.2e-4, 1e-3, 2e-3), keep_eur=(.6, .778, .9, 1), s_lev=(.2, .34, .5), q_lev=(1e-4, 2.4e-4, 5e-4, 1e-3), lev_coef=(.1, .22, .35, .5), r=(.8, 1.16, 1.6, 2.2), xg=(.4, .656, .85), r_xg=(.7, 1.02), h=(.2, .244, .3))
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


def abroad(change, europe=None, until=9999):
    st = S["st"]
    if S.get("held", (0,))[0] != change:
        S["held"] = change, st.home(S["matches"], change, S["xg"])
    r = st.run(S["matches"], S["coef"], S["country"], S["held"][1], europe)
    s = np.array([m["season"] for m in S["matches"] if m["comp"]])
    return chances(r["m"], r["v"], np.array([S["y"][i] for i in r["id"].tolist()]), (s >= 2015) & (s < until)), s


def cost_abroad(args):
    l, s = abroad(*args, 2023)
    return float(l[(s >= 2018) & (s < 2023)].mean())


def descend(pool, now, grid, price, wrap=lambda c: c, sweeps=4, save=lambda c: None):
    """Each sweep: every constant alone, then the best one, the best two, ... together."""
    first, best = dict(now), next(pool.map(price, [wrap(now)]))
    print("from", round(best, 5), flush=True)
    for sweep in range(sweeps):
        moves = [(k, v) for k, vs in grid.items() for v in vs if v != now[k]]
        gains = {}
        for c, (k, v) in zip(pool.map(price, [wrap({**now, k: v}) for k, v in moves]), moves):
            if c < best - 5e-6 and c < gains.get(k, (9,))[0]:
                gains[k] = (c, v)
        if not gains:
            break
        order = sorted(gains.items(), key=lambda t: t[1][0])
        tries = [{**now, **{k: v for k, (_, v) in order[:n]}} for n in range(1, len(order) + 1)]
        got = list(pool.map(price, [wrap(t) for t in tries]))
        i = int(np.argmin(got))
        best, now = got[i], tries[i]
        print("sweep", sweep + 1, round(best, 5), {k: v for k, v in now.items() if v != first[k]}, flush=True)
        save(now)
    return now


def second(folder, workers=13):
    start(folder)
    held = OUT.with_name("europe_home_2.json")                      # what an earlier run got to; it goes on from there
    got = json.loads(held.read_text()) if held.exists() else {}
    keep = lambda **k: (got.update(k), held.write_text(json.dumps(got, indent=1)))
    old = {k: S["st"].EURO[k] for k in EUROPE}
    with ProcessPoolExecutor(int(workers), initializer=start, initargs=(folder,)) as pool:
        if "euro" not in got:
            keep(home=descend(pool, got.get("home") or json.loads(OUT.read_text()), GRID_2, cost, save=lambda c: keep(home=c)))
        home = got["home"]
        if not got.get("done"):
            keep(euro=descend(pool, got.get("euro", old), EUROPE, cost_abroad, lambda c: (home, c), save=lambda c: keep(euro=c)), done=True)
        euro = got["euro"]
    before = {k: S["st"].HOME[k] for k in GRID}
    a, b = told(before), told(home)
    for lab, k in (("chosen on", (a[1] >= 2018) & (a[1] < 2023)), ("2023/24 on", a[1] >= 2023)):
        d = (b[0] - a[0])[k]
        print(f"league matches, {lab}: {d.mean():+.5f} (t {d.mean() / d.std() * len(d) ** .5:+.1f})")
    start_only = {**before, "low": home["low"], "s_new": home["s_new"]}
    (l, s), nor = abroad(before, old, 2023), np.array([m["id"] for m in S["matches"] if m["comp"] and "NOR" in (S["country"].get(m["h"]), S["country"].get(m["a"]))])
    ids = np.array([m["id"] for m in S["matches"] if m["comp"]])
    for name, args in (("new leagues, new Europe", (home, euro)), ("new leagues, old Europe", (home, old)), ("old leagues with the new start for promoted clubs", (start_only, old))):
        m, _ = abroad(*args, 2023)
        for lab, k in (("2018/19-2022/23", (s >= 2018) & (s < 2023)), ("2023/24 on", s >= 2023), ("  Norwegian clubs'", (s >= 2023) & np.isin(ids, nor))):
            d = (m - l)[k]
            print(f"European matches, {name}, {lab}: {k.sum()}, {l[k].mean():.4f} -> {m[k].mean():.4f}, {d.mean():+.5f} (t {d.mean() / d.std() * len(d) ** .5:+.1f})")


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
    second(*sys.argv[2:4]) if sys.argv[1] == "second" else main(*sys.argv[1:3])
