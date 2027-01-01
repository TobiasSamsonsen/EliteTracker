"""A general model taught abroad by seasons with xG, then tuned to Norway. Protocol: tuned.md. ML environment, from the repo root, after recheck.py base.

    tuned.py correct shipped|full      # A: corrections
    tuned.py whole ridge|lightgbm|network   # B: whole models, on both baselines
    tuned.py why                       # afterwards: shots taught abroad on OBOS-ligaen
    tuned.py nothing                   # A on made-up Norwegian results
    tuned.py check
"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements/ml"]
import europe_learn as E  # noqa: E402
import learn as L  # noqa: E402
import recheck as R  # noqa: E402

H = Path("experiments/improvements/out/ml")
YEARS, MOVE = range(2023, 2027), (0, .1, .3, 1)
ARMS = {"shipped": "v9.1", "full": "leak-free"}


def norway():
    """The Norwegian matches with both baselines, their day on the leagues' scale, and their right seasons."""
    N = L.load()
    z = np.load(H / "shipped_base.npz")
    N |= {k: z[k] for k in z.files}
    N["day"] = np.array([np.datetime64(str(x)[:10]).astype(int) for x in N["date"]]) - np.datetime64("2014-01-01").astype(int)
    N["obos"] = N["obos"].astype(bool)
    N["right"] = (N["season"] >= 2021) & ((N["season"] >= 2023) | ~N["obos"])
    return N


def prior(A, r, w, h2, b0=0.0):
    """Ridge towards `b0`, on the scale of europe_learn.weights."""
    w, q = w / w.mean() / r.var(), A.shape[1]
    return b0 + np.linalg.solve((A * w[:, None]).T @ A + np.eye(q) * q / h2, (A * w[:, None]).T @ (r - A @ (b0 + np.zeros(q))))


def data(name, N):
    """Abroad's rows, and Norway's features under the same names with the rows that have them."""
    D = R.newbase(E.baseline())
    if name == "50 shot features":
        cols, names = E.shot_columns(D["names"])
        at = {n: i for i, n in enumerate(N["names"].astype(str))}
        return D, D["X"][:, cols], N["X"][:, [at[n] for n in names]], np.ones(len(N["y"]), bool)
    cols = np.nonzero(np.char.startswith(D["names"], "xt|"))[0] if name == "xT" else np.arange(len(D["names"]))
    z = np.load(H / "europe/league.npz")
    Z, has, at = z["X"], z["has"], {k: i for i, k in enumerate(z["id"].tolist())}
    X, ok = np.full((len(N["y"]), len(cols)), np.nan), np.zeros(len(N["y"]), bool)
    for i in np.nonzero(~N["obos"])[0]:
        j = at.get(N["id"][i])
        if j is not None and has[j]:
            X[i], ok[i] = Z[j][cols], True
    return D, D["X"][:, cols], X, ok


def corrections(name, arm, N, held=None):
    """setting -> what to add to the goal difference in every Norwegian match of YEARS."""
    D, XA, XN, ok = held or data(name, N)
    s, o, out = N["season"], N["obos"], {}
    seen = ok & (s >= 2017) & ~np.isnan(N[arm + "_diff"])                            # how a feature is spread needs no xG, so every season with it counts
    for T in YEARS:
        te = np.nonzero((s == T) & ok)[0]
        first = N["day"][s == T].min()
        tr = np.nonzero((D["day"] < first) & (D["season"] >= 2021) & D["has"] & ~np.isnan(D["base_diff"]))[0]
        r, w = L.looks(D, tr, "base")
        A, _ = E.standard(XA, tr, tr[:1], D["group"])
        b = prior(A, r, w, .03)
        past = np.nonzero(seen & (s < T))[0]
        P, B = E.standard(XN, past, te, o.astype(int))
        k = N["right"][past]
        rn, wn = L.looks(N, past[k], arm)
        for m in MOVE:
            out.setdefault(f"abroad, moved {m}", np.zeros(len(s)))[te] = B @ (b if m == 0 else prior(P[k], rn, wn, .03 * m, b))
        out.setdefault("Norway alone", np.zeros(len(s)))[te] = B @ prior(P[k], rn, wn, .03)
    return out


def won(N, arm, add, rows):
    new = L.moved(N[arm][rows], N[arm + "_diff"][rows], N[arm + "_total"][rows], add[rows])
    return L.ll(new, N["y"][rows]) - L.ll(N[arm][rows], N["y"][rows])


def spans(N, ok):
    s, o = N["season"], N["obos"]
    f = lambda k: np.nonzero(k & ok)[0]
    out = {"Eliteserien": (f(~o & (s >= 2023)), f(~o & (s >= 2023) & (s <= 2024)), f(~o & (s >= 2025))), "OBOS-ligaen": (f(o & (s >= 2024)), f(o & (s >= 2023) & (s <= 2024)), f(o & (s >= 2025)))}
    return {k: v for k, v in out.items() if len(v[0])}


def show(N, arm, got, ok, label, main, plain):
    day, s = N["day"], N["season"]
    for div, (rows, dev, fin) in spans(N, ok).items():
        dv = {}
        for name, add in got.items():
            v, dv[name] = won(N, arm, add, rows), won(N, arm, add, dev).mean()
            print(f"{ARMS[arm]:10s}{div:12s}{label:18s}{name:28s}{'*' if name == main else ' '} n {len(rows)} {R.line(v, day[rows])} | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in np.unique(s[rows])) + f" | 2025-2026 {R.line(won(N, arm, add, fin), day[fin])}")
        best = min(dv, key=dv.get)
        print(f"{'':10s}{div:12s}tuned less as it is: {R.line(won(N, arm, got[main], rows) - won(N, arm, got[plain], rows), day[rows])} | lowest on 2023-2024: {best} ({dv[best]:+.4f}) -> 2025-2026 {R.line(won(N, arm, got[best], fin), day[fin])}", flush=True)


def correct(arm):
    N = norway()
    for name in ("50 shot features", "xT", "every statistic"):
        held = data(name, N)
        show(N, arm, corrections(name, arm, N, held), held[3] & ~np.isnan(N[arm + "_diff"]), name, "abroad, moved 0.3", "abroad, moved 0")


# ---------------------------------------------------------------- whole models
def trees(A, Y, w, B, P=None, Yn=None, wn=None):
    import lightgbm as lgb
    out = np.zeros((len(B), 2))
    q = dict(objective="regression", verbose=-1, num_threads=3, learning_rate=.03, num_leaves=12, min_data_in_leaf=150, feature_fraction=.4, bagging_fraction=.7, bagging_freq=1, lambda_l2=30.)
    for c in range(2):
        for seed in range(3):
            m = lgb.train(q | {"seed": seed}, lgb.Dataset(A, Y[:, c], weight=w, free_raw_data=False), 220 if len(A) > 5000 else 80)
            if P is not None:
                m = lgb.train(q | {"seed": seed, "learning_rate": .02, "num_leaves": 5, "min_data_in_leaf": 60}, lgb.Dataset(P, Yn[:, c], weight=wn, free_raw_data=False), 40, init_model=m)
            out[:, c] += m.predict(B) / 3
    return out


def network(A, Y, w, B, P=None, Yn=None, wn=None):
    import torch
    torch.manual_seed(1)
    nn, F, dv, M = torch.nn, torch.nn.functional, "cuda" if torch.cuda.is_available() else "cpu", 12
    t = lambda v: torch.tensor(np.asarray(v), dtype=torch.float32, device=dv)
    d = A.shape[1]
    W1, b1, W2, S, b2 = (nn.Parameter(v) for v in (torch.randn(M, d, 48, device=dv) / d ** .5, torch.zeros(M, 1, 48, device=dv), torch.zeros(M, 48, 2, device=dv), torch.zeros(M, d, 2, device=dv), t(np.average(Y, axis=0, weights=w)).repeat(M, 1, 1)))
    f = lambda x, on: torch.bmm(F.dropout(F.silu(torch.bmm(F.dropout(x, .1, on), W1) + b1), .3, on), W2) + torch.bmm(x, S) + b2

    def teach(X, y, ww, steps, lr):
        X, y, ww = t(X), t(y), t(ww / ww.mean())
        opt = torch.optim.AdamW([W1, b1, W2, S, b2], lr=lr, weight_decay=.3)
        for _ in range(steps):
            i = torch.randint(len(X), (M, 512), device=dv)
            loss = (ww[i][..., None] * (f(X[i], True) - y[i]) ** 2).mean() * M
            opt.zero_grad()
            loss.backward()
            opt.step()
    teach(A, Y, w, 1500 if len(A) > 5000 else 400, 2e-3)
    if P is not None:
        teach(P, Yn, wn, 200, 2e-4)
    with torch.no_grad():
        return f(t(B).expand(M, -1, -1), False).mean(0).cpu().numpy().astype(float)


def ridges(A, Y, w, B, P=None, Yn=None, wn=None):
    out = np.zeros((len(B), 2))
    one = lambda M: np.column_stack([M, np.full(len(M), 30.0)])
    for c in range(2):
        G = (one(A) * w[:, None]).T @ one(A) + np.eye(A.shape[1] + 1) * 300
        b = np.linalg.solve(G, (one(A) * w[:, None]).T @ Y[:, c])
        if P is not None:                                                                 # the same pull of 300, 1 / 0.3 as strong, towards abroad's weights
            b = b + np.linalg.solve((one(P) * wn[:, None]).T @ one(P) + np.eye(P.shape[1] + 1) * 1000, (one(P) * wn[:, None]).T @ (Yn[:, c] - one(P) @ b))
        out[:, c] = one(B) @ b
    return out


def models(kind, N, z, years=YEARS):
    f = {"ridge": ridges, "lightgbm": trees, "network": network}[kind]
    X, hist = z["X"].astype(float), ~np.isnan(z["X"][:, z["names"].astype(str).tolist().index("xgd_8")])
    dy, ty, w = E.targets(z)
    Y = np.column_stack([dy, ty])
    ob, nor, s = z["obos"].astype(bool), z["nor"].astype(bool), z["season"]
    right = hist & (s >= 2021) & ((s >= 2023) | ~ob)
    at, d = {k: i for i, k in enumerate(N["id"].tolist())}, {k: np.full(len(N["y"]), np.nan) for k in ("abroad", "abroad, tuned", "Norway alone")}
    for T in years:
        te = np.nonzero(nor & (s == T) & hist)[0]
        first = z["day"][nor & (s == T)].min()
        a, n = (np.nonzero((z["day"] < first) & right & (nor == g))[0] for g in (False, True))
        m, sd = np.nanmean(X[a], 0), np.nanstd(X[a], 0) + 1e-9
        A, P, B = (np.clip(np.nan_to_num((X[i] - m) / sd), -5, 5) for i in (a, n, te))
        r = np.array([at[i] for i in z["id"][te].tolist()])
        for name, v in (("abroad", f(A, Y[a], w[a], B)), ("abroad, tuned", f(A, Y[a], w[a], B, P, Y[n], w[n])), ("Norway alone", f(P, Y[n], w[n], B))):
            d[name][r] = 1.05 * v[:, 0]
    return d


def whole(kind):
    N, z = norway(), {k: v for k, v in np.load(H / "leagues.npz").items()}
    got = models(kind, N, z)
    for arm in ARMS:
        ok = ~np.isnan(got["abroad"]) & ~np.isnan(N[arm + "_diff"])
        show(N, arm, {f"{name}, {c:.0%}": np.nan_to_num(c * (d - N[arm + "_diff"])) for name, d in got.items() for c in (.15, .3, .5)}, ok, f"whole, {kind}", "abroad, tuned, 30%", "abroad, 30%")


def why():
    """Thought of after the scores: shots taught abroad, as it is, by season and on both league baselines; is it the right size, and could chance do it?"""
    global YEARS
    YEARS = range(2022, 2027)
    N, rng = norway(), np.random.default_rng(0)
    D, XA, XN, ok = data("50 shot features", N)
    s, o = N["season"], N["obos"]
    k = np.nonzero(o & (s >= 2024))[0]
    for lab, d in (("new", D), ("old", E.baseline())):
        for arm in ARMS:
            a = corrections("", arm, N, (d, XA, XN, ok))["abroad, moved 0"]
            for div, g in (("OBOS-ligaen", o), ("Eliteserien", ~o)):
                i = np.nonzero(g & (s >= 2024))[0]
                print(f"{lab} league baseline, {ARMS[arm]:10s}{div} " + " ".join(f"{T}: {won(N, arm, a, np.nonzero(g & (s == T))[0]).mean():+.4f}" for T in YEARS) + f" | 2024-2026 {R.line(won(N, arm, a, i), N['day'][i])}", flush=True)
            if lab == "old":
                continue
            r, w = L.looks(N, k, arm)
            x, y = a[k] - a[k].mean(), r - np.average(r, weights=w)
            b = (w * x) @ y / ((w * x) @ x)
            real, luck = won(N, arm, a, k).mean(), []
            for _ in range(2000):
                q = a.copy()
                for T in (2024, 2025, 2026):
                    i = k[s[k] == T]
                    q[i] = rng.permutation(a[i])
                luck.append(won(N, arm, q, k).mean())
            print(f"  OBOS-ligaen: for each goal added the sides did {b:+.2f} better (se {((w * (y - b * x) ** 2).mean() / ((w * x) @ x)) ** .5:.2f}); dealt to random matches of the season as good in {(np.array(luck) <= real).sum()} of 2000")


# ---------------------------------------------------------------- checks
def nothing():
    N0, out = norway(), {}
    for name in ("50 shot features", "every statistic"):
        held = data(name, N0)
        for seed in range(10):
            rng, arm = np.random.default_rng(seed), "full"
            d, t = np.nan_to_num(N0[arm + "_diff"]), np.nan_to_num(N0[arm + "_total"], nan=2.8)
            goals = np.stack([rng.poisson(((t + q * d) / 2).clip(.08)) for q in (1, -1)], 1).astype(float)
            N = N0 | {"goals": goals, "y": E.outcome(goals), "xg": np.where(np.isnan(N0["xg"]), np.nan, goals + rng.normal(0, .8, goals.shape))}
            for k, add in corrections(name, arm, N, held).items():
                out.setdefault((name, k), []).append(won(N, arm, add, np.nonzero(held[3] & (N["season"] >= 2023) & ~np.isnan(N[arm + "_diff"]))[0]).mean())
    for (name, k), v in out.items():
        print(f"made-up Norwegian results, {name:18s}{k:20s}{np.mean(v):+.5f} (sd of a set {np.std(v, ddof=1):.5f})")


def check():
    rng, N, arm, T = np.random.default_rng(4), norway(), "full", 2025
    D, XA, XN, ok = data("50 shot features", N)
    first = N["day"][N["season"] == T].min()
    noise = lambda v, late, size: np.where(late[:, None], rng.random(v.shape) * size, v)
    goals = np.floor(noise(N["goals"], N["day"] >= first, 9))
    M = N | {"goals": goals, "y": E.outcome(goals), "xg": noise(N["xg"], N["day"] >= first, 5)}
    ga = np.floor(noise(D["goals"], D["day"] >= first, 9))
    Q = D | {"goals": ga, "y": E.outcome(ga), "xg": noise(D["xg"], D["day"] >= first, 5)}
    k = N["season"] == T
    a, b = corrections("", arm, N, (D, XA, XN, ok)), corrections("", arm, M, (Q, XA, XN, ok))
    print("corrections, largest change:", max(np.abs(a[n][k] - b[n][k]).max() for n in a))
    plant = lambda X, d: np.column_stack([X, d["goals"][:, 0] - d["goals"][:, 1]])
    a, b = corrections("", arm, N, (D, plant(XA, D), plant(XN, N), ok)), corrections("", arm, M, (Q, plant(XA, Q), plant(XN, M), ok))
    print("with the result planted:", max(np.abs(a[n][k] - b[n][k]).max() for n in a).round(3))
    z = {q: v for q, v in np.load(H / "leagues.npz").items()}
    late = z["day"] >= z["day"][z["nor"] & (z["season"] == T)].min()
    y = z | {"goals": np.floor(noise(z["goals"].astype(float), late, 9)), "xg": noise(z["xg"], late, 5)}
    for kind in ("ridge", "lightgbm"):
        a, b = models(kind, N, z, (T,)), models(kind, N, y, (T,))
        print(f"whole, {kind}, largest change:", max(np.nanmax(np.abs(a[n] - b[n])) for n in a))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"correct": lambda: correct(a[1]), "whole": lambda: whole(a[1]), "why": why, "nothing": nothing, "check": check}[a[0]]()
