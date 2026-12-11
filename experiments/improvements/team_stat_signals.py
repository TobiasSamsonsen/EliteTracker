"""Team match stats as signals in the attack/defence (goals) model, each on its own.

Two ways in, both in the goals model only (the Elo ratings are untouched, so
their walk-forward odds are computed once and reused):

  O  observation blend: the goals model learns from
     (1 - alpha) * goals + alpha * [(1 - w) * xG + w * scale * stat]
  S  separate ratings: a second attack/defence pair per club learns from the
     scaled stat alone (from xG where the stat is missing, so it is warm when
     the stat starts), and adds beta * (attack2 - defence2) to each side's
     log rate at prediction time. Its learning never touches the main ratings.

`scale` is mean xG / mean stat over the matches before (at least 60), so the
stat is in goals units and nothing is read from the future.

Controls:
  O-shrink  the same blend toward each side's running mean xG (a constant):
            any gain there is variance reduction, not information.
  S-xg      the separate ratings learnt from xG itself: any gain there is a
            second, faster/slower copy of what the model already knows.
  perm      the best stat cell rerun with the stat shuffled across matches
            within each season (20 draws).

Weights are picked on one half and scored on the other (both ways).

Track P: PitchAPI team stats (data/match_extras.json), Eliteserien 2025-2026;
         scored on 2025 H2 (round >= 16) and 2026.
Track F: stats derived from fotmob's shot rows (data/raw/fotmob_match_extras.json,
         Eliteserien 2020-2026): shot count, shots on target, open-play xG,
         chances of xG >= 0.3; scored on 2021-2023 and 2024-2026.

Run: PYTHONPATH=src python experiments/improvements/team_stat_signals.py [P|F|all]
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

from elitetracker.model.attack_defence import ADConfig, AttackDefence, team_ids
from elitetracker.model.backtest import Scorecard, paired, restrict, walk_forward
from elitetracker.model.elo import EloConfig, model_xg
from elitetracker.model.pricing import match_odds
from elitetracker.model.probabilities import outcome_of
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import (
    NORMALIZED_DIR,
    load_slices,
    market_values,
    playoff_played,
    red_table,
    seed_ratings,
    shot_table,
    stakes_table,
)

MIN_SCALE_MATCHES = 60
WEIGHTS = (0.1, 0.2, 0.35, 0.5)
BLEND_WEIGHTS = (0.1, 0.2, 0.35, 0.5, 0.75, 1.0)

PITCH_STATS = {
    # name: (group, key) -- chance and threat counts only
    "xt": ("advanced", "xt"),
    "vaep_off": ("advanced", "vaep_off"),
    "pv": ("advanced", "pv"),
    "xag": ("advanced", "xag"),
    "sca": ("advanced", "sca"),
    "box_entries": ("advanced", "box_entries"),
    "passes_into_box": ("advanced", "passes_into_box"),
    "final_third_entries": ("advanced", "final_third_entries"),
    "big_chances": ("stats", "big_chances"),
    "shots_on_target": ("stats", "shots_on_target"),
    "shots_inside_box": ("stats", "shots_inside_box"),
    "touches_opp_box": ("stats", "touches_opp_box"),
}

OPEN_PLAY = {"RegularPlay", "FastBreak", "IndividualPlay"}


def pitch_tables() -> dict[str, dict[str, tuple[float, float]]]:
    ex = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]
    out: dict[str, dict[str, tuple[float, float]]] = {name: {} for name in PITCH_STATS}
    for mid, entry in ex.items():
        for name, (group, key) in PITCH_STATS.items():
            pair = (entry.get(group) or {}).get(key)
            if pair and pair[0] is not None and pair[1] is not None:
                out[name][mid] = (max(0.0, float(pair[0])), max(0.0, float(pair[1])))
    return out


def fotmob_tables() -> dict[str, dict[str, tuple[float, float]]]:
    fx = json.loads(Path("data/raw/fotmob_match_extras.json").read_text(encoding="utf-8"))
    out: dict[str, dict[str, tuple[float, float]]] = {"shots": {}, "sot": {}, "op_xg": {}, "chances03": {}}
    for mid, entry in fx.items():
        acc = {k: [0.0, 0.0] for k in out}
        for minute, side, xg, situation, own_goal, outcome in entry.get("shots") or []:
            if own_goal:
                continue
            s = int(side)
            acc["shots"][s] += 1
            if outcome in ("AttemptSaved", "Goal"):
                acc["sot"][s] += 1
            if situation in OPEN_PLAY:
                acc["op_xg"][s] += float(xg)
            if situation != "Penalty" and float(xg) >= 0.3:
                acc["chances03"][s] += 1
        if entry.get("shots"):
            for k in out:
                out[k][mid] = (acc[k][0], acc[k][1])
    return out


def scaled(table: dict[str, tuple[float, float]], matches: list[Match],
           shots: dict[str, tuple[float, ...]]) -> dict[str, tuple[float, float]]:
    """The stat in xG units, scale from earlier matches only."""
    out: dict[str, tuple[float, float]] = {}
    sum_xg = sum_stat = 0.0
    n = 0
    for m in matches:
        pair = table.get(m.match_id)
        xg = shots.get(m.match_id)
        if pair is None:
            continue
        if n >= MIN_SCALE_MATCHES and sum_stat > 0:
            k = sum_xg / sum_stat
            out[m.match_id] = (pair[0] * k, pair[1] * k)
        if xg:
            hx, ax = model_xg(xg)
            sum_xg += hx + ax
            sum_stat += pair[0] + pair[1]
            n += 1
    return out


def shrink_table(ids: set[str], matches: list[Match], shots: dict[str, tuple[float, ...]]) -> dict[str, tuple[float, float]]:
    """Control: each side's running mean xG (home and away apart) on `ids`."""
    out: dict[str, tuple[float, float]] = {}
    sums = [0.0, 0.0]
    n = 0
    for m in matches:
        xg = shots.get(m.match_id)
        if m.match_id in ids and n >= MIN_SCALE_MATCHES:
            out[m.match_id] = (sums[0] / n, sums[1] / n)
        if xg:
            hx, ax = model_xg(xg)
            sums[0] += hx
            sums[1] += ax
            n += 1
    return out


@dataclass
class BlendAD(AttackDefence):
    stat: dict[str, tuple[float, float]] = field(default_factory=dict)
    w: float = 0.0

    def _observed(self, match: Match) -> tuple[float, float, float]:
        home, away, k = super()._observed(match)
        s = self.stat.get(match.match_id)
        shots = self.shots.get(match.match_id)
        if not s or not shots or not self.w:
            return home, away, k
        a, w = self.config.alpha, self.w
        goals = (float(match.home_goals), float(match.away_goals))
        xg = model_xg(shots)
        return ((1 - a) * goals[0] + a * ((1 - w) * xg[0] + w * s[0]),
                (1 - a) * goals[1] + a * ((1 - w) * xg[1] + w * s[1]), k)


@dataclass
class SeparateAD(AttackDefence):
    stat: dict[str, tuple[float, float]] = field(default_factory=dict)
    beta: float = 0.0
    k2: float = 0.05
    att2: dict[str, float] = field(default_factory=dict)
    def2: dict[str, float] = field(default_factory=dict)
    _season2: int = 0

    def start_season(self, season: int) -> None:
        super().start_season(season)
        if season != self._season2:
            r = self.config.season_regression
            self.att2 = {t: v * r for t, v in self.att2.items()}
            self.def2 = {t: v * r for t, v in self.def2.items()}
            self._season2 = season

    def rates_at(self, home_id, away_id, on, at):
        self._ensure(on, home_id, away_id)
        cfg = self.config
        dh = self.beta * (self.att2.get(home_id, 0.0) - self.def2.get(away_id, 0.0))
        da = self.beta * (self.att2.get(away_id, 0.0) - self.def2.get(home_id, 0.0))
        out = []
        for lam, mu in super().rates_at(home_id, away_id, on, at):
            # the shift goes through `spread` like every other term of a side
            out.append((lam * pow(2.718281828459045, cfg.spread * dh), mu * pow(2.718281828459045, cfg.spread * da)))
        return out

    def observe(self, match: Match) -> None:
        home, away = team_ids(match)
        self._ensure(match.date, home, away)
        obs = self.stat.get(match.match_id)
        if obs is None and self.shots.get(match.match_id):
            obs = model_xg(self.shots[match.match_id])
        if obs is not None:
            cfg = self.config
            ah, dh = self.att2.get(home, 0.0), self.def2.get(home, 0.0)
            aa, da = self.att2.get(away, 0.0), self.def2.get(away, 0.0)
            from math import exp
            lam = exp(cfg.base + cfg.home + ah - da)
            mu = exp(cfg.base + aa - dh)
            sh = max(-cfg.cap, min(cfg.cap, obs[0] - lam))
            sa = max(-cfg.cap, min(cfg.cap, obs[1] - mu))
            self.att2[home] = ah + self.k2 * sh
            self.def2[away] = da - self.k2 * sh
            self.att2[away] = aa + self.k2 * sa
            self.def2[home] = dh - self.k2 * sa
        super().observe(match)


class Bench:
    def __init__(self) -> None:
        self.slices = load_slices(NORMALIZED_DIR)
        seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
        self.shots = shot_table(NORMALIZED_DIR)
        self.values = market_values(NORMALIZED_DIR)
        self.stakes = stakes_table(NORMALIZED_DIR)
        playoffs = playoff_played(NORMALIZED_DIR)
        self.reds = red_table(NORMALIZED_DIR)
        self.elo = walk_forward(self.slices, seeds, EloConfig(), score_from_season=2021, name="elo",
                                shots=self.shots, league="eliteserien", values=self.values,
                                stakes=self.stakes, playoffs=playoffs)
        self.order = sorted((m for s in self.slices for m in s.matches if m.played), key=Match.sort_key)
        self.elite = [m for s in self.slices if s.league == "eliteserien" for m in s.matches if m.played]
        self.elite.sort(key=Match.sort_key)
        self.base = self.run(AttackDefence, {})

    def run(self, cls, kwargs) -> Scorecard:
        divisions = {(s.season, t): s.league for s in self.slices for m in s.matches for t in team_ids(m)}
        ad = cls(config=ADConfig(), divisions=divisions, shots=dict(self.shots), values=dict(self.values),
                 reds=dict(self.reds), **kwargs)
        card = Scorecard(name=cls.__name__)
        for match in self.order:
            pred = self.elo.predictions.get(match.match_id)
            if pred:
                priced = match_odds(pred[0], ad, match, stakes=self.stakes.get(match.match_id, 0.0))
                card.observe(priced.odds, outcome_of(match), match.match_id)
            ad.observe(match)
        return card


def deltas(card: Scorecard, base: Scorecard, ids: set[str]) -> dict[str, tuple[float, float]]:
    a, b = restrict(card, ids), restrict(base, ids)
    return {metric: paired(a, b, metric)[1:] for metric in ("log_loss", "brier", "rps")}


def fmt(d: dict[str, tuple[float, float]]) -> str:
    ll, br, rp = d["log_loss"], d["brier"], d["rps"]
    return f"LL {ll[0]:+.5f} ({ll[1]:+.2f})  Br t {br[1]:+.2f}  RPS t {rp[1]:+.2f}"


def sweep(bench: Bench, label: str, cls, key: str, stat, halves: tuple[set[str], set[str]], log) -> tuple[float, dict]:
    """Every weight; the out-of-sample pick both ways. Returns (combined OOS Δ LL, cells)."""
    h1, h2 = halves
    grid = BLEND_WEIGHTS if key == "w" else WEIGHTS
    cells = {}
    for w in grid:
        card = bench.run(cls, {"stat": stat, key: w})
        cells[w] = card
    ll = {w: (restrict(c, h1).log_loss, restrict(c, h2).log_loss) for w, c in cells.items()}
    pick1 = min(grid, key=lambda w: ll[w][0])  # picked on half 1, scored on half 2
    pick2 = min(grid, key=lambda w: ll[w][1])
    d2 = deltas(cells[pick1], bench.base, h2)
    d1 = deltas(cells[pick2], bench.base, h1)
    # The out-of-sample predictions joined: each half scored at the other half's pick.
    joined = Scorecard(name="oos")
    for card, ids in ((cells[pick2], h1), (cells[pick1], h2)):
        for mid, (p, o) in card.predictions.items():
            if mid in ids:
                joined.observe(p, o, mid)
    dj = deltas(joined, bench.base, h1 | h2)
    inside = "  ".join(f"w{w}:{deltas(cells[w], bench.base, h1 | h2)['log_loss'][0]:+.5f}" for w in grid)
    log(f"  {label:24s} OOS h1@{pick2:<4} {fmt(d1)} | h2@{pick1:<4} {fmt(d2)} | joined {fmt(dj)}")
    log(f"  {'':24s} in-sample combined LL: {inside}")
    return dj["log_loss"][0], cells


def track(bench: Bench, name: str, tables: dict, halves, scope_ids: set[str], log) -> None:
    log(f"\n==== Track {name}: halves n = {len(halves[0])} / {len(halves[1])} ====")
    log(f"  baseline log loss: {restrict(bench.base, halves[0]).log_loss:.5f} / {restrict(bench.base, halves[1]).log_loss:.5f}")
    results = []
    shrink = shrink_table(scope_ids, bench.elite, bench.shots)
    log(" -- controls --")
    sweep(bench, "O-shrink (mean xG)", BlendAD, "w", shrink, halves, log)
    xg_table = {mid: model_xg(bench.shots[mid]) for mid in scope_ids if mid in bench.shots}
    sweep(bench, "S-xg (ratings from xG)", SeparateAD, "beta", xg_table, halves, log)
    for stat_name, table in tables.items():
        stat = scaled(table, bench.elite, bench.shots)
        log(f" -- {stat_name} ({len(stat)} matches scaled) --")
        dO, _ = sweep(bench, f"O {stat_name}", BlendAD, "w", stat, halves, log)
        dS, _ = sweep(bench, f"S {stat_name}", SeparateAD, "beta", stat, halves, log)
        results.append((min(dO, dS), stat_name, "O" if dO <= dS else "S", table))
    results.sort()
    best_d, best_name, best_var, best_table = results[0]
    log(f" -- permutation null for the best: {best_var} {best_name} (OOS {best_d:+.5f}) --")
    rng = random.Random(7)
    season_of = {m.match_id: m.date[:4] for m in bench.elite}
    null = []
    for i in range(20):
        by_season: dict[str, list[str]] = {}
        for mid in best_table:
            by_season.setdefault(season_of.get(mid, "?"), []).append(mid)
        shuffled = {}
        for mids in by_season.values():
            vals = [best_table[m] for m in mids]
            rng.shuffle(vals)
            shuffled.update(zip(mids, vals))
        stat = scaled(shuffled, bench.elite, bench.shots)
        cls, key = (BlendAD, "w") if best_var == "O" else (SeparateAD, "beta")
        d, _ = sweep(bench, f"perm {i}", cls, key, stat, halves, lambda *_: None)
        null.append(d)
    below = sum(1 for d in null if d <= best_d)
    log(f"  null OOS Δ: mean {statistics.fmean(null):+.5f}, sd {statistics.pstdev(null):.5f}, "
        f"min {min(null):+.5f}; {below}/20 at or below the real {best_d:+.5f}")


def main() -> int:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    out = Path("experiments/improvements/out")
    out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def log(s: str) -> None:
        print(s, flush=True)
        lines.append(s)

    bench = Bench()
    if which in ("P", "all"):
        ex = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]
        e2526 = [m for m in bench.elite if m.date[:4] in ("2025", "2026") and m.match_id in ex
                 and m.match_id in bench.elo.predictions]
        h1 = {m.match_id for m in e2526 if m.date < "2026" and (m.round or 0) >= 16}
        h2 = {m.match_id for m in e2526 if m.date >= "2026"}
        track(bench, "P (PitchAPI, 2025 H2 | 2026)", pitch_tables(), (h1, h2),
              {m.match_id for m in e2526}, log)
    if which in ("PL", "all"):
        ex = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]
        el = [m for m in bench.elite if m.match_id in ex and m.match_id in bench.elo.predictions]
        h1 = {m.match_id for m in el if "2021" <= m.date[:4] <= "2023"}
        h2 = {m.match_id for m in el if m.date[:4] >= "2024"}
        track(bench, "PL (PitchAPI 2021-26, 2021-23 | 2024-26)", pitch_tables(), (h1, h2),
              {m.match_id for m in bench.elite if m.match_id in ex}, log)
    if which in ("F", "all"):
        fx = json.loads(Path("data/raw/fotmob_match_extras.json").read_text(encoding="utf-8"))
        ef = [m for m in bench.elite if m.match_id in fx and m.match_id in bench.elo.predictions]
        h1 = {m.match_id for m in ef if "2021" <= m.date[:4] <= "2023"}
        h2 = {m.match_id for m in ef if m.date[:4] >= "2024"}
        track(bench, "F (fotmob shots, 2021-23 | 2024-26)", fotmob_tables(), (h1, h2),
              {m.match_id for m in bench.elite if m.match_id in fx}, log)
    (out / f"team_stat_signals_{which}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
