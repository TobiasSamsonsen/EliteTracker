"""Should the home advantage scale with the rating gap? Re-test on elo-v19.0 (2026-12-02).

effective_home = home x (1 + beta x gap), gap = (home rating - away rating) / 400, for the Elo home
advantage (`EloConfig.home_advantage_beta`), the goals model's home term (`ADConfig.home_beta`), and
both together with the same beta. Scored paired against the shipped model (beta 0 both) on every match
from 2016 (`line`, all16) and walk-forward (`oos_report`: each season from 2019 with the beta that did
best on the seasons before it). Logged before: PROJECT_STATUS.md, "Gap-dependent home advantage" and
sweep 1.11 (flat both times).

Run: .venv/Scripts/python experiments/improvements/home_gap_sweep.py
"""

from __future__ import annotations

import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, "experiments/improvements")
from harness import IDS, WINDOWS, ADConfig, EloRun, ad_run, blend, elo_run, line, oos_report  # noqa: E402
from elitetracker.model.elo import era_config  # noqa: E402

A16 = WINDOWS["all16"]
BETAS = (-0.3, 0.15, 0.3, 0.6)

gaps = np.zeros(len(IDS))
BASE_ELO = elo_run(gaps=gaps)
BASE_AD = ad_run(elo_gap=gaps)
BASE = blend(BASE_ELO, BASE_AD.probs)


def elo_beta(beta: float) -> np.ndarray:
    run = EloRun(config_for=lambda league, season, b=beta: replace(era_config(season), home_advantage_beta=b))
    return elo_run(run)


def ad_beta(beta: float) -> np.ndarray:
    return ad_run(config=replace(ADConfig(), home_beta=beta), elo_gap=gaps).probs


print("== Elo home advantage scaled by the gap (goals model unchanged) ==")
fam = {0.0: BASE}
elos = {}
for b in BETAS:
    elos[b] = elo_beta(b)
    fam[b] = blend(elos[b], BASE_AD.probs)
    print(line(f"Elo beta {b:+.2f}", fam[b], BASE, A16))
oos_report("Elo beta", fam, 0.0)

print("\n== Goals-model home term scaled by the gap (Elo unchanged) ==")
fam = {0.0: BASE}
ads = {}
for b in BETAS:
    ads[b] = ad_beta(b)
    fam[b] = blend(BASE_ELO, ads[b])
    print(line(f"AD beta {b:+.2f}", fam[b], BASE, A16))
oos_report("AD beta", fam, 0.0)

print("\n== Both, same beta ==")
fam = {0.0: BASE}
for b in BETAS:
    fam[b] = blend(elos[b], ads[b])
    print(line(f"both beta {b:+.2f}", fam[b], BASE, A16))
oos_report("both beta", fam, 0.0)
