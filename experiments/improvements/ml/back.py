"""Time since a player came back from a long absence: protocol and results in back.md. From the repo root; P is the project's Python, M the ML environment.

    P back.py squads FOLDER            # who was in the eleven and on the bench, every match -> out/ml/gaps/squads.npz
    M back.py build | scramble         # the features -> out/ml/gaps/back.npz; the leak check
    P back.py check                    # against the injury reports in data/squads.json
    M back.py player [null] | side [FIRST LAST]        # questions 1 and 2
    M back.py odds N|U|L|R|S dev|final [null]          # question 3; final reads the choice in out/ml/gaps/back_MODEL.json
"""
import json
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
H = Path("experiments/improvements/out/ml"); G = H / "gaps"
NAMES = ("first start back", "second and third", "fourth to sixth", "seventh to eleventh", "fading", "fading, long absence", "back on the bench", "regulars still out")
STAGE = ((0, 0), (1, 2), (3, 5), (6, 10))


def squads(root):
    import europe_odds as e
    e.RAW, e.COEF = Path(root) / "data/raw", Path(root) / "data/raw/uefa_coefficients.json"
    import europe_level as lv
    import europe_state as st
    matches, _, _ = st.load(); ids, _ = lv.our_ids(matches); got = {ids[p]: ([[q[0] for q in s] for s in v[:2]], [list(s) for s in v[2:4]]) for p, v in json.loads((e.RAW / "europe_lineups.json").read_text(encoding="utf-8")).items() if v and p in ids}
    for f in ("lineups", "lineups_archive"):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            got[i] = ([[q[0] for q in v[s]["starters"]] for s in ("home", "away")], [[q[0] for q in v[s]["subs"]] for s in ("home", "away")])
    a = np.load(H / "general/all2.npz"); o = np.lexsort((np.arange(len(a["id"])), a["day"])); people = {}; S = np.full((len(o), 2, 26), -1, np.int32); bench = []
    for k, i in enumerate(a["id"][o].tolist()):
        v = got.get(i)
        if v and all(len(x) == 11 for x in v[0]) and all(len(x) >= 4 for x in v[1]):
            for z in (0, 1):
                q = [people.setdefault(p, len(people)) for p in v[0][z] + [b if isinstance(b, str) else b[0] for b in v[1][z]][:15]]; S[k, z, :len(q)] = q; bench.append(len(q) - 11)
    np.savez_compressed(G / "squads.npz", id=a["id"][o], day=a["day"][o], h=a["h"][o], a=a["a"][o], season=a["season"][o], squad=S, people=np.array(list(people)))
    print("matches with both squads", (S[:, 0, 0] >= 0).sum(), "players", len(people), "bench", np.percentile(bench, (5, 50, 95)))


class Man:
    __slots__ = ("club", "hist", "last", "missed", "k", "back", "gap", "regular")

    def __init__(self, club):
        self.club, self.hist, self.last, self.missed, self.k, self.back, self.gap, self.regular = club, deque(maxlen=10), -999, 0, -1, -999, 0, False


def walk(z):
    """Every match in order: the features from squads up to and with today's, and each starter's stage (starts since coming back, -1 if none; days; matches missed)."""
    S, day, clubs = z["squad"], z["day"], (z["h"], z["a"]); n = len(day); X = np.full((n, 2, len(NAMES)), np.nan); stage = np.full((n, 2, 11, 3), -1, np.int32); man, roster, held = {}, {}, {}; events = []
    for m in np.nonzero(S[:, 0, 0] >= 0)[0]:
        d = int(day[m])
        for s in (0, 1):
            t = int(clubs[s][m]); q = S[m, s]; q = q[q >= 0].tolist(); eleven, here = q[:11], set(q); ros = roster.setdefault(t, {}); f = [0.0] * len(NAMES)
            for p in list(ros):
                w = ros[p]
                if p not in here:
                    w.missed += 1
                    if d - w.last > 400:
                        del ros[p]; continue
                    if w.regular and w.missed >= 3 and d - w.last <= 200:
                        f[7] += 1
            for j, p in enumerate(q):
                w = man.get(p)
                if w is None or w.club != t or p not in ros:
                    if w is not None and w.club != t:
                        roster.get(w.club, {}).pop(p, None)
                    w = man[p] = Man(t); ros[p] = w
                elif w.missed >= 3 and d - w.last >= 21:
                    if w.regular:
                        w.k, w.back, w.gap = 0, d, w.missed; events.append((m, s, p, d - w.last, w.missed, d))
                    else:
                        w.k = -1
                    w.hist.clear() if w.missed > 30 else None
                on = j < 11
                if w.k >= 0 and (w.k > 10 or d - w.back > 365):
                    w.k = -1
                if w.k >= 0:
                    fade = .5 ** ((d - w.back) / 21)
                    if on:
                        f[next(i for i, (a, b) in enumerate(STAGE) if a <= w.k <= b)] += 1; f[4] += fade; f[5] += fade * (w.gap >= 8); stage[m, s, j] = w.k, d - w.back, w.gap
                    elif w.k == 0:
                        f[6] += 1
                    w.k += on
                w.hist.append(on); w.last, w.missed = d, 0; w.regular = len(w.hist) >= 5 and 2 * sum(w.hist) >= len(w.hist)
            if held.get(t, 0) >= 10:
                X[m, s] = f
            held[t] = held.get(t, 0) + 1
    return X, stage, np.array(events, np.int32)


def build():
    t0 = time.time(); z = dict(np.load(G / "squads.npz")); X, stage, ev = walk(z); np.savez_compressed(G / "back.npz", id=z["id"], X=X, stage=stage, events=ev); k = ~np.isnan(X[:, :, 0]).any(1)
    print(f"{time.time() - t0:.0f} s; comebacks {len(ev)}, matches known {k.sum()}; days out {np.percentile(ev[:, 3], (10, 25, 50, 75, 90))}, matches missed {np.percentile(ev[:, 4], (10, 25, 50, 75, 90))}"); print("a side, on average:", {a: round(float(b), 3) for a, b in zip(NAMES, X[k].mean((0, 1)))})


def scramble():
    z = dict(np.load(G / "squads.npz")); base = walk(z)[0]; rng = np.random.default_rng(3)
    for day, leak in ((3300, 0), (3950, 0), (3950, 4), (4300, 0)):
        w = z | {"squad": z["squad"].copy()}; late = np.nonzero((z["day"] > day - leak) & (z["squad"][:, 0, 0] >= 0))[0]; w["squad"][late] = w["squad"][rng.permutation(late)]; X = walk(w)[0]; diff = ~((X == base) | (np.isnan(X) & np.isnan(base))); up = z["day"] <= day
        print(f"day {day}{' LEAK PLANTED' if leak else ''}: {diff[up].sum()} of {diff[up].size} changed up to it, {diff[~up].mean():.0%} after")


def check():
    """Injury reports on file (fotmob's team pages, from 12 December 2026) against the last squads before them."""
    import subprocess
    first = subprocess.run(["git", "log", "--format=%H %cI", "--reverse", "--", "data/squads.json"], capture_output=True, text=True).stdout.split("\n")[0].split(); data = json.loads(subprocess.run(["git", "show", first[0] + ":data/squads.json"], capture_output=True, text=True, encoding="utf-8").stdout); rows = {}
    for f in ("lineups",):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            for s in ("home", "away"):
                rows.setdefault(i, []).append({q[1]: j < 11 for j, q in enumerate(v[s]["starters"] + v[s]["subs"])})
    a = np.load(G / "squads.npz"); day = dict(zip(a["id"].tolist(), a["day"].tolist())); season = dict(zip(a["id"].tolist(), a["season"].tolist())); T = {k: 0 for k in ("hurt out", "hurt in", "fit out", "fit in")}; last = max(d for i, d in day.items() if i in rows)
    for team in data["teams"].values():
        names = {p[0]: p[3] for p in team["players"]}; own = sorted(((day[i], r) for i, v in rows.items() if season.get(i) == 2026 for r in v if len(set(r) & set(names)) >= 9), key=lambda x: x[0])
        for p, hurt in names.items():
            h = [r.get(p) for _, r in own]; seen = [j for j, x in enumerate(h) if x is not None]
            if not seen or len(own) < 10:
                continue
            before = [h[j] for j in seen][-10:]; gone = len(h) - 1 - seen[-1]
            if len(before) >= 5 and 2 * sum(before) >= len(before):
                T[("hurt " if hurt else "fit ") + ("out" if gone >= 3 else "in")] += 1
    print("reports of", first[1][:10], "last match on day", last, "regulars of 2026:", T)


def cluster(X, y, g):
    I = np.linalg.pinv(X.T @ X); b = I @ (X.T @ y); e = y - X @ b; u = np.unique(g, return_inverse=True)[1]; s = np.zeros((u.max() + 1, X.shape[1])); np.add.at(s, u, X * e[:, None]); c = u.max() + 1; return b, np.sqrt(np.diag(I @ (s.T @ s) @ I) * c / (c - 1))


def player(null=False):
    z, b = dict(np.load(G / "squads.npz")), dict(np.load(G / "back.npz")); at = {i: k for k, i in enumerate(z["id"].tolist())}; rows = []
    for f in ("lineups", "lineups_archive"):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            m = at.get(i)
            if m is None or z["squad"][m, 0, 0] < 0:
                continue
            for s, side in enumerate(("home", "away")):
                for j, q in enumerate(v[side]["starters"]):
                    st = b["stage"][m, s, j]; mins = q[5] or np.nan; rows.append((z["squad"][m, s, j], 2 * m + s, z["day"][m], st[0], st[2], q[4] or np.nan, mins, (q[10] if q[10] is not None else np.nan) / mins * 90, (q[11] if q[11] is not None else np.nan) / mins * 90, q[2] < 20))
    R = np.array(rows, float); R = R[np.lexsort((R[:, 2], R[:, 0]))]; who, k, gap = R[:, 0], R[:, 3].copy(), R[:, 4].copy(); pre = np.zeros(len(R), bool)
    if null:                                                                                           # the same comebacks at other starts of the same players
        rng = np.random.default_rng(5)
        for p in np.unique(who[k >= 0]):
            i = np.nonzero(who == p)[0]; r = rng.integers(1, len(i)) if len(i) > 1 else 0; k[i], gap[i] = np.roll(k[i], r), np.roll(gap[i], r)
    for i in np.nonzero(k == 0)[0]:
        q = np.arange(max(0, i - 3), i); pre[q[(who[q] == who[i]) & (k[q] < 0)]] = True
    stage = np.column_stack([pre] + [(k >= a) & (k <= c) for a, c in STAGE]).astype(float); print(f"{'SHUFFLED ' if null else ''}starts {len(R)}, players {len(np.unique(who))}, comebacks with a start {int((k == 0).sum())}; starts in each stage {dict(zip(('three before',) + NAMES[:4], stage.sum(0).astype(int).tolist()))}")

    def fit(X, y, ok):
        X, y, p, m = X[ok], y[ok].copy(), np.unique(who[ok], return_inverse=True)[1], np.unique(R[ok, 1], return_inverse=True)[1]; Z = np.column_stack([y, X])
        for _ in range(60):
            for g in (p, m):
                c = np.bincount(g); Z = Z - np.column_stack([np.bincount(g, Z[:, j]) / c for j in range(Z.shape[1])])[g]
        q, se = cluster(Z[:, 1:], Z[:, 0], p); return "  ".join(f"{a:+.3f} ({a / s:+.1f})" for a, s in zip(q, se))
    long = np.column_stack([stage[:, [0]]] + [stage[:, [j]] * f[:, None] for f in ((gap < 8), (gap >= 8)) for j in (1, 2, 3, 4)])
    for lab, c in (("rating", 5), ("minutes", 6), ("VAEP per 90", 7), ("xT per 90", 8)):
        y = R[:, c]; ok = ~np.isnan(y) & ((R[:, 6] >= 20) | (c == 6)) & ((R[:, 9] == 0) | (c < 7)); print(f"{lab:12s} sd {np.nanstd(y[ok]):.3f} n {ok.sum()} | before, 1, 2-3, 4-6, 7-11: {fit(stage, y, ok)}"); print(f"{'':12s} 3-7 missed: 1, 2-3, 4-6, 7-11, then 8 or more: {fit(long, y, ok).split('  ', 1)[1]}")
        if c != 6:                                                                                      # thought of afterwards: fewer minutes make a lower rating by themselves
            t = R[:, 6] / 90; print(f"{'':12s} minutes held equal | before, 1, 2-3, 4-6, 7-11: {'  '.join(fit(np.column_stack([stage, t, t ** 2, t >= .99]), y, ok).split('  ')[:5])}")


def load(model, made_up=False):
    import gaps as g
    D = g.world(model, made_up); b = dict(np.load(G / "back.npz")); at = {i: k for k, i in enumerate(b["id"].tolist())}; r = np.array([at[i] for i in D["id"].tolist()]); D["back"], D["stage"] = b["X"][r], b["stage"][r]; C, A = D["C"], g.AT
    used = (C[:, :, A["p_acute"]] + .25) / C[:, :, A["p_ratio"]] - .25; side = lambda v: v[:, 0] - v[:, 1]
    D["metric"] = np.stack([side(used), side(C[:, :, A["p_acute"]]), side(C[:, :, A["p_rusty"]]), side(C[:, :, A["after_europe"]])], 1); D["return"] = D["back"][:, 0] - D["back"][:, 1]; return D


def side(first=2020, last=2024):
    import learn as L
    for model in ("L", "S", "U", "N"):
        D = load(model); s = D["season"]; k = np.nonzero((s >= first) & (s <= last) & ~np.isnan(D["return"]).any(1) & ~np.isnan(D["metric"][:, :3]).any(1))[0]; r, w = L.looks(D, k, "base"); d = D["base_diff"][k]; J = np.unique(s[k] * 1000 + D["group"][k], return_inverse=True)[1]; J = np.eye(J.max() + 1)[J]; W = np.sqrt(w)[:, None]
        B = np.column_stack([J, J * d[:, None]]) * W; U, S, _ = np.linalg.svd(B, full_matrices=False); Q = U[:, S > 1e-6 * S[0]]; out = lambda v: v - Q @ (Q.T @ v); y = out(r * W[:, 0])

        def fit(X):
            Z = out(np.nan_to_num(X) * W); Z = Z[:, (Z ** 2).sum(0) > 1e-9]; b = np.linalg.lstsq(Z, y, rcond=None)[0]; se = np.sqrt(np.diag(np.linalg.pinv(Z.T @ Z)) * ((y - Z @ b) ** 2).mean()); return [f"{a:+.3f} ({a / c:+.1f})" for a, c in zip(b, se)]
        X = D["return"][k]; print(f"{model}, n {len(k)}: goals per starter in each stage (t)"); print("   alone           ", dict(zip(NAMES[:4], fit(X[:, :4]))), "regulars out", fit(X[:, 7:])[0]); print("   with load and out", dict(zip(NAMES[:4], fit(np.column_stack([X[:, :4], X[:, 7], D["metric"][k]]))))); print("   fading, long, bench, with load and out", fit(np.column_stack([X[:, 4:], D["metric"][k]]))[:3])


def odds(model, part, null=False):
    import europe_learn as E
    import gaps as g
    import learn as L
    D = load(model, null); y, s = D["y"], D["season"]; years = range(2020, 2025) if part == "dev" else range(2025, 2027); sets = {"time since return": D["return"], "load and return": np.column_stack([D["metric"], D["return"]]), "the load metric": D["metric"]}; rows = np.nonzero(np.isin(s, years))[0]; Q = {}
    todo = [(a, b) for a in sets for b in ("ridge", "lightgbm")] if part == "dev" else [tuple(json.loads((G / f"back_{model}.json").read_text()))]; todo += [("the load metric", todo[0][1])] * (part == "final" and todo[0][0] != "the load metric")
    known = ~np.isnan(D["return"][rows]).any(1); V = g.world("V") if model == "N" else None; print(f"== {model}{' made-up results' if null else ''}, {part}: n {len(rows)}, line-ups known {known.sum()}"); base = E.scores(D["base"][rows], y[rows])[0]
    for a, b in todo:
        add = np.zeros(len(y))
        for T in years:
            for half in (False, True):
                te = np.nonzero((s == T) & (D["spring"] == half))[0]
                if len(te):
                    tr = np.nonzero((D["day"] < D["day"][te].min()) & (s >= 2018))[0]; r, w = L.looks(D, tr, "base"); A, B = E.standard(sets[a], tr, te, D["group"]); add[te] = E.learner(b, .03 if b == "ridge" else 60, A, r, w, B) if np.abs(A).max() > 0 else 0
        Q[a, b] = E.scores(L.moved(D["base"][rows], D["base_diff"][rows], D["base_total"][rows], add[rows]), y[rows])[0]; say = [("", Q[a, b] - base)] + ([(" beyond load", Q[a, b] - Q["the load metric", b])] if ("the load metric", b) in Q and a == "load and return" else [])
        if V is not None:
            j = {i: q for q, i in enumerate(V["id"].tolist())}; m = np.array([j[i] for i in D["id"][rows].tolist()]); say.append((" on v9.1", E.scores(L.moved(V["base"][m], V["base_diff"][m], V["base_total"][m], add[rows]), y[rows])[0] - E.scores(V["base"][m], y[rows])[0]))
        for lab, v in say:
            lo, hi = E.boot(v, D["day"][rows], 4000); print(f"{a + lab:32s}{b:9s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | line-ups known {v[known].mean():+.4f} (t {L.tval(v[known]):+.1f}) | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in years), flush=True)
    for b in ("ridge", "lightgbm"):
        if ("load and return", b) in Q and ("the load metric", b) in Q:
            v = Q["load and return", b] - Q["the load metric", b]; lo, hi = E.boot(v, D["day"][rows], 4000); print(f"  return added to load, {b:9s} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in years))
    if part == "dev" and not null:
        best = min((k for k in Q if k[0] != "the load metric"), key=lambda k: Q[k].mean()); (G / f"back_{model}.json").write_text(json.dumps(best)); print("lowest:", best)


if __name__ == "__main__":
    a = sys.argv[1:]; null = "null" in a; a = [x for x in a if x != "null"]
    {"squads": lambda: squads(a[1]), "build": build, "scramble": scramble, "check": check, "player": lambda: player(null), "side": lambda: side(*map(int, a[1:3])), "odds": lambda: odds(a[1], a[2], null)}[a[0]]()
