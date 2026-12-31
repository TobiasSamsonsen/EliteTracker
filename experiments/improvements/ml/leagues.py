"""The same ratings and form for every league's matches, so that how to weigh them is learnt from 108,000 matches, not 5,000.

    leagues.py build               # -> out/ml/leagues.npz (every domestic match; ML environment)
    leagues.py learn dev|final     # -> out/ml/pooled_*.npz: the goal difference and total each kind of learner expects in the Norwegian matches
Constants are the textbook ones of features.py. Every season is learnt from matches played before its first Norwegian match day."""
import math
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np

warnings.filterwarnings("ignore")
H = "experiments/improvements/out/ml/"
HALF, KINDS, MEM = (60, 180, 500), ("goals", "xg"), (3, 8, 20, 50)
FORM = ("gd", "gf", "ga", "pts", "res", "xgd", "xgf", "xga", "over")


def country(job):
    c, h, a, day, season, hg, ag, xg, div = job
    clubs = np.unique(np.concatenate([h, a])); at = {k: i for i, k in enumerate(clubs)}
    h, a = np.array([at[k] for k in h]), np.array([at[k] for k in a])
    n, T = len(h), len(clubs)
    elo = {k: np.full(T, np.nan) for k in ("10", "20", "40", "margin", "xg")}
    po = {k: np.zeros((T, 2)) for k in ("slow", "fast", "xg")}
    A, B = {(k, q): np.zeros((T + 1, T + 1)) for k in KINDS for q in HALF}, {(k, q): np.zeros(T + 1) for k in KINDS for q in HALF}
    num, den = np.zeros((T, len(FORM), len(MEM))), np.zeros((T, len(FORM), len(MEM)))
    dec = .5 ** (1 / np.array(MEM, float))
    seen, last, inseason, lastseason, var = np.zeros(T), np.full(T, -99.), np.zeros(T), np.full(T, -1), np.full(T, 2.5)
    env = np.array([.35, 2.7, .25])                       # the league's home edge, goals, draws
    rows, i, prev, names = [], 0, None, None
    lam = np.diag([3.0] * T + [5.0]); prior = np.zeros(T + 1); prior[T] = .3
    while i < n:
        j = i
        while j < n and day[j] == day[i]:
            j += 1
        if prev is not None:
            for k in A:
                f = .5 ** ((day[i] - prev) / k[1]); A[k] *= f; B[k] *= f
        prev = day[i]
        for q in range(i, j):                             # a new season, a new club: half a step below the middle
            for t in (h[q], a[q]):
                if lastseason[t] != season[q]:
                    lastseason[t], inseason[t] = season[q], 0
                    num[t] *= .6; den[t] *= .6
                    if np.isnan(elo["20"][t]):
                        for k in elo:
                            elo[k][t] = 1500.0 if seen.sum() < 400 else 1430.0
                        prior[t] = 0.0 if seen.sum() < 400 else -.35
        if div is not None:                               # Norway's two divisions share one table of ratings
            for q in range(i, j):
                prior[h[q]] = prior[a[q]] = -.35 if div[q] else .35
        S = {k: np.linalg.solve(A[k] + lam, B[k] + lam @ prior) for k in A}
        val = num / (den + 1.5); val[den < .5] = np.nan
        for q in range(i, j):
            x, y = h[q], a[q]
            r = {f"elo_{k}": (elo[k][x] - elo[k][y]) / 100 for k in elo}
            for k, p in po.items():
                r[f"pois_{k}"] = p[x].sum() - p[y].sum(); r[f"pois_{k}_s"] = p[x, 0] - p[x, 1] + p[y, 0] - p[y, 1]
            for (k, z), s in S.items():
                r[f"ridge_{k}_{z}"] = s[x] - s[y]
            for u, name in enumerate(FORM):
                for v, z in enumerate(MEM):
                    r[f"{name}_{z}"] = val[x, u, v] - val[y, u, v]
                    if name in ("gf", "ga", "xgf", "xga") and z in (8, 50):
                        r[f"{name}_{z}_s"] = val[x, u, v] + val[y, u, v]
            rest = [min(28.0, day[q] - last[t]) for t in (x, y)]
            r |= {"rest": rest[0] - rest[1], "rest_short": (rest[0] <= 3) * 1. - (rest[1] <= 3), "played": inseason[x] - inseason[y], "round": (inseason[x] + inseason[y]) / 2, "seen": math.log1p(seen[x]) - math.log1p(seen[y]),
                  "seen_s": math.log1p(seen[x]) + math.log1p(seen[y]), "swings": var[x] - var[y], "env_home": env[0], "env_goals": env[1], "env_draw": env[2], "absgap": abs(S["goals", 180][x] - S["goals", 180][y] + .3),
                  "home_x_gap": env[0] * (S["goals", 180][x] - S["goals", 180][y]), "goals_x_gap": env[1] * (S["goals", 180][x] - S["goals", 180][y]), "early_x_gap": math.exp(-(inseason[x] + inseason[y]) / 10) * (S["goals", 180][x] - S["goals", 180][y])}
            names = names or list(r)
            rows.append(list(r.values()))
        for q in range(i, j):
            x, y, u, w = h[q], a[q], hg[q], ag[q]
            has = not np.isnan(xg[q, 0]); e = xg[q] if has else np.array([u, w], float)
            score = 1.0 if u > w else .5 if u == w else 0.0
            xs = 1 / (1 + math.exp(-1.0 * (e[0] - e[1]))) if has else score
            for k, size, z in (("10", 10, score), ("20", 20, score), ("40", 40, score), ("margin", 20 * (math.log1p(abs(u - w)) if u != w else .7), score), ("xg", 25, xs)):
                step = size * (z - 1 / (1 + 10 ** (-(elo[k][x] - elo[k][y] + 60) / 400))); elo[k][x] += step; elo[k][y] -= step
            for k, size, (g1, g2) in (("slow", .02, (u, w)), ("fast", .06, (u, w)), ("xg", .05, e)):
                p = po[k]; e1 = np.clip(g1 - math.exp(.3 + .22 + p[x, 0] - p[y, 1]), -3, 3); e2 = np.clip(g2 - math.exp(.3 + p[y, 0] - p[x, 1]), -3, 3)
                p[x, 0] += size * e1; p[y, 1] -= size * e1; p[y, 0] += size * e2; p[x, 1] -= size * e2
            z = np.zeros(T + 1); z[x], z[y], z[T] = 1, -1, 1
            m = float(np.clip(u - w, -4, 4))
            for k, target in (("goals", m), ("xg", .7 * (e[0] - e[1]) + .3 * (u - w) if has else m)):
                for v in HALF:
                    A[k, v] += np.outer(z, z); B[k, v] += z * target
            s = S["goals", 180]; ev = s[x] - s[y] + s[T]
            v50 = val[:, :, 3]
            for t, o, sg, gf, ga, xf, xa in ((x, y, 1, u, w, e[0], e[1]), (y, x, -1, w, u, e[1], e[0])):
                nz = np.nan_to_num
                f = [sg * (u - w) - sg * env[0], gf - env[1] / 2 - sg * env[0] / 2 - nz(v50[o, 2]), ga - env[1] / 2 + sg * env[0] / 2 - nz(v50[o, 1]), (3 if gf > ga else gf == ga) - 1.37 - sg * .35, sg * (m - ev)]
                f += [xf - xa - sg * env[0], xf - env[1] / 2 - sg * env[0] / 2 - nz(v50[o, 7]), xa - env[1] / 2 + sg * env[0] / 2 - nz(v50[o, 6]), (gf - ga) - (xf - xa)] if has else [np.nan] * 4
                f = np.array(f, float); ok = ~np.isnan(f)
                num[t] = num[t] * dec + np.where(ok, f, 0)[:, None]; den[t] = den[t] * dec + ok[:, None]
                seen[t] += 1; inseason[t] += 1; last[t] = day[q]; var[t] = .94 * var[t] + .06 * (m - ev) ** 2
            env += .004 * (np.array([m, u + w, u == w]) - env)
        i = j
    return c, np.array(rows, np.float32), names


def build():
    d, o = np.load(H + "general/all2.npz"), np.load(H + "general/no.npz")
    ob = dict(zip(o["id"].tolist(), o["obos"].tolist()))
    nat = d["nat"][d["h"]]
    keep = np.nonzero((nat == d["nat"][d["a"]]) & ~d["euro"])[0]
    keep = keep[np.lexsort((d["id"][keep], d["day"][keep]))]
    jobs, where = [], {}
    for c in np.unique(nat[keep]):
        k = keep[nat[keep] == c]; where[c] = k
        ids = d["id"][k]
        jobs.append((c, d["h"][k], d["a"][k], d["day"][k], d["season"][k], d["hg"][k], d["ag"][k], d["xg"][k], np.array([ob[i] for i in ids]) if ids[0] in ob else None))
    jobs.sort(key=lambda j: -len(j[1]))
    X = None
    with ProcessPoolExecutor(12) as pool:
        for c, r, names in pool.map(country, jobs):
            if X is None:
                X = np.full((len(d["h"]), r.shape[1]), np.nan, np.float32)
            X[where[c]] = r
    nor = np.isin(d["id"], o["id"])
    np.savez(H + "leagues.npz", X=X[keep], names=np.array(names), id=d["id"][keep], day=d["day"][keep], season=d["season"][keep], goals=np.column_stack([d["hg"], d["ag"]])[keep], xg=d["xg"][keep], nor=nor[keep], nat=nat[keep],
             obos=np.array([ob.get(i, False) for i in d["id"][keep]]))
    print(X[keep].shape)


def targets(z):
    """Goal difference and total as seen by goals and xG together, and how much a match counts."""
    g, x = z["goals"].astype(float), z["xg"].astype(float)
    has = ~np.isnan(x[:, 0])
    gd, gt = np.clip(g[:, 0] - g[:, 1], -5, 5), g.sum(1).clip(max=7)
    return np.where(has, .4 * gd + .6 * (x[:, 0] - x[:, 1]), gd), np.where(has, .4 * gt + .6 * x.sum(1), gt), np.where(has, 1.9, 1.0)


def fit_one(job):
    kind, T, only = job
    z = {k: v for k, v in np.load(H + "leagues.npz").items()}
    t0 = time.time()
    test = np.nonzero(z["nor"] & (z["season"] == T))[0]
    train = (z["day"] < z["day"][test].min()) & (z["season"] >= 2015)
    if only == "nor":
        train &= z["nor"]
    train = np.nonzero(train)[0]
    dy, ty, w = targets(z)
    w = w * .5 ** ((z["day"][test].min() - z["day"]) / 365 / 6)
    A, B = z["X"][train].astype(float), z["X"][test].astype(float)
    m, s = np.nanmean(A, 0), np.nanstd(A, 0) + 1e-9
    A, B = (np.clip(np.nan_to_num((M - m) / s), -5, 5) for M in (A, B))
    out = []
    for y in (dy, ty):
        if kind == "ridge":
            Aw = np.column_stack([A, np.ones(len(A)) * 30]); Bw = np.column_stack([B, np.ones(len(B)) * 30])
            G = (Aw * w[train][:, None]).T @ Aw + np.eye(Aw.shape[1]) * (300 if only == "all" else 100)
            out.append(Bw @ np.linalg.solve(G, (Aw * w[train][:, None]).T @ y[train]))
        elif kind == "lgbm":
            import lightgbm as lgb
            p = np.zeros(len(B))
            for sd in range(3):
                p += lgb.train(dict(objective="regression", verbose=-1, num_threads=4, seed=sd, learning_rate=.04, num_leaves=8, min_data_in_leaf=300, feature_fraction=.3, bagging_fraction=.6, bagging_freq=1, lambda_l2=50.),
                               lgb.Dataset(A, y[train], weight=w[train], params=dict(verbose=-1)), 220).predict(B) / 3
            out.append(p)
        elif kind == "mlp":
            import torch, torch.nn as nn
            torch.manual_seed(T); torch.set_num_threads(3)
            dv = "cuda" if torch.cuda.is_available() else "cpu"
            P, Q, yy, ww = (torch.tensor(v, dtype=torch.float32, device=dv) for v in (A, B, y[train], w[train] / w[train].mean()))
            K, D = 12, P.shape[1]
            W1, b1, W2, L, c0 = (nn.Parameter(v) for v in (torch.randn(K, D, 32, device=dv) / D ** .5, torch.zeros(K, 1, 32, device=dv), torch.zeros(K, 32, 1, device=dv), torch.zeros(K, D, 1, device=dv), torch.full((K, 1, 1), float(yy.mean()), device=dv)))
            opt = torch.optim.AdamW([W1, b1, W2, L, c0], lr=2e-3, weight_decay=.3)
            net = lambda X, dr: torch.bmm(nn.functional.dropout(nn.functional.silu(torch.bmm(X, W1) + b1), .3 if dr else 0.), W2) + torch.bmm(X, L) + c0
            steps = 5 * len(P) // 1024
            for k in range(steps):
                for g_ in opt.param_groups:
                    g_["lr"] = 2e-3 * (1 - k / steps)
                b = torch.randint(len(P), (K, 1024), device=dv)
                loss = (ww[b] * (net(P[b], True)[..., 0] - yy[b]) ** 2).mean() * K
                opt.zero_grad(); loss.backward(); opt.step()
            with torch.no_grad():
                out.append(net(Q.expand(K, -1, -1), False).mean(0)[:, 0].cpu().numpy())
    return kind, only, T, z["id"][test], out[0], out[1], round(time.time() - t0, 1)


def scramble():
    """Noise for every result and xG from a day on, in six leagues: nothing up to that day may move. Second line: a planted leak (half the day's matches dated the day before)."""
    d, o = np.load(H + "general/all2.npz"), np.load(H + "general/no.npz"); ob = dict(zip(o["id"].tolist(), o["obos"].tolist()))
    nat = d["nat"][d["h"]]; dom = (nat == d["nat"][d["a"]]) & ~d["euro"]; rng = np.random.default_rng(5); changed, seen, after = [0, 0], [0, 0], []
    for c in rng.choice(np.unique(nat[dom & ~np.isnan(d["xg"][:, 0])]), 6, replace=False).tolist() + [int(nat[np.isin(d["id"], o["id"])][0])]:
        k = np.nonzero(dom & (nat == c))[0]; k = k[np.lexsort((d["id"][k], d["day"][k]))]; ids = d["id"][k].tolist()
        for leak in (0, 1):
            day = d["day"][k].copy(); cut = rng.choice(np.unique(day)[200:-5]); late = day >= cut
            if leak:
                day[(day == cut) & (np.arange(len(day)) % 2 == 0)] -= 1; turn = np.argsort(day, kind="stable"); k, day, late, ids = k[turn], day[turn], late[turn], [ids[i] for i in turn]
            job = [c, d["h"][k], d["a"][k], day, d["season"][k], d["hg"][k].copy(), d["ag"][k].copy(), d["xg"][k].copy(), np.array([ob[i] for i in ids]) if ids[0] in ob else None]
            a = country(tuple(job))[1]; job[5][late], job[6][late] = rng.integers(0, 6, late.sum()), rng.integers(0, 6, late.sum()); job[7][late] = np.where(np.isnan(job[7][late]), np.nan, rng.uniform(0, 4, (late.sum(), 2)))
            b = country(tuple(job))[1]; same = (a == b) | (np.isnan(a) & np.isnan(b)); up = day <= cut
            changed[leak] += int((~same[up]).sum()); seen[leak] += same[up].size
            if not leak: after.append((~same[~up]).mean())
    print(f"changed up to the day: {changed[0]} of {seen[0]}; after it {np.mean(after):.0%}; planted leak: {changed[1]} -> {'caught' if changed[1] else 'MISSED'}")


if __name__ == "__main__":
    if sys.argv[1] == "scramble":
        scramble(); sys.exit()
    if sys.argv[1] == "build":
        t = time.time(); build(); print(round(time.time() - t), "s"); sys.exit()
    years = range(2016, 2025) if sys.argv[2] == "dev" else range(2025, 2027)
    jobs = [(k, T, o) for k, o in (("ridge", "all"), ("ridge", "nor"), ("lgbm", "all"), ("mlp", "all")) for T in years]
    got = {}
    with ProcessPoolExecutor(3) as pool:
        for kind, only, T, ids, d, t, sec in pool.map(fit_one, jobs):
            g = got.setdefault(f"{kind}_{only}", {})
            g |= {i: (x, y) for i, x, y in zip(ids.tolist(), d, t)}
            print(kind, only, T, sec, "s", flush=True)
    for k, g in got.items():
        np.savez(f"{H}pooled_{k}_{sys.argv[2]}.npz", id=np.array(list(g)), v=np.array(list(g.values())))
