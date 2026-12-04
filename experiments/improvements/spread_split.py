"""The grid's expected totals are too spread (pairing_goals.py's lead,
2026-12-04): test a separate spread for the total.

In log goals the rates are base + home + spread * side. Write each side's
rating sum as S = (home_side + away_side) / 2 (how many goals the match
should have) and D = (home_side - away_side) / 2 (who should score them);
the shipped model stretches both by ADConfig.spread (1.10). Here S takes its
own spread_s, D its own spread_d:
    log lam = base + home + spread_s * S + spread_d * D
    log mu  = base        + spread_s * S - spread_d * D
spread_s = spread_d = 1.10 is the shipped model. "toward league" stretches
only S's deviation from its division's mean over the past 365 days (leak-free),
so the league's own scoring level is kept at the shipped stretch.

Prediction only (spread never reaches the learning rates), so every variant
re-prices the base run's grid: no replay. One variant is also run through the
harness's rates_hook to check the re-pricing is the model.

    .venv/Scripts/python experiments/improvements/spread_split.py
"""

from __future__ import annotations

import math
import sys

import numpy as np

sys.path.insert(0, "experiments/improvements")
from harness import (  # noqa: E402
    AG, DATE, HG, LEAGUE, PLAYED, SEASON, WINDOWS, ad_run, blend, elo_run, identity, line, tstat,
)
from elitetracker.model.attack_defence import ADConfig, GOAL_CAP  # noqa: E402
from datetime import date  # noqa: E402

identity()
CFG = ADConfig()
BASE_ELO = elo_run()
BASE_AD = ad_run()
BASE_MIX = blend(BASE_ELO, BASE_AD.probs)
N, CAP, RHO, SP = len(PLAYED), GOAL_CAP, CFG.rho, CFG.spread
I = np.arange(CAP + 1)
FACT = np.array([math.factorial(k) for k in I], float)
DAYS = np.array([date.fromisoformat(d).toordinal() for d in DATE])
A16 = WINDOWS["all16"]
print(f"ADConfig: base {CFG.base}, home {CFG.home}, spread {SP}, rho {RHO}, home_beta {CFG.home_beta}")

LL, LM = np.log(BASE_AD.lam), np.log(BASE_AD.mu)
# The sum part: (log lam + log mu)/2 = base + home/2 + SP * S (the stakes shift cancels; elo_gap is 0 in ad_run)
S = ((LL + LM) / 2 - CFG.base - CFG.home / 2) / SP
# The difference part, stakes shift included: (log lam - log mu)/2 = home/2 + SP * D + stakes
DIFF = (LL - LM) / 2
S_LEAGUE = np.zeros(N)
for i in range(N):
    sel = (LEAGUE == LEAGUE[i]) & (DAYS < DAYS[i]) & (DAYS >= DAYS[i] - 365)
    S_LEAGUE[i] = S[sel].mean() if sel.sum() >= 50 else S[i]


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


# D without the stakes shift is not recoverable from lam/mu alone, so the stakes shift is read back from the
# harness's table and D rebuilt from it.
from harness import STAKES, STAKES_GOALS  # noqa: E402
SHIFT = np.array([STAKES_GOALS * STAKES.get(m.match_id, 0.0) for m, _, _ in PLAYED])
D = (DIFF - CFG.home / 2 - SHIFT) / SP


def price(ss: float, sd: float = SP, toward: str = "zero"):
    s_term = ss * S if toward == "zero" else SP * S_LEAGUE + ss * (S - S_LEAGUE)
    lam = np.exp(CFG.base + CFG.home + s_term + sd * D + SHIFT)
    mu = np.exp(CFG.base + s_term - sd * D - SHIFT)
    return lam, mu


HC, AC = np.minimum(HG, CAP), np.minimum(AG, CAP)
TOT = HC + AC
TRIL = np.tril(np.ones((CAP + 1, CAP + 1)), -1).astype(bool)
DIDX = np.add.outer(I, I)
Y = np.where(HG > AG, 0, np.where(HG == AG, 1, 2))
nll = lambda p: -np.log(np.clip(p, 1e-12, 1))


def score(lam, mu) -> dict:
    g = grids(lam, mu)
    probs = np.stack([g[:, TRIL].sum(1), np.trace(g, axis1=1, axis2=2), g[:, TRIL.T].sum(1)], 1)
    mix = blend(BASE_ELO, probs)
    exact = g[np.arange(N), HC, AC]
    tot = np.stack([g[:, DIDX == k].sum(1) for k in range(2 * CAP + 1)], 1)
    over = tot[:, 3:].sum(1)
    # the published scoreline: the grid scaled per outcome to the blended odds (conditional_scorelines)
    pub = exact / probs[np.arange(N), Y] * mix[np.arange(N), Y]
    return {"mix": mix, "exact": nll(exact), "pub": nll(pub), "total": nll(tot[np.arange(N), TOT]),
            "ou": nll(np.where(TOT >= 3, over, 1 - over)), "et": lam + mu}


lam0, mu0 = price(SP)
assert np.abs(lam0 - BASE_AD.lam).max() < 1e-9 and np.abs(mu0 - BASE_AD.mu).max() < 1e-9, "re-pricing != base"
BASE = score(lam0, mu0)
assert np.abs(BASE["mix"] - BASE_MIX).max() < 1e-12


def hook(ss, sd):
    def h(ad, home, away, on, lam, mu):
        s_, d_ = (math.log(lam) + math.log(mu)) / 2, (math.log(lam) - math.log(mu)) / 2
        s_new = CFG.base + CFG.home / 2 + ss * (s_ - CFG.base - CFG.home / 2) / SP
        d_new = CFG.home / 2 + sd * (d_ - CFG.home / 2) / SP
        return math.exp(s_new + d_new), math.exp(s_new - d_new)
    return h


chk = ad_run(rates_hook=hook(0.6, SP))
lam_c, mu_c = price(0.6, SP)
print(f"check vs replay with rates_hook (spread_s 0.6): max |dlam| {np.abs(chk.lam - lam_c).max():.2e}, "
      f"max |dmu| {np.abs(chk.mu - mu_c).max():.2e}")

METRICS = ("total", "ou", "exact", "pub")


def goal_line(name, sc, keep):
    order = np.argsort(DAYS[keep], kind="stable")
    h = len(order) // 2
    out = []
    for k in METRICS:
        dd = (sc[k] - BASE[k])[keep]
        out.append(f"{k} {dd.mean():+.5f} (t {tstat(dd):+5.2f}; {tstat(dd[order[:h]]):+.2f}/{tstat(dd[order[h:]]):+.2f})")
    return f"{name:<30} " + "  ".join(out)


def calib(name, sc, keep=A16, bins=5):
    et = sc["et"][keep]
    g = (HG + AG)[keep]
    q = np.quantile(et, np.linspace(0, 1, bins + 1))
    cells = []
    for b in range(bins):
        sel = (et >= q[b]) & (et <= q[b + 1]) if b == bins - 1 else (et >= q[b]) & (et < q[b + 1])
        cells.append(f"{et[sel].mean():.2f}->{g[sel].mean():.2f}")
    print(f"  {name:<28} expected -> scored by quintile: " + "  ".join(cells) + f"   sd(E) {et.std():.3f}")


calib("shipped", BASE)
FAM = {}
print("\n== spread_s (toward 0), spread_d 1.10 ==")
for ss in (0.0, 0.25, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
    sc = score(*price(ss))
    FAM[("zero", ss, SP)] = sc
    print(line(f"s={ss} 1X2", sc["mix"], BASE_MIX, A16))
    print(goal_line(f"s={ss}", sc, A16))
print("\n== spread_s toward the league's level, spread_d 1.10 ==")
for ss in (0.0, 0.25, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
    sc = score(*price(ss, toward="league"))
    FAM[("league", ss, SP)] = sc
    print(line(f"league s={ss} 1X2", sc["mix"], BASE_MIX, A16))
    print(goal_line(f"league s={ss}", sc, A16))
print("\n== joint: spread_d re-tuned with spread_s ==")
for tw in ("zero", "league"):
    for ss in (0.5, 0.7, 0.9):
        for sd in (1.0, 1.2, 1.3):
            sc = score(*price(ss, sd, toward=tw))
            FAM[(tw, ss, sd)] = sc
            print(line(f"{tw} s={ss} d={sd} 1X2", sc["mix"], BASE_MIX, A16))
            print(goal_line(f"{tw} s={ss} d={sd}", sc, A16))


def oos(name, keys, metric, first=2019):
    fam = {k: FAM[k] for k in keys}
    fam["base"] = BASE
    get = (lambda v: v[metric]) if metric != "mix" else (lambda v: nll(v["mix"][np.arange(N), Y]))
    lls = {k: get(v) for k, v in fam.items()}
    picks, chosen_rows = {}, np.zeros(N, int)
    keys_l = list(fam)
    for season in sorted(set(SEASON.tolist())):
        if season < first:
            continue
        w = (SEASON >= 2016) & (SEASON < season)
        best = min(keys_l, key=lambda k: (lls[k][w].mean(), k != "base"))
        picks[season] = best
        chosen_rows[SEASON == season] = keys_l.index(best)
    keep = A16 & (SEASON >= first)
    print(f"{name} OOS by {metric}: picks " + " ".join(f"{s}:{p if p == 'base' else p[1:]}" for s, p in picks.items()))
    mix = BASE["mix"].copy()
    agg = {k: BASE[k].copy() for k in METRICS}
    for j, k in enumerate(keys_l):
        rows = chosen_rows == j
        rows &= SEASON >= first
        mix[rows] = fam[k]["mix"][rows]
        for mtr in METRICS:
            agg[mtr][rows] = fam[k][mtr][rows]
    print("   " + line("1X2", mix, BASE_MIX, keep))
    print("   " + goal_line("goals", {**agg}, keep))


zero1 = [k for k in FAM if k[0] == "zero" and k[2] == SP]
league1 = [k for k in FAM if k[0] == "league" and k[2] == SP]
for metric in ("total", "mix"):
    oos("spread_s toward 0", zero1, metric)
    oos("spread_s toward league", league1, metric)
    oos("joint (both forms)", list(FAM), metric)

best = min(FAM, key=lambda k: FAM[k]["total"][A16].mean())
print(f"\nbest in-sample on total goals: {best}")
calib(f"{best}", FAM[best])
for w in ("es16", "ob16", "xg"):
    print(line(f"{best} 1X2 [{w}]", FAM[best]["mix"], BASE_MIX, WINDOWS[w]))
    print(goal_line(f"  [{w}]", FAM[best], WINDOWS[w]))


# ------------------------------------------------- as published ----
# The site's scorelines (match view, Predict) are the grid scaled per outcome to the published odds
# (conditional_scorelines). "coupled": the new grid also sets the odds; "decoupled": the odds stay the
# shipped ones (1X2 unchanged to the bit) and only the scoreline grid takes spread_s.
OUT = np.zeros((CAP + 1, CAP + 1), int)
OUT[TRIL] = 0
OUT[np.eye(CAP + 1, dtype=bool)] = 1
OUT[TRIL.T] = 2


def published(lam, mu, odds) -> dict:
    g = grids(lam, mu)
    probs = np.stack([g[:, TRIL].sum(1), np.trace(g, axis1=1, axis2=2), g[:, TRIL.T].sum(1)], 1)
    scale = odds / probs
    gc = g * scale[:, OUT]
    tot = np.stack([gc[:, DIDX == k].sum(1) for k in range(2 * CAP + 1)], 1)
    over = tot[:, 3:].sum(1)
    et = (gc * DIDX).sum(axis=(1, 2))
    return {"total": nll(tot[np.arange(N), TOT]), "ou": nll(np.where(TOT >= 3, over, 1 - over)),
            "exact": nll(gc[np.arange(N), HC, AC]), "pub": nll(gc[np.arange(N), HC, AC]), "et": et, "mix": odds}


PUB0 = published(lam0, mu0, BASE_MIX)
_saved = BASE
BASE = PUB0
print("\n== as published (grid scaled to the odds) ==")
calib("shipped, published", PUB0)
for ss in (0.6, 0.7, 0.8, 0.9, 1.0):
    lam, mu = price(ss)
    dec = published(lam, mu, BASE_MIX)
    cou = published(lam, mu, FAM[("zero", ss, SP)]["mix"])
    print(goal_line(f"s={ss} decoupled", dec, A16))
    print(goal_line(f"s={ss} coupled", cou, A16))
    if ss in (0.7, 0.8):
        calib(f"s={ss} decoupled", dec)
        for w in ("es16", "ob16"):
            print(goal_line(f"   [{w}] decoupled", dec, WINDOWS[w]))
# walk-forward pick of spread_s on published total-goals LL, decoupled
fam = {SP: PUB0, **{ss: published(*price(ss), BASE_MIX) for ss in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)}}
chosen = {k: PUB0[k].copy() for k in METRICS}
picks = {}
for season in sorted(set(SEASON.tolist())):
    if season < 2019:
        continue
    w = (SEASON >= 2016) & (SEASON < season)
    best = min(fam, key=lambda k: (fam[k]["total"][w].mean(), k != SP))
    picks[season] = best
    for k in METRICS:
        chosen[k][SEASON == season] = fam[best][k][SEASON == season]
print("decoupled OOS picks " + " ".join(f"{s}:{p}" for s, p in picks.items()))
print(goal_line("decoupled OOS 2019+", chosen, A16 & (SEASON >= 2019)))
BASE = _saved


# ------------------------------------------------- finer sweep ----
print("\n== finer sweep, coupled (as scored above), 0.05 steps ==")
FINE = {}
for ss in np.round(np.arange(0.50, 1.101, 0.05), 2):
    sc = score(*price(float(ss)))
    FINE[float(ss)] = sc
    if ss < 1.1:
        c = line("x", sc["mix"], BASE_MIX, A16)
        dd = (sc["total"] - BASE["total"])[A16]
        do = (sc["ou"] - BASE["ou"])[A16]
        dl = nll(sc["mix"][np.arange(N), Y])[A16] - nll(BASE_MIX[np.arange(N), Y])[A16]
        print(f"s={ss:.2f}  total {dd.mean():+.5f} (t {tstat(dd):+.2f})  ou {do.mean():+.5f} (t {tstat(do):+.2f})  "
              f"1X2 LL {dl.mean():+.5f} (t {tstat(dl):+.2f})")
fam = {SP if abs(k - SP) < 1e-9 else k: v for k, v in FINE.items()}
fam[SP] = BASE
for first in (2019,):
    chosen = BASE["total"].copy(); chosen_ou = BASE["ou"].copy(); chosen_mix = BASE_MIX.copy(); picks = {}
    for season in sorted(set(SEASON.tolist())):
        if season < first:
            continue
        w = (SEASON >= 2016) & (SEASON < season)
        best = min(fam, key=lambda k: (fam[k]["total"][w].mean(), k != SP))
        picks[season] = best
        r = SEASON == season
        chosen[r], chosen_ou[r], chosen_mix[r] = fam[best]["total"][r], fam[best]["ou"][r], fam[best]["mix"][r]
    keep = A16 & (SEASON >= first)
    order = np.argsort(DAYS[keep], kind="stable"); h = len(order) // 2
    dd = (chosen - BASE["total"])[keep]
    print("fine OOS picks " + " ".join(f"{s}:{p:.2f}" for s, p in picks.items()))
    print(f"fine OOS total {dd.mean():+.5f} (t {tstat(dd):+.2f}; halves {tstat(dd[order[:h]]):+.2f}/{tstat(dd[order[h:]]):+.2f})  "
          f"ou {(chosen_ou - BASE['ou'])[keep].mean():+.5f}")
    print("   " + line("fine OOS 1X2", chosen_mix, BASE_MIX, keep))
# fixed-value OOS: each candidate held fixed, 2019+ only (what shipping a constant would have done)
keep = A16 & (SEASON >= 2019)
for ss in (0.7, 0.75, 0.8, 0.85, 0.9):
    dd = (FINE[ss]["total"] - BASE["total"])[keep]
    print(f"fixed s={ss} 2019+: total {dd.mean():+.5f} (t {tstat(dd):+.2f})")
# per-season optimum on total-goals LL (stability)
print("per-season best spread_s: " + " ".join(
    f"{s}:{min(FINE, key=lambda k: FINE[k]['total'][(SEASON == s) & A16].mean()):.2f}" for s in range(2016, 2027)))


# ------------------------------------------------- advisor's checks ----
print("\n== per-season total-goals gain (fixed value) ==")
for ss in (0.7, 0.8):
    cells = []
    for s in range(2016, 2027):
        r = A16 & (SEASON == s)
        cells.append(f"{s}:{(FINE[ss]['total'] - BASE['total'])[r].mean():+.4f}")
    neg = sum((FINE[ss]['total'] - BASE['total'])[A16 & (SEASON == s)].mean() < 0 for s in range(2016, 2027))
    print(f"s={ss}: {neg}/11 seasons better  " + " ".join(cells))

G = (HG + AG).astype(float)


def slope(e, g):
    """Poisson ML of g ~ exp(a + b * (log e - mean)): b = 1 is calibrated, < 1 over-spread."""
    x = np.log(e) - np.log(e).mean()
    a, b = math.log(g.mean()), 1.0
    for _ in range(50):
        m = np.exp(a + b * x)
        grad = np.array([(g - m).sum(), ((g - m) * x).sum()])
        H = np.array([[m.sum(), (m * x).sum()], [(m * x).sum(), (m * x * x).sum()]])
        a, b = np.array([a, b]) + np.linalg.solve(H, grad)
    se = math.sqrt(np.linalg.inv(H)[1, 1])
    return b, se


# matches this season before each match, per club; a club new to its division this season
from harness import PLAYED as _P  # noqa: E402
from elitetracker.model.career import team_ids as _ids  # noqa: E402
seen, div, cnt_min, newcomer = {}, {}, np.zeros(N), np.zeros(N, bool)
for s_, lg_ in {(s, lg) for _, lg, s in _P}:
    pass
club_div = {}
for m, lg, s in _P:
    for t in _ids(m):
        club_div[(s, t)] = lg
for i, (m, lg, s) in enumerate(_P):
    h, a = _ids(m)
    cnt_min[i] = min(seen.get((h, s), 0), seen.get((a, s), 0))
    newcomer[i] = any(club_div.get((s - 1, t)) != lg for t in (h, a))
    for t in (h, a):
        seen[(t, s)] = seen.get((t, s), 0) + 1

print("\n== calibration slope of goals on expected total (1 = calibrated) ==")
for name, sel in (("all 2016+", A16), ("eliteserien", WINDOWS["es16"]), ("obos", WINDOWS["ob16"]),
                  ("both sides < 8 matches this season", A16 & (cnt_min < 8)),
                  ("both sides >= 8", A16 & (cnt_min >= 8)),
                  ("a club new to the division", A16 & newcomer), ("no newcomer", A16 & ~newcomer)):
    b0, se0 = slope(BASE["et"][sel], G[sel])
    b8, se8 = slope(FINE[0.8]["et"][sel], G[sel])
    best = min(FINE, key=lambda k: FINE[k]["total"][sel].mean())
    print(f"{name:<38} n {sel.sum():<5} shipped slope {b0:.2f} (se {se0:.2f})  at 0.8 {b8:.2f}  best spread_s {best:.2f}")
