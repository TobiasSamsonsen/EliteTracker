"""The last question of features.md: which families explain where the bookmaker and the leak-free model part? Nothing here goes back into a model.
The target is how far the baseline's goal difference must move to give the bookmaker's home-away gap. Needs close.py's odds_fair.npz. ML environment."""
import sys
sys.argv = ["bookmaker", "results", "side"]
sys.path.insert(0, "experiments/improvements/ml")
import numpy as np
import families as f

o = np.load(f.H + "odds_fair.npz"); ids = f.b["id"].tolist(); full = {k: getattr(f, k) for k in ("X", "season", "obos", "groups", "q", "d", "slope", "total", "goals", "y")}
for title, key, league, first in (("the close, Eliteserien 2021-2026", "close", False, 2021), ("Norsk Tipping, OBOS-ligaen 2023-2026", "nt", True, 2023)):
    P = dict(zip(o[key + "_id"].tolist(), o[key + "_p"])); p = np.array([P.get(i, [np.nan] * 3) for i in ids])
    k = ~np.isnan(p[:, 0]) & (full["obos"] == league) & (full["season"] >= first)
    for n, v in full.items(): setattr(f, n, v[k])
    f.HALF = (first + 2026) // 2; f.since = first
    gap = (p[k, 0] - p[k, 2] - (f.q[:, 0] - f.q[:, 2])) / f.slope
    print(f"\n#### {title}: n {k.sum()}, the bookmaker moves the goal difference by sd {gap.std():.2f}")
    f.report(np.clip(gap, -2, 2), "side", ["tilt", "both"], "what the bookmaker knows")
