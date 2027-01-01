"""UEFA's club competitions as one road: 36 clubs in a league phase, then play-off, last 16, quarter-finals, semi-finals, final.

`bracket` reads the state from the match list alone (PitchAPI names no round): the league phase is the first
18 matches a round, every later pairing is a tie, and the ties come eight, eight, four, two and one. UEFA fixes which
places can meet, so a tie has its spot in the bracket before it is drawn:

    path 0: 1-2 against the winner of 15-16 v 17-18        path 1: 7-8 against 9-10 v 23-24
    path 2: 5-6 against 11-12 v 21-22                      path 3: 3-4 against 13-14 v 19-20

Path 0 meets path 1 in a quarter-final, 2 meets 3, and those winners meet in a semi-final. Each path holds two ties; which
of the two goes where is the draw's, random here until the matches (or `draw`) say.

`project` plays the rest out many times from a strength per club. Without strengths there is a table, matches and a
bracket, and no odds.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

import numpy as np

CLUBS = 36
ROUNDS = {"cl": 8, "el": 8, "ecl": 6}
STAGES = ("playoff", "r16", "qf", "sf", "final")
TIES = {"playoff": 8, "r16": 8, "qf": 4, "sf": 2, "final": 1}
REACH = ("top24", "top8", "r16", "qf", "sf", "final", "win")
# Per path: the places straight into the last 16, those at home in the play-off's second leg, and their opponents'.
PATHS = (((1, 2), (15, 16), (17, 18)), ((7, 8), (9, 10), (23, 24)), ((5, 6), (11, 12), (21, 22)), ((3, 4), (13, 14), (19, 20)))
RUNS = 20_000
GOALS = 9            # the score grid of one match's odds


# ---------- the state, from the matches ----------------------------------------------------------------

def league_table(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The league phase's table: points, goal difference, goals, away goals, wins, away wins, then opponents' points."""
    rows = {}
    for m in matches:
        for club in (m["home"], m["away"]):
            rows.setdefault(club, {"club": club, "played": 0, "won": 0, "drawn": 0, "lost": 0, "gf": 0, "ga": 0, "points": 0,
                                   "agf": 0, "away_won": 0, "met": []})
        if m["hg"] is None:
            continue
        for club, other, scored, conceded, away in ((m["home"], m["away"], m["hg"], m["ag"], 0), (m["away"], m["home"], m["ag"], m["hg"], 1)):
            r = rows[club]
            r["played"] += 1
            r["gf"] += scored
            r["ga"] += conceded
            r["agf"] += away * scored
            r["won"] += scored > conceded
            r["away_won"] += away * (scored > conceded)
            r["drawn"] += scored == conceded
            r["lost"] += scored < conceded
            r["points"] += 3 * (scored > conceded) + (scored == conceded)
            r["met"].append(other)
    key = lambda r: (-r["points"], r["ga"] - r["gf"], -r["gf"], -r["agf"], -r["won"], -r["away_won"],
                     -sum(rows[o]["points"] for o in r["met"]), r["club"])
    table = sorted(rows.values(), key=key)
    for place, r in enumerate(table, 1):
        r["place"] = place
        for gone in ("met", "agf", "away_won"):
            del r[gone]
    return table


def bracket(comp: str, matches: list[dict[str, Any]], champion: str | None = None) -> dict[str, Any]:
    """`matches` in kick-off order: {home, away, utc, hg, ag}. -> the league phase with rounds, its table, and the ties.
    A tie's last match can say who went on after a shoot-out (``through``). `champion`: the same for a final, entered by hand."""
    matches = sorted(matches, key=lambda m: m["utc"])
    size = ROUNDS[comp] * CLUBS // 2
    league, rest = [dict(m) for m in matches[:size]], matches[size:]
    seen: Counter = Counter()
    for m in league:
        m["round"] = max(seen[m["home"]], seen[m["away"]]) + 1
        seen[m["home"]] += 1
        seen[m["away"]] += 1
    table = league_table(league)
    pairs: dict[frozenset, list] = {}
    for m in rest:
        pairs.setdefault(frozenset((m["home"], m["away"])), []).append(m)
    order, ties = list(pairs.values()), {}
    for stage in STAGES:
        ties[stage] = [_tie(legs) for legs in order[:TIES[stage]]]
        order = order[TIES[stage]:]
    for tie in (tie for listed in ties.values() for tie in listed):
        if tie["winner"] is None and tie["played"]:
            tie["winner"] = tie["legs"][-1].get("through")
    # A tie level on aggregate went to extra time or penalties, which the list does not say: the winner is who plays on.
    for stage, after in zip(STAGES, STAGES[1:]):
        on = {club for tie in ties[after] for club in tie["clubs"]}
        for tie in ties[stage]:
            if tie["winner"] is None and tie["played"] and len(on & set(tie["clubs"])) == 1:
                tie["winner"] = (on & set(tie["clubs"])).pop()
    for tie in ties["final"]:
        if tie["winner"] is None and tie["played"] and champion in tie["clubs"]:
            tie["winner"] = champion
    return {"league": league, "table": table, "ties": ties, "done": all(m["hg"] is not None for m in league) and len(league) == size}


def _tie(legs: list[dict[str, Any]]) -> dict[str, Any]:
    """`clubs`: the one at home in the second leg first (the final: as listed)."""
    clubs = [legs[-1]["home"], legs[-1]["away"]] if len(legs) > 1 else [legs[0]["away"], legs[0]["home"]]
    goals = dict.fromkeys(clubs, 0)
    for m in legs:
        if m["hg"] is not None:
            goals[m["home"]] += m["hg"]
            goals[m["away"]] += m["ag"]
    played = all(m["hg"] is not None for m in legs)
    a, b = clubs
    winner = None if not played or goals[a] == goals[b] else a if goals[a] > goals[b] else b
    return {"clubs": clubs, "legs": legs, "goals": [goals[a], goals[b]], "played": played, "winner": winner}


# ---------- odds ---------------------------------------------------------------------------------------

def rates(gap, home, model: dict[str, float], open_play=0.0):
    """Expected goals of the two sides from the strength gap; `home` 1, or 0 on neutral ground. `open_play`: how much more than
    usual is scored in the two clubs' matches (log goals)."""
    tilt = model["slope"] * np.asarray(gap, float) + model["home"] / 2 * home
    return np.exp(model["goals"] + open_play + tilt), np.exp(model["goals"] + open_play - tilt)


def held_back(lead, model: dict[str, float]):
    """What a lead from the first leg takes from the gap in the second: the side ahead has less to play for."""
    return model.get("lead", 0.0) * np.clip(lead, -3, 3)


def match_odds(gap: float, home: float, model: dict[str, float], open_play: float = 0.0) -> list[float]:
    """Home win, draw, away win."""
    return score_odds(*rates(gap, home, model, open_play), model)


# Five points and weights that stand for a normal spread (Gauss-Hermite).
_POINTS, _SHARES = np.polynomial.hermite_e.hermegauss(5)
_SHARES = _SHARES / _SHARES.sum()


def score_odds(a: float, b: float, model: dict[str, float] | None = None) -> list[float]:
    """Home win, draw, away win from the two sides' expected goals: over how well the two clubs are known (`shock`), with the low
    scores (`rho`) and the draws (`draws`) moved from what two Poissons give to what the competitions have."""
    model = model or {}
    k = np.arange(GOALS + 1)
    fact = np.array([math.factorial(i) for i in k], float)
    out, rho = np.zeros(3), model.get("rho", 0.0)
    for point, share in zip(_POINTS, _SHARES):
        turn = math.exp(model.get("slope", 0.0) * math.sqrt(2) * model.get("shock", 0.0) * point)
        x, y = a * turn, b / turn
        grid = np.outer(np.exp(-x) * x ** k / fact, np.exp(-y) * y ** k / fact)
        grid[:2, :2] *= [[1 - x * y * rho, 1 + x * rho], [1 + y * rho, 1 - rho]]
        out += share * np.array([np.tril(grid, -1).sum(), np.trace(grid), np.triu(grid, 1).sum()]) / grid.sum()
    out[1] *= math.exp(model.get("draws", 0.0))
    return [float(v) for v in out / out.sum()]


def _per_club(names: list[str], known: dict[str, float] | None) -> np.ndarray:
    return np.array([(known or {}).get(c, 0.0) for c in names])


def _league(state: dict[str, Any], s: np.ndarray, ground: np.ndarray, model: dict[str, float], rng: np.random.Generator, pace: np.ndarray):
    """The rest of the league phase in every run: each club's place, the clubs in order, their points, and per match still to be
    played (its place in the list) who won it, 1 the home side."""
    names = [r["club"] for r in state["table"]]
    at, runs = {c: i for i, c in enumerate(names)}, len(s)
    pts, gd, gf, agf = (np.zeros((runs, len(names)), int) for _ in range(4))
    won_by = {}
    for i, m in enumerate(state["league"]):
        h, a = at[m["home"]], at[m["away"]]
        if m["hg"] is None:
            la, lb = rates(s[:, h] - s[:, a] + ground[h], 1, model, pace[h] + pace[a])
            x, y = rng.poisson(la), rng.poisson(lb)
            won_by[i] = np.sign(x - y)
        else:
            x, y = np.full(runs, m["hg"]), np.full(runs, m["ag"])
        pts[:, h] += 3 * (x > y) + (x == y)
        pts[:, a] += 3 * (y > x) + (x == y)
        gd[:, h] += x - y
        gd[:, a] += y - x
        gf[:, h] += x
        gf[:, a] += y
        agf[:, a] += y
    if state["done"]:
        order = np.tile(np.arange(len(names)), (runs, 1))                 # the table itself, its last tie-breaks included
    else:
        order = np.argsort(-(pts * 1e9 + (gd + 200) * 1e6 + gf * 1e3 + agf + 0.9 * rng.random(pts.shape)), axis=1)
    place = np.empty_like(order)
    place[np.arange(runs)[:, None], order] = np.arange(1, len(names) + 1)
    return place, order, pts, won_by


def league_stakes(state: dict[str, Any], strength: dict[str, float], model: dict[str, float], *, edge: dict[str, float] | None = None,
                  pace: dict[str, float] | None = None, runs: int = RUNS, seed: int = 7) -> dict[int, list[dict[int, list[float]]]]:
    """Per league match still to be played (its place in the list), for its home side and its away side: line (24, 8) -> the
    chance of finishing above it now, after a home win, after a draw and after an away win."""
    rng = np.random.default_rng(seed)
    names = [r["club"] for r in state["table"]]
    s = np.array([strength[c] for c in names]) + rng.normal(0, model.get("shock", 0.0), (runs, len(names)))
    place, _, _, won_by = _league(state, s, _per_club(names, edge), model, rng, _per_club(names, pace))
    out = {}
    for i, sign in won_by.items():
        out[i] = []
        for club in (state["league"][i]["home"], state["league"][i]["away"]):
            mine = place[:, names.index(club)]
            now = {cut: float((mine <= cut).mean()) for cut in (24, 8)}
            seen = [mine[sign == k] for k in (1, 0, -1)]
            out[i].append({cut: [now[cut], *(float((v <= cut).mean()) if len(v) >= 100 else now[cut] for v in seen)] for cut in (24, 8)})
    return out


def project(state: dict[str, Any], strength: dict[str, float], model: dict[str, float], *, runs: int = RUNS, seed: int = 7,
            draw: list[str] | None = None, follow: tuple[str, ...] = (), edge: dict[str, float] | None = None,
            pace: dict[str, float] | None = None) -> dict[str, Any]:
    """The rest of the competition, `runs` times. `draw`: once the last 16 is drawn, its seeded clubs from the bracket's top to
    its bottom. `follow`: the clubs whose opponents are counted. `edge`: strength a club has at home only (artificial turf).
    `pace`: how much more than usual is scored in a club's matches (log goals a side)."""
    rng = np.random.default_rng(seed)
    names = [r["club"] for r in state["table"]]
    at = {c: i for i, c in enumerate(names)}
    # A club is not known to the last digit: each run draws its strength around the estimate.
    s = np.array([strength[c] for c in names]) + rng.normal(0, model.get("shock", 0.0), (runs, len(names)))
    ground, open_play = _per_club(names, edge), _per_club(names, pace)
    row = np.arange(runs)
    place, order, pts, won_by = _league(state, s, ground, model, rng, open_play)
    ahead = {}                          # a followed club's next league match: its place in the list, and who won it in each run
    for i, sign in won_by.items():
        for club, side in ((state["league"][i]["home"], 1), (state["league"][i]["away"], -1)):
            if club in follow and club not in ahead:
                ahead[club] = (i, side * sign)

    reach = {k: np.zeros(len(names)) for k in REACH}
    reach["top8"], reach["top24"] = (place <= 8).mean(0), (place <= 24).mean(0)
    swing = {}
    for c, (i, won) in ahead.items():
        swing[c] = {"match": i}
        for key, sign in (("win", 1), ("draw", 0), ("loss", -1)):
            seen = place[won == sign, at[c]]
            swing[c][key] = [float((seen <= 24).mean()), float((seen <= 8).mean())] if len(seen) >= 100 else None
    met = {st: {c: Counter() for c in follow} for st in STAGES}
    beat = {st: {c: Counter() for c in follow} for st in STAGES}
    spots = {st: [] for st in STAGES}
    # Per run and club, for UEFA's coefficients (`europe_coefficient.py`): 2 for a win and 1 for a draw in the matches still to be
    # played, extra time counted and a shoot-out not, and how many rounds it reaches from the last 16 on.
    earned, rounds = np.zeros((runs, len(names)), int), np.zeros((runs, len(names)), int)
    for i, sign in won_by.items():
        earned[:, at[state["league"][i]["home"]]] += 1 + sign
        earned[:, at[state["league"][i]["away"]]] += 1 - sign

    def count(stage, clubs):
        reach[stage] += np.bincount(clubs.ravel(), minlength=len(names)) / runs
        if stage != "win":                                     # the final is the last round that gives something
            for one in clubs.reshape(runs, -1).T:
                rounds[row, one] += 1

    def note(stage, high, low, won):
        """Both sides of one tie, by the part of the bracket each comes from, and who went through."""
        spots[stage].append([np.bincount(high, minlength=len(names)) / runs, np.bincount(low, minlength=len(names)) / runs])
        for c in follow:
            i = at[c]
            for mine, other in ((high, low), (low, high)):
                for k, n in enumerate(np.bincount(other[mine == i], minlength=len(names))):
                    if n:
                        met[stage][c][k] += int(n) / runs
                for k, n in enumerate(np.bincount(other[(mine == i) & (won == i)], minlength=len(names))):
                    if n:
                        beat[stage][c][k] += int(n) / runs

    known = {st: [[at[c] for c in tie["clubs"]] for tie in state["ties"][st]] for st in STAGES}
    legs = {st: {frozenset(at[c] for c in tie["clubs"]): tie for tie in state["ties"][st]} for st in STAGES}

    def swap(stage, a, b):
        """Which of b's two meets a's first: as the matches or the draw say, else by lot."""
        for x, y in known[stage]:
            for x, y in ((x, y), (y, x)):
                i = [k for k in (0, 1) if (a[:, k] == x).all()]
                j = [k for k in (0, 1) if (b[:, k] == y).all()]
                if i and j:
                    return np.full(runs, i[0] != j[0])
        if stage in fixed:
            return np.full(runs, fixed[stage](a, b))
        return rng.random(runs) < 0.5

    def play(stage, high, low):
        """The tie's winner; `high` is at home in the second leg."""
        tie = legs[stage].get(frozenset((int(high[0]), int(low[0])))) if (high == high[0]).all() and (low == low[0]).all() else None
        if tie and tie["winner"] is not None:
            return np.full(runs, at[tie["winner"]])
        gap, final = s[row, high] - s[row, low], stage == "final"
        pace_of = open_play[high] + open_play[low]
        lead = np.zeros(runs, int)
        for home_low in ((None,) if final else (True, False)):
            done = None
            if tie:
                done = next((m for m in tie["legs"] if m["hg"] is not None and (final or (at[m["home"]] == low[0]) == home_low)), None)
            if done:
                lead += (done["hg"] - done["ag"]) * (1 if at[done["home"]] == high[0] else -1)
                last = None
                continue
            side = 0 if final else -1 if home_low else 1
            x, y = rates(gap + (0 if final else -ground[low] if home_low else ground[high] + held_back(lead, model)), side, model, pace_of)
            last = rng.poisson(x) - rng.poisson(y)
            lead += last
            if home_low:
                earned[row, high] += 1 + np.sign(last)
                earned[row, low] += 1 - np.sign(last)
        x, y = rates(gap + (0 if final else ground[high]), 0 if final else 1, model, pace_of)
        extra = rng.poisson(x / 3) - rng.poisson(y / 3)
        if last is not None:                                   # the second leg, or the final: its result after extra time
            last = np.sign(np.where(lead == 0, last + extra, last))
            earned[row, high] += 1 + last
            earned[row, low] += 1 - last
        lead = np.where(lead == 0, extra, lead)
        return np.where((lead > 0) | ((lead == 0) & (rng.random(runs) < 0.5)), high, low)

    fixed = _fixed(draw, state, at) if draw else {}
    r16w, seeds16 = [], []
    for top, home, away in PATHS:
        hi, lo = (np.stack([order[:, p - 1] for p in pair], 1) for pair in (home, away))
        flip = swap("playoff", hi, lo)
        lo = np.where(flip[:, None], lo[:, ::-1], lo)
        won = np.stack([play("playoff", hi[:, k], lo[:, k]) for k in (0, 1)], 1)
        for k in (0, 1):
            note("playoff", hi[:, k], lo[:, k], won[:, k])
        direct = np.stack([order[:, p - 1] for p in top], 1)
        flip = swap("r16", direct, won)
        won = np.where(flip[:, None], won[:, ::-1], won)
        count("r16", direct)
        count("r16", won)
        r16w.append(np.stack([play("r16", direct[:, k], won[:, k]) for k in (0, 1)], 1))
        for k in (0, 1):
            note("r16", direct[:, k], won[:, k], r16w[-1][:, k])
        seeds16.append(np.tile(np.array(top), (runs, 1)))

    def meet(stage, a, sa, b, sb, flip):
        b, sb = (np.where(flip[:, None], q[:, ::-1], q) for q in (b, sb))
        out, seed_out = [], []
        for k in (0, 1):
            ahead = sa[:, k] < sb[:, k]                        # the better place is at home last, and is inherited
            high, low = np.where(ahead, a[:, k], b[:, k]), np.where(ahead, b[:, k], a[:, k])
            count(stage, high)
            count(stage, low)
            out.append(play(stage, high, low))
            note(stage, a[:, k], b[:, k], out[-1])
            seed_out.append(np.minimum(sa[:, k], sb[:, k]))
        return np.stack(out, 1), np.stack(seed_out, 1)

    qa, sa = meet("qf", r16w[0], seeds16[0], r16w[1], seeds16[1], swap("qf", r16w[0], r16w[1]))
    qb, sb = meet("qf", r16w[2], seeds16[2], r16w[3], seeds16[3], swap("qf", r16w[2], r16w[3]))
    semi, seeds = meet("sf", qa, sa, qb, sb, swap("sf", qa, qb))
    first = seeds[:, 0] < seeds[:, 1]
    high, low = np.where(first, semi[:, 0], semi[:, 1]), np.where(first, semi[:, 1], semi[:, 0])
    count("final", semi)
    champions = play("final", high, low)
    note("final", high, low, champions)
    count("win", champions)

    enough = {}
    for cut in (8, 24):
        inside, total = Counter(), Counter()
        for p, n in zip(*np.unique(pts[place <= cut], return_counts=True)):
            inside[int(p)] = int(n)
        for p, n in zip(*np.unique(pts, return_counts=True)):
            total[int(p)] = int(n)
        enough[cut] = [[p, inside[p] / total[p]] for p in sorted(total) if total[p] >= runs / 100]
    return {
        "reach": {c: {k: float(reach[k][i]) for k in REACH} for c, i in at.items()},
        "places": {c: [float(v) for v in np.bincount(place[:, i], minlength=len(names) + 1)[1:] / runs] for c, i in at.items()},
        "points": {c: float(pts[:, i].mean()) for c, i in at.items()},
        "enough": enough,
        "swing": swing,
        # Per stage and followed club: (opponent, chance of meeting it, chance of going through when they meet).
        "met": {st: {c: sorted(((names[k], p, beat[st][c][k] / p) for k, p in v.items()), key=lambda q: -q[1]) for c, v in by.items()} for st, by in met.items()},
        "spots": {st: [[{names[k]: float(p) for k, p in enumerate(side) if p >= 0.005} for side in spot] for spot in v] for st, v in spots.items()},
        "runs": runs,
        "each": {"clubs": names, "earned": earned, "rounds": rounds, "place": place},
    }


def _fixed(draw, state, at):
    """`draw` (the last 16's seeded clubs, top to bottom) -> per stage, whether the second group's order is turned."""
    where = {at[c]: i for i, c in enumerate(draw)}                       # club -> its spot, 0-7
    tie_of = {}
    for tie in state["ties"]["r16"]:
        spot = next((where[at[c]] for c in tie["clubs"] if at[c] in where), None)
        for c in tie["clubs"]:
            tie_of[at[c]] = spot
    group = lambda clubs, size: [min(tie_of[int(c)] // size for c in np.unique(clubs[:, k])) for k in (0, 1)]
    return {"qf": lambda a, b: group(a, 2)[0] != group(b, 2)[0], "sf": lambda a, b: group(a, 4)[0] != group(b, 4)[0]}

