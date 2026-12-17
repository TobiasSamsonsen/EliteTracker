"""The late damper (Rank 3, game-state xG) re-tested with Eliteserien 2026
complete (December 2026, on v9.0): shots at a margin of `margin`+ goals from
`minute` count x(1 - d) in the xG the Elo update and the goals model learn
from. The grid of followups_v15.py, against the shipped model.

    PYTHONPATH=experiments/improvements .venv/Scripts/python -X utf8 experiments/improvements/late_damper_2026.py
"""
from __future__ import annotations

import itertools

import harness as h
import rules as r
import shots_local as s
from followups_v15 import late_damper

s.check()
assert abs(s.run(s.reweigh(late_damper(0.0, 75, 2))) - r.BASE).max() == 0.0
print("identity: no damper = the shipped model to the bit")
keep = r.W["xg"] & s.EXTRAS
k26 = keep & (h.SEASON == 2026)
print(f"matches with shots: {int(keep.sum())}, of them 2026: {int(k26.sum())}")
fam = {(0.0, 75, 2): r.BASE}
for d, minute, margin in itertools.product((0.25, 0.5, 0.75, 1.0), (60, 70, 75, 80), (2, 3)):
    fam[(d, minute, margin)] = s.run(s.reweigh(late_damper(d, minute, margin)))
print("\n(strength, from minute, margin): all matches with shots | 2026 alone")
for key, p in fam.items():
    if key[0]:
        c, c26 = h.compare(p, r.BASE, keep), h.compare(p, r.BASE, k26)
        print(f"  {key}: {c['ll'][0]:+.5f} (t {c['ll'][1]:+.2f}), Brier t {c['brier'][1]:+.2f}, RPS t {c['rps'][1]:+.2f}, "
              f"halves t {c['ll_halves'][0]:+.2f}/{c['ll_halves'][1]:+.2f} | 2026 {c26['ll'][0]:+.5f} (t {c26['ll'][1]:+.2f})")
r.one_knob("late damper, walk-forward", fam, (0.0, 75, 2), target="es16", restrict=s.EXTRAS)
plan = {k: v for k, v in fam.items() if k == (0.0, 75, 2) or k in ((0.25, 75, 2), (0.5, 75, 2))}
r.one_knob("late damper, planned grid (0.25 / 0.5 at 75', two goals), walk-forward", plan, (0.0, 75, 2),
           target="es16", restrict=s.EXTRAS)
sub = {k: v for k, v in fam.items() if k == (0.0, 75, 2) or (k[1] == 75 and k[2] == 2)}
r.one_knob("late damper, 75' and two goals, strength only, walk-forward", sub, (0.0, 75, 2), target="es16",
           restrict=s.EXTRAS, ship=(0.5, 75, 2))
r.table("late damper 0.5 from 75', two goals", fam[(0.5, 75, 2)], extra={"shots": keep},
        windows=("all16", "es16", "es21", "xg", "shots"))
