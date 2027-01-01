"""What the feature sets left out: clubs' own answers to conditions, a load metric, weather. Protocol and results: gaps.md. ML environment, from the repo root.

    gaps.py build            # -> out/ml/gaps/world.npz: every condition at every match, and each model's misses
    gaps.py scramble         # noise for every result from a day on: nothing up to that day may move
    gaps.py differ N|U|L|R   # question 2: do clubs differ? (null: with made-up results)
    gaps.py learn N|U|L|R|S dev|final [SET LEARNER]        # questions 1 (families) and 3 (odds)
"""
import json
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, "experiments/improvements/ml")
warnings.filterwarnings("ignore")
import numpy as np

import europe_learn as E
import learn as L
from leagues import targets

H = Path("experiments/improvements/out/ml"); G = H / "gaps"; MAIN = Path("C:/Users/tobia/documents/projects/elitetracker/data/raw")
A5, A28 = 5.0, 28.0                                          # half-lives in days: lately, and what one is used to
PRIOR, MEMORY = 100.0, (np.inf, 60.0)                         # a club's own slope is held to 0 as by 100 matches; how fast its past fades (matches)
TEAM = ("rest_short", "in14", "in30", "acute", "ratio", "after_europe", "long_break")
MEN = ("p_acute", "p_ratio", "p_third", "p_rusty")
TIME = ("spring", "summer", "autumn", "winter", "first5", "late", "midweek")
OTHER = ("home", "underdog", "after_loss", "after_win", "after_heavy", "opp_possession", "opp_ppda", "opp_box", "opp_long")
WEATHER = ("rain", "wet", "heavy", "temp", "cold", "heat", "wind", "gust", "snow", "humid")
NORWAY = ("grass", "evening", "km", "derby", "ref_yellow", "stakes")
NAMES = TEAM + MEN + TIME + OTHER + WEATHER + NORWAY
AT = {k: i for i, k in enumerate(NAMES)}
STYLE = ("possession", "ppda", "box_share", "long_balls")


def universe():
    a, u = dict(np.load(H / "general/all2.npz")), np.load(H / "europe/unified.npz"); S = np.load(H / "europe/stats.npz")["S"]
    import europe_signals as sig
    assert (a["id"] == u["id"]).all(); o = np.lexsort((np.arange(len(a["id"])), a["day"]))
    W = {k: a[k][o] for k in ("h", "a", "day", "season", "euro", "proper", "neutral", "id")} | {"goals": np.stack([a["hg"], a["ag"]], 1)[o].astype(float), "xg": a["xg"][o].astype(float), "gap": u["gap"][o], "var": u["var"][o], "eleven": u["eleven"][o]}
    W["nat"] = np.where(W["euro"], -1, a["nat"][W["h"]]); W["nor"] = a["nats"][a["nat"][W["h"]]] == "NOR"; W["nor"] &= ~W["euro"]
    box = S[:, sig.AT["box_touches"]]; box = box / box.sum(1, keepdims=True)
    W["style"] = np.stack([S[:, sig.AT["possession"]], S[:, sig.AT["ppda"]], box, S[:, sig.AT["long_balls"]]], 2)[o].astype(float)      # match x side x style
    at = {k: i for i, k in enumerate(W["id"].tolist())}; wx = np.full((len(o), 8), np.nan)
    for path, cols in ((Path("data/raw/norway_weather.json"), range(8)), (MAIN / "europe_weather.json", (0, 1, 3, 5))):
        got = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for i, v in got.get("matches", got).items():
            if i in at:
                wx[at[i], list(cols)] = [np.nan if x is None else x for x in v]
    W["weather"] = wx; f = np.load(H / "features.npz"); n = {k: i for i, k in enumerate(f["names"].astype(str))}; r = np.array([at[i] for i in f["id"].tolist()])
    W["norway"] = np.full((len(o), len(NORWAY)), np.nan); W["norway"][r] = f["X"][:, [n[k] for k in NORWAY]]
    for k in ("rest", "in14", "in30", "after_europe"):                       # Norway's cup matches are in here and not in the universe
        d, s = f["X"][:, n[k + "|d"]].astype(float), f["X"][:, n[k + "|s"]].astype(float); W["own_" + k] = np.full((len(o), 2), np.nan); W["own_" + k][r] = np.stack([(s + d) / 2, (s - d) / 2], 1)
    W["obos"] = np.zeros(len(o), bool); W["obos"][r] = f["obos"]
    return W


def conditions(W):
    """match x side x condition, all known at kick-off; and each side's usual style and weather."""
    n, T = len(W["day"]), W["h"].max() + 1; C = np.full((n, 2, len(NAMES)), np.nan); P = W["eleven"].max() + 1
    acute, chronic, last, before, euro = np.zeros(T), np.zeros(T), np.full(T, -999.0), np.full((T, 14), -999.0), np.full(T, -999.0)
    pa, pc, p1, p2 = np.zeros(P), np.zeros(P), np.full(P, -999.0), np.full(P, -999.0); held = np.zeros(T)
    res, year, played, size = np.full(T, np.nan), np.full(T, -1), np.zeros(T), np.full(T, 30.0)
    sty, stn = np.zeros((T, 4)), np.zeros((T, 4)); usual, un = np.zeros((T, 3)), np.zeros(T); own = np.full((n, 2, 4), np.nan); used = np.full((n, 2, 3), np.nan)
    ka, kc = 7 * np.log(2) / A5, 7 * np.log(2) / A28; day, wx = W["day"], W["weather"]; month = (np.datetime64("2014-01-01") + day).astype("datetime64[M]").astype(int) % 12 + 1; wday = (day + 2) % 7           # 1 January 2014 was a Wednesday
    for m in range(n):
        d, s = day[m], (W["h"][m], W["a"][m])
        for z, t in enumerate(s):
            c = C[m, z]; gone = d - last[t]
            if year[t] != W["season"][m] and not W["euro"][m]:
                if played[t] > 10:
                    size[t] = played[t]
                year[t], played[t] = W["season"][m], 0
            if last[t] > 0:
                x, y = acute[t] * .5 ** (gone / A5) * ka, chronic[t] * .5 ** (gone / A28) * kc
                c[AT["acute"]], c[AT["ratio"]] = x, (x + .25) / (y + .25); c[AT["rest_short"]], c[AT["long_break"]] = gone <= 3, 12 <= gone <= 40
                c[AT["in14"]], c[AT["in30"]] = (d - before[t] <= 14).sum(), (d - before[t] <= 30).sum(); c[AT["after_europe"]] = d - euro[t] <= 4
            c[AT["after_loss"]], c[AT["after_win"]], c[AT["after_heavy"]] = (res[t] < 0, res[t] > 0, res[t] <= -3) if res[t] == res[t] else (np.nan,) * 3
            e = W["eleven"][m, z]
            if e[0] >= 0 and held[t] >= 5:
                g = d - p1[e]; x, y = pa[e] * .5 ** (g / A5) * ka, pc[e] * .5 ** (g / A28) * kc
                c[AT["p_acute"]], c[AT["p_ratio"]], c[AT["p_third"]], c[AT["p_rusty"]] = x.mean(), ((x + .25) / (y + .25)).mean(), (d - p2[e] <= 7).mean(), (g > 21).mean()
            c[AT["first5"]], c[AT["late"]] = played[t] < 5, played[t] >= .8 * size[t]
            q = month[m]; c[AT["spring"]], c[AT["summer"]], c[AT["autumn"]], c[AT["winter"]] = 3 <= q <= 5, 6 <= q <= 8, 9 <= q <= 11, q in (12, 1, 2); c[AT["midweek"]] = wday[m] in (1, 2, 3)
            c[AT["home"]] = 0 if W["neutral"][m] else (.5, -.5)[z]; c[AT["underdog"]] = (-1, 1)[z] * W["gap"][m]
            own[m, z] = np.where(stn[t] > 1.5, sty[t] / np.maximum(stn[t], 1e-9), np.nan)
            used[m, z] = usual[t] / un[t] if un[t] >= 8 else np.nan
        for z, t in enumerate(s):
            C[m, z, [AT["opp_possession"], AT["opp_ppda"], AT["opp_box"], AT["opp_long"]]] = own[m, 1 - z]
        for z, t in enumerate(s):                                                                         # what the match taught
            g = d - last[t]; acute[t], chronic[t] = acute[t] * .5 ** (g / A5) + 1, chronic[t] * .5 ** (g / A28) + 1; last[t] = d; before[t] = np.append(before[t][1:], d)
            if W["euro"][m]:
                euro[t] = d
            else:
                played[t] += 1
            res[t] = (W["goals"][m, 0] - W["goals"][m, 1]) * (1, -1)[z]; e = W["eleven"][m, z]
            if e[0] >= 0:
                g = d - p1[e]; pa[e], pc[e] = pa[e] * .5 ** (g / A5) + 1, pc[e] * .5 ** (g / A28) + 1; p2[e], p1[e] = p1[e], d; held[t] += 1
            v = W["style"][m, z]; k = ~np.isnan(v); f = .5 ** .1; sty[t][k] = sty[t][k] * f + v[k]; stn[t][k] = stn[t][k] * f + 1
        if wx[m, 0] == wx[m, 0]:                                                                          # the weather at its own ground is what a club is used to
            t = s[0]; usual[t] = usual[t] * .97 + (wx[m, 0], np.log1p(wx[m, 1]), wx[m, 3]); un[t] = un[t] * .97 + 1
    own_ = {k: W["own_" + k] for k in ("rest", "in14", "in30", "after_europe")}; k = ~np.isnan(own_["in14"][:, 0])
    C[k, :, AT["in14"]], C[k, :, AT["in30"]], C[k, :, AT["after_europe"]] = own_["in14"][k], own_["in30"][k], own_["after_europe"][k]; C[k, :, AT["rest_short"]] = np.where(np.isnan(own_["rest"][k]), np.nan, own_["rest"][k] <= 3)
    mm = wx[:, 1] + .5 * np.nan_to_num(wx[:, 2]); ok = lambda v, x: np.where(np.isnan(x), np.nan, v)
    for name, v in dict(rain=np.log1p(mm), wet=ok(mm >= 1, mm), heavy=ok(mm >= 4, mm), temp=wx[:, 0], cold=ok(wx[:, 0] < 5, wx[:, 0]), heat=ok(wx[:, 0] > 20, wx[:, 0]), wind=wx[:, 3], gust=wx[:, 4], snow=ok((wx[:, 5] > .01) | (np.nan_to_num(wx[:, 6]) > 0), wx[:, 5]), humid=wx[:, 7]).items():
        C[:, :, AT[name]] = v[:, None]
    for i, name in enumerate(NORWAY):
        C[:, :, AT[name]] = W["norway"][:, i][:, None]
    return C, own, used


# ---------------------------------------------------------------- the four models' misses
def models(W):
    """model -> its odds, expected goal difference and total for the rows of the universe it prices, always from the seasons before."""
    n, goals, season, day = len(W["day"]), W["goals"], W["season"], W["day"]; y = E.outcome(goals); out = {}; at = {k: i for i, k in enumerate(W["id"].tolist())}
    begins = {c: np.median([day[(W["nat"] == c) & (season == T)].min() % 365.25 for T in np.unique(season[W["nat"] == c])]) for c in np.unique(W["nat"])}; W["spring"] = np.array([c != -1 and begins[c] < 150 for c in W["nat"]])

    def put(name, rows, p, d, t):
        out[name] = {"base": np.full((n, 3), np.nan), "base_diff": np.full(n, np.nan), "base_total": np.full(n, np.nan), "base_slope": np.full(n, np.nan)}; M = out[name]
        M["base"][rows], M["base_diff"][rows], M["base_total"][rows], M["base_slope"][rows] = p, d, t, E.slope(d, t)
    N = L.load(); r = np.array([at[i] for i in N["id"].tolist()]); ship = np.load(H / "shipped_base.npz")
    for name, src, arm in (("N", N, "full"), ("V", ship, "shipped")):
        k = ~np.isnan(src[arm + "_diff"]); put(name, r[k], src[arm][k], src[arm + "_diff"][k], src[arm + "_total"][k])
    dev, fin = np.load(E.OLD / "eu_dev.npz"), np.load(E.OLD / "eu_final.npz"); r = np.array([at[i] for i in dev["id"].tolist()]); p = np.where(np.isnan(dev["p"]), fin["p"], dev["p"]); k = ~np.isnan(p[:, 0]); t = np.full(k.sum(), 2.85); put("U", r[k], p[k], E.implied(p[k], t), t)
    z = {k: v for k, v in np.load(H / "leagues.npz").items()}; dy, ty, w = targets(z); X = z["X"].astype(float); r = np.array([at[i] for i in z["id"].tolist()]); d, t = np.full(n, np.nan), np.full(n, np.nan)
    for T in range(2018, 2027):
        for half in (False, True):
            q = np.nonzero((season[r] == T) & (W["spring"][r] == half) & ~W["nor"][r])[0]
            if not len(q):
                continue
            first = z["day"][q].min(); tr = np.nonzero((z["day"] < first) & (z["season"] >= 2015))[0]; ww = w[tr] * .5 ** ((first - z["day"][tr]) / 365 / 6); m, sd = np.nanmean(X[tr], 0), np.nanstd(X[tr], 0) + 1e-9
            A, B = (np.column_stack([np.clip(np.nan_to_num((M - m) / sd), -5, 5), np.full(len(M), 30.0)]) for M in (X[tr], X[q])); K = np.linalg.inv((A * ww[:, None]).T @ A + np.eye(A.shape[1]) * 300)
            d[r[q]], t[r[q]] = B @ (K @ ((A * ww[:, None]).T @ dy[tr])), B @ (K @ ((A * ww[:, None]).T @ ty[tr]))
    k = np.nonzero(~np.isnan(d))[0]; put("L", k, L.grid(((t[k] + 1.05 * d[k]) / 2).clip(.08), ((t[k] - 1.05 * d[k]) / 2).clip(.08)), 1.05 * d[k], t[k])
    g = W["gap"]; form = np.column_stack([np.sinh(g / 2), np.sinh(g / 2) * W["euro"], W["euro"] * 1.0, np.ones(n)]); gd, tot = goals[:, 0] - goals[:, 1], goals.sum(1); d, t = np.full(n, np.nan), np.full(n, np.nan)
    level = {}; est = np.full(n, np.nan)
    for i in range(n):                                                                                    # how many goals the competition has had
        c = W["nat"][i]; est[i] = level.get(c, 2.7); level[c] = est[i] + .004 * (tot[i] - est[i])
    for T in range(2018, 2027):
        for half in (False, True):
            q = np.nonzero((season == T) & (W["spring"] == half) & ~np.isnan(g))[0]
            if len(q):
                tr = np.nonzero((day < day[q].min()) & (season >= 2015) & ~np.isnan(g))[0]; b = np.linalg.lstsq(form[tr], gd[tr], rcond=None)[0]; up = np.polyfit(np.abs(g[tr]), tot[tr] - est[tr], 1); d[q], t[q] = form[q] @ b, est[q] + np.polyval(up, np.abs(g[q]))
    k = np.nonzero(~np.isnan(d))[0]; put("R", k, L.grid(((t[k] + d[k]) / 2).clip(.08), ((t[k] - d[k]) / 2).clip(.08)), d[k], t[k])
    return out, y


def build(save=True):
    t0 = time.time(); W = universe(); C, own, used = conditions(W); M, y = models(W)
    if save:
        G.mkdir(exist_ok=True); flat = {f"{m}_{k}": v for m, d in M.items() for k, v in d.items()}
        np.savez(G / "world.npz", C=C.astype(np.float32), own=own, used=used, y=y, **{k: W[k] for k in ("h", "a", "day", "season", "euro", "proper", "neutral", "id", "goals", "xg", "nat", "nor", "obos", "spring", "weather")}, **flat)
    print(f"{time.time() - t0:.0f} s; matches {len(y)}; " + "; ".join(f"{m}: {(~np.isnan(d['base_diff'])).sum()} log loss {np.nanmean(L.ll(np.nan_to_num(d['base'], nan=1 / 3), y)[~np.isnan(d['base_diff']) & (W['season'] >= 2020)]):.4f}" for m, d in M.items()))
    print("known, share of matches:", {k: round(float((~np.isnan(C[:, 0, AT[k]])).mean()), 2) for k in NAMES}); print("weather held:", int((~np.isnan(W['weather'][W['nor'], 0])).sum()), "Norwegian,", int((~np.isnan(W['weather'][W['euro'], 0])).sum()), "UEFA")
    return W, C, own, used, M, y


def righted(D):
    """Each league's own level and slope put right by the seasons before."""
    D = D | {k: D[k].copy() for k in ("base", "base_diff", "base_slope")}; old = {k: D[k].copy() for k in ("base", "base_diff", "base_total", "base_slope")}; src = D | old; g = np.unique(D["group"], return_inverse=True)[1]; n = g.max() + 1
    for T in range(2019, 2027):
        for half in (False, True):
            te = np.nonzero((D["season"] == T) & (D["spring"] == half))[0]
            if not len(te):
                continue
            tr = np.nonzero(D["day"] < D["day"][te].min())[0]; r, w = L.looks(src, tr, "base"); add = np.zeros(len(te))
            for j in np.unique(g[te]):
                a, b = g[tr] == j, g[te] == j; X = np.column_stack([np.ones(a.sum()), old["base_diff"][tr][a]]); k = np.linalg.solve((X * w[a][:, None]).T @ X + np.eye(2) * 300 * w.mean(), (X * w[a][:, None]).T @ r[a]); add[b] = k[0] + k[1] * old["base_diff"][te][b]
            D["base"][te] = L.moved(old["base"][te], old["base_diff"][te], old["base_total"][te], add); D["base_diff"][te] = old["base_diff"][te] + add; D["base_slope"][te] = E.slope(D["base_diff"][te], D["base_total"][te])
    return D


def world(model, made_up=False):
    if model == "S":
        return righted(world("R", made_up))
    z = {k: v for k, v in np.load(G / "world.npz").items()}; k = ~np.isnan(z[model + "_base_diff"]) & (z["season"] <= 2026)
    D = {n: z[n][k] for n in ("h", "a", "day", "season", "euro", "proper", "id", "goals", "xg", "nat", "obos", "spring", "own", "used", "y", "weather")} | {n: z[f"{model}_{n}"][k] for n in ("base", "base_diff", "base_total", "base_slope")} | {"C": z["C"][k].astype(float)}
    D["group"] = D["obos"] * 1 if model in "NV" else np.where(D["euro"], -1, D["nat"])
    if made_up:
        rng = np.random.default_rng(5); D["goals"] = np.stack([rng.poisson(((D["base_total"] + s * D["base_diff"]) / 2).clip(.08)) for s in (1, -1)], 1).astype(float); D["y"] = E.outcome(D["goals"]); D["xg"] = np.where(np.isnan(D["xg"]), np.nan, D["goals"] + rng.normal(0, .8, D["goals"].shape))
    return D


# ---------------------------------------------------------------- question 2
def differ(model, made_up=False, league=False):
    from scipy import sparse
    D = world(model, made_up); n = len(D["y"]); rows = np.arange(n); r, w = L.looks(D, rows, "base"); u, inv = np.unique(np.concatenate([D["h"], D["a"]]), return_inverse=True); rng = np.random.default_rng(1)
    strata = np.unique(D["season"] * 1000 + D["group"], return_inverse=True)[1]; order = [np.nonzero(strata == g)[0] for g in range(strata.max() + 1)]; shuffles = 1000 if model in "LRS" else 2000; root = np.sqrt(w); R0 = np.empty((n, shuffles), np.float32); N0 = np.column_stack([np.ones(n), D["base_diff"]]) * root[:, None]; e0 = r * root - N0 @ np.linalg.lstsq(N0, r * root, rcond=None)[0]
    for i in order:
        R0[i] = rng.permuted(np.repeat(e0[i][:, None], shuffles, 1), axis=0)
    res = []; print(f"== {model}{' made-up results' if made_up else ''}: {n} matches, {len(u)} clubs, {D['season'].min()}-{D['season'].max()}")
    season = np.concatenate([D["season"], D["season"]]); out = []
    for name in NAMES:
        c = np.concatenate([D["C"][:, 0, AT[name]], D["C"][:, 1, AT[name]]]); known = (~np.isnan(c)).reshape(2, n).all(0)
        if known.sum() < 1500 or np.nanstd(c) < 1e-6:
            continue
        c = (c - np.nanmean(c)) / np.nanstd(c); ch, ca = c[:n], c[n:]; B = np.column_stack([np.ones(n), D["base_diff"], np.nan_to_num(ch - ca), np.nan_to_num(ch + ca), np.nan_to_num(ch + ca) * D["base_diff"]]); k = np.nonzero(known)[0]
        if league:
            j = np.unique(D["group"], return_inverse=True)[1]; J = np.eye(j.max() + 1)[j]; B = np.column_stack([B] + [J * v[:, None] for v in (np.ones(n), D["base_diff"], np.nan_to_num(ch - ca), np.nan_to_num(ch + ca))])
        W2 = root[k, None]
        U_, S_, _ = np.linalg.svd(B[k] * W2, full_matrices=False); Q = U_[:, S_ > 1e-6 * S_[0]]; clean = lambda v: v - Q @ (Q.T @ v); e = clean((r * root)[k])
        Q = Q.astype(np.float32); R = R0[k] if len(k) < n else R0; R = R - Q @ (Q.T @ R)
        line = [name]
        for level in ("club", "season"):
            key = inv if level == "club" else np.unique(inv * 100 + season - 2000, return_inverse=True)[1]; kh, ka = key[:n][k], key[n:][k]; idx, wt = np.concatenate([kh, ka]), np.concatenate([w[k], w[k]]); v = np.concatenate([ch[k], ca[k]]); size = np.bincount(idx, minlength=key.max() + 1)
            v = v - (np.bincount(idx, wt * v, len(size)) / np.maximum(np.bincount(idx, wt, len(size)), 1e-12))[idx]; info = np.bincount(idx, wt * v * v, len(size)); use = (size >= (20 if level == "club" else 10)) & (info > 1e-6 * wt.mean())
            S = sparse.csr_matrix((np.concatenate([v[:len(k)] * root[k], -v[len(k):] * root[k]]), (idx, np.tile(np.arange(len(k)), 2))), shape=(len(size), len(k)))[use]; f = info[use]
            stat = lambda E_: ((S @ E_) ** 2 / f[:, None]).sum(0); t0, tn = stat(e[:, None])[0], stat(R); tau = lambda E_, base=0: (((S @ E_) ** 2).sum(0)) / (f ** 2).sum(); a0, an = tau(e[:, None])[0], tau(R); t2, up = a0 - an.mean(), a0 - an.mean() + 1.645 * an.std()
            line += [use.sum(), (1 + (tn >= t0).sum()) / (shuffles + 1), np.sign(t2) * abs(t2) ** .5, max(up, 0) ** .5]
            if level == "club":
                z = (S @ e) / np.sqrt(f); best = np.nonzero(use)[0][np.argsort(-abs(z))[:2]]; line += [[(int(u[b]), round(float(((S @ e) / (f + 0))[list(np.nonzero(use)[0]).index(b)]), 2), int(size[b])) for b in best]]
        out.append(line)
    out.sort(key=lambda x: x[2]); h = 0
    print(f"{'condition':15s} clubs      p   Holm  spread  95 % below | by season: n      p  spread  95 % below | furthest out (club, goals per sd, matches)")
    for i, (name, nc, p, t, up, best, ns, ps, ts, us) in enumerate(out):
        h = max(h, min(1, p * (len(out) - i))); print(f"{name:15s} {nc:5d} {p:.4f}  {h:.3f}  {t:+.3f}      {up:.3f} | {ns:5d} {ps:.4f}  {ts:+.3f}      {us:.3f} | {best}")


# ---------------------------------------------------------------- features
def miss(D, tr, rows):
    """`learn.looks` with everything it needs to know (the width of xG, the weights) from `tr` and applied to `rows`."""
    d, gd, xd = D["base_diff"], D["goals"][:, 0] - D["goals"][:, 1], D["xg"][:, 0] - D["xg"][:, 1]; k = tr[~np.isnan(xd[tr])]
    if len(k) > 200:
        c = d[k] - d[k].mean(); width = (np.clip((c @ xd[k]) / (c @ gd[k]), .6, 1.2) * len(k) + 600) / (len(k) + 600); xd = (xd - xd[k].mean()) / width + gd[k].mean()
    q, y = D["base"], D["y"]; P = np.column_stack([((y == 0) * 1.0 - (y == 2) - (q[:, 0] - q[:, 2])) / D["base_slope"], gd - d, xd - d]); out = np.zeros(len(rows))
    for n, on in ((2, np.isnan(P[rows, 2])), (3, ~np.isnan(P[rows, 2]))):
        good = P[tr][~np.isnan(P[tr][:, :n]).any(1)][:, :n]
        if len(good) < 200:
            n, good = 2, P[tr][:, :2]
        c = np.linalg.solve(np.cov(good.T), np.ones(n)); out[on] = P[rows][on][:, :n] @ c / c.sum()
    return out


CENTRE = dict(rain=.5, wind=12.0, temp=10.0, heat=.1, snow=.05, grass=.5, ratio=1.0, in14=2.2, p_acute=.8, p_ratio=1.0, possession=50.0, ppda=12.0)       # fixed, so that no later match has a say


def answers(D):
    """Each club's own slope for each condition from its earlier matches, times today's: side against side. Everything is learnt from matches before."""
    n, K, T = len(D["y"]), len(NAMES), max(D["h"].max(), D["a"].max()) + 1; season = D["season"]; Z = np.zeros((n, 2, K)); r = np.zeros(n); g = np.zeros(n)
    for s in np.unique(season):
        q, tr = np.nonzero(season == s)[0], np.nonzero(season < s)[0]
        for spring in (False, True):
            i = q[D["spring"][q] == spring]
            if not len(i):
                continue
            tr = np.nonzero(D["day"] < D["day"][i].min())[0]
            if len(tr) < 400:
                continue
            v = D["C"][tr]; m, sd = np.nanmean(v, (0, 1)), np.nanstd(v, (0, 1)); Z[i] = np.nan_to_num(np.clip((D["C"][i] - m) / np.where(sd > 1e-6, sd, np.inf), -4, 4)); a, w = L.looks(D, tr, "base")
            full = miss(D, tr, i); B = lambda k, zz: np.column_stack([np.ones(len(k)), D["base_diff"][k], zz[:, 0] - zz[:, 1], zz[:, 0] + zz[:, 1]]); zt = np.nan_to_num(np.clip((v - m) / np.where(sd > 1e-6, sd, np.inf), -4, 4)); X = B(tr, zt); X = X.reshape(len(tr), -1); Y = B(i, Z[i]).reshape(len(i), -1)
            b = np.linalg.solve((X * w[:, None]).T @ X + np.eye(X.shape[1]) * 200 * w.mean(), (X * w[:, None]).T @ a); r[i], g[i] = full - Y @ b, 1.0
    num, den, mean, cnt = (np.zeros((len(MEMORY), T, K)) for _ in range(4)); F = np.zeros((n, len(MEMORY) * K)); fade = np.array([1.0 if h == np.inf else .5 ** (1 / h) for h in MEMORY])[:, None]
    for i in range(n):
        if not g[i]:
            continue
        x, y = D["h"][i], D["a"][i]; got = []
        for t, s, z in ((x, 1, Z[i, 0]), (y, -1, Z[i, 1])):
            c = z - mean[:, t] / (cnt[:, t] + 5); got.append((t, s, z, c)); F[i] += (s * num[:, t] / (den[:, t] + PRIOR) * c * (np.abs(z) > 0)).ravel()
        for t, s, z, c in got:
            on = np.abs(z) > 0; num[:, t] = num[:, t] * fade + c * s * r[i] * on; den[:, t] = den[:, t] * fade + c * c * on; mean[:, t] = mean[:, t] * fade + z; cnt[:, t] = cnt[:, t] * fade + on
    return F


def features(D):
    C, d, own, used = D["C"], D["base_diff"], D["own"], D["used"]; side = lambda k: C[:, 0, AT[k]] - C[:, 1, AT[k]]; both = lambda k: C[:, 0, AT[k]]; X, names, fam = [], [], []

    def add(f, name, v):
        X.append(v); names.append(name); fam.append(f)
    for k in TEAM:
        add("load of the club", k, side(k))
    for k in MEN:
        add("load of the eleven", k, side(k))
    for k in ("ratio", "p_ratio"):
        add("load of the club" if k == "ratio" else "load of the eleven", k + " over 1.5", (C[:, 0, AT[k]] > 1.5) * 1.0 - (C[:, 1, AT[k]] > 1.5)); add("load of the club" if k == "ratio" else "load of the eleven", k + " both x favourite", (C[:, 0, AT[k]] + C[:, 1, AT[k]]) * d)
    usedto = (C[:, :, AT["p_acute"]] + .25) / C[:, :, AT["p_ratio"]] - .25                                 # starts a week over the last month or so, the eleven's mean
    for k, v in (("used to", usedto[:, 0] - usedto[:, 1]), ("lately", side("p_acute")), ("no start in three weeks", side("p_rusty")), ("after Europe", side("after_europe"))):
        add("the load metric", k, v)
    for k in WEATHER:
        add("weather", k, both(k)); add("weather", k + " x favourite", both(k) * d)
    now = np.stack([both("temp"), np.log1p(D["weather"][:, 1]), both("wind")], 1)
    for i, k in enumerate(("temp", "rain", "wind")):
        add("weather", k + ", further from what one is used to", np.abs(now[:, i] - used[:, 0, i]) - np.abs(now[:, i] - used[:, 1, i])); add("weather", k + ", more than the visitor is used to", now[:, i] - used[:, 1, i])
    st = {k: own[:, 0, i] - own[:, 1, i] for i, k in enumerate(STYLE)}; mid = lambda k, v: v - CENTRE[k]
    for a, b in (("rain", "possession"), ("wind", "possession"), ("wind", "long_balls"), ("rain", "long_balls"), ("heat", "ppda"), ("temp", "ppda"), ("snow", "possession"), ("grass", "possession"), ("grass", "long_balls")):
        add("a condition that meets a style", f"{a} x {b}", mid(a, both(a)) * st[b])
    for a in ("ratio", "in14", "p_acute", "p_ratio"):
        press = [mid(a, C[:, z, AT[a]]) * mid("ppda", own[:, z, 1]) for z in (0, 1)]; add("a condition that meets a style", f"{a} x own pressing", press[0] - press[1]); opp = [mid(a, C[:, z, AT[a]]) * mid("possession", own[:, 1 - z, 0]) for z in (0, 1)]; add("a condition that meets a style", f"{a} x the other side's possession", opp[0] - opp[1])
    F = answers(D)
    for i, k in enumerate(MEMORY):
        for j, c in enumerate(NAMES):
            add("a club's own answer", f"{c} ({'all its past' if k == np.inf else 'lately'})", F[:, i * len(NAMES) + j])
    return np.column_stack(X), np.array(names), np.array(fam)


SETS = {"load": ("load of the club", "load of the eleven"), "weather": ("weather",), "clubs' answers": ("a club's own answer",), "everything new": None, "the club's load": ("load of the club",), "the eleven's load": ("load of the eleven",), "the load metric": ("the load metric",)}


def families(D, X, names, fam, shuffles=2000):
    k = np.nonzero((D["season"] >= 2020) & (D["season"] <= 2024))[0]; r, _ = L.looks(D | {"xg": np.full_like(D["xg"], np.nan)}, k, "base"); d = D["base_diff"][k]; N = np.column_stack([np.ones(len(k)), d, d ** 3]); M, _ = E.standard(X, k, k[:1], D["group"]); use = M.std(0) > 1e-6; M = M[:, use]
    q, _ = np.linalg.qr(N); M = M - q @ (q.T @ M); r = r - q @ (q.T @ r); M = (M / np.sqrt((M ** 2).sum(0))).astype(np.float32); g = D["season"][k] * 1000 + D["group"][k]; rng = np.random.default_rng(1); t0 = M.T @ r / r.std(); T = []; order = [np.nonzero(g == x)[0] for x in np.unique(g)]
    for _ in range(shuffles // 250):
        R = np.empty((len(k), 250), np.float32)
        for i in order:
            R[i] = rng.permuted(np.repeat(r[i][:, None], 250, 1), axis=0)
        T.append(M.T @ R / r.std())
    T = np.concatenate(T, 1); f, nm = fam[use], names[use]; out = []
    for x in np.unique(f):
        i = f == x; z = (T[i] ** 2).mean(0); o = (t0[i] ** 2).mean(); b = np.nonzero(i)[0][np.argsort(-abs(t0[i]))[:3]]; out.append(((1 + (z >= o).sum()) / (len(z) + 1), x, i.sum(), o, ", ".join(f"{nm[j]} ({t0[j]:+.1f})" for j in b)))
    h = 0.0; print(f"families, seasons 2020-2024, results only, n {len(k)}; largest t {abs(t0).max():.1f}, 95 % of shuffles below {np.quantile(abs(T).max(0), .95):.1f}")
    for i, (p, x, c, o, b) in enumerate(sorted(out)):
        h = max(h, min(1, p * (len(out) - i))); print(f"  {x:32s}{c:4d}  t² {o:5.2f}  p {p:.4f}  Holm {h:.3f}  {b}")


def learn(model, part, pick=None, made_up=False, only=None):
    D = world(model, made_up); X, names, fam = features(D); y, s = D["y"], D["season"]; years = range(2020, 2025) if part == "dev" else range(2025, 2027); print(f"== {model}{' made-up results' if made_up else ''}, {part}: {X.shape[1]} features")
    if part == "dev" and not only:
        families(D, X, names, fam)
    todo = [(a, b) for a in ([only] if only else list(SETS)[:4 if model != "S" else 6] + ["the load metric"] * (model == "N")) for b in ("ridge", "lightgbm")] if part == "dev" else [pick]; k = np.isin(s, years); arms = [model] + (["V"] if model == "N" else []); V = world("V") if model == "N" else None
    for a, b in todo:
        c = np.nonzero(np.isin(fam, SETS[a]))[0] if SETS[a] else np.nonzero(fam != "the load metric")[0]; add = np.zeros(len(y))
        for T in years:
            for half in (False, True):
                te = np.nonzero((s == T) & (D["spring"] == half))[0]
                if len(te):
                    tr = np.nonzero((D["day"] < D["day"][te].min()) & (s >= 2018))[0]; r, w = L.looks(D, tr, "base"); A, B = E.standard(X[:, c], tr, te, D["group"]); add[te] = E.learner(b, .03 if b == "ridge" else 60, A, r, w, B)
        for arm in arms:
            Q = D if arm == model else V; j = {i: q for q, i in enumerate(Q["id"].tolist())}; rows = np.nonzero(k)[0]; m = np.array([j[i] for i in D["id"][rows].tolist()]); new, old = E.scores(L.moved(Q["base"][m], Q["base_diff"][m], Q["base_total"][m], add[rows]), y[rows]), E.scores(Q["base"][m], y[rows]); v = new[0] - old[0]; lo, hi = E.boot(v, D["day"][rows], 4000)
            parts = {"N": (("Eliteserien", ~D["obos"][rows]), ("OBOS-ligaen", D["obos"][rows])), "U": (("proper", D["proper"][rows]), ("qualifying", ~D["proper"][rows])), "R": (("leagues", ~D["euro"][rows]), ("UEFA", D["euro"][rows])), "S": (("leagues", ~D["euro"][rows]), ("UEFA", D["euro"][rows])), "L": ()}[model]
            print(f"{'on ' + {'N': 'the leak-free model', 'V': 'v9.1', 'U': 'round five', 'L': 'the league ridge', 'R': 'the unified rating', 'S': 'unified, righted'}[arm]:24s}{a:16s}{b:9s} n {len(rows)} {v.mean():+.5f} [{lo:+.5f}, {hi:+.5f}] t {L.tval(v):+.1f} | " + ", ".join(f"{lab} {v[g].mean():+.4f} (t {L.tval(v[g]):+.1f})" for lab, g in parts) + " | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in years), flush=True)


def scramble():
    W = universe(); rng = np.random.default_rng(3); base = {}; t0 = time.time()
    for day in (None, 3300, 3950, 4300):
        for leak in ((False, True) if day == 3950 else (False,)):
            w = {k: v.copy() if hasattr(v, "copy") else v for k, v in W.items()}
            if day:
                late = w["day"] >= day - (4 if leak else 0); w["goals"][late] = rng.integers(0, 6, w["goals"][late].shape); w["xg"][late] = np.where(np.isnan(w["xg"][late]), np.nan, rng.uniform(0, 4, w["xg"][late].shape)); w["style"][late] = np.where(np.isnan(w["style"][late]), np.nan, rng.uniform(0, 80, w["style"][late].shape)); after = w["day"] > day; w["gap"][after] = rng.normal(0, 1, after.sum()); w["eleven"][after] = np.where(w["eleven"][after] >= 0, rng.permutation(w["eleven"][after].ravel()).reshape(w["eleven"][after].shape), -1)
            C, own, used = conditions(w); Z = {k: w[k] for k in ("h", "a", "day", "season", "euro", "proper", "id", "goals", "xg", "nat", "obos", "weather")}; k = ~np.isnan(REF["N_base_diff"]); D = {a: b[k] for a, b in Z.items()} | {a: REF["N_" + a][k].copy() for a in ("base", "base_diff", "base_total", "base_slope")} | {"C": C[k], "own": own[k], "used": used[k], "spring": REF["spring"][k]}
            D["y"] = E.outcome(D["goals"]); X, names, _ = features(D)
            if day is None:
                base = (C, X, D["day"]); continue
            up = w["day"] <= day; diff = lambda a, b: ~((a == b) | (np.isnan(a) & np.isnan(b))); a, b = diff(C, base[0]), diff(X, base[1]); up2 = base[2] <= day
            print(f"day {day}{' LEAK PLANTED' if leak else ''}: conditions {a[up].sum()} of {a[up].size} changed up to it, {a[~up].mean():.0%} after; features {b[up2].sum()} of {b[up2].size}, {b[~up2].mean():.0%} after", flush=True)
    print(f"{time.time() - t0:.0f} s")


if __name__ == "__main__":
    a = sys.argv[1:]; null, own = "null" in a, "league" in a; a = [x for x in a if x not in ("null", "league")]
    if a[0] == "build":
        build()
    elif a[0] == "scramble":
        REF = {k: v for k, v in np.load(G / "world.npz").items()}; scramble()
    elif a[0] == "differ":
        differ(a[1], null, own)
    else:
        learn(a[1], a[2], (a[3], a[4]) if len(a) > 4 else None, null, a[3] if len(a) == 4 else None)
