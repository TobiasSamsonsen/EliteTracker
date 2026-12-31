"""Development seasons only: how few shot features do the work, on the anchor and straight on the baselines. One process, seconds."""
import sys; sys.path.insert(0, "experiments/improvements/ml")
import numpy as np, blocks as B, learn as L

D = B.load(); s, y, o = D["season"], D["y"], D["obos"]; n = D["names"].astype(str); fam = D["family"]
tilt = np.isin(D["kind"], ("tilt", "both")); dev = np.isin(s, list(L.DEV))
def walk(cols, arm="anchor", h2=.03, first=2016, years=L.DEV):
    out = np.full(len(y), np.nan)
    for T in years:
        tr, te = np.nonzero((s < T) & (s >= first) & ~np.isnan(D[arm + "_diff"]))[0], np.nonzero(s == T)[0]
        r, w = L.looks(D, tr, arm); X, Z = L.table(D, tr, te, cols); w = w / w.mean(); q = X.shape[1]
        G = (X * w[:, None]).T @ X / r.var() + np.eye(q) * q / h2 * 1.0
        out[te] = Z @ np.linalg.solve(G, (X * w[:, None]).T @ r / r.var())
    return out
def say(name, add, arm="anchor", ref="full"):
    q = L.moved(D[arm], D[arm + "_diff"], D[arm + "_total"], np.nan_to_num(add)); v = (L.ll(q, y) - L.ll(D[ref], y))[dev]; g = o[dev]
    print(f"{name:52s} against {ref} {v.mean():+.4f} (t {L.tval(v):+.1f}) ES {v[~g].mean():+.4f} OB {v[g].mean():+.4f} | " + " ".join(f"{v[s[dev] == T].mean():+.4f}" for T in L.DEV))
if __name__ == "__main__":
    pick = lambda f: np.nonzero(tilt & np.array([bool(f(k)) for k in n]))[0]; shots = np.nonzero(tilt & (fam == "shots"))[0]
    say("anchor", np.zeros(len(y))); say("anchor + 50 shot features", walk(shots))
    for k in ("shots", "on_target", "accuracy", "conversion", "shot_share"): say(f"anchor + {k} only", walk(pick(lambda c: c.startswith(k + "|") and "venue" not in c and c.endswith("|d"))))
    say("anchor + shots and on target", walk(pick(lambda c: c.split("|")[0] in ("shots", "on_target") and "venue" not in c and c.endswith("|d"))))
    say("anchor + three shot ratings (ridge)", walk(pick(lambda c: c.startswith("ridge_shots"))))
    say("anchor + shot_share h8, h20", walk(pick(lambda c: c.startswith("shot_share|for|h") and c.endswith("|d"))))
    # without the other leagues: straight on the leak-free baselines
    D["average_total"] = D["average_total"]
    for arm in ("full", "average"):
        say(f"{arm} + 50 shot features", walk(shots, arm, first=2017 if arm == "full" else 2018), arm); say(f"{arm} + three shot ratings", walk(pick(lambda c: c.startswith("ridge_shots")), arm, first=2017 if arm == "full" else 2018), arm)
    a = .5 * D["average_diff"] + .5 * D["pooled"]
    q = L.moved(D["average"], D["average_diff"], D["average_total"], a - D["average_diff"]); v = (L.ll(q, y) - L.ll(D["full"], y))[dev]; print("anchor made with `average`:", v.mean().round(4), "t", L.tval(v).round(1))
