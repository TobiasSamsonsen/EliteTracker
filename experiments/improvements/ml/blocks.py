"""All families at once, each with a strength of its own: how much a family is trusted for season T is what best explains the seasons before
(the marginal likelihood), so a family that has shown nothing gets nothing. Anchor: half the leak-free baseline, half the pooled learners of leagues.py.

    blocks.py dev|final NAME[,NAME...]   # -> out/ml/blocks_NAME_*.npz
Runs in the ML environment."""
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, "experiments/improvements/ml")
import learn as L  # noqa: E402

warnings.filterwarnings("ignore")
POOL = ("ridge_all", "lgbm_all", "mlp_all")


def load(tags=("dev",)):
    """learn.load plus the anchor: expected goal difference and total, and the odds they make."""
    D = L.load()
    at = {k: i for i, k in enumerate(D["id"].tolist())}
    n = len(D["y"])
    V = np.zeros((n, 2)); seen = np.zeros(n)
    for k in POOL:
        for t in tags:
            z = np.load(f"{L.H}pooled_{k}_{t}.npz")
            i = np.array([at.get(q, -1) for q in z["id"].tolist()]); ok = i >= 0
            V[i[ok]] += z["v"][ok] / len(POOL); seen[i[ok]] += 1
    V[seen < len(POOL)] = np.nan
    D["pooled"], D["pooled_total"] = 1.05 * V[:, 0], V[:, 1]
    has = ~np.isnan(D["full"][:, 0])
    own = L.grid(((V[:, 1] + D["pooled"]) / 2).clip(.1), ((V[:, 1] - D["pooled"]) / 2).clip(.1))
    D["pooled_odds"] = own
    D["anchor_diff"] = np.where(has, .5 * D["pooled"] + .5 * np.nan_to_num(D["full_diff"]), D["pooled"])
    D["anchor_total"] = np.where(has, .5 * V[:, 1] + .5 * np.nan_to_num(D["full_total"]), V[:, 1])
    mixed = L.moved(np.nan_to_num(D["full"], nan=1 / 3), np.nan_to_num(D["full_diff"]), np.nan_to_num(D["full_total"], nan=3), D["anchor_diff"] - np.nan_to_num(D["full_diff"]))
    D["anchor"] = np.where(has[:, None], mixed, own)
    e = .05
    d, t = D["anchor_diff"], D["anchor_total"]
    f = lambda x: (lambda g: g[:, 0] - g[:, 2])(L.grid(((t + x) / 2).clip(.08), ((t - x) / 2).clip(.08)))
    D["anchor_slope"] = (f(d + e) - f(d - e)) / (2 * e)
    return D


def design(D, train, test, families):
    """Training and test matrix and which block each column belongs to; first the house's own say (baseline minus pooled) and the anchor's slack."""
    tilt = np.isin(D["kind"], ("tilt", "both")) & np.isin(D["family"], families)
    cols = np.nonzero(tilt)[0]
    A, B = L.table(D, train, test, cols)
    house = np.nan_to_num(D["full_diff"] - D["pooled"]); slack = D["anchor_diff"]; o = D["obos"] * 1.0
    own = np.column_stack([house, slack, slack * o, 1 - o, o])
    names = ["house", "slack", "slack", "level", "level"]
    block = np.concatenate([names, D["family"][cols]])
    scale = np.concatenate([np.ones(5), np.full(len(cols), 1.0)])
    return np.column_stack([own[train], A]) * scale, np.column_stack([own[test], B]) * scale, block, cols


def evidence(G, c, yy, n, logw, v, p_of, s2):
    """log marginal likelihood of block variances v (relative to the noise s2 = 1 scale)."""
    a = 1 / v[p_of]
    M = G / s2 + np.diag(a)
    C = np.linalg.cholesky(M)
    m = np.linalg.solve(C, c / s2)
    return .5 * (m @ m) - np.log(np.diag(C)).sum() - .5 * np.log(v[p_of]).sum() - .5 * yy / s2 - .5 * n * np.log(s2) + logw


def fit(A, r, w, block, rounds=60, floor=1e-9, earn=0.0):
    """Ridge with a variance per block by MacKay's fixed point. `earn`: a block must raise the log evidence by this much to stay."""
    names, p_of = np.unique(block, return_inverse=True)
    size = np.bincount(p_of)
    keep = np.arange(len(block))
    v = np.full(len(names), .02) / size
    s2 = 1.0
    Aw = A * w[:, None]
    G0, c0, yy = Aw.T @ A, Aw.T @ r, (w * r * r).sum()
    n = len(r)

    def solve(v, s2, keep):
        a = 1 / v[p_of[keep]]
        S = np.linalg.inv(G0[np.ix_(keep, keep)] / s2 + np.diag(a))
        return S @ (c0[keep] / s2), np.diag(S)

    def settle(v, s2, active):
        for _ in range(rounds):
            keep = np.nonzero(active[p_of])[0]
            b, var = solve(v, s2, keep)
            g = p_of[keep]
            new = v.copy()
            df = 0.0
            for k in np.nonzero(active)[0]:
                m = g == k
                gam = m.sum() - (var[m] / v[k]).sum()
                df += gam
                new[k] = max((b[m] ** 2).sum() / max(gam, 1e-6), floor) if gam > 1e-6 else floor
            res = yy - 2 * b @ c0[keep] + b @ G0[np.ix_(keep, keep)] @ b
            s2n = res / max(n - df, 1)
            active = active & (new * size > 1e-6)
            if np.max(np.abs(np.log(new / v))[active], initial=0) < .02:
                v, s2 = new, s2n
                break
            v, s2 = new, s2n
        keep = np.nonzero(active[p_of])[0]
        return v, s2, active, keep
    v, s2, active, keep = settle(v, s2, np.ones(len(names), bool))
    if earn:
        def ev(act):
            k = np.nonzero(act[p_of])[0]
            return evidence(G0[np.ix_(k, k)], c0[k], yy, n, 0.0, v, p_of[k], s2) if len(k) else -.5 * yy / s2 - .5 * n * np.log(s2)
        while True:
            now = ev(active)
            loss = {k: now - ev(active & (np.arange(len(names)) != k)) for k in np.nonzero(active)[0]}
            if not loss:
                break
            worst = min(loss, key=loss.get)
            if loss[worst] >= earn:
                break
            active = active & (np.arange(len(names)) != worst)
            v, s2, active, keep = settle(v, s2, active)
    b, _ = solve(v, s2, keep) if len(keep) else (np.zeros(0), None)
    beta = np.zeros(A.shape[1]); beta[keep] = b
    return beta, {str(names[k]): float((A[:, p_of == k] @ beta[p_of == k]).std()) for k in np.nonzero(active)[0]}


CORE = ["ratings of other kinds", "shots", "the eleven's ability", "who is missing", "the eleven's legs and habits", "table and season"]
WANT = {"everything": None, "everything_strict": None, "everything_late": None, "core": CORE, "core_strict": CORE, "shots": ["shots"], "shots_ratings": ["shots", "ratings of other kinds"], "none": []}


def job(a):
    name, T, tags = a
    t0 = time.time()
    D = load(tags)
    fams = WANT[name] if WANT[name] is not None else [f for f in np.unique(D["family"])]
    s = D["season"]
    train, test = np.nonzero((s < T) & (s >= 2016))[0], np.nonzero(s == T)[0]
    r, w = L.looks(D, train, "anchor")
    if name.endswith("late"):
        w = w * .5 ** ((T - 1 - s[train]) / 3)
    A, B, block, cols = design(D, train, test, fams)
    beta, said = fit(A, r, w, block, earn=2.0 if name.endswith("strict") else 0.0)
    return name, T, test, B @ beta, said, time.time() - t0


def report(D, name, add, years):
    k = np.isin(D["season"], list(years)) & ~np.isnan(add)
    y, o = D["y"], D["obos"][k]
    q = L.moved(D["anchor"], D["anchor_diff"], D["anchor_total"], np.nan_to_num(add))
    out = f"{name:20s}"
    for arm in ("full", "average", "anchor"):
        v = L.ll(q[k], y[k]) - L.ll(D[arm][k], y[k])
        out += f" | {arm[:4]} {v.mean():+.4f} (t {L.tval(v) if v.std() else 0:+.1f})"
        if arm != "average":
            by = lambda g: " ".join(f"{v[(D['season'][k] == s) & (o == g)].mean():+.4f}" for s in years)
            out += f" ES {v[~o].mean():+.4f} ({by(False)}) OB {v[o].mean():+.4f} ({by(True)})"
    return out


if __name__ == "__main__":
    dev = sys.argv[1] == "dev"
    years, tags = (L.DEV, ("dev",)) if dev else (L.FINAL, ("dev", "final"))
    names = sys.argv[2].split(",")
    D = load(tags)
    adds = {n: np.full(len(D["y"]), np.nan) for n in names}
    print(report(D, "the anchor alone", np.zeros(len(D["y"])), years))
    said = {n: {} for n in names}
    with ProcessPoolExecutor(5) as pool:
        for n, T, te, add, s, sec in pool.map(job, [(n, T, tags) for n in names for T in years]):
            adds[n][te] = add; said[n][T] = s
    for n in names:
        np.savez(f"{L.H}blocks_{n}_{sys.argv[1]}.npz", id=D["id"], add=adds[n])
        print(report(D, n, adds[n], years), flush=True)
        for T, s in said[n].items():
            print(f"      {T}: " + ", ".join(f"{k} {v:.3f}" for k, v in sorted(s.items(), key=lambda q: -q[1]) if v > .004))
