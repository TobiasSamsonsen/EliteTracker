"""Should matches in UEFA's competitions move a club's league rating? Protocol: europe_rating.md. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/europe_rating.py surprises FOLDER      # FOLDER holds data/raw/europe_*.json -> out/ml/europe_rating/
    PYTHONPATH=src python experiments/improvements/ml/europe_rating.py check
    PYTHONPATH=src python experiments/improvements/ml/europe_rating.py norway v9.1|leak-free
    PYTHONPATH=src python experiments/improvements/ml/europe_rating.py filter FOLDER SHARE; then abroad
"""
import datetime as dt
import inspect
import json
import math
import sys
import textwrap
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements"]
import market_oos as mo  # noqa: E402

H = Path("experiments/improvements/out/ml/europe_rating")
SHARES, ABROAD = (0, .1, .25, .5, 1), (0, .25, .5, 1, 2)
MU = 1.38                                                    # `europe_state.run`'s goals a side in an even match
SEASONS = range(2019, 2027)


# ------------------------------------------------------------ the engine with European matches in its ratings
def expected(g):
    """The gap in log goals -> goals for, goals against, and the score (win 1, draw half) two Poissons give."""
    lam, mu, k = MU * math.exp(g / 2), MU * math.exp(-g / 2), np.arange(16)
    f = np.array([math.factorial(i) for i in k], float)
    t = np.outer(math.exp(-lam) * lam ** k / f, math.exp(-mu) * mu ** k / f)
    return lam, mu, (np.tril(t, -1).sum() + np.trace(t) / 2) / t.sum()


def events(rows, early=0):
    """`surprises.json`'s rows -> (day, club, score beyond expected, goals for beyond expected, against, has xG), the club's own view. `early`: days too soon, a leak on purpose."""
    out = []
    for r in rows:
        lam, mu, s = expected(r["gap"])
        for club, sign in ((r["h"], 1), (r["a"], -1)):
            if club:
                (a, b), (x, y) = (r["goals"], (lam, mu)) if sign == 1 else (r["goals"][::-1], (mu, lam))
                xg = r["xg"] and (r["xg"] if sign == 1 else r["xg"][::-1])
                day = (dt.date.fromisoformat(r["day"]) - dt.timedelta(days=early)).isoformat()
                out.append((day, club, mo.actual_score(a, b) - (s if sign == 1 else 1 - s), a, b, x, y, xg))
    return sorted(out, key=lambda e: e[:2])


def patched(name, *swaps):
    src = textwrap.dedent(inspect.getsource(getattr(mo.Engine, name)))
    for old, new in (("for day in self.days[season]:", "for day, abroad in self.dated[season]:"), *swaps):
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    space = dict(vars(mo))
    exec(src, space)
    return space[name]


class Engine(mo.Engine):
    """`eu`: how much of a league match a European one counts. `eu_parts`: (Elo, goals) each on or off."""

    def __init__(self, world, rows=(), early=0, **k):
        super().__init__(world, **k)
        self.eu_parts = (1, 1)
        self.set_events(events(rows, early))

    def set_events(self, ev):
        self.dated, self._cache = {}, {}
        for season, days in self.days.items():
            mine, i, out = [e for e in ev if e[0][:4] == str(season)], 0, []
            for day in days:
                on = self.when[day[0][4]]
                j = i
                while j < len(mine) and mine[j][0] < on:
                    j += 1
                out.append((day, mine[i:j]))
                i = j
            self.dated[season] = [*out, ([], mine[i:])]                                       # after the last round, before the winter

    @property
    def when(self):
        if not hasattr(self, "_when"):
            self._when = {m.match_id: m.date for s in self.world.slices for m in s.matches} | {m.match_id: m.date for g in self.world.playoffs.values() for m in g}
        return self._when

    def elo(self, p):
        names = ("k", "k_xg", "home", "reg", "relreg", "relpull", "xg_alpha", "xg_margin", "xg_smooth", "pen_w", "seed_spread", "seed_offset")
        eu = p.get("eu", 0) * self.eu_parts[0]
        return self._cached(("elo", eu, *(p[n] for n in names)), lambda: self._elo({**p, "eu": eu}))

    def goals(self, p):
        names = ("ak", "ak_xg", "ahome", "base", "cap", "areg", "areg_obos", "arelreg", "vpull", "vpull_obos", "divgap", "newcomer", "alpha", "fin", "boost", "btau", "keep_w", "keep_n", "man", "xt", "pen_w")
        eu = p.get("eu", 0) * self.eu_parts[1]
        return self._cached(("goals", eu, *(p[n] for n in names)), lambda: self._goals({**p, "eu": eu}))

    _elo = patched("_elo", ("            for _, h, a, _, _ in day:\n", '''            if p["eu"]:
                for _, c, beyond, *_ in abroad:
                    if c in ratings:
                        ratings[c] += p["eu"] * ((30.0 if season >= 2022 else 20.0) if self.shipped else p["k"]) * beyond
            for _, h, a, _, _ in day:
'''))
    _goals = patched("_goals", ("            day = [g for g in day if g[0] >= 0]\n", '''            if p["eu"]:
                for _, c, _, a, b, x, y, xg in abroad:
                    if c in attack:
                        step = p["eu"] * p["ak"] * (p["ak_xg"] if xg else 1.0)
                        if xg and alpha:
                            a, b = (1 - alpha) * a + alpha * xg[0], (1 - alpha) * b + alpha * xg[1]
                        attack[c] += step * max(-cap, min(cap, a - x))
                        defence[c] -= step * max(-cap, min(cap, b - y))
            day = [g for g in day if g[0] >= 0]
'''))


# ------------------------------------------------------------ what each European match showed beyond the expected
def sources(folder):
    import europe_odds as e
    e.RAW, e.COEF = Path(folder) / "data/raw", Path(folder) / "data/raw/uefa_coefficients.json"
    import europe_level as lv
    import europe_state as st
    matches, coef, country = st.load()
    ids, raw = lv.our_ids(matches)
    xg = lv.league_xg(matches, ids, raw)
    return st, matches, coef, country, xg


def surprises(folder):
    H.mkdir(parents=True, exist_ok=True)
    st, matches, coef, country, xg = sources(folder)
    said = st.run(matches, coef, country, st.home(matches, xg=xg))
    gap, var = dict(zip(said["id"].tolist(), said["m"].tolist())), dict(zip(said["id"].tolist(), said["v"].tolist()))
    club = {}
    world = mo.load_world()
    ours = {t: n for s in world.slices for m in s.matches for t, n in zip(mo.team_ids(m), (m.home, m.away))}
    for m in matches:
        if m["comp"]:
            for c, n in ((m["h"], m["hn"]), (m["a"], m["an"])):
                if country.get(c) == "NOR":
                    club[c] = c if c in ours else next((t for t, o in ours.items() if o == n or {"Odds Ballklubb": "Odd", "FK Haugesund": "Haugesund"}.get(n) == o), None)
    print("clubs:", {ours.get(v, "MISSING"): k for k, v in club.items()})
    rows = [dict(id=m["id"], day=m["utc"][:10], country=[country.get(m["h"]), country.get(m["a"])], club=[m["h"], m["a"]], h=club.get(m["h"]), a=club.get(m["a"]), gap=gap[m["id"]], var=var[m["id"]], goals=[m["hg"], m["ag"]],
                 xg=[float(v) for v in m["xg"]] if m["xg"] else None, comp=m["comp"]) for m in matches if m["comp"]]
    (H / "surprises.json").write_text(json.dumps(rows))
    d = np.array([[r["goals"][0] - r["goals"][1], *expected(r["gap"])] for r in rows])
    n = np.array([bool(r["h"] or r["a"]) for r in rows])
    for lab, k in (("all", n >= 0), ("Norwegian", n)):
        x = d[k, 1] - d[k, 2]
        print(f"{lab}: {k.sum()} matches, goal difference on the expected one: slope {(x @ d[k, 0]) / (x @ x):.2f}, left over {(d[k, 0] - x).mean():+.2f} for the home side")
    ev = events([r for r in rows if r["h"] or r["a"]])
    print("the Norwegian clubs' own view:", len(ev), "matches, goals beyond expected", round(np.mean([(a - x) - (b - y) for *_, a, b, x, y, _ in ev]), 2), "points beyond expected", round(np.mean([v[2] for v in ev]), 3))


def norwegian():
    return [r for r in json.loads((H / "surprises.json").read_text()) if r["h"] or r["a"]]


def constants(T):
    f = Path("experiments/improvements/out/ml/plain/fair") / f"ref_{T}.json"
    return json.loads(f.read_text())["constants"] if f.exists() else mo.constants("full", T)["constants"]


def baseline(lab, rows, early=0):
    world = mo.load_world()
    clean = lambda c: {n: c.get(n, s[1]) for n, s in mo.SPACE.items()}
    if lab == "v9.1":
        return Engine(world, rows, early, vlag=1, shipped=True), dict.fromkeys(range(2017, 2027), mo.SHIPPED)
    return Engine(world, rows, early), {T: clean(constants(T)) for T in range(2017, 2027)}


def check():
    rows = norwegian()
    for lab in ("v9.1", "leak-free"):
        e, P = baseline(lab, rows)
        plain = mo.Engine(e.world, **(dict(vlag=1, shipped=True) if lab == "v9.1" else {}))
        p = P[2025]
        print(lab, "a share of 0 against market_oos.py, largest difference:", np.nanmax(abs(e.odds({**p, "eu": 0}) - plain.odds(p))), "; a share of 1:", round(float(np.nanmax(abs(e.odds({**p, "eu": 1}) - plain.odds(p)))), 3))
        used = sum(len(a) for v in e.dated.values() for _, a in v)
        print("  European matches put in:", used, "of", len(events(rows)))
        rng = np.random.default_rng(1)
        for early in (0, 5):
            for day in ("2022-09-01", "2025-08-20"):
                noisy = [{**r, "goals": rng.integers(0, 7, 2).tolist(), "xg": r["xg"] and rng.uniform(0, 5, 2).tolist()} if r["day"] >= day else r for r in rows]
                a, b = Engine(e.world, rows, early, vlag=e.vlag, shipped=e.shipped), Engine(e.world, noisy, early, vlag=e.vlag, shipped=e.shipped)
                q, z = a.odds({**p, "eu": 1}), b.odds({**p, "eu": 1})
                diff = np.nan_to_num(abs(q - z)).max(1) > 0
                print(f"  {'planted leak' if early else 'real'}: noise in European scores from {day}: changed up to it {(diff & (a.date <= day)).sum()} of {(a.date <= day).sum()}, after {(diff & (a.date > day)).sum()} of {(a.date > day).sum()}")


# ------------------------------------------------------------ Norway
def loss(e, q):
    return -np.log(np.maximum(q[np.arange(len(e.y)), np.maximum(e.y, 0)], 1e-12))


tval = lambda v: v.mean() / (v.std(ddof=1) / len(v) ** .5) if len(v) > 1 and v.std() else 0.0


def boot(v, day):
    days, at = np.unique(day, return_inverse=True)
    a, n = np.bincount(at, v), np.bincount(at)
    i = np.random.default_rng(0).integers(0, len(days), (4000, len(days)))
    return np.quantile(a[i].sum(1) / n[i].sum(1), [.025, .975])


def recent(e, rows):
    """Matches with a club that played in Europe in the year before."""
    seen = defaultdict(list)
    for r in rows:
        for c in (r["h"], r["a"]):
            if c:
                seen[c].append(r["day"])
    return np.array([any(f"{int(m.date[:4]) - 1}{m.date[4:]}" <= d < m.date for t in mo.team_ids(m) for d in seen.get(t, ())) for m, _, _ in e.order])


def line(label, v, k, e, touched):
    f = lambda g: f"{v[k & g].mean():+.4f} (t {tval(v[k & g]):+.1f})"
    s = e.season
    lo, hi = boot(v[k], e.date[k])
    print(f"{label:44s} n {k.sum()} {v[k].mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {tval(v[k]):+.1f} | with a club from Europe ({(k & touched).sum()}) {f(touched)} | 2023-2026 {f(s >= 2023)} | 2025-2026 {f(s >= 2025)} | " + " ".join(f"{T % 100}: {v[k & (s == T)].mean():+.4f}" for T in SEASONS), flush=True)


def norway(lab):
    rows = norwegian()
    e, P = baseline(lab, rows)
    touched, es = recent(e, rows), e.league == "eliteserien"
    for parts, what in (((1, 1), "Elo and goals"), ((1, 0), "Elo alone"), ((0, 1), "goals alone")):
        e.eu_parts = parts
        fixed, pick, took = {s: np.zeros(len(e.y)) for s in SHARES[1:]}, np.zeros(len(e.y)), {}
        for T in SEASONS:
            k, past = e.season == T, (e.y >= 0) & (e.season < T) & (e.season >= 2016)
            L = {s: loss(e, e.odds({**P[T], "eu": s})) for s in SHARES}
            took[T] = min(L, key=lambda s: L[s][past].sum())
            pick[k] = L[took[T]][k] - L[0][k]
            for s in fixed:
                fixed[s][k] = L[s][k] - L[0][k]
        k = es & (e.y >= 0) & (e.season >= 2019)
        line(f"{lab}, {what}: picked", pick, k, e, touched)
        print("    picked:", took)
        for s, v in fixed.items():
            line(f"    always {s}", v, k, e, touched)
        o = ~es & (e.y >= 0) & (e.season >= 2019)
        print(f"    OBOS-ligaen {pick[o].mean():+.5f} (t {tval(pick[o]):+.1f}); always 0.5 {fixed[.5][o].mean():+.5f}")


# ------------------------------------------------------------ the other leagues
def filter_one(folder, share, spread=None, deal=None):
    """Every league match's gap and its variance, with European matches as observations of the club at `share`."""
    share = float(share)
    st, matches, coef, country, xg = sources(folder)
    due = defaultdict(list)
    for r in json.loads((H / "surprises.json").read_text()):
        g = r["gap"]
        c = MU * math.cosh(g / 2)
        margin, w = r["goals"][0] - r["goals"][1], st.EURO["r"]
        if r["xg"]:
            margin, w = (1 - st.EURO["xg"]) * margin + st.EURO["xg"] * (r["xg"][0] - r["xg"][1]), w * st.EURO["r_xg"]
        z, noise = max(-2.5, min(2.5, (margin - 2 * MU * math.sinh(g / 2)) / c)), r["var"] + w * 2 / c
        for club, nat, sign in zip(r["club"], r["country"], (1, -1)):
            due[nat].append((r["day"], club, sign * z, noise))
    if deal:
        rng, by = np.random.default_rng(int(deal)), defaultdict(list)
        for nat, v in due.items():
            for i, r in enumerate(v):
                by[r[0][:4]].append((nat, i))
        for places in by.values():
            for (nat, i), z in zip(places, rng.permutation([due[n][j][2] for n, j in places])):
                due[nat][i] = (*due[nat][i][:2], z, due[nat][i][3])
    for v in due.values():
        v.sort()
    print("news of a club in Europe, mean", round(np.mean([r[2] for v in due.values() for r in v]), 3), "spread", round(np.std([r[2] for v in due.values() for r in v]), 3))
    beta, members = st.EURO["beta"], defaultdict(set)
    for m in matches:
        if m["comp"] is None:
            members[m["country"], m["season"]].update((m["h"], m["a"]))

    def from_europe(k, season, day, at, x, P, seen):
        v = due.get(k, ())
        while seen[0] < len(v) and v[seen[0]][0] < day:
            _, club, z, noise = v[seen[0]]
            seen[0] += 1
            if club in at and club in members[k, season] and share:                            # news of the club against the mean of its league
                h = np.zeros(len(x))
                league = [at[c] for c in members[k, season] if c in at]
                h[league] = -beta / len(league)
                h[at[club]] += beta
                gain = P @ h
                if spread:                                                                         # the second form: the whole league answers
                    x, P = x + gain * z / (h @ gain + noise / share), P - np.outer(gain, gain) / (h @ gain + noise / share)
                else:
                    x = x.copy()
                    x[at[club]] += (h @ gain) / beta * z / (h @ gain + noise / share)
        return x, P
    src = inspect.getsource(st.home)
    for old, new in (("        season, first, base,", "        upto = [0]\n        season, first, base,"),
                     ("            H, z, noise = np.zeros((len(batch), len(x)))", "            x, P = from_europe(k, season, day, at, x, P, upto)\n            H, z, noise = np.zeros((len(batch), len(x)))")):
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    space = {**vars(st), "from_europe": from_europe}
    exec(src, space)
    told = []
    space["home"](matches, xg=xg, told=told)
    if not share:
        plain = []
        st.home(matches, xg=xg, told=plain)
        assert [t[1:] for t in plain] == [t[1:] for t in told]
        print("a share of 0 is europe_state.py's own filter to the last bit")
    europe = defaultdict(list)
    for r in json.loads((H / "surprises.json").read_text()):
        for c in r["club"]:
            europe[c].append(r["day"])
    touched = [any(f"{int(m['utc'][:4]) - 1}{m['utc'][4:10]}" <= d < m["utc"][:10] for c in (m["h"], m["a"]) for d in europe.get(c, ())) for m, _, _ in told]
    np.savez(H / (f"abroad_{share}" + (f"_deal{deal}" if deal else "") + ".npz"), gap=np.array([g for _, g, _ in told]), var=np.array([v for *_, v in told]), y=np.array([0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m, _, _ in told]),
             season=np.array([m["season"] for m, _, _ in told]), day=np.array([m["utc"][:10] for m, _, _ in told]), nat=np.array([m["country"] for m, _, _ in told]), touched=np.array(touched))
    print("share", share, len(told), "league matches,", sum(touched), "with a club from Europe")


def why():
    import europe_state as st
    d = dict(np.load(H / "abroad_0.0.npz"))
    arms = {"real": dict(np.load(H / "abroad_0.5.npz")), **{f"dealt {i}": dict(np.load(H / f"abroad_0.5_deal{i}.npz")) for i in range(1, 7)}}
    k = (d["nat"] != "NOR") & (d["season"] >= 2018)
    out = {n: np.zeros(len(d["y"])) for n in arms}
    for lo, hi in ((2018, 2020), (2021, 2023), (2024, 2026)):
        past = np.nonzero((d["nat"] != "NOR") & (d["season"] < lo) & (d["season"] >= lo - 4))[0]
        past = np.sort(np.random.default_rng(0).permutation(past)[:12000])
        w = st.newton(lambda w: st.loss(st.odds(d["gap"][past], d["var"][past], w), d["y"][past]), st.START, np.full(5, 1e-4), steps=8)
        s = (d["season"] >= lo) & (d["season"] <= hi)
        base = st.loss(st.odds(d["gap"][s], d["var"][s], w), d["y"][s])
        for n, v in arms.items():
            out[n][s] = st.loss(st.odds(v["gap"][s], v["var"][s], w), d["y"][s]) - base
    for n, v in out.items():
        f = lambda g: f"{v[g].mean():+.5f} (t {tval(v[g]):+.1f})"
        print(f"{n:8s} the curve kept: with a club from Europe {f(k & d['touched'])}, neither {f(k & ~d['touched'])}")
    u = out["real"] - np.mean([out[f"dealt {i}"] for i in range(1, 7)], axis=0)
    print(f"real less the mean of the deals: {u[k & d['touched']].mean():+.5f} (t {tval(u[k & d['touched']]):+.1f})")


def abroad():
    import europe_state as st
    D = {s: dict(np.load(H / f"abroad_{float(s)}.npz")) for s in ABROAD}
    d = D[0]
    away = d["nat"] != "NOR"
    years = range(2018, 2027)
    L = {}
    for s, v in D.items():
        L[s] = np.full(len(d["y"]), np.nan)
        for lo, hi in ((2018, 2020), (2021, 2023), (2024, 2026)):                               # the step to odds, on the seasons before
            past = np.nonzero(away & (d["season"] < lo) & (d["season"] >= lo - 4))[0]
            past = np.sort(np.random.default_rng(0).permutation(past)[:12000])
            w = st.newton(lambda w: st.loss(st.odds(v["gap"][past], v["var"][past], w), d["y"][past]), st.START, np.full(5, 1e-4), steps=8)
            k = (d["season"] >= lo) & (d["season"] <= hi)
            L[s][k] = st.loss(st.odds(v["gap"][k], v["var"][k], w), d["y"][k])
    pick, took = np.zeros(len(d["y"])), {}
    for T in years:
        past = away & (d["season"] < T) & (d["season"] >= 2018) & d["touched"]
        took[T] = min(L, key=lambda s: L[s][past].sum()) if past.any() else 0
        k = d["season"] == T
        pick[k] = (L[took[T]] - L[0])[k]
    print("log loss with a share of 0:", round(np.nanmean(L[0][away]), 4), "; share picked on the seasons before:", took)
    for lab, v in (("picked", pick), *((f"always {s}", L[s] - L[0]) for s in ABROAD[1:])):
        k = away & (d["season"] >= 2018)
        f = lambda g: f"{v[g].mean():+.5f} (t {tval(v[g]):+.1f}, n {g.sum()})"
        lo, hi = boot(v[k & d["touched"]], d["day"][k & d["touched"]])
        by = [(v[k & d["touched"] & (d["nat"] == n)]).mean() for n in np.unique(d["nat"][away])]
        print(f"{lab:12s} with a club from Europe {f(k & d['touched'])} [{lo:+.5f}, {hi:+.5f}] | the rest {f(k & ~d['touched'])} | from 2021 {f(k & d['touched'] & (d['season'] >= 2021))} | 2025-2026 {f(k & d['touched'] & (d['season'] >= 2025))} | better in {np.sum(np.array(by) < 0)} of {len(by)} leagues", flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] in ("check", "norway"):
        mo.no_odds()
    {"surprises": lambda: surprises(a[1]), "check": check, "norway": lambda: norway(a[1]), "filter": lambda: filter_one(a[1], a[2], *[None if x == "-" else x for x in a[3:5]]), "why": why, "abroad": abroad}[a[0]]()
