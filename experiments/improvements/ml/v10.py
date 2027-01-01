"""v10.0's constants: box share, shots (OBOS-ligaen) and European matches in the live model's structure. Protocol: v10.md. Project environment, after plain_terms.py build and europe_rating.py surprises.

    PYTHONPATH=src python experiments/improvements/ml/v10.py identity
    PYTHONPATH=src python experiments/improvements/ml/v10.py fit ref|two|v10 [WORKERS]; then score
    PYTHONPATH=src python experiments/improvements/ml/v10.py parity [shots] [box] [europe]; ahead      # src/ against this engine; box share on matches weeks and months ahead
    PYTHONPATH=src python experiments/improvements/ml/v10.py release [WORKERS]; gate; amounts      # gate: do the release's moved constants hold on seasons they have not seen? amounts: with v9.1's kept
"""
import inspect
import json
import sys
import textwrap
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import europe_rating as er  # noqa: E402  (first: it needs market_oos.py's own engine)

BASE = er.mo.Engine
import plain  # noqa: E402

mo, sm, H = plain.mo, plain.sm, Path("experiments/improvements/out/ml/v10")
SEASONS = range(2023, 2027)
V91 = {**mo.SHIPPED, "k": 30, "xg_alpha": .30, **sm.OFF, "eu": 0, "t_box share": 0}      # the live constants from 2022 on; the older era's stay 20 and .45
ARMS = {"ref": (False, False), "two": (True, False), "v10": (True, True)}


def patched(src, *swaps):
    for old, new in swaps:
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    space = dict(vars(mo))
    exec(src, space)
    return space


LOOP = ("for day in self.days[season]:", "for day, abroad in self.dated[season]:")


class Engine(plain.Engine):
    signal = "shots"

    def __init__(self, world, **k):
        super().__init__(world, vlag=1, shipped=True)
        self.set_events(er.events(er.norwegian()))
        self.obos = {m for m, lg in zip(self.ids, self.league) if lg == "obosligaen"}

    set_events, when = er.Engine.set_events, er.Engine.when

    def shot_goals(self, _):
        return self._cached(("extra",), self._shot_goals)

    fade = .5 ** (1 / 60)                                     # None: the rate since 2015, as in the fits above `amounts` (v10.md)

    def _shot_goals(self):
        counts = {m: (v[0][0], v[1][0]) for m, v in self.world.nshots.items() if m in self.obos}
        if self.fade is None:
            return self._worth(counts, lambda v: v)
        out, s = {}, [0.0, 0.0, 0]
        for z, (m, *_) in enumerate(self.order):
            v = counts.get(self.ids[z])
            if v and s[2] >= sm.MIN:
                out[self.ids[z]] = tuple(q * s[1] / s[0] for q in v)
            if v and (on := mo.on_pitch(m)) is not None:
                s = [s[0] * self.fade + sum(v), s[1] * self.fade + on.home_goals + on.away_goals, s[2] + 1]
        return out

    def elo(self, p):
        names = ("k", "home", "reg", "relreg", "relpull", "xg_alpha", "xg_margin", "xg_smooth", "pen_w", "seed_spread", "seed_offset", "eu")
        return self._cached(("elo", *(p[n] for n in names)), lambda: self._elo(p))

    def goals(self, p):
        names = ("ak", "ak_xg", "ahome", "base", "cap", "areg", "areg_obos", "arelreg", "vpull", "vpull_obos", "divgap", "newcomer", "alpha", "fin", "boost", "btau", "keep_w", "keep_n", "man", "xt", "pen_w", "sh", "eu")
        self._mix = (p["sh"], self.shot_goals(0)) if p["sh"] else None
        return self._cached(("goals", *(p[n] for n in names)), lambda: self._goals(p))

    _elo = patched(textwrap.dedent(inspect.getsource(BASE._elo)), LOOP, ("            for _, h, a, _, _ in day:\n", '''            if p["eu"]:
                for _, c, beyond, *_ in abroad:
                    if c in ratings:
                        ratings[c] += p["eu"] * (p["k"] if season >= 2022 else 20.0) * beyond
            for _, h, a, _, _ in day:
'''), ("k, alpha = (30.0, 0.30) if season >= 2022 else (20.0, 0.45)", 'k, alpha = (p["k"], p["xg_alpha"]) if season >= 2022 else (20.0, 0.45)'))["_elo"]
    _goals = patched(textwrap.dedent(inspect.getsource(BASE._goals)), LOOP, ("                            obs_h, obs_a = (1 - alpha) * obs_h + alpha * s[0], (1 - alpha) * obs_a + alpha * s[1]\n"[4:], '''                        if self._mix and mid in self._mix[1]:
                            z, worth = self._mix[0], self._mix[1][mid]
                            s = ((1 - z) * s[0] + z * worth[0], (1 - z) * s[1] + z * worth[1])
                        obs_h, obs_a = (1 - alpha) * obs_h + alpha * s[0], (1 - alpha) * obs_a + alpha * s[1]
'''), ("            day = [g for g in day if g[0] >= 0]\n", '''            if p["eu"]:
                for _, c, _, a, b, x, y, xg in abroad:
                    if c in attack:
                        step = p["eu"] * p["ak"] * (p["ak_xg"] if xg else 1.0)
                        if xg and alpha:
                            a, b = (1 - alpha) * a + alpha * xg[0], (1 - alpha) * b + alpha * xg[1]
                        attack[c] += step * max(-cap, min(cap, a - x))
                        defence[c] -= step * max(-cap, min(cap, b - y))
            day = [g for g in day if g[0] >= 0]
'''))["_goals"]


def space(new, eu):
    mo.SPACE.update({k: ((0,), 0, 0, 0, False, None) for k in ("sh0", "sot", "esh", "eu", "sh", "t_box share")})
    mo.SPACE["k_xg"] = ((1,), 1, 1, mo.FREE, False, None)
    if new:
        mo.SPACE["sh"] = ((0, .1, .2, .3, .5), 0, .2, 0, False, None)
        mo.SPACE["t_box share"] = ((0, .5, 1, 1.5, 2), 0, 1, 0, False, None)
    if eu:
        mo.SPACE["eu"] = ((.5,), .5, .5, mo.FREE, False, None)


def cost_of(season, new, eu):
    """An engine on the seasons before `season`, and what constants cost there."""
    mo.no_odds()
    space(new, eu)
    world = mo.load_world().before(season)
    assert max(s.season for s in world.slices) == season - 1
    e = Engine(world)
    e.year = season
    k = np.nonzero((e.season >= mo.FIT_FROM) & (e.y >= 0))[0]
    return e, lambda q: -np.log(e.odds(q)[k, e.y[k]]).sum() + mo.penalty(q)


def descend(a):
    season, p, new, eu = a
    _, cost = cost_of(season, new, eu)
    p = {n: p.get(n, s[1]) for n, s in mo.SPACE.items()}
    p |= {"k_xg": 1, "eu": .5 if eu else 0} | ({"sh": .2, "t_box share": 1} if new else {"sh": 0, "t_box share": 0})
    best = cost(p)
    for _ in range(12):
        moved = False
        for name, (values, *_, needs) in mo.SPACE.items():
            if needs and not any(p[x] for x in needs.split()):
                continue
            for v in values:
                if v != p[name] and (c := cost({**p, name: v})) < best - 1e-9:
                    best, p, moved = c, {**p, name: v}, True
        if not moved:
            break
    return season, float(best), p


def identity():
    mo.no_odds()
    world = mo.load_world()
    e, plain_engine = Engine(world), BASE(world, vlag=1, shipped=True)
    a, b = e.odds(V91), plain_engine.odds(mo.SHIPPED)
    e.year = 2027
    on = e.odds({**V91, "sh": .3, "eu": .5, "t_box share": 1})
    print("all off against v9.1's engine, largest difference:", abs(a - b).max(), "; all on, mean change of the home odds in 2026:", abs(on - b)[e.season == 2026, 0].mean().round(4))


def fit(name, workers=6):
    H.mkdir(parents=True, exist_ok=True)
    jobs = [(T, c, *ARMS[name]) for T in SEASONS for c in plain.starts(T)]
    with ProcessPoolExecutor(int(workers)) as pool:
        got = list(pool.map(descend, jobs))
    (H / f"{name}.json").write_text(json.dumps([{"season": T, "cost": c, "constants": p} for T, c, p in got]))
    print(name, len(jobs), "fits")


def score():
    mo.no_odds()
    e = Engine(mo.load_world())
    ends = {n: json.loads((H / f"{n}.json").read_text()) for n in ARMS}

    def lost(r):
        e.year = r["season"]
        return plain.loss(e, e.odds(r["constants"]))[e.season == r["season"]]
    each = {n: {T: [lost(r) for r in v if r["season"] == T] for T in SEASONS} for n, v in ends.items()}
    best = {n: {T: min((r for r in v if r["season"] == T), key=lambda r: r["cost"]) for T in SEASONS} for n, v in ends.items()}
    print("picked:", {n: {T: {k: r["constants"][k] for k in ("t_box share", "sh")} for T, r in v.items()} for n, v in best.items() if n != "ref"})
    for a, b in (("v10", "ref"), ("two", "ref"), ("v10", "two")):
        v, w = np.zeros(len(e.y)), np.zeros(len(e.y))
        for T in SEASONS:
            k = e.season == T
            v[k] = lost(best[a][T]) - lost(best[b][T])
            w[k] = np.mean([x - y for x, y in zip(each[a][T], each[b][T])], axis=0)
        plain.report(f"{a} against {b}, mean over the starts", e, w)
        plain.report(f"{a} against {b}, best place", e, v)


def parity(*on):
    """The live model's odds (src/) against this engine's, v9.1's constants and the additions named: shots, box, europe."""
    from elitetracker import pipeline as pl
    from elitetracker.model.backtest import shipped_cards
    mo.no_odds()
    e = Engine(mo.load_world())
    e.year = 2027
    q = e.odds({**V91, "sh": .5 * ("shots" in on), "t_box share": .5 * ("box" in on), "eu": .5 * ("europe" in on)})
    extra = {"counts": pl.shot_count_table() if "shots" in on else {}}
    if hasattr(pl, "box_gap_table"):
        extra["box_gaps"] = pl.box_gap_table() if "box" in on else {}
    if hasattr(pl, "europe_events"):
        extra["europe"] = pl.europe_events() if "europe" in on else []
    _, live = shipped_cards(pl.load_slices(), {t: s.rating for t, s in pl.seed_ratings().items()}, score_from_season=2016, shots=pl.shot_table(), values=pl.market_values(),
                            stakes=pl.prediction_shifts(), playoffs=pl.playoff_played(), reds=pl.red_table(), threat=pl.threat_table(), **extra)
    d = {T: [abs(live.predictions[m][0].home_win - q[z, 0]) for z, m in enumerate(e.ids) if m in live.predictions and e.season[z] == T] for T in range(2016, 2027)}
    print("live against research,", on or "nothing added", "largest difference in a home win:", {T: float(f"{max(v):.1e}") for T, v in d.items()})
    base, _ = plain.loss(e, e.odds(V91)), 0
    plain.report("live against v9.1", e, np.array([-np.log({0: p.home_win, 1: p.draw, 2: p.away_win}[int(y)]) if y >= 0 and (p := live.predictions.get(m, (None,))[0]) else b for m, y, b in zip(e.ids, e.y, base)]) - base)


def ahead_of(T):
    """Eliteserien `T` priced from the first of every month by src/: how long before kick-off, the loss without box share, the loss with it."""
    from elitetracker import pipeline as pl
    from elitetracker.model.elo import EloConfig, era_config
    from elitetracker.model.pricing import elo_odds, match_odds
    from elitetracker.model.ratings import build_rating_table
    from elitetracker.simulation.history import as_of_date
    root, careers = pl.NORMALIZED_DIR, pl.build_all_careers()
    seeds, prior, out = pl._season_seeds(careers, T), pl.prior_attack_defence(root, T), []
    everything = [m for s in pl.load_slices() if s.season == T for m in s.matches]
    league = [m for s in pl.load_slices() if s.season == T and s.league == "eliteserien" for m in s.matches]
    result = {m.match_id: m for m in league if m.played}
    for day in [f"{T}-{month:02d}-{d:02d}" for month in range(3, 13) for d in (1, 15)]:
        then = as_of_date(everything, day)
        ratings, ad = build_rating_table(seeds, then, shots=pl.shot_table()), prior.copy().replay(then)
        ours = as_of_date(league, day)
        gaps = pl.fixture_box_gaps("eliteserien", T, ours)
        for m in ours:
            if not m.played and m.match_id in gaps and (r := result.get(m.match_id)):
                elo = elo_odds(m, ratings[m.home_id], ratings[m.away_id], era_config(T, EloConfig()), "eliteserien")
                y = "home_win" if r.home_goals > r.away_goals else "draw" if r.home_goals == r.away_goals else "away_win"
                loss = [-np.log(match_odds(elo, ad, m, box_gap=g).odds.of(y)) for g in (None, gaps[m.match_id])]
                out.append(((np.datetime64(m.date) - np.datetime64(day)).astype(int), *loss, T, m.match_id))
    return out


def ahead():
    with ProcessPoolExecutor(6) as pool:
        rows = [r for part in pool.map(ahead_of, range(2021, 2027)) for r in part]
    for a, b in ((1, 14), (15, 30), (31, 60), (61, 100), (101, 150), (151, 300)):
        k = [r for r in rows if a <= r[0] <= b]
        d = np.array([r[2] - r[1] for r in k])
        by = {}
        for r in k:                                           # a match is priced from several days: one mean a match
            by.setdefault(r[4], []).append(r[2] - r[1])
        v = np.array([np.mean(x) for x in by.values()])
        print(f"{a:3d}-{b:3d} days ahead: {len(k):5d} prices, {len(v)} matches, box share {d.mean():+.4f}, a match {v.mean():+.4f} (t {plain.tval(v):+.1f})")


def give_back(p, cost):
    """Back to v9.1's value wherever that costs less than 1, the cheapest first."""
    p = dict(p)
    while True:
        now = cost(p)
        back = {n: cost({**p, n: V91[n]}) - now for n in p if n in V91 and p[n] != V91[n] and n not in ("sh", "eu", "t_box share")}
        if not back or min(back.values()) >= 1:
            return p, back
        n = min(back, key=back.get)
        p[n] = V91[n]


def winter(T):
    """The release's rule on the seasons before `T`, and v9.1's constants with the three amounts fitted there."""
    places = [r for r in json.loads((H / "v10.json").read_text()) if r["season"] == T]
    _, cost = cost_of(T, *ARMS["v10"])
    p, _ = give_back(min(places, key=lambda r: r["cost"])["constants"], cost)
    kept = min(({**V91, "eu": .5, "sh": s, "t_box share": b} for s in (0, .1, .2, .3, .5) for b in (0, .5, 1, 1.5, 2)), key=cost)
    return T, p, kept


def gate():
    with ProcessPoolExecutor(4) as pool:
        got = {T: (p, kept) for T, p, kept in pool.map(winter, SEASONS)}
    mo.no_odds()
    e = Engine(mo.load_world())
    arms = {"moved": lambda T: got[T][0], "kept": lambda T: got[T][1], "v9.1": lambda T: V91}
    L = {n: np.zeros(len(e.y)) for n in arms}
    for T in SEASONS:
        e.year = T
        for n, of in arms.items():
            L[n][e.season == T] = plain.loss(e, e.odds(of(T)))[e.season == T]
        print(T, "moved:", {n: (V91.get(n), v) for n, v in got[T][0].items() if v != V91.get(n)}, "| kept:", {n: got[T][1][n] for n in ("sh", "t_box share")})
    for a, b in (("moved", "kept"), ("kept", "v9.1"), ("moved", "v9.1")):
        plain.report(f"{a} against {b}", e, L[a] - L[b])


def amounts():
    """v9.1's constants; the amounts of the three, fitted on every season to 2026. Then each amount as it stands against v9.1, for the size (in view of the same seasons)."""
    _, cost = cost_of(2027, *ARMS["v10"])
    table = {(s, b): cost({**V91, "eu": .5, "sh": s, "t_box share": b}) for s in (0, .1, .2, .3, .5) for b in (0, .5, 1, 1.5, 2)}
    print("v9.1:", round(cost(V91), 2), "; best:", sorted((round(c, 2), k) for k, c in table.items())[:6], "; without shots:", round(table[0, .5], 2), "; without box share:", round(min(table[s, 0] for s in (.1, .2, .3, .5)), 2))
    mo.no_odds()
    e = Engine(mo.load_world())
    e.year, base = 2027, None
    base = plain.loss(e, e.odds(V91))
    for lab, q in (("shots .3", {"sh": .3}), ("shots .5", {"sh": .5}), ("box share .5", {"t_box share": .5}), ("box share 1", {"t_box share": 1}), ("European matches .5", {"eu": .5}),
                   ("all: .3, .5, .5", {"sh": .3, "t_box share": .5, "eu": .5}), ("all: .5, .5, .5", {"sh": .5, "t_box share": .5, "eu": .5})):
        plain.report(lab, e, plain.loss(e, e.odds({**V91, **q})) - base)


def release(workers=12):
    T = 2027
    pool_of = [plain.bare(json.loads(f.read_text())["constants"]) for f in sorted(sm.PLAIN.glob("fit_full_2027_*.json"))] + plain.starts(2026) + [{k: v for k, v in V91.items() if k in mo.SPACE}]
    jobs = [(T, c, *ARMS["v10"]) for c in pool_of]
    with ProcessPoolExecutor(int(workers)) as pool:
        got = list(pool.map(descend, jobs))
    _, cost = cost_of(T, *ARMS["v10"])
    (H / "release_places.json").write_text(json.dumps([{"cost": c, "constants": p} for _, c, p in got]))
    print("v9.1's constants with nothing new:", round(cost(V91), 2), "; with the three added:", {(b, s): round(cost({**V91, "eu": .5, "sh": s, "t_box share": b}), 2) for b in (.5, 1) for s in (.2, .3, .5)})
    print("places:", sorted(round(c, 2) for _, c, _ in got), "; from v9.1's own:", round(got[-1][1], 2))
    _, best, p = min(got, key=lambda r: r[1])
    p, back = give_back(p, cost)
    print("best", round(best, 2), "; after giving back what costs under 1:", round(cost(p), 2))
    print("moved:", {n: (V91.get(n), p[n], round(back[n], 1) if n in back else None) for n in p if p[n] != V91.get(n)})
    (H / "release.json").write_text(json.dumps(p, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"identity": identity, "fit": lambda: fit(*a[1:3]), "score": score, "release": lambda: release(*a[1:2]), "gate": gate, "amounts": amounts, "parity": lambda: parity(*a[1:]), "ahead": ahead}[a[0]]()
