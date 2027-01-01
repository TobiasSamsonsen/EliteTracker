"""The trees in the odds of UEFA's qualifying. Protocol: europe_better.md, R3. By hand once a summer, after `europe_strengths.py`.

    PYTHONPATH=src python experiments/improvements/ml/europe_qualifying.py export FOLDER      # what the trees read, by the site's own code, and the odds without them
    python experiments/improvements/ml/europe_qualifying.py score                             # needs xgboost and scikit-learn
    python experiments/improvements/ml/europe_qualifying.py write                             # -> data/europe_trees.json, taught by every season before the one `europe_strengths.py` is set to

xgboost is used here alone, by hand; the site reads the trees with numpy (`model/europe_odds.py`).
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

OUT = Path("experiments/improvements/out/ml/better")
SHARE = 0.35


def export(folder):
    sys.path[:0] = ["experiments/improvements"]
    import europe_strengths as es
    from elitetracker.model import europe_odds
    D = es.known(folder)
    _, p = es.walk(D, range(2018, es.SEASON + 1))
    past = D["past"]
    X = np.array([europe_odds.columns(m, tuple(w), D["lines"].get(s, D["lines"][2016]), t, v, past[k]) for m, w, s, t, v, k in zip(D["met"], D["worth"], D["season"], D["turf"], D["level"], D["key"])])
    np.savez_compressed(OUT / "trees.npz", X=X, names=np.array(europe_odds.NAMES), p=p, target=es.SEASON, **{k: D[k] for k in ("season", "proper", "y", "nor")}, key=np.array(["|".join(k) for k in D["key"]]))
    print(X.shape, "missing", {n: round(float(v), 2) for n, v in zip(europe_odds.NAMES, np.isnan(X).mean(0)) if v}, "second legs", int(X[:, europe_odds.NAMES.index("second")].sum()))


def pool(a, b, w=SHARE):
    p = np.clip(a, 1e-6, 1) ** (1 - w) * np.clip(b, 1e-6, 1) ** w
    return p / p.sum(1, keepdims=True)


def taught(X, y, seed=1):
    import xgboost as xgb
    return xgb.train(dict(objective="multi:softprob", num_class=3, eta=0.03, max_depth=3, min_child_weight=40, subsample=0.7, colsample_bynode=0.4, reg_lambda=20.0, nthread=2, seed=seed, verbosity=0), xgb.DMatrix(X, y), 200)


def one(a):
    kind, T, seed = a
    d = np.load(OUT / "trees.npz")
    X, y, s = d["X"], d["y"], d["season"]
    tr, te = s < T, (s == T) & ~d["proper"]
    if kind == "xgboost":
        import xgboost as xgb
        return taught(X[tr], y[tr], seed).predict(xgb.DMatrix(X[te]))
    from sklearn.ensemble import ExtraTreesClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    return make_pipeline(SimpleImputer(), ExtraTreesClassifier(600, min_samples_leaf=25, max_features=0.3, n_jobs=2, random_state=seed)).fit(X[tr], y[tr]).predict_proba(X[te])


def score():
    d = np.load(OUT / "trees.npz")
    y, s, q, p = d["y"], d["season"], ~d["proper"], d["p"]
    jobs = [(kind, T, 1) for kind in ("xgboost", "extra") for T in range(2018, 2027)] + [("xgboost", T, seed) for seed in (2, 3) for T in range(2018, 2027)]
    with ProcessPoolExecutor(6) as workers:
        got = list(workers.map(one, jobs))
    told = {}
    for (kind, T, seed), v in zip(jobs, got):
        told.setdefault((kind, seed), np.full_like(p, np.nan))[(s == T) & q] = v
    loss = lambda v: -np.log(np.clip(v[np.arange(len(y)), y], 1e-9, 1))
    x1, extra = told["xgboost", 1], told["extra", 1]
    ways = {"XGBoost": pool(p, x1), "both": pool(p, (x1 + extra) / 2), "extra trees": pool(p, extra), "XGBoost, another seed": pool(p, told["xgboost", 2]), "XGBoost, a third": pool(p, told["xgboost", 3]),
            "XGBoost, three seeds": pool(p, (x1 + told["xgboost", 2] + told["xgboost", 3]) / 3), "XGBoost alone": x1}
    for lab, k in (("2018-2024", q & (s >= 2018) & (s <= 2024)), ("2025-2026", q & (s >= 2025)), ("all", q & (s >= 2018)), ("Norwegian clubs", q & (s >= 2018) & d["nor"])):
        now = loss(p)[k]
        print(f"{lab}, n {k.sum()}, now {now.mean():.4f}")
        for name, v in ways.items():
            e = loss(v)[k] - now
            print(f"    {name:22s} {e.mean():+.4f} (t {e.mean() / e.std() * len(e) ** 0.5:+.1f})")
    e = loss(ways["XGBoost"]) - loss(p)
    print("by season", {T: round(float(e[q & (s == T)].mean()), 4) for T in range(2018, 2027)})
    k = q & (s >= 2018)
    print("home wins said", p[k, 0].mean().round(3), "with trees", ways["XGBoost"][k, 0].mean().round(3), "were", (y[k] == 0).mean().round(3), "; draws", p[k, 1].mean().round(3), ways["XGBoost"][k, 1].mean().round(3), (y[k] == 1).mean().round(3))


def write():
    """The trees as lists: for each a node's column, its value, the nodes on either side and where an unknown goes; a leaf has column -1."""
    d = np.load(OUT / "trees.npz")
    s, target = d["season"], int(d["target"])                      # before the season's first match the export has none of it
    model = taught(d["X"][s < target], d["y"][s < target])
    dump, trees = json.loads(model.save_raw("json")), []
    for t in dump["learner"]["gradient_booster"]["model"]["trees"]:
        leaf = [n < 0 for n in t["left_children"]]
        trees.append([[-1 if e else int(c) for e, c in zip(leaf, t["split_indices"])], [float(f"{v:.6g}" if e else f"{v:.9g}") for e, v in zip(leaf, t["split_conditions"])],
                      [max(0, n) for n in t["left_children"]], [max(0, n) for n in t["right_children"]], [int(v) for v in t["default_left"]]])
    base = json.loads(dump["learner"]["learner_model_param"]["base_score"])
    Path("data/europe_trees.json").write_text('{\n"season":' + str(target) + ',\n"names":' + json.dumps(list(map(str, d["names"]))) + ',\n"start":' + json.dumps([float(f"{v:.6g}") for v in base]) + ',\n"trees":[\n' + ",\n".join(json.dumps(t, separators=(",", ":")) for t in trees) + "\n]\n}\n", encoding="utf-8", newline="\n")
    import xgboost as xgb
    np.savez(OUT / "trees_check.npz", X=d["X"][s == s.max()], p=model.predict(xgb.DMatrix(d["X"][s == s.max()])))
    print(len(trees), "trees, base score", base, Path("data/europe_trees.json").stat().st_size, "bytes")


if __name__ == "__main__":
    {"export": export, "score": score, "write": write}[sys.argv[1]](*sys.argv[2:])
