"""Rivalry as a signal for results (2026-12-04): do the 0-1 rivalry ratings
(rivalries.py, set for the referee cards' derby term) say anything about
goals or outcomes beyond the model?

Goals: the published scoreline grid (elo-v19.1, scoreline_rates) scaled per
outcome to the odds; a variant scales both scoreline rates by exp(g * r).
Odds: three one-knob families on the published blend, each scaled by r:
a home damper (home x e^(-c r), away x e^(c r)), a draw lift (draw x e^(d r)),
and tempering toward even (p^(1 - k r)). Scored on every match where the
pair has a rating; walk-forward picks from prior seasons only.
Caveat: the ratings were set by judgment in December 2026 (some, such as
"recent title rivals", with hindsight about the clubs, not about these
matches' results).

    .venv/Scripts/python experiments/improvements/rivalry_signal.py
"""

from __future__ import annotations

import math
import sys
from datetime import date

import numpy as np

sys.path.insert(0, "experiments/improvements")
from harness import (  # noqa: E402
    AG, DATE, HG, LEAGUE, PLAYED, SEASON, SHOTS, WINDOWS, Y, ad_run, blend, elo_run, line, losses, tstat,
)
from rivalries import R  # noqa: E402
from elitetracker.model.attack_defence import ADConfig, GOAL_CAP, scoreline_rates  # noqa: E402
from elitetracker.model.career import team_ids  # noqa: E402
from elitetracker.model.elo import model_xg  # noqa: E402

CFG = ADConfig()
BASE_ELO = elo_run()
BASE_AD = ad_run()
BASE_MIX = blend(BASE_ELO, BASE_AD.probs)
N, CAP, RHO = len(PLAYED), GOAL_CAP, CFG.rho
I = np.arange(CAP + 1)
FACT = np.array([math.factorial(k) for k in I], float)
DAYS = np.array([date.fromisoformat(d).toordinal() for d in DATE])
RIV = np.array([R.get(frozenset(team_ids(m)), 0.0) for m, _, _ in PLAYED])
A16 = WINDOWS["all16"]
ANY = A16 & (RIV > 0)
G = (HG + AG).astype(float)
print(f"MODEL_VERSION-era harness; matches 2016+ {A16.sum()}, with a rivalry {ANY.sum()} "
      f"(Eliteserien {(ANY & (LEAGUE == 'eliteserien')).sum()}), rated >= 0.7: {(A16 & (RIV >= 0.7)).sum()}")

# The published goals model: scoreline rates, grid scaled to the odds.
SL = np.array([scoreline_rates(l, m, CFG) for l, m in zip(BASE_AD.lam, BASE_AD.mu)])
LAM, MU = SL[:, 0], SL[:, 1]


def grids(lam, mu):
    ph = np.exp(-lam)[:, None] * lam[:, None] ** I / FACT
    pa = np.exp(-mu)[:, None] * mu[:, None] ** I / FACT
    g = ph[:, :, None] * pa[:, None, :]
    t = np.ones_like(g)
    t[:, 0, 0] = 1 - lam * mu * RHO
    t[:, 0, 1] = 1 + lam * RHO
    t[:, 1, 0] = 1 + mu * RHO
    t[:, 1, 1] = 1 - RHO
    g = g * np.maximum(t, 0)
    return g / g.sum(axis=(1, 2), keepdims=True)


TRIL = np.tril(np.ones((CAP + 1, CAP + 1)), -1).astype(bool)
OUT = np.ones((CAP + 1, CAP + 1), int)
OUT[TRIL] = 0
OUT[TRIL.T] = 2
DIDX = np.add.outer(I, I)
HC, AC = np.minimum(HG, CAP), np.minimum(AG, CAP)
TOT = HC + AC
nll = lambda p: -np.log(np.clip(p, 1e-12, 1))


def goals_score(lam, mu, odds=BASE_MIX):
    g = grids(lam, mu)
    own = np.stack([g[:, TRIL].sum(1), np.trace(g, axis1=1, axis2=2), g[:, TRIL.T].sum(1)], 1)
    gc = g * (odds / own)[:, OUT]
    tot = np.stack([gc[:, DIDX == k].sum(1) for k in range(2 * CAP + 1)], 1)
    over = tot[:, 3:].sum(1)
    return {"total": nll(tot[np.arange(N), TOT]), "ou": nll(np.where(TOT >= 3, over, 1 - over)),
            "exact": nll(gc[np.arange(N), HC, AC]), "et": (gc * DIDX).sum(axis=(1, 2))}


GB = goals_score(LAM, MU)

# ------------------------------------------------------------ diagnostics ----
XG = np.full(N, np.nan)
for i, (m, _, _) in enumerate(PLAYED):
    s = SHOTS.get(m.match_id)
    if s and len(s) >= 2:
        XG[i] = sum(model_xg(s))
onehot = np.eye(3)[Y]
fav_home = BASE_MIX[:, 0] >= BASE_MIX[:, 2]
fav_pts = np.where(fav_home, 3 * (Y == 0) + (Y == 1), 3 * (Y == 2) + (Y == 1))
fav_exp = np.where(fav_home, 3 * BASE_MIX[:, 0], 3 * BASE_MIX[:, 2]) + BASE_MIX[:, 1]
print("\nby rivalry band (2016+): observed - predicted, +- 2 SE")
for name, sel in (("none", A16 & (RIV == 0)), ("0.3-0.5", A16 & (RIV > 0) & (RIV <= 0.5)),
                  ("0.6-0.75", A16 & (RIV >= 0.6) & (RIV <= 0.75)), ("0.8-1.0", A16 & (RIV >= 0.8)),
                  ("any", ANY)):
    n = sel.sum()
    r = G[sel] - GB["et"][sel]
    cells = [f"{name:<9} n {n:<5} goals {G[sel].mean():.2f} vs {GB['et'][sel].mean():.2f} ({r.mean():+.2f} +- {2 * r.std() / math.sqrt(n):.2f})"]
    for k, lab in enumerate(("home", "draw", "away")):
        d = onehot[sel, k] - BASE_MIX[sel, k]
        cells.append(f"{lab} {onehot[sel, k].mean():.3f} vs {BASE_MIX[sel, k].mean():.3f} ({d.mean():+.3f} +- {2 * d.std() / math.sqrt(n):.3f})")
    d = fav_pts[sel] - fav_exp[sel]
    cells.append(f"fav pts {d.mean():+.3f} +- {2 * d.std() / math.sqrt(n):.3f}")
    xs = sel & ~np.isnan(XG)
    if xs.sum() > 30:
        dx = XG[xs] - GB["et"][xs]
        cells.append(f"xG-E {dx.mean():+.2f} +- {2 * dx.std() / math.sqrt(xs.sum()):.2f} (n {xs.sum()})")
    print("  " + "  ".join(cells))


def slope(y, x, sel):
    """OLS slope of y on x over sel, with its t."""
    xx, yy = x[sel] - x[sel].mean(), y[sel] - y[sel].mean()
    b = (xx * yy).sum() / (xx * xx).sum()
    res = yy - b * xx
    se = math.sqrt((res ** 2).sum() / (sel.sum() - 2) / (xx * xx).sum())
    return b, b / se


print("\nslopes on rivalry 0-1 over all 2016+ matches (per unit of rivalry):")
for name, y in (("goals - expected", G - GB["et"]), ("home win - p", onehot[:, 0] - BASE_MIX[:, 0]),
                ("draw - p", onehot[:, 1] - BASE_MIX[:, 1]), ("fav points - expected", fav_pts - fav_exp)):
    b, t = slope(y, RIV, A16)
    print(f"  {name:<24} {b:+.3f} (t {t:+.2f})")


# ------------------------------------------------------------ variants ----
def report_family(name, fam, metric_fn, keep_windows):
    """fam: {knob: per-match loss dict}; prints in-sample and a walk-forward pick on the rivalry matches."""
    pass


def oos_pick(fam: dict, loss_key: str, first=2019):
    """Walk-forward on the rivalry matches only: each season the knob with the lowest mean loss on prior seasons."""
    chosen = {k: fam[0][k].copy() for k in fam[0]}
    picks = {}
    for season in sorted(set(SEASON.tolist())):
        if season < first:
            continue
        w = ANY & (SEASON < season)
        best = min(fam, key=lambda k: (fam[k][loss_key][w].mean(), k != 0))
        picks[season] = best
        for key in chosen:
            chosen[key][SEASON == season] = fam[best][key][SEASON == season]
    return chosen, picks


def dline(name, var, base, keep, keys):
    order = np.argsort(DAYS[keep], kind="stable")
    h = len(order) // 2
    parts = []
    for k in keys:
        d = (var[k] - base[k])[keep]
        parts.append(f"{k} {d.mean():+.5f} (t {tstat(d):+.2f}; {tstat(d[order[:h]]):+.2f}/{tstat(d[order[h:]]):+.2f})")
    return f"{name:<30} n {keep.sum():<4} " + "  ".join(parts)


print("\n== goals: both scoreline rates x exp(g * r) ==")
fam = {0: GB}
for g in (-0.2, -0.1, -0.05, 0.05, 0.1, 0.2):
    f = np.exp(g * RIV)
    fam[g] = goals_score(LAM * f, MU * f)
    print(dline(f"g={g}", fam[g], GB, ANY, ("total", "ou", "exact")))
chosen, picks = oos_pick(fam, "total")
print("walk-forward picks " + " ".join(f"{s}:{p}" for s, p in picks.items()))
print(dline("goals walk-forward 2019+", chosen, GB, ANY & (SEASON >= 2019), ("total", "ou", "exact")))


def oddsfam(kind, x):
    p = BASE_MIX.copy()
    r = RIV[:, None]
    if kind == "home":
        p = p * np.exp(np.array([-x, 0.0, x])[None, :] * r)
    elif kind == "draw":
        p = p * np.exp(np.array([0.0, x, 0.0])[None, :] * r)
    else:
        p = p ** (1 - x * r)
    return p / p.sum(1, keepdims=True)


BL = losses(BASE_MIX)
for kind, xs_ in (("home", (-0.2, -0.1, 0.1, 0.2, 0.3)), ("draw", (-0.2, -0.1, 0.1, 0.2, 0.3)),
                  ("temper", (-0.2, -0.1, 0.1, 0.2, 0.3))):
    print(f"\n== odds: {kind} ==")
    fam = {0: BL}
    for x in xs_:
        p = oddsfam(kind, x)
        fam[x] = losses(p)
        print(dline(f"{kind} {x}", fam[x], BL, ANY, ("ll", "brier", "rps")))
    chosen, picks = oos_pick(fam, "ll")
    print("walk-forward picks " + " ".join(f"{s}:{p}" for s, p in picks.items()))
    print(dline(f"{kind} walk-forward 2019+", chosen, BL, ANY & (SEASON >= 2019), ("ll", "brier", "rps")))
