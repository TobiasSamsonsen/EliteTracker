"""Does Europe want a model tuned for itself? (research only) After `europe_odds2.py`'s sources:

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/europe_tuning.py [joint]

The European odds (`europe_goals.py`: league coefficient, league width, turf and what earlier European matches showed, through
two Poissons) have a shape of their own but constants copied from the Norwegian model: the league Elo's K, home edge and
carry-over, the half xG, the 0.7 a season. Here each is swept, then the shape: how the goals follow the gap, a fit for the
competitions proper instead of qualifying and all, recent seasons counting more, and a last calibration of favourites and draws.

Walk-forward: a season is priced from the seasons before it. Each family is also run as it would have been used, every season
from 2021 at the setting best on the tested seasons before it ("picked").
"""
from __future__ import annotations

import math
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_odds2 as q  # noqa: E402

BASE = dict(k=20.0, hfa=60.0, keep=0.88, ku=0.2, kc=0.03, xg=0.5, fade=0.7, parts=("coef", "std", "turf"), half=None, last=5,
            weight=None, goals=(), calibrate=None, blend=0.0)
MAIN = ("cl", "el", "ecl")
SHARED: dict = {}


def poisson(x: np.ndarray, y: np.ndarray, weight: np.ndarray) -> np.ndarray:
    w = np.zeros(x.shape[1])
    w[0] = 0.3
    for _ in range(40):
        mu = np.exp(np.clip(x @ w, -4, 3))
        w += np.linalg.solve(x.T @ (x * (weight * mu)[:, None]) + 1e-6 * np.eye(len(w)), x.T @ (weight * (y - mu)))
    return w


def goal_columns(gap, home, main, extra) -> np.ndarray:
    """The home side's row; the away side's is the same with gap and home turned."""
    cols = [np.ones_like(gap), gap, home / 2]
    for name in extra:
        cols.append({"steeper": gap * np.abs(gap), "mismatch": np.abs(gap), "main": main, "main*gap": main * gap, "main*home": main * home / 2}[name])
    return np.stack(cols, 1)


FACT = np.array([math.factorial(i) for i in range(13)], float)


def grid_odds(lam: np.ndarray, mu: np.ndarray, rho: float = 0.0) -> np.ndarray:
    k = np.arange(13)
    a = np.exp(-lam[:, None]) * lam[:, None] ** k / FACT
    b = np.exp(-mu[:, None]) * mu[:, None] ** k / FACT
    g = a[:, :, None] * b[:, None, :]
    if rho:
        g[:, 0, 0] *= 1 - lam * mu * rho
        g[:, 0, 1] *= 1 + lam * rho
        g[:, 1, 0] *= 1 + mu * rho
        g[:, 1, 1] *= 1 - rho
    p = np.stack([np.tril(g, -1).sum((1, 2)), np.trace(g, axis1=1, axis2=2), np.triu(g, 1).sum((1, 2))], 1)
    return p / p.sum(1, keepdims=True)


def calibrated(p: np.ndarray, w: np.ndarray) -> np.ndarray:
    """w: temperature, draw, home."""
    z = np.log(np.clip(p, 1e-9, 1)) * w[0]
    z[:, 1] += w[1]
    z[:, 0] += w[2]
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


def calibration(p, y, weight, free) -> np.ndarray:
    w, step = np.array([1.0, 0.0, 0.0]), 0.2
    loss = lambda v: float(-(weight * np.log(calibrated(p, v)[np.arange(len(y)), y])).sum() / weight.sum()) + 1e-3 * ((v[0] - 1) ** 2 + v[1] ** 2 + v[2] ** 2)
    best = loss(w)
    while step > 0.004:                       # three numbers at most: a plain pattern search
        moved = False
        for i in free:
            for d in (step, -step):
                v = w.copy()
                v[i] += d
                if (now := loss(v)) < best - 1e-9:
                    w, best, moved = v, now, True
        if not moved:
            step /= 2
    return w


def rows_for(k: float, hfa: float, keep: float):
    key = (k, hfa, keep)
    if key not in SHARED:
        e.K_DOM, e.HFA_DOM, e.KEEP = key
        rows, *_ = q.build()
        q.start(rows)
        SHARED[key] = q.R["rows"]
        SHARED.setdefault("order", [k for k in SHARED if isinstance(k, tuple)])
    return SHARED[key]


def walk(job) -> tuple[str, np.ndarray, dict]:
    name, change = job
    o = {**BASE, **change}
    rows = rows_for(o["k"], o["hfa"], o["keep"])
    y, s = np.array([r["y"] for r in rows]), np.array([r["season"] for r in rows])
    home = np.array([r["home"] for r in rows])
    main = np.array([float(r["comp"] in MAIN) for r in rows])
    hg, ag = (np.array([r[k] for r in rows], float) for k in ("hg", "ag"))
    x = np.stack([home] + [q.column(rows, p) for p in o["parts"]] + ([main * home] if o.get("own_home") else []), 1)
    out, told = np.full((len(rows), 3), np.nan), {}
    first = 2016 if o["calibrate"] else q.FIRST_TEST
    for test in range(first, int(s.max()) + 1):
        upto = int(np.searchsorted(s, test, side="right"))
        tr, te = np.flatnonzero(s < test), np.flatnonzero(s == test)
        weight = 0.5 ** ((test - 1 - s[tr]) / o["half"]) if o["half"] else np.ones(len(tr))
        w = fit_logit(x[tr], y[tr], weight)
        z = x[:upto] @ w[1:]
        full = z + q.online(rows[:upto], z, w[0], o["ku"], o["kc"], 0.0, half_xg=o["xg"], keep=o["fade"])
        gap = full - w[1] * home[:upto]
        past = tr[s[tr] >= test - o["last"]]
        gw = np.ones(len(past)) if o["weight"] is None else np.where(main[past] > 0, 1.0, o["weight"])
        a = goal_columns(gap, home[:upto], main[:upto], o["goals"])
        b = goal_columns(-gap, -home[:upto], main[:upto], o["goals"])
        g = poisson(np.concatenate([a[past], b[past]]), np.concatenate([hg[past], ag[past]]), np.concatenate([gw, gw]))
        p = grid_odds(np.exp(a[te] @ g), np.exp(b[te] @ g), o.get("rho", 0.0))
        if o["blend"]:
            m = p ** (1 - o["blend"]) * e.probs(np.array([w[0], 1.0]), full[te][:, None]) ** o["blend"]
            p = m / m.sum(1, keepdims=True)
        out[te] = p
    if o["calibrate"]:                        # on the odds of the seasons before, as they were given then
        raw = out.copy()
        for test in range(q.FIRST_TEST, int(s.max()) + 1):
            past, te = np.flatnonzero((s < test) & (s >= first)), s == test
            free, only_main = o["calibrate"]
            cw = np.where(main[past] > 0, 1.0, 0.0 if only_main else 1.0)
            c = calibration(raw[past], y[past], cw, free)
            told[test] = c.round(2).tolist()
            out[te] = calibrated(raw[te], c)
        out[s < q.FIRST_TEST] = np.nan
    ids = {r["id"]: i for i, r in enumerate(rows)}
    order = [ids[i] for i in SHARED["ids"]]
    return name, out[order], told


def fit_logit(x, y, weight):
    if (weight == 1).all():
        return e.fit(x, y)
    keep = e.probs                             # e.fit, weighted: the loss is the only thing that changes
    n = x.shape[1] + 1
    w = np.zeros(n)
    w[0] = -0.5
    loss = lambda v: -np.sum(weight * np.log(keep(v, x)[np.arange(len(y)), y])) / weight.sum() + 1e-3 * float(v[2:] @ v[2:])
    eps = 1e-4
    for _ in range(25):
        base, eye = loss(w), np.eye(n) * eps
        up, dn = [loss(w + eye[i]) for i in range(n)], [loss(w - eye[i]) for i in range(n)]
        g = np.array([(a - b) / (2 * eps) for a, b in zip(up, dn)])
        h = np.diag([(a - 2 * base + b) / eps ** 2 for a, b in zip(up, dn)])
        for i in range(n):
            for j in range(i):
                h[i, j] = h[j, i] = (loss(w + eye[i] + eye[j]) - up[i] - up[j] + base) / eps ** 2
        step = np.linalg.solve(h + 1e-6 * np.eye(n), g)
        size = 1.0
        while loss(w - size * step) > base and size > 1e-3:
            size /= 2
        w = w - size * step
        if np.abs(step).max() < 1e-5:
            break
    return w


FAMILIES = {
    "league Elo's K": [(f"K {k:g}", dict(k=float(k))) for k in (10, 15, 28, 40)],
    "league Elo's home edge": [(f"home {h}", dict(hfa=float(h))) for h in (40, 80, 100)],
    "carry-over between seasons": [(f"keep {v}", dict(keep=v)) for v in (0.7, 0.8, 0.95, 1.0)],
    "xG in the European update": [(f"xG {v}", dict(xg=v)) for v in (0.0, 0.25, 0.75, 1.0)],
    "European memory a season": [(f"fade {v}", dict(fade=v)) for v in (0.4, 0.55, 0.85, 1.0)],
    "European step, club": [(f"ku {v}", dict(ku=v)) for v in (0.1, 0.15, 0.28, 0.4)],
    "European step, country": [(f"kc {v}", dict(kc=v)) for v in (0.0, 0.015, 0.05, 0.08)],
    "older seasons fade in the weights": [(f"half-life {v}", dict(half=float(v))) for v in (2, 4, 8)],
    "goals fitted on": [(f"last {v}", dict(last=v)) for v in (3, 8, 20)],
    "goals fitted on the competitions proper": [(f"qualifying x{v}", dict(weight=v)) for v in (0.0, 0.25, 0.5)],
    "goals' shape": [("steeper", dict(goals=("steeper",))), ("mismatch", dict(goals=("mismatch",))), ("proper: level", dict(goals=("main",))),
                     ("proper: level, slope", dict(goals=("main", "main*gap"))), ("proper: level, slope, home", dict(goals=("main", "main*gap", "main*home")))],
    "low scores (rho)": [(f"rho {v}", dict(rho=v)) for v in (-0.08, -0.04, 0.04, 0.08)],
    "blend with the ordered logit": [(f"blend {v}", dict(blend=v)) for v in (0.25, 0.5, 0.75, 1.0)],
    "last calibration": [("temperature", dict(calibrate=((0,), False))), ("draws", dict(calibrate=((1,), False))),
                         ("temperature, draws", dict(calibrate=((0, 1), False))), ("temperature, draws, home", dict(calibrate=((0, 1, 2), False))),
                         ("the same on the competitions proper", dict(calibrate=((0, 1, 2), True)))],
}

# What the sweep left standing, together (`joint`): they lean on the same fault, so their gains do not add up.
_S = dict(goals=("steeper",))
JOINT = {"together": [(n, c) for n, c in (
    ("steeper", _S), ("steeper, ku 0.15", {**_S, "ku": 0.15}), ("steeper, ku 0.1", {**_S, "ku": 0.1}),
    *((f"steeper, rho {v}", {**_S, "rho": v}) for v in (0.04, 0.08, 0.12)),
    *((f"steeper, ku 0.15, rho {v}", {**_S, "ku": 0.15, "rho": v}) for v in (0.04, 0.08, 0.12)),
    ("ku 0.15, rho 0.08", dict(ku=0.15, rho=0.08)),
    ("steeper, ku 0.15, rho 0.08, last 3", {**_S, "ku": 0.15, "rho": 0.08, "last": 3}),
    ("steeper, ku 0.15, rho 0.08, last 8", {**_S, "ku": 0.15, "rho": 0.08, "last": 8}),
    ("steeper, ku 0.15, rho 0.08, qualifying x0.25", {**_S, "ku": 0.15, "rho": 0.08, "weight": 0.25}),
    ("steeper, ku 0.15, rho 0.08, half-life 4", {**_S, "ku": 0.15, "rho": 0.08, "half": 4.0}),
    ("steeper, ku 0.15, rho 0.08, fade 0.85", {**_S, "ku": 0.15, "rho": 0.08, "fade": 0.85}),
    ("steeper, ku 0.15, rho 0.08, temperature", {**_S, "ku": 0.15, "rho": 0.08, "calibrate": ((0,), False)}),
    ("steeper, ku 0.15, rho 0.08, no width", {**_S, "ku": 0.15, "rho": 0.08, "parts": ("coef", "dom", "turf")}),
    ("steeper, ku 0.15, rho 0.08, no turf", {**_S, "ku": 0.15, "rho": 0.08, "parts": ("coef", "std")}),
)]}


def tstat(d) -> float:
    return float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))) if len(d) > 2 and d.std() else 0.0


def prepare() -> dict:
    """Everything a worker needs, built once: the rows under every league Elo asked for."""
    ratings, loaded = q.site_ratings(), q.load()
    q.site_ratings, q.load = lambda: ratings, lambda: loaded
    keys = {tuple({**BASE, **c}[k] for k in ("k", "hfa", "keep")) for fam in FAMILIES.values() for _, c in fam} | {(20.0, 60.0, 0.88)}
    for key in sorted(keys):
        rows_for(*key)
    SHARED["ids"] = [r["id"] for r in SHARED[20.0, 60.0, 0.88]]
    return SHARED


def start(shared) -> None:
    SHARED.update(shared)


def show(done, windows, y, names) -> None:
    for name in names:
        p = done[name][0]
        for w in ("proper", "proper 2024+"):
            k, cells = windows[w], []
            for label, side in (("home win", 0), ("away win", 2)):
                bins = [k & (p[:, side] >= lo) & (p[:, side] < lo + 0.1) for lo in np.arange(0.3, 0.95, 0.1)]
                cells.append(f"{label} said/was " + " ".join(f"{p[m, side].mean():.2f}/{np.mean(y[m] == side):.2f}({m.sum()})" for m in bins if m.sum() > 15))
            print(f"{name}, {w}: draws {p[k, 1].mean():.3f}/{np.mean(y[k] == 1):.3f}; " + "; ".join(cells))


def main() -> None:
    if joint := "joint" in sys.argv:
        FAMILIES.clear()
        FAMILIES.update(JOINT)
    shared = prepare()
    rows = shared[20.0, 60.0, 0.88]
    y, s = np.array([r["y"] for r in rows]), np.array([r["season"] for r in rows])
    main_ = np.array([r["comp"] in MAIN for r in rows])
    nor = np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    tested = s >= q.FIRST_TEST
    windows = {"all": tested, "proper": tested & main_, "proper 2024+": main_ & (s >= 2024), "Norway": tested & nor}
    jobs = [("shipped", {})] + [j for fam in FAMILIES.values() for j in fam]
    with Pool(6, start, (shared,)) as pool:
        done = {name: (p, told) for name, p, told in pool.imap(walk, jobs, chunksize=1)}
    loss = {name: -np.log(np.where(np.isnan(p), 1.0, p)[np.arange(len(y)), y]) for name, (p, _) in done.items()}
    base = loss["shipped"]
    print("log loss of the page's model:", ", ".join(f"{w} {base[k].mean():.4f} (n {k.sum()})" for w, k in windows.items()))
    print(f"{'':38}" + "".join(f"{w:>22}" for w in windows))
    for fam, items in FAMILIES.items():
        print(fam)
        for name, _ in items:
            d = loss[name] - base
            print(f"   {name:35}" + "".join(f"{d[k].mean():+13.5f} ({tstat(d[k]):+.2f})" for k in windows.values()))
        options = ["shipped"] + [n for n, _ in items]
        for sel, label in ((tested, "picked on all"), (tested & main_, "picked on proper")):
            got, picks = base.copy(), []
            for season in range(2021, int(s.max()) + 1):
                best = min(options, key=lambda n: (loss[n][sel & (s < season)].mean(), n != "shipped"))
                picks.append(best)
                got[s == season] = loss[best][s == season]
            d = got - base
            print(f"   {'> ' + label:35}" + "".join(f"{d[k & (s >= 2021)].mean():+13.5f} ({tstat(d[k & (s >= 2021)]):+.2f})" for k in windows.values()) + "  " + ", ".join(picks))
    if joint:
        show(done, windows, y, ("shipped", "steeper, ku 0.15", "steeper, ku 0.15, rho 0.08"))
        halves = [tested & (s <= 2021), tested & (s > 2021)]
        for name in ("steeper", "steeper, ku 0.15", "steeper, ku 0.15, rho 0.08"):
            d = loss[name] - base
            print(f"{name}: halves " + ", ".join(f"{d[h].mean():+.5f} ({tstat(d[h]):+.2f})" for h in halves) + "; by season "
                  + " ".join(f"{k}:{d[s == k].mean():+.4f}" for k in range(q.FIRST_TEST, int(s.max()) + 1)))
        np.savez_compressed("data/raw/europe_tuning_joint.npz", ids=np.array(shared["ids"]), **{f"p{i}": done[n][0] for i, (n, _) in enumerate(jobs)}, names=np.array([n for n, _ in jobs]))
        return
    print("last calibration, by season:", {n: done[n][1] for n, _ in FAMILIES["last calibration"][2:]})
    show(done, windows, y, ("shipped", "temperature, draws", "steeper"))
    np.savez_compressed("data/raw/europe_tuning.npz", ids=np.array(shared["ids"]), **{f"p{i}": done[n][0] for i, (n, _) in enumerate(jobs)}, names=np.array([n for n, _ in jobs]))


if __name__ == "__main__":
    main()
