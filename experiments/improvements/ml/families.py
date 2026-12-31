"""Question 1 of features.md: which kinds of signal explain what the leak-free baseline missed? Runs in the ML environment.
args: results (goals and result only, no xG in what is explained), since=2023 (those seasons only)."""
import sys
import warnings

warnings.filterwarnings("ignore")

import numpy as np

H = "experiments/improvements/out/ml/"
z, b = np.load(H + "features.npz"), np.load(H + "base.npz")
at = {k: i for i, k in enumerate(z["id"])}
rows = np.array([at[i] for i in b["id"]])
X, names, fam, kind = z["X"][rows].astype(float), z["names"], z["family"], z["kind"]
since = next((int(a[6:]) for a in sys.argv if a.startswith("since=")), 2017)
season, obos, goals, xg, y = z["season"][rows], z["obos"][rows], z["goals"][rows].astype(float), z["xg"][rows], b["y"]
q, total, d, slope = b["full"], b["full_total"], b["full_diff"], b["full_slope"]
if since > 2017:
    k = season >= since
    X, season, obos, goals, xg, y, q, total, d, slope = (v[k] for v in (X, season, obos, goals, xg, y, q, total, d, slope))
HALF = 2021 if since == 2017 else (since + 2026) // 2
if "results" in sys.argv:
    xg = np.full_like(xg, np.nan)
rng = np.random.default_rng(1)


def combine(parts):
    """One number a match from several noisy looks at the same miss, weighted by the inverse of their noise (missing looks left out)."""
    P = np.column_stack(parts)
    out = np.zeros(len(P))
    for has in np.unique(~np.isnan(P), axis=0):
        k = (~np.isnan(P) == has).all(1)
        if not has.any():
            continue
        S = np.cov(P[(~np.isnan(P[:, has])).all(1)][:, has].T).reshape(has.sum(), has.sum())
        w = np.linalg.solve(S, np.ones(has.sum()))
        out[k] = P[k][:, has] @ w                    # not normalised: a match seen better counts for more
    return out


looks = [((y == 0) * 1.0 - (y == 2) - (q[:, 0] - q[:, 2])) / slope, goals[:, 0] - goals[:, 1] - d]
has_xg = "results" not in sys.argv
side = combine(looks + [xg[:, 0] - xg[:, 1] - d] * has_xg)
level = combine([goals.sum(1) - total] + [xg.sum(1) - total] * has_xg)
draw = (y == 1) - q[:, 1]
groups = season * 10 + obos


def clean(M, base):
    """Standardised in its division, empty as the mean, and what the baseline itself says taken out."""
    M = M.copy()
    for g in (False, True):
        k = obos == g
        with np.errstate(all="ignore"):
            m, s = np.nanmean(M[k], 0), np.nanstd(M[k], 0)
        M[k] = np.where(s > 1e-9, (M[k] - m) / np.where(s > 1e-9, s, 1), 0)
    M = np.clip(np.nan_to_num(M), -4, 4)
    return M - base @ np.linalg.lstsq(base, M, rcond=None)[0]


SHUFFLES = next((int(a[9:]) for a in sys.argv if a.startswith("shuffles=")), 1000)


def nuisance(kindof):
    c = [np.ones(len(d)), obos * 1.0]
    c += [d, d * obos] if kindof == "side" else [total, q[:, 1], np.abs(d)]
    return np.column_stack(c)


def test(target, kindof, use, seasons=slice(None), shuffles=SHUFFLES):
    B = nuisance(kindof)
    r = target - B @ np.linalg.lstsq(B, target, rcond=None)[0]
    M = clean(X[:, use], B)
    live = M.std(0) > 1e-6
    M = M[:, live]
    n = np.sqrt((M ** 2).sum(0))
    R = np.empty((len(r), shuffles + 1)); R[:, 0] = r
    for g in np.unique(groups):
        k = np.nonzero(groups == g)[0]
        R[k, 1:] = rng.permuted(np.repeat(r[k][:, None], shuffles, 1), axis=0)
    t = (M.T @ R) / n[:, None] / r.std()
    halves = [(M[h].T @ r[h]) / np.sqrt((M[h] ** 2).sum(0) + 1e-9) / r[h].std() for h in (season <= HALF, season > HALF)]
    return np.nonzero(use)[0][live], t, halves


def report(target, kindof, wanted, title):
    use = np.isin(kind, wanted)
    idx, t, (h1, h2) = test(target, kindof, use)
    print(f"\n== {title}: {len(idx)} features, {since}-2026, n {len(target)}{'' if has_xg else ', results only'}")
    s = (t ** 2).mean(0)
    print(f"all together: mean t² {s[0]:.2f}, shuffled {s[1:].mean():.2f}, p {(1 + (s[1:] >= s[0]).sum()) / t.shape[1]:.3f}; largest |t| {abs(t[:, 0]).max():.2f}, shuffled 95 % {np.quantile(abs(t[:, 1:]).max(0), .95):.2f}; "
          f"|t| > 2: {(abs(t[:, 0]) > 2).mean():.1%}, shuffled {(abs(t[:, 1:]) > 2).mean():.1%}")
    out = []
    for f in np.unique(fam[idx]):
        k = fam[idx] == f
        s = (t[k] ** 2).mean(0)
        p = (1 + (s[1:] >= s[0]).sum()) / t.shape[1]
        best = np.nonzero(k)[0][np.argmax(abs(t[k, 0]))]
        pmax = (1 + (abs(t[k][:, 1:]).max(0) >= abs(t[best, 0])).sum()) / t.shape[1]
        rep = np.corrcoef(h1[k], h2[k])[0, 1] if k.sum() > 4 else np.nan
        out.append((p, f, k.sum(), s[0], s[1:].mean(), names[idx[best]], t[best, 0], h1[best], h2[best], pmax, rep))
    print(f"{'family':36s}{'n':>5s}{'t²':>6s}{'null':>6s}{'p':>7s}{'p max':>7s}{'Holm':>7s}{'halves r':>9s}  strongest (t; first half, second half)")
    holm = 0.0
    for i, (p, f, n, s, s0, best, tb, a, c, pm, rep) in enumerate(sorted(out, key=lambda r: r[:2])):
        holm = max(holm, min(1.0, p * (len(out) - i)))
        print(f"{f:36s}{n:5d}{s:6.2f}{s0:6.2f}{p:7.4f}{pm:7.3f}{holm:7.3f}{rep:9.2f}  {best} ({tb:+.1f}; {a:+.1f}, {c:+.1f})")
    return idx, t[:, 0]


if __name__ == "__main__":
    B = nuisance("side"); r = side
    c = np.linalg.lstsq(B, r, rcond=None)[0]; e = r - B @ c; se = np.sqrt(np.diag(np.linalg.inv(B.T @ B)) * e.var())
    print("the baseline's own slack (constant, OBOS, its goal difference, that in OBOS): t", (c / se).round(1))
    report(side, "side", ["tilt", "both"], "home against away")
    if "side" in sys.argv:
        sys.exit()
    report(draw, "level", ["level", "both"], "draws")
    report(level, "level", ["level", "both"], "goals in the match")
