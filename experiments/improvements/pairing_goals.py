"""Pairing goal tendency (2026-12-04): do two clubs' past meetings say how many
goals their next meeting will have, beyond what attack/defence already expects?

For each played match, the pair's earlier meetings give G (goals scored in them)
and E (the shipped grid's expected total, lam + mu, before each). The term
scales both rates by exp(d), d = log((G + s) / (E + s)): a Gamma-Poisson
posterior on the pair's goals-to-expectation ratio, s the prior strength in
goals. Variants: unordered pair or same home side, an age half-life on the
meetings, xG instead of goals as the signal, and the literal idea (the pair's
raw goals per meeting, not its residual). Prediction only: the ratings learn
as shipped, so the base run's lam/mu are every variant's lam/mu before the term
and each variant is a re-priced grid, not a replay.

Scored: the published 1X2 blend (LL/Brier/RPS), and the grid's own goal
forecasts: exact score, total goals, over/under 2.5 (log loss, paired).

    .venv/Scripts/python experiments/improvements/pairing_goals.py
"""

from __future__ import annotations

import math
import sys
from datetime import date

import numpy as np

sys.path.insert(0, "experiments/improvements")
from harness import (  # noqa: E402
    AG, DATE, HG, PLAYED, SEASON, SHOTS, WINDOWS, ad_run, blend, elo_run, identity, line, oos_report, tstat,
)
from elitetracker.model.attack_defence import ADConfig, GOAL_CAP, score_grid  # noqa: E402
from elitetracker.model.career import team_ids  # noqa: E402
from elitetracker.model.elo import model_xg  # noqa: E402

identity()
print("identity: harness = shipped model")
BASE_ELO = elo_run()
BASE_AD = ad_run()
BASE_MIX = blend(BASE_ELO, BASE_AD.probs)
RHO = ADConfig().rho
N = len(PLAYED)
CAP = GOAL_CAP
I = np.arange(CAP + 1)
FACT = np.array([math.factorial(k) for k in I], float)


def grids(lam: np.ndarray, mu: np.ndarray) -> np.ndarray:
    """score_grid for every match at once (n x 9 x 9)."""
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


LAM, MU = BASE_AD.lam, BASE_AD.mu
_check = np.array(score_grid(LAM[0], MU[0], RHO))
assert np.abs(grids(LAM[:1], MU[:1])[0] - _check).max() < 1e-12
HC, AC = np.minimum(HG, CAP), np.minimum(AG, CAP)
TOT = HC + AC
TRIL = np.tril(np.ones((CAP + 1, CAP + 1)), -1).astype(bool)
DIAG_IDX = np.add.outer(I, I)


def score(d: np.ndarray) -> dict:
    """Per-match losses with both rates scaled by exp(d)."""
    g = grids(LAM * np.exp(d), MU * np.exp(d))
    probs = np.stack([g[:, TRIL].sum(1), np.trace(g, axis1=1, axis2=2), g[:, TRIL.T].sum(1)], 1)
    exact = g[np.arange(N), HC, AC]
    tot = np.stack([g[:, DIAG_IDX == k].sum(1) for k in range(2 * CAP + 1)], 1)
    p_tot = tot[np.arange(N), TOT]
    over = tot[:, 3:].sum(1)
    p_ou = np.where(TOT >= 3, over, 1 - over)
    nll = lambda p: -np.log(np.clip(p, 1e-12, 1))
    return {"mix": blend(BASE_ELO, probs), "exact": nll(exact), "total": nll(p_tot), "ou": nll(p_ou)}


BASE = score(np.zeros(N))
assert np.abs(BASE["mix"] - BASE_MIX).max() < 1e-12

# ------------------------------------------------------------ meetings ----
E_TOT = LAM + MU
G_TOT = (HG + AG).astype(float)
XG_TOT = np.full(N, np.nan)
for i, (m, _, _) in enumerate(PLAYED):
    xg = SHOTS.get(m.match_id)
    if xg and len(xg) >= 2:
        XG_TOT[i] = sum(model_xg(xg))
DAYS = np.array([date.fromisoformat(d).toordinal() for d in DATE])
HOME = [team_ids(m)[0] for m, _, _ in PLAYED]
AWAY = [team_ids(m)[1] for m, _, _ in PLAYED]
PAIR_U: dict = {}
PAIR_O: dict = {}
for i in range(N):
    PAIR_U.setdefault(frozenset((HOME[i], AWAY[i])), []).append(i)
    PAIR_O.setdefault((HOME[i], AWAY[i]), []).append(i)
PRIOR_U = [[j for j in PAIR_U[frozenset((HOME[i], AWAY[i]))] if DAYS[j] < DAYS[i]] for i in range(N)]
PRIOR_O = [[j for j in PAIR_O[(HOME[i], AWAY[i])] if DAYS[j] < DAYS[i]] for i in range(N)]
# xG per goal of expectation, league-wide, from matches before each one (leak-free scale for the xG signal)
_order = np.argsort(DAYS, kind="stable")
XG_RATIO = np.ones(N)
_sx = _se = 0.0
for i in _order:
    XG_RATIO[i] = _sx / _se if _se > 50 else 1.0
    if not np.isnan(XG_TOT[i]):
        _sx += XG_TOT[i]
        _se += E_TOT[i]


def term(s: float, half_life: float | None = None, ordered: bool = False, signal: str = "goals",
         years: float | None = None) -> np.ndarray:
    prior = PRIOR_O if ordered else PRIOR_U
    d = np.zeros(N)
    for i in range(N):
        js = np.array(prior[i], int)
        if js.size == 0:
            continue
        age = (DAYS[i] - DAYS[js]) / 365.25
        if years is not None:
            js, age = js[age <= years], age[age <= years]
        w = np.ones(js.size) if half_life is None else 0.5 ** (age / half_life)
        if signal == "xg":
            ok = ~np.isnan(XG_TOT[js])
            js, w = js[ok], w[ok]
            obs, exp_ = (w * XG_TOT[js]).sum(), (w * E_TOT[js] * XG_RATIO[i]).sum()
        else:
            obs, exp_ = (w * G_TOT[js]).sum(), (w * E_TOT[js]).sum()
        if js.size:
            d[i] = math.log((obs + s) / (exp_ + s))
    return d


def raw_term(a: float, n0: float) -> np.ndarray:
    """The literal idea: pull the expected total toward the pair's own goals
    per meeting (not its residual), by a * n / (n + n0)."""
    d = np.zeros(N)
    for i in range(N):
        js = PRIOR_U[i]
        if not js:
            continue
        n = len(js)
        avg = G_TOT[js].mean()
        wt = a * n / (n + n0)
        d[i] = math.log(((1 - wt) * E_TOT[i] + wt * avg) / E_TOT[i])
    return d


# -------------------------------------------------------- diagnostics ----
A16 = WINDOWS["all16"]
resid = G_TOT - E_TOT
n_prior = np.array([len(p) for p in PRIOR_U])
print(f"\nmatches 2016+: {A16.sum()}; with >=1 earlier meeting {((n_prior >= 1) & A16).sum()}, "
      f">=4 {((n_prior >= 4) & A16).sum()}, >=8 {((n_prior >= 8) & A16).sum()}")
print(f"mean goals {G_TOT[A16].mean():.3f}, grid expected {E_TOT[A16].mean():.3f}")
pair_mean = np.array([resid[p].mean() if p else np.nan for p in PRIOR_U])
for k in (1, 4, 8):
    keep = A16 & (n_prior >= k)
    r = np.corrcoef(pair_mean[keep], resid[keep])[0, 1]
    print(f"corr(earlier meetings' mean residual, this residual) with >={k} meetings: {r:+.4f} "
          f"(n {keep.sum()}, 2 SE {2 / math.sqrt(keep.sum()):.4f})")
# Split by the pairing's residual tercile (>=4 meetings): does a high-scoring pairing stay high?
keep = A16 & (n_prior >= 4)
q = np.quantile(pair_mean[keep], [1 / 3, 2 / 3])
for lab, sel in (("low", pair_mean < q[0]), ("mid", (pair_mean >= q[0]) & (pair_mean < q[1])), ("high", pair_mean >= q[1])):
    s_ = keep & sel
    print(f"  tercile {lab:<4} earlier resid {pair_mean[s_].mean():+.3f}  this match resid {resid[s_].mean():+.3f} "
          f"+- {2 * resid[s_].std() / math.sqrt(s_.sum()):.3f} (n {s_.sum()})")


# ------------------------------------------------------------- sweep ----
GOAL_METRICS = ("total", "ou", "exact")


def goal_line(name: str, sc: dict, keep: np.ndarray) -> str:
    order = np.argsort(DAYS[keep], kind="stable")
    half = len(order) // 2
    parts = []
    for k in GOAL_METRICS:
        dd = (sc[k] - BASE[k])[keep]
        parts.append(f"{k} {dd.mean():+.5f} (t {tstat(dd):+5.2f}; {tstat(dd[order[:half]]):+.2f}/{tstat(dd[order[half:]]):+.2f})")
    return f"{name:<34} " + "  ".join(parts)


def oos_goal(name: str, fam: dict, metric: str, first: int = 2019) -> None:
    lls = {k: v[metric] for k, v in fam.items()}
    chosen = BASE[metric].copy()
    picks = {}
    for season in sorted(set(SEASON.tolist())):
        if season < first:
            continue
        window = (SEASON >= 2016) & (SEASON < season)
        best = min(lls, key=lambda k: (lls[k][window].mean(), k != 0))
        picks[season] = best
        chosen[SEASON == season] = lls[best][SEASON == season]
    keep = A16 & (SEASON >= first)
    dd = (chosen - BASE[metric])[keep]
    order = np.argsort(DAYS[keep], kind="stable")
    h = len(order) // 2
    print(f"{name} OOS[{metric}] picks " + " ".join(f"{s}:{p}" for s, p in picks.items()))
    print(f"   {metric} {dd.mean():+.5f} (t {tstat(dd):+.2f}; halves {tstat(dd[order[:h]]):+.2f}/{tstat(dd[order[h:]]):+.2f})")


FAMILIES = {
    "unordered": dict(),
    "unordered, half-life 3y": dict(half_life=3.0),
    "unordered, last 5y": dict(years=5.0),
    "same home side": dict(ordered=True),
    "xG signal": dict(signal="xg"),
}
S_GRID = (5.0, 10.0, 20.0, 40.0, 80.0)
results = {}
for fam_name, kw in FAMILIES.items():
    print(f"\n== {fam_name} ==")
    fam = {0: BASE}
    for s in S_GRID:
        d = term(s, **kw)
        sc = score(d)
        fam[s] = sc
        label = f"{fam_name} s={s:g}"
        print(f"   |d| mean {np.abs(d[A16]).mean():.4f}, sd {d[A16].std():.4f}")
        print(line(label + " 1X2", sc["mix"], BASE_MIX, A16))
        print(goal_line(label, sc, A16))
    for metric in GOAL_METRICS:
        oos_goal(fam_name, fam, metric)
    oos_report(fam_name + " 1X2", {k: v["mix"] for k, v in fam.items()}, 0, windows=("all16",))
    results[fam_name] = fam

print("\n== literal: pull toward the pair's raw goals per meeting ==")
fam = {0: BASE}
for a in (0.1, 0.25, 0.5):
    for n0 in (4.0,):
        sc = score(raw_term(a, n0))
        fam[(a, n0)] = sc
        print(line(f"raw a={a} n0={n0:g} 1X2", sc["mix"], BASE_MIX, A16))
        print(goal_line(f"raw a={a} n0={n0:g}", sc, A16))
for metric in GOAL_METRICS:
    oos_goal("raw", fam, metric)

# The best in-sample unordered variant, by league and on pairs with many meetings
best_s = min(S_GRID, key=lambda s: results["unordered"][s]["total"][A16].mean())
sc = results["unordered"][best_s]
print(f"\n== unordered s={best_s:g} (best in-sample on total goals), by window ==")
for w in ("es16", "ob16", "xg"):
    print(goal_line(f"[{w}]", sc, WINDOWS[w]))
print(goal_line("[2016+, >=8 meetings]", sc, A16 & (n_prior >= 8)))


# ----------------------------------------------------------- controls ----
# Is the literal variant's gain the pairing, or only pulling the expected total
# toward a typical match? Same pull, same weights, toward the league's goals
# per match over the previous 365 days instead of the pair's own average.
LEAGUE_ARR = np.array([lg for _, lg, _ in PLAYED])
LEAGUE_MEAN = np.zeros(N)
for i in range(N):
    sel = (LEAGUE_ARR == LEAGUE_ARR[i]) & (DAYS < DAYS[i]) & (DAYS >= DAYS[i] - 365)
    LEAGUE_MEAN[i] = G_TOT[sel].mean() if sel.sum() >= 50 else E_TOT[i]


def control_term(a: float, n0: float | None) -> np.ndarray:
    d = np.zeros(N)
    for i in range(N):
        n = len(PRIOR_U[i])
        if n0 is not None and not n:
            continue
        wt = a if n0 is None else a * n / (n + n0)
        d[i] = math.log(((1 - wt) * E_TOT[i] + wt * LEAGUE_MEAN[i]) / E_TOT[i])
    return d


print("\n== control: same pull toward the league's goals per match (not the pair's) ==")
for label, n0 in (("meeting-weighted", 4.0), ("flat, every match", None)):
    fam = {0: BASE}
    for a in (0.1, 0.25, 0.5):
        sc = score(control_term(a, n0))
        fam[a] = sc
        print(goal_line(f"league {label} a={a}", sc, A16))
    for metric in ("total", "ou"):
        oos_goal(f"league {label}", fam, metric)
raw01 = score(raw_term(0.1, 4.0))
ctl01 = score(control_term(0.1, 4.0))
dd = (raw01["total"] - ctl01["total"])[A16]
print(f"pair avg vs league avg, a=0.1 n0=4, total goals: {dd.mean():+.5f} (t {tstat(dd):+.2f})")

print("\n== follow-up lead: flat pull of every match's total toward the league mean, wider ==")
for a in (0.5, 0.75, 1.0):
    sc = score(control_term(a, None))
    print(line(f"flat a={a} 1X2", sc["mix"], BASE_MIX, A16))
    print(goal_line(f"flat a={a}", sc, A16))
    for w in ("es16", "ob16"):
        print(goal_line(f"   [{w}]", sc, WINDOWS[w]))
print(f"sd of the grid's expected total 2016+: {E_TOT[A16].std():.3f}; league-mean sd {LEAGUE_MEAN[A16].std():.3f}")
