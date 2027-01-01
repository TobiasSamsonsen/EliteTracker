"""One row of features a match, from what was known at kick-off -> out/ml/features.npz. Protocol: features.md.

    PYTHONPATH=src python experiments/improvements/ml/features.py            # build
    PYTHONPATH=src python experiments/improvements/ml/features.py scramble   # the leak test
"""
from __future__ import annotations

import ast
import datetime as dt
import math
import random
import sys
import time
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from copy import copy
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))
import signals  # noqa: E402
from elitetracker import pipeline  # noqa: E402
from elitetracker.model import lineup as lu, stakes  # noqa: E402
from elitetracker.normalize.matches import on_pitch  # noqa: E402
from elitetracker.normalize.surfaces import is_grass  # noqa: E402

OUT = Path("experiments/improvements/out/ml")
W = (3, 8, 20, 50)                   # memories in matches (half-lives)
K = 1.5                              # matches of "average" every mean is shrunk with
ONLINE = ("res_points", "res_goals", "res_xg", "res_shots")
ES = "eliteserien"
NAN = float("nan")
STYLE = ("possession_pct", "ppda", "direct_speed", "field_tilt", "passes_per_sequence", "high_turnovers", "counterpress_5s", "long_balls",
         "aerials", "xg_set", "xg_fast", "headers", "shot_distance", "direct_attacks", "fouls", "box_entries")
STYLE_ALL = ("goals", "on_target", "accuracy", "yellow", "goals_first_half", "goals_late", "minutes_ahead", "shots")


def ground():
    text = (Path(__file__).parents[1] / "rank8_distance.py").read_text(encoding="utf-8")
    start = text.index("GROUND = {") + 9
    return ast.literal_eval(text[start:text.index("\n}\n", start) + 2])


GROUND = ground()


def km(a, b):
    if a not in GROUND or b not in GROUND:
        return NAN
    (la, lo), (lb, lp) = GROUND[a], GROUND[b]
    x = math.sin(math.radians(lb - la) / 2) ** 2 + math.cos(math.radians(la)) * math.cos(math.radians(lb)) * math.sin(math.radians(lp - lo) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def grass(team, date):
    try:
        return float(is_grass(team, date))
    except Exception:
        return NAN


day_of = lambda s: dt.date.fromisoformat(s[:10]).toordinal()


class Raw:
    def __init__(self):
        self.order, self.V, tables, _ = signals.extract()
        self.__dict__.update(tables)
        self.cuts = {(s.league, s.season): (s.matches, pipeline.stakes_lines(s.league, s.season, s.matches)) for s in pipeline.load_slices() if s.season <= 2026}

    def scrambled(self, day: str, seed: int, leak: str = "") -> "Raw":
        """Noise for all that happened from `day` on; the day's elevens, the fixtures and the referees stay (known at kick-off)."""
        rng, gen, new = random.Random(seed), np.random.default_rng(seed), copy(self)
        late = np.array([g[0].date >= day for g in self.order])
        goals = lambda: rng.choice((0, 0, 1, 1, 2, 3, 6))
        fake = {}
        for g, is_late in zip(self.order, late):
            if is_late:
                fake[g[0].match_id] = replace(g[0], home_goals=goals(), away_goals=goals())
        new.order = [(fake.get(m.match_id, m), s, lg) for m, s, lg in self.order]
        new.V = self.V.copy()
        noise = gen.permuted(self.V, axis=0)
        new.V[late] = np.where(np.isnan(self.V[late]), np.nan, np.nan_to_num(noise[late], nan=.5) + gen.normal(size=new.V[late].shape))
        when = {m.match_id: m.date for m, _, _ in self.order}

        def side(d, own_day):
            if not d:
                return d
            part = lambda rows, keep: [r if not r else [r[0] if keep else f"n{rng.random()}", r[1], r[2], r[3], rng.uniform(4, 10), rng.randint(1, 90), rng.randint(0, 2), rng.randint(0, 2),
                                                        rng.random(), rng.random(), rng.uniform(-1, 1), rng.uniform(-1, 1), {"c": (r[12] if len(r) > 12 else {}).get("c")}] for r in rows or []]
            return {**d, "coach": d.get("coach") if own_day else f"n{rng.randint(0, 40)}", "formation": d.get("formation") if own_day else rng.choice(("4-3-3", "3-5-2")),
                    "starters": part(d.get("starters"), own_day), "subs": part(d.get("subs"), own_day)}
        new.lineups = {k: v if when.get(k, "0") < day else {**v, **{s: side(v.get(s), when[k] == day) for s in ("home", "away")}} for k, v in self.lineups.items()}
        new.crowds = {k: v if when.get(k, "0") < day else [rng.randint(0, 20000), v[1]] for k, v in self.crowds.items()}
        new.other = {k: v if v["utc"][:10] < day else {**v, "score": f"{goals()} - {goals()}", "reason": rng.choice(("FT", "AET", "Pen"))} for k, v in self.other.items()}
        season = int(day[:4])
        new.values = {s: v if s <= season - 2 else {t: rng.uniform(1e6, 1e8) for t in v} for s, v in self.values.items()}
        new.cuts = {k: ([fake.get(m.match_id, m) for m in ms], cut) for k, (ms, cut) in self.cuts.items()}
        return new


class Row:
    """Named features of one match. tilt: home against away; level: about the match as a whole (draws, goals); both: either."""
    kinds: dict = {}

    def __init__(self):
        self.v = {}

    def put(self, family, name, value, kind="tilt"):
        Row.kinds.setdefault(name, (family, kind))
        self.v[name] = NAN if value is None else float(value)

    def pair(self, family, name, h, a, level=True):
        h, a = (NAN if x is None else float(x) for x in (h, a))
        self.put(family, name + "|d", h - a)
        if level:
            self.put(family, name + "|s", h + a, "level")


class Ewm:
    def __init__(self, half):
        self.half, self.n, self.d = half, 0.0, 0.0

    def add(self, x):
        if x is None or x != x:
            return
        f = 0.5 ** (1 / self.half)
        self.n, self.d = self.n * f + x, self.d * f + 1

    def get(self, k=K, prior=0.0, least=.5):
        return (self.n + k * prior) / (self.d + k) if self.d >= least else NAN


def build(raw: Raw, leak: str = ""):
    order, V = raw.order, raw.V
    names = signals.STATS + list(ONLINE)
    fam = [signals.FAMILY[k] for k in signals.STATS] + ["against expectation"] * len(ONLINE)
    at = {k: i for i, k in enumerate(names)}
    V = np.concatenate([V, np.full((len(V), len(ONLINE), 2), np.nan)], axis=1)
    N, S = len(order), len(names)
    teams = sorted({t for m, _, _ in order for t in (m.home_id, m.away_id)})
    ti = {t: i for i, t in enumerate(teams)}
    T, dec = len(teams), 0.5 ** (1 / np.array(W, float))
    num, den = np.zeros((T, S, 2, len(W))), np.zeros((T, S, 2, len(W)))
    sn, sd = np.zeros((T, S, 2)), np.zeros((T, S, 2))
    vn, vd = np.zeros((T, S, 2, 2)), np.zeros((T, S, 2, 2))
    ln, ld, hn = {d: np.zeros(S) for d in (0, 1)}, {d: np.zeros(S) for d in (0, 1)}, {d: np.zeros(S) for d in (0, 1)}
    wide = np.full((N, S * 2 * (len(W) + 2) + S * 2 * 2), np.nan, np.float32)
    league_mean = lambda d: np.where(ld[d] > 20, ln[d] / np.maximum(ld[d], 1e-9), np.nan)
    home_edge = lambda d: np.where(ld[d] > 20, hn[d] / np.maximum(ld[d], 1e-9), 0.0)

    # ratings, constants from the textbook and not tuned
    elo = {k: {} for k in ("10", "20", "40", "margin", "xg", "shots", "all")}
    pois = {k: {} for k in ("goals_slow", "goals_fast", "xg", "shots")}
    halves, kinds = (60, 180, 500), ("goals", "xg", "shots")
    A = {(k, h): np.zeros((T + 1, T + 1)) for k in kinds for h in halves}
    B = {(k, h): np.zeros(T + 1) for k in kinds for h in halves}
    ridge = {}
    last_day = None
    past = defaultdict(list)          # club -> its league matches: dict
    dates = defaultdict(list)         # club -> (day, comp, home?, km, extra time) of every match so far
    table, final, div_of, streak_div = {}, {}, {}, defaultdict(int)
    crowd = defaultdict(lambda: (Ewm(3), Ewm(15)))
    venue_of, surf = defaultdict(Counter), defaultdict(lambda: Ewm(5))
    h2h, h2h_at, h2h_goals, met, reverse = defaultdict(lambda: Ewm(3)), defaultdict(lambda: Ewm(3)), defaultdict(lambda: Ewm(3)), {}, {}
    ref = defaultdict(lambda: {k: Ewm(30) for k in ("home", "yellow", "pens", "goals", "draw", "fouls")})
    ref_team = defaultdict(lambda: Ewm(6))
    role = defaultdict(lambda: Ewm(12))
    var, env = defaultdict(lambda: Ewm(15)), {d: {k: Ewm(120) for k in ("home", "goals", "draw", "fav")} for d in (0, 1)}
    others = sorted(raw.other.values(), key=lambda o: o["utc"])
    nxt = defaultdict(list)           # fixtures are known ahead: (day, comp)
    for m, _, _ in order:
        for t in (m.home_id, m.away_id):
            nxt[t].append((day_of(m.date), "league"))
    for o in others:
        for t in (o["home"], o["away"]):
            nxt[t].append((day_of(o["utc"]), o["comp"]))
    for t in nxt:
        nxt[t].sort()
    gaps = {}
    for (lg, season), (ms, cut) in raw.cuts.items():
        gaps.update(stakes.season_gaps(ms, cut))
    people = People(raw)
    oi, rows, i, prev_season = 0, [], 0, None

    def start(t, d, table_, base=1500.0, low=1400.0, new=1350.0):
        if t not in table_:
            table_[t] = (low if d else base) if len(past) < 33 else new
        return table_[t]

    while i < N:
        j = i
        while j < N and order[j][0].date == order[i][0].date:
            j += 1
        today = day_of(order[i][0].date)
        season = order[i][1]
        if season != prev_season:
            if prev_season is not None:
                num *= .6; den *= .6; vn *= .6; vd *= .6
                for (d, s), tb in table.items():
                    if s == prev_season:
                        rank = sorted(tb, key=lambda t: (-tb[t][0], -tb[t][1], -tb[t][3]))
                        final[d, s] = {t: (k / max(1, len(rank) - 1), tb[t][0] / max(1, tb[t][2]), tb[t][1] / max(1, tb[t][2])) for k, t in enumerate(rank)}
            sn[:], sd[:] = 0, 0
            now = {t: int(lg != ES) for m, s, lg in order if s == season for t in (m.home_id, m.away_id)}
            for t, d in now.items():
                streak_div[t] = streak_div[t] + 1 if div_of.get(t) == d else 1
            moved = {t: (div_of.get(t), d) for t, d in now.items()}
            div_of.update(now)
            prev_season = season
        # cups and Europe before today
        while oi < len(others) and day_of(others[oi]["utc"]) < today:
            o = others[oi]; oi += 1
            if not o["finished"] or o["cancelled"] or " - " not in (o["score"] or ""):
                continue
            x, y = (int(z) for z in o["score"].split(" - "))
            h, a = o["home"], o["away"]
            low = 1250.0 if o["comp"] == "cup" else 1500.0
            eh, ea = (elo["all"].get(t, low) for t in (h, a))
            e = 1 / (1 + 10 ** ((ea - eh - 60) / 400))
            z = 1.0 if x > y else .5 if x == y else 0.0
            for t, sg in ((h, 1), (a, -1)):
                if t in elo["all"]:
                    elo["all"][t] += 20 * sg * (z - e)
                dates[t].append((day_of(o["utc"]), o["comp"], sg == 1, km(h, a) if sg == -1 else 0.0, o["reason"] not in ("FT", None)))
        if last_day is not None and today > last_day:
            for k, h in A:
                f = 0.5 ** ((today - last_day) / h)
                A[k, h] *= f; B[k, h] *= f
        last_day = today
        prior = np.array([(.35 if div_of.get(t) == 0 else -.35) for t in teams] + [.3])
        lam = np.diag([3.0] * T + [5.0])
        for key in A:
            ridge[key] = np.linalg.solve(A[key] + lam, B[key] + lam @ prior)
        if leak == "day":                                     # planted: the day's own matches are in the means that price them
            for q in range(i, j):
                for t, z in ((ti[order[q][0].home_id], 0), (ti[order[q][0].away_id], 1)):
                    num[t, :, 0, 0] += np.nan_to_num(V[q, :, z])

        val = num / (den + K); val[den < .5] = np.nan
        vv = vn / (vd + K); vv[vd < .5] = np.nan
        sv = np.where(sd >= 1, sn / (sd + K), np.nan)
        block = []
        for q in range(i, j):
            m, _, lg = order[q]
            h, a, d, hi, ai = m.home_id, m.away_id, int(lg != ES), ti[m.home_id], ti[m.away_id]
            r = Row()
            wide[q] = np.concatenate([(val[hi] - val[ai]).ravel(), (sv[hi] - sv[ai]).ravel(), (vv[hi, :, :, 0] - vv[ai, :, :, 1]).ravel(),
                                      (val[hi][:, :, [1, 3]] + val[ai][:, :, [1, 3]]).ravel()])
            # ---- ratings
            f = "ratings of other kinds"
            for k in elo:
                r.pair(f, "elo_" + k, start(h, d, elo[k]), start(a, d, elo[k]), level=k == "20")
            g20 = elo["20"][h] - elo["20"][a]
            r.put(f, "elo_cups", (elo["all"][h] - elo["all"][a]) - g20)
            for k in pois:
                p = pois[k]
                for t in (h, a):
                    p.setdefault(t, [(.1, .1) if d == 0 else (-.1, -.1), 0][0])
                r.put(f, f"pois_{k}|d", (p[h][0] + p[h][1]) - (p[a][0] + p[a][1]))
                r.put(f, f"pois_{k}|s", (p[h][0] - p[h][1]) + (p[a][0] - p[a][1]), "level")
            for (k, hl), s in ridge.items():
                r.put(f, f"ridge_{k}_{hl}", s[hi] - s[ai])
            gap = ridge["goals", 180][hi] - ridge["goals", 180][ai]
            r.put(f, "gap_abs", abs(gap + .3), "level")
            r.put(f, "gap_cubed", gap ** 3)
            f = "certainty and swings"
            r.pair(f, "matches_on_file", math.log1p(len(past[h])), math.log1p(len(past[a])))
            r.pair(f, "swings", var[h].get(), var[a].get())
            r.put(f, "swings_gap", (var[h].get() + var[a].get()) * gap)
            r.pair(f, "ridge_moves", ridge["goals", 60][hi] - ridge["goals", 500][hi], ridge["goals", 60][ai] - ridge["goals", 500][ai])
            r.pair(f, "xg_minus_goals", ridge["xg", 180][hi] - ridge["goals", 180][hi], ridge["xg", 180][ai] - ridge["goals", 180][ai])
            r.pair(f, "shots_minus_goals", ridge["shots", 180][hi] - ridge["goals", 180][hi], ridge["shots", 180][ai] - ridge["goals", 180][ai])
            # ---- runs
            f = "runs"
            for k, test in (("won", lambda z: z["gd"] > 0), ("unbeaten", lambda z: z["gd"] >= 0), ("lost", lambda z: z["gd"] < 0), ("winless", lambda z: z["gd"] <= 0),
                            ("scoreless", lambda z: z["gf"] == 0), ("clean", lambda z: z["ga"] == 0), ("drawn", lambda z: z["gd"] == 0)):
                run = []
                for t in (h, a):
                    c = 0
                    for z in reversed(past[t]):
                        if not test(z) or c > 14:
                            break
                        c += 1
                    run.append(math.log1p(c))
                r.pair(f, "run_" + k, *run)
            last = [past[t][-1] if past[t] else None for t in (h, a)]
            r.pair(f, "last_margin", *[z and max(-4, min(4, z["gd"])) for z in last])
            r.pair(f, "last_surprise", *[z and z["res"] for z in last])
            r.pair(f, "last_heavy_loss", *[z and z["gd"] <= -3 for z in last])
            r.pair(f, "last_big_win", *[z and z["gd"] >= 3 for z in last])
            r.pair(f, "last_red", *[z and z["red"] for z in last])
            f = "by kind of opponent"
            fav = g20 + 60 > 0
            r.put(f, "as_today", role[h, fav].get() - role[a, not fav].get())
            r.put(f, "as_favourite", role[h, True].get() - role[a, True].get())
            r.put(f, "as_underdog", role[h, False].get() - role[a, False].get())
            r.put(f, "role_split", (role[h, True].get() - role[h, False].get()) * (1 if fav else -1) + (role[a, True].get() - role[a, False].get()) * (1 if fav else -1))
            # ---- schedule
            f = "rest and schedule"
            info = []
            for t in (h, a):
                ds = [z for z in dates[t] if z[0] < today]
                before = ds[-1] if ds else None
                rest = min(28, today - before[0]) if before else NAN
                ahead = next(((x, c) for x, c in nxt[t] if x > today), None)
                info.append({"rest": rest, "rest_log": math.log(rest) if rest == rest and rest > 0 else NAN, "short": rest <= 3 if rest == rest else NAN, "long": rest >= 14 if rest == rest else NAN,
                             "in7": sum(today - z[0] <= 7 for z in ds[-12:]), "in14": sum(today - z[0] <= 14 for z in ds[-12:]), "in30": sum(today - z[0] <= 30 for z in ds[-14:]),
                             "after_cup": bool(before) and before[1] == "cup" and today - before[0] <= 5, "after_europe": bool(before) and before[1] not in ("cup", "league") and today - before[0] <= 5,
                             "after_extra_time": bool(before) and before[4] and today - before[0] <= 7, "km14": sum(z[3] for z in ds[-8:] if today - z[0] <= 14 and z[3] == z[3]) / 1000,
                             "away_run": next((k for k, z in enumerate(reversed(ds[-8:])) if z[2]), 8) if ds else NAN,
                             "next_in": min(21, ahead[0] - today) if ahead else NAN, "next_soon": bool(ahead) and ahead[0] - today <= 4, "next_cup": bool(ahead) and ahead[1] == "cup" and ahead[0] - today <= 5,
                             "next_europe": bool(ahead) and ahead[1] not in ("cup", "league") and ahead[0] - today <= 5, "in_europe": any(z[1] not in ("cup", "league") and today - z[0] <= 60 for z in ds[-25:])})
            for k in info[0]:
                r.pair(f if not k.startswith("next") else "what comes next", k, info[0][k], info[1][k])
            # ---- calendar: what it does to the home edge, the goals, the favourite
            left = [z for z in (30 - len([1 for p in past[t] if p["season"] == season]) for t in (h, a))]
            hour = float(m.time[:2]) + float(m.time[3:5]) / 60 if m.time else NAN
            wd = dt.date.fromordinal(today).weekday()
            yday = dt.date.fromordinal(today).timetuple().tm_yday
            context = {"month_spring": yday < 135, "month_summer": 160 < yday < 235, "month_autumn": yday > 270, "yday": yday / 365, "hour": hour, "evening": hour >= 19 if hour == hour else NAN,
                       "midweek": wd in (1, 2, 3), "friday": wd == 4, "saturday": wd == 5, "monday": wd == 0, "round": 30 - sum(left) / 2, "first_five": sum(left) / 2 > 25, "last_five": sum(left) / 2 <= 5,
                       "crowded_day": j - i, "holiday_restart": (info[0]["rest"] >= 18) if info[0]["rest"] == info[0]["rest"] else NAN}
            for k, v in context.items():
                r.put("calendar", k, v, "both")
            f = "travel and place"
            dist = km(h, a)
            lat = [GROUND[t][0] if t in GROUND else NAN for t in (h, a)]
            place = {"km": dist / 1000, "km_log": math.log(max(dist, 15) / 280) if dist == dist else NAN, "derby": dist < 35 if dist == dist else NAN, "far": dist > 700 if dist == dist else NAN,
                     "north_home": lat[0] > 66, "north_away": lat[1] > 66, "north_south": lat[0] - lat[1], "coast": (GROUND[h][1] < 7.5) if h in GROUND else NAN,
                     "winter_north": lat[0] > 66 and (yday < 120 or yday > 285)}
            for k, v in place.items():
                r.put(f, k, v, "both")
            f = "turf"
            gh, ga = grass(h, m.date), grass(a, m.date)
            turf = {"grass": gh, "mismatch": abs(gh - ga), "grass_team_on_plastic": (1 - gh) * ga, "plastic_team_on_grass": gh * (1 - ga)}
            r.pair(f, "used_to_it", *[1 - abs(surf[t].get(k=.5, prior=.5, least=0) - gh) for t in (h, a)], level=False)
            for k, v in turf.items():
                r.put(f, k, v, "both")
            f = "crowd and ground"
            c = raw.crowds.get(m.match_id)
            stadium = str(c[1]) if c else None
            cap = capacity(raw, stadium, season)
            fast, slow = (crowd[h][z].get(k=0) for z in (0, 1))
            r.put(f, "crowd_home", math.log(fast + 100) if fast == fast else NAN, "both")
            r.put(f, "crowd_trend", math.log((fast + 100) / (slow + 100)) if slow == slow else NAN, "both")
            r.put(f, "crowd_fill", fast / cap if cap and fast == fast else NAN, "both")
            r.put(f, "capacity", math.log(cap) if cap else NAN, "both")
            r.put(f, "crowd_gap", math.log(fast + 100) - math.log(crowd[a][0].get(k=0) + 100) if fast == fast and crowd[a][0].d else NAN)
            r.put(f, "no_crowd", "2020-06-01" <= m.date <= "2021-06-20", "both")
            r.put(f, "other_ground", venue_of[h].most_common(1)[0][0] != stadium if venue_of[h] and stadium else NAN, "both")
            r.put(f, "new_ground", math.log1p(venue_of[h][stadium]) if stadium else NAN, "both")
            # ---- table
            f = "table and season"
            tb = table.setdefault((d, season), {})
            ppg = [(tb[t][0] + 4) / (tb[t][2] + 3) if t in tb else NAN for t in (h, a)]
            r.pair(f, "ppg", *ppg)
            r.pair(f, "gd_a_match", *[tb[t][1] / (tb[t][2] + 3) if t in tb else NAN for t in (h, a)])
            ranked = sorted(tb, key=lambda t: (-tb[t][0], -tb[t][1], -tb[t][3])) if len(tb) >= 14 else []
            pos = [ranked.index(t) / 15 if t in ranked else NAN for t in (h, a)]
            r.pair(f, "place", *pos)
            r.pair(f, "bottom3", *[p > 12.5 / 15 if p == p else NAN for p in pos])
            r.pair(f, "top3", *[p < 2.5 / 15 if p == p else NAN for p in pos])
            r.put(f, "stakes", gaps.get(m.match_id, NAN))
            old = [final.get((d, season - 1), {}).get(t) or final.get((1 - d, season - 1), {}).get(t) for t in (h, a)]
            for k, name in enumerate(("last_place", "last_ppg", "last_gd")):
                r.pair(f, name, *[z and z[k] for z in old])
            r.pair(f, "against_last_year", *[ppg[z] - old[z][1] if old[z] and ppg[z] == ppg[z] else NAN for z in (0, 1)])
            f = "moving between divisions"
            r.pair(f, "promoted", *[moved.get(t, (0, 0))[0] == 1 and d == 0 for t in (h, a)])
            r.pair(f, "relegated", *[moved.get(t, (0, 0))[0] == 0 and d == 1 for t in (h, a)])
            r.pair(f, "from_below", *[moved.get(t, (0, 0))[0] is None and season > 2015 for t in (h, a)])
            r.pair(f, "years_here", *[math.log(streak_div[t]) if streak_div[t] else NAN for t in (h, a)])
            r.pair(f, "promoted_early", *[(moved.get(t, (0, 0))[0] == 1 and d == 0) * math.exp(-(30 - left[z]) / 6) for z, t in enumerate((h, a))])
            r.pair(f, "relegated_early", *[(moved.get(t, (0, 0))[0] == 0 and d == 1) * math.exp(-(30 - left[z]) / 6) for z, t in enumerate((h, a))])
            f = "squad value"
            page, older = raw.values.get(season - (2 if leak != "value" else 0), {}), raw.values.get(season - 3, {})
            v = [math.log(page[t]) if page.get(t) else NAN for t in (h, a)]
            r.pair(f, "value", *v)
            r.pair(f, "value_change", *[v[z] - math.log(older[t]) if older.get(t) else NAN for z, t in enumerate((h, a))])
            r.put(f, "value_early", (v[0] - v[1]) * math.exp(-(30 - sum(left) / 2) / 8))
            # ---- the two clubs' own meetings
            f = "their own meetings"
            two = (min(h, a), max(h, a)); sg = 1 if h == two[0] else -1
            r.put(f, "h2h", h2h[two].get() * sg)
            r.put(f, "h2h_here", h2h_at[h, a].get())
            r.put(f, "h2h_goals", h2h_goals[two].get(), "level")
            rev = reverse.get((a, h, season))
            r.put(f, "reverse_surprise", -rev[0] if rev else NAN)
            r.put(f, "reverse_margin", -rev[1] if rev else NAN)
            r.put(f, "reverse_goals", rev[2] if rev else NAN, "level")
            r.put(f, "met_before", math.log1p(h2h[two].d), "both")
            f = "division"
            for k, e in env[d].items():
                r.put(f, "env_" + k, e.get(k=20), "both")
            r.put(f, "obos", d, "both")
            # ---- referee
            name = raw.referees.get(m.match_id)
            f = "referee"
            q_ = ref[name] if name else None
            for k in ("home", "yellow", "pens", "goals", "draw", "fouls"):
                r.put(f, "ref_" + k, q_[k].get(k=15) if q_ else NAN, "both")
            r.put(f, "ref_club", ref_team[name, h].get(k=4, least=0) - ref_team[name, a].get(k=4, least=0) if name else NAN)
            r.put(f, "ref_new", math.log1p(q_["home"].d) if q_ else NAN, "both")
            people.features(r, m, season, h, a, today, leak)
            # ---- the favourite's edge under different conditions, and style against style
            for k, v_ in {**context, **place, **turf, "rest": info[0]["rest"] - info[1]["rest"], "stakes": gaps.get(m.match_id, NAN), "obos": d, "no_crowd": "2020-06-01" <= m.date <= "2021-06-20",
                          "early": math.exp(-(30 - sum(left) / 2) / 6), "both_busy": info[0]["in14"] + info[1]["in14"]}.items():
                r.put("the favourite in context", "gap_x_" + k, gap * float(v_))
            for pool, tag in ((STYLE, "style against style (PitchAPI)"), (STYLE_ALL, "style against style (all seasons)")):
                hs, as_ = (np.array([val[z, at[k], 0, 2] for k in pool]) for z in (hi, ai))
                hg, ag = (np.array([val[z, at[k], 1, 2] for k in pool]) for z in (hi, ai))
                for x in range(len(pool)):
                    r.put(tag, f"{pool[x]} for x against", hs[x] * ag[x] - as_[x] * hg[x])
                    for y in range(x + 1, len(pool)):
                        r.put(tag, f"{pool[x]} x {pool[y]}", hs[x] * as_[y] - as_[x] * hs[y])
            block.append((q, r, gap))
            rows.append(r.v)

        # ================= the day is played: learn =================
        for q, r, gap in block:
            m, _, lg = order[q]
            h, a, d, hi, ai = m.home_id, m.away_id, int(lg != ES), ti[m.home_id], ti[m.away_id]
            p = on_pitch(m)
            x, y = p.home_goals, p.away_goals
            g = lambda k: V[q, at[k]]
            ex = g("xg") if not np.isnan(g("xg")[0]) else None
            sot = g("on_target") if not np.isnan(g("on_target")[0]) else None
            score = 1.0 if x > y else .5 if x == y else 0.0
            expect = 1 / (1 + 10 ** (-(elo["20"][h] - elo["20"][a] + 60) / 400))
            ev = gap + ridge["goals", 180][T]
            res = {"res_points": score - expect, "res_goals": max(-4, min(4, x - y)) - ev, "res_xg": (ex[0] - ex[1] - ev) if ex is not None else NAN,
                   "res_shots": ((sot[0] - sot[1]) / 3 - ev) if sot is not None else NAN}
            for k, z in res.items():
                V[q, at[k]] = (z, -z)
            own = V[q]
            lm, he = league_mean(d), home_edge(d)
            v50 = val[:, :, :, 3]
            for t, o, z, sign in ((hi, ai, 0, 1), (ai, hi, 1, -1)):
                fa = np.stack([own[:, z], own[:, 1 - z]], axis=1)                                    # for, against
                plain = fa - lm[:, None]
                edge = np.stack([sign * he, -sign * he], axis=1)
                other = np.nan_to_num(np.stack([v50[o, :, 1], v50[o, :, 0]], axis=1))               # what the opponent usually allows, and does
                online = np.zeros(S, bool); online[-len(ONLINE):] = True
                adj = np.where(online[:, None], fa, plain - edge - other)
                ok = ~np.isnan(adj)
                num[t] = num[t] * dec + np.where(ok, adj, 0)[:, :, None]
                den[t] = den[t] * dec + ok[:, :, None]
                sn[t] += np.where(np.isnan(plain), 0, plain); sd[t] += ~np.isnan(plain)
                fv = .5 ** (1 / 10)
                vn[t, :, :, z] = vn[t, :, :, z] * fv + np.where(ok, adj, 0); vd[t, :, :, z] = vd[t, :, :, z] * fv + ok
            ok = ~np.isnan(own[:, 0]) & ~np.isnan(own[:, 1])
            f = .5 ** (1 / 300)
            ln[d] = ln[d] * f + np.where(ok, (own[:, 0] + own[:, 1]) / 2, 0); hn[d] = hn[d] * f + np.where(ok, (own[:, 0] - own[:, 1]) / 2, 0); ld[d] = ld[d] * f + ok
            # ratings
            margin = math.log1p(abs(x - y)) if x != y else .7
            for k, size, z in (("10", 10, score), ("20", 20, score), ("40", 40, score), ("margin", 20 * margin, score), ("all", 20, score),
                               ("xg", 25, g("xg_points")[0] / 3 if ex is not None else score), ("shots", 20, g("shot_share")[0] if sot is not None else score)):
                e = elo[k]
                step = size * (z - 1 / (1 + 10 ** (-(e[h] - e[a] + 60) / 400)))
                e[h] += step; e[a] -= step
            for k, size, (u, w) in (("goals_slow", .02, (x, y)), ("goals_fast", .06, (x, y)), ("xg", .05, ex if ex is not None else (x, y)), ("shots", .05, sot / 3.1 if sot is not None else (x, y))):
                z = pois[k]
                l1, l2 = math.exp(.3 + .22 + z[h][0] - z[a][1]), math.exp(.3 + z[a][0] - z[h][1])
                e1, e2 = max(-3, min(3, u - l1)), max(-3, min(3, w - l2))
                z[h], z[a] = (z[h][0] + size * e1, z[h][1] - size * e2), (z[a][0] + size * e2, z[a][1] - size * e1)
            z = np.zeros(T + 1); z[hi], z[ai], z[T] = 1, -1, 1
            for k, target in (("goals", max(-4, min(4, x - y))), ("xg", .7 * (ex[0] - ex[1]) + .3 * (x - y) if ex is not None else max(-4, min(4, x - y))),
                              ("shots", (sot[0] - sot[1]) / 3 if sot is not None else max(-4, min(4, x - y)))):
                for hl in halves:
                    A[k, hl] += np.outer(z, z); B[k, hl] += z * target
            # the rest
            red = np.nan_to_num(g("red"))
            fav = elo["20"][h] - elo["20"][a] + 60 > 0
            for t, o, sgn, gf, ga_, z in ((h, a, 1, x, y, 0), (a, h, -1, y, x, 1)):
                past[t].append({"gd": gf - ga_, "gf": gf, "ga": ga_, "res": sgn * res["res_goals"], "red": red[z], "season": season})
                dates[t].append((today, "league", sgn == 1, 0.0 if sgn == 1 else km(h, a), False))
                dates[t].sort(key=lambda w: w[0])
                role[t, fav if sgn == 1 else not fav].add(sgn * res["res_goals"])
                var[t].add(res["res_goals"] ** 2)
                surf[t].add(grass(h, m.date))
                tb = table[d, season].setdefault(t, [0, 0, 0, 0])
                tb[0] += 3 * (gf > ga_) + (gf == ga_); tb[1] += gf - ga_; tb[2] += 1; tb[3] += gf
            c = raw.crowds.get(m.match_id)
            if c:
                if c[0] is not None:
                    for e in crowd[h]:
                        e.add(c[0])
                venue_of[h][str(c[1])] += 1
            two = (min(h, a), max(h, a)); sg = 1 if h == two[0] else -1
            h2h[two].add(sg * res["res_goals"]); h2h_at[h, a].add(res["res_goals"]); h2h_goals[two].add(x + y - 3)
            reverse[h, a, season] = (res["res_goals"], x - y, x + y)
            for k, z in (("home", res["res_points"]), ("goals", x + y - 3), ("draw", (x == y) - .24), ("fav", (score - .5) * (1 if fav else -1))):
                env[d][k].add(z)
            name = raw.referees.get(m.match_id)
            if name:
                for k, z in (("home", res["res_points"]), ("yellow", g("yellow").sum() - 3.4), ("pens", g("penalties").sum() - .3), ("goals", x + y - 3), ("draw", (x == y) - .24), ("fouls", g("fouls").sum() - 22)):
                    ref[name][k].add(z)
                ref_team[name, h].add(res["res_points"]); ref_team[name, a].add(-res["res_points"])
            people.learn(m, season, h, a, today, res)
        i = j

    # names of the wide block, in the order it was filled
    meta = []
    w = [f"h{k}" for k in W]
    meta += [(f"{k}|{fa}|{u}|d", fam[z], "tilt") for z, k in enumerate(names) for fa in ("for", "against") for u in w]
    meta += [(f"{k}|{fa}|season|d", fam[z], "tilt") for z, k in enumerate(names) for fa in ("for", "against")]
    meta += [(f"{k}|{fa}|venue|d", "home and away form", "tilt") for z, k in enumerate(names) for fa in ("for", "against")]
    meta += [(f"{k}|{fa}|{u}|s", fam[z], "level") for z, k in enumerate(names) for fa in ("for", "against") for u in ("h8", "h50")]
    cols = list(Row.kinds)
    X = np.array([[row.get(c, NAN) for c in cols] for row in rows], np.float32)
    meta += [(c, *Row.kinds[c]) for c in cols]
    return np.concatenate([wide, X], axis=1), meta


def capacity(raw, stadium, season):
    for p in (raw.capacity.get(stadium) or {}).get("periods", []):
        if (p[0] or 0) <= season <= (p[1] or 9999):
            return p[2]
    return None


LINES = ("gk", "def", "mid", "fwd")
ABIL = ("rating", "vaep", "xt", "xgi", "duels", "passes")


class People:
    """The elevens: what each player has done before, for whom, with whom, and how lately."""

    def __init__(self, raw):
        self.raw = raw
        self.p = defaultdict(lambda: {"min": 0.0, "sum": dict.fromkeys(ABIL, 0.0), "net": None, "log": deque(maxlen=14), "club": Counter(), "season": Counter(), "saved": Ewm(20), "starts": Counter()})
        self.role = {k: [7.0 * 50, 50.0] for k in ("gk", "cb", "fb", "cm", "w", "st")}
        self.pairs = Counter()
        self.xis = defaultdict(list)                    # club -> [(day, season, {pid: share}, coach, formation, captain, reds)]
        self.usual = defaultdict(lambda: defaultdict(lambda: Ewm(8)))
        self.coach = defaultdict(lambda: Ewm(20)); self.coach_at = defaultdict(lambda: Ewm(20)); self.tenure = Counter(); self.coached = {}
        self.shape = defaultdict(lambda: Ewm(40)); self.shape_club = defaultdict(lambda: Ewm(10))

    def ability(self, pid, k):
        z = self.p[pid]
        return z["sum"][k] / (z["min"] + 900)

    def side(self, d, t, season, today):
        """Everything about one side's eleven; None without one."""
        xi = [r for r in d.get("starters") or [] if r and r[0]]
        if len(xi) != 11:
            return None
        ids = [r[0] for r in xi]
        bench = [r[0] for r in d.get("subs") or [] if r and r[0]]
        line = {r[0]: lu._LINE.get(lu.role_of(r[2]) or "cm", "mid") for r in xi}
        out = {}
        for k in ABIL:
            v = [self.ability(i, k) for i in ids]
            out["xi_" + k] = sum(v) / 11
            top = sorted((self.ability(i, k) for i in bench), reverse=True)[:5]
            out["bench_" + k] = sum(top) / 5 if len(top) == 5 else NAN
        for z in LINES:
            for k in ("rating", "vaep"):
                v = [self.ability(i, k) for i in ids if line[i] == z]
                out[f"{z}_{k}"] = sum(v) / len(v) if v else NAN
        net = [self.p[i]["net"] or 0.0 for i in ids]
        out["xi_net"] = sum(net)
        best = [self.ability(i, "rating") for i in ids]
        out["star"] = max(best) - sum(best) / 11
        out["weakest"] = min(best)
        gk = next((i for i in ids if line[i] == "gk"), None)
        out["keeper_saves"] = self.p[gk]["saved"].get(k=8, least=0) if gk else NAN
        fresh = {k: out[k] for k in out}
        for k in ("xi_rating", "xi_vaep", "xi_xgi", "xi_xt", "xi_net", "def_rating", "mid_rating", "fwd_rating", "gk_rating"):
            out["today_" + k] = fresh[k] - self.usual[t][k].get(k=.5)
        hist = self.xis[t]
        now = set(ids)
        same = [h for h in hist if h[1] == season]
        out["changes"] = 11 - len(now & {i for i, s in hist[-1][2].items() if s >= 1}) if same else NAN
        out["changes3"] = 11 - sum(len(now & {i for i, s in h[2].items() if s >= 1}) for h in same[-3:]) / len(same[-3:]) if same else NAN
        load = Counter()
        w, tot = 1.0, 0.0
        for h in reversed(hist[-10:]):
            for i, s in h[2].items():
                load[i] += w * min(s, 1.0)
            tot += w
            w *= .5 ** (1 / 4)
        if len(same) >= 3:
            gone = {i: s / tot for i, s in load.items() if s / tot > .5 and i not in now}
            out["regulars_out"] = sum(gone.values())
            out["regulars_out_rating"] = sum(s * self.ability(i, "rating") for i, s in gone.items())
            out["regulars_out_vaep"] = sum(s * self.ability(i, "vaep") for i, s in gone.items())
            out["regulars_absent"] = sum(s for i, s in gone.items() if i not in bench)
            out["regulars_benched"] = sum(s for i, s in gone.items() if i in bench)
            out["regulars_suspended"] = sum(s for i, s in gone.items() if i in hist[-1][6])
            scorer = max(load, key=lambda i: self.ability(i, "xgi") * load[i])
            out["scorer_out"] = scorer not in now
            keeper = [i for i, s in load.items() if self.p[i]["club"] and self.p[i].get("gk")]
            out["keeper_changed"] = bool(keeper) and gk != max(keeper, key=load.get)
            cap = hist[-1][5]
            mine = next((r[0] for r in xi if len(r) > 12 and isinstance(r[12], dict) and r[12].get("c")), None)
            out["captain_changed"] = cap is not None and mine is not None and cap != mine
        for days in (7, 14, 28):
            out[f"legs{days}"] = sum(mn for i in ids for x, mn in self.p[i]["log"] if today - x <= days) / 990
        idle = [today - self.p[i]["log"][-1][0] if self.p[i]["log"] else 60 for i in ids]
        out["idle"] = sum(min(z, 60) for z in idle) / 11
        out["rusty"] = sum(z > 21 for z in idle)
        out["together"] = sum(math.log1p(self.pairs[(min(x, y), max(x, y))] / 90) for u, x in enumerate(ids) for y in ids[u + 1:]) / 55
        out["experience"] = sum(math.log1p(self.p[i]["min"] / 90) for i in ids) / 11
        out["at_club"] = sum(math.log1p(self.p[i]["club"][t] / 90) for i in ids) / 11
        out["new_players"] = sum(self.p[i]["starts"][t] < 3 for i in ids)
        if hist and min(h[1] for h in hist) < season:
            out["kept"] = sum(self.p[i]["season"][t, season - 1] > 450 for i in ids)
        out["norwegians"] = sum(self.raw.country.get(i) == "NOR" for i in ids)
        out["countries"] = len({self.raw.country.get(i) for i in ids})
        return out

    def features(self, r, m, season, h, a, today, leak):
        data = self.raw.lineups.get(m.match_id)
        if not data or not data.get("home") or not data.get("away"):
            return
        if leak == "eleven":
            self.learn(m, season, h, a, today, {"res_xg": 0.0, "res_goals": 0.0})
        sides = [self.side(data[s], t, season, today) for s, t in (("home", h), ("away", a))]
        group = lambda k: ("who is missing" if k.startswith(("regulars", "scorer", "keeper_ch", "captain", "today_")) else "the eleven's legs and habits" if k.split("7")[0] in (
            "changes", "changes3", "legs", "idle", "rusty", "together", "at_club", "new_players", "kept", "norwegians", "countries", "experience") or k.startswith("legs") else "the eleven's ability")
        if all(sides):
            for k in sides[0].keys() | sides[1].keys():
                x, y = sides[0].get(k, NAN), sides[1].get(k, NAN)
                r.pair(group(k), "p_" + k, x, y)
        co, sh = [data[s].get("coach") for s in ("home", "away")], [data[s].get("formation") for s in ("home", "away")]
        f = "coach"
        r.pair(f, "coach_time", *[math.log1p(self.tenure[t, c]) for t, c in zip((h, a), co)])
        r.pair(f, "coach_new", *[self.tenure[t, c] < 6 and len(self.xis[t]) > 8 for t, c in zip((h, a), co)])
        r.pair(f, "coach_first", *[self.coached.get(t) not in (None, c) for t, c in zip((h, a), co)])
        r.pair(f, "coach_record", *[self.coach[c].get(k=8, least=0) for c in co])
        r.pair(f, "coach_elsewhere", *[self.coach[c].get(k=8, least=0) - self.coach_at[c, t].get(k=8, least=0) for t, c in zip((h, a), co)])
        f = "formation"
        three = [str(z).startswith(("3", "5")) for z in sh]
        r.pair(f, "back_three", *three)
        r.put(f, "back_three_against_four", three[0] != three[1], "both")
        ups = [int(str(z).split("-")[-1]) if z and str(z).split("-")[-1].isdigit() else NAN for z in sh]
        r.pair(f, "forwards", *ups)
        r.pair(f, "shape_new", *[bool(self.xis[t]) and self.xis[t][-1][4] != z for t, z in zip((h, a), sh)])
        r.pair(f, "shape_record", *[self.shape_club[t, z].get(k=4, least=0) for t, z in zip((h, a), sh)])
        r.put(f, "shape_against", self.shape[sh[0], sh[1]].get(k=15, least=0) - self.shape[sh[1], sh[0]].get(k=15, least=0))

    def learn(self, m, season, h, a, today, res):
        data = self.raw.lineups.get(m.match_id)
        if not data or not data.get("home") or not data.get("away"):
            return
        z = res["res_xg"] if res["res_xg"] == res["res_xg"] else res["res_goals"]
        z = .6 * z + .4 * res["res_goals"]
        sums = []
        for s, t in (("home", h), ("away", a)):                                    # newcomers start at the mean of those beside them
            ids = [r[0] for r in data[s].get("starters") or [] if r and r[0]]
            known = [self.p[i]["net"] for i in ids if self.p[i]["net"] is not None]
            for r in (data[s].get("starters") or []) + (data[s].get("subs") or []):
                if r and r[0] and self.p[r[0]]["net"] is None:
                    self.p[r[0]]["net"] = .7 * sum(known) / len(known) if known else 0.0
            sums.append(sum(self.p[i]["net"] for i in ids))
            got = self.side(data[s], t, season, today)
            for k in ("xi_rating", "xi_vaep", "xi_xgi", "xi_xt", "xi_net", "def_rating", "mid_rating", "fwd_rating", "gk_rating"):
                if got:
                    self.usual[t][k].add(got[k])
        err = max(-3, min(3, z))                                                   # what the clubs' ratings did not expect
        err -= .3 * (sums[0] - sums[1])
        for s, t, sg in (("home", h, 1), ("away", a, -1)):
            d = data[s]
            played = [(r, True) for r in d.get("starters") or [] if r and r[0]] + [(r, False) for r in d.get("subs") or [] if r and r[0] and r[5]]
            xi, reds, cap = {}, set(), None
            for r, started in played:
                pid, mins = r[0], float(r[5] or (90 if started else 0))
                q, role = self.p[pid], lu.role_of(r[2]) or "cm"
                mean = self.role[role]
                if isinstance(r[4], (int, float)):
                    q["sum"]["rating"] += (r[4] - mean[0] / mean[1]) * mins
                    if started:
                        mean[0] += r[4]; mean[1] += 1
                for k, v in (("vaep", r[10]), ("xt", r[11]), ("xgi", (r[8] or 0) + (r[9] or 0) if r[8] is not None or r[9] is not None else None)):
                    if v is not None:
                        q["sum"][k] += v * 90
                ext = r[12] if len(r) > 12 and isinstance(r[12], dict) else {}
                st = ext.get("s") or {}
                if st.get("dw") is not None or st.get("dl") is not None:
                    q["sum"]["duels"] += ((st.get("dw") or 0) - (st.get("dl") or 0)) * 90 / 5
                if st.get("pas"):
                    q["sum"]["passes"] += (st["pas"][0] - .79 * st["pas"][1]) * 90 / 5
                if role == "gk" and started:
                    q["gk"] = True
                    if st.get("gpr") is not None:
                        q["saved"].add(st["gpr"])
                q["min"] += mins; q["club"][t] += mins; q["season"][t, season] += mins; q["log"].append((today, mins)); q["starts"][t] += started
                q["net"] += .006 * sg * err * mins / 90
                xi[pid] = 1.0 if started else mins / 90 * .99
                if ext.get("r"):
                    reds.add(pid)
                if ext.get("c") and started:
                    cap = pid
            ids = [r[0] for r, started in played if started]
            for u, x in enumerate(ids):
                for y in ids[u + 1:]:
                    self.pairs[(min(x, y), max(x, y))] += 80
            c, f = d.get("coach"), d.get("formation")
            self.xis[t].append((today, season, xi, c, f, cap, reds))
            self.tenure[t, c] += 1; self.coached[t] = c
            self.coach[c].add(sg * z); self.coach_at[c, t].add(sg * z)
            self.shape_club[t, f].add(sg * z)
        self.shape[data["home"].get("formation"), data["away"].get("formation")].add(z)


def scramble_one(job):
    day, seed, leak = job
    raw = Raw()
    X, meta = build(raw, leak)
    Y, _ = build(raw.scrambled(day, seed), leak)
    dates = np.array([g[0].date for g in raw.order])
    upto = dates <= day
    diff = ~((X[upto] == Y[upto]) | (np.isnan(X[upto]) & np.isnan(Y[upto])))
    after = ~((X[~upto] == Y[~upto]) | (np.isnan(X[~upto]) & np.isnan(Y[~upto])))
    return day, leak, int(diff.sum()), int(diff.size), [meta[c][0] for c in np.nonzero(diff.any(0))[0][:6]], float(after.any(1).mean()) if after.size else None


if __name__ == "__main__":
    from market_oos import no_odds
    no_odds()
    t0 = time.time()
    if "scramble" in sys.argv:
        order = Raw().order
        days = sorted({g[0].date for g in order})
        rng = random.Random(7)
        jobs = [(d, k, "") for k, d in enumerate(sorted(rng.sample([d for d in days if d > "2016"], 9)) + [d for d in days if d > "2023-06"][::60][:5])]
        jobs += [("2024-07-07", 1, "day"), ("2024-07-07", 1, "value"), ("2024-07-07", 1, "eleven")]
        with ProcessPoolExecutor(9) as pool:
            for day, leak, bad, size, which, after in pool.map(scramble_one, jobs):
                print(f"{day} {('planted leak ' + leak) if leak else '':20s} {bad} of {size} values up to the day changed {which} | rows after it that did {after:.0%}", flush=True)
    else:
        raw = Raw()
        X, meta = build(raw)
        OUT.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(OUT / "features.npz", X=X, names=np.array([m[0] for m in meta]), family=np.array([m[1] for m in meta]), kind=np.array([m[2] for m in meta]),
                            id=np.array([g[0].match_id for g in raw.order]), season=np.array([g[1] for g in raw.order]), obos=np.array([g[2] != ES for g in raw.order]),
                            date=np.array([g[0].date for g in raw.order]), goals=np.array([(on_pitch(g[0]).home_goals, on_pitch(g[0]).away_goals) for g in raw.order]),
                            xg=raw.V[:, signals.STATS.index("xg")])
        print(X.shape, Counter(m[1] for m in meta).most_common(), Counter(m[2] for m in meta))
    print(round(time.time() - t0), "s")
