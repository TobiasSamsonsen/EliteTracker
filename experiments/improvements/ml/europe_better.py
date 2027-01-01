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
GRID = dict(xg=(.5, .6, .7, .75, .8, .9, 1), r=(1.4, 1.7, 2, 2.4, 2.9), r_xg=(.3, .4, .5, .6, .7, .85))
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


def _job(args):
    return league(*args)


def every(pool, settings, leagues):
    """Each setting on every league -> one array a setting: gap, variance, season, day, outcome, league."""
    jobs = [(n, s) for n in leagues for s in settings]
    got = list(pool.map(_job, jobs, chunksize=1))
    out = []
    for i in range(len(settings)):
        part = [np.column_stack([got[k * len(settings) + i], np.full(len(got[k * len(settings) + i]), k)]) for k in range(len(leagues))]
        out.append(np.concatenate(part))
    return out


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
def cost(a):
    return float(np.nanmean(losses(a, (2022, 2023, 2024))))


def descend(pool, now, grid, best, sweeps=3):
    for sweep in range(sweeps):
        moves = [(k, v) for k, vs in grid.items() for v in vs if v != now.get(k, 0) and sum(now.get(c, 0) for c in COUNTS if c != k) + (v if k in COUNTS else 0) <= 1]
        gains = {}
        for a, (k, v) in zip(every(pool, [now | {k: v} for k, v in moves], W["with"]), moves):
            c = cost(a)
            if c < best - 5e-6 and c < gains.get(k, (9,))[0]:
                gains[k] = (c, v)
        if not gains:
            break
        order = sorted(gains.items(), key=lambda t: t[1][0])
        tries = [now | {k: v for k, (_, v) in order[:n]} for n in range(1, len(order) + 1)]
        tries = [t for t in tries if sum(t.get(c, 0) for c in COUNTS) <= 1]
        got = [cost(a) for a in every(pool, tries, W["with"])]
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
            first = cost(every(pool, [now], W["with"])[0])
            print(f"v10.0's constants: {first:.5f} ({time.time() - t0:.0f} s)", flush=True)
            ref, best = descend(pool, now, GRID, first, sweeps=4)
            keep(reference=ref, reference_cost=best, v10=now, v10_cost=first)
        ref, best = got["reference"], got["reference_cost"]
        if "alone" not in got:
            tries = [(c, z) for c in COUNTS for z in SHARES[1:] + (.75, 1)]
            table = defaultdict(dict)
            for (c, z), a in zip(tries, every(pool, [ref | {c: z} for c, z in tries], W["with"])):
                table[c][z] = cost(a) - best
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
        arrays = dict(zip(names, every(pool, [got["v10"], got["reference"], got["candidate"], *alone.values()], W["with"])))
    L = {k: losses(a, range(2022, 2027)) for k, a in arrays.items()}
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


if __name__ == "__main__":
    a = sys.argv[1:]
    {"build": build, "check": check, "choose": choose, "leagues": leagues}[a[0]](*a[1:])
