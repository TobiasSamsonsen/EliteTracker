"""The most promising signals as plain terms inside the model. Protocol: plain.md. Project environment, after plain_terms.py build.

    PYTHONPATH=src python experiments/improvements/ml/plain.py identity
    PYTHONPATH=src python experiments/improvements/ml/plain.py terms        # every term on v9.1 and on the leak-free model
    PYTHONPATH=src python experiments/improvements/ml/plain.py weights [both]   # shots, on target and touches in the box in the goals model
    PYTHONPATH=src python experiments/improvements/ml/plain.py fit NAME TERM[,TERM] [WEIGHT]   # every constant again, each winter
    PYTHONPATH=src python experiments/improvements/ml/plain.py refitted NAME
    PYTHONPATH=src python experiments/improvements/ml/plain.py fair ref|shots|target|box|both|boxshare     # the refit from shared starting points, ref first; then fair_score
    PYTHONPATH=src python experiments/improvements/ml/plain.py nested ref|boxshare|shots|"boxshare and shots" [WORKERS]; then nested_score
    PYTHONPATH=src python experiments/improvements/ml/plain.py luck TERM
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import shots_model as sm  # noqa: E402  (puts its engine, with the opening for one more observation, in market_oos)

mo, H = sm.mo, Path("experiments/improvements/out/ml/plain")
POINTS, RATIO, SEASONS = 210.0, .0517 / 31, range(2023, 2027)      # Elo points to a goal; v9.1's step from points to the goals model
SIGNALS = ("shots", "on target", "box")      # and "both": touches in the box in Eliteserien, shots in OBOS-ligaen
OLD = {k: mo.SPACE[k] for k in ("sh0", "sot", "esh")}


class Engine(sm.Engine):
    """market_oos.py's engine with a share of the xG signal replaced (`sh` of `signal`) and terms added (`terms`: name -> how much of the coefficient)."""
    signal, year = "shots", None

    def __init__(self, world, **k):
        super().__init__(world, **k)
        z = np.load(H / "terms.npz")
        at = {m: i for i, m in enumerate(z["id"].tolist())}
        r = np.array([at.get(m, -1) for m in self.ids])
        self.names, self.C = z["names"].tolist(), {int(T): c for T, c in zip(z["years"], z["C"])}
        self.right = (self.season >= 2021) & ((self.season >= 2023) | (self.league == "eliteserien"))
        self.X = np.where((r >= 0)[:, None] & self.right[:, None], z["X"][r], np.nan)
        c = np.load(H / "counts.npz")
        self.box = dict(zip(c["id"].tolist(), c["box"].tolist()))

    def shot_goals(self, _):
        if self.signal == "box":
            return self._cached(("extra", "box"), lambda: self._worth(self.box, lambda v: v))
        if self.signal == "both":
            obos = {m for m, lg in zip(self.ids, self.league) if lg != "eliteserien"}
            return self._cached(("extra", "both"), lambda: self._worth({**{m: (v[0][0], v[1][0]) for m, v in self.world.nshots.items() if m in obos}, **self.box}, lambda v: v))
        i = SIGNALS.index(self.signal)
        return self._cached(("extra", i), lambda: self._worth(self.world.nshots, lambda v: (v[0][i], v[1][i])))

    def _worth(self, table, get):
        """Match -> the two sides' count in goals, at what one had been worth in the division before that day."""
        out, sums, i, n = {}, {}, 0, len(self.order)
        while i < n:
            j = i
            while j < n and self.order[j][0].date == self.order[i][0].date:
                j += 1
            for z in range(i, j):
                v, s = table.get(self.ids[z]), sums.get(self.league[z])
                if v and s and s[2] >= sm.MIN:
                    out[self.ids[z]] = tuple(q * s[1] / s[0] for q in get(v))
            for z in range(i, j):
                v, m = table.get(self.ids[z]), mo.on_pitch(self.order[z][0])
                if v and m is not None:
                    s = sums.setdefault(self.league[z], [0.0, 0.0, 0])
                    s[0] += sum(get(v))
                    s[1] += m.home_goals + m.away_goals
                    s[2] += 1
            i = j
        return out

    def rates(self, p):
        """`Engine.odds` up to the point where a term comes in: Elo difference and the two goal rates."""
        shift = np.zeros(len(self.ids))
        if p["stakes"]:
            shift = shift + p["stakes"] * self.stakes_gap(p["stau"], p["sboost"])
        if self.world.lineups and (p["lu_reg"] or p["lu_gap"]):
            regulars, gap = self.lineup_gap(p["lu_xi"], p["lu_load"], p["lu_prior"])
            shift = shift + p["lu_reg"] * regulars + p["lu_gap"] * gap
        h, a = self.elo(p)
        hs, as_ = self.goals(p)
        return h - a + p["home"] + p["surface"] * self.mismatch + shift, p["base"] + p["ahome"] + p["spread"] * hs + p["goal_ratio"] * shift, p["base"] + p["spread"] * as_ - p["goal_ratio"] * shift

    def added(self, p, terms, year):
        """The terms in goals; `year`: whose coefficients (learnt before it)."""
        diff, up, down = self.rates(p)
        d = (1 - p["w"]) * (np.exp(up) - np.exp(down)) + p["w"] * diff / POINTS
        out = np.zeros(len(self.ids))
        for name, share in terms.items():
            i = self.names.index(name)
            c, a, b = self.C[year][i]
            x = self.X[:, i]
            out += share * c * np.nan_to_num(x * d if name == "heat" else x - a - b * d)
        return out

    def odds(self, p, lineups=True, add=None):
        terms = {k[2:]: v for k, v in p.items() if k.startswith("t_") and v}
        if add is None and not terms:
            return super().odds(p, lineups)
        s = POINTS * (self.added(p, terms, self.year or int(self.season.max())) if add is None else add)
        diff, up, down = self.rates(p)
        diff = diff + s
        expected = 1 / (1 + 10 ** (-diff / 400))
        draw = np.minimum(p["draw_base"] * np.exp(-(diff / p["draw_scale"]) ** 2), 2 * np.minimum(expected, 1 - expected))
        elo = np.stack([expected - draw / 2, draw, 1 - expected - draw / 2], axis=1)
        raw = np.maximum(elo, 1e-12) ** p["w"] * mo.grid_odds(np.exp(up + RATIO * s), np.exp(down - RATIO * s), p["rho"]) ** (1 - p["w"])
        return raw / raw.sum(axis=1, keepdims=True)


def boot(v, day):
    days, at = np.unique(day, return_inverse=True)
    a, n = np.bincount(at, v), np.bincount(at)
    i = np.random.default_rng(0).integers(0, len(days), (4000, len(days)))
    return np.quantile(a[i].sum(1) / n[i].sum(1), [.025, .975])


tval = lambda v: v.mean() / (v.std(ddof=1) / len(v) ** .5) if v.std() else 0.0


def report(label, e, v, known=None):
    """`v`: log loss less the baseline's, for every match."""
    es, s = e.league == "eliteserien", e.season
    k = (e.y >= 0) & ((es & (s >= 2023)) | (~es & (s >= 2024))) & (known if known is not None else True)
    lo, hi = boot(v[k], e.date[k])
    part = lambda g: f"{v[k & g].mean():+.4f} (t {tval(v[k & g]):+.1f})" if (k & g).any() else "-"
    print(f"{label:46s} n {k.sum()} {v[k].mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {tval(v[k]):+.1f} | Eliteserien {part(es)}, OBOS-ligaen {part(~es)} | 2025-2026 {part(s >= 2025)} | " + " ".join(f"{T}: {v[k & (s == T)].mean():+.4f}" for T in SEASONS), flush=True)
    return v[k].mean()


def ready():
    """The two baselines: an engine and the constants of every season."""
    world = sm.load_world()
    off = {**sm.OFF}
    better = lambda T: H / "fair" / f"ref_{T}.json"
    free = {T: {**(json.loads(better(T).read_text())["constants"] if better(T).exists() else json_constants(T)), **off} for T in range(2021, 2027)}
    return {"v9.1": (Engine(world, vlag=1, shipped=True), dict.fromkeys(range(2021, 2027), {**mo.SHIPPED, **off})), "leak-free": (Engine(world), free)}


def json_constants(T, folder=None, tag="full"):
    fits = [json.loads(f.read_text()) for f in sorted((folder or sm.PLAIN).glob(f"fit_{tag}_{T}_*.json"))]
    return min(fits, key=lambda r: r["cost"])["constants"]


def loss(e, q):
    return -np.log(np.maximum(q[np.arange(len(e.y)), np.maximum(e.y, 0)], 1e-12))


def identity():
    world = sm.load_world()
    for lab, kw, p in (("v9.1", dict(vlag=1, shipped=True), mo.SHIPPED), ("leak-free 2026", {}, json_constants(2026))):
        e, plain, p = Engine(world, **kw), sm.Engine(world, **kw), {**p, **sm.OFF}
        q = plain.odds(p)
        print(lab, "largest difference with everything off:", abs(e.odds(p) - q).max(), "; through the terms' own path with nothing added:", abs(e.odds(p, add=np.zeros(len(e.ids))) - q).max())
    saved = json.loads((sm.PLAIN / "odds_free_full.pred").read_text())
    k = [i for i in range(len(e.ids)) if e.season[i] == 2026 and e.y[i] >= 0]
    print("leak-free 2026 against the odds saved before:", max(abs(e.odds(p)[i] - np.array(saved[e.ids[i]])).max() for i in k))


def terms():
    for lab, (e, P) in ready().items():
        base = np.zeros(len(e.y))
        for T in SEASONS:
            base[e.season == T] = loss(e, e.odds(P[T]))[e.season == T]
        for i, name in enumerate(e.names):
            known = np.isfinite(e.X[:, i])
            main, own, took = np.zeros(len(e.y)), np.zeros(len(e.y)), {}
            for T in SEASONS:
                k, past = e.season == T, (e.y >= 0) & e.right & (e.season < T) & known
                L = {m: loss(e, e.odds({**P[T], "t_" + name: m}) if m == 0 else e.odds(P[T], add=e.added(P[T], {name: m}, T))) for m in (0, .5, 1, 1.5, 2)}
                took[T] = min(L, key=lambda m: L[m][past].sum())
                main[k], own[k] = L[1][k] - base[k], L[took[T]][k] - base[k]
            report(f"{lab:10s}{name:18s}as it comes", e, main, known)
            report(f"{'':10s}{'':18s}picked {list(took.values())}", e, own, known)


def weights(only=None):
    for lab, (e, P) in ready().items():
        for signal in (only,) if only else SIGNALS:
            e.signal = signal
            for key in [k for k in e._cache if k[0] == "goals" and len(k) > 22]:                  # the cache does not know which signal it holds
                del e._cache[key]
            known = np.array([m in e.shot_goals(0) for m in e.ids])
            grid, pick, took = {z: np.zeros(len(e.y)) for z in (.1, .2, .3, .5)}, np.zeros(len(e.y)), {}
            for T in SEASONS:
                k, past = e.season == T, (e.y >= 0) & e.right & (e.season < T)
                L = {z: loss(e, e.odds({**P[T], "sh": z})) for z in (0, .1, .2, .3, .5)}
                took[T] = min(L, key=lambda z: L[z][past].sum())
                pick[k] = L[took[T]][k] - L[0][k]
                for z in grid:
                    grid[z][k] = L[z][k] - L[0][k]
            where = None if signal != "box" else e.league == "eliteserien"
            report(f"{lab:10s}{signal:10s}picked {list(took.values())}", e, pick, where)
            for z, v in grid.items():
                report(f"{'':10s}{'':10s}always {z}", e, v, where)


# ---------------------------------------------------------------- every constant again
def space(terms, weight):
    mo.SPACE.update({k: ((0,), 0, 0, 0, False, None) for k in ("sh0", "sot", "esh")})
    mo.SPACE["sh"] = ((0, .1, .2, .3, .5), 0, .2, 0, False, None) if weight else ((0,), 0, 0, 0, False, None)
    for t in terms:
        mo.SPACE["t_" + t] = ((0, .5, 1, 1.5, 2), 0, 1, 0, False, None)
    if weight:
        Engine.signal = weight


def job(a):
    (season, start), terms, weight = a
    space(terms, weight)
    Engine.year = season
    mo.Engine = Engine
    return mo.fit_one(("full", season, start, 2))


def fit(name, terms, weight=None):
    out = H / name
    out.mkdir(parents=True, exist_ok=True)
    jobs = [((T, start), terms, weight) for T in SEASONS for start in (1, 2)]
    with ProcessPoolExecutor(8) as pool:
        for r in pool.map(job, jobs):
            (out / f"fit_full_{r['season']}_{r['start']}.json").write_text(json.dumps(r, indent=1))
            c = r["constants"]
            print(name, r["season"], "start", r["start"], f"cost {r['cost']:.2f}, {r['seconds']} s;", {k: v for k, v in c.items() if k.startswith("t_") or k == "sh"}, flush=True)
    (out / "what.json").write_text(json.dumps([terms, weight]))


ARMS = {"ref": ([], None), "shots": ([], "shots"), "target": ([], "on target"), "box": ([], "box"), "both": ([], "both"), "boxshare": (["box share"], None), "boxshare and shots": (["box share"], "shots")}


def descend(a):
    """`mo.fit_one`'s search from given constants. -> cost on the past, constants."""
    season, p, terms, weight = a
    mo.no_odds()
    space(terms, weight)
    Engine.year, mo.Engine = season, Engine
    world = mo.load_world().before(season)
    assert max(s.season for s in world.slices) == season - 1
    e = Engine(world, vlag=2)
    k = np.nonzero((e.season >= mo.FIT_FROM) & (e.y >= 0))[0]
    cost = lambda q: -np.log(e.odds(q)[k, e.y[k]]).sum() + mo.penalty(q)
    p = {n: p.get(n, s[1]) for n, s in mo.SPACE.items()}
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


def fair(name):
    """An arm from the shared starting points; with a signal also from the best place without it, the signal at 0 and at its middle value."""
    terms, weight = ARMS[name]
    new = ["t_" + t for t in terms] + ["sh"] * bool(weight)
    jobs = []
    for T in SEASONS:
        pool = [json.loads(f.read_text())["constants"] for d in (sm.PLAIN, *(H / a for a in ("shots", "box", "target", "both", "boxshare"))) for f in sorted(d.glob(f"fit_full_{T}_*.json"))]
        assert len(pool) == 12
        pool = [{k: v for k, v in c.items() if k != "sh" and not k.startswith("t_")} for c in pool]
        if new:
            top = json.loads((H / "fair" / f"ref_{T}.json").read_text())["constants"]
            pool = [{**c, **{n: .2 if n == "sh" else 1 for n in new}} for c in [*pool, top]] + [{**top, **dict.fromkeys(new, 0)}]
        jobs += [(T, c, terms, weight) for c in pool]
    (H / "fair").mkdir(exist_ok=True)
    got = {}
    with ProcessPoolExecutor(7) as pool:
        for T, c, p in pool.map(descend, jobs):
            got.setdefault(T, []).append((c, p))
    for T, v in got.items():
        c, p = min(v, key=lambda x: x[0])
        (H / "fair" / f"{name}_{T}.json").write_text(json.dumps({"cost": c, "constants": p}, indent=1))
        print(name, T, f"cost {c:.2f}, places ended in {min(x[0] for x in v):.2f} to {max(x[0] for x in v):.2f};", {n: p[n] for n in new}, flush=True)


bare = lambda c: {k: v for k, v in c.items() if k != "sh" and not k.startswith("t_")}
active = lambda c, weight: {k for k, v in c.items() if k.startswith("t_") and v} | ({"sh " + weight} if weight and c.get("sh") else set())


def starts(T):
    """Every place found by the first two refits, signals taken out, each once."""
    found = [json.loads(f.read_text())["constants"] for d in (sm.PLAIN, *(H / a for a in ("shots", "box", "target", "both", "boxshare"))) for f in sorted(d.glob(f"fit_full_{T}_*.json"))]
    found += [json.loads((H / "fair" / f"{a}_{T}.json").read_text())["constants"] for a in ARMS]
    return list({json.dumps(bare(c), sort_keys=True): bare(c) for c in found}.values())


def nested(name, workers=7):
    terms, weight = ARMS[name]
    new = {**{"t_" + t: 1 for t in terms}, **({"sh": .2} if weight else {})}
    jobs = [(T, {**c, **new}, terms, weight) for T in SEASONS for c in starts(T)]
    (H / "nested").mkdir(exist_ok=True)
    with ProcessPoolExecutor(int(workers)) as pool:
        got = list(pool.map(descend, jobs))
    (H / "nested" / f"{name}.json").write_text(json.dumps([{"season": T, "cost": c, "constants": p, "weight": weight} for T, c, p in got]))
    print(name, {T: sum(j[0] == T for j in jobs) for T in SEASONS}, "starts", flush=True)


def nested_score():
    world = sm.load_world()
    ends = {n: json.loads((H / "nested" / f"{n}.json").read_text()) for n in ("ref", "boxshare", "shots", "boxshare and shots")}
    places = [r for v in ends.values() for r in v]
    for n, (_, weight) in ARMS.items():
        places += [{"season": T, "weight": weight, **json.loads((H / "fair" / f"{n}_{T}.json").read_text())} for T in SEASONS]
    e = Engine(world)
    e.signal = "shots"

    def lost(r):
        e.year = r["season"]
        return loss(e, e.odds({**sm.OFF, **r["constants"]}))[e.season == r["season"]]
    may = {"ref": set(), "boxshare": {"t_box share"}, "shots": {"sh shots"}, "boxshare and shots": {"t_box share", "sh shots"}}
    best = {n: {T: min((r for r in places if r["season"] == T and active(r["constants"], r["weight"]) <= a), key=lambda r: r["cost"]) for T in SEASONS} for n, a in may.items()}
    each = {n: {T: [lost(r) for r in v if r["season"] == T] for T in SEASONS} for n, v in ends.items()}
    for n in list(may)[1:]:
        v, w, spread = np.zeros(len(e.y)), np.zeros(len(e.y)), {}
        for T in SEASONS:
            k = e.season == T
            v[k] = lost(best[n][T]) - lost(best["ref"][T])
            pairs = [a - b for a, b in zip(each[n][T], each["ref"][T])]
            w[k] = np.mean(pairs, axis=0)
            use = (e.y[k] >= 0) & ((e.league[k] == "eliteserien") | (T >= 2024))
            spread[T] = f"{sum(q[use].mean() < 0 for q in pairs)} of {len(pairs)}"
        print(n, "picked", {T: {a: b for a, b in best[n][T]["constants"].items() if b and (a == "sh" or a.startswith("t_"))} for T in SEASONS}, "; better on the past by", {T: round(best["ref"][T]["cost"] - best[n][T]["cost"], 2) for T in SEASONS}, "; starts from which it is better:", spread)
        report(f"{n}, best place", e, v)
        report(f"{n}, mean over the starts", e, w)


def fair_score(name):
    terms, weight = ARMS[name]
    if weight:
        Engine.signal = weight
    e = Engine(sm.load_world())
    v, used, gained = np.zeros(len(e.y)), {}, {}
    for T in SEASONS:
        e.year, k = T, e.season == T
        a, b = (json.loads((H / "fair" / f"{n}_{T}.json").read_text()) for n in (name, "ref"))
        old = {**json_constants(T), **sm.OFF} if name == "ref" else {**sm.OFF, **b["constants"]}
        used[T], gained[T] = {n: x for n, x in a["constants"].items() if n.startswith("t_") or (n == "sh" and weight)}, round(b["cost"] - a["cost"], 2)
        v[k] = (loss(e, e.odds({**sm.OFF, **a["constants"]})) - loss(e, e.odds(old)))[k]
    print(f"picked each winter: {used}; better on the past by {gained}")
    report(f"{name}, fair refit" + (" against the old reference" if name == "ref" else ""), e, v)


def refitted(name, against=None):
    terms, weight = json.loads((H / name / "what.json").read_text())
    if weight:
        Engine.signal = weight
    e = Engine(sm.load_world())
    v, used = np.zeros(len(e.y)), {}
    for T in SEASONS:
        k, p = e.season == T, {**sm.OFF, **json_constants(T, H / name)}
        e.year = T
        used[T] = {a: b for a, b in p.items() if a.startswith("t_") or (a == "sh" and weight)}
        ref = {**json_constants(T), **sm.OFF} if against is None else {**sm.OFF, **json_constants(T, H / against)}
        v[k] = (loss(e, e.odds(p)) - loss(e, e.odds(ref)))[k]
    print("picked each winter:", used)
    report(f"{name}, all refitted", e, v)


def luck(name):
    rng = np.random.default_rng(0)
    for lab, (e, P) in ready().items():
        es = e.league == "eliteserien"
        k = (e.y >= 0) & ((es & (e.season >= 2023)) | (~es & (e.season >= 2024)))
        add, base = np.zeros(len(e.y)), np.zeros(len(e.y))
        for T in SEASONS:
            add[e.season == T] = e.added(P[T], {name: 1}, T)[e.season == T]
        groups = [np.nonzero(k & (e.season == T) & (es == g))[0] for T in SEASONS for g in (False, True)]

        def gain(a):
            v = 0.0
            for T in SEASONS if lab == "leak-free" else (2026,):
                i = k & (e.season == T) if lab == "leak-free" else k
                v += (loss(e, e.odds(P[T], add=a)) - loss(e, e.odds(P[T])))[i].sum()
            return v / k.sum()
        real, dealt = gain(add), []
        for _ in range(2000 if lab == "v9.1" else 500):
            a = add.copy()
            for i in groups:
                a[i] = rng.permutation(add[i])
            dealt.append(gain(a))
        print(f"{lab}: {name} {real:+.5f}; dealt to random matches of the season and division {np.mean(dealt):+.5f}, as good in {(np.array(dealt) <= real).sum()} of {len(dealt)}", flush=True)


if __name__ == "__main__":
    mo.no_odds()
    a = sys.argv[1:]
    {"identity": identity, "terms": terms, "weights": lambda: weights(*a[1:2]), "fit": lambda: fit(a[1], [x for x in a[2].split(",") if x != "-"], *a[3:4]), "refitted": lambda: refitted(*a[1:3]), "luck": lambda: luck(a[1]), "fair": lambda: fair(a[1]), "fair_score": lambda: fair_score(a[1]), "nested": lambda: nested(*a[1:3]), "nested_score": nested_score}[a[0]]()
