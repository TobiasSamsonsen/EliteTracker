"""Different kinds of learner on the same footing: what the anchor of blocks.py missed, from every feature or from the shots alone. Development seasons.
Strengths are fixed at values one would write down beforehand (heavy shrinkage), three per kind so that the spread shows; none is picked here."""
import os, sys, time
sys.path.insert(0, "experiments/improvements/ml")
import numpy as np
from concurrent.futures import ProcessPoolExecutor
import blocks as B, learn as L

GROUPS = {"everything": None, "shots": ["shots"], "core": B.CORE}

def job(a):
    kind, group, T = a
    D = B.load(); s = D["season"]
    tr, te = np.nonzero((s < T) & (s >= 2016))[0], np.nonzero(s == T)[0]
    r, w = L.looks(D, tr, "anchor"); w = w / w.mean()
    X, Z, _, cols = B.design(D, tr, te, GROUPS[group] or list(np.unique(D["family"])))
    X, Z = X[:, 5:], Z[:, 5:]                         # the features alone; no slack for the anchor
    p = X.shape[1]; out = {}
    if kind == "ridge":
        for pct, h2 in (("1", .01), ("3", .03), ("8", .08)):      # share of a match's noise the features may explain
            K = X @ X.T / p; out[f"explains {pct} %"] = L.ridge_path(K, Z @ X.T / p, r, w / r.var(), [1 / h2 * 1.0])[:, 0]
    elif kind == "rbf":
        sq = lambda P, Q: ((P ** 2).sum(1)[:, None] + (Q ** 2).sum(1)[None] - 2 * P @ Q.T) / p
        for g in (.15, .4, 1.0):
            out[f"width {g}"] = L.ridge_path(np.exp(-g * sq(X, X)), np.exp(-g * sq(Z, X)), r - 0, w / r.var(), [20.0])[:, 0]
    elif kind == "lasso":
        from sklearn.linear_model import enet_path
        sw = np.sqrt(w); al = np.array([.16, .11, .08]); _, co, _ = enet_path(X * sw[:, None], r * sw, l1_ratio=.5, alphas=al, max_iter=300, tol=1e-3)
        for i in range(3): out[f"alpha {al[i]}"] = Z @ co[:, i]
    elif kind == "lightgbm":
        import lightgbm as lgb
        q = {k: 0 for k in (60, 150, 300)}
        for sd in range(4):
            m = lgb.train(dict(objective="regression", verbose=-1, num_threads=2, seed=sd, learning_rate=.02, num_leaves=5, max_depth=3, min_data_in_leaf=80, feature_fraction=.15 if p > 100 else .4, bagging_fraction=.6, bagging_freq=1, lambda_l2=30., max_bin=63),
                          lgb.Dataset(X, r, weight=w, params=dict(verbose=-1, max_bin=63)), 300)
            for k in q: q[k] = q[k] + m.predict(Z, num_iteration=k) / 4
        out = {f"{k} trees": v for k, v in q.items()}
    elif kind == "xgboost":
        import xgboost as xgb
        d, e = xgb.DMatrix(X, r, weight=w), xgb.DMatrix(Z)
        m = xgb.train(dict(objective="reg:squarederror", eta=.02, max_depth=3, min_child_weight=60, subsample=.6, colsample_bynode=.15 if p > 100 else .4, reg_lambda=30., nthread=2, seed=1, verbosity=0, max_bin=64), d, 300)
        for k in (60, 150, 300): out[f"{k} trees"] = m.predict(e, iteration_range=(0, k))
    elif kind in ("extra trees", "forest"):
        from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
        for leaf in (25, 60, 120):
            out[f"leaf {leaf}"] = (ExtraTreesRegressor if kind[0] == "e" else RandomForestRegressor)(150, min_samples_leaf=leaf, max_features=.15 if p > 100 else .4, n_jobs=2, random_state=1).fit(X, r, sample_weight=w).predict(Z)
    elif kind == "network":
        import torch; torch.set_num_threads(2); torch.manual_seed(1); nn = torch.nn; F = nn.functional; dv = "cuda"
        P, Q, y, ww = (torch.tensor(v, dtype=torch.float32, device=dv) for v in (X, Z, r, w)); M = 16
        for wd in (.3, 1., 3.):
            W1, W2, b = (nn.Parameter(v) for v in (torch.randn(M, p, 24, device=dv) / p ** .5, torch.zeros(M, 24, 1, device=dv), torch.zeros(M, 1, 24, device=dv))); opt = torch.optim.AdamW([W1, W2, b], lr=2e-3, weight_decay=wd)
            for _ in range(300):
                i = torch.randint(len(P), (M, 512), device=dv); h = F.dropout(F.silu(torch.bmm(F.dropout(P[i], .2), W1) + b), .4); l = (ww[i] * (torch.bmm(h, W2)[..., 0] - y[i]) ** 2).mean() * M; opt.zero_grad(); l.backward(); opt.step()
            with torch.no_grad(): out[f"decay {wd}"] = torch.bmm(F.silu(torch.bmm(Q.expand(M, -1, -1), W1) + b), W2).mean(0)[:, 0].cpu().numpy()
    return kind, group, te, out

if __name__ == "__main__":
    D = B.load(); k = np.isin(D["season"], list(L.DEV)); y = D["y"]; o = D["obos"][k]
    kinds = sys.argv[1].split(",")
    jobs = [(q, g, T) for q in kinds for g in GROUPS for T in L.DEV]
    got = {}
    with ProcessPoolExecutor(int(os.environ.get("POOL", 6))) as pool:
        for q, g, te, out in pool.map(job, jobs):
            for n, v in out.items(): got.setdefault((q, g, n), np.full(len(y), np.nan))[te] = v
    b, f = L.ll(D["anchor"][k], y[k]), L.ll(D["full"][k], y[k])
    for (q, g, n), v in got.items():
        z = L.ll(L.moved(D["anchor"], D["anchor_diff"], D["anchor_total"], np.nan_to_num(v))[k], y[k])
        print(f"{q:12s}{g:11s}{n:15s} on the anchor {(z-b).mean():+.4f} (t {L.tval(z-b):+.1f}) ES {(z-b)[~o].mean():+.4f} OB {(z-b)[o].mean():+.4f} | against the baseline {(z-f).mean():+.4f} (t {L.tval(z-f):+.1f}) | adds sd {v[k].std():.3f}", flush=True)
