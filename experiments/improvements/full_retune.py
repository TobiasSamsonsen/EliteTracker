"""Retune every outcome knob of the Elo (xG) model and the attack/defence model on
Eliteserien 2021-2026 only, with and without PitchAPI xT in the goals model's
observation, tuned on one half and scored on the other.

The swept Elo config rates and predicts every match from 2022 on, the shipped era
boundary, so the shipped values reproduce the shipped model exactly (both divisions,
so the ratings entering a season were learnt the same way); before 2021 the shipped
era rule warms the ratings. The swept goals-model config runs the whole replay.
Only Eliteserien matches with PitchAPI data (2021-2026) are scored.

Halves: 2021-23 | 2024-26. Coordinate descent on each half's log loss over a grid
around the shipped values (passes until no pick moves, at most 4), from the
shipped values; four descents (half x with/without xT) share one cache.

Run: PYTHONPATH="src;experiments/improvements" python experiments/improvements/full_retune.py
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

from elitetracker.model import elo as elo_mod
from elitetracker.model.attack_defence import (
    ADConfig, AttackDefence, blend_outcomes, gap_blend_weight, score_grid, team_ids,
)
from elitetracker.model.backtest import Scorecard, paired, restrict, walk_forward
from elitetracker.model.elo import BOUNDARY_SEASON, MODERN_CONFIG, EloConfig, era_config
from elitetracker.model.pricing import goal_rates
from elitetracker.model.probabilities import outcome_of
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import (
    NORMALIZED_DIR, load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table, stakes_table,
)

import team_stat_signals as T

ELO_GRID = {
    "k_factor": [20.0, 25.0, 30.0, 35.0, 40.0, 45.0],
    "home_advantage": [40.0, 50.0, 60.0, 70.0, 80.0],
    "draw_base": [0.22, 0.24, 0.26, 0.28, 0.30],
    "draw_scale": [250.0, 300.0, 375.0, 450.0, 550.0],
    "season_regression": [0.7, 0.8, 0.88, 0.94, 1.0],
    "xg_alpha": [0.0, 0.15, 0.3, 0.45, 0.6, 0.75],
    "xg_margin": [0.0, 0.06, 0.12, 0.18, 0.25],
    "xg_margin_smoothing": [0.1, 0.25, 0.5, 1.0],
}
PEN_GRID = [1.0, 1.25, 1.5, 1.75, 2.0]
AD_GRID = {
    "k": [0.008, 0.012, 0.015, 0.02, 0.03],
    "k_shots": [0.03, 0.04, 0.05, 0.06, 0.07, 0.08],
    "home": [0.14, 0.18, 0.22, 0.26, 0.30],
    "base": [0.30, 0.34, 0.37, 0.40, 0.44],
    "cap": [2.0, 3.0, 4.0, 6.0],
    "season_regression": [0.7, 0.8, 0.88, 0.94, 1.0],
    "rho": [-0.12, -0.08, -0.05, -0.02, 0.0],
    "alpha": [0.7, 0.8, 0.9, 0.95, 1.0],
    "finishing_regression": [0.0, 0.35, 0.7, 0.85, 1.0],
    "spread": [1.0, 1.05, 1.1, 1.15, 1.2, 1.3],
    "value_pull": [0.0, 0.1, 0.2, 0.3, 0.4],
    "early_boost": [0.0, 0.25, 0.5, 0.75, 1.0],
    "early_tau": [2.0, 3.0, 4.0, 5.0],
    "keeping_window": [30, 45, 60],
    "keeping_weight": [0.0, 0.5, 0.75, 1.0],
    "man_advantage": [0.0, 0.15, 0.25, 0.35],
}
BLEND_GRID = [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4]
XT_GRID = [0.0, 0.1, 0.2, 0.35, 0.5]

SHIPPED = {
    **{f"elo.{k}": getattr(MODERN_CONFIG, k) for k in ELO_GRID},
    "pen": elo_mod.PENALTY_XG_WEIGHT,
    **{f"ad.{k}": getattr(ADConfig(), k) for k in AD_GRID},
    "blend": 0.25,
    "xt": 0.0,
}
GRIDS = {**{f"elo.{k}": v for k, v in ELO_GRID.items()}, "pen": PEN_GRID,
         **{f"ad.{k}": v for k, v in AD_GRID.items()}, "blend": BLEND_GRID, "xt": XT_GRID}


class Harness:
    def __init__(self) -> None:
        self.slices = load_slices(NORMALIZED_DIR)
        self.seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
        self.shots = shot_table(NORMALIZED_DIR)
        self.values = market_values(NORMALIZED_DIR)
        self.stakes = stakes_table(NORMALIZED_DIR)
        self.playoffs = playoff_played(NORMALIZED_DIR)
        self.reds = red_table(NORMALIZED_DIR)
        self.order = sorted((m for s in self.slices for m in s.matches if m.played), key=Match.sort_key)
        self.elite = sorted((m for s in self.slices if s.league == "eliteserien" for m in s.matches if m.played),
                            key=Match.sort_key)
        self.divisions = {(s.season, t): s.league for s in self.slices for m in s.matches for t in team_ids(m)}
        self.xt_raw = T.pitch_tables()["xt"]
        ex = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]
        ids = {m.match_id for m in self.elite if m.match_id in ex and m.date[:4] >= "2021"}
        self.h1 = {i for i in ids if i in self._season_ids(2021, 2023)}
        self.h2 = {i for i in ids if i in self._season_ids(2024, 2026)}
        self._elo: dict = {}
        self._xt: dict = {}
        self.cache: dict = {}
        self.runs = 0

    def _season_ids(self, a: int, b: int) -> set[str]:
        return {m.match_id for m in self.elite if a <= int(m.date[:4]) <= b}

    def elo_card(self, p: dict) -> Scorecard:
        key = tuple(p[f"elo.{k}"] for k in ELO_GRID) + (p["pen"],)
        if key not in self._elo:
            elo_mod.PENALTY_XG_WEIGHT = p["pen"]
            swept = replace(MODERN_CONFIG, **{k: p[f"elo.{k}"] for k in ELO_GRID})
            self._elo[key] = walk_forward(
                self.slices, self.seeds, EloConfig(), score_from_season=2021, league="eliteserien",
                shots=self.shots, values=self.values, stakes=self.stakes, playoffs=self.playoffs,
                config_for=lambda lg, season: swept if season >= BOUNDARY_SEASON else era_config(season, EloConfig()),
            )
        return self._elo[key]

    def xt(self, pen: float) -> dict:
        if pen not in self._xt:
            elo_mod.PENALTY_XG_WEIGHT = pen
            self._xt[pen] = T.scaled(self.xt_raw, self.elite, self.shots)
        return self._xt[pen]

    def score(self, p: dict) -> tuple[float, float, Scorecard]:
        key = tuple(sorted(p.items()))
        if key in self.cache:
            return self.cache[key]
        elo = self.elo_card(p)
        elo_mod.PENALTY_XG_WEIGHT = p["pen"]
        cfg = replace(ADConfig(), **{k: p[f"ad.{k}"] for k in AD_GRID})
        ad = T.BlendAD(config=cfg, divisions=self.divisions, shots=dict(self.shots), values=dict(self.values),
                       reds=dict(self.reds), stat=self.xt(p["pen"]) if p["xt"] else {}, w=p["xt"])
        card = Scorecard(name="retune")
        for match in self.order:
            pred = elo.predictions.get(match.match_id)
            if pred and (match.match_id in self.h1 or match.match_id in self.h2):
                (rates,) = goal_rates([pred[0]], ad, match, [self.stakes.get(match.match_id, 0.0)])
                weight = gap_blend_weight(pred[0].rating_gap, cfg.blend_gamma, base=p["blend"])
                odds = blend_outcomes(pred[0], score_grid(*rates, cfg.rho), weight=weight)
                card.observe(odds, outcome_of(match), match.match_id)
            ad.observe(match)
        self.runs += 1
        out = (restrict(card, self.h1).log_loss, restrict(card, self.h2).log_loss, card)
        self.cache[key] = out
        return out

    def descend(self, half: int, with_xt: bool, log) -> dict:
        p = dict(SHIPPED)
        names = [n for n in GRIDS if with_xt or n != "xt"]
        best = self.score(p)[half]
        for sweep in range(4):
            moved = False
            for name in names:
                for v in GRIDS[name]:
                    if v == p[name]:
                        continue
                    q = {**p, name: v}
                    ll = self.score(q)[half]
                    if ll < best - 1e-7:
                        best, p, moved = ll, q, True
            log(f"   pass {sweep + 1}: train LL {best:.5f}  ({self.runs} runs)")
            if not moved:
                break
        return p


def main() -> None:
    lines: list[str] = []

    def log(s: str) -> None:
        print(s, flush=True)
        lines.append(s)

    t0 = time.time()
    h = Harness()
    base = h.score(SHIPPED)
    log(f"halves n = {len(h.h1)} / {len(h.h2)}; shipped LL {base[0]:.5f} / {base[1]:.5f}")
    # Every knob must move the score, or it is not wired.
    for name, grid in GRIDS.items():
        far = max(grid, key=lambda v: abs(v - SHIPPED[name]))
        q = {**SHIPPED, name: far}
        moved = h.score(q)[0] != base[0] or h.score(q)[1] != base[1]
        if not moved:
            log(f"  DEAD KNOB: {name} at {far} leaves the score unchanged")
    picks = {}
    for with_xt in (False, True):
        for half in (0, 1):
            log(f"\n-- tune on {'2021-23' if half == 0 else '2024-26'}, {'with' if with_xt else 'without'} xT --")
            picks[(half, with_xt)] = h.descend(half, with_xt, log)
    log("\n== picks ==")
    log(f"{'knob':28s} {'shipped':>8s} | {'no xT 21-23':>11s} {'no xT 24-26':>11s} | {'xT 21-23':>9s} {'xT 24-26':>9s}")
    for name in GRIDS:
        row = [picks[(hh, x)][name] for x in (False, True) for hh in (0, 1)]
        mark = " " if all(r == SHIPPED[name] for r in row) else "*"
        log(f"{mark}{name:27s} {SHIPPED[name]:>8} | {row[0]:>11} {row[1]:>11} | {row[2]:>9} {row[3]:>9}")
    log("\n== out of sample: tuned on one half, scored on the other, against shipped ==")
    base_card = base[2]
    for with_xt in (False, True):
        joined = Scorecard(name="oos")
        for half, ids in ((0, h.h2), (1, h.h1)):
            card = h.score(picks[(half, with_xt)])[2]
            for mid, (pr, o) in card.predictions.items():
                if mid in ids:
                    joined.observe(pr, o, mid)
        label = "with xT   " if with_xt else "without xT"
        for name, ids in (("2024-26 (tuned 21-23)", h.h2), ("2021-23 (tuned 24-26)", h.h1), ("joined", h.h1 | h.h2)):
            d = T.deltas(joined, base_card, ids)
            log(f"  {label} {name:22s} {T.fmt(d)}")
    log("\n== in sample (tuned and scored on the same half; optimistic) ==")
    for with_xt in (False, True):
        for half, ids in ((0, h.h1), (1, h.h2)):
            d = T.deltas(h.score(picks[(half, with_xt)])[2], base_card, ids)
            log(f"  {'with' if with_xt else 'no'} xT, half {half + 1}: {T.fmt(d)}")
    log(f"\n{h.runs} runs, {round((time.time() - t0) / 60, 1)} min")
    out = Path("experiments/improvements/out/full_retune.txt")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
