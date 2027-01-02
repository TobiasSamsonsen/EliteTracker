"""Is Europe's list fair to clubs at home and abroad? (January 2027)

The list shows every club by the filters of `model/europe_rating.py`, but the Norwegian ones by the site's own rating (the Elo replay). v10.1 moved the site's rating alone: Bodø/Glimt stands
77 points over what the filters say of it. The owner: make the lists fair.

Written before any score was seen. The xG seasons only, 2021/22 on.

**A. Which number tells a club's matches in Europe best:** the filters', the site's engine with v10.0's rules, or with v10.1's? For every match in Europe one club's number is swapped for the engine's, laid on the
list the way ours are (its league's mean where the filters have it, 257 points a unit), and the other club keeps the filters'. Norway's 250 or so cannot tell, so the same engine is also run on the leagues abroad that have xG.
Scored by the chances of a win, a draw and a loss that the gap gives, the curve taught on the filters' gaps of the seasons before. The list then goes by one method for all: the filters', unless the engine beats them abroad in both
halves (2021/22-2023/24 and 2024/25-2026/27).

**B. Should the filters spare the clubs in Europe too?** (1) In `league_forms` a club keeps 0.97 of its form over the summer: another number for those that were in Europe the year before, the league's mean held. (2) In `europe` a
club keeps 0.778 of what it is in Europe beyond its league form. Chosen on the matches in Europe of 2021/22-2023/24, judged on 2024/25-2026/27. A change goes in if it is below 0 there in matches in Europe and not above 0 in league matches with such a club.

**C. The owner's proposal** (written after A and B were seen, before anything of C was): a starting point for each league, every league by itself, and the matches in Europe move the leagues and nothing else, so that what stands between two clubs of a
league holds, and compares across leagues. In `europe` that is no rating of a club's own there (S_EUR, Q_EUR 0) and all of a lead at home counted (BETA 1, not 0.8). Tried with the leagues' own filters and with the site's Elo run in each of the 49
leagues, the league's level moving 1, 3 or 9 times as fast; the speed is chosen on 2021/22-2023/24, judged on 2024/25-2026/27. It can be the list's rule if it is not worse there by t 2. Beside it: what 100 points between two clubs are worth in their own league, and
what the same 100 from the league forms and from the leagues' levels are worth in Europe. All near 100 is what "compares" means.

    PYTHONPATH=src python experiments/improvements/europe_fair.py [A] [B] [C]
"""
import inspect
import json
import math
import os
import sys
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # twelve processes, a thread each
import numpy as np  # noqa: E402

from elitetracker import pipeline as pl
from elitetracker.model import attack_defence, career, elo
from elitetracker.model import europe_rating as rt
from elitetracker.model.elo import era_config, updated_pair
from elitetracker.sources import europe_results as er

FIRST, SPLIT = 2021, 2024
W = {}
WINTER = {"spared": None}               # what those that were in Europe keep of their form; None: as the others
GAPS = []


def winter(at, rows, season, abroad, day):
    """The summer as one matrix: every club keeps its share, and the mean of last season's clubs moves as it would at KEEP."""
    keep = np.full(len(at), rt.KEEP)
    if WINTER["spared"] is not None:
        ago = f"{int(day[:4]) - 1}{day[4:]}"
        for c, i in at.items():
            if any(ago <= d < day for d in abroad.get(c, ())):
                keep[i] = WINTER["spared"]
    last = sorted({at[c] for r in rows if r.season == season for c in (r.home, r.away)})
    A = np.diag(keep)
    A[np.ix_(last, last)] += (rt.KEEP - keep[last]) / len(last)
    return A


def told(x, h, a, edge, r):
    GAPS.append((r, float(x[h] - x[a] + edge)))


def hook():
    """`league_forms` with the two lines that the test needs: the summer as `winter`, and each match's gap before it."""
    code = inspect.getsource(rt.league_forms)
    for old, new in (("x, P = x * KEEP, P * KEEP ** 2 + NEW_SEASON * np.eye(len(x))", "A = winter(at, rows, season, abroad, day); x, P = A @ x, A @ P @ A.T + NEW_SEASON * np.eye(len(x))"),
                     ("                H[i, h], H[i, a] = 1, -1\n", "                H[i, h], H[i, a] = 1, -1\n                told(x, h, a, edge, r)\n")):
        assert code.count(old) == 1, old
        code = code.replace(old, new)
    space = dict(vars(rt), winter=winter, told=told)
    exec(code, space)
    return space


def load():
    xg = json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"]
    world = er.world(Path("data"), [(s.season, s.matches) for s in pl.load_slices() if s.league == "eliteserien"], xg, pl.touches_table())
    W.update(results=world.results, country=world.country, names=world.names, found=world.found, forms=world.forms, hook=hook(),
             coef=json.loads(Path("data/europe_history.json").read_text(encoding="utf-8"))["coefficients"])
    have = defaultdict(lambda: [0, 0])
    for r in W["results"]:
        if r.comp is None:
            have[r.country, r.season][0] += 1
            have[r.country, r.season][1] += r.xg is not None
    W["full"] = {k for k, (n, x) in have.items() if x >= 0.9 * n}


# -- the curve ---------------------------------------------------------------------------------------------
def chances(w, g, ground):
    z = np.c_[w[0] * g + w[1] * ground, w[2] + w[3] * g ** 2, -w[0] * g - w[1] * ground]
    p = np.exp(z - z.max(1, keepdims=True))
    return p / p.sum(1, keepdims=True)


def teach(g, ground, y):
    """Four numbers by Newton: what the gap says, the home side beyond it, the draws and how they go as the gap grows."""
    w, one = np.array([0.5, 0.0, 0.0, -0.1]), np.zeros(len(g))
    X = np.stack([np.c_[g, ground, one, one], np.c_[one, one, one + 1, g ** 2], np.c_[-g, -ground, one, one]], 1)      # match, outcome, number
    for _ in range(25):
        p = chances(w, g, ground)
        mean = (p[:, :, None] * X).sum(1)
        grad = (X[np.arange(len(y)), y] - mean).sum(0)
        H = np.einsum("ij,ijk,ijl->kl", p, X, X) - mean.T @ mean
        w = w + np.linalg.solve(H + 1e-6 * np.eye(4), grad)
    return w


def loss(w, g, ground, y):
    return -np.log(chances(w, g, ground)[np.arange(len(y)), y])


def outcome(r):
    return 0 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 2


def say(d):
    return "0" if not d.any() else f"{d.mean():+.5f} (t {d.mean() / d.std(ddof=1) * len(d) ** .5:+.1f})"


# -- A -----------------------------------------------------------------------------------------------------
def engine(n, rule, trail=None):
    """(day, club) -> (the site's engine's rating of a club of that league before its match in Europe, its league's mean then)."""
    years, events, out = defaultdict(list), defaultdict(list), {}
    for r in W["results"]:
        if r.country == n and r.home_goals is not None:
            years[r.season].append(r)
    for m in W["found"].meetings:
        r = m.result
        for c, gap, side in ((r.home, m.gap, 1), (r.away, -m.gap, -1)):
            if W["country"].get(c) == n and r.home_goals is not None:
                events[c].append(rt.european_event(r.day, c, gap, (r.home_goals, r.away_goals)[::side], None))
    queue = sorted((e for es in events.values() for e in es), key=lambda e: e.day) if trail is None else []
    R, last, day = {}, None, ""
    for y in sorted(years):
        rows = sorted(years[y], key=lambda r: r.day)
        clubs = {c for r in rows for c in (r.home, r.away)}
        new = trail is not None or rule == "v10.1" and y > FIRST - 1

        def count(until, members):
            while queue and queue[0].day < until:
                e = queue.pop(0)
                if e.team_id in members and e.team_id in R:
                    out[e.day, e.team_id] = R[e.team_id], float(np.mean([R[c] for c in members if c in R]))
                    share = 0.75 if rule == "v10.1" and e.day >= "2020" else 0.5
                    R[e.team_id] += share * era_config(y).k_factor * e.beyond
        if last is None:
            R = {c: 1500.0 for c in clubs}
        else:
            turn = (date.fromisoformat(day) + (date.fromisoformat(rows[0].day) - date.fromisoformat(day)) / 2).isoformat()
            count(turn, last)
            stay, ago = [c for c in clubs if c in last], (date.fromisoformat(turn) - timedelta(days=365)).isoformat()
            mean = float(np.mean([R[c] for c in stay]))
            there = {c for c in stay if new and trail is None and any(ago <= e.day < turn for e in events.get(c, ()))}
            for c in stay:
                R[c] = R[c] if c in there else mean + (0.97 if new else 0.88) * (R[c] - mean)
            lift = mean - float(np.mean([R[c] for c in stay]))
            for c in stay:
                R[c] += lift
            for c in clubs - set(stay):
                R[c] = mean + rt.LOW * rt.POINTS_PER_STRENGTH
        for r in rows:
            count(r.day, clubs)
            R[r.home], R[r.away] = updated_pair(R[r.home], R[r.away], r.home_goals, r.away_goals, era_config(y), *(r.xg or (None, None)))
            if trail is not None:
                middle = sum(R[c] for c in clubs) / len(clubs)
                for c in (r.home, r.away):
                    trail[c].append((r.day, (R[c] - middle) / rt.POINTS_PER_STRENGTH))
        last, day = clubs, rows[-1].day
    count("9999", last)
    return out


def norwegian(rule):
    """The same of the site's own code."""
    held = (rt.EUROPE_SHARE, career.EASED_FROM, elo.EASED_FROM, attack_defence.EASED_FROM)
    if rule == "v10.0":
        rt.EUROPE_SHARE, career.EASED_FROM, elo.EASED_FROM = 0.5, 9999, 9999
    careers = {c: ([d for d, _ in v.points], [x for _, x in v.points]) for c, v in pl.build_all_careers().items()}
    rt.EUROPE_SHARE, career.EASED_FROM, elo.EASED_FROM, attack_defence.EASED_FROM = held
    members = defaultdict(set)
    for r in W["results"]:
        if r.country == "NOR":
            members[r.season] |= {r.home, r.away}
    at = lambda c, day: careers[c][1][bisect_left(careers[c][0], day) - 1]
    out = {}
    for m in W["found"].meetings:
        r = m.result
        for c in (r.home, r.away):
            mine = members[int(r.day[:4])] if r.day < "2027" else members[2026]
            if r.home_goals is not None and c in mine:
                out[r.day, c] = at(c, r.day), float(np.mean([at(o, r.day) for o in mine if careers[o][0][0] < r.day]))
    return out


def eves():
    """(day, country) -> the filters' mean strength of a league's clubs before that day."""
    states, update, played = [], rt._update, [r for r in W["results"] if r.comp and r.home_goals is not None]
    rt._update = lambda x, *rest: (states.append(x.copy()), update(x, *rest))[1]
    try:
        rt.europe(W["results"], W["country"], W["forms"], W["coef"])
    finally:
        rt._update = update
    clubs = sorted({c for r in W["results"] if r.comp for c in (r.home, r.away)})
    at = {c: i for i, c in enumerate(clubs)}
    level = {n: len(clubs) + i for i, n in enumerate(sorted({W["country"].get(c, "?") for c in clubs}))}
    seasons = defaultdict(dict)
    for r in W["results"]:
        if r.comp is None:
            seasons[r.country].setdefault(r.season, [r.day, set()])[1].update((r.home, r.away))
    state = dict(zip(sorted({r.day for r in played}), states, strict=True))

    def mean(day, n):
        began = [y for y, (start, _) in seasons[n].items() if start < day]
        x, own = state[day], []
        for c in seasons[n][max(began)][1]:
            i = bisect_left(W["forms"][c][0], day)
            if i:
                own.append(rt.BETA * W["forms"][c][1][i - 1] + (x[at[c]] if c in at else 0.0))
        return x[level[n]] + float(np.mean(own))
    return mean


def one(job):
    n, rule = job
    return norwegian(rule) if n == "NOR" else engine(n, rule)


def part_a(pool):
    played = [m for m in W["found"].meetings if m.result.home_goals is not None]
    g, ground = np.array([m.gap for m in played]), np.array([0.0 if m.result.neutral else 1.0 for m in played])
    y, s = np.array([outcome(m.result) for m in played]), np.array([m.result.season for m in played])
    curve = {False: teach(*(v[s < FIRST] for v in (g, ground, y))), True: teach(*(v[s < SPLIT] for v in (g, ground, y)))}
    lands = ["NOR", *sorted({n for n, year in W["full"] if year >= FIRST and n != "NOR"})]
    rules = ("v10.0", "v10.1")
    got = dict(zip([(n, r) for n in lands for r in rules], pool.map(one, [(n, r) for n in lands for r in rules])))
    mean, rows = eves(), defaultdict(list)
    for i, m in enumerate(played):
        r = m.result
        if r.season < FIRST:
            continue
        for c, side, sign in ((r.home, m.home, 1), (r.away, m.away, -1)):
            n = W["country"].get(c)
            have = [got.get((n, rule), {}).get((r.day, c)) for rule in rules]
            year = int(r.day[:4]) if n == "NOR" else r.season
            if None in have or not ((n, year) in W["full"] or (n, year - 1) in W["full"]):
                continue
            middle = mean(r.day, n)
            gaps = [g[i]] + [g[i] + sign * (middle + (mine - league) / rt.POINTS_PER_STRENGTH - side.strength) for mine, league in have]
            w = curve[r.season >= SPLIT]
            score = [float(loss(w, np.array([v]), ground[i:i + 1], y[i:i + 1])[0]) for v in gaps]
            p = [chances(w, np.array([v]), ground[i:i + 1])[0] for v in gaps]
            left = [sign * ((1.0, 0.5, 0.0)[y[i]] - (q[0] + q[1] / 2)) for q in p]
            rows[n == "NOR"].append((i, r.season, *score, *left, *(sign * v for v in gaps), sign * ground[i], (1.0, 0.5, 0.0)[y[i]] if sign > 0 else 1 - (1.0, 0.5, 0.0)[y[i]], (have[1][0] - have[0][0])))
    print("== A. Whose number tells a club's matches in Europe best? Log loss against the filters' (negative: the engine is better)")
    for home in (False, True):
        v = np.array(rows[home])
        print("Norwegian clubs, the site's own code" if home else f"clubs abroad, {len(lands) - 1} leagues with xG")
        for label, k in (("2021/22-2023/24", v[:, 1] < SPLIT), ("2024/25 on", v[:, 1] >= SPLIT), ("all", v[:, 1] > 0)):
            part = v[k]
            first = np.unique(part[:, 0], return_index=True)[1]
            by = lambda d: np.add.reduceat(d, first) / np.diff(np.append(first, len(d)))             # a match of two such clubs counts once
            print(f"  {label}: {k.sum()} club matches, the filters {part[:, 2].mean():.4f} | v10.0 {say(by(part[:, 3] - part[:, 2]))} | v10.1 {say(by(part[:, 4] - part[:, 2]))} | v10.1 against v10.0 {say(by(part[:, 4] - part[:, 3]))}")
            print("    score beyond the foretold: " + " | ".join(f"{name} {say(part[:, 5 + j])}" for j, name in enumerate(("the filters", *rules))))
            print("    100 points are worth: " + " | ".join(f"{name} {100 * worth(part[:, 8 + j], part[:, 11], part[:, 12]):.0f}" for j, name in enumerate(("the filters", *rules))))


def worth(gap, ground, score, scale=400 / math.log(10)):
    X, w = np.c_[gap * rt.POINTS_PER_STRENGTH, ground], np.zeros(2)
    for _ in range(30):
        p = 1 / (1 + np.exp(-X @ w))
        w += np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X, X.T @ (score - p))
    return w[0] * scale


# -- B -----------------------------------------------------------------------------------------------------
def variant(job):
    spared, keep_eur, keep = job
    WINTER["spared"], held = spared, (rt.KEEP_EUR, rt.KEEP)
    rt.KEEP_EUR, rt.KEEP = keep_eur, keep
    W["hook"]["KEEP"] = keep
    GAPS.clear()
    forms = W["hook"]["league_forms"](W["results"])
    found = rt.europe(W["results"], W["country"], forms, W["coef"])
    rt.KEEP_EUR, rt.KEEP = held
    out = []
    for rows, neutral in (([(m.result, m.gap) for m in found.meetings if m.result.home_goals is not None], True), (list(GAPS), False)):
        g, y = np.array([v for _, v in rows]), np.array([outcome(r) for r, _ in rows])
        ground, s = np.array([0.0 if r.neutral else 1.0 for r, _ in rows]), np.array([r.season for r, _ in rows])
        ws = [teach(*(v[(s >= 2016) & (s < cut)] for v in (g, ground, y))) for cut in (FIRST, SPLIT)]
        out.append(np.where(s < SPLIT, loss(ws[0], g, ground, y), loss(ws[1], g, ground, y)))
    return out


def part_b(pool):
    live = (None, rt.KEEP_EUR, rt.KEEP)
    spared, kept = (0.94, 1.0), (0.6, 0.7, rt.KEEP_EUR, 0.85, 0.92, 1.0)
    jobs = [live, *[(s, k, rt.KEEP) for s in (None, *spared) for k in kept if (s, k) != (None, rt.KEEP_EUR)], *[(None, rt.KEEP_EUR, k) for k in (0.94, 1.0)], (0.985, rt.KEEP_EUR, rt.KEEP)]
    L = dict(zip(jobs, pool.map(variant, jobs)))
    variant(live)
    euro = [m.result for m in W["found"].meetings if m.result.home_goals is not None]
    league = [r for r, _ in GAPS]
    same = max(abs(a.gap - b.gap) for a, b in zip(W["found"].meetings, rt.europe(W["results"], W["country"], W["hook"]["league_forms"](W["results"]), W["coef"]).meetings))
    print(f"\n== B. What a club keeps over the summer (the hooks at today's numbers give the site's gaps to {same:.1e})")
    days = defaultdict(list)
    for r in euro:
        days[r.home].append(r.day)
        days[r.away].append(r.day)
    ago = lambda day: f"{int(day[:4]) - 1}{day[4:]}"
    was = lambda c, day: bisect_left(days.get(c, []), day) > bisect_left(days.get(c, []), ago(day))
    s, sl = np.array([r.season for r in euro]), np.array([r.season for r in league])
    touched = np.array([(r.country, r.season) in W["full"] and (was(r.home, r.day) or was(r.away, r.day)) for r in league])
    sets = [("Europe, chosen on", 0, (s >= FIRST) & (s < SPLIT)), ("Europe, judged on", 0, s >= SPLIT), ("league, chosen on", 1, touched & (sl >= FIRST) & (sl < SPLIT)), ("league, judged on", 1, touched & (sl >= SPLIT))]
    print("matches:", {n: int(k.sum()) for n, _, k in sets}, f"today's loss {[round(float(L[live][i][k].mean()), 4) for _, i, k in sets]}")
    print("form kept by those in Europe, by the rest, own rating there kept | " + " | ".join(n for n, _, _ in sets))
    for j in jobs[1:]:
        print(f"  {j[0] if j[0] is not None else 'same':<5} {j[2]:<4} {j[1]:<5} | " + " | ".join(say((L[j][i] - L[live][i])[k]) for _, i, k in sets))
    k = sets[0][2]
    for name, pick in (("the form alone", [j for j in jobs if j[1:] == live[1:]]), ("the own rating alone", [j for j in jobs if (j[0], j[2]) == (None, rt.KEEP)]), ("both", [j for j in jobs if j[2] == rt.KEEP])):
        best = min(pick, key=lambda j: L[j][0][k].mean())
        print(f"  chosen, {name}: {best}")


# -- C -----------------------------------------------------------------------------------------------------
def alone():
    """The leagues' forms by the site's Elo, each league by itself: nothing of Europe in it, 3 % back to the mean over the winter."""
    trail = defaultdict(list)
    for n in sorted({r.country for r in W["results"] if r.comp is None}):
        engine(n, "alone", trail)
    doubt = float(np.median([v for _, _, var in W["forms"].values() for v in var[-30:]]))
    return {c: ([d for d, _ in t], [v for _, v in t], [doubt] * len(t)) for c, t in trail.items()}


def proposal(job):
    who, own, beta, speed = job
    if who == "Elo" and "elo" not in W:
        W["elo"] = alone()
    held = rt.S_EUR, rt.Q_EUR, rt.BETA, rt.Q_LEVEL
    rt.S_EUR, rt.Q_EUR, rt.BETA, rt.Q_LEVEL = held[0] * own, held[1] * own, beta, held[3] * speed
    try:
        found = rt.europe(W["results"], W["country"], W["elo" if who == "Elo" else "forms"], W["coef"])
    finally:
        rt.S_EUR, rt.Q_EUR, rt.BETA, rt.Q_LEVEL = held
    told = [m for m in found.meetings if m.result.home_goals is not None]
    g, y, s = np.array([m.gap for m in told]), np.array([outcome(m.result) for m in told]), np.array([m.result.season for m in told])
    ground = np.array([0.0 if m.result.neutral else 1.0 for m in told])
    ws = [teach(*(v[(s >= 2016) & (s < cut)] for v in (g, ground, y))) for cut in (FIRST, SPLIT)]
    return np.where(s < SPLIT, loss(ws[0], g, ground, y), loss(ws[1], g, ground, y)), np.array([[m.home.form - m.away.form, m.home.level - m.away.level, m.home.own - m.away.own] for m in told])


def worths(parts, ground, score):
    """Points that 100 of each part are worth, and the standard errors."""
    X, w = np.c_[parts * rt.POINTS_PER_STRENGTH, ground], np.zeros(parts.shape[1] + 1)
    for _ in range(30):
        p = 1 / (1 + np.exp(-X @ w))
        H = (X * (p * (1 - p))[:, None]).T @ X
        w += np.linalg.solve(H, X.T @ (score - p))
    half = np.linalg.solve(H, (X * (score - p)[:, None]).T)
    return [f"{100 * v * 400 / math.log(10):.0f} +-{100 * e * 400 / math.log(10):.0f}" for v, e in zip(w, np.sqrt((half ** 2).sum(1)))][:-1]


def part_c(pool):
    live = ("filters", 1, rt.BETA, 1)
    jobs = [(who, own, beta, speed) for who in ("filters", "Elo") for own in (1, 0) for beta in (0.7, 0.8, 0.9, 1.0, 1.15) for speed in (1, 3, 9)]
    got = dict(zip(jobs, pool.map(proposal, jobs)))
    L, told = {j: v[0] for j, v in got.items()}, [m.result for m in W["found"].meetings if m.result.home_goals is not None]
    s, norse = np.array([r.season for r in told]), np.array([W["country"].get(r.home) == "NOR" or W["country"].get(r.away) == "NOR" for r in told])
    sets = [("chosen on", (s >= FIRST) & (s < SPLIT)), ("judged on", s >= SPLIT), ("both", s >= FIRST), ("Norwegian clubs', all", norse & (s >= FIRST))]
    print("\n== C. Every league by itself, and Europe moves the leagues alone. Log loss against today's", {n: int(k.sum()) for n, k in sets})
    print("league forms, own rating in Europe, a lead at home counts, the levels' speed | " + " | ".join(n for n, _ in sets))
    for who in ("filters", "Elo"):
        for own in (1, 0):
            for beta in (0.7, 0.8, 0.9, 1.0, 1.15):
                j = min((j for j in jobs if j[:3] == (who, own, beta)), key=lambda j: L[j][sets[0][1]].mean())
                if j != live:
                    print(f"  {who:<8} {'yes' if own else 'no':<4} {beta:<5} x{j[3]} | " + " | ".join(say((L[j] - L[live])[k]) for _, k in sets))
    score, ground = np.array([(1.0, 0.5, 0.0)[outcome(r)] for r in told]), np.array([0.0 if r.neutral else 1.0 for r in told])
    k = s >= FIRST
    for who in ("filters", "Elo"):
        print(f"  {who}, in Europe since 2021/22, no own rating: 100 points of league form and of the leagues' levels are worth {worths(got[who, 0, 1.0, 1][1][k][:, :2], ground[k], score[k])}")
    print(f"  filters with the own rating: form, level, own {worths(got[live][1][k], ground[k], score[k])}")
    GAPS.clear()
    W["hook"]["league_forms"](W["results"])
    rows = [(v, r) for r, v in GAPS if r.season >= FIRST and (r.country, r.season) in W["full"]]
    print(f"  the filters in the leagues themselves ({len(rows)} matches with xG): {worths(np.array([[v] for v, _ in rows]), np.ones(len(rows)), np.array([(1.0, 0.5, 0.0)[outcome(r)] for _, r in rows]))}")


if __name__ == "__main__":
    load()
    with ProcessPoolExecutor(12, initializer=load) as pool:
        for name, part in (("A", part_a), ("B", part_b), ("C", part_c)):
            if name in (sys.argv[1:] or "ABC"):
                part(pool)
