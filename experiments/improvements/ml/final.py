"""The locked choice and its companions, 2020-2026, written and hashed before anything is scored. ML environment.

    final.py predict      # -> out/ml/final_*.pred ({match id: [home, draw, away]}) and their hashes; opens no odds
    final.py score        # 2025-2026 against the leak-free model, by the protocol
"""
import hashlib
import json
import sys

sys.path.insert(0, "experiments/improvements/ml")
import numpy as np

import blocks as B
import learn as L

GROUPS = {"anchor": [], "choice": ["shots"], "six": B.CORE, "everything": None}


def ridge(D, cols, arm, first, T, h2=.03):
    s = D["season"]
    tr, te = np.nonzero((s < T) & (s >= first) & ~np.isnan(D[arm + "_diff"]))[0], np.nonzero(s == T)[0]
    if not len(cols):
        return te, np.zeros(len(te))
    r, w = L.looks(D, tr, arm)
    X, Z = L.table(D, tr, te, cols)
    w = w / w.mean() / r.var()
    q = X.shape[1]
    return te, Z @ np.linalg.solve((X * w[:, None]).T @ X + np.eye(q) * q / h2, (X * w[:, None]).T @ r)


def predict():
    D = B.load(("dev", "final"))
    tilt = np.isin(D["kind"], ("tilt", "both"))
    for name in (*GROUPS, "no_leagues"):
        arm = "full" if name == "no_leagues" else "anchor"
        fams = ["shots"] if name == "no_leagues" else GROUPS[name]
        cols = np.nonzero(tilt & (np.isin(D["family"], fams) if fams is not None else True))[0]
        out = {}
        for T in range(2020, 2027):
            te, add = ridge(D, cols, arm, 2017 if arm == "full" else 2016, T)
            q = L.moved(D[arm][te], D[arm + "_diff"][te], D[arm + "_total"][te], add)
            out |= {i: [float(x) for x in p] for i, p in zip(D["id"][te].tolist(), q)}
        body = json.dumps(out, sort_keys=True).encode()
        open(f"{L.H}final_{name}.pred", "wb").write(body)
        print(name, len(out), hashlib.sha256(body).hexdigest()[:16])


def table_of(D, name):
    t = json.load(open(f"{L.H}final_{name}.pred" if not name.endswith(".pred") else name))
    return np.array([t.get(i, [np.nan] * 3) for i in D["id"].tolist()])


def boot(v, date, draws=10000):
    days, at = np.unique(date, return_inverse=True)
    a, n = np.bincount(at, v), np.bincount(at)
    rng = np.random.default_rng(0)
    i = rng.integers(0, len(days), (draws, len(days)))
    m = a[i].sum(1) / n[i].sum(1)
    return np.quantile(m, [.025, .975])


def score(names=("anchor", "choice", "no_leagues", "six", "everything")):
    D = L.load(); y, s, o = D["y"], D["season"], D["obos"]
    Y = np.eye(3)[y]
    brier = lambda q: ((q - Y) ** 2).sum(1)
    rps = lambda q: ((np.cumsum(q, 1) - np.cumsum(Y, 1))[:, :2] ** 2).sum(1) / 2
    for title, years in (("FINAL 2025-2026", (2025, 2026)), ("development 2020-2024", range(2020, 2025)), ("2021-2026", range(2021, 2027))):
        k = np.isin(s, list(years)); print(f"== {title}, n {k.sum()}; baseline {L.ll(D['full'], y)[k].mean():.4f}, average {L.ll(D['average'], y)[k].mean():.4f}")
        for name in names:
            q = table_of(D, name); line = f"{name:11s}"
            for g, lab in ((k, "both"), (k & ~o, "ES"), (k & o, "OB")):
                v = (L.ll(q, y) - L.ll(D["full"], y))[g]; lo, hi = boot(v, D["date"][g]); line += f" | {lab} {v.mean():+.4f} [{lo:+.4f}, {hi:+.4f}] t {L.tval(v):+.1f}"
            u = (L.ll(q, y) - L.ll(D["average"], y))[k]
            line += f" | against average {u.mean():+.4f} (t {L.tval(u):+.1f}) | Brier {(brier(q) - brier(D['full']))[k].mean():+.4f} (t {L.tval((brier(q) - brier(D['full']))[k]):+.1f}) RPS {(rps(q) - rps(D['full']))[k].mean():+.4f} (t {L.tval((rps(q) - rps(D['full']))[k]):+.1f}) | "
            print(line + " ".join(f"{(L.ll(q, y) - L.ll(D['full'], y))[k & (s == T)].mean():+.4f}" for T in years))


if __name__ == "__main__":
    predict() if sys.argv[1] == "predict" else score(sys.argv[2:]) if sys.argv[2:] else score()
