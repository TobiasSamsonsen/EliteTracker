"""The leak-free baseline in a form the learners can lean on -> out/ml/base.npz: odds, expected goals and implied goal difference per
match, each season at constants fitted on the seasons before it (`market_oos.py fit`). arm `full`, and `average` of the eight fits."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
import market_oos as mo  # noqa: E402


def rates(engine, p):
    """`Engine.odds`' goal rates, line-ups and stakes in."""
    shift = np.zeros(len(engine.ids))
    if p["stakes"]:
        shift = shift + p["stakes"] * engine.stakes_gap(p["stau"], p["sboost"])
    if p["lu_reg"] or p["lu_gap"]:
        regulars, gap = engine.lineup_gap(p["lu_xi"], p["lu_load"], p["lu_prior"])
        shift = shift + p["lu_reg"] * regulars + p["lu_gap"] * gap
    h, a = engine.goals(p)
    return np.exp(p["base"] + p["ahome"] + p["spread"] * h + p["goal_ratio"] * shift), np.exp(p["base"] + p["spread"] * a - p["goal_ratio"] * shift)


def implied(q, total):
    """The goal difference two Poisson sides with this total need for the odds' home-minus-away, and what a goal more is worth in it."""
    lo, hi = -total + .02, total - .02
    f = lambda d: (lambda g: g[:, 0] - g[:, 2])(mo.grid_odds((total + d) / 2, (total - d) / 2, 0.0))
    want = q[:, 0] - q[:, 2]
    for _ in range(40):
        mid = (lo + hi) / 2
        up = f(mid) < want
        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
    d = (lo + hi) / 2
    e = np.minimum(.05, total / 2 - np.abs(d) / 2 - 1e-3).clip(1e-3)
    return d, (f(d + e) - f(d - e)) / (2 * e)


def one(season):
    mo.no_odds()
    engine = mo.Engine(mo.load_world().through(season))
    here = np.nonzero((engine.season == season) & (engine.y >= 0))[0]
    out = {"id": np.array(engine.ids)[here], "y": engine.y[here], "season": engine.season[here]}
    for arm, files in (("full", None), ("average", sorted(f for s in mo.STYLES for f in mo.OUT.glob(f"fit_{s}_{season}_*.json")))):
        fits = [mo.constants("full", season)["constants"]] if files is None else [json.loads(f.read_text())["constants"] for f in files]
        logs, lam, mu = 0.0, 0.0, 0.0
        for p in fits:
            logs = logs + np.log(engine.odds(p)[here]) / len(fits)
            a, b = rates(engine, p)
            lam, mu = lam + a[here] / len(fits), mu + b[here] / len(fits)
        q = np.exp(logs); q /= q.sum(1, keepdims=True)
        d, slope = implied(q, lam + mu)
        out |= {arm: q, arm + "_total": lam + mu, arm + "_diff": d, arm + "_slope": slope}
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(10) as pool:
        parts = list(pool.map(one, range(2017, 2027)))
    z = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    np.savez_compressed("experiments/improvements/out/ml/base.npz", **z)
    ll = lambda q: -np.log(q[np.arange(len(q)), z["y"]])
    print(len(z["id"]), {int(s): (round(ll(z["full"])[z["season"] == s].mean(), 4), round(ll(z["average"])[z["season"] == s].mean(), 4)) for s in np.unique(z["season"])})
