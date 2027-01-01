"""The plain terms' numbers and coefficients -> out/ml/plain/terms.npz and counts.npz. Protocol: plain.md. ML environment, after recheck.py base; then plain.py.

    plain_terms.py build | check"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements/ml"]
import europe_learn as E  # noqa: E402
import europe_signals as S  # noqa: E402
import gaps as g  # noqa: E402
import learn as L  # noqa: E402
import recheck as R  # noqa: E402
import tuned as t  # noqa: E402

H = Path("experiments/improvements/out/ml")
O = H / "plain"
YEARS = range(2021, 2028)
FORM = {"shot share": ("shot_share|for|h8|d",), "on target": ("on_target|for|h8|d", "on_target|against|h8|d"), "xG form": ("xg|for|h8|d", "xg|against|h8|d"),
        "box share": ("box_share|for|h8|d",), "xT form": ("xt|for|h8|d", "xt|against|h8|d"), "territory": ("field_tilt|for|h8|d",)}
MEN = ("regular eleven", "under 22", "first start back", "tournament men")


def net(X, names, cols):
    at = {k: i for i, k in enumerate(np.asarray(names).astype(str))}
    v = X[:, at[cols[0]]].astype(float)
    return v if len(cols) == 1 else v - X[:, at[cols[1]]]


def men(D):
    n = D["names"].tolist()
    return dict(zip(MEN, (D["metric"][:, 0], D["seven"][:, n.index("young")], D["return"][:, 0], D["seven"][:, n.index("capped")])))


def coefficient(D, x, first, good, cross=False):
    """Least squares of what the baseline missed on x, its own goal difference beside it -> coefficient, a, b, t, matches."""
    d = D["base_diff"]
    k = np.nonzero((D["day"] < first) & good & ~np.isnan(x) & ~np.isnan(d))[0]
    if len(k) < 150 or np.ptp(x[k]) == 0:
        return 0.0, 0.0, 0.0, 0.0, len(k)
    r, w = L.looks(D, k, "base")
    B = np.column_stack([np.ones(len(k)), d[k]])
    fit = lambda A, y: np.linalg.solve((A * w[:, None]).T @ A, (A * w[:, None]).T @ y)
    a, b = (0.0, 0.0) if cross else fit(B, x[k])
    A = np.column_stack([B, x[k]])
    q = fit(A, r)
    e = r - A @ q
    se = (np.linalg.inv((A * w[:, None]).T @ A)[2, 2] * (w * e * e).mean()) ** .5
    return q[2], a, b, q[2] / se, len(k)


def sources():
    N = t.norway()
    D, XA, XN, ok = t.data("every statistic", N)
    A = R.everything("L")[0]
    M = R.everything("N")[0]
    at = {k: i for i, k in enumerate(M["id"].tolist())}
    row = np.array([at.get(k, -1) for k in N["id"].tolist()])
    pick = lambda v: np.where(row >= 0, v[row], np.nan)
    X = {k: net(N["X"], N["names"], c) if k in ("shot share", "on target", "xG form") else np.where(ok, net(XN, D["names"], c), np.nan) for k, c in FORM.items()}
    X |= {k: pick(v) for k, v in men(M).items()}
    heat = pick(M["C"][:, 0, g.AT["heat"]])
    return N, D, A, X, heat, {k: net(D["X"], D["names"], c) for k, c in FORM.items()}, men(A)


def coefficients(N, D, A, heat, form, squad):
    out = {}
    H1 = N | {"base": N["full"], "base_diff": N["full_diff"], "base_total": N["full_total"], "base_slope": N["full_slope"]}
    for T in YEARS:
        first = N["day"][N["season"] == T].min() if (N["season"] == T).any() else N["day"].max() + 60
        for k, x in form.items():
            out[T, k] = coefficient(D, x, first, (D["season"] >= 2021) & D["has"].astype(bool))
        for k, x in squad.items():
            out[T, k] = coefficient(A, x, first, A["season"] >= 2021)
        out[T, "heat"] = coefficient(H1, heat * N["full_diff"], first, N["right"], cross=True)
    return out


def build():
    O.mkdir(parents=True, exist_ok=True)
    N, D, A, X, heat, form, squad = sources()
    C = coefficients(N, D, A, heat, form, squad)
    X["heat"] = heat
    names = list(X)
    np.savez(O / "terms.npz", id=N["id"], names=names, X=np.column_stack([X[k] for k in names]), years=list(YEARS), C=np.array([[C[T, k][:3] for k in names] for T in YEARS]))
    s = np.where(N["right"] & (N["season"] >= 2023))[0]
    for k in names:
        c = C[2027, k]
        print(f"{k:18s} coefficient by season " + " ".join(f"{C[T, k][0]:+.3f}" for T in range(2022, 2028)) + f" | up to 2026: t {c[3]:+.1f}, n {c[4]}, b {c[2]:+.3f} | Norway: known {np.isfinite(X[k][s]).mean():.2f}, sd {np.nanstd(X[k][s]):.3f}, so one sd is {c[0] * np.nanstd(X[k][s]):+.3f} goals")
    z, ids = np.load(H / "europe/stats.npz")["S"], np.load(H / "general/all2.npz")["id"].tolist()
    nor = set(N["id"][~N["obos"]].tolist())
    v = z[:, S.AT["box_touches"]]
    k = [i for i, q in enumerate(ids) if q in nor and np.isfinite(v[i]).all()]
    np.savez(O / "counts.npz", id=np.array([ids[i] for i in k]), box=v[k])
    print("matches with touches in the box:", len(k))


def check():
    N, D, A, _, heat, form, squad = sources()
    rng, first = np.random.default_rng(2), N["day"][N["season"] == 2025].min()

    def noisy(d):
        late = (d["day"] >= first)[:, None]
        goals = np.where(late, rng.integers(0, 9, d["goals"].shape), d["goals"]).astype(float)
        return d | {"goals": goals, "y": E.outcome(goals), "xg": np.where(late, rng.random(d["xg"].shape) * 5, d["xg"])}
    a, b = coefficients(N, D, A, heat, form, squad), coefficients(noisy(N), noisy(D), noisy(A), heat, form, squad)
    print("noise from 2025's first day on, largest change in the coefficients to 2025:", max(abs(a[k][0] - b[k][0]) for k in a if k[0] <= 2025), "; in 2026's and 2027's:", round(max(abs(a[k][0] - b[k][0]) for k in a if k[0] > 2025), 3))


if __name__ == "__main__":
    {"build": build, "check": check}[sys.argv[1]]()
