"""Part C's choice beside the 35 % trees chosen earlier for qualifying, and against Norsk Tipping last (europe.md). Reads `europe/final.pred`, which `europe_learn.py europe final` wrote. ML environment.

    europe_against.py check     # the published numbers of the 35 % trees, without the choice
    europe_against.py           # everything
"""
import json
import sys

sys.path.insert(0, "experiments/improvements/ml")
import numpy as np

import europe_learn as E
import learn as L

D = E.cups(); y, s, base, qual = D["y"], D["season"], D["base"], ~D["proper"]
at = {k: i for i, k in enumerate(np.load(E.OLD / "eu_dev.npz")["id"].tolist())}; r = np.array([at[i] for i in D["id"].tolist()])


def mix(p, q, part=.35):
    q = q / q.sum(1, keepdims=True); z = np.clip(p, 1e-6, 1) ** (1 - part) * q ** part
    return z / z.sum(1, keepdims=True)


def trees():
    """XGBoost and extra trees averaged, 35 % of that with the current odds, both on the log scale (`fixed.py`)."""
    both = [np.load(E.OLD / f"pred_eu_{n}_final.npz")["q"][r] for n in ("xgb3", "trees")]
    return mix(base, np.sqrt(both[0] * both[1]))


def line(label, q, ref, k):
    k = k & ~np.isnan(q[:, 0]) & ~np.isnan(ref[:, 0]); v = L.ll(q, y)[k] - L.ll(ref, y)[k]; lo, hi = E.boot(v, D["day"][k])
    print(f"{label:62s} n {k.sum():4d} {v.mean():+.4f} [{lo:+.4f}, {hi:+.4f}] (t {L.tval(v):+.1f})", flush=True)


def leaned(q):
    """The same trees leaning the choice instead of the current odds."""
    both = [np.load(E.OLD / f"pred_eu_{n}_final.npz")["q"][r] for n in ("xgb3", "trees")]
    return mix(q, np.sqrt(both[0] * both[1]))


t, late = trees(), np.isin(s, (2025, 2026)); priced = D["priced"].astype(bool) & ~np.isnan(D["book"][:, 0])
line("35 % trees against the current odds, qualifying", t, base, late & qual)
line("35 % trees against Norsk Tipping, qualifying", t, D["book"], late & qual & priced)
if "check" not in sys.argv:
    q = np.full_like(base, np.nan); got = json.loads((E.H / "europe/final.pred").read_bytes()); index = {i: j for j, i in enumerate(D["id"].tolist())}
    key = str(("lightgbm", "everything", 60.0))
    for i, v in got[key].items():
        q[index[i]] = v
    line("the choice against the current odds, qualifying", q, base, late & qual)
    line("the choice against the 35 % trees, qualifying", q, t, late & qual)
    line("the trees on top of the choice, against the trees, qualifying", leaned(q), t, late & qual)
    for lab, g in (("proper", ~qual), ("qualifying", qual)):
        line(f"current odds against Norsk Tipping, {lab}", base, D["book"], late & g & priced)
        line(f"the choice against Norsk Tipping, {lab}", q, D["book"], late & g & priced)
