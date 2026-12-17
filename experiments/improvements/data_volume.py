"""What more calibration data would buy (October 2026, on elo-v16.0).

Two candidate sources: more xG seasons (other leagues), or more Norwegian
seasons without xG (before 2015). Neither is on disk, so this measures what
the model's fitted constants gain from the data it already has, and
extrapolates.

1. Learning curve. Each knob is run over a grid of values; its per-match log
   loss (the shipped blend) is cut into season-division blocks (2016-2026).
   For a held-out block, the value is picked on m random other blocks and
   scored on the held-out one, against the shipped value. g(m) fitted as
   g_inf + c / m says what doubling the blocks is worth: c / (2 M). This
   assumes the new blocks are like the old ones (no league or era shift), so
   it is an upper bound for either source.
2. Does older data help at all? Walk-forward from 2019: each season scored
   with the value picked on its last N seasons, N = 1, 2, 3, all. If "all"
   is no better than the last few, extending the history backwards cannot be.

    .venv/Scripts/python experiments/improvements/data_volume.py
"""
from __future__ import annotations

import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, "experiments/improvements")
import harness  # noqa: E402
from harness import HAS_XG, LEAGUE, SEASON, ad_run, blend, elo_run, losses  # noqa: E402

from elitetracker.model.attack_defence import ADConfig, OUTCOME_BLEND  # noqa: E402
from elitetracker.model.elo import MODERN_CONFIG, EloConfig, era_config  # noqa: E402

RNG = np.random.default_rng(20261019)
ELO0 = elo_run()
AD0 = ad_run().probs
BASE = losses(blend(ELO0, AD0))["ll"]


def elo_knob(legacy: dict | None = None, modern: dict | None = None, both: dict | None = None):
    base = replace(EloConfig(), **(legacy or {}), **(both or {}))
    mod = replace(MODERN_CONFIG, **(modern or {}), **(both or {}))
    return blend(elo_run(harness.EloRun(config_for=lambda lg, s: era_config(s, base=base, modern=mod))), AD0)


def ad_knob(**kw):
    return blend(ELO0, ad_run(replace(ADConfig(), **kw)).probs)


# name -> (kind, shipped value, grid, builder); kind "xg" = a knob that only
# acts where there is xG, "any" = acts on every match
KNOBS = {
    "Elo legacy K": ("noxg", 20.0, [10, 15, 20, 25, 30, 40], lambda v: elo_knob(legacy={"k_factor": v})),
    "Elo modern K": ("xg", 30.0, [20, 25, 30, 35, 40, 50], lambda v: elo_knob(modern={"k_factor": v})),
    "Elo xG alpha": ("xg", 0.30, [0.1, 0.2, 0.3, 0.4, 0.5, 0.6], lambda v: elo_knob(modern={"xg_alpha": v})),
    "Elo xG margin": ("xg", 0.12, [0.04, 0.08, 0.12, 0.16, 0.20], lambda v: elo_knob(modern={"xg_margin": v})),
    "Elo home adv": ("any", 60.0, [40, 50, 60, 70, 80, 90], lambda v: elo_knob(both={"home_advantage": v})),
    "Elo draw base": ("any", 0.26, [0.22, 0.24, 0.26, 0.28, 0.30], lambda v: elo_knob(both={"draw_base": v})),
    "Elo regression": ("any", 0.88, [0.80, 0.84, 0.88, 0.92, 0.96, 1.0], lambda v: elo_knob(both={"season_regression": v})),
    "AD k": ("noxg", 0.015, [0.010, 0.0125, 0.015, 0.0175, 0.020], lambda v: ad_knob(k=v)),
    "AD k_shots": ("xg", 0.05, [0.03, 0.04, 0.05, 0.06, 0.07, 0.08], lambda v: ad_knob(k_shots=v)),
    "AD xG weight": ("xg", 0.9, [0.6, 0.7, 0.8, 0.9, 1.0], lambda v: ad_knob(alpha=v)),
    "AD home": ("any", 0.22, [0.16, 0.19, 0.22, 0.25, 0.28], lambda v: ad_knob(home=v)),
    "AD spread": ("any", 1.10, [1.0, 1.05, 1.10, 1.15, 1.20], lambda v: ad_knob(spread=v)),
    "AD rho": ("any", -0.05, [-0.12, -0.08, -0.05, -0.02, 0.0], lambda v: ad_knob(rho=v)),
    "AD finishing reg": ("xg", 0.70, [0.5, 0.6, 0.7, 0.8, 0.9, 1.0], lambda v: ad_knob(finishing_regression=v)),
    "AD regression ES": ("any", 0.88, [0.80, 0.84, 0.88, 0.92, 0.96], lambda v: ad_knob(season_regression=v)),
    "AD value pull ES": ("any", 0.2, [0.0, 0.1, 0.2, 0.3, 0.4], lambda v: ad_knob(value_pull=v)),
    "AD keeping wt": ("xg", 0.75, [0.0, 0.25, 0.5, 0.75, 1.0, 1.25], lambda v: ad_knob(keeping_weight=v)),
    "blend weight": ("any", OUTCOME_BLEND, [0.10, 0.15, 0.20, 0.25, 0.30, 0.40],
                     lambda v: blend(ELO0, AD0, v)),
}

SCORED = SEASON >= 2016
BLOCKS = sorted({(lg, s) for lg, s in zip(LEAGUE[SCORED], SEASON[SCORED])}, key=lambda b: (b[1], b[0]))


def block_sums(ll: np.ndarray, blocks) -> tuple[np.ndarray, np.ndarray]:
    """(values x blocks) summed loss and (blocks,) match counts."""
    keep = [(LEAGUE == lg) & (SEASON == s) for lg, s in blocks]
    return np.array([[row[k].sum() for k in keep] for row in ll]), np.array([k.sum() for k in keep])


def curve(sums: np.ndarray, counts: np.ndarray, base_idx: int, reps: int = 300) -> dict[int, float]:
    """g(m): mean per-match gain on a held-out block of the value picked on m
    random other blocks, against the shipped value (negative = better)."""
    nb = len(counts)
    out = {}
    for m in range(1, nb):
        num = den = 0.0
        for b in range(nb):
            others = np.delete(np.arange(nb), b)
            for _ in range(reps if m < nb - 1 else 1):
                pick = RNG.choice(others, m, replace=False)
                v = np.argmin(sums[:, pick].sum(axis=1) / counts[pick].sum())
                num += sums[v, b] - sums[base_idx, b]
                den += counts[b]
        out[m] = num / den
    return out


def extrapolate(g: dict[int, float]) -> tuple[float, float, float]:
    """Least squares g(m) = g_inf + c / m on m >= 2; (g at M, at 2M, g_inf)."""
    ms = np.array([m for m in g if m >= 2], float)
    ys = np.array([g[int(m)] for m in ms])
    A = np.vstack([np.ones_like(ms), 1.0 / ms]).T
    (g_inf, c), *_ = np.linalg.lstsq(A, ys, rcond=None)
    M = max(g)
    return g[M], g_inf + c / (2 * M), g_inf


def window(ll: np.ndarray, base_idx: int, n_back: int | None, first: int = 2019) -> float:
    """Walk-forward gain (per match, 2019+): each season with the value best
    on its last n_back seasons (None: every season from 2016)."""
    num = den = 0
    for s in range(first, int(SEASON.max()) + 1):
        lo = 2016 if n_back is None else s - n_back
        train = (SEASON >= max(lo, 2016)) & (SEASON < s)
        rows = SEASON == s
        v = np.argmin(ll[:, train].mean(axis=1))
        num += (ll[v, rows] - ll[base_idx, rows]).sum()
        den += rows.sum()
    return num / den


if __name__ == "__main__":
    xg_blocks = [b for b in BLOCKS if HAS_XG[(LEAGUE == b[0]) & (SEASON == b[1])].mean() > 0.5]
    nox_blocks = [b for b in BLOCKS if b not in xg_blocks]
    print(f"blocks: {len(BLOCKS)} all, {len(xg_blocks)} with xG, {len(nox_blocks)} without; "
          f"shipped blend 2016+ LL {BASE[SCORED].mean():.5f}")
    print(f"{'knob':<18} {'blocks':>6} {'oracle':>9} {'g(M)':>9} {'g(2M)':>9} {'2x gain':>9} {'g(inf)':>9}"
          f" | walk-forward last 1 / 2 / 3 / all")
    totals = {"xg": 0.0, "noxg": 0.0, "any": 0.0}
    for name, (kind, shipped, grid, build) in KNOBS.items():
        ll = np.array([BASE if v == shipped else losses(build(v))["ll"] for v in grid])
        base_idx = grid.index(shipped)
        blocks = {"xg": xg_blocks, "noxg": nox_blocks, "any": BLOCKS}[kind]
        sums, counts = block_sums(ll, blocks)
        oracle = (sums.sum(axis=1).min() - sums[base_idx].sum()) / counts.sum()
        g = curve(sums, counts, base_idx)
        gM, g2M, ginf = extrapolate(g)
        totals[kind] += gM - g2M
        wf = [window(ll, base_idx, n) for n in (1, 2, 3, None)]
        print(f"{name:<18} {len(blocks):>6} {oracle:+.5f} {gM:+.5f} {g2M:+.5f} {gM - g2M:+.5f} {ginf:+.5f}"
              f" | " + " ".join(f"{w:+.5f}" for w in wf))
    print("doubling the blocks, summed over knobs (per-match LL on the knob's blocks): "
          + ", ".join(f"{k} {v:+.5f}" for k, v in totals.items()))
