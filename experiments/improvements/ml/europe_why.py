"""Why shots help in Norway and not in 27 other leagues. Exploratory: thought of after part A of europe.md had been scored, so nothing here is a clean test. ML environment.
(1) xG hidden, from the baseline and from what is learnt: do shots help then? (2) A few ratings instead of 50 columns. (3) Norway's two divisions with and without xG."""
import sys

sys.path.insert(0, "experiments/improvements/ml")
import numpy as np

import europe_learn as E
import learn as L
from leagues import targets


def hidden(D):
    """The same baseline without anything made from xG, and no xG in what is learnt."""
    z = {k: v for k, v in np.load(E.H / "leagues.npz").items()}; at = {k: i for i, k in enumerate(z["id"].tolist())}; rows = np.array([at[i] for i in D["id"].tolist()])
    n = z["names"].astype(str); keep = np.array([not (k.startswith(("xg", "over")) or "xg" in k) for k in n]); X = z["X"][:, keep].astype(float)
    z = z | {"xg": np.full_like(z["xg"], np.nan)}; dy, ty, w = targets(z); d, t = np.full(len(rows), np.nan), np.full(len(rows), np.nan)
    for T in range(2021, 2027):
        for half in (False, True):
            te = np.nonzero((D["season"] == T) & (D["spring"] == half))[0]
            if not len(te):
                continue
            first = D["day"][te].min(); tr = np.nonzero((z["day"] < first) & (z["season"] >= 2015))[0]; ww = w[tr] * .5 ** ((first - z["day"][tr]) / 365 / 6)
            m, sd = np.nanmean(X[tr], 0), np.nanstd(X[tr], 0) + 1e-9; A, B = (np.column_stack([np.clip(np.nan_to_num((M - m) / sd), -5, 5), np.full(len(M), 30.0)]) for M in (X[tr], X[rows[te]]))
            G = np.linalg.inv((A * ww[:, None]).T @ A + np.eye(A.shape[1]) * 300); d[te], t[te] = B @ (G @ ((A * ww[:, None]).T @ dy[tr])), B @ (G @ ((A * ww[:, None]).T @ ty[tr]))
    d = 1.05 * d
    return D | dict(xg=np.full_like(D["xg"], np.nan), base_diff=d, base_total=t, base=L.grid(((t + d) / 2).clip(.08), ((t - d) / 2).clip(.08)), base_slope=E.slope(d, t)), keep.sum()


def on_top(D, cols, h2=.03, slack=True):
    """cols on top of the baseline, whose own slack (level and slope) is fitted beside them, so that a gain is not only a better slope."""
    out = np.full(len(D["y"]), np.nan)
    for T in range(2022, 2027):
        for half in (False, True):
            te = np.nonzero((D["season"] == T) & (D["spring"] == half))[0]
            if not len(te):
                continue
            tr = np.nonzero((D["day"] < D["day"][te].min()) & D["has"])[0]; r, w = L.looks(D, tr, "base"); w = w / w.mean() / r.var()
            A, B = E.standard(D["X"][:, cols], tr, te, D["group"]) if len(cols) else (np.zeros((len(tr), 0)), np.zeros((len(te), 0)))
            q = A.shape[1]; hold = np.full(q, q / h2 if q else 1.0)
            if slack:
                A, B = (np.column_stack([M, np.ones(len(M)), D["base_diff"][k]]) for M, k in ((A, tr), (B, te))); hold = np.concatenate([hold, [100.0, 100.0]])
            out[te] = B @ np.linalg.solve((A * w[:, None]).T @ A + np.diag(hold), (A * w[:, None]).T @ r)
    return out


def main():
    D = E.baseline(); H, kept = hidden(D); y, n = D["y"], D["names"]; k = D["season"] >= 2022
    r = lambda *names: np.array([i for i, a in enumerate(n) if any(a.startswith(f"{x}|rating") for x in names)], int); shots, _ = E.shot_columns(n)
    print(f"baseline {L.ll(D['base'][k], y[k]).mean():.4f}; without xG ({kept} features) {L.ll(H['base'][k], y[k]).mean():.4f}; n {k.sum()}")
    for lab, Z in (("xG in the baseline", D), ("xG hidden", H)):
        ref = L.moved(Z["base"], Z["base_diff"], Z["base_total"], np.nan_to_num(on_top(Z, np.zeros(0, int))))
        for name, c in (("the slope alone", None), ("50 shot features", shots), ("3 shot ratings", r("shots")), ("3 on-target ratings", r("on_target")), ("3 xG ratings", r("xg")), ("3 box-touch ratings", r("box_touches")),
                        ("shots, on target, box touches", r("shots", "on_target", "box_touches")), ("those and xG", r("shots", "on_target", "box_touches", "xg"))):
            q = ref if c is None else L.moved(Z["base"], Z["base_diff"], Z["base_total"], np.nan_to_num(on_top(Z, c))); b = Z["base"] if c is None else ref
            v = (L.ll(q, y) - L.ll(b, y))[k]; lo, hi = E.boot(v, D["day"][k]); by = [v[D["group"][k] == g].mean() for g in np.unique(D["group"][k])]
            print(f"  {lab:19s} + {name:30s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | better in {sum(x < 0 for x in by)} of 27 | " + " ".join(f"{v[D['season'][k] == T].mean():+.4f}" for T in range(2022, 2027)))
    # Norway: the correction learnt there, by division and by whether the division had xG
    from final import ridge
    N = L.load(); s, yn, o = N["season"], N["y"], N["obos"]; z = np.load(E.H / "shipped_base.npz"); N |= {a: z[a] for a in z.files}
    tilt = np.isin(N["kind"], ("tilt", "both")) & (N["family"] == "shots"); c = np.nonzero(tilt)[0]; add = np.zeros(len(yn))
    for T in range(2018, 2027):
        te, a = ridge(N, c, "shipped", 2016, T); add[te] = a
    v = L.ll(L.moved(np.nan_to_num(N["shipped"], nan=1 / 3), np.nan_to_num(N["shipped_diff"]), np.nan_to_num(N["shipped_total"], nan=3), add), yn) - L.ll(np.nan_to_num(N["shipped"], nan=1 / 3), yn)
    for lab, g in (("Eliteserien 2018-2020, no xG history", ~o & (s >= 2018) & (s <= 2020)), ("Eliteserien 2021-2026, xG", ~o & (s >= 2021)), ("OBOS-ligaen 2018-2023, no xG history", o & (s >= 2018) & (s <= 2023)), ("OBOS-ligaen 2024-2026, xG", o & (s >= 2024))):
        print(f"Norway, v9.1 + 50 shot features: {lab:38s} n {g.sum():4d} {v[g].mean():+.4f} (t {L.tval(v[g]):+.1f})  " + " ".join(f"{T}: {v[g & (s == T)].mean():+.4f}" for T in np.unique(s[g])))


if __name__ == "__main__":
    main()
