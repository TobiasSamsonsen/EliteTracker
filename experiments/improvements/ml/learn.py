"""Question 2 of features.md: learners given every feature, on top of the leak-free baseline. Development seasons only unless told `final`.

    learn.py NAME[,NAME...] [final]     # -> out/ml/pred_NAME.npz: what each learner adds to the goal difference, per match, walk-forward
Runs in the ML environment. Every season is learnt from the seasons before it, settings included."""
import math
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np

warnings.filterwarnings("ignore")
H = "experiments/improvements/out/ml/"
DEV, FINAL = range(2020, 2025), range(2025, 2027)
FACT = np.array([math.factorial(i) for i in range(11)], float)


def load():
    z, b = np.load(H + "features.npz"), np.load(H + "base.npz")
    n = len(z["id"])
    at = {k: i for i, k in enumerate(z["id"])}
    rows = np.array([at[i] for i in b["id"]])
    D = {"X": z["X"].astype(np.float64), "names": z["names"], "family": z["family"], "kind": z["kind"], "season": z["season"], "obos": z["obos"], "goals": z["goals"].astype(float),
         "xg": z["xg"].astype(float), "id": z["id"], "date": z["date"]}
    for k in ("full", "average"):
        for s, w in (("", 3), ("_total", 0), ("_diff", 0), ("_slope", 0)):
            v = np.full((n, 3) if w else n, np.nan)
            v[rows] = b[k + s]
            D[k + s] = v
    g = D["goals"]
    D["y"] = np.where(g[:, 0] > g[:, 1], 0, np.where(g[:, 0] == g[:, 1], 1, 2))
    return D


def grid(lam, mu):
    k = np.arange(11)
    p, q = np.exp(-lam)[:, None] * lam[:, None] ** k / FACT, np.exp(-mu)[:, None] * mu[:, None] ** k / FACT
    cp, cq = np.cumsum(p, 1), np.cumsum(q, 1)
    o = np.stack([(p[:, 1:] * cq[:, :-1]).sum(1), (p * q).sum(1), (q[:, 1:] * cp[:, :-1]).sum(1)], 1)
    return o / o.sum(1, keepdims=True)


def moved(q, d, total, add, more=0.0):
    """The baseline's odds with `add` goals more in the difference and `more` in the total."""
    f = lambda e, t: grid(((t + e) / 2).clip(.08), ((t - e) / 2).clip(.08))
    o = q * f(d + add, total + more) / f(d, total)
    return o / o.sum(1, keepdims=True)


ll = lambda q, y: -np.log(np.clip(q[np.arange(len(y)), y], 1e-9, 1))
tval = lambda v: v.mean() / (v.std(ddof=1) / len(v) ** .5)


def looks(D, rows, arm="full", weights_from=None):
    """What the baseline missed in the goal difference: result, goals and xG together, weights from `weights_from` rows' noise. -> value, precision
    xG differences are narrower than goal differences between the same sides, so they are first put on the goals' scale (from `rows` alone)."""
    y, q, d, s = D["y"], D[arm], D[arm + "_diff"], D[arm + "_slope"]
    gd, xd = D["goals"][:, 0] - D["goals"][:, 1], D["xg"][:, 0] - D["xg"][:, 1]
    k = rows[~np.isnan(xd[rows]) & ~np.isnan(d[rows])]
    if len(k) > 200:
        c = d[k] - d[k].mean()
        width = np.clip((c @ xd[k]) / (c @ gd[k]), .6, 1.2)
        width = (width * len(k) + 600) / (len(k) + 600)
        xd = (xd - xd[k].mean()) / width + gd[k].mean()
    P = np.column_stack([((y == 0) * 1.0 - (y == 2) - (q[:, 0] - q[:, 2])) / s, gd - d, xd - d])
    ref = P[rows if weights_from is None else weights_from]
    v, w = np.full(len(P), np.nan), np.zeros(len(P))
    for has in ([True, True, False], [True, True, True]):
        has = np.array(has)
        k = (~np.isnan(P) == has).all(1)
        good = ref[(~np.isnan(ref[:, has])).all(1)][:, has]
        if len(good) < 200:
            has = np.array([True, True, False]); good = ref[(~np.isnan(ref[:, has])).all(1)][:, has]
        c = np.linalg.solve(np.cov(good.T), np.ones(has.sum()))
        v[k], w[k] = P[k][:, has] @ c / c.sum(), c.sum()
    return v[rows], w[rows]


def table(D, train, test, use):
    """Standardised on the training rows in each division, empty as the mean; -> training and test matrix."""
    out = []
    A, B, o = D["X"][train][:, use], D["X"][test][:, use], D["obos"]
    ZA, ZB = np.zeros_like(A), np.zeros_like(B)
    for g in (False, True):
        a, b = o[train] == g, o[test] == g
        m, s = np.nanmean(A[a], 0), np.nanstd(A[a], 0)
        few = np.isfinite(A[a]).sum(0) < 100
        s = np.where((s > 1e-9) & ~few, s, np.inf)
        ZA[a], ZB[b] = (A[a] - m) / s, (B[b] - m) / s
    return np.clip(np.nan_to_num(ZA), -4, 4), np.clip(np.nan_to_num(ZB), -4, 4)


def ridge_path(K, k, r, w, lams):
    """Kernel ridge at several strengths, weighted rows. K train x train, k test x train."""
    s = np.sqrt(w)
    e, U = np.linalg.eigh(K * s[:, None] * s[None])
    z = U.T @ (r * s)
    return np.stack([k @ (s * (U @ (z / (e + l)))) for l in lams], 1)


LAMS = np.array([.1, .3, 1, 3, 10, 30, 100, 300, 1000, 3000, 1e5])        # times what one full unit of prior variance would ask


def season_split(D, T, first=2017):
    s = D["season"]
    return np.nonzero((s >= first) & (s < T))[0], np.nonzero(s == T)[0]


SETS = {}


def feature_set(D, name):
    if name in SETS:
        return SETS[name]
    k, f, n = D["kind"], D["family"], D["names"].astype(str)
    tilt = np.isin(k, ("tilt", "both"))
    rich = ["team play", "momentum", "shot places", "style against style (PitchAPI)", "what the players did"]
    out = {"all": tilt, "no style": tilt & ~np.char.startswith(f.astype(str), "style"), "core": tilt & np.isin(f, ["ratings of other kinds", "shots", "xG", "results", "against expectation", "table and season"]),
           "ratings": tilt & (f == "ratings of other kinds"), "ratings+shots": tilt & np.isin(f, ["ratings of other kinds", "shots"]),
           "context": tilt & np.isin(f, ["rest and schedule", "calendar", "travel and place", "turf", "crowd and ground", "moving between divisions", "squad value", "their own meetings", "division", "referee", "what comes next", "table and season", "certainty and swings", "the favourite in context"]),
           "people": tilt & np.isin(f, ["the eleven's ability", "who is missing", "the eleven's legs and habits", "coach", "formation"]), "play": tilt & np.isin(f, rich)}[name]
    SETS[name] = np.nonzero(out)[0]
    return SETS[name]


def ridge(D, T, use="all", blocks=False, arm="full"):
    """Ridge on what the baseline missed; strength picked on the last two seasons before T, each from the seasons before it. `blocks`: a family's
    share of the prior does not grow with how many features it has."""
    cols = feature_set(D, use)
    fam = D["family"][cols]
    scale = np.array([1 / np.sqrt((fam == f).sum()) for f in fam]) if blocks else np.full(len(cols), 1 / np.sqrt(len(cols)))

    def path(T_, lams):
        tr, te = season_split(D, T_)
        r, w = looks(D, tr, arm)
        A, B = table(D, tr, te, cols)
        A, B = A * scale, B * scale
        base = D[arm + "_diff"]
        A, B = np.column_stack([A, .5 * base[tr]]), np.column_stack([B, .5 * base[te]])
        return te, ridge_path(A @ A.T, B @ A.T, r, w, lams)
    score = np.zeros(len(LAMS))
    for V in [v for v in (T - 2, T - 1) if v >= 2018]:
        te, P = path(V, LAMS)
        score += [ll(moved(D[arm][te], D[arm + "_diff"][te], D[arm + "_total"][te], P[:, i]), D["y"][te]).sum() for i in range(len(LAMS))]
    best = LAMS[score.argmin()]
    te, P = path(T, [best])
    return te, P[:, 0], f"strength {best:g}"


def boosted(D, T, kind="lgbm", use="all", rounds=None, seeds=4):
    """Shallow trees on what the baseline missed. Rounds picked like the ridge's strength."""
    import lightgbm as lgb
    cols = feature_set(D, use)
    steps = [0, 25, 50, 100, 150, 250, 400]

    def path(T_):
        tr, te = season_split(D, T_)
        r, w = looks(D, tr)
        A, B = table(D, tr, te, cols)
        A, B = (np.column_stack([M, D["full_diff"][i], D["obos"][i], D["full_total"][i]]) for M, i in ((A, tr), (B, te)))
        out = np.zeros((len(te), len(steps)))
        for s in range(seeds):
            m = lgb.train(dict(objective="regression", verbose=-1, num_threads=2, seed=s, learning_rate=.02, num_leaves=5, max_depth=3, min_data_in_leaf=80, feature_fraction=.15,
                               bagging_fraction=.6, bagging_freq=1, lambda_l2=30.), lgb.Dataset(A, r, weight=w / w.mean(), params=dict(verbose=-1)), max(steps))
            out += np.stack([m.predict(B, num_iteration=k) if k else np.zeros(len(te)) for k in steps], 1) / seeds
        return te, out
    score = np.zeros(len(steps))
    for V in [v for v in (T - 2, T - 1) if v >= 2018]:
        te, P = path(V)
        score += [ll(moved(D["full"][te], D["full_diff"][te], D["full_total"][te], P[:, i]), D["y"][te]).sum() for i in range(len(steps))]
    te, P = path(T)
    return te, P[:, score.argmin()], f"rounds {steps[score.argmin()]}"


def forest(D, T, use="all", kind="extra"):
    from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
    cols = feature_set(D, use)
    tr, te = season_split(D, T)
    r, w = looks(D, tr)
    A, B = table(D, tr, te, cols)
    A, B = (np.column_stack([M, D["full_diff"][i]]) for M, i in ((A, tr), (B, te)))
    m = (ExtraTreesRegressor if kind == "extra" else RandomForestRegressor)(400, min_samples_leaf=40, max_features=.2, n_jobs=3, random_state=1).fit(A, r, sample_weight=w)
    return te, m.predict(B), ""


def lasso(D, T, use="all", ratio=.5):
    from sklearn.linear_model import enet_path
    cols = feature_set(D, use)

    def path(T_, alphas):
        tr, te = season_split(D, T_)
        r, w = looks(D, tr)
        A, B = table(D, tr, te, cols)
        s = np.sqrt(w / w.mean())
        al, co, _ = enet_path(A * s[:, None], r * s, l1_ratio=ratio, alphas=alphas, max_iter=400, tol=1e-3)
        return te, B @ co, (co != 0).sum(0)
    alphas = np.array([.5, .35, .25, .18, .13, .1, .07, .05])
    score = np.zeros(len(alphas))
    for V in [v for v in (T - 2, T - 1) if v >= 2018]:
        te, P, _ = path(V, alphas)
        score += [ll(moved(D["full"][te], D["full_diff"][te], D["full_total"][te], P[:, i]), D["y"][te]).sum() for i in range(len(alphas))]
    te, P, n = path(T, alphas)
    i = score.argmin()
    return te, P[:, i], f"alpha {alphas[i]}, {n[i]} features"


def pls(D, T, use="all", n=2):
    from sklearn.cross_decomposition import PLSRegression
    cols = feature_set(D, use)
    tr, te = season_split(D, T)
    r, w = looks(D, tr)
    A, B = table(D, tr, te, cols)
    m = PLSRegression(n, scale=False).fit(A, r)
    fitted, p = m.predict(A).ravel(), m.predict(B).ravel()
    return te, p * .5, ""


def rbf(D, T, use="all", gamma=.3):
    """A Gaussian process in all features at once: smooth curves and combinations, not only straight lines."""
    cols = feature_set(D, use)

    def path(T_, lams):
        tr, te = season_split(D, T_)
        r, w = looks(D, tr)
        A, B = table(D, tr, te, cols)
        A, B = A / np.sqrt(A.shape[1]), B / np.sqrt(A.shape[1])
        sq = lambda P, Q: (P ** 2).sum(1)[:, None] + (Q ** 2).sum(1)[None] - 2 * P @ Q.T
        return te, ridge_path(np.exp(-gamma * sq(A, A)), np.exp(-gamma * sq(B, A)), r, w, lams)
    score = np.zeros(len(LAMS))
    for V in [v for v in (T - 2, T - 1) if v >= 2018]:
        te, P = path(V, LAMS)
        score += [ll(moved(D["full"][te], D["full_diff"][te], D["full_total"][te], P[:, i]), D["y"][te]).sum() for i in range(len(LAMS))]
    te, P = path(T, [LAMS[score.argmin()]])
    return te, P[:, 0], f"strength {LAMS[score.argmin()]:g}"


LEARNERS = {"ridge": ridge, "ridge_blocks": lambda D, T: ridge(D, T, blocks=True), "ridge_core": lambda D, T: ridge(D, T, "core"), "ridge_ratings": lambda D, T: ridge(D, T, "ratings"),
            "ridge_shots": lambda D, T: ridge(D, T, "ratings+shots"), "ridge_nostyle": lambda D, T: ridge(D, T, "no style"), "ridge_context": lambda D, T: ridge(D, T, "context"), "ridge_people": lambda D, T: ridge(D, T, "people"),
            "ridge_play": lambda D, T: ridge(D, T, "play"), "trees": boosted, "trees_core": lambda D, T: boosted(D, T, use="core"), "extra": forest, "forest": lambda D, T: forest(D, T, kind="rf"),
            "extra_core": lambda D, T: forest(D, T, use="core"), "lasso": lasso, "lasso_core": lambda D, T: lasso(D, T, "core"), "pls": pls, "pls_core": lambda D, T: pls(D, T, "core"),
            "rbf": rbf, "rbf_core": lambda D, T: rbf(D, T, "core")}


def job(a):
    name, T = a
    t = time.time()
    te, add, note = LEARNERS[name](load(), T)
    return name, T, te, add, note, time.time() - t


def report(D, name, add, years, more=0.0):
    k = np.isin(D["season"], list(years)) & ~np.isnan(add)
    out = f"{name:16s}"
    for arm in ("full", "average"):
        q = moved(D["full"], D["full_diff"], D["full_total"], np.nan_to_num(add), more)
        v = ll(q[k], D["y"][k]) - ll(D[arm][k], D["y"][k])
        out += f" | {arm[:4]} {v.mean():+.4f} (t {tval(v):+.1f})"
        if arm == "full":
            o = D["obos"][k]
            out += f" ES {v[~o].mean():+.4f} ({tval(v[~o]):+.1f}) OB {v[o].mean():+.4f} ({tval(v[o]):+.1f}); by season " + " ".join(f"{v[D['season'][k] == s].mean():+.4f}" for s in years)
    return out + f" | sd of what it adds {add[k].std():.3f}"


if __name__ == "__main__":
    names, years = sys.argv[1].split(","), FINAL if "final" in sys.argv else DEV
    D = load()
    adds, notes = {n: np.full(len(D["y"]), np.nan) for n in names}, {n: [] for n in names}
    with ProcessPoolExecutor(5) as pool:
        for name, T, te, add, note, sec in pool.map(job, [(n, T) for n in names for T in years]):
            adds[name][te] = add
            notes[name].append(note)
    for n in names:
        np.savez_compressed(f"{H}pred_{n}{'_final' if 'final' in sys.argv else ''}.npz", add=adds[n], id=D["id"])
        print(report(D, n, adds[n], years), "|", "; ".join(notes[n]), flush=True)
