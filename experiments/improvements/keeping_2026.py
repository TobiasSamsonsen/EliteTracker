"""The shipped keeping term (elo-v14.0: window 45, weight 0.75) re-swept with
2026 in (December 2026). keeping_rolling.py tested the term before it shipped;
its hooks replace the shipped rates, so it no longer runs against this model.
Here the knobs themselves move: window x weight, walk-forward from 2021 (the
term needs Eliteserien's xG on target, 2020 on), against the shipped setting.

    .venv/Scripts/python -X utf8 experiments/improvements/keeping_2026.py
"""
from __future__ import annotations

import sys
from dataclasses import replace

sys.path.insert(0, "experiments/improvements")
from harness import LEAGUE, SEASON, WINDOWS, ADConfig, ad_run, blend, elo_run, line, oos_report  # noqa: E402

ELO = elo_run()
SHIPPED = (ADConfig().keeping_window, ADConfig().keeping_weight)
WINDOWS["es21"] = (LEAGUE == "eliteserien") & (SEASON >= 2021)
WINDOWS["es26"] = (LEAGUE == "eliteserien") & (SEASON == 2026)

fam = {}
for n in (30, 45, 60, 90):
    for w in (0.0, 0.5, 0.75, 1.0):
        if w == 0.0 and n != 45:
            continue
        fam[(n, w)] = blend(ELO, ad_run(replace(ADConfig(), keeping_window=n, keeping_weight=w)).probs)
base = fam[SHIPPED]
for key, p in fam.items():
    if key != SHIPPED:
        for win in ("all16", "es21", "es26"):
            print(line(f"window {key[0]} weight {key[1]} [{win}]", p, base, WINDOWS[win]))
oos_report("keeping", fam, SHIPPED, first=2021, windows=("all16", "es21"))
