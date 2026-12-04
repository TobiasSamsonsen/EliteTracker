"""Derbies, rivalry strength and match closeness in the expected-cards model (2026-12-04).

Rivalry ratings 0-1 (my rating from web sources, 2026-12-04: Wikipedia rivalry pages for LSK-VIF, Molde-RBK,
the Ostfold derbies, Battle of Oslo; Dagbladet on Brann-Viking; World Soccer / FootballTransfers on Glimt-Tromso;
the rest geography and history): 1 the country's biggest derby, about 0.8-0.9 a named, established derby,
0.5-0.7 a regional or county derby, 0.3-0.5 a nearby or historic-rival pairing, 0 everything else.
On top of the shipped expected cards, walk-forward refit per season, scored 2022-2026 (Eliteserien).
"""
from __future__ import annotations
import importlib.util, math
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("stakes", HERE / "referee_card_stakes.py")
# reuse the base features, fit and scoring (importing runs the stakes table once; output suppressed)
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
rows, Y, SEASON, XB, score = S.rows, S.Y, S.SEASON, S.XB, S.score

import sys; sys.path.insert(0, str(HERE))
from rivalries import N, RIVALRY, R  # noqa: E402
riv = np.repeat([R.get(frozenset((str(m[5]), str(m[6]))), 0.0) for m in rows], 2)
gap = np.repeat([abs((m[9] or 0) - (m[10] or 0)) for m in rows], 2)
close = np.exp(-gap)                     # 1 for an even match, falls as the expected-points gap grows

TEST = [2022, 2023, 2024, 2025, 2026]
ss = SEASON[np.isin(SEASON, TEST)][::2]
base, _ = score(XB, TEST); bm = base.reshape(-1, 2).sum(1)
mm = np.isin(SEASON, TEST)[::2]
rm = riv[::2]
print(f"base deviance {base.sum():.1f} on {len(bm)} matches; rivalry > 0: {(rm[mm] > 0).sum()} matches, >= 0.7: {(rm[mm] >= 0.7).sum()}")
y2 = Y.reshape(-1, 2).sum(1)
for lo, hi in ((0, 0.01), (0.01, 0.55), (0.55, 0.8), (0.8, 1.01)):
    sel = (rm >= lo) & (rm < hi)
    print(f"  rivalry {lo:.2f}-{hi:.2f}: {sel.sum():4d} matches (2020-2026), cards per match {y2[sel].mean():.2f}")
qs = np.quantile(gap[::2], [0, .25, .5, .75, 1])
for i in range(4):
    sel = (gap[::2] >= qs[i]) & (gap[::2] <= qs[i + 1])
    print(f"  |xP gap| {qs[i]:.2f}-{qs[i+1]:.2f}: cards per match {y2[sel].mean():.2f}")
terms = {
    "rivalry (0-1)": [riv],
    "derby (rivalry >= 0.7)": [(riv >= 0.7).astype(float)],
    "closeness exp(-|gap|)": [close],
    "|gap|": [gap],
    "rivalry + closeness": [riv, close],
    "rivalry x closeness": [riv * close],
    "rivalry + closeness + rivalry x closeness": [riv, close, riv * close],
}
print(f"{'term':42s} {'d':>7s} {'t':>6s}  coefs            " + " ".join(f"{s:>6d}" for s in TEST))
for name, cols in terms.items():
    X = np.hstack([XB, np.column_stack(cols)])
    dv_, b = score(X, TEST); d = dv_.reshape(-1, 2).sum(1) - bm
    t = d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))
    print(f"{name:42s} {d.sum():+7.1f} {t:+6.2f}  " + " ".join(f"{v:+.3f}" for v in b[6:]).ljust(16) + " "
          + " ".join(f"{d[ss == s].sum():+6.1f}" for s in TEST))
# Raw (no model) check inside derbies: is an even derby carded more than a lopsided one?
der = rm >= 0.7
if der.sum() > 20:
    med = np.median(gap[::2][der])
    print(f"derbies (>= 0.7, n {der.sum()}): even half {y2[der & (gap[::2] <= med)].mean():.2f} cards, lopsided half {y2[der & (gap[::2] > med)].mean():.2f}")
    print(f"non-derbies: even half {y2[~der & (gap[::2] <= np.median(gap[::2]))].mean():.2f}, lopsided half {y2[~der & (gap[::2] > np.median(gap[::2]))].mean():.2f}")

# Shipped constants: one refit on every season with rivalry x closeness (the match view's expected cards).
b = S.fit(np.hstack([XB, (riv * close)[:, None]]), Y)
print("refit on all seasons, rivalry x closeness: " + " ".join(f"{v:.4f}" for v in b))
