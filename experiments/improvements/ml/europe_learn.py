"""The tests of europe.md. ML environment, after europe_signals.py build.

    europe_learn.py leagues          # A: shots (and the rest) on a goals-and-xG baseline in 27 leagues, seasons 2022-2026
    europe_learn.py eliteserien      # B2: what those leagues teach, on Eliteserien
    europe_learn.py ratings          # C2: the ratings over all of Europe alone
    europe_learn.py kinds            # A3: five kinds of learner on every statistic
    europe_learn.py threat           # A2: xT and shots beside each other
    europe_learn.py families A|C     # which families explain what the baseline missed, 2022-2024 (A) or 2021/22-2024/25 (C)
    europe_learn.py norway           # B: the same correction learnt abroad, on Norway's leak-free model and on v9.1
    europe_learn.py europe dev       # C: learners compared on 2022/23-2024/25
    europe_learn.py europe final KIND SET STRENGTH      # C: the locked one, once
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements/ml")
import learn as L  # noqa: E402
from leagues import targets  # noqa: E402

H = Path("experiments/improvements/out/ml")
OLD = H / "europe/old"          # export_europe.py's output and the predictions of trees.py
SHOTS = None


def slope(d, total):
    f = lambda x: (lambda g: g[:, 0] - g[:, 2])(L.grid(((total + x) / 2).clip(.08), ((total - x) / 2).clip(.08)))
    return (f(d + .05) - f(d - .05)) / .1


def implied(q, total):
    f = lambda x: (lambda g: g[:, 0] - g[:, 2])(L.grid(((total + x) / 2).clip(.02), ((total - x) / 2).clip(.02)))
    lo, hi = -total + .05, total - .05
    for _ in range(35):
        mid = (lo + hi) / 2; up = f(mid) < q[:, 0] - q[:, 2]
        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
    return (lo + hi) / 2


def outcome(goals):
    return np.where(goals[:, 0] > goals[:, 1], 0, np.where(goals[:, 0] == goals[:, 1], 1, 2))


def boot(v, day, draws=10000):
    days, at = np.unique(day, return_inverse=True); a, n = np.bincount(at, v), np.bincount(at)
    i = np.random.default_rng(0).integers(0, len(days), (draws, len(days)))
    return np.quantile(a[i].sum(1) / n[i].sum(1), [.025, .975])


def scores(q, y):
    Y = np.eye(3)[y]
    return L.ll(q, y), ((q - Y) ** 2).sum(1), ((np.cumsum(q, 1) - np.cumsum(Y, 1))[:, :2] ** 2).sum(1) / 2


def standard(X, train, test, group):
    """In each league by itself on the training rows; empty as the mean. A league with under 100 rows before says nothing."""
    A, B = np.zeros((len(train), X.shape[1])), np.zeros((len(test), X.shape[1]))
    for g in np.unique(group[test]) if test is not None else []:
        pass
    for g in np.unique(np.concatenate([group[train], group[test]])):
        a, b = group[train] == g, group[test] == g
        few = np.isfinite(X[train][a]).sum(0) < 100 if a.any() else np.ones(X.shape[1], bool)
        with np.errstate(all="ignore"):
            m, s = (np.nanmean(X[train][a], 0), np.nanstd(X[train][a], 0)) if a.any() else (np.zeros(X.shape[1]), np.ones(X.shape[1]))
        s = np.where((s > 1e-9) & ~few, s, np.inf); m = np.nan_to_num(m)
        A[a], B[b] = (X[train][a] - m) / s, (X[test][b] - m) / s
    return np.clip(np.nan_to_num(A), -4, 4), np.clip(np.nan_to_num(B), -4, 4)


def weights(A, r, w, h2):
    w = w / w.mean() / r.var(); q = A.shape[1]
    return np.linalg.solve((A * w[:, None]).T @ A + np.eye(q) * q / h2, (A * w[:, None]).T @ r)


KINDS = {"ridge": .03, "lightgbm": 150, "xgboost": 150, "extra trees": 60, "network": 3.0}


def learner(kind, h, A, r, w, B):
    """What to add to the baseline's goal difference, by one kind of learner at a fixed setting (kinds.py's)."""
    if kind == "ridge":
        return B @ weights(A, r, w, h)
    few, w = .15 if A.shape[1] > 100 else .4, w / w.mean()
    if kind == "lightgbm":
        import lightgbm as lgb
        q = dict(objective="regression", verbose=-1, num_threads=3, learning_rate=.02, num_leaves=5, max_depth=3, min_data_in_leaf=80, feature_fraction=few, bagging_fraction=.6, bagging_freq=1, lambda_l2=30., max_bin=63)
        return sum(lgb.train(q | {"seed": sd}, lgb.Dataset(A, r, weight=w, params=dict(verbose=-1, max_bin=63)), int(h)).predict(B) for sd in range(4)) / 4
    if kind == "xgboost":
        import xgboost as xgb
        q = dict(objective="reg:squarederror", eta=.02, max_depth=3, min_child_weight=60, subsample=.6, colsample_bynode=few, reg_lambda=30., nthread=3, verbosity=0, max_bin=64)
        return sum(xgb.train(q | {"seed": sd}, xgb.DMatrix(A, r, weight=w), int(h)).predict(xgb.DMatrix(B)) for sd in range(2)) / 2
    if kind == "extra trees":
        from sklearn.ensemble import ExtraTreesRegressor
        return ExtraTreesRegressor(150, min_samples_leaf=int(h), max_features=few, n_jobs=3, random_state=1).fit(A.astype(np.float32), r, sample_weight=w).predict(B.astype(np.float32))
    import torch
    torch.manual_seed(1); torch.set_num_threads(2); nn, F, dv, N, p = torch.nn, torch.nn.functional, "cuda" if torch.cuda.is_available() else "cpu", 16, A.shape[1]
    P, Q, y, ww = (torch.tensor(v, dtype=torch.float32, device=dv) for v in (A, B, r, w))
    W1, W2, b = (nn.Parameter(v) for v in (torch.randn(N, p, 24, device=dv) / p ** .5, torch.zeros(N, 24, 1, device=dv), torch.zeros(N, 1, 24, device=dv))); opt = torch.optim.AdamW([W1, W2, b], lr=2e-3, weight_decay=h)
    for _ in range(300):
        i = torch.randint(len(P), (N, 512), device=dv); z = F.dropout(F.silu(torch.bmm(F.dropout(P[i], .2), W1) + b), .4)
        loss = (ww[i] * (torch.bmm(z, W2)[..., 0] - y[i]) ** 2).mean() * N; opt.zero_grad(); loss.backward(); opt.step()
    with torch.no_grad():
        return torch.bmm(F.silu(torch.bmm(Q.expand(N, -1, -1), W1) + b), W2).mean(0)[:, 0].cpu().numpy().astype(float)


# ---------------------------------------------------------------- A: the leagues
def baseline():
    """Goals, xG, form and rest of every league, a ridge walked forward -> D for the matches of the leagues with statistics."""
    held = H / "europe/league_base.npz"
    z = {k: v for k, v in np.load(H / "leagues.npz").items()}
    s = {k: v for k, v in np.load(H / "europe/league.npz").items()}
    nor = np.load(H / "general/all2.npz")["nats"].tolist().index("NOR"); away = s["nat"] != nor; n = len(away)        # Norway stays out of A and B
    s = {k: v[away] if len(v) == n and k not in ("names", "family") else v for k, v in s.items()}
    at = {k: i for i, k in enumerate(z["id"].tolist())}; rows = np.array([at[i] for i in s["id"].tolist()])
    dy, ty, w = targets(z); X = z["X"].astype(float)
    season, day = s["season"], s["day"]
    begins = {}
    for c in np.unique(s["nat"]):
        k = s["nat"] == c; begins[c] = np.median([day[k & (season == T)].min() % 365.25 for T in np.unique(season[k])])
    spring = np.array([begins[c] < 150 for c in s["nat"]])
    d, t = np.full(len(rows), np.nan), np.full(len(rows), np.nan)
    if held.exists() and len(np.load(held)["d"]) == len(rows) and (np.load(held)["id"] == s["id"]).all():
        d, t = np.load(held)["d"], np.load(held)["t"]
    else:
        for T in range(2021, 2027):
            for half in (False, True):
                te = np.nonzero((season == T) & (spring == half))[0]
                if not len(te):
                    continue
                first = day[te].min(); tr = np.nonzero((z["day"] < first) & (z["season"] >= 2015))[0]
                ww = w[tr] * .5 ** ((first - z["day"][tr]) / 365 / 6)
                m, sd = np.nanmean(X[tr], 0), np.nanstd(X[tr], 0) + 1e-9
                A, B = (np.column_stack([np.clip(np.nan_to_num((M - m) / sd), -5, 5), np.full(len(M), 30.0)]) for M in (X[tr], X[rows[te]]))
                G = np.linalg.inv((A * ww[:, None]).T @ A + np.eye(A.shape[1]) * 300)
                d[te], t[te] = B @ (G @ ((A * ww[:, None]).T @ dy[tr])), B @ (G @ ((A * ww[:, None]).T @ ty[tr]))
        np.savez(held, d=d, t=t, id=s["id"])
    d = 1.05 * d
    D = dict(X=s["X"].astype(float), names=s["names"].astype(str), family=s["family"].astype(str), season=season, day=day, group=s["nat"], spring=spring, goals=s["goals"].astype(float), xg=s["xg"].astype(float), y=outcome(s["goals"]), has=s["has"],
             base_diff=d, base_total=t, base=L.grid(((t + d) / 2).clip(.08), ((t - d) / 2).clip(.08)), base_slope=slope(d, t), id=s["id"])
    return D


def shot_columns(names):
    """The 50 of features.py, by name, in its order."""
    f = np.load(H / "features.npz"); k = np.isin(f["kind"], ("tilt", "both")) & (f["family"] == "shots")
    want = f["names"][k].astype(str).tolist(); at = {n: i for i, n in enumerate(names)}
    return np.array([at[n] for n in want]), want


def league_job(a):
    name, T, half, h2 = a
    D = baseline(); cols = {"shots": lambda: shot_columns(D["names"])[0], "every statistic": lambda: np.arange(len(D["names"])),
                            "without shots": lambda: np.nonzero(~np.char.startswith(D["family"], "shots") & (D["family"] != "where the shots come from"))[0],
                            "shot ratings": lambda: np.nonzero(D["family"] == "shots, ratings")[0]}[name]()
    te = np.nonzero((D["season"] == T) & (D["spring"] == half))[0]
    if not len(te):
        return name, h2, te, None
    tr = np.nonzero((D["day"] < D["day"][te].min()) & D["has"])[0]
    r, w = L.looks(D, tr, "base"); A, B = standard(D["X"][:, cols], tr, te, D["group"])
    return name, h2, te, B @ weights(A, r, w, h2)


def leagues():
    D = baseline(); y = D["y"]; k = D["season"] >= 2022
    sets = [("shots", .03), ("shots", .01), ("shots", .08), ("shot ratings", .03), ("without shots", .03), ("every statistic", .03)]
    adds = {}
    with ProcessPoolExecutor(4) as pool:
        for name, h2, te, add in pool.map(league_job, [(n, T, half, h) for n, h in sets for T in range(2022, 2027) for half in (False, True)]):
            if add is not None:
                adds.setdefault((name, h2), np.zeros(len(y)))[te] = add
    print("matches", k.sum(), "leagues", len(np.unique(D["group"][k])), "baseline log loss", L.ll(D["base"][k], y[k]).mean().round(4), "the shares of each season before", end=" ")
    print(np.mean([-np.log(np.maximum(np.bincount(y[D["season"] < T], minlength=3) / (D["season"] < T).sum(), 1e-9))[y[D["season"] == T]].mean() for T in range(2022, 2027)]).round(4))
    for (name, h2), add in adds.items():
        q = L.moved(D["base"], D["base_diff"], D["base_total"], add); a, b = scores(q[k], y[k]), scores(D["base"][k], y[k]); v = a[0] - b[0]; lo, hi = boot(v, D["day"][k])
        by = [v[D["group"][k] == g].mean() for g in np.unique(D["group"][k])]
        print(f"{name:16s} {h2:.0%} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | Brier t {L.tval(a[1] - b[1]):+.1f} RPS t {L.tval(a[2] - b[2]):+.1f} | better in {sum(x < 0 for x in by)} of {len(by)} leagues | "
              + " ".join(f"{T}: {v[D['season'][k] == T].mean():+.4f} ({L.tval(v[D['season'][k] == T]):+.1f})" for T in range(2022, 2027)) + f" | adds sd {add[k].std():.3f}", flush=True)
    np.savez(H / "europe/league_adds.npz", **{f"{n} {h}": v for (n, h), v in adds.items()})


def kinds_job(a):
    kind, T, half = a; D = baseline(); te = np.nonzero((D["season"] == T) & (D["spring"] == half))[0]
    tr = np.nonzero((D["day"] < D["day"][te].min()) & D["has"])[0]; r, w = L.looks(D, tr, "base"); A, B = standard(D["X"], tr, te, D["group"])
    return kind, te, learner(kind, KINDS[kind], A, r, w, B)


def kinds(show=True):
    """A3: every statistic, five kinds of learner at fixed settings, seasons 2023-2026."""
    D = baseline(); y = D["y"]; adds = {}
    with ProcessPoolExecutor(3) as pool:
        for kind, te, add in pool.map(kinds_job, [(k, T, h) for k in KINDS for T in (range(2023, 2027) if show else (2023,)) for h in (False, True)]):
            adds.setdefault(kind, np.zeros(len(y)))[te] = add
    adds["mean of five"] = sum(adds.values()) / len(KINDS); k = D["season"] >= 2023
    if not show:
        print("fits run; spread of what each adds:", {a: round(float(v[D["season"] == 2023].std()), 3) for a, v in adds.items()}); return
    z = {a: scores(L.moved(D["base"][k], D["base_diff"][k], D["base_total"][k], v[k]), y[k]) for a, v in adds.items()}; b = scores(D["base"][k], y[k])
    for a, q in z.items():
        v = q[0] - b[0]; lo, hi = boot(v, D["day"][k]); u = q[0] - z["ridge"][0]; by = [v[D["group"][k] == g].mean() for g in np.unique(D["group"][k])]
        print(f"{a:13s} n {k.sum()} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | Brier t {L.tval(q[1] - b[1]):+.1f} RPS t {L.tval(q[2] - b[2]):+.1f} | against the ridge {u.mean():+.5f} (t {L.tval(u) if u.std() else 0:+.1f}) | better in {sum(x < 0 for x in by)} of {len(by)} | "
              + " ".join(f"{T}: {v[D['season'][k] == T].mean():+.4f}" for T in range(2023, 2027)) + f" | adds sd {adds[a][k].std():.3f}", flush=True)


def threat():
    """A2: xT and shots beside each other, on the matches where both sides' xT form is known; learnt on earlier matches of the same kind."""
    D = baseline(); y, n = D["y"], D["names"]; at = {k: i for i, k in enumerate(n)}
    known = ~np.isnan(D["X"][:, at["xt|for|h20|d"]]) & D["has"]; sh = shot_columns(n)[0]; xt = np.nonzero(np.char.startswith(n, "xt|"))[0]
    sets = {"xT": xt, "shots": sh, "both": np.concatenate([xt, sh])}; adds = {k: np.full(len(y), np.nan) for k in sets}
    for T in range(2023, 2027):
        for half in (False, True):
            te = np.nonzero((D["season"] == T) & (D["spring"] == half) & known)[0]
            if not len(te):
                continue
            tr = np.nonzero((D["day"] < D["day"][te].min()) & known)[0]
            if len(tr) < 1000:
                continue
            r, w = L.looks(D, tr, "base")
            for k, c in sets.items():
                A, B = standard(D["X"][:, c], tr, te, D["group"]); adds[k][te] = B @ weights(A, r, w, .03)
    k = ~np.isnan(adds["xT"]); print("matches", k.sum(), {T: int((k & (D["season"] == T)).sum()) for T in range(2023, 2027)}, "leagues", len(np.unique(D["group"][k])), "features", {a: len(b) for a, b in sets.items()})
    q = {"baseline": D["base"][k]} | {a: L.moved(D["base"][k], D["base_diff"][k], D["base_total"][k], v[k]) for a, v in adds.items()}; z = {a: scores(v, y[k]) for a, v in q.items()}
    for a, b in (("xT", "baseline"), ("shots", "baseline"), ("both", "baseline"), ("both", "shots"), ("both", "xT")):
        v = z[a][0] - z[b][0]; lo, hi = boot(v, D["day"][k]); by = [v[D["group"][k] == g].mean() for g in np.unique(D["group"][k])]
        print(f"{a:6s} against {b:9s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | Brier t {L.tval(z[a][1] - z[b][1]):+.1f} RPS t {L.tval(z[a][2] - z[b][2]):+.1f} | better in {sum(x < 0 for x in by)} of {len(by)} | " + " ".join(f"{T}: {v[D['season'][k] == T].mean():+.4f}" for T in range(2023, 2027) if (D["season"][k] == T).any()))


# ---------------------------------------------------------------- B: Norway
def norway():
    D = baseline(); cols, names = shot_columns(D["names"])
    N = L.load(); s, y, o = N["season"], N["y"], N["obos"]; nc = np.array([{n: i for i, n in enumerate(N["names"].astype(str))}[n] for n in names])
    f = np.load(H / "features.npz"); day = f["date"][[{k: i for i, k in enumerate(f["id"].tolist())}[i] for i in N["id"].tolist()]]
    import datetime as dt
    day0 = dt.date(2014, 1, 1).toordinal(); nd = np.array([dt.date.fromisoformat(str(x)[:10]).toordinal() - day0 for x in day])
    ship = H / "shipped_base.npz"
    if ship.exists():
        z = np.load(ship); N |= {k: z[k] for k in z.files}
    from final import ridge
    for arm, first in (("full", 2017), ("average", 2018), ("shipped", 2016)):
        if arm not in N:
            print("no", arm); continue
        out = {}
        for T in range(2022, 2027):
            te = np.nonzero(s == T)[0]; tn = np.nonzero((s < T) & (s >= first) & ~np.isnan(N[arm + "_diff"]))[0]
            tr = np.nonzero((D["day"] < nd[te].min()) & D["has"])[0]
            r, w = L.looks(D, tr, "base"); A, _ = standard(D["X"][:, cols], tr, tr[:1], D["group"]); An, Bn = L.table(N, tn, te, nc); rn, wn = L.looks(N, tn, arm)
            out.setdefault("learnt abroad", []).append((te, Bn @ weights(A, r, w, .03)))
            out.setdefault("learnt in Norway", []).append((te, ridge(N, nc, arm, first, T)[1]))
            both = weights(np.vstack([A, An]), np.concatenate([r, rn]), np.concatenate([w / w.mean() * r.var() ** -1, wn / wn.mean() * rn.var() ** -1]) * np.mean([r.var(), rn.var()]), .03)
            out.setdefault("learnt from both", []).append((te, Bn @ both))
        for name, parts in out.items():
            add = np.zeros(len(y))
            for te, a in parts:
                add[te] = a
            k = (s >= 2022) & ~np.isnan(N[arm][:, 0]); q = L.moved(N[arm][k], N[arm + "_diff"][k], N[arm + "_total"][k], add[k]); a, b = scores(q, y[k]), scores(N[arm][k], y[k]); v = a[0] - b[0]; g = o[k]; lo, hi = boot(v, nd[k])
            print(f"{arm:8s} + shots {name:17s} n {k.sum()} {v.mean():+.4f} [{lo:+.4f}, {hi:+.4f}] t {L.tval(v):+.1f} | ES {v[~g].mean():+.4f} ({L.tval(v[~g]):+.1f}) OB {v[g].mean():+.4f} ({L.tval(v[g]):+.1f}) | Brier t {L.tval(a[1] - b[1]):+.1f} RPS t {L.tval(a[2] - b[2]):+.1f} | " + " ".join(f"{v[s[k] == T].mean():+.4f}" for T in range(2022, 2027)))


def eliteserien():
    """B2: what 27 leagues teach about every statistic, put on Eliteserien's odds, 2022-2026."""
    from final import ridge  # noqa: F401  (final.py puts the learners' folder on the path)
    D = baseline(); z = {k: v for k, v in np.load(H / "europe/league.npz").items()}; N = L.load(); ship = np.load(H / "shipped_base.npz"); N |= {k: ship[k] for k in ship.files}
    at = {k: i for i, k in enumerate(z["id"].tolist())}; es = np.array([i for i in range(len(N["y"])) if not N["obos"][i] and N["id"][i] in at and z["has"][at[N["id"][i]]]]); rows = np.array([at[i] for i in N["id"][es].tolist()])
    X = np.vstack([D["X"], z["X"][rows].astype(float)]); m = len(D["y"]); group = np.concatenate([D["group"], np.full(len(es), -1)]); day = z["day"][rows]; s, y = N["season"][es], N["y"][es]
    sets = {"xT": np.nonzero(np.char.startswith(D["names"], "xt|"))[0], "every statistic": np.arange(X.shape[1])}
    print("Eliteserien matches with statistics", len(es), "scored", (s >= 2022).sum())
    for arm in ("full", "shipped"):
        add = {(k, w): np.zeros(len(es)) for k in sets for w in ("abroad", "both")}; P = {k: N[arm + k][es] for k in ("", "_diff", "_total", "_slope")}
        for T in range(2022, 2027):
            te = np.nonzero(s == T)[0]; tn = np.nonzero((s < T) & ~np.isnan(P["_diff"]))[0]; tr = np.nonzero((D["day"] < day[te].min()) & D["has"])[0]
            r, w = L.looks(D, tr, "base"); rn, wn = L.looks({k: (v[es] if len(v) == len(N["y"]) else v) for k, v in N.items() if hasattr(v, "shape") and k not in ("names", "family", "kind")}, tn, arm)
            for name, c in sets.items():
                A, B = standard(X[:, c], np.concatenate([tr, m + tn]), m + te, group); add[name, "abroad"][te] = B @ weights(A[:len(tr)], r, w, .03)
                add[name, "both"][te] = B @ weights(A, np.concatenate([r, rn]), np.concatenate([w / w.mean() / r.var(), wn / wn.mean() / rn.var()]), .03)
        k = (s >= 2022) & ~np.isnan(P[""][:, 0])
        for (name, where), v in add.items():
            a, b = scores(L.moved(P[""][k], P["_diff"][k], P["_total"][k], v[k]), y[k]), scores(P[""][k], y[k]); u = a[0] - b[0]; lo, hi = boot(u, day[k])
            print(f"{arm:8s}+ {name:15s} learnt {where:7s} n {k.sum()} {u.mean():+.4f} [{lo:+.4f}, {hi:+.4f}] t {L.tval(u):+.1f} | Brier t {L.tval(a[1] - b[1]):+.1f} RPS t {L.tval(a[2] - b[2]):+.1f} | " + " ".join(f"{T}: {u[s[k] == T].mean():+.4f}" for T in range(2022, 2027)) + f" | adds sd {v[k].std():.3f}", flush=True)


def ratings():
    """C2: the ratings over all of Europe alone, ridge at 3 %; exploratory."""
    D = cups(); c = np.nonzero(np.array(["all of Europe" in f for f in D["family"]]))[0]; s = D["season"]; add = np.zeros(len(s)); print("features", len(c))
    for T in range(2022, 2027):
        te = np.nonzero(s == T)[0]; tr = np.nonzero((s < T) & (s >= 2021) & ~np.isnan(D["base_diff"]))[0]; r, w = L.looks(D, tr, "base"); A, B = standard(D["X"][:, c], tr, te, D["group"]); add[te] = B @ weights(A, r, w, .03)
    good = ~np.isnan(D["base"][:, 0]); q = np.full_like(D["base"], np.nan); q[good] = L.moved(D["base"][good], D["base_diff"][good], D["base_total"][good], add[good])
    for years in ((2022, 2023, 2024), (2025, 2026)):
        print(cup_line(D, q, "ratings over all of Europe", years))


# ---------------------------------------------------------------- C: UEFA's competitions
def cups():
    e = {k: v for k, v in np.load(H / "europe/europe.npz").items()}; d, f = dict(np.load(OLD / "eu_dev.npz")), np.load(OLD / "eu_final.npz")
    at = {k: i for i, k in enumerate(d["id"].tolist())}; r = np.array([at[i] for i in e["id"].tolist()])
    p = np.where(np.isnan(d["p"]), f["p"], d["p"])[r]; X0, n0 = d["X"][r], d["names"].astype(str).tolist()
    pairs = [n[:-2] for n in n0 if n.endswith("_h")]; own = [X0[:, n0.index(n + "_h")] - X0[:, n0.index(n + "_a")] for n in pairs] + [X0[:, i] for i, n in enumerate(n0) if n.startswith("sig_")]
    known = [n + "|d" for n in pairs] + [n for n in n0 if n.startswith("sig_")]
    X = np.column_stack([e["X"].astype(float), *own]); total = np.full(len(r), 2.85); has = ~np.isnan(p[:, 0])
    diff = np.where(has, implied(np.nan_to_num(p, nan=1 / 3), total), np.nan)
    return dict(X=X, names=np.concatenate([e["names"].astype(str), known]), family=np.concatenate([e["family"].astype(str), ["what the model has"] * len(known)]), season=e["season"], day=e["day"], group=np.zeros(len(r), int), goals=e["goals"].astype(float), xg=e["xg"].astype(float), y=outcome(e["goals"]),
                has=e["has"], proper=e["proper"], base=p, base_diff=diff, base_total=total, base_slope=slope(np.nan_to_num(diff), total), id=e["id"], nor=d["nor"][r], book=d["book"][r], priced=d["priced"][r])


def chosen(D, name):
    f = np.char.partition(D["family"], ",")[:, 0]
    if name == "shots":
        return np.nonzero(f == "shots")[0]
    if name.startswith("shots"):
        return np.nonzero(np.isin(f, ["shots", "where the shots come from", "xG", "kinds of chance"] + ["xT"] * ("xT" in name)))[0]
    return np.nonzero(f != "what the model has")[0] if name == "every statistic" else np.arange(len(f))


def cup_job(a):
    kind, name, h2, T = a
    D = cups(); cols = chosen(D, name); s = D["season"]
    te = np.nonzero(s == T)[0]; tr = np.nonzero((s < T) & (s >= 2021) & ~np.isnan(D["base_diff"]))[0]
    r, w = L.looks(D, tr, "base"); A, B = standard(D["X"][:, cols], tr, te, D["group"])
    if kind == "mean of five":
        return a, te, sum(learner(k, h, A, r, w, B) for k, h in KINDS.items()) / len(KINDS)
    return a, te, learner(kind, h2, A, r, w, B)


def cup_line(D, q, label, years, ref=None):
    y = D["y"]; ref = D["base"] if ref is None else ref; k = np.isin(D["season"], years) & ~np.isnan(ref[:, 0]) & ~np.isnan(q[:, 0]); out = f"{label:34s}"
    v = L.ll(q, y) - L.ll(ref, y)
    for lab, g in (("all", k), ("proper", k & D["proper"]), ("qualifying", k & ~D["proper"]), ("Norwegian", k & D["nor"])):
        out += f" | {lab} {g.sum()} {v[g].mean():+.4f} (t {L.tval(v[g]):+.1f})"
    return out + " | " + " ".join(f"{v[k & (D['season'] == T)].mean():+.4f}" for T in years)


def europe(part, pick):
    D = cups(); years = (2022, 2023, 2024) if part == "dev" else (2025, 2026)
    sets = ("shots", "shots and chances", "shots, chances and xT", "every statistic", "everything")
    todo = [("ridge", n, h) for n in sets for h in (.01, .03, .08)] + [("lightgbm", n, h) for n in sets for h in (60, 150)] + [(k, n, KINDS[k]) for n in sets for k in ("xgboost", "extra trees", "network")] if part == "dev" else [pick] + [x for x in (("ridge", "shots", .03), ("ridge", "everything", .03)) if x != pick]
    adds = {}
    with ProcessPoolExecutor(6) as pool:
        for (kind, n, h, T), te, add in pool.map(cup_job, [(*t, T) for t in todo for T in years]):
            adds.setdefault((kind, n, h), np.zeros(len(D["y"])))[te] = add
    for n in sets if part == "dev" else ():
        adds["mean of five", n, 0] = sum(adds[k, n, h] for k, h in KINDS.items()) / len(KINDS)       # the five are fitted above already
    good = ~np.isnan(D["base"][:, 0]); odds = {}
    for key, add in adds.items():
        q = np.full_like(D["base"], np.nan); q[good] = L.moved(D["base"][good], D["base_diff"][good], D["base_total"][good], add[good]); odds[key] = q
    if part == "final":
        body = json.dumps({f"{k}": {i: [float(x) for x in v] for i, v in zip(D["id"].tolist(), q) if v[0] == v[0]} for k, q in odds.items()}, sort_keys=True).encode()
        import hashlib
        (H / "europe/final.pred").write_bytes(body); print("written before scoring, sha256", hashlib.sha256(body).hexdigest()[:16])
    for key, q in odds.items():
        print(cup_line(D, q, f"{key[0]} {key[1]} {key[2]}", years), flush=True)
    if part == "final":
        q = odds[pick]; y = D["y"]; k = np.isin(D["season"], years); v = (L.ll(q, y) - L.ll(D["base"], y))[k]; print("the choice, 95 %:", boot(v, D["day"][k]).round(4))
    return D, odds, years


# ---------------------------------------------------------------- families
def families(part, shuffles=5000):
    D = baseline() if part == "A" else cups(); s = D["season"]
    k = np.nonzero((np.isin(s, (2022, 2023, 2024)) & D["has"]) if part == "A" else ((s >= 2021) & (s <= 2024) & ~np.isnan(D["base_diff"])))[0]
    r, _ = L.looks(D | {"xg": np.full_like(D["xg"], np.nan)}, k, "base"); d = D["base_diff"][k]                           # results only
    pr = D["proper"][k] * 1.0 if part == "C" else np.zeros(len(k)); N = np.column_stack([np.ones(len(k)), d, d ** 3] + ([pr, pr * d] if part == "C" else []))
    M, _ = standard(D["X"], k, k[:1], D["group"]); use = M.std(0) > 1e-6; M = M[:, use]; fam = np.char.partition(D["family"], ",")[:, 0][use] if part == "A" else D["family"][use]; names = D["names"][use]
    P = N @ np.linalg.pinv(N); M = M - P @ M if len(k) < 6000 else M - N @ np.linalg.lstsq(N, M, rcond=None)[0]; r = r - N @ np.linalg.lstsq(N, r, rcond=None)[0]
    M = (M / np.sqrt((M ** 2).sum(0))).astype(np.float32); g = s[k] * 1000 + D["group"][k] + pr.astype(int) * 500; rng = np.random.default_rng(1)
    t0 = M.T @ r / r.std(); T = []
    order = [np.nonzero(g == x)[0] for x in np.unique(g)]
    for _ in range(shuffles // 500):
        R = np.empty((len(k), 500), np.float32)
        for q in order:
            R[q] = rng.permuted(np.repeat(r[q][:, None], 500, 1), axis=0)
        T.append(M.T @ R / r.std())
    T = np.concatenate(T, 1); print(f"== families, {part}: n {len(k)}, features {use.sum()}, results only; mean t² {(t0 ** 2).mean():.2f} against {(T ** 2).mean():.2f}, p {(1 + ((T ** 2).mean(0) >= (t0 ** 2).mean()).sum()) / (T.shape[1] + 1):.4f}; largest {abs(t0).max():.1f}, 95 % {np.quantile(abs(T).max(0), .95):.1f}")
    out = []
    for f in np.unique(fam):
        q = fam == f; z = (T[q] ** 2).mean(0); o = (t0[q] ** 2).mean(); b = np.nonzero(q)[0][abs(t0[q]).argmax()]
        out.append(((1 + (z >= o).sum()) / (len(z) + 1), f, q.sum(), o, names[b], t0[b]))
    h = 0.0
    for i, (p, f, n, o, b, tb) in enumerate(sorted(out)):
        h = max(h, min(1, p * (len(out) - i))); print(f"{f:46s}{n:4d}  t² {o:5.2f}  p {p:.4f}  Holm {h:.3f}  {b} ({tb:+.1f})")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "leagues":
        leagues()
    elif a[0] == "kinds":
        kinds("check" not in a)
    elif a[0] == "threat":
        threat()
    elif a[0] == "eliteserien":
        eliteserien()
    elif a[0] == "ratings":
        ratings()
    elif a[0] == "norway":
        norway()
    elif a[0] == "families":
        families(a[1])
    else:
        europe(a[1], (a[2], a[3], float(a[4])) if a[1] == "final" else None)
