"""The statistics inside the ratings of Europe's leagues, and what better ratings and recent play give the European odds. Protocol: europe_better.md. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/europe_better.py build FOLDER      # FOLDER holds data/raw/europe_*.json
    ... check | choose | leagues | europe | recent      (after build, in this order)
"""
import os
import sys

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):            # small matrices, many processes
    os.environ.setdefault(_k, "1")
import json  # noqa: E402
import pickle  # noqa: E402
import time  # noqa: E402
from collections import defaultdict  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

sys.path[:0] = ["experiments/improvements/ml", "experiments/improvements"]
import europe_state as st  # noqa: E402

ML = Path("experiments/improvements/out/ml")
O = ML / "better"
COUNTS = ("xt", "box_touches", "shots", "on_target", "big_chances", "inside_box", "passes_forward", "corners")
SHARES = (0, .1, .2, .3, .5)
GRID = dict(xg=(.5, .6, .7, .75, .8, .9, 1), r=(1.4, 1.7, 2, 2.4, 2.9, 3.5, 4.2), r_xg=(.3, .4, .5, .6, .7, .85))
RATE, ENOUGH = .5 ** (1 / 120), 20
HOME = json.loads((ML / "v10/europe_home_2.json").read_text())["home"]
WORKERS = 12
W = {}


# ------------------------------------------------------------ what there is
def build(folder):
    """The matches, xG and statistics on file, once -> out/ml/better/input.pkl."""
    import europe_level as lv
    import europe_rating as er
    import europe_signals as S
    O.mkdir(parents=True, exist_ok=True)
    _, matches, coef, country, xg = er.sources(folder)
    ids = np.load(ML / "general/all2.npz")["id"].tolist()
    X = np.load(ML / "europe/stats.npz")["S"]
    at = {k: i for i, k in enumerate(ids)}
    stats = {}
    for m in matches:
        i = at.get(m["id"])
        if i is not None:
            v = X[i, [S.AT[c] for c in COUNTS]]
            if np.isfinite(v).any():
                stats[m["id"]] = v.astype(float)
    values = json.loads((lv.e.RAW / "europe_values.json").read_text(encoding="utf-8"))
    lineups = json.loads((lv.e.RAW / "europe_lineups.json").read_text(encoding="utf-8"))
    own, _ = lv.our_ids(matches)
    elevens = {own[p]: v for p, v in lineups.items() if v and p in own}
    pickle.dump(dict(matches=matches, coef=coef, country=country, xg=xg, stats=stats, values=values, elevens=elevens), (O / "input.pkl").open("wb"))
    print(len(matches), "matches,", len(stats), "with statistics")


def start():
    if not W:
        W.update(pickle.load((O / "input.pkl").open("rb")))
        by, abroad = defaultdict(list), defaultdict(set)
        for m in W["matches"]:
            if m["comp"] is None:
                by[m["country"]].append(m)
        for n, rows in by.items():
            clubs = {c for m in rows for c in (m["h"], m["a"])}
            abroad[n] = [m for m in W["matches"] if m["comp"] and (m["h"] in clubs or m["a"] in clubs)]
        W["by"] = {n: sorted(rows + abroad[n], key=lambda m: (m["utc"], m["id"])) for n, rows in by.items()}
        held = {n: sum(m["id"] in W["stats"] and m["comp"] is None for m in rows) for n, rows in by.items()}
        W["with"] = sorted((n for n, k in held.items() if k > 200 and n != "NOR"), key=lambda n: -len(W["by"][n]))      # Norway has a model of its own
        W["rest"] = sorted((n for n in by if n not in W["with"]), key=lambda n: -len(W["by"][n]))
        W["told"] = {m["id"]: m for m in W["matches"]}


def in_goals(rows, stats, xg):
    """match id -> every count's two sides in goals, at the league's xG per count over the matches of earlier days; nan where there is none."""
    out, sums, seen, wait, day = {}, np.zeros((len(COUNTS), 2)), np.zeros(len(COUNTS)), [], None
    for m in rows:
        if m["comp"] is not None or m["id"] not in stats or m["id"] not in xg:
            continue
        if m["utc"][:10] != day:
            for i, v in wait:
                ok = np.isfinite(v).all(1)
                sums[ok] = sums[ok] * RATE + np.column_stack([np.full(ok.sum(), sum(xg[i])), v[ok].sum(1)])
                seen[ok] += 1
            wait, day = [], m["utc"][:10]
        v = stats[m["id"]]
        wait.append((m["id"], v))
        with np.errstate(all="ignore"):
            out[m["id"]] = np.where((seen >= ENOUGH)[:, None], v * (sums[:, 0] / sums[:, 1])[:, None], np.nan)
    return out


def mixed(xg, goals, shares):
    """xG with a share of it replaced by each count; a count that is not there leaves its share to the xG."""
    if not any(shares.values()):
        return xg
    z = np.array([shares.get(c, 0) for c in COUNTS])
    out = dict(xg)
    for i, v in goals.items():
        on = np.isfinite(v).all(1) & (z > 0)
        if on.any():
            x = np.array(xg[i], float)
            out[i] = tuple((1 - z[on].sum()) * x + z[on] @ v[on])
    return out


def league(n, setting, want_forms=False, noise=None):
    """One league through the filter -> gap, its variance, season, day, outcome of each match (and the clubs' forms)."""
    start()
    rows, xg, stats = W["by"][n], W["xg"], W["stats"]
    if noise:
        rows, xg, stats = noise(rows, xg, stats)
    shares = {k: v for k, v in setting.items() if k in COUNTS}
    change = HOME | {k: v for k, v in setting.items() if k not in COUNTS}
    key = (n, "goals")
    if noise or key not in W:
        goals = in_goals(rows, stats, xg)
        if not noise:
            W[key] = goals
    else:
        goals = W[key]
    told = []
    forms = st.home(rows, change, mixed(xg, goals, shares), told)
    a = np.array([(g, v, m["season"], np.datetime64(m["utc"][:10]).astype(int), 0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2) for m, g, v in told], float)
    return (a, [m["id"] for m, _, _ in told], forms) if want_forms else a


def rated(setting, group="with"):
    """The 27 leagues (or the `rest`) under one setting: gap, variance, season, day, outcome, league."""
    start()
    return np.concatenate([np.column_stack([a, np.full(len(a), k)]) for k, a in enumerate(league(n, setting) for n in W[group] if n != "NOR")])


def losses(a, years):
    """Log loss of every match of `years`, the five numbers that make chances fitted on 2021 to the season before."""
    s, out = a[:, 2], np.full(len(a), np.nan)
    for T in years:
        k, now = np.flatnonzero((s >= 2021) & (s < T))[::3], s == T
        y = a[:, 4].astype(int)
        w = st.newton(lambda w: st.loss(st.odds(a[k, 0], a[k, 1], w), y[k]), st.START, np.array([.01] * 5), steps=6)
        out[now] = st.loss(st.odds(a[now, 0], a[now, 1], w), y[now])
    return out


def line(d, day, draws=4000):
    """Mean difference, 95 % over match days, t."""
    u, at = np.unique(day, return_inverse=True)
    s, n = np.bincount(at, d), np.bincount(at)
    k = np.random.default_rng(1).integers(0, len(u), (draws, len(u)))
    m = s[k].sum(1) / n[k].sum(1)
    return f"{d.mean():+.5f} [{np.quantile(m, .025):+.5f}, {np.quantile(m, .975):+.5f}] (t {d.mean() / m.std():+.1f})"


# ------------------------------------------------------------ A
def cost(setting):
    return float(np.nanmean(losses(rated(setting), (2022, 2023, 2024))))


def scored(setting):
    a = rated(setting)
    return a, losses(a, range(2022, 2027))


def descend(pool, now, grid, best, sweeps=3):
    for sweep in range(sweeps):
        moves = [(k, v) for k, vs in grid.items() for v in vs if v != now.get(k, 0) and sum(now.get(c, 0) for c in COUNTS if c != k) + (v if k in COUNTS else 0) <= 1]
        gains = {}
        for c, (k, v) in zip(pool.map(cost, [now | {k: v} for k, v in moves]), moves):
            if c < best - 5e-6 and c < gains.get(k, (9,))[0]:
                gains[k] = (c, v)
        if not gains:
            break
        order = sorted(gains.items(), key=lambda t: t[1][0])
        tries = [now | {k: v for k, (_, v) in order[:n]} for n in range(1, len(order) + 1)]
        tries = [t for t in tries if sum(t.get(c, 0) for c in COUNTS) <= 1]
        got = list(pool.map(cost, tries))
        i = int(np.argmin(got))
        best, now = got[i], tries[i]
        print(f"sweep {sweep + 1}: {best:.5f}", {k: v for k, v in now.items() if v}, flush=True)
    return now, best


def choose(part="all"):
    """The reference, each count alone and all together, on 2022-2024 -> settings.json."""
    start()
    held = O / "settings.json"
    got = json.loads(held.read_text()) if held.exists() else {}
    keep = lambda **k: (got.update(k), held.write_text(json.dumps(got, indent=1)))
    with ProcessPoolExecutor(WORKERS) as pool:
        t0 = time.time()
        now = {k: HOME[k] for k in GRID}
        if "reference" not in got:
            first = cost(now)
            print(f"v10.0's constants: {first:.5f} ({time.time() - t0:.0f} s)", flush=True)
            ref, best = descend(pool, now, GRID, first, sweeps=4)
            keep(reference=ref, reference_cost=best, v10=now, v10_cost=first)
        ref, best = got["reference"], got["reference_cost"]
        if "alone" not in got:
            tries = [(c, z) for c in COUNTS for z in SHARES[1:] + (.75, 1)]
            table = defaultdict(dict)
            for (c, z), v in zip(tries, pool.map(cost, [ref | {c: z} for c, z in tries])):
                table[c][z] = v - best
            keep(alone=table)
            for c, v in table.items():
                print(f"  {c:14s}", " ".join(f"{z}: {d:+.5f}" for z, d in v.items()), flush=True)
        if "candidate" not in got:
            new, cheap = descend(pool, ref, GRID | {c: SHARES for c in COUNTS}, best, sweeps=5)
            keep(candidate=new, candidate_cost=cheap)
        print(f"{time.time() - t0:.0f} s", json.dumps({k: got[k] for k in ("reference", "reference_cost", "candidate", "candidate_cost")}))


def leagues():
    """The main number of A, once: 2025-2026."""
    start()
    got = json.loads((O / "settings.json").read_text())
    alone = {c: got["reference"] | {c: float(min(v, key=v.get))} for c, v in got["alone"].items()}
    names = ["v10", "reference", "candidate", *alone]
    with ProcessPoolExecutor(WORKERS) as pool:
        both = dict(zip(names, pool.map(scored, [got["v10"], got["reference"], got["candidate"], *alone.values()])))
    arrays, L = {k: a for k, (a, _) in both.items()}, {k: v for k, (_, v) in both.items()}
    a = arrays["reference"]
    s, day, where = a[:, 2], a[:, 3].astype(int), a[:, 5].astype(int)
    base = L["reference"]
    for k in names:
        out = []
        for lab, on in (("2022-2024", (s >= 2022) & (s < 2025)), ("2025-2026", s >= 2025)):
            out.append(f"{lab} n {on.sum()} {line((L[k] - base)[on], day[on])}")
        on = s >= 2025
        better = sum((L[k] - base)[on & (where == n)].mean() < 0 for n in range(len(W["with"])))
        print(f"{k:14s}" + (f" at {[v for c, v in alone[k].items() if c == k][0]}" if k in alone else ""), "|", " | ".join(out), f"| leagues better {better} of {len(W['with'])} | 2025 {(L[k] - base)[s == 2025].mean():+.5f} 2026 {(L[k] - base)[s == 2026].mean():+.5f}")
    print("log loss of the reference", np.round([base[s == T].mean() for T in range(2022, 2027)], 4))
    np.savez(O / "leagues.npz", **{k: L[k] for k in names}, season=s, day=day, where=where, gap_reference=arrays["reference"][:, 0], gap_candidate=arrays["candidate"][:, 0])


# ------------------------------------------------------------ checks
def _noise(first, planted=False):
    """Every result, xG and count from `first` on made up (or, planted, each match's own result hidden in the count of the match before it)."""
    def change(rows, xg, stats):
        rng = np.random.default_rng(5)
        rows = [m if m["utc"][:10] < first else m | dict(hg=int(rng.integers(0, 6)), ag=int(rng.integers(0, 6))) for m in rows]
        late = {m["id"] for m in rows if m["utc"][:10] >= first}
        return rows, {i: (tuple(rng.random(2) * 4) if i in late else v) for i, v in xg.items()}, {i: (rng.random(v.shape) * 30 if i in late else v) for i, v in stats.items()}
    return change


def check():
    start()
    setting = {c: .12 for c in COUNTS}
    plain = every_plain()
    print("every share at 0 is v10.0's filter:", plain)
    moved = after = n = 0
    for c in ("ENG", "SWE", "POL"):
        rows = [m for m in W["by"][c] if m["comp"] is None]
        first = min(m["utc"][:10] for m in rows if m["season"] == 2025)
        a, b = league(c, setting), league(c, setting, noise=_noise(first))
        on = a[:, 3] <= np.datetime64(first).astype(int)
        moved, after, n = moved + int((a[on, 0] != b[on, 0]).sum()), after + int((a[~on, 0] != b[~on, 0]).sum()), n + int(on.sum())
    print(f"noise from 2025's first day on: {moved} of {n} gaps up to that day changed, {after} after it")


def every_plain():
    """One pass of the whole filter at once against the leagues one by one."""
    told = []
    st.home(W["matches"], HOME, W["xg"], told)
    whole = {m["id"]: g for m, g, _ in told}
    worst = 0.0
    for n in W["with"][:6] + W["rest"][:3]:
        a, ids, _ = league(n, {}, True)
        worst = max(worst, max(abs(g - whole[i]) for g, i in zip(a[:, 0], ids)))
    return f"largest difference {worst:.1e}"


# ------------------------------------------------------------ B: the European odds on other ratings
PARTS = ("dominance", "value", "europe", "turf")


def europe_in_goals():
    """`in_goals` for UEFA's own matches: one rate for them all."""
    rows = [m | dict(comp=None) for m in W["matches"] if m["comp"] and m["xg"]]
    return in_goals(rows, W["stats"], {m["id"]: tuple(map(float, m["xg"])) for m in rows})


def rounds(name, own_matches=False):
    """Everything the page's model needs of every European match, on the ratings of setting `name` (`today`: the leagues' old constants)."""
    import europe_level as lv
    from elitetracker.normalize.surfaces import is_grass
    start()
    got = json.loads((O / "settings.json").read_text())
    setting = {} if name == "today" else got[name]
    shares = {k: v for k, v in setting.items() if k in COUNTS and v}
    change = None if name == "today" else HOME | {k: v for k, v in setting.items() if k not in COUNTS}
    xg, matches, country = W["xg"], W["matches"], W["country"]
    if shares:
        for n in [*W["with"], "NOR"]:
            g = in_goals(W["by"][n], W["stats"], W["xg"])
            xg = xg | mixed({i: W["xg"][i] for i in g}, g, shares)
        if own_matches:
            g = europe_in_goals()
            put = mixed({m["id"]: tuple(map(float, m["xg"])) for m in matches if m["comp"] and m["xg"]}, g, shares)
            matches = [m | dict(xg=put[m["id"]]) if m["comp"] and m["id"] in g else m for m in matches]
    forms = st.home(matches, change, xg)
    state = st.run(matches, W["coef"], country, forms)
    level = st.tempo(matches, country, dict(zip(state["id"], state["m"])), xg=W["xg"])
    rows = [m for m in matches if m["comp"]]
    own = lv.of_the_clubs(rows, state, W["values"])
    sides = np.stack([own[k] / lv.SIGNALS[k] for k in PARTS[:-1]], 2)
    turf = np.array([not m["neutral"] and country.get(m["h"]) == "NOR" and not is_grass(m["h"], m["utc"][:10]) for m in rows]) / lv.SIGNALS["turf"]
    return dict(gap=state["m"], var=state["v"], level=np.array([level[m["id"]] for m in rows]), x=np.column_stack([sides[:, 0] - sides[:, 1], turf]), season=np.array([m["season"] for m in rows]),
                proper=np.array([m["comp"] in lv.MAIN for m in rows]), y=np.array([0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m in rows]), scored=np.array([m["hg"] + m["ag"] for m in rows], float),
                day=np.array([np.datetime64(m["utc"][:10]).astype(int) for m in rows]), nor=np.array([(country.get(m["h"]) == "NOR") != (country.get(m["a"]) == "NOR") for m in rows]), id=np.array([m["id"] for m in rows])), forms


def page(D, more=None, years=range(2022, 2027)):
    """The page's odds (`europe_strengths.py`), walked forward: each season by the six before it. `more`: added to the gap."""
    import europe_strengths as es
    gap, s, out = D["gap"] + (0 if more is None else more), D["season"], np.full(len(D["y"]), np.nan)
    for T in years:
        k, now = (s < T) & (s >= T - 6), s == T
        w = es.fit(gap, D["var"], D["level"], D["x"], D["proper"], D["y"], D["scored"], k)
        out[now] = st.loss(es.price(w, *(v[now] for v in (gap, D["var"], D["level"], D["x"], D["proper"]))), D["y"][now])
    return out


def table(label, d, D):
    s, pr = D["season"], D["proper"]
    for lab, on in (("all", s >= 2022), ("proper", (s >= 2022) & pr), ("qualifying", (s >= 2022) & ~pr), ("Norwegian clubs", (s >= 2022) & D["nor"])):
        cells = [f"{line(d[on], D['day'][on])} n {on.sum()}"] + [f"{d[on & g].mean():+.4f} (t {st.tstat(d[on & g]):+.1f})" for g in (s < 2025, s >= 2025)]
        print(f"{label:44s} {lab:16s}", " | ".join(cells), flush=True)


def _page_job(a):
    D, _ = rounds(*a)
    return D, page(D), st.loss(st.odds(D["gap"], D["var"], [0.0, 1.4, 0, .04, 1]), D["y"])


def europe():
    jobs = [("today",), ("v10",), ("reference",), ("candidate",), ("candidate", True)]
    with ProcessPoolExecutor(5) as pool:
        got = dict(zip(jobs, pool.map(_page_job, jobs)))
    D, base, _ = got[jobs[0]]
    print("the page's model today, 2022-2026:", round(float(np.nanmean(base[D["season"] >= 2022])), 4))
    for j in jobs[1:]:
        table(" ".join(map(str, j)).replace("True", "+ in UEFA's own matches") + " against today", got[j][1] - base, D)
    table("candidate against its reference", got[jobs[3]][1] - got[jobs[2]][1], D)
    np.savez(O / "europe.npz", **{"_".join(map(str, j)): got[j][1] for j in jobs}, **{k: D[k] for k in ("season", "proper", "nor", "day", "id")})


# ------------------------------------------------------------ C: recent play
FRESH = 60                                        # days a club's form holds (`model/box_share.py`)


def club_forms(rows, counts, half):
    """`plain_box.forms`, each club's own number: match -> (home, away) before it, and club -> (days, number after that day's matches)."""
    import plain_box as pb
    short, out, after = .5 ** (1 / half), {}, defaultdict(lambda: ([], []))
    club, home, seen, season = defaultdict(lambda: [0.0] * 4), 0.0, 0.0, None
    say = lambda t: club[t][0] / (club[t][1] + pb.K) if club[t][1] >= .5 else np.nan
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["utc"][:10] == rows[i]["utc"][:10]:
            j += 1
        same, i = rows[i:j], j
        if same[0]["season"] != season:
            season = same[0]["season"]
            for c in club.values():
                c[:] = [v * pb.SEASON for v in c]
        for m in same:
            out[m["id"]] = say(m["h"]), say(m["a"])
        for m in same:
            h, a = m["h"], m["a"]
            if m["id"] in counts:
                x, y = counts[m["id"]]
                edge, more = home / seen if seen else 0.0, (x + 2) / (x + y + 4) - .5
                usual = {t: club[t][2] / (club[t][3] + pb.K) if club[t][3] >= .5 else 0.0 for t in (h, a)}
                for t, v in ((h, more - edge + usual[a]), (a, -more + edge + usual[h])):
                    c = club[t]
                    c[:] = [c[0] * short + v, c[1] * short + 1, c[2] * pb.LONG + v, c[3] * pb.LONG + 1]
                home, seen = home * pb.MEAN + more, seen * pb.MEAN + 1
            else:
                for t in (h, a):
                    c = club[t]
                    c[:] = [c[0] * short, c[1] * short, c[2] * pb.LONG, c[3] * pb.LONG]
                home, seen = home * pb.MEAN, seen * pb.MEAN
            for t in (h, a):
                after[t][0].append(m["utc"][:10])
                after[t][1].append(say(t))
    return out, dict(after)


def recent(half=None, name="today"):
    """Main numbers of C, then what is printed beside them; `half`: one half-life alone, so that they can run side by side."""
    import bisect
    start()
    D, forms = rounds(name)
    got = json.loads((O / "settings.json").read_text())
    rate = got["v10"] if name == "today" else got[name]
    base = page(D)
    rows = [m for m in W["matches"] if m["comp"]]
    league_rows = {n: [m for m in W["by"][n] if m["comp"] is None and m["season"] >= 2021] for n in [*W["with"], "NOR"]}
    arrays = {n: league(n, rate, True) for n in W["with"]}
    for count, half in [(c, h) for h in (3, 2, 5, 8) for c in ("shots", "box_touches") if half in (None, str(h))]:
        j, before, after = COUNTS.index(count), {}, {}
        for n, rs in league_rows.items():
            counts = {m["id"]: W["stats"][m["id"]][j] for m in rs if m["id"] in W["stats"] and np.isfinite(W["stats"][m["id"]][j]).all() and W["stats"][m["id"]][j].sum() > 0}
            b, a = club_forms(rs, counts, half)
            before |= b
            after |= a
        L = []
        for n, (a, ids, _) in arrays.items():
            for (g, v, s, day, y), i in zip(a, ids):
                f = before.get(i)
                if f and None not in f and np.isfinite(f).all():
                    m = W["told"][i]
                    x = W["xg"].get(i)
                    L.append((day, g, f[0] - f[1], m["hg"] - m["ag"] if not x else .25 * (m["hg"] - m["ag"]) + .75 * (x[0] - x[1]), m["hg"] - m["ag"]))
        L = np.array(L)
        add, taught = np.zeros(len(rows)), {}
        known = np.zeros((len(rows), 2), bool)
        excess = np.full((len(rows), 2), np.nan)
        for T in range(2022, 2027):
            now = D["season"] == T
            k = L[:, 0] < D["day"][now].min()
            d, g, x, margin, goals = L[k].T
            b = np.polyfit(g, x, 1)[0]
            bend = 1.33 * np.cosh(g / 2)
            A = np.column_stack([np.ones(len(g)), g, x]) * bend[:, None] ** .5
            z = (margin - 2 * 1.33 * np.sinh(g / 2)) / bend * bend ** .5
            q, *_ = np.linalg.lstsq(A, z, rcond=None)
            e = z - A @ q
            taught[T] = q[2], q[2] / (np.linalg.inv(A.T @ A)[2, 2] * e.var()) ** .5, len(g), b
            for i in np.flatnonzero(now):
                m, day = rows[i], rows[i]["utc"][:10]
                for side, c in enumerate((m["h"], m["a"])):
                    if c in after and c in forms:
                        u, v = bisect.bisect_left(after[c][0], day) - 1, bisect.bisect_left(forms[c][0], day) - 1
                        if u >= 0 and v >= 0 and D["day"][i] - np.datetime64(after[c][0][u]).astype(int) <= FRESH and np.isfinite(after[c][1][u]):
                            excess[i, side], known[i, side] = after[c][1][u] - b * forms[c][1][v], True
            add[now] = .8 * q[2] * (np.nan_to_num(excess[now, 0]) - np.nan_to_num(excess[now, 1]))
        print(f"{count}, half-life {half}: taught " + ", ".join(f"{T}: {v[0]:+.2f} (t {v[1]:+.1f}, n {v[2]}, b {v[3]:+.3f})" for T, v in taught.items() if T in (2022, 2024, 2026))
              + f"; known for both sides in {known.all(1)[D['season'] >= 2022].sum()}, one in {(known.sum(1) == 1)[D['season'] >= 2022].sum()}; sd {add[known.any(1)].std():.3f}")
        for part in ((1, .5, 1.5) if half == 3 else (1,)):
            d = page(D, part * add) - base
            star = "*" if (half, part) == (3, 1) else " "
            if star == "*":
                table(f"{star} {count}, half-life {half}, {part} of it", d, D)
            else:
                s = D["season"]
                print(f"  {count}, half-life {half}, {part} of it: {d[s >= 2022].mean():+.4f} (t {st.tstat(d[s >= 2022]):+.1f}) | {d[(s >= 2022) & (s < 2025)].mean():+.4f} | {d[s >= 2025].mean():+.4f}", flush=True)
        if half == 3:
            np.savez(O / f"recent_{count}_{name}.npz", add=add, known=known, id=D["id"])


def same_forms():
    """`club_forms` against `plain_box.forms` on one league."""
    import plain_box as pb
    start()
    rs = [m for m in W["by"]["ENG"] if m["comp"] is None and m["season"] >= 2021]
    j = COUNTS.index("box_touches")
    counts = {m["id"]: W["stats"][m["id"]][j] for m in rs if m["id"] in W["stats"] and np.isfinite(W["stats"][m["id"]][j]).all()}
    a, _ = club_forms(rs, counts, 8)
    b = pb.forms([(m["utc"][:10], m["season"], m["id"], m["h"], m["a"]) for m in rs], counts)
    d = np.array([(x[0] - x[1], b[i]) for i, x in a.items()])
    print("recent play here and in plain_box.py: largest difference", np.nanmax(abs(d[:, 0] - d[:, 1])), "on", np.isfinite(d).all(1).sum())


# ------------------------------------------------------------ the rest of the checks, and why
def _dealt(how):
    def change(rows, xg, stats):
        rng, out = np.random.default_rng(7), dict(stats)
        mine = [m for m in rows if m["comp"] is None and m["id"] in stats]
        if how == "made up":                                      # another match's numbers, same league and season
            for T in {m["season"] for m in mine}:
                ids = [m["id"] for m in mine if m["season"] == T]
                out |= dict(zip(ids, [stats[i] for i in rng.permutation(ids)]))
        else:                                                     # the home side's next result hidden in this match's touches
            ahead = {}
            for m in reversed([m for m in rows if m["comp"] is None]):
                if m["id"] in stats and m["h"] in ahead:
                    v = stats[m["id"]].copy()
                    v[COUNTS.index("box_touches")] = 25 + 6 * ahead[m["h"]], 25 - 6 * ahead[m["h"]]
                    out[m["id"]] = np.maximum(v, 0)
                ahead[m["h"]], ahead[m["a"]] = m["hg"] - m["ag"], m["ag"] - m["hg"]
        return rows, xg, out
    return change


def _dealt_job(how):
    start()
    got = json.loads((O / "settings.json").read_text())
    a = np.concatenate([league(n, got["candidate"], noise=_dealt(how) if how else None) for n in W["with"]])
    return losses(a, range(2022, 2027)), a[:, 2]


def rest():
    with ProcessPoolExecutor(3) as pool:
        (true, s), (made, _), (leak, _) = pool.map(_dealt_job, (None, "made up", "leak"))
    for lab, v in (("touches dealt to other matches", made), ("the next result hidden in them", leak)):
        print(f"{lab}: {np.nanmean((v - true)[s >= 2022]):+.5f} against the true ones, {np.nanmean((v - true)[s >= 2025]):+.5f} on 2025-2026")
    start()
    moved = after = n = 0
    for c in ("ENG", "SWE", "POL"):                               # recent play: noise from 2025's first day on
        rows = [m for m in W["by"][c] if m["comp"] is None and m["season"] >= 2021]
        first = min(m["utc"][:10] for m in rows if m["season"] == 2025)
        _, _, odd = _noise(first)(rows, {}, W["stats"])
        j = COUNTS.index("shots")
        pick = lambda q: {m["id"]: q[m["id"]][j] for m in rows if m["id"] in q and np.isfinite(q[m["id"]][j]).all()}
        a, b = club_forms(rows, pick(W["stats"]), 3)[0], club_forms(rows, pick(odd), 3)[0]
        for m in rows:
            same = np.array_equal(a[m["id"]], b[m["id"]], equal_nan=True)
            if m["utc"][:10] <= first:
                moved, n = moved + (not same), n + 1
            else:
                after += not same
    print(f"recent play, noise from 2025's first day on: {moved} of {n} changed up to it, {after} after it")
    z, rows = np.load(O / "europe.npz"), {m["id"]: m for m in W["matches"] if m["comp"]}
    both = np.array([all(W["country"].get(rows[i][t]) in W["with"] for t in "ha") for i in z["id"].tolist()])
    D = {k: z[k] for k in ("season", "proper", "nor", "day")}
    table("candidate against reference, both clubs with counts", np.where(both, z["candidate"] - z["reference"], np.nan)[both], {k: v[both] for k, v in D.items()})
    for T in range(2022, 2027):
        on = D["season"] == T
        print(T, on.sum(), f"v10 against today {(z['v10'] - z['today'])[on].mean():+.4f}", f"candidate against today {(z['candidate'] - z['today'])[on].mean():+.4f}")


def _live_job(a):
    name, parts = a
    D, _ = rounds(name)
    D["x"] = D["x"] * np.array([p in parts for p in PARTS])
    return D, page(D)


def live():
    """Thought of after B's scores: the page's odds from what the site keeps up to date by itself (v10.0's ratings; no squad values, which are a file made by hand)."""
    jobs = [("today", PARTS), ("v10", PARTS), ("v10", ("dominance", "europe", "turf")), ("v10", ())]
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(_live_job, jobs))
    D, base = got[0]
    for (name, parts), (_, v) in zip(jobs[1:], got[1:]):
        table(f"{name}, {'every part' if parts == PARTS else 'no squad value' if parts else 'the ratings alone'}, against today", v - base, D)


# ------------------------------------------------------------ the release
def _result_job(a):
    setting, group = a
    x = rated(setting, group)
    return x, losses(x, range(2022, 2027))


def results():
    """R1: how noisy a result is where there is no xG."""
    got = json.loads((O / "settings.json").read_text())
    best = got["candidate"]
    with_xg = best["r"] * best["r_xg"]
    of = lambda r: best | {"r": r, "r_xg": with_xg / r}
    grid = (2, 2.4, 2.9, 3.5)
    with ProcessPoolExecutor(8) as pool:
        rest_ = dict(zip(grid, pool.map(_result_job, [(of(r), "rest") for r in grid])))
        tops = dict(zip(grid, pool.map(_result_job, [(of(r), "with") for r in grid])))
    for lab, d, ref in (("the other leagues", rest_, 2), ("the 27 leagues", tops, 2.9)):
        for r in grid:
            s, v = d[r][0][:, 2], d[r][1] - d[ref][1]
            print(f"{lab}, {r} against {ref}: " + "; ".join(f"{t} n {(k & ~np.isnan(v)).sum()} {np.nanmean(v[k]):+.5f} (t {st.tstat(v[k & ~np.isnan(v)]):+.1f})" for t, k in (("2022-2024", (s >= 2022) & (s < 2025)), ("2025-2026", s >= 2025))))

    keep = of(2)
    (O / "settings.json").write_text(json.dumps(got | {"final": keep}, indent=1))


def _parts_job(a):
    """One way of making the odds: which parts, and tempo or not -> log loss and the squared error of the goals, season by season on the six before."""
    import europe_strengths as es
    parts, tempo, years = a
    with (O / "final.pkl").open("rb") as f:
        D = pickle.load(f)
    x, level, s = D["x"] * np.array([p in parts for p in PARTS]), D["level"] if tempo else D["level"] * 0, D["season"]
    out = np.full((2, len(s)), np.nan)
    for T in years:
        k, now = (s < T) & (s >= T - 6), s == T
        w = es.fit(D["gap"], D["var"], level, x, D["proper"], D["y"], D["scored"], k)
        out[0, now] = st.loss(es.price(w, *(v[now] for v in (D["gap"], D["var"], level, x, D["proper"]))), D["y"][now])
        out[1, now] = (es.total(w, D["gap"][now], D["var"][now], level[now], x[now]) - D["scored"][now]) ** 2
    return out


def parts(*out_together):
    """R2: the odds without each part. With names: those left out together."""
    if not (O / "final.pkl").exists():
        D, _ = rounds("final", True)
        pickle.dump(D, (O / "final.pkl").open("wb"))
    every_, years = (*PARTS, "tempo"), range(2022, 2027)
    ways = {"everything": ()} | ({" and ".join(out_together): out_together} if out_together else {k: (k,) for k in every_})
    jobs = [(w, T) for w in ways for T in years]
    with ProcessPoolExecutor(WORKERS) as pool:
        got = list(pool.map(_parts_job, [(tuple(p for p in PARTS if p not in ways[w]), "tempo" not in ways[w], (T,)) for w, T in jobs]))
    whole = {w: np.nansum([g for (v, _), g in zip(jobs, got) if v == w], 0) for w in ways}
    D = pickle.load((O / "final.pkl").open("rb"))
    print("everything:", round(float(whole["everything"][0][D["season"] >= 2022].mean()), 4))
    for w in list(ways)[1:]:
        table(f"without {w}", whole[w][0] - whole["everything"][0], D)
        d = (whole[w][1] - whole["everything"][1])[D["season"] >= 2022]
        print(f"{'':44s} the goals' squared error {d.mean():+.4f} (t {st.tstat(d):+.1f})")


def same_as_live():
    """The site's own code (`model/europe_rating.py`) on the same matches, against this file's: the gaps of every league match and European one."""
    from elitetracker.model import europe_rating as rating
    start()
    j, xg = COUNTS.index("box_touches"), W["xg"]
    def row(m):
        x = m["xg"] if m["comp"] else xg.get(m["id"])
        v = W["stats"].get(m["id"])
        on = v is not None and np.isfinite(v[j]).all() and (m["comp"] or m["country"] in [*W["with"], "NOR"])
        return rating.Result(m["utc"][:10], m["h"], m["a"], m["hg"], m["ag"], m["season"], m["country"], m["comp"], tuple(map(float, x)) if x else None, bool(m["neutral"]), tuple(map(float, v[j])) if on else None)
    rows = [row(m) for m in W["matches"]]
    t0 = time.time()
    forms = rating.league_forms(rows)
    found = rating.europe(rows, W["country"], forms, W["coef"][min(W["coef"])])
    t1 = time.time()
    with (O / "final.pkl").open("rb") as f:
        D = pickle.load(f)
    mine = np.array([(m.gap, m.doubt) for m in found.meetings])
    print(f"{len(mine)} European matches, {t1 - t0:.1f} s: largest difference in the gap {np.abs(mine[:, 0] - D['gap']).max():.1e}, in its variance {np.abs(mine[:, 1] - D['var']).max():.1e}")
    pickle.dump(dict(rows=rows, found=found, ids=[m["id"] for m in W["matches"] if m["comp"]]), (O / "live.pkl").open("wb"))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"build": build, "check": check, "choose": choose, "leagues": leagues, "europe": europe, "recent": recent, "same": same_forms, "rest": rest, "live": live, "results": results, "parts": parts, "live_code": same_as_live}[a[0]](*a[1:])
