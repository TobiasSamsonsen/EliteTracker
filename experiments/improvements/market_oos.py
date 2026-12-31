"""The model built each winter from what was known then: refit, predict, and prove no leak (protocol: market_oos.md).

    PYTHONPATH=src python experiments/improvements/market_oos.py identity              # this engine = the shipped model
    PYTHONPATH=src python experiments/improvements/market_oos.py fit full 2021 2026     # constants per season, past only
    PYTHONPATH=src python experiments/improvements/market_oos.py predict full core      # odds per season, written and hashed
    PYTHONPATH=src python experiments/improvements/market_oos.py scramble 2021 2026     # the leak test

Scoring against the bookmakers is `market_oos_score.py`: nothing here can open a file of odds (`no_odds`).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import sys
import time
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from elitetracker import pipeline
from elitetracker.model import lineup, stakes
from elitetracker.model.career import SeasonSlice, relegated_values, team_ids
from elitetracker.model.elo import actual_score, xg_implied_score
from elitetracker.model.initial_ratings import SeedingConfig, initial_ratings
from elitetracker.normalize.matches import Match, on_pitch
from elitetracker.normalize.standings import load_standings
from elitetracker.normalize.surfaces import surface_edge

OUT = Path("experiments/improvements/out/market_oos")
WORKERS = int(os.environ.get("WORKERS", 12))
FIT_FROM = 2016
LEAGUE_ROWS, XT_MIN = 240, 60


def no_odds() -> None:
    """Rule 4: from here on this process cannot open a file of odds."""
    def hook(event, args):
        if event == "open" and isinstance(args[0], (str, bytes, Path)):
            name = Path(str(args[0])).name.lower()
            if name.endswith((".json", ".csv", ".npz")) and ("odds" in name or "football-data" in name):
                raise PermissionError(f"odds are out of bounds here: {name}")
    sys.addaudithook(hook)


# ------------------------------------------------------------------ data ----

@dataclass
class World:
    """Everything the model may read. `before` and `through` drop the rest physically."""
    slices: list
    standings: tuple
    shots: dict
    threat: dict
    reds: dict
    values: dict
    playoffs: dict
    lineups: dict
    cuts: dict

    def _keep(self, last: int) -> "World":
        slices = [s for s in self.slices if s.season <= last]
        playoffs = {s: g for s, g in self.playoffs.items() if s <= last}
        ids = {m.match_id for s in slices for m in s.matches} | {m.match_id for g in playoffs.values() for m in g}
        cut = lambda table: {k: v for k, v in table.items() if k in ids}
        return World(slices, self.standings, cut(self.shots), cut(self.threat), cut(self.reds),
                     {s: v for s, v in self.values.items() if s <= last}, playoffs, cut(self.lineups),
                     {k: v for k, v in self.cuts.items() if k[1] <= last})

    def before(self, season: int) -> "World":
        return self._keep(season - 1)

    def through(self, season: int) -> "World":
        return self._keep(season)

    def digest(self) -> str:
        text = repr([(s.league, s.season, s.matches) for s in self.slices]) + repr(self.standings) + "".join(
            repr(sorted(t.items(), key=lambda kv: str(kv[0])))
            for t in (self.shots, self.threat, self.reds, self.values, self.playoffs, self.lineups, self.cuts))
        return hashlib.sha256(text.encode()).hexdigest()

    def scrambled(self, day: str, seed: int, known_values: int) -> "World":
        """Noise for every result, xG, xT, red card, rating and play-off from `day` on, every line-up after it (the
        day's own elevens are known at kick-off: only what the players then did is noise), and every squad value of a
        season after `known_values`."""
        rng = random.Random(seed)
        goals = lambda: rng.choice((0, 0, 1, 1, 2, 3, 6))
        late = {m.match_id: m.date for s in self.slices for m in s.matches if m.date >= day}
        late |= {m.match_id: m.date for g in self.playoffs.values() for m in g if m.date >= day}
        new = lambda m: replace(m, home_goals=goals(), away_goals=goals()) if m.match_id in late and m.played else m

        def side(data, own_day):
            if not data:
                return data
            rows = {}
            for part in ("starters", "subs"):
                rows[part] = [r if not r else [r[0] if own_day and part == "starters" else f"noise{rng.random()}",
                                               *r[1:4], rng.uniform(4, 10), rng.randint(1, 90), *r[6:]]
                              for r in data.get(part) or []]
            return {**data, **rows}

        lineups = {k: v if k not in late else {**v, **{s: side(v.get(s), late[k] == day) for s in ("home", "away")}}
                   for k, v in self.lineups.items()}
        return World([replace(s, matches=[new(m) for m in s.matches]) for s in self.slices], self.standings,
                     {k: v if k not in late else tuple(rng.uniform(0.05, 5) for _ in v) for k, v in self.shots.items()},
                     {k: v if k not in late else (rng.uniform(0, 5), rng.uniform(0, 5)) for k, v in self.threat.items()},
                     {**{k: v for k, v in self.reds.items() if k not in late}, **{k: rng.uniform(-1, 1) for k in late}},
                     {s: v if s <= known_values else {t: rng.uniform(1e6, 1e8) for t in v} for s, v in self.values.items()},
                     {s: [new(m) for m in g] for s, g in self.playoffs.items()}, lineups, self.cuts)


def load_world() -> World:
    root = pipeline.NORMALIZED_DIR
    slices = [replace(s, matches=[m for m in s.matches if m.played]) for s in pipeline.load_slices() if s.season <= 2026]
    return World(slices, tuple(load_standings(root / f"{lg}_2014_standings.json") for lg in ("eliteserien", "obosligaen")),
                 pipeline.shot_table(), pipeline.threat_table(), pipeline.red_table(), pipeline.market_values(),
                 pipeline.playoff_played(), pipeline.lineup_history(),
                 {(s.league, s.season): pipeline.stakes_lines(s.league, s.season, s.matches) for s in slices})


# ------------------------------------------------------------- the engine ----

class Engine:
    """One world replayed at any constants. Elo and goals passes store what stood before each day (rule 3)."""

    def __init__(self, world: World, *, vlag: int = 2, shipped: bool = False, leak: str = "") -> None:
        self.world, self.vlag, self.shipped, self.leak = world, vlag, shipped, leak
        league_of = {m.match_id: s.league for s in world.slices for m in s.matches}
        games = [(m, s.season, s.league) for s in world.slices for m in s.matches]
        self.order = sorted(games, key=lambda g: Match.sort_key(g[0]))
        self.ids = [m.match_id for m, _, _ in self.order]
        self.at = {mid: i for i, mid in enumerate(self.ids)}
        self.season = np.array([s for _, s, _ in self.order])
        self.league = np.array([lg for _, _, lg in self.order])
        self.date = np.array([m.date for m, _, _ in self.order])
        self.y = np.array([-1 if (p := on_pitch(m)) is None else 0 if p.home_goals > p.away_goals else
                           1 if p.home_goals == p.away_goals else 2 for m, _, _ in self.order])
        self.mismatch = np.array([lg == "eliteserien" and surface_edge(*team_ids(m), m.date, 1.0) > 0
                                  for m, _, lg in self.order], dtype=float)
        self.teams: dict = defaultdict(lambda: defaultdict(list))
        for s in world.slices:
            seen = set()
            for m in s.matches:
                for t in team_ids(m):
                    if t not in seen:
                        seen.add(t)
                        self.teams[s.season][s.league].append(t)
        # Each season's days: [[(index or -1 for a play-off, home, away, pitch goals or None, match id), ...], ...]
        self.days: dict[int, list] = {}
        for season in sorted(self.teams):
            rows = [g[0] for g in self.order if g[1] == season] + list(world.playoffs.get(season, []))
            by_day: dict[str, list] = defaultdict(list)
            for m in sorted(rows, key=Match.sort_key):
                pitch = on_pitch(m)
                by_day[m.date].append((self.at.get(m.match_id, -1), *team_ids(m),
                                       pitch and (pitch.home_goals, pitch.away_goals), m.match_id))
            self.days[season] = [by_day[d] for d in sorted(by_day)]
        self._cache: dict = {}

    def _cached(self, key, make):
        if key not in self._cache:
            if len(self._cache) > 4000:
                self._cache.clear()
            self._cache[key] = make()
        return self._cache[key]

    def xg(self, mid: str, pen: float):
        v = self.world.shots.get(mid)
        if not v or len(v) < 2:
            return None
        if len(v) >= 6:
            return v[4] + pen * (v[0] - v[4]), v[5] + pen * (v[1] - v[5])
        return v[0], v[1]

    def _xg_score(self, pen: float, smooth: float) -> dict:
        def make():
            out = {}
            for mid in self.world.shots:
                pair = self.xg(mid, pen)
                if pair:
                    r = math.log((pair[0] + smooth) / (pair[1] + smooth))
                    out[mid] = (xg_implied_score(*pair), math.copysign(math.log(1 + abs(r)), r))
            return out
        return self._cached(("xgs", pen, smooth), make)

    # -- Elo -------------------------------------------------------------
    def elo(self, p: dict) -> tuple[np.ndarray, np.ndarray]:
        names = ("k", "k_xg", "home", "reg", "relreg", "relpull", "xg_alpha", "xg_margin", "xg_smooth", "pen_w",
                 "seed_spread", "seed_offset")
        return self._cached(("elo", *(p[n] for n in names)), lambda: self._elo(p))

    def _elo(self, p):
        half = p["seed_spread"] / 2
        ratings = {t: r.rating for t, r in initial_ratings(*self.world.standings, config=SeedingConfig(
            1500 + half, 1500 - half, p["seed_offset"])).items()}
        floor, home_adv = 1500 - half, p["home"]
        parts = self._xg_score(p["pen_w"], p["xg_smooth"])
        before_h, before_a = np.zeros(len(self.ids)), np.zeros(len(self.ids))
        previous: dict = {}
        first = min(self.teams)
        for season, leagues in sorted(self.teams.items()):
            if season != first:
                page = self.world.values.get(season - self.vlag, {})
                for lg, teams in leagues.items():
                    ids = [t for t in teams if t in ratings]
                    mean = sum(ratings[t] for t in ids) / len(ids)
                    down = relegated_values(lg, ids, previous, page)
                    for t in ids:
                        keep = p["relreg"] if t in down and p["relreg"] is not None else p["reg"]
                        goal = mean + (p["relpull"] * down[t] if t in down else 0.0)
                        ratings[t] = goal + keep * (ratings[t] - goal)
            previous = {t: lg for lg, teams in leagues.items() for t in teams}
            for day in self.days[season]:
                for _, h, a, _, _ in day:
                    ratings.setdefault(h, floor)
                    ratings.setdefault(a, floor)
                if self.leak != "result":
                    for i, h, a, _, _ in day:
                        if i >= 0:
                            before_h[i], before_a[i] = ratings[h], ratings[a]
                for i, h, a, goals, mid in day:
                    if goals is None:
                        if self.leak == "result" and i >= 0:
                            before_h[i], before_a[i] = ratings[h], ratings[a]
                        continue
                    expected = 1 / (1 + 10 ** ((ratings[a] - ratings[h] - home_adv) / 400))
                    scored, part = actual_score(*goals), parts.get(mid)
                    if self.shipped:
                        k, alpha = (30.0, 0.30) if season >= 2022 else (20.0, 0.45)
                    else:
                        k, alpha = p["k"] * (p["k_xg"] if part else 1.0), p["xg_alpha"]
                    if part and (alpha or p["xg_margin"]):
                        scored = (1 - alpha) * scored + alpha * part[0] + p["xg_margin"] * part[1]
                    change = k * (scored - expected)
                    ratings[h] += change
                    ratings[a] -= change
                    if self.leak == "result" and i >= 0:
                        before_h[i], before_a[i] = ratings[h], ratings[a]
        return before_h, before_a

    # -- goals model -----------------------------------------------------
    def goals(self, p: dict) -> tuple[np.ndarray, np.ndarray]:
        names = ("ak", "ak_xg", "ahome", "base", "cap", "areg", "areg_obos", "arelreg", "vpull", "vpull_obos", "divgap",
                 "newcomer", "alpha", "fin", "boost", "btau", "keep_w", "keep_n", "man", "xt", "pen_w")
        return self._cached(("goals", *(p[n] for n in names)), lambda: self._goals(p))

    def _goals(self, p):
        shots, threat, reds = self.world.shots, self.world.threat, self.world.reds
        base, ahome, cap, alpha, keep_w, keep_n = p["base"], p["ahome"], p["cap"], p["alpha"], p["keep_w"], p["keep_n"]
        use_fin = p["fin"] < 1.0
        attack, defence, finishing = {}, {}, {}
        season_goals, season_xg = {}, {}
        rows, league_rows, division = {}, {}, {}
        xg_sum = xt_sum = 0.0
        xt_n = 0
        home_side, away_side = np.zeros(len(self.ids)), np.zeros(len(self.ids))
        previous: dict = {}
        first = min(self.teams)

        def keeping(t):
            mine = rows.get(t)
            if not keep_w or not mine or len(mine[0]) < keep_n // 2:
                return 0.0
            ref = league_rows.get(division.get(t, ""))
            if not ref or min(mine[1], mine[2], ref[1], ref[2]) <= 1e-9:
                return 0.0
            return keep_w * (math.log(mine[2] / mine[1]) - math.log(ref[2] / ref[1]))

        def push(table, key, size, let_in, faced):
            entry = table.setdefault(key, [deque(), 0.0, 0.0])
            entry[0].append((let_in, faced))
            entry[1] += let_in
            entry[2] += faced
            if len(entry[0]) > size:
                old = entry[0].popleft()
                entry[1] -= old[0]
                entry[2] -= old[1]

        for season, leagues in sorted(self.teams.items()):
            if season != first and use_fin and season_xg:
                for t, g in season_goals.items():
                    if g > 0 and season_xg[t] > 0:
                        finishing[t] = math.log(g / season_xg[t])
                season_goals, season_xg = {}, {}
            page = self.world.values.get(season if self.leak == "values" else season - self.vlag, {})
            for lg, teams in leagues.items():
                known = [t for t in teams if t in attack]
                obos = lg == "obosligaen"
                reg = p["areg_obos"] if obos and p["areg_obos"] is not None else p["areg"]
                pull = p["vpull_obos"] if obos and p["vpull_obos"] is not None else p["vpull"]
                down = {t for t in known if previous.get(t) == "eliteserien"} if obos and season != first else set()
                down_reg = p["arelreg"] if p["arelreg"] is not None else reg
                if known and season != first:
                    for table in (attack, defence):
                        mean = sum(table[t] for t in known) / len(known)
                        for t in known:
                            table[t] = mean + (down_reg if t in down else reg) * (table[t] - mean)
                    fin = [t for t in teams if t in finishing]
                    if fin and use_fin:
                        mean = sum(finishing[t] for t in fin) / len(fin)
                        for t in fin:
                            finishing[t] = mean + p["fin"] * (finishing[t] - mean)
                for t in teams:
                    if t not in attack:
                        for table in (attack, defence):
                            table[t] = (sum(table[x] for x in known) / len(known) - p["newcomer"]) if known else \
                                (-p["divgap"] if obos else 0.0)
                        finishing.setdefault(t, 0.0)
                if known and season != first and pull:
                    logs = {t: math.log(page[t]) for t in teams if page.get(t)}
                    mean = sum(logs.values()) / len(logs) if logs else 0.0
                    for t, v in logs.items():
                        shift = (1 - (down_reg if t in down else reg)) * pull * (v - mean)
                        attack[t] += shift
                        defence[t] += shift
            previous = {t: lg for lg, teams in leagues.items() for t in teams}
            played: dict = {}
            for day in self.days[season]:
                day = [g for g in day if g[0] >= 0]
                batches = [[g] for g in day] if self.shipped else [day]
                for batch in batches:
                    for i, h, a, _, _ in batch:
                        home_side[i] = attack[h] - defence[a] + finishing.get(h, 0.0) - keeping(a)
                        away_side[i] = attack[a] - defence[h] + finishing.get(a, 0.0) - keeping(h)
                    for i, h, a, goals, mid in batch:
                        if goals is None:
                            continue
                        lam = math.exp(base + ahome + attack[h] - defence[a] + finishing.get(h, 0.0) - keeping(a))
                        mu = math.exp(base + attack[a] - defence[h] + finishing.get(a, 0.0) - keeping(h))
                        shot, k, obs_h, obs_a = shots.get(mid), p["ak"], float(goals[0]), float(goals[1])
                        xg = self.xg(mid, p["pen_w"]) if shot else None
                        if xg and alpha:
                            s, xt = xg, threat.get(mid)
                            if p["xt"] and xt and xt_n >= XT_MIN and xt_sum > 0:
                                scale = p["xt"] * xg_sum / xt_sum
                                s = ((1 - p["xt"]) * xg[0] + scale * xt[0], (1 - p["xt"]) * xg[1] + scale * xt[1])
                            obs_h, obs_a = (1 - alpha) * obs_h + alpha * s[0], (1 - alpha) * obs_a + alpha * s[1]
                            k *= p["ak_xg"]
                        f = reds.get(mid, 0.0)
                        if f and p["man"]:
                            shift = math.exp(p["man"] * f)
                            obs_h, obs_a = obs_h / shift, obs_a * shift
                        dh, da = max(-cap, min(cap, obs_h - lam)), max(-cap, min(cap, obs_a - mu))
                        kh = ka = k
                        if p["boost"]:
                            kh *= 1 + p["boost"] * math.exp(-played.get(h, 0) / p["btau"])
                            ka *= 1 + p["boost"] * math.exp(-played.get(a, 0) / p["btau"])
                        attack[h] += kh * dh
                        defence[a] -= ka * dh
                        attack[a] += ka * da
                        defence[h] -= kh * da
                        played[h], played[a] = played.get(h, 0) + 1, played.get(a, 0) + 1
                        if not shot:
                            continue
                        if threat.get(mid):
                            xg_sum += xg[0] + xg[1]
                            xt_sum += sum(threat[mid])
                            xt_n += 1
                        for t, g, x in ((h, goals[0], shot[0]), (a, goals[1], shot[1])):
                            season_goals[t] = season_goals.get(t, 0.0) + g
                            season_xg[t] = season_xg.get(t, 0.0) + x
                            division[t] = previous[t]
                        if len(shot) >= 4:
                            for t, let_in, faced in ((h, goals[1], shot[3]), (a, goals[0], shot[2])):
                                push(rows, t, keep_n, let_in, faced)
                                push(league_rows, previous[h], LEAGUE_ROWS, let_in, faced)
        return home_side, away_side

    # -- what moves the prediction only ----------------------------------
    def stakes_gap(self, tau: float, boost: float) -> np.ndarray:
        def make():
            out = np.zeros(len(self.ids))
            old = stakes.STAKES_TAU, stakes.STAKES_LAST_BOOST
            stakes.STAKES_TAU, stakes.STAKES_LAST_BOOST = tau, boost
            try:
                for s in self.world.slices:
                    for mid, gap in stakes.season_gaps(s.matches, self.world.cuts[(s.league, s.season)]).items():
                        out[self.at[mid]] = gap
            finally:
                stakes.STAKES_TAU, stakes.STAKES_LAST_BOOST = old
            return out
        return self._cached(("stakes", tau, boost), make)

    def lineup_gap(self, xi: float, load: float, prior: float) -> tuple[np.ndarray, np.ndarray]:
        """The two sides' difference in missing regulars and in rating gap. A role's mean rating is what players in it
        had averaged by the day (FotMob's scale centres on 7), not 2026's."""
        def make():
            out = np.zeros((2, len(self.ids)))
            model = lineup.LineupModel(xi_half=xi, load_half=load, prior=prior)
            shipped_means, sums = lineup.ROLE_MEAN, {r: [7.0 * 50, 50.0] for r in lineup.ROLE_MEAN}
            by_day = defaultdict(list)
            for m, season, _ in self.order:
                if m.match_id in self.world.lineups:  # the shipped walk learns match by match within a day
                    by_day[(m.date, m.match_id if self.shipped else "")].append((season, m, self.world.lineups[m.match_id]))
            try:
                for day in sorted(by_day):
                    for season, m, sides in by_day[day]:
                        home, away = lineup.xi_of(sides.get("home")), lineup.xi_of(sides.get("away"))
                        if home and away:
                            fh = model.features(m.home_id, season, home)
                            fa = model.features(m.away_id, season, away)
                            if fh and fa:
                                out[:, self.at[m.match_id]] = fh["k"] - fa["k"], fh["gap"] - fa["gap"]
                    if not self.shipped:
                        lineup.ROLE_MEAN = {r: s / n for r, (s, n) in sums.items()}
                    for season, m, sides in by_day[day]:
                        model.observe(season, m.home_id, m.away_id, sides)
                        for side in ("home", "away"):
                            for r in ((sides.get(side) or {}).get("starters") or []):
                                if r and len(r) > 5 and isinstance(r[4], (int, float)):
                                    total = sums[lineup.role_of(r[2]) or "cm"]
                                    total[0] += r[4]
                                    total[1] += 1
            finally:
                lineup.ROLE_MEAN = shipped_means
            return out
        return self._cached(("lineup", xi, load, prior), make)

    def odds(self, p: dict, lineups: bool = True) -> np.ndarray:
        """Home, draw, away for every match, as `model.pricing` prices one."""
        shift = np.zeros(len(self.ids))
        if p["stakes"]:
            shift = shift + p["stakes"] * self.stakes_gap(p["stau"], p["sboost"])
        if lineups and self.world.lineups and (p["lu_reg"] or p["lu_gap"]):
            regulars, gap = self.lineup_gap(p["lu_xi"], p["lu_load"], p["lu_prior"])
            shift = shift + p["lu_reg"] * regulars + p["lu_gap"] * gap
        h, a = self.elo(p)
        diff = h - a + p["home"] + p["surface"] * self.mismatch + shift
        expected = 1 / (1 + 10 ** (-diff / 400))
        draw = np.minimum(p["draw_base"] * np.exp(-(diff / p["draw_scale"]) ** 2), 2 * np.minimum(expected, 1 - expected))
        elo = np.stack([expected - draw / 2, draw, 1 - expected - draw / 2], axis=1)
        hs, as_ = self.goals(p)
        lam = np.exp(p["base"] + p["ahome"] + p["spread"] * hs + p["goal_ratio"] * shift)
        mu = np.exp(p["base"] + p["spread"] * as_ - p["goal_ratio"] * shift)
        own = grid_odds(lam, mu, p["rho"])
        raw = np.maximum(elo, 1e-12) ** p["w"] * own ** (1 - p["w"])
        return raw / raw.sum(axis=1, keepdims=True)


_FACT = np.array([math.factorial(i) for i in range(9)], dtype=float)


def grid_odds(lam: np.ndarray, mu: np.ndarray, rho: float) -> np.ndarray:
    i = np.arange(9)
    ph = np.exp(-lam)[:, None] * lam[:, None] ** i / _FACT
    pa = np.exp(-mu)[:, None] * mu[:, None] ** i / _FACT
    below = np.concatenate([np.zeros((len(lam), 1)), np.cumsum(pa, axis=1)[:, :-1]], axis=1)
    home, draw, total = (ph * below).sum(1), (ph * pa).sum(1), ph.sum(1) * pa.sum(1)
    away = total - home - draw
    p00, p01, p10, p11 = ph[:, 0] * pa[:, 0], ph[:, 0] * pa[:, 1], ph[:, 1] * pa[:, 0], ph[:, 1] * pa[:, 1]
    tau = lambda t: np.maximum(t, 0.0) - 1.0
    draw = draw + p00 * tau(1 - lam * mu * rho) + p11 * tau(np.full_like(lam, 1 - rho))
    home, away = home + p10 * tau(1 + mu * rho), away + p01 * tau(1 + lam * rho)
    out = np.stack([home, draw, away], axis=1)
    return out / out.sum(axis=1, keepdims=True)


# ---------------------------------------------------------------- the fit ----
# name: (values, first start, second start, the value that costs nothing or FREE, in arm core, only matters when)
FREE = "free"
SPACE = {
    "k": ((8, 12, 16, 20, 25, 30, 36, 44, 54), 20, 25, FREE, True, None),
    "k_xg": ((0.7, 1, 1.4, 2, 2.8), 1, 1.4, 1, True, None),
    "home": ((20, 40, 50, 60, 70, 80, 100, 120), 100, 80, FREE, True, None),
    "draw_base": ((.20, .22, .24, .26, .28, .30, .32), .28, .24, FREE, True, None),
    "draw_scale": ((200, 250, 300, 375, 450, 600, 900), 450, 300, FREE, True, None),
    "reg": ((1, .95, .9, .85, .8, .7, .6), 1, .8, 1, True, None),
    "relreg": ((None, .3, .5, .7, .9), None, .7, None, False, None),
    "relpull": ((0, 25, 50, 75, 100, 150), 0, 50, 0, False, None),
    "xg_alpha": ((0, .15, .3, .45, .6, .8, 1), 0, .6, 0, True, None),
    "xg_margin": ((0, .04, .08, .12, .16, .24, .35), 0, .08, 0, False, None),
    "xg_smooth": ((.1, .25, .5, 1), .5, .5, FREE, False, "xg_margin"),
    "pen_w": ((0, .5, 1, 1.5, 2), 1, 1, 1, False, None),
    "seed_spread": ((200, 300, 400, 500, 600), 400, 300, FREE, True, None),
    "seed_offset": ((4, 8, 12, 16), 8, 8, FREE, True, None),
    "ak": ((.005, .01, .015, .02, .03, .04, .06), .02, .03, FREE, True, None),
    "ak_xg": ((1, 1.5, 2, 3, 4, 6), 1, 2, 1, True, None),
    "ahome": ((.1, .15, .2, .25, .3, .35), .25, .3, FREE, True, None),
    "base": ((.25, .28, .31, .34, .37, .40, .43), .34, .31, FREE, True, None),
    "cap": ((8, 4, 3, 2), 8, 8, 8, False, None),
    "areg": ((1, .95, .9, .85, .8, .7, .6), 1, .8, 1, True, None),
    "areg_obos": ((None, .6, .7, .8, .9), None, None, None, False, None),
    "arelreg": ((None, .3, .5, .7, .9), None, .7, None, False, None),
    "vpull": ((0, .1, .2, .3, .45, .6), 0, .3, 0, False, None),
    "vpull_obos": ((None, 0, .1, .2, .3, .45, .6), None, None, None, False, None),
    "divgap": ((0, .1, .2, .3, .4), .2, .3, FREE, True, None),
    "newcomer": ((0, .08, .16, .24, .32), .08, .16, FREE, True, None),
    "rho": ((-.15, -.1, -.05, 0, .05), 0, 0, 0, True, None),
    "alpha": ((0, .25, .5, .65, .8, .9, 1), 0, .65, 0, True, None),
    "fin": ((1, .85, .7, .5, .3, 0), 1, .5, 1, False, None),
    "spread": ((.9, 1, 1.05, 1.1, 1.15, 1.2, 1.3), 1, 1.05, 1, False, None),
    "boost": ((0, .25, .5, 1, 1.5), 0, 1, 0, False, None),
    "btau": ((2, 3, 5, 8), 5, 5, FREE, False, "boost"),
    "keep_w": ((0, .25, .5, .75, 1), 0, .5, 0, False, None),
    "keep_n": ((20, 30, 45, 60), 30, 30, FREE, False, "keep_w"),
    "man": ((0, .15, .25, .4, .6), 0, .15, 0, False, None),
    "xt": ((0, .15, .3, .5, .7), 0, .15, 0, False, None),
    "w": (tuple(i / 10 for i in range(11)), .5, .5, FREE, True, None),
    "surface": ((0, 10, 20, 30, 45, 60), 0, 10, 0, False, None),
    "stakes": ((0, 15, 30, 45, 60, 80), 0, 45, 0, False, None),
    "sboost": ((1, 1.5, 2, 3), 1, 1, 1, False, "stakes"),
    "stau": ((.5, 1, 2), 1, 1, FREE, False, "stakes"),
    "lu_reg": ((0, 3, 6, 9, 12, 16), 0, 3, 0, False, None),
    "lu_gap": ((0, 5, 10, 15, 22, 30), 0, 5, 0, False, None),
    "lu_xi": ((3, 6, 12), 6, 6, FREE, False, "lu_reg lu_gap"),
    "lu_load": ((6, 12, 24), 12, 12, FREE, False, "lu_reg lu_gap"),
    "lu_prior": ((450, 900, 1800), 900, 900, FREE, False, "lu_gap"),
    "goal_ratio": ((1 / 900, 1 / 600, 1 / 400), 1 / 400, 1 / 400, FREE, False, "stakes lu_reg lu_gap"),
}
# v9.1 in this engine's terms, for `identity` only; the fit never reads it.
SHIPPED = dict(k=20, k_xg=1, home=60, draw_base=.26, draw_scale=375, reg=.88, relreg=.5, relpull=75, xg_alpha=.45,
               xg_margin=.12, xg_smooth=.25, pen_w=1.5, seed_spread=340, seed_offset=14, ak=.015, ak_xg=.05 / .015,
               ahome=.22, base=.37, cap=4, areg=.88, areg_obos=.75, arelreg=.5, vpull=.2, vpull_obos=.3, divgap=.25,
               newcomer=.15, rho=-.05, alpha=.9, fin=.7, spread=1.1, boost=.5, btau=3, keep_w=.75, keep_n=45, man=.25,
               xt=.3, w=.25, surface=20, stakes=31, sboost=2.33, stau=.8, lu_reg=7.8, lu_gap=12.9, lu_xi=8, lu_load=16,
               lu_prior=696, goal_ratio=.0517 / 31)


def penalty(p: dict) -> int:
    return sum(p[n] != s[3] for n, s in SPACE.items() if s[3] != FREE and (not s[5] or any(p[x] for x in s[5].split())))


def fit_one(job: tuple) -> dict:
    """The constants for `season`, from seasons before it alone. Coordinate descent over SPACE."""
    arm, season, start, vlag = job
    no_odds()
    began = time.time()
    world = load_world().before(season)
    assert max(s.season for s in world.slices) == season - 1
    engine = Engine(world, vlag=vlag)
    keep = (engine.season >= FIT_FROM) & (engine.y >= 0)
    if arm == "es":
        keep &= engine.league == "eliteserien"
    rows, y = np.nonzero(keep)[0], engine.y[keep]
    weight = 0.5 ** ((season - 1 - engine.season[rows]) / 2) if arm == "late" else np.ones(len(rows))
    price = 4 if arm == "strict" else 1

    def cost(p):
        return -(weight * np.log(engine.odds(p)[rows, y])).sum() + price * penalty(p)

    free = [n for n, s in SPACE.items() if arm != "core" or s[4]]
    p = {n: s[start if n in free else 1] for n, s in SPACE.items()}
    best = cost(p)
    for sweep in range(12):
        moved = False
        for name in free:
            needs = SPACE[name][5]
            if needs and not any(p[x] for x in needs.split()):
                continue
            for value in SPACE[name][0]:
                if value != p[name] and (c := cost({**p, name: value})) < best - 1e-9:
                    best, p, moved = c, {**p, name: value}, True
        if not moved:
            break
    return {"arm": arm, "season": season, "start": start, "vlag": vlag, "cost": float(best), "n": len(rows),
            "log_loss": float((best - price * penalty(p)) / weight.sum()), "sweeps": sweep + 1, "world": world.digest(),
            "seconds": round(time.time() - began), "constants": p}


def cmd_fit(arm: str, first: int, last: int, vlag: int = 2) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = [(arm, s, start, vlag) for s in range(last, first - 1, -1) for start in (1, 2)]
    with ProcessPoolExecutor(min(WORKERS, len(jobs))) as pool:
        for r in pool.map(fit_one, jobs):
            tag = arm if vlag == 2 else f"{arm}-lag{vlag}"
            (OUT / f"fit_{tag}_{r['season']}_{r['start']}.json").write_text(json.dumps(r, indent=1))
            print(f"{tag} {r['season']} start {r['start']}: past log loss {r['log_loss']:.5f} (n {r['n']}), cost {r['cost']:.2f}, "
                  f"{penalty(r['constants'])} terms on, {r['sweeps']} sweeps, {r['seconds']} s", flush=True)


def constants(tag: str, season: int) -> dict:
    """The better of the two starts, by past log loss."""
    fits = [json.loads(f.read_text()) for f in sorted(OUT.glob(f"fit_{tag}_{season}_*.json"))]
    return min(fits, key=lambda r: r["cost"])


# Other ways to fit on the past, tried after the primary result was known (still blind to the season they price): a term must
# earn 4 instead of 1, Eliteserien alone, a season's weight halved every two years; "average" is the geometric mean of all eight fits.
STYLES = ("full", "strict", "es", "late")


def predict_season(job: tuple) -> dict:
    tag, season, lineups = job
    no_odds()
    if tag == "average":
        engine, logs = Engine(load_world().through(season)), 0.0
        for f in sorted(f for s in STYLES for f in OUT.glob(f"fit_{s}_{season}_*.json")):
            logs = logs + np.log(engine.odds(json.loads(f.read_text())["constants"], lineups=lineups))
        p = np.exp(logs / (2 * len(STYLES)))
        p /= p.sum(axis=1, keepdims=True)
        return {engine.ids[i]: [float(x) for x in p[i]] for i in np.nonzero((engine.season == season) & (engine.y >= 0))[0]}
    # "hindsight" is this engine fitted on every season, the ones it is scored on included: a leak on purpose, to size it.
    fit = constants("full", 2027) if tag == "hindsight" else constants(tag, season)
    engine = Engine(load_world().through(season), vlag=fit["vlag"])
    p = engine.odds(fit["constants"], lineups=lineups)
    return {engine.ids[i]: [float(x) for x in p[i]] for i in np.nonzero((engine.season == season) & (engine.y >= 0))[0]}


def cmd_predict(tags: list[str]) -> None:
    with ProcessPoolExecutor(WORKERS) as pool:
        for tag in tags:
            source = {"hindsight": "full", "average": "late"}.get(tag, tag)
            seasons = sorted({int(f.stem.split("_")[-2]) for f in OUT.glob(f"fit_{source}_*.json")} - {2027})
            for lineups, name in ((True, tag), (False, f"{tag}-early")):
                out: dict = {}
                for part in pool.map(predict_season, [(tag, s, lineups) for s in seasons]):
                    out |= part
                body = json.dumps(out, sort_keys=True).encode()
                (OUT / f"odds_free_{name}.pred").write_bytes(body)
                print(f"{name}: {len(out)} matches, sha256 {hashlib.sha256(body).hexdigest()[:16]}", flush=True)


# ------------------------------------------------------------- the proofs ----

def cmd_identity() -> None:
    """At v9.1's settings (its era switch, S-1 squad values, match by match) this engine is the shipped model."""
    from elitetracker.model.backtest import shipped_cards
    no_odds()
    slices = pipeline.load_slices()
    _, card = shipped_cards(slices, {t: s.rating for t, s in pipeline.seed_ratings().items()}, score_from_season=2015,
                            shots=pipeline.shot_table(), values=pipeline.market_values(), stakes=pipeline.prediction_shifts(),
                            playoffs=pipeline.playoff_played(), reds=pipeline.red_table(), threat=pipeline.threat_table())
    real = {mid: [p.home_win, p.draw, p.away_win] for mid, (p, _) in card.predictions.items()}
    engine = Engine(load_world(), vlag=1, shipped=True)
    mine = engine.odds(SHIPPED)
    gap = max(abs(np.array(real[mid]) - mine[i]).max() for i, mid in enumerate(engine.ids))
    print(f"engine against the shipped model: largest difference {gap:.1e} over {len(real)} matches")
    assert gap < 1e-9
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "odds_free_shipped.pred").write_text(json.dumps(real, sort_keys=True))


def scramble_one(job: tuple) -> tuple:
    tag, season, day, seed, leak = job
    no_odds()
    fit = constants(tag, season)
    known = season - fit["vlag"]
    world = load_world().through(season)
    a, b = Engine(world, vlag=fit["vlag"], leak=leak), Engine(world.scrambled(day, seed, known), vlag=fit["vlag"], leak=leak)
    pa, pb = a.odds(fit["constants"]), b.odds(fit["constants"])
    upto, after = a.date <= day, a.date > day
    return day, int((pa[upto] != pb[upto]).any(axis=1).sum()), int(upto.sum()), \
        float((pa[after] != pb[after]).any(axis=1).mean()) if after.any() else None


def cmd_scramble(first: int, last: int, tag: str = "full", per_season: int = 8) -> None:
    rng = random.Random(20261231)
    world = load_world()
    days = {s: sorted({m.date for x in world.slices if x.season == s for m in x.matches}) for s in range(first, last + 1)}
    jobs = [(tag, s, d, rng.randrange(10**9), "") for s in days for d in sorted(rng.sample(days[s][3:-1], per_season)) + [days[s][-1]]]
    planted = [(tag, last, days[last][len(days[last]) // 2], 1, leak) for leak in ("result", "values")]
    for s in range(first, last + 1):  # what the fit sees does not change either
        noisy = world.scrambled(f"{s}-01-01", s, s - 1).before(s)
        assert noisy.digest() == world.before(s).digest() == constants(tag, s)["world"], s
    print(f"fits {first}-{last}: input identical with every later season replaced by noise")
    with ProcessPoolExecutor(WORKERS) as pool:
        results = list(pool.map(scramble_one, jobs))
        caught = list(pool.map(scramble_one, planted))
    print(f"{len(jobs)} days: {sum(r[1] for r in results)} of {sum(r[2] for r in results)} odds up to the day changed; "
          f"odds after it that did: {np.mean([r[3] for r in results if r[3] is not None]):.0%}")
    for job, r in zip(planted, caught):
        print(f"planted leak '{job[4]}': {r[1]} of {r[2]} odds changed -> {'caught' if r[1] else 'MISSED'}")
    assert not any(r[1] for r in results) and all(r[1] for r in caught)


def cmd_export() -> None:
    """The odds the model page's section against the bookmakers is scored on (`research.track_record`): the test's own from
    2021 on, and those of the code and data as committed before each kick-off."""
    from elitetracker.model.elo import MODEL_VERSION
    from elitetracker.research import LEAK_FREE_PATH
    when = {m.match_id: (s.league, s.season) for s in pipeline.load_slices() for m in s.matches}
    first = {"eliteserien": 2021, "obosligaen": 2023}  # the test's first season; Norsk Tipping's first in OBOS-ligaen
    out = {"version": MODEL_VERSION}
    for key, name in (("odds", "full"), ("published", "published")):
        table = json.loads((OUT / f"odds_free_{name}.pred").read_text())
        out[key] = {i: [round(p, 5) for p in table[i]] for i in sorted(table) if when[i][1] >= first[when[i][0]]}
    LEAK_FREE_PATH.write_text(json.dumps(out, indent=0) + "\n", encoding="utf-8")
    print(f"{LEAK_FREE_PATH}: {len(out['odds'])} matches, {len(out['published'])} as committed")


if __name__ == "__main__":
    command, args = sys.argv[1], sys.argv[2:]
    if command == "identity":
        cmd_identity()
    elif command == "fit":
        cmd_fit(args[0], int(args[1]), int(args[2]), *(int(a) for a in args[3:]))
    elif command == "predict":
        cmd_predict(args)
    elif command == "export":
        cmd_export()
    elif command == "scramble":
        cmd_scramble(int(args[0]), int(args[1]), *args[2:])
