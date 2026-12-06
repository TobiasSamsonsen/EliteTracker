"""A gain on xG (December 2026, on elo-v19.1): is xG below the goals scored,
and does scaling every xG the model reads (the Elo update, the goals model's
observation, finishing; xG on target untouched) by g help?

    .venv/Scripts/python experiments/improvements/xg_gain.py
"""
import sys
sys.path.insert(0, "experiments/improvements")
from collections import defaultdict
import numpy as np
import harness as h  # noqa: E402
import rules as r  # noqa: E402
from elitetracker.model.elo import model_xg

# --- descriptive: goals / xG per division and season
acc = defaultdict(lambda: [0.0, 0.0, 0.0, 0])  # goals, raw xG, model xG, n
for s in h.SLICES:
    for m in s.matches:
        sh = h.SHOTS.get(m.match_id)
        if not m.played or not sh:
            continue
        mx = model_xg(sh)
        for key in ((s.league, s.season), (s.league, "all"), ("both", "all")):
            a = acc[key]
            a[0] += m.home_goals + m.away_goals; a[1] += sh[0] + sh[1]; a[2] += mx[0] + mx[1]; a[3] += 1
for key in sorted(acc, key=str):
    g, x, mx, n = acc[key]
    print(f"{key[0]:12} {key[1]!s:5} n={n:4}  goals/m {g/n:.2f}  xG/m {x/n:.2f}  goals/xG {g/x:.3f}  goals/modelxG {g/mx:.3f}")

LEAGUE = {m.match_id: s.league for s in h.SLICES for m in s.matches}


def table(g_es: float, g_ob: float) -> dict:
    out = {}
    for mid, s in h.SHOTS.items():
        g = g_es if LEAGUE.get(mid) == "eliteserien" else g_ob
        v = list(s)
        for i in (0, 1, 4, 5):
            if i < len(v):
                v[i] = v[i] * g
        out[mid] = tuple(v)
    return out


def run(t: dict, elo=True, ad=True) -> np.ndarray:
    e = h.elo_run(h.EloRun(shots=t)) if elo else r.BASE_ELO
    a = h.ad_run(shots=t).probs if ad else r.BASE_AD.probs
    return h.blend(e, a)


assert abs(run(table(1.0, 1.0)) - r.BASE).max() == 0.0, "identity"
keep = r.W["xg"]
fam = {1.0: r.BASE}
for g in (0.95, 1.03, 1.06, 1.10, 1.15):
    fam[g] = run(table(g, g))
    for w in ("xg", "es16", "ob16", "all16"):
        print(h.line(f"xG x{g} both [{w}]", fam[g], r.BASE, r.W[w]), flush=True)
for name, t, kw in (("ES only x1.06", table(1.06, 1.0), {}), ("Elo only x1.10", table(1.10, 1.10), {"ad": False}),
                    ("goals model only x1.10", table(1.10, 1.10), {"elo": False})):
    v = run(t, **kw)
    print(h.line(f"{name} [xg]", v, r.BASE, keep), flush=True)
for first in (2021, 2022):
    chosen, picks = h.oos(fam, 1.0, first=first)
    print(f"walk-forward from {first}, picks: " + " ".join(f"{k}:{v}" for k, v in picks.items()))
    print(h.line(f"  OOS [xg {first}+]", chosen, r.BASE, keep & (h.SEASON >= first)))
    print(h.line(f"  OOS [all {first}+]", chosen, r.BASE, r.W["all16"] & (h.SEASON >= first)))
