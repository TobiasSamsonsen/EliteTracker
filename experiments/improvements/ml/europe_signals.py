"""Features from every team statistic, for 27 leagues and UEFA's competitions (protocol: europe.md).

    europe_signals.py join ROOT     # project's Python, PYTHONPATH=src: statistics on our match ids -> out/ml/europe/stats.npz
    europe_signals.py build         # ML environment -> out/ml/europe/league.npz (the domestic matches), europe.npz (UEFA's)
    europe_signals.py scramble      # noise from a day on must not move what stood before it
The 50 shot features are defined as in features.py: what a club does and allows beyond the league's mean, the home edge and what the opponent usually allows and does, at half-lives
of 3, 8, 20 and 50 matches and over the season."""
import json
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", "Mean of empty slice")
H = Path("experiments/improvements/out/ml")
E = H / "europe"
MEM, K, HALF = (3, 8, 20, 50), 1.5, (60, 180, 500)
DIRECT = {  # PitchAPI's key -> name, family
    "total_shots": ("shots", "shots"), "ShotsOnTarget": ("on_target", "shots"), "ShotsOffTarget": ("off_target", "where the shots come from"), "blocked_shots": ("blocked", "where the shots come from"),
    "shots_inside_box": ("inside_box", "where the shots come from"), "shots_outside_box": ("outside_box", "where the shots come from"), "shots_woodwork": ("woodwork", "where the shots come from"),
    "expected_goals": ("xg", "xG"), "expected_goals_on_target": ("xgot", "xG"), "expected_goals_non_penalty": ("npxg", "xG"),
    "expected_goals_open_play": ("xg_open", "kinds of chance"), "expected_goals_set_play": ("xg_set", "kinds of chance"), "big_chance": ("big_chances", "kinds of chance"), "big_chance_missed_title": ("big_missed", "kinds of chance"),
    "BallPossesion": ("possession", "possession and territory"), "touches_opp_box": ("box_touches", "possession and territory"), "passes": ("passes", "possession and territory"), "accurate_passes%": ("pass_pct", "possession and territory"),
    "opposition_half_passes": ("passes_forward", "possession and territory"), "own_half_passes": ("passes_back", "possession and territory"), "corners": ("corners", "possession and territory"), "accurate_crosses": ("crosses", "possession and territory"),
    "long_balls_accurate": ("long_balls", "possession and territory"), "long_balls_accurate%": ("long_pct", "possession and territory"), "player_throws": ("throws", "possession and territory"), "Offsides": ("offsides", "possession and territory"),
    "matchstats.headers.tackles": ("tackles", "duels and defending"), "interceptions": ("interceptions", "duels and defending"), "clearances": ("clearances", "duels and defending"), "shot_blocks": ("blocks", "duels and defending"),
    "keeper_saves": ("saves", "duels and defending"), "duel_won": ("duels", "duels and defending"), "ground_duels_won%": ("ground_pct", "duels and defending"), "aerials_won%": ("aerial_pct", "duels and defending"), "dribbles_succeeded": ("dribbles", "duels and defending"),
    "fouls": ("fouls", "cards and fouls"), "yellow_cards": ("yellow", "cards and fouls"), "red_cards": ("red", "cards and fouls")}
ADVANCED = {  # the `advanced` endpoint, by match_extras.json's names
    "xt": "xT", "vaep_off": "value of actions", "vaep_def": "value of actions", "pv": "value of actions", "xag": "value of actions", "sca": "value of actions",
    "box_entries": "how the team plays", "final_third_entries": "how the team plays", "field_tilt": "how the team plays", "progressive_passes": "how the team plays", "progressive_carries": "how the team plays", "passes_into_box": "how the team plays",
    "ppda": "how the team plays", "high_turnovers": "how the team plays", "counterpress_5s": "how the team plays", "passes_per_sequence": "how the team plays", "direct_speed": "how the team plays", "buildup_attacks": "how the team plays", "direct_attacks": "how the team plays"}
DERIVED = {"accuracy": "shots", "conversion": "shots", "shot_share": "shots", "xg_share": "xG", "xg_a_shot": "kinds of chance", "luck": "goals beyond xG", "keeping": "goals beyond xG", "box_share": "possession and territory", "tilt": "possession and territory"}
NAMES = [v[0] for v in DIRECT.values()] + list(ADVANCED) + list(DERIVED)
FAMILY = [v[1] for v in DIRECT.values()] + list(ADVANCED.values()) + list(DERIVED.values())
RAWS = len(DIRECT) + len(ADVANCED)
LATE = np.isin(np.arange(len(NAMES)), range(len(DIRECT), RAWS))          # held for fewer matches: ratings of their own matches only
AT = {k: i for i, k in enumerate(NAMES)}


def join(root):
    sys.path.insert(0, "experiments/improvements")
    import europe_odds as e
    e.RAW, e.COEF = root / "data" / "raw", root / e.COEF
    import europe_level as lv
    import europe_state as st
    matches, _, country = st.load()
    ids, _ = lv.our_ids(matches)
    d = np.load(H / "general/all2.npz")
    at = {k: i for i, k in enumerate(d["id"].tolist())}
    S = np.full((len(d["id"]), RAWS, 2), np.nan, np.float32)
    seen = lost = 0
    for line in (e.RAW / "europe_stats.jsonl").open(encoding="utf-8"):
        mid, _, got = json.loads(line)
        if not got:
            continue
        i = at.get(ids.get(mid))
        if i is None:
            lost += 1
            continue
        seen += 1
        for j, key in enumerate(DIRECT):
            if key in got:
                S[i, j] = got[key]
    nor = e.RAW / "europe_stats_nor.jsonl"                     # Eliteserien, on our ids
    for line in nor.open(encoding="utf-8") if nor.exists() else ():
        mid, _, got = json.loads(line)
        if got and mid in at:
            for j, key in enumerate(DIRECT):
                if key in got:
                    S[at[mid], j] = got[key]
    extras = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]
    rows = [(ids.get(q[0]), q[1]) for q in map(json.loads, (e.RAW / "europe_advanced.jsonl").open(encoding="utf-8"))] + [(k, v.get("advanced")) for k, v in extras.items()]
    for mid, got in rows:
        if got and mid in at:
            for j, key in enumerate(ADVANCED):
                if key in got and None not in got[key]:
                    S[at[mid], len(DIRECT) + j] = got[key]
    print("with xT", (~np.isnan(S[:, AT["xt"], 0])).sum())
    # a side's xG here and in the file fetched before must agree, or the sides are swapped
    x, y = S[:, AT["xg"]], d["xg"]
    k = ~np.isnan(x[:, 0]) & ~np.isnan(y[:, 0])
    print("joined", seen, "not ours", lost, "; xG the same way round", (np.abs(x[k] - y[k]).max(1) < .15).mean().round(4), "swapped", (np.abs(x[k][:, ::-1] - y[k]).max(1) < .02).sum())
    np.savez(E / "stats.npz", S=S)


def derive(S, goals):
    f = lambda n: S[:, AT[n]]
    g = goals.astype(np.float32)
    share = lambda v, c: np.stack([(v[:, 0] + c) / (v.sum(1) + 2 * c), (v[:, 1] + c) / (v.sum(1) + 2 * c)], 1)
    with np.errstate(all="ignore"):
        sh, on, xg = f("shots"), f("on_target"), f("xg")
        r = lambda a, b: np.where(b > 0, a / b, np.nan)
        out = [r(on, sh), r(np.minimum(g, on), on), share(on, 1), share(xg, .25), r(xg, sh), g - xg, (f("xgot") - g)[:, ::-1], share(f("box_touches"), 2), share(f("passes_forward"), 10)]
    out[1] = np.where(np.isnan(on), np.nan, out[1])
    return np.concatenate([S, np.stack(out, 1)], 1).astype(np.float64)


def country(job):
    """Form and ratings of one league's clubs before each of its matches, and what stood after each day for the European matches."""
    h, a, day, season, goals, S, ask = job
    clubs = np.unique(np.concatenate([h, a])); pos = {c: i for i, c in enumerate(clubs)}
    h, a = np.array([pos[c] for c in h]), np.array([pos[c] for c in a])
    V = derive(S, goals); n, s, T = len(h), V.shape[1], len(clubs)
    dec = .5 ** (1 / np.array(MEM, float))
    num, den = np.zeros((T, s, 2, 4)), np.zeros((T, s, 2, 4)); sn, sd = np.zeros((T, s, 2)), np.zeros((T, s, 2))
    ln, hn, ld = np.zeros(s), np.zeros(s), np.zeros(s)
    A, B = {(q, u): np.zeros((T + 1, T + 1)) for q in HALF for u in (0, 1)}, {q: np.zeros((T + 1, s)) for q in HALF}
    lam = np.diag([3.0] * T + [2.0])
    wide = s * 2 * 5 + s * 3
    X, out, i, prev, cur = np.full((n, wide), np.nan, np.float32), {}, 0, None, None
    ask = sorted(ask); qi = 0
    def state():
        val = num / (den + K); val[den < .5] = np.nan
        sv = np.where(sd >= 1, sn / (sd + K), np.nan)
        R = np.zeros((T, s, len(HALF)))                                             # club x statistic x half-life
        for v, q in enumerate(HALF):
            for u, c in ((0, ~LATE), (1, LATE)):
                R[:, c, v] = np.linalg.solve(A[q, u] + lam, B[q][:, c])[:T]
        none = ld[None] < 5
        R = np.where(none[:, :, None], np.nan, R)
        return np.concatenate([val.reshape(T, -1), sv.reshape(T, -1), R.reshape(T, -1)], 1)
    now = None
    while i < n or qi < len(ask):
        d = day[i] if i < n else 10 ** 9
        while qi < len(ask) and ask[qi][0] <= d:                                      # a European match that day or before sees what stood before it
            t, c = ask[qi]; qi += 1
            if now is None:
                now = state()
            out[t, c] = now[pos[c]].astype(np.float32)
        if i >= n:
            break
        j = i
        while j < n and day[j] == d:
            j += 1
        if season[i] != cur:
            cur = season[i]; sn[:] = 0; sd[:] = 0; num *= .8; den *= .8; now = None
        if prev is not None:
            for q in HALF:
                f = .5 ** ((d - prev) / q); A[q, 0] *= f; A[q, 1] *= f; B[q] *= f
        prev = d
        live = ~np.isnan(V[i:j, 0, 0]).all()
        if live or ld.max() > 0:
            now = state()
            X[i:j] = now[h[i:j]] - now[a[i:j]]
        for q in range(i, j):
            v = V[q]
            if np.isnan(v).all():
                continue
            x, y = h[q], a[q]
            lm, he = np.where(ld > 0, ln / np.maximum(ld, 1e-9), np.nanmean(v, 1)), hn / np.maximum(ld, 1e-9)
            v50 = num[:, :, :, 3] / (den[:, :, :, 3] + K); v50 = np.where(den[:, :, :, 3] < .5, 0, v50)
            new = []
            for t, o, z, sg in ((x, y, 0, 1), (y, x, 1, -1)):
                plain = np.stack([v[:, z], v[:, 1 - z]], 1) - lm[:, None]
                adj = plain - np.stack([sg * he, -sg * he], 1) - np.stack([v50[o, :, 1], v50[o, :, 0]], 1)
                new.append((t, plain, adj, ~np.isnan(adj)))
            for t, plain, adj, ok in new:
                num[t] = num[t] * dec + np.where(ok, adj, 0)[:, :, None]; den[t] = den[t] * dec + ok[:, :, None]
                sn[t] += np.where(ok, plain, 0); sd[t] += ok
            ok = ~np.isnan(v).any(1); f = .5 ** (1 / 300)
            ln = ln * f + np.where(ok, v.mean(1), 0); hn = hn * f + np.where(ok, (v[:, 0] - v[:, 1]) / 2, 0); ld = ld * f + ok
            z = np.zeros(T + 1); z[x], z[y], z[T] = 1, -1, 1
            dv = np.nan_to_num(v[:, 0] - v[:, 1])                     # in the statistic's own units: a spread taken from later matches would be a leak
            for q2 in HALF:
                B[q2] += z[:, None] * dv
                for u, c in ((0, "shots"), (1, "xt")):
                    if not np.isnan(v[AT[c], 0]):
                        A[q2, u] += np.outer(z, z)
        now = None
        i = j
    return X, out


def meta():
    m = [(f"{k}|{fa}|h{w}|d", FAMILY[z]) for z, k in enumerate(NAMES) for fa in ("for", "against") for w in MEM]
    m += [(f"{k}|{fa}|season|d", FAMILY[z]) for z, k in enumerate(NAMES) for fa in ("for", "against")]
    m += [(f"{k}|rating{q}|d", FAMILY[z] + ", ratings") for z, k in enumerate(NAMES) for q in HALF]
    return m


def joint(d, V, rows, halves=(180, 500)):
    """Every club in Europe on one scale for each statistic: a match's difference is club + league against club + league + home; the clubs that play in Europe tie the leagues together."""
    has = np.nonzero(~np.isnan(V[:, 0, 0]))[0]
    clubs = np.unique(np.concatenate([d["h"][has], d["a"][has], d["h"][rows], d["a"][rows]])); c = np.full(d["h"].max() + d["a"].max() + 2, -1); c[clubs] = np.arange(len(clubs))
    nats = np.unique(d["nat"][clubs]); g = {k: len(clubs) + i for i, k in enumerate(nats)}
    N = len(clubs) + len(nats) + 1; s = V.shape[1]
    diff = V[:, :, 0] - V[:, :, 1]
    lam = np.concatenate([np.full(len(clubs), 4.0), np.full(len(nats), 1.0), [1.0]])
    A, B = {(q, u): np.zeros((N, N)) for q in halves for u in (0, 1)}, {q: np.zeros((N, s)) for q in halves}
    out = np.full((len(rows), s * len(halves)), np.nan, np.float32); prev = None; hi = 0
    days = d["day"]
    for t in np.unique(days[rows]):
        lo = hi
        while hi < len(has) and days[has[hi]] < t:
            hi += 1
        new = has[lo:hi]
        if prev is not None:
            for q in halves:
                f = .5 ** ((t - prev) / q); A[q, 0] *= f; A[q, 1] *= f; B[q] *= f
        prev = t
        if len(new):
            h, a = d["h"][new], d["a"][new]; Z = np.zeros((len(new), N)); r = np.arange(len(new))
            Z[r, c[h]] += 1; Z[r, c[a]] -= 1
            Z[r, [g[k] for k in d["nat"][h]]] += 1; Z[r, [g[k] for k in d["nat"][a]]] -= 1
            Z[r, -1] = ~d["neutral"][new]
            y = np.nan_to_num(diff[new])
            for q in halves:
                w = .5 ** ((t - days[new]) / q); B[q] += (Z * w[:, None]).T @ y; A[q, 0] += (Z * w[:, None]).T @ Z
                k = ~np.isnan(diff[new][:, AT["xt"]]); A[q, 1] += (Z[k] * w[k, None]).T @ Z[k]
        if hi < 1500:
            continue
        k = np.nonzero(days[rows] == t)[0]; h, a = d["h"][rows[k]], d["a"][rows[k]]
        for u, q in enumerate(halves):
            b = np.empty((N, s))
            for v, z in ((0, ~LATE), (1, LATE)):
                b[:, z] = np.linalg.solve(A[q, v] + np.diag(lam), B[q][:, z])
            out[k, u * s:(u + 1) * s] = b[c[h]] - b[c[a]] + b[[g[x] for x in d["nat"][h]]] - b[[g[x] for x in d["nat"][a]]]
    return out


def in_europe(d, V, rows, halves=(3, 10)):
    """What a club did and allowed in its last European matches, beyond the competitions' mean."""
    s = V.shape[1]; num, den = {}, {}; out = np.full((len(rows), s * 2 * len(halves)), np.nan, np.float32)
    dec = .5 ** (1 / np.array(halves, float)); ln, ld = np.zeros(s), np.zeros(s); i = 0
    zero = np.zeros((s, 2, len(halves)))
    while i < len(rows):
        j = i
        while j < len(rows) and d["day"][rows[j]] == d["day"][rows[i]]:
            j += 1
        for q in range(i, j):
            v = []
            for c in (d["h"][rows[q]], d["a"][rows[q]]):
                u, w = num.get(c, zero), den.get(c, zero); v.append(np.where(w > .3, u / (w + 2), 0))   # nothing in Europe yet: the mean
            out[q] = (v[0] - v[1]).ravel()
        for q in range(i, j):
            v = V[rows[q]]
            if np.isnan(v).all():
                continue
            lm = np.where(ld > 0, ln / np.maximum(ld, 1e-9), np.nan_to_num(np.nanmean(v, 1)))
            for z, c in enumerate((d["h"][rows[q]], d["a"][rows[q]])):
                p = np.stack([v[:, z], v[:, 1 - z]], 1) - lm[:, None]; ok = ~np.isnan(p)
                num[c] = num.get(c, zero) * dec + np.where(ok, p, 0)[:, :, None]; den[c] = den.get(c, zero) * dec + ok[:, :, None]
            ok = ~np.isnan(v).any(1); f = .5 ** (1 / 300); ln = ln * f + np.where(ok, v.mean(1), 0); ld = ld * f + ok
        i = j
    return out


def build(d, S, workers=12):
    goals = np.column_stack([d["hg"], d["ag"]]); nat = d["nat"][d["h"]]
    order = np.lexsort((d["id"], d["day"]))
    d = {k: (v[order] if len(v) == len(order) else v) for k, v in d.items()}; S, goals, nat = S[order], goals[order], nat[order]
    dom = (nat == d["nat"][d["a"]]) & ~d["euro"]; eu = np.nonzero(d["euro"])[0]
    stats = ~np.isnan(S[:, 0, 0])
    lands = [c for c in np.unique(nat[dom]) if (stats & dom & (nat == c)).sum() > 100]
    first = d["day"][stats].min()
    jobs, where = [], []
    for c in lands:
        k = np.nonzero(dom & (nat == c) & (d["day"] >= first))[0]
        mine = set(np.concatenate([d["h"][k], d["a"][k]]).tolist())
        ask = {(int(d["day"][i]), int(t)) for i in eu for t in (d["h"][i], d["a"][i]) if d["day"][i] >= first and int(t) in mine}
        jobs.append((d["h"][k], d["a"][k], d["day"][k], d["season"][k], goals[k], S[k], ask)); where.append(k)
    if workers:
        with ProcessPoolExecutor(workers) as pool:
            got = list(pool.map(country, jobs))
    else:
        got = list(map(country, jobs))
    lk = np.concatenate(where); LX = np.concatenate([g[0] for g in got])
    stood = {}
    for g in got:
        stood |= g[1]
    V = derive(S, goals)
    W = LX.shape[1]; none = np.full(W, np.nan, np.float32)
    own = np.stack([stood.get((int(d["day"][i]), int(d["h"][i])), none) - stood.get((int(d["day"][i]), int(d["a"][i])), none) for i in eu])
    EX = np.concatenate([own, joint(d, V, eu), in_europe(d, V, eu)], 1)
    m = meta(); s = len(NAMES)
    em = [("league " + a, b) for a, b in m] + [(f"{k}|europe{q}|d", FAMILY[z] + ", all of Europe") for q in (180, 500) for z, k in enumerate(NAMES)]
    em += [(f"{k}|{fa}|in_europe{q}|d", FAMILY[z] + ", in Europe") for z, k in enumerate(NAMES) for fa in ("for", "against") for q in (3, 10)]
    pick = lambda k: dict(id=d["id"][k], day=d["day"][k], season=d["season"][k], goals=goals[k], xg=np.where(np.isnan(d["xg"][k]), S[k][:, AT["xg"]], d["xg"][k]), nat=nat[k], has=stats[k], proper=d["proper"][k], h=d["h"][k], a=d["a"][k])
    return (LX, m, pick(lk)), (EX, em, pick(eu))


def load():
    d = {k: v for k, v in np.load(H / "general/all2.npz").items()}
    return d, np.load(E / "stats.npz")["S"]


def scramble_one(job):
    day, seed, leak = job
    d, S = load()
    near = (d["day"] >= day - 420) & (d["day"] <= day + 45)     # the same code on fourteen months of matches, so that it takes a minute
    S = S[near]; d = {k: v[near] if len(v) == len(near) else v for k, v in d.items()}
    rng = np.random.default_rng(seed); late = d["day"] >= day
    e, T = {k: v.copy() for k, v in d.items()}, S.copy()
    n = late.sum()
    e["hg"][late], e["ag"][late] = rng.integers(0, 6, n), rng.integers(0, 6, n)
    has = late & ~np.isnan(S[:, 0, 0]); T[has] = np.where(np.isnan(S[has]), np.nan, rng.uniform(.1, 30, T[has].shape))
    e["xg"][late] = np.where(np.isnan(d["xg"][late]), np.nan, rng.uniform(0, 4, (n, 2)))
    if leak:                                                     # planted: yesterday's calendar, so that a match sees its own day
        d["day"], e["day"] = d["day"] * 1, e["day"] * 1
        for q in (d, e):
            k = (q["day"] == day) & (np.arange(len(q["day"])) % 2 == 0); q["day"][k] -= 1
    a, b = build(d, S, 0), build(e, T, 0)
    out = [day]
    for p, q in zip(a, b):
        upto, after = p[2]["day"] <= day, p[2]["day"] > day
        same = (p[0] == q[0]) | (np.isnan(p[0]) & np.isnan(q[0]))
        out += [int((~same[upto]).sum()), int(upto.sum() * p[0].shape[1]), float((~same[after]).mean()) if after.any() else None]
    return leak, out


if __name__ == "__main__":
    t = time.time(); E.mkdir(exist_ok=True)
    if sys.argv[1] == "join":
        join(Path(sys.argv[2]))
    elif sys.argv[1] == "build":
        for (X, m, info), name in zip(build(*load()), ("league", "europe")):
            np.savez(E / f"{name}.npz", X=X, names=np.array([a for a, _ in m]), family=np.array([b for _, b in m]), **info)
            print(name, X.shape, "with anything", (~np.isnan(X).all(1)).sum(), "families", len({b for _, b in m}))
    else:
        d, S = load(); days = np.unique(d["day"][d["euro"] & (d["season"] >= 2022)]); rng = np.random.default_rng(3)
        jobs = [(int(x), int(x), "") for x in sorted(rng.choice(days[10:-10], 5, replace=False))] + [(int(days[len(days) // 2]), 1, "day")]
        with ProcessPoolExecutor(6) as pool:
            for leak, (day, *r) in pool.map(scramble_one, jobs):
                print(f"{leak or 'real':5s} day {day}: league {r[0]} of {r[1]} changed up to it, {r[2]:.0%} after; Europe {r[3]} of {r[4]}, {r[5]:.0%} after", flush=True)
    print(round(time.time() - t), "s")
