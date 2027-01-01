"""The unified rating told how regular each eleven is and who played in Europe four days before (gaps.md, "The rating told who played"). Research only.

    PYTHONPATH=src python experiments/improvements/ml/unified_lineups.py extra      # ML environment: the two numbers a match -> out/ml/gaps/extra.npz
    PYTHONPATH=src python experiments/improvements/ml/unified_lineups.py rate FOLDER   # the project's Python: the ratings again -> out/ml/gaps/rated.npz
    PYTHONPATH=src python experiments/improvements/ml/unified_lineups.py score      # ML environment
"""
import inspect
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
OUT = Path("experiments/improvements/out/ml")


def extra():
    import gaps as g
    import learn as L
    D = g.world("R"); C, A = D["C"], g.AT; used = (C[:, :, A["p_acute"]] + .25) / C[:, :, A["p_ratio"]] - .25
    X = np.stack([used[:, 0] - used[:, 1], C[:, 0, A["after_europe"]] - C[:, 1, A["after_europe"]]], 1); k = np.nonzero((D["season"] >= 2020) & (D["season"] <= 2022) & ~D["euro"] & ~np.isnan(X).any(1))[0]
    r, w = L.looks(D, k, "base"); d = D["base_diff"][k]; J = np.unique(D["season"][k] * 1000 + D["group"][k], return_inverse=True)[1]; J = np.eye(J.max() + 1)[J]; B = np.column_stack([X[k], J, J * d[:, None]]); s = np.sqrt(w)[:, None]
    b = np.linalg.lstsq(B * s, r * s[:, 0], rcond=None)[0][:2]; gap = np.nan_to_num(X) @ b / 1.35                       # goals -> the rating's own unit: 2.7 sinh(gap / 2) goals
    print("goals per start a week more, and after Europe:", b.round(3), "matches", len(k)); np.savez(OUT / "gaps/extra.npz", id=D["id"], extra=gap)


def rate():
    sys.argv = [sys.argv[0], sys.argv[2]]
    import export_unified as x
    st, lv = x.st, x.lv; src = inspect.getsource(st.home); a = "                g = x[h] - x[a] + edge\n"; assert src.count(a) == 1
    ns = dict(vars(st)); exec(src.replace("told=None)", "told=None, extra={})").replace(a, a[:-1] + ' + extra.get(m["id"], 0.0)\n'), ns)
    matches, coef, country = st.load(); ids, raw = lv.our_ids(matches); xg = lv.league_xg(matches, ids, raw); z = np.load(OUT / "gaps/extra.npz"); e = dict(zip(z["id"].tolist(), z["extra"].tolist())); out = {}
    for name, extra_ in (("plain", {}), ("told", e)):
        told = []; known = ns["home"](matches, xg=xg, told=told, extra=extra_); europe = st.run(matches, coef, country, known)
        out[name] = {m["id"]: v for m, v, _ in told} | dict(zip(europe["id"].tolist(), europe["m"].tolist()))
    keep = [i for i in z["id"].tolist() if i in out["plain"]]; np.savez(OUT / "gaps/rated.npz", id=np.array(keep), plain=[out["plain"][i] for i in keep], told=[out["told"][i] for i in keep], extra=[e[i] for i in keep]); print("rated", len(keep))


def score():
    import europe_learn as E
    import gaps as g
    import learn as L
    D, z = g.world("R"), np.load(OUT / "gaps/rated.npz"); at = {k: i for i, k in enumerate(D["id"].tolist())}; r = np.array([at[i] for i in z["id"].tolist()]); y, s, day, euro, spring = (D[k][r] for k in ("y", "season", "day", "euro", "spring")); gd = D["goals"][r, 0] - D["goals"][r, 1]; Q = {}
    for name, v in (("plain", z["plain"]), ("told in the forecast", z["plain"] + z["extra"]), ("told in the update", z["told"]), ("told in both", z["told"] + z["extra"])):
        q = np.full((len(r), 3), np.nan); form = np.column_stack([np.sinh(v / 2), np.sinh(v / 2) * euro, euro * 1.0, np.ones(len(v))])
        for T in range(2023, 2027):
            for half in (False, True):
                te = np.nonzero((s == T) & (spring == half))[0]
                if len(te):
                    tr = np.nonzero(day < day[te].min())[0]; b = np.linalg.lstsq(form[tr], gd[tr], rcond=None)[0]; d, t = form[te] @ b, D["base_total"][r][te]; q[te] = L.grid(((t + d) / 2).clip(.08), ((t - d) / 2).clip(.08))
        Q[name] = L.ll(np.nan_to_num(q, nan=1 / 3), y)
    for lab, k in (("leagues", ~euro & (s >= 2023)), ("UEFA", euro & (s >= 2023))):
        for a, b in (("told in the forecast", "plain"), ("told in the update", "plain"), ("told in both", "plain"), ("told in both", "told in the forecast")):
            v = (Q[a] - Q[b])[k]; lo, hi = E.boot(v, day[k], 4000); print(f"{lab:8s} n {k.sum()} {a:21s} against {b:21s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | " + " ".join(f"{T}: {v[s[k] == T].mean():+.4f}" for T in range(2023, 2027)))


if __name__ == "__main__":
    {"extra": extra, "rate": rate, "score": score}[sys.argv[1]]()
