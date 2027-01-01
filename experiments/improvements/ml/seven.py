"""Seven ideas nobody had tested: who came and went, flanks, out of position, takers, age, national teams, missing days ahead. Protocol and results: seven.md. ML environment, from the repo root; first `seven_data.py`.

    seven.py build | scramble DAY PLANTED | ahead
    seven.py dev N|U|L|R|S [null]          # questions A and B to 2024; writes what is to be scored -> out/ml/gaps/seven_MODEL.json
    seven.py final N|U|L|R|S               # that, once, on 2025-2026
    seven.py after N|U|L|S                 # two single numbers, thought of afterwards
"""
import json
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements/ml"]
H = Path("experiments/improvements/out/ml"); G = H / "gaps"
FAM = {"who came and went": ("xi_from", "new", "new_from", "new_unknown", "gone", "gone_to", "new_from_early", "gone_early"), "flanks": ("flank_threat", "flank_shots", "one_sided", "back_missing"), "out of position": ("odd_back", "odd_up", "odd_line", "odd_side"),
       "takers missing": ("pen_out", "set_out", "freekick_out"), "age": ("age", "old", "young", "old_short_rest", "old_crowded", "age_late", "height", "tallest"), "national teams": ("break_favourite", "capped", "capped_after_break", "tournament", "break_home"),
       "missing days ahead": ("ahead_1", "ahead_3")}
SIDE = [k for v in FAM.values() for k in v if k not in ("break_favourite", "break_home", "old_short_rest", "old_crowded", "age_late", "capped_after_break")] + ["out_today"]; AT = {k: i for i, k in enumerate(SIDE)}
line = lambda p: -1 if p < 20 else 0 if p < 50 else 1 if p < 90 else 2
lane = lambda p: -1 if p < 20 else 0 if p % 10 <= 3 else 2 if p % 10 >= 7 else 1


def raw():
    z, d = dict(np.load(G / "squads.npz")), dict(np.load(G / "seven_data.npz")); at = {i: k for k, i in enumerate(z["id"].tolist())}; w = z | d; w["out"] = {}; assert (np.diff(d["called"][:, 1]) >= 0).all(); agree, front = [], []
    ex = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))["matches"]; no = {p: k for k, p in enumerate(z["people"].tolist())}
    for f in ("lineups", "lineups_archive"):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            if i not in at or z["squad"][at[i], 0, 0] < 0:
                continue
            who, threat, y = {}, np.zeros((2, 3)), {}
            for s, side in enumerate(("home", "away")):
                for q in v[side]["starters"] + v[side]["subs"]:
                    who[q[1]] = (s, no.get(q[0], -1)); xy = q[12].get("xy") if len(q) > 12 and q[12] else None
                    if xy:
                        l = 0 if xy[1] > .66 else 2 if xy[1] < .34 else 1; threat[s, l] += max(q[11] or 0, 0); y[q[1]] = xy[1]
            shots = []
            for q in (ex.get(i) or {}).get("shots") or []:
                s, p = who.get(q[11], (q[1], -1)); agree.append(s == q[1]) if q[11] in who else None
                if q[11] in y and abs(y[q[11]] - .5) > .2:
                    front.append((y[q[11]] - .5, q[3] - 34))
                shots.append((s, 0 if q[3] < 27 else 2 if q[3] > 41 else 1, q[4] or 0, p, q[9] == "Penalty", q[9] in ("FromCorner", "SetPiece", "FreeKick", "ThrowInSetPiece"), q[9] == "FreeKick"))
            w["out"][at[i]] = (threat, shots)
    print(f"shots: the side by name and by flag agree {np.mean(agree):.3f}; r of a man's place and where he shoots from {np.corrcoef(np.array(front).T)[0, 1]:+.2f}; matches {len(w['out'])}"); return w


def walk(w):
    S, P, day, C, season = w["squad"], w["pos"], w["day"], (w["h"], w["a"]), w["season"]; n = len(day); X = np.full((n, 2, len(SIDE)), np.nan); marks, level = w["marks"], w["level"]; born, tall = w["born"], w["tall"]; called = w["called"]
    club, seen, first, prior, past = {}, {}, {}, {}, defaultdict(lambda: deque(maxlen=30)); lines, sides = defaultdict(lambda: np.zeros(3)), defaultdict(lambda: np.zeros(3)); count, log, held, since = defaultdict(Counter), defaultdict(deque), Counter(), {}
    form, missed, roster = defaultdict(lambda: deque(maxlen=10)), Counter(), defaultdict(set); played, year = Counter(), {}; cap, tour = {}, {}; c = 0
    A, D, SA, SD = (defaultdict(lambda: np.zeros(3)) for _ in range(4)); mean = [np.full(3, .3), np.full(3, .4)]; backs = defaultdict(lambda: deque(maxlen=10)); pens, sets, free = defaultdict(deque), defaultdict(deque), defaultdict(deque); fade = .5 ** .1
    lev = lambda t, d: level[max(np.searchsorted(marks, d, "right") - 1, 0), t]
    for m in range(n):
        d = int(day[m])
        while c < len(called) and called[c, 1] < d:
            cap[int(called[c, 0])] = tour[int(called[c, 0])] = int(called[c, 1]); c += 1
        if S[m, 0, 0] >= 0:
            both = [int(C[s][m]) for s in (0, 1)]; f = X[m]; share = {}
            for s, t in enumerate(both):
                for k, v in (("a", A), ("d", D), ("sa", SA), ("sd", SD)):
                    b = mean[k in ("sa", "sd")]; q = v[t] + 3 * b; share[k, s] = q / q.sum() - b / b.sum()
            for s, t in enumerate(both):
                q = [int(p) for p in S[m, s] if p >= 0]; e = q[:11]; here = set(q); own = lev(t, d); old = held[t] >= 10; put = lambda k, v: f.__setitem__((s, AT[k]), v); early = np.exp(-played[t] / 8) if year.get(t) == season[m] else 1.0
                if not old:
                    continue
                w1 = [np.nanmean([lev(x, y) for y, x in list(past[p])[-30:]]) - own for p in e if len(past[p]) >= 5]; put("xi_from", np.nansum(w1) / 11)
                fresh = [p for p in e if (club.get(p) != t or d - first.get((p, t), d) <= 180) and d - since[t] >= 250]; frm = [lev(prior[p][0], prior[p][1]) - own for p in fresh if p in prior and prior[p][0] != t] + [lev(club[p], seen[p]) - own for p in fresh if p in club and club[p] != t]; frm = [x for x in frm if x == x]
                put("new", len(fresh)); put("new_from", sum(frm)); put("new_unknown", len(fresh) - len(frm)); put("new_from_early", sum(frm) * early)
                while log[t] and d - log[t][0][0] > 365:
                    for p in log[t].popleft()[1]:
                        count[t][p] -= 1
                        if not count[t][p]:
                            del count[t][p]
                tot = sum(count[t].values()); lost = [(v / tot, p) for p, v in count[t].items() if club[p] != t or (d - seen[p] >= 120 and p not in here)]; put("gone", sum(v for v, _ in lost)); put("gone_early", sum(v for v, _ in lost) * early); put("gone_to", np.nansum([v * (lev(club[p], d) - own) for v, p in lost if club[p] != t]))
                L, Z = [line(x) for x in P[m, s]], [lane(x) for x in P[m, s]]; odd = [0.0] * 4
                for p, l, y in zip(e, L, Z):
                    k = lines[p]
                    if l >= 0 and k.sum() >= 10:
                        r = k / k.sum(); odd[0] += l == 0 and r[0] <= .2; odd[1] += l > 0 and r[0] >= .8; odd[2] += 1 - r[l]
                    k = sides[p]
                    if y in (0, 2) and k[0] + k[2] >= 10:
                        odd[3] += k[y] / (k[0] + k[2]) <= .2
                for k, v in zip(("odd_back", "odd_up", "odd_line", "odd_side"), odd):
                    put(k, v if P[m, s, 0] > 0 else np.nan)
                b = np.array([(d - born[p]) / 365.25 for p in e]); ok = ~np.isnan(b)
                if ok.sum() >= 7:
                    put("age", b[ok].mean()); put("old", (b[ok] >= 32).mean() * 11); put("young", (b[ok] < 22).mean() * 11)
                b = tall[e]; ok = ~np.isnan(b)
                if ok.sum() >= 7:
                    put("height", b[ok].mean()); put("tallest", np.sort(b[ok])[-5:].mean())
                put("capped", sum(d - cap.get(p, -9999) <= 1500 for p in e)); put("tournament", sum(d - tour.get(p, -9999) <= 60 for p in e))
                reg = [p for p in roster[t] if club[p] == t and d - seen[p] <= 200 and len(form[p]) >= 5 and 2 * sum(form[p]) >= len(form[p])]; put("ahead_1", sum(missed[p] >= 1 for p in reg)); put("ahead_3", sum(missed[p] >= 3 for p in reg)); put("out_today", sum(p not in here for p in reg))
                if m in w["out"] and held[t] >= 10:
                    o = 1 - s; put("flank_threat", 100 * float(share["a", s] @ share["d", o])); put("flank_shots", 100 * float(share["sa", s] @ share["sd", o])); put("one_sided", abs(share["a", s][0] - share["a", s][2])); v = 0.0
                    for l in (0, 2):
                        k = Counter(p for x in backs[t] for p, y in x if y == l).most_common(1)
                        if k and k[0][1] >= 5 and k[0][0] not in e:
                            v -= 1 + 5 * share["a", o][2 - l]
                    put("back_missing", v)
                    for k, book, span in (("pen_out", pens, 730), ("set_out", sets, 365), ("freekick_out", free, 365)):
                        while book[t] and d - book[t][0][0] > span:
                            book[t].popleft()
                        x = sum(v for _, _, v in book[t]); put(k, sum(v for _, p, v in book[t] if p not in e) / (x + {"pen_out": 1, "set_out": 1, "freekick_out": 2}[k]))
            for s, t in enumerate(both):                                                                   # what the match told
                q = [int(p) for p in S[m, s] if p >= 0]; here = set(q); since.setdefault(t, d); held[t] += 1; log[t].append((d, q[:11]))
                for p in roster[t]:
                    missed[p] += p not in here
                for j, p in enumerate(q):
                    if club.get(p) != t:
                        if p in club:
                            prior[p] = (club[p], seen[p]); roster[club[p]].discard(p); form[p].clear()
                        first[p, t] = d
                    club[p], seen[p], missed[p] = t, d, 0; roster[t].add(p); past[p].append((d, t)); form[p].append(j < 11)
                    if j < 11:
                        count[t][p] += 1; l, y = line(P[m, s, j]), lane(P[m, s, j])
                        if l >= 0:
                            lines[p] *= .97; lines[p][l] += 1
                            if y != 1:
                                sides[p] *= .97; sides[p][y] += 1
                backs[t].append([(p, lane(x)) for p, x in zip(q[:11], P[m, s]) if line(x) == 0])
                for p in [p for p in roster[t] if d - seen[p] > 400]:
                    roster[t].discard(p)
            if m in w["out"]:
                threat, shots = w["out"][m]; x = np.zeros((2, 3))
                for s, l, v, p, pen, st, fr in shots:
                    x[s, l] += v * (not pen); t = both[s]
                    if pen:
                        pens[t].append((d, p, 1.0))
                    if st:
                        sets[t].append((d, p, v))
                    if fr:
                        free[t].append((d, p, 1.0))
                for s, t in enumerate(both):
                    A[t] = A[t] * fade + threat[s]; D[t] = D[t] * fade + threat[1 - s]; SA[t] = SA[t] * fade + x[s]; SD[t] = SD[t] * fade + x[1 - s]
                mean = [.99 * mean[0] + .005 * threat.sum(0), .99 * mean[1] + .005 * x.sum(0)]
        for s in (0, 1):
            t = int(C[s][m])
            if year.get(t) != season[m]:
                year[t], played[t] = season[m], 0
            played[t] += 1
    return X


def breaks(w):
    """Days of a national-team break: weekends in March, September, October and November when the ten biggest leagues hardly play; and each match's: is it the first weekend after one?"""
    a = np.load(H / "general/all2.npz"); nat = dict(zip(a["id"].tolist(), a["nat"][a["h"]].tolist())); euro = dict(zip(a["id"].tolist(), a["euro"].tolist())); N = np.array([nat[i] for i in w["id"].tolist()]); lg = ~np.array([euro[i] for i in w["id"].tolist()]); code = a["nats"]; big = np.isin(N, [i for i, c in enumerate(code.tolist()) if c in ("ENG", "ESP", "ITA", "GER", "FRA", "NED", "POR", "BEL", "TUR", "SCO")]) & lg
    week = (w["day"] + 2 - 4) // 7; c = np.bincount(week[big & np.isin((w["day"] + 2) % 7, (4, 5, 6, 0))], minlength=week.max() + 2); month = ((np.datetime64("2014-01-01") + np.arange(len(c)) * 7 + 3).astype("datetime64[M]").astype(int) % 12) + 1; off = (c < 12) & np.isin(month, (3, 9, 10, 11)); after = np.zeros(len(c) + 1, bool); after[1:] = off; after[:-1] &= ~off
    print("national-team weekends a season since 2021:", {int(y): int((off & ((np.datetime64("2014-01-01") + np.arange(len(c)) * 7 + 3).astype("datetime64[Y]").astype(int) + 1970 == y)).sum()) for y in range(2021, 2027)}, "big ten found", len(np.unique(N[big]))); return after[week]


def build():
    t0 = time.time(); w = raw(); X = walk(w); b = breaks(w); np.savez_compressed(G / "seven.npz", id=w["id"], X=X, after_break=b); k = ~np.isnan(X[:, 0, AT["new"]]) & ~np.isnan(X[:, 1, AT["new"]]); print(f"{time.time() - t0:.0f} s; matches known {k.sum()}, after a break {(b & k).sum()}")
    print({a: (round(float(np.nanmean(X[k][:, :, i])), 2), round(float(np.nanstd(X[k][:, :, i])), 2), f"{(~np.isnan(X[k][:, :, i])).mean():.0%}") for a, i in AT.items()})


def scramble(day, leak):
    w = raw(); base = np.load(G / "seven.npz")["X"]; rng = np.random.default_rng(3); ok = w["squad"][:, 0, 0] >= 0
    for day, leak in ((day, leak),):
        v = dict(w); late = np.nonzero((w["day"] > day - leak) & ok)[0]; p = rng.permutation(late); v["squad"], v["pos"], v["level"], v["called"] = w["squad"].copy(), w["pos"].copy(), w["level"].copy(), w["called"].copy(); v["squad"][late], v["pos"][late] = w["squad"][p], w["pos"][p]; j = w["marks"] > day - leak; v["level"][j] = rng.normal(0, 1, v["level"][j].shape)
        c = w["called"][:, 1] > day - leak; v["called"][c, 0] = rng.integers(0, len(w["born"]), c.sum()); nor = [m for m in w["out"] if w["day"][m] > day - leak]; v["out"] = dict(w["out"]) | {m: w["out"][int(q)] for m, q in zip(nor, rng.permutation(nor))}
        X = walk(v); diff = ~((X == base) | (np.isnan(X) & np.isnan(base))); up = w["day"] <= day; print(f"day {day}{' LEAK PLANTED' if leak else ''}: {diff[up].sum()} of {diff[up].size} changed up to it, {diff[~up].mean():.0%} after", flush=True)


def ahead():
    x = np.load(G / "seven.npz")["X"]; a, b, o = (x[:, :, AT[k]].ravel() for k in ("ahead_1", "ahead_3", "out_today")); k = ~np.isnan(a); print(f"regulars out today, a side: {o[k].mean():.2f}; out of the last squad {a[k].mean():.2f}, of the last three {b[k].mean():.2f}; r with today's {np.corrcoef(a[k], o[k])[0, 1]:.2f} and {np.corrcoef(b[k], o[k])[0, 1]:.2f}")


def load(model, made_up=False):
    import back
    import gaps as g
    D = back.load(model, made_up); z = np.load(G / "seven.npz"); at = {i: k for k, i in enumerate(z["id"].tolist())}; r = np.array([at[i] for i in D["id"].tolist()]); x, br = z["X"][r], z["after_break"][r].astype(float); s = lambda k: x[:, 0, AT[k]] - x[:, 1, AT[k]]; C = lambda k: D["C"][:, :, g.AT[k]]; own = lambda k, c: x[:, 0, AT[k]] * c[:, 0] - x[:, 1, AT[k]] * c[:, 1]; F = {}
    known = np.where(np.isnan(x[:, :, AT["new"]]).any(1), np.nan, 1.0)
    for k in (k for v in FAM.values() for k in v):
        F[k] = {"break_favourite": lambda: br * D["base_diff"] * known, "break_home": lambda: br * known, "capped_after_break": lambda: br * s("capped"), "old_short_rest": lambda: own("old", C("rest_short")), "old_crowded": lambda: own("old", C("in14") - 2.2), "age_late": lambda: (x[:, 0, AT["age"]] - x[:, 1, AT["age"]]) * C("late")[:, 0]}.get(k, lambda: s(k))()
    D["seven"] = np.column_stack(list(F.values())); D["fam"] = np.array([f for f, v in FAM.items() for _ in v]); D["names"] = np.array(list(F)); D["out"] = s("out_today")[:, None]
    if model != "N":
        k = ~np.isin(D["fam"], ("flanks", "takers missing")); D["seven"], D["fam"], D["names"] = D["seven"][:, k], D["fam"][k], D["names"][k]
    return D


def fitted(D, X, b, years):
    import europe_learn as E
    import learn as L
    s, add = D["season"], np.zeros(len(D["y"]))
    for T in years:
        for half in (False, True):
            te = np.nonzero((s == T) & (D["spring"] == half))[0]
            if len(te):
                tr = np.nonzero((D["day"] < D["day"][te].min()) & (s >= 2018))[0]; A, B = E.standard(X, tr, te, D["group"])
                if np.abs(A).max() > 0:
                    r, w = L.looks(D, tr, "base"); add[te] = E.learner(b, .03 if b == "ridge" else 60, A, r, w, B)
    return add


def score(D, add, rows):
    import europe_learn as E
    import learn as L
    return E.scores(L.moved(D["base"][rows], D["base_diff"][rows], D["base_total"][rows], add[rows]), D["y"][rows])[0]


def say(lab, v, D, rows, known, years):
    import europe_learn as E
    import learn as L
    lo, hi = E.boot(v, D["day"][rows], 4000); print(f"{lab:46s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | known {v[known].mean():+.4f} (t {L.tval(v[known]):+.1f}) | " + " ".join(f"{v[D['season'][rows] == T].mean():+.4f}" for T in years), flush=True)


def run(model, part, null=False):
    import contextlib
    import io
    import gaps as g
    D = load(model, null); years = range(2020, 2025) if part == "dev" else range(2025, 2027); rows = np.nonzero(np.isin(D["season"], years))[0]; known = ~np.isnan(D["seven"][rows][:, 0]); base = score(D, np.zeros(len(D["y"])), rows); V = g.world("V") if model == "N" else None; print(f"== {model}{' made-up results' if null else ''}, {part}: n {len(rows)}, squads known {known.sum()}", flush=True)
    if V is not None:
        j = {i: q for q, i in enumerate(V["id"].tolist())}; vm = np.array([j[i] for i in D["id"].tolist()]); V = {k: V[k][vm] for k in ("base", "base_diff", "base_total", "y")}
    fams = list(dict.fromkeys(D["fam"].tolist())); cols = lambda f: D["seven"] if f == "all of them" else D["seven"][:, D["fam"] == f]; got = {}
    if part == "dev":
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.families(D, D["seven"], D["names"], D["fam"])
        print(out.getvalue(), end=""); strong = [f for f in fams for l in out.getvalue().splitlines() if l.strip().startswith(f + " ") and float(l.split("Holm")[1].split()[0]) < .05]; todo = [(f, b) for f in fams + ["all of them"] for b in ("ridge", "lightgbm")]
    else:
        todo = [tuple(x) for x in json.loads((G / f"seven_{model}.json").read_text())]
    for f, b in todo:
        add = fitted(D, cols(f), b, years); got[f, b] = score(D, add, rows); say(f"{f}, {b}", got[f, b] - base, D, rows, known, years)
        if V is not None:
            say("   on v9.1", score(V, add, rows) - score(V, np.zeros(len(add)), rows), D, rows, known, years)
        if part == "final" and model in "LRS":
            say("   added to the load metric", score(D, fitted(D, np.column_stack([D["metric"], cols(f)]), b, years), rows) - score(D, fitted(D, D["metric"], b, years), rows), D, rows, known, years)
    if part == "dev":
        for lab, X in (("regulars out today", D["out"]), ("known days ahead", cols("missing days ahead")[:, :1])):
            say(f"  one number: {lab}, ridge", score(D, fitted(D, X, "ridge", years), rows) - base, D, rows, known, years)
        if not null:
            pick = [min(got, key=lambda k: got[k].mean())]; pick += [k for f in strong if (k := min(((f, b) for b in ("ridge", "lightgbm")), key=lambda k: got[k].mean())) not in pick]; (G / f"seven_{model}.json").write_text(json.dumps(pick)); print("to be scored:", pick)


def after(model):
    """Two single numbers, thought of after the last seasons were opened."""
    import gaps as g
    import learn as L
    D = load(model); N = D["names"].tolist(); s = D["season"]; z = np.load(G / "seven.npz"); V = g.world("V") if model == "N" else None
    if V is not None:
        j = {i: q for q, i in enumerate(V["id"].tolist())}; vm = np.array([j[i] for i in D["id"].tolist()]); V = {k: V[k][vm] for k in ("base", "base_diff", "base_total", "y")}
    for lab, c in (("gone, early in the season", "gone_early"), ("been at a tournament, after a break", "capped_after_break")):
        x = D["seven"][:, [N.index(c)]]
        for years in (range(2020, 2025), range(2025, 2027)):
            rows = np.nonzero(np.isin(s, years))[0]; known = ~np.isnan(x[rows, 0]); add = fitted(D, x, "ridge", years); say(f"{model} {years[0]}-{years[-1]} {lab}", score(D, add, rows) - score(D, 0 * add, rows), D, rows, known, years)
            if V is not None:
                say("   on v9.1", score(V, add, rows) - score(V, 0 * add, rows), D, rows, known, years)
    e = {i: k for k, i in enumerate(z["id"].tolist())}; r = np.array([e[i] for i in D["id"].tolist()]); gone, early = z["X"][r][:, :, AT["gone"]], z["X"][r][:, :, AT["gone_early"]]; d = gone[:, 0] - gone[:, 1]
    with np.errstate(all="ignore"):
        n = np.nanmean(-8 * np.log(early / gone), 1)                                       # league matches played this season, both sides' mean
    for lab, a, b in (("matches 1-5", -1, 4.6), ("6-10", 4.6, 9.6), ("11-20", 9.6, 19.6), ("after 20", 19.6, 99)):
        out = []
        for lo, hi in ((2021, 2024), (2025, 2026)):
            k = np.nonzero((n > a) & (n <= b) & ~np.isnan(d) & (s >= lo) & (s <= hi))[0]
            if len(k) < 60:
                continue
            rr, w = L.looks(D, k, "base"); X = np.column_stack([d[k], np.ones(len(k)), D["base_diff"][k]]) * np.sqrt(w)[:, None]; y = rr * np.sqrt(w); q = np.linalg.lstsq(X, y, rcond=None)[0]; se = np.sqrt(np.linalg.inv(X.T @ X)[0, 0] * ((y - X @ q) ** 2).mean()); out.append(f"{lo}-{hi}: {q[0] * .1:+.3f} goals for a tenth of last year's starts gone (t {q[0] / se:+.1f}, n {len(k)}, a side has {np.nanmean(gone[k]):.2f} gone)")
        print(f"  {lab:12s}", " | ".join(out))


if __name__ == "__main__":
    a = sys.argv[1:]; null = "null" in a; {"build": build, "scramble": lambda: scramble(int(a[1]), int(a[2])), "ahead": ahead, "dev": lambda: run(a[1], "dev", null), "final": lambda: run(a[1], "final"), "after": lambda: after(a[1])}[a[0]]()
