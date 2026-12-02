"""Finer sweep of the Elo home advantage's gap scaling (`EloConfig.home_advantage_beta`), elo-v19.0,
goals model unchanged (2026-12-02). The coarse sweep (home_gap_sweep.py) leaned the right way up to its
largest value (+0.6), so this goes past it: -0.2 to 1.0 in 0.1, then 1.2 and 1.5.

Run: .venv/Scripts/python experiments/improvements/home_gap_sweep_elo.py
"""

from __future__ import annotations

import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, "experiments/improvements")
from harness import IDS, WINDOWS, EloRun, ad_run, blend, elo_run, line, losses, oos_report  # noqa: E402
from elitetracker.model.elo import era_config  # noqa: E402

A16 = WINDOWS["all16"]
BETAS = [round(-0.2 + 0.1 * i, 1) for i in range(13)] + [1.2, 1.5]
BETAS = [b for b in BETAS if b != 0.0]

gaps = np.zeros(len(IDS))
BASE_ELO = elo_run(gaps=gaps)
BASE_AD = ad_run(elo_gap=gaps)
BASE = blend(BASE_ELO, BASE_AD.probs)

fam = {0.0: BASE}
own = {0.0: BASE_ELO}
for b in BETAS:
    run = EloRun(config_for=lambda league, season, beta=b: replace(era_config(season), home_advantage_beta=beta))
    own[b] = elo_run(run)
    fam[b] = blend(own[b], BASE_AD.probs)
    print(line(f"Elo beta {b:+.1f}", fam[b], BASE, A16))
oos_report("Elo beta (fine)", fam, 0.0)

print("\nElo's own odds (unblended), log loss vs beta 0 over all16:")
base_ll = losses(BASE_ELO)["ll"][A16].mean()
for b in BETAS:
    print(f"  {b:+.1f}  {losses(own[b])['ll'][A16].mean() - base_ll:+.5f}")
