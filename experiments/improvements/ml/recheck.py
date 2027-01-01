"""Were the learners taught by seasons that lack the data? Protocol and results: recheck.md. ML environment, from the repo root, after the three rounds' builds.

    recheck.py base                    # the league baseline three ways -> out/ml/recheck/league.npz; the unified rating put right two ways
    recheck.py sets N|U|L|R|S [B]      # every set of the three rounds, right seasons, old way and late seasons; B: one learner only
    recheck.py differ N|L              # do clubs differ, on the right seasons
    recheck.py europe old|new          # every signal abroad, on the old and the new league baseline
    recheck.py cups | shots shipped|full     # UEFA's choice; the shots correction in Norway
    recheck.py why shipped|full        # afterwards: is the shots correction's lesson wrong, or are the right seasons too few?
    recheck.py nothing N|U FIRST LAST  # sets of made-up results
    recheck.py check [N|U|L]           # noise from a day on, and a planted leak
"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements/ml"]
import europe_learn as E  # noqa: E402
import gaps as g  # noqa: E402
import learn as L  # noqa: E402
import seven  # noqa: E402

H = Path("experiments/improvements/out/ml")
O = H / "recheck"
LOGGED = {"N": (("weather", "ridge"), ("age", "ridge"), ("time since return", "ridge")),
          "U": (("the load metric", "ridge"), ("national teams", "ridge")),
          "L": (("the load metric", "ridge"), ("national teams", "ridge")),
          "R": (("load", "lightgbm"), ("all of them", "ridge"), ("national teams", "ridge")),
          "S": (("the eleven's load", "ridge"), ("the load metric", "ridge"), ("all of them", "ridge"), ("national teams", "ridge"))}


# ---------------------------------------------------------------- the baselines
def halves(season, spring, years):
    for T in years:
        for half in (False, True):
            te = np.nonzero((season == T) & (spring == half))[0]
            if len(te):
                yield T, te


def league_fit(z, spring, way, years=range(2018, 2027)):
    """Expected goal difference and total for every league match outside Norway, each half-year's leagues from the days before."""
    dy, ty, w = E.targets(z)
    X, n = z["X"].astype(float), z["names"].astype(str)
    xg = np.array([k.startswith(("xg", "over_")) for k in n])
    hist = ~np.isnan(X[:, n.tolist().index("xgd_8")])
    d, t = np.full(len(X), np.nan), np.full(len(X), np.nan)

    def put(tr, te, cols, own):
        ww = w[tr] * .5 ** ((z["day"][te].min() - z["day"][tr]) / 365 / 6)
        m, sd = np.nanmean(X[tr][:, cols], 0), np.nanstd(X[tr][:, cols], 0) + 1e-9
        A, B = (np.column_stack([np.clip(np.nan_to_num((X[i][:, cols] - m) / sd), -5, 5), np.full(len(i), 30.0)]) for i in (tr, te))
        if own:                                              # everything once more, for matches with an xG history only
            A, B = np.column_stack([A, A * hist[tr, None]]), np.column_stack([B, B * hist[te, None]])
        S = np.linalg.solve((A * ww[:, None]).T @ A + np.eye(A.shape[1]) * 300, (A * ww[:, None]).T @ np.column_stack([dy[tr], ty[tr]]))
        d[te], t[te] = (B @ S).T

    for _, te in halves(np.where(z["nor"], -1, z["season"]), spring, years):
        tr = np.nonzero((z["day"] < z["day"][te].min()) & (z["season"] >= 2015))[0]
        if way != "own":
            put(tr, te, np.ones(len(n), bool), way == "knows")
            continue
        new, a, b = tr[hist[tr]], te[hist[te]], te[~hist[te]]
        if len(new) < 3000:
            a, b = a[:0], te
        if len(a):
            put(new, a, np.ones(len(n), bool), False)
        if len(b):
            put(tr, b, ~xg, False)
    return 1.05 * d, t


def league_data():
    z = {k: v for k, v in np.load(H / "leagues.npz").items()}
    W = np.load(g.G / "world.npz")
    at = {i: k for k, i in enumerate(W["id"].tolist())}
    return z, W["spring"][np.array([at[i] for i in z["id"].tolist()])]


def righted(D, since):
    """gaps.righted, taught by the seasons from `since` on."""
    out = D | {k: D[k].copy() for k in ("base", "base_diff", "base_slope")}
    q = np.unique(D["group"], return_inverse=True)[1]
    for _, te in halves(D["season"], D["spring"], range(2019, 2027)):
        tr = np.nonzero((D["day"] < D["day"][te].min()) & (D["season"] >= since))[0]
        if len(tr) < 1000:
            continue
        r, w = L.looks(D, tr, "base")
        add = np.zeros(len(te))
        for j in np.unique(q[te]):
            a, b = q[tr] == j, q[te] == j
            X = np.column_stack([np.ones(a.sum()), D["base_diff"][tr][a]])
            k = np.linalg.solve((X * w[a][:, None]).T @ X + np.eye(2) * 300 * w.mean(), (X * w[a][:, None]).T @ r[a])
            add[b] = k[0] + k[1] * D["base_diff"][te][b]
        out["base"][te] = L.moved(D["base"][te], D["base_diff"][te], D["base_total"][te], add)
        out["base_diff"][te] = D["base_diff"][te] + add
        out["base_slope"][te] = E.slope(out["base_diff"][te], D["base_total"][te])
    return out


def base():
    z, spring = league_data()
    y, s = E.outcome(z["goals"]), z["season"]
    hist = ~np.isnan(z["X"][:, z["names"].astype(str).tolist().index("xgd_8")])
    spans = {"2023-2024": (s >= 2023) & (s <= 2024), "2025-2026": s >= 2025}
    got, ll = {}, {}
    for way in ("old", "own", "knows"):
        d, t = league_fit(z, spring, way)
        k = ~np.isnan(d)
        q = np.full((len(d), 3), 1 / 3)
        q[k] = L.grid(((t[k] + d[k]) / 2).clip(.08), ((t[k] - d[k]) / 2).clip(.08))
        got |= {way + "_d": d, way + "_t": t}
        ll[way] = L.ll(q, y)
        print(f"league baseline {way:6s}" + " | ".join(f"{lab}: all {ll[way][k & i].mean():.5f}, with an xG history {ll[way][k & i & hist].mean():.5f}, without {ll[way][k & i & ~hist].mean():.5f}"
                                                       for lab, i in spans.items()), flush=True)
    k = ~np.isnan(got["old_d"])
    for a in ("own", "knows"):
        for lab, i in spans.items():
            print(f"  {a} against old, {lab}, n {(k & i).sum()}: {line((ll[a] - ll['old'])[k & i], z['day'][k & i])}")
    best = min(ll, key=lambda a: ll[a][k & spans["2023-2024"]].mean())
    print("the league baseline is:", best)
    np.savez(O / "league.npz", id=z["id"], best=best, **got)
    R = g.world("R")
    s, y = R["season"], R["y"]
    S = {a: L.ll(righted(R, a)["base"], y) for a in (2015, 2021)}
    for lab, i in (("2023-2024", (s >= 2023) & (s <= 2024)), ("2025-2026", s >= 2025)):
        print(f"unified, put right from 2021 on against from the start, {lab}: {line((S[2021] - S[2015])[i], R['day'][i])}; log loss {S[2021][i].mean():.5f}")
    since = min(S, key=lambda a: S[a][(s >= 2023) & (s <= 2024)].mean())
    print("the unified rating is put right from:", since)
    np.savez(O / "righted.npz", since=since)


def newbase(D):
    """The league baseline chosen above, in place of D's."""
    z = np.load(O / "league.npz")
    way, at = str(z["best"]), {i: k for k, i in enumerate(z["id"].tolist())}
    r = np.array([at[i] for i in D["id"].tolist()])
    d, t = z[way + "_d"][r], z[way + "_t"][r]
    ok = ~np.isnan(d)
    p, sl = np.full((len(d), 3), np.nan), np.full(len(d), np.nan)
    p[ok] = L.grid(((t[ok] + d[ok]) / 2).clip(.08), ((t[ok] - d[ok]) / 2).clip(.08))
    sl[ok] = E.slope(d[ok], t[ok])
    return D | dict(base=p, base_diff=d, base_total=t, base_slope=sl)


# ---------------------------------------------------------------- learning
def start(D, model, arm):
    s = D["season"]
    if arm == "old":
        return s >= 2018
    if arm == "late":
        return s >= 2023
    return (s >= 2021) & ((s >= 2023) | ~D["obos"].astype(bool)) if model in "NV" else s >= 2021


def known(X, rows):
    """Where at least 80 % of the columns that ever say anything in `rows` are known."""
    live = np.isfinite(X[rows]).any(0) & (np.abs(np.nan_to_num(X[rows])).max(0) > 0)
    return np.isfinite(X[:, live]).mean(1) >= .8 if live.any() else np.zeros(len(X), bool)


def fit(D, X, b, years, good, has=None):
    """What to add, taught by the rows in `good` before each half-year; `has`: the only rows that teach and are corrected."""
    add = np.zeros(len(D["y"]))
    has = np.ones(len(add), bool) if has is None else has
    for _, te in halves(D["season"], D["spring"], years):
        tr = np.nonzero((D["day"] < D["day"][te].min()) & good & has & ~np.isnan(D["base_diff"]))[0]
        te = te[has[te]]
        if len(tr) < 200 or not len(te):
            continue
        A, B = E.standard(X, tr, te, D["group"])
        if np.abs(A).max() > 0:
            r, w = L.looks(D, tr, "base")
            add[te] = E.learner(b, .03 if b == "ridge" else 60, A, r, w, B)
    return add


def gain(D, add, rows):
    new = L.moved(D["base"][rows], D["base_diff"][rows], D["base_total"][rows], add[rows])
    return L.ll(new, D["y"][rows]) - L.ll(D["base"][rows], D["y"][rows])


def line(v, day, k=None):
    lo, hi = E.boot(v, day, 4000)
    return f"{v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v) if v.std() else 0:+.1f}" + (f" (known {v[k].mean():+.4f})" if k is not None and k.any() else "")


def fake(D, seed):
    """Results drawn from the baseline itself, so that there is nothing to learn."""
    rng = np.random.default_rng(seed)
    goals = np.stack([rng.poisson(((D["base_total"] + s * D["base_diff"]) / 2).clip(.08)) for s in (1, -1)], 1).astype(float)
    return D | {"goals": goals, "y": E.outcome(goals), "xg": np.where(np.isnan(D["xg"]), np.nan, goals + rng.normal(0, .8, goals.shape))}


def everything(model):
    """The data of the three rounds and every set of features but clubs' answers, which learn themselves; and what "everything new" has besides those."""
    keep = g.world
    if model == "S":
        g.world = lambda m, made=False: righted(keep("R"), int(np.load(O / "righted.npz")["since"])) if m == "S" else keep(m, made)
    D = seven.load(model)
    g.world = keep
    if model == "L":
        D = newbase(D)
    slow, g.answers = g.answers, lambda d: np.zeros((len(d["y"]), len(g.MEMORY) * len(g.NAMES)))
    X, _, fam = g.features(D)
    g.answers = slow
    S = {k: X[:, np.isin(fam, v)] for k, v in g.SETS.items() if v and k != "clubs' answers"}
    S |= {"time since return": D["return"], "load and return": np.column_stack([D["metric"], D["return"]])}
    S |= {f: D["seven"][:, D["fam"] == f] for f in dict.fromkeys(D["fam"].tolist())} | {"all of them": D["seven"]}
    return D, S, X[:, (fam != "a club's own answer") & (fam != "the load metric")]


def answers(D, good):
    """Clubs' own answers, learnt from the rows in `good` alone."""
    F = np.zeros((len(D["y"]), len(g.MEMORY) * len(g.NAMES)))
    i = np.nonzero(good & ~np.isnan(D["base_diff"]))[0]
    F[i] = g.answers({k: v[i] if isinstance(v, np.ndarray) and len(v) == len(good) else v for k, v in D.items()})
    return F


def sets(model, only=None):
    D, S, rest = everything(model)
    s, day = D["season"], D["day"]
    dev, fin = (np.nonzero((s >= a) & (s <= b) & ~np.isnan(D["base_diff"]))[0] for a, b in ((2023, 2024), (2025, 2026)))
    live = np.nonzero(s >= 2021)[0]
    old, right, late = (start(D, model, a) for a in ("old", "right", "late"))
    F = answers(D, right)
    S |= {"clubs' answers": F, "everything new": np.column_stack([rest, F])}
    V, got = None, {}
    if model == "N":
        V = g.world("V")
        j = {i: q for q, i in enumerate(V["id"].tolist())}
        m = np.array([j[i] for i in D["id"].tolist()])
        V = {k: V[k][m] for k in ("base", "base_diff", "base_total", "y")}
    print(f"== {model}: right seasons teach {right.sum()} matches at most, late {late.sum()}, old {old.sum()}; scored {len(dev)} (2023-2024) and {len(fin)} (2025-2026); log loss {L.ll(D['base'][fin], D['y'][fin]).mean():.4f}", flush=True)
    for name, X in S.items():
        if not np.isfinite(X[live]).any() or np.abs(np.nan_to_num(X[live])).max() == 0:
            continue
        has = known(X, live)
        for b in (only,) if only else ("ridge", "lightgbm"):
            a, c = fit(D, X, b, range(2023, 2027), right, has), fit(D, X, b, (2025, 2026), late, has)
            u, v = gain(D, a, dev), gain(D, a, fin)
            got[name, b] = v
            print(f"{name:20s}{b:9s}2023-2024 {line(u, day[dev])} | 2025-2026 {line(v, day[fin], has[fin])} | late {line(gain(D, c, fin), day[fin])}"
                  + ("" if name in ("clubs' answers", "everything new") else f" | old way {line(gain(D, fit(D, X, b, (2025, 2026), old), fin), day[fin])}")
                  + (f" | on v9.1 {line(gain(V, a, fin), day[fin])}" if V else ""), flush=True)
    if model in "LRS" and only != "lightgbm":
        m = gain(D, fit(D, D["metric"], "ridge", (2025, 2026), right, known(D["metric"], live)), fin)
        for name in ("national teams", "all of them", "time since return"):
            X = np.column_stack([D["metric"], S[name]])
            print(f"  {name}, on top of the load metric, ridge: {line(gain(D, fit(D, X, 'ridge', (2025, 2026), right, known(X, live)), fin) - m, day[fin])}", flush=True)
    for k in LOGGED[model]:
        if k in got:
            print("  scored before:", k, "->", line(got[k], day[fin]))


def differ(model):
    """gaps.differ on the right seasons alone, for the other leagues on the baseline chosen here and each league's own slope out."""
    keep = g.world

    def world(m, made=False):
        D = keep(m, made)
        D = newbase(D) if m == "L" else D
        k = start(D, m, "right") & ~np.isnan(D["base_diff"])
        return {a: v[k] if isinstance(v, np.ndarray) and len(v) == len(k) else v for a, v in D.items()}
    g.world = world
    g.differ(model, league=model == "L")
    g.world = keep


def nothing(model, first, last):
    """What learning from results without anything to learn costs, old way and right seasons."""
    D0, S, _ = everything(model)
    s = D0["season"]
    rows, live, out = np.nonzero((s >= 2023) & (s <= 2026))[0], np.nonzero(s >= 2021)[0], {}
    for seed in range(first, last):
        D = fake(D0, seed)
        for name in ("weather", "the load metric", "time since return", "national teams", "all of them"):
            has = known(S[name], live)
            for b in ("ridge", "lightgbm"):
                for arm, h in (("old", None), ("right", has)):
                    v = gain(D, fit(D, S[name], b, range(2023, 2027), start(D, model, arm), h), rows)
                    out.setdefault((name, b, arm), []).append((v.mean(), v[has[rows]].mean()))
    for k, v in out.items():
        v = np.array(v)
        print(f"{model} {k[0]:20s}{k[1]:9s}{k[2]:6s} n {len(v)} all {v[:, 0].mean():+.5f} (sd {v[:, 0].std(ddof=1):.5f}) | known {v[:, 1].mean():+.5f} (sd {v[:, 1].std(ddof=1):.5f}) | better than nothing in {(v[:, 0] < 0).sum()}", flush=True)


# ---------------------------------------------------------------- the earlier rounds
def europe(which):
    D = E.baseline()
    n = D["names"]
    xt, sh, every = np.nonzero(np.char.startswith(n, "xt|"))[0], E.shot_columns(n)[0], np.arange(len(n))
    seen = ~np.isnan(D["X"][:, n.tolist().index("xt|for|h20|d")]) & D["has"]
    D = D if which == "old" else newbase(D)
    s, todo = D["season"], (("xT", xt, "ridge", seen), ("50 shot features", sh, "ridge", seen), ("both", np.concatenate([xt, sh]), "ridge", seen), ("every statistic", every, "ridge", D["has"]), ("every statistic", every, "lightgbm", D["has"]))
    for name, c, b, has in todo:
        a = fit(D, D["X"][:, c], b, range(2023, 2027), s >= 2021, has)
        for span, first in (("2023-2026", 2023), ("2025-2026", 2025)):
            rows = np.nonzero((s >= first) & has & ~np.isnan(D["base_diff"]))[0]
            v = gain(D, a, rows)
            by = [v[D["group"][rows] == q].mean() for q in np.unique(D["group"][rows])]
            print(f"{which} baseline, {name:17s}{b:9s}{span} n {len(rows)} log loss {L.ll(D['base'][rows], D['y'][rows]).mean():.4f}: {line(v, D['day'][rows])} | {sum(x < 0 for x in by)} of {len(by)} leagues | "
                  + " ".join(f"{T}: {v[s[rows] == T].mean():+.4f}" for T in range(first, 2027)), flush=True)


def cups():
    D = E.cups()
    D["spring"], s = np.zeros(len(D["y"]), bool), D["season"]
    has = D["has"].astype(bool)
    spans = {f"proper {i}-{j}": np.nonzero((s >= i) & (s <= j) & has & D["proper"] & ~np.isnan(D["base_diff"]))[0] for i, j in ((2023, 2024), (2025, 2026))}
    for name in ("everything", "every statistic"):
        X = D["X"][:, E.chosen(D, name)]
        for lab, h in (("every match, as logged", np.ones(len(s), bool)), ("matches with statistics", has)):
            for b in ("lightgbm", "ridge"):
                a = fit(D, X, b, range(2023, 2027), s >= 2021, h)
                print(f"{name:16s}{b:9s} taught by {lab:24s}" + " | ".join(f"{t} n {len(k)} {line(gain(D, a, k), D['day'][k])}" for t, k in spans.items()), flush=True)


def shots(arm):
    from final import ridge
    N = L.load()
    z = np.load(H / "shipped_base.npz")
    N |= {a: z[a] for a in z.files}
    s, y, o, f = N["season"], N["y"], N["obos"].astype(bool), N["family"]
    tilt = np.isin(N["kind"], ("tilt", "both"))
    day = np.array([np.datetime64(str(x)[:10]).astype(int) for x in N["date"]])
    groups = {"50 shot features": tilt & (f == "shots"),
              "six families": tilt & np.isin(f, ["ratings of other kinds", "shots", "the eleven's ability", "who is missing", "the eleven's legs and habits", "table and season"]), "every family": tilt}
    first = 2016 if arm == "shipped" else 2017
    teach = {"a) as logged": s >= first, "b) right seasons": (s >= 2021) & ((s >= 2023) | ~o), "c) seasons without xG": (s >= first) & ((s <= 2019) | (o & (s <= 2022)))}
    for name, cols in groups.items():
        for lab, good in teach.items():
            D = N | {arm + "_diff": np.where(good, N[arm + "_diff"], np.nan)}                # `ridge` leaves out rows without a baseline
            add, out = np.zeros(len(y)), []
            for T in range(2022, 2027):
                te = np.nonzero(s == T)[0]
                add[te] = ridge(D, np.nonzero(cols)[0], arm, first, T)[1]
            for div, k in (("OBOS 2024-2026", o & (s >= 2024)), ("Eliteserien 2022-2026", ~o & (s >= 2022))):
                k = np.nonzero(k & ~np.isnan(N[arm][:, 0]))[0]
                v = L.ll(L.moved(N[arm][k], N[arm + "_diff"][k], N[arm + "_total"][k], add[k]), y[k]) - L.ll(N[arm][k], y[k])
                out.append(f"{div} n {len(k)} {line(v, day[k])}, " + " ".join(f"{v[s[k] == T].mean():+.4f}" for T in np.unique(s[k])))
            print(f"{'v9.1' if arm == 'shipped' else 'leak-free':10s}+ {name:17s}{lab:23s}" + " | ".join(out), flush=True)


def why(arm):
    """Thought of after `shots`: is the lesson of the seasons without xG wrong today, or are the right seasons too few? OBOS-ligaen 2024-2026, 50 shot features."""
    from final import ridge
    N = L.load()
    z = np.load(H / "shipped_base.npz")
    N |= {a: z[a] for a in z.files}
    s, y, o = N["season"], N["y"], N["obos"].astype(bool)
    cols = np.nonzero(np.isin(N["kind"], ("tilt", "both")) & (N["family"] == "shots"))[0]
    day = np.array([np.datetime64(str(x)[:10]).astype(int) for x in N["date"]])
    first, k = 2016 if arm == "shipped" else 2017, np.nonzero(o & (s >= 2024))[0]
    right, bare = (s >= 2021) & ((s >= 2023) | ~o), (s >= first) & ((s <= 2019) | (o & (s <= 2022)))

    def taught(good):
        """`good`: rows, or a season -> rows."""
        add = np.zeros(len(y))
        for T in (2024, 2025, 2026):
            rows = good(T) if callable(good) else good
            te, a = ridge(N | {arm + "_diff": np.where(rows, N[arm + "_diff"], np.nan)}, cols, arm, first, T)
            add[te] = a
        return add

    def won(add):
        return L.ll(L.moved(N[arm][k], N[arm + "_diff"][k], N[arm + "_total"][k], add[k]), y[k]) - L.ll(N[arm][k], y[k])
    A = {"as logged": taught(s >= first), "right seasons": taught(right), "seasons without xG": taught(bare)}
    r, w = L.looks(N, k, arm)
    for lab, a in A.items():
        x = a[k] - a[k].mean()
        b = (w * x) @ (r - np.average(r, weights=w)) / ((w * x) @ x)
        se = (1 / ((w * x) @ x)) ** .5 * ((w * (r - np.average(r, weights=w) - b * x) ** 2).mean()) ** .5
        print(f"{arm}, taught by {lab:19s}{line(won(a), day[k])} | adds sd {a[k].std():.3f} goals; for each goal added the sides did {b:+.2f} better (se {se:.2f}; 1 = the right size)")
    print(f"  right seasons less seasons without xG: {line(won(A['right seasons']) - won(A['seasons without xG']), day[k])}; the two corrections correlate {np.corrcoef(A['right seasons'][k], A['seasons without xG'][k])[0, 1]:.2f}")
    draws = []
    for seed in range(40):                                       # as many matches of each division as the right seasons have, from the seasons without xG
        rng = np.random.default_rng(seed)

        def few(T):
            out = np.zeros(len(y), bool)
            for g_ in (False, True):
                pool = np.nonzero(bare & (o == g_) & (s < T) & ~np.isnan(N[arm + "_diff"]))[0]
                out[rng.choice(pool, min(len(pool), int((right & (o == g_) & (s < T)).sum())), replace=False)] = True
            return out
        draws.append(won(taught(few)).mean())
    d = np.array(draws)
    print(f"  as few matches from the seasons without xG, 40 draws: mean {d.mean():+.5f}, sd {d.std(ddof=1):.5f}, from {d.min():+.5f} to {d.max():+.5f}; the right seasons do worse than {(d < won(A['right seasons']).mean()).sum()} of 40", flush=True)


def check(model=None):
    """Nothing predicted for a season may move when that season's results, and all after them, turn to noise."""
    rng, worst = np.random.default_rng(3), 0.0
    if model is None:
        z, spring = league_data()
        for half in (False, True):
            k = (z["season"] == 2024) & (spring == half) & ~z["nor"]
            late = (z["day"] >= z["day"][k].min())[:, None]
            q = z | {"goals": np.where(late, rng.integers(0, 9, z["goals"].shape), z["goals"]), "xg": np.where(late, rng.random(z["xg"].shape) * 5, z["xg"])}
            for way in ("old", "own", "knows"):
                worst = max(worst, np.nanmax(np.abs(league_fit(z, spring, way, (2024,))[0][k] - league_fit(q, spring, way, (2024,))[0][k])))
        print("league baselines: largest change", worst)
        return
    D, S, _ = everything(model)
    s, X, leak = D["season"], S["load and return"], 0.0
    right, has = start(D, model, "right"), known(X, np.nonzero(s >= 2021)[0])
    for half in (False, True):
        k = (s == 2025) & (D["spring"] == half)
        if not k.any():
            continue
        first = D["day"][k].min()
        late = (D["day"] >= first)[:, None]
        goals = np.where(late, rng.integers(0, 9, D["goals"].shape), D["goals"]).astype(float)
        Q = D | {"goals": goals, "y": E.outcome(goals), "xg": np.where(late, rng.random(D["xg"].shape) * 5, D["xg"])}
        day1 = k & (D["day"] == first)
        for b in ("ridge", "lightgbm"):
            worst = max(worst, np.abs(fit(D, X, b, (2025,), right, has)[k] - fit(Q, X, b, (2025,), right, has)[k]).max())
        worst = max(worst, np.abs(answers(D, right)[day1] - answers(Q, right)[day1]).max())
        Y, Z = (np.column_stack([X, d["goals"][:, 0] - d["goals"][:, 1]]) for d in (D, Q))
        leak = max(leak, np.abs(fit(D, Y, "ridge", (2025,), right, has)[k] - fit(Q, Z, "ridge", (2025,), right, has)[k]).max())
    print(f"{model}: largest change {worst}; with the result planted as a feature {leak:.3f}")


if __name__ == "__main__":
    O.mkdir(parents=True, exist_ok=True)
    a = sys.argv[1:]
    {"base": base, "sets": lambda: sets(*a[1:3]), "differ": lambda: differ(a[1]), "nothing": lambda: nothing(a[1], int(a[2]), int(a[3])), "europe": lambda: europe(a[1]), "cups": cups, "shots": lambda: shots(a[1]), "why": lambda: why(a[1]), "check": lambda: check(*a[1:2])}[a[0]]()
