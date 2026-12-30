"""One model of every club at once, for the European odds (research only). After `europe_odds2.py`'s sources.

The page's odds add up parts worked out one at a time: an Elo at home, the league's coefficient, then a fixed step after each European
match. Here every part carries how well it is known (two Kalman filters): `home` follows each league's clubs, `run` what they are in
Europe beyond that and each league's level, and a result moves each by how little was known of it. Matches that went to extra time are in:
level over two legs, the 90 minutes of the second are known from the first.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_odds2 as q  # noqa: E402

# Settled on the matches Norsk Tipping priced to June 2025, by the distance to its chances. One rule came from looking later than that: that a
# club can be from a lower division (`below`) was seen on Torreense in autumn 2026; its two numbers were settled with the rest.
HOME = dict(                                         # each league by itself
    q=9.53139e-05, keep=0.98, new_season=0.0217176,           # drift a week (variance, log goals); a season's pull to the mean, and what it adds
    s_start=0.8976, s_new=0.52156, low=-0.55,          # the first season's clubs; a promoted one, and how far below the mean
    top=0.66, s_top=0.257353,                         # one of the first season's clubs that was in Europe the two years before
    r=1.20308, h=0.544, cap=2.5, xg=0.56, r_xg=0.7,   # how noisy a result is beside two Poissons; the home edge; the same with xG in it
)
EURO = dict(
    beta=0.8, beta_var=0.8,                          # how much of a distance at home is left in Europe; how much of its doubt is counted
    s_top=0.35, top=0.6, lev_out=-0.22,              # a club of a league without matches here: among its best; that league's level at first
    below=0.02, s_below=0.7,                         # a club of a lower division: 40 matches of its country's top one have been played without it
    s_eur=0.147059, q_eur=0.000519031, keep_eur=0.778,   # a club in Europe beyond its league
    s_lev=0.338983, q_lev=0.000179228, lev_coef=0.2975, lev_pull=0,
    r=1.564, xg=0.656, r_xg=1.02, h=0.33, q_h=8.76539e-07,
)


def extra_time(foto):
    """Second legs and single matches that went past 90 minutes, as they stood then."""
    out, skipped = [], 0
    for key, rows in foto["pages"].items():
        lid, season = key.split(":")
        if lid not in e.UEFA:
            continue
        for r in rows:
            if r[7] not in ("AET", "Pen") or not r[6] or r[9]:
                continue
            first = [x for x in rows if str(x[2]) == str(r[3]) and str(x[3]) == str(r[2]) and x[6] and x[7] == "FT" and x[1] < r[1]
                     and (dt.datetime.fromisoformat(r[1][:10]) - dt.datetime.fromisoformat(x[1][:10])).days < 35]
            margin = 0
            if first:
                hg, ag = (int(v) for v in first[-1][6].split(" - "))
                margin = hg - ag
            total = sum(int(v) for v in r[6].split(" - "))
            low = max(0, (total - abs(margin)) // 2) if r[7] == "Pen" else max(0, (total - 1 - abs(margin)) // 2)
            out.append(dict(id=str(r[0]), utc=r[1], h=str(r[2]), a=str(r[3]), hn=r[4], an=r[5], hg=low + max(margin, 0), ag=low + max(-margin, 0),
                            comp=e.UEFA[lid], season=int(season[:4]), country=None, neutral=str(r[8]).lower() == "final", xg=None, et=True))
    return out


def load():
    matches, coef, skipped = q.load()
    foto = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))
    have = {m["id"] for m in matches}
    matches += [m for m in extra_time(foto) if m["id"] not in have]
    matches.sort(key=lambda m: (m["utc"], m["id"]))
    country = {c: {"KVX": "KOS"}.get(v[1], v[1]) for c, v in foto["clubs"].items() if v[1]}
    for m in matches:
        if m["country"]:
            country[m["h"]] = country[m["a"]] = m["country"]
    legs = {}
    for m in matches:                                 # the first leg's margin, seen from the second leg's home side
        if m["comp"]:
            back = legs.get((m["a"], m["h"], m["season"], m["comp"]))
            m["first"] = None
            if back and 0 < (dt.datetime.fromisoformat(m["utc"][:10]) - dt.datetime.fromisoformat(back["utc"][:10])).days < 35:
                m["first"] = back["ag"] - back["hg"]
            legs[(m["h"], m["a"], m["season"], m["comp"])] = m
    return matches, coef, country


def home(matches, change=None, xg=None, told=None):
    """Each league's clubs by its own matches: club -> (days, mean, variance after that day's matches). `xg`: match id -> (home, away).
    `told`: a list that gets (match, gap with the home edge, its variance) as they stood before each match."""
    o = {**HOME, **(change or {})}
    by, out, seen_abroad = defaultdict(list), defaultdict(lambda: ([], [], [])), defaultdict(list)
    for m in matches:
        if m["comp"] is None:
            by[m["country"]].append(m)
        else:
            for c in (m["h"], m["a"]):
                seen_abroad[c].append(m["utc"][:10])
    for k, rows in by.items():
        at, x, P = {}, np.zeros(0), np.zeros((0, 0))
        season, first, base, edge, clock, i = None, rows[0]["season"], 1.33, o["h"], dt.date.fromisoformat(rows[0]["utc"][:10]), 0
        while i < len(rows):
            day, j = rows[i]["utc"][:10], i
            while j < len(rows) and rows[j]["utc"][:10] == day and rows[j]["season"] == rows[i]["season"]:
                j += 1
            batch, i = rows[i:j], j
            if batch[0]["season"] != season:
                if season is not None:
                    x, P = x * o["keep"], P * o["keep"] ** 2 + o["new_season"] * np.eye(len(x))
                season = batch[0]["season"]
            when = dt.date.fromisoformat(day)
            for c in {c for m in batch for c in (m["h"], m["a"])} - at.keys():
                at[c] = len(x)
                abroad = any(f"{int(day[:4]) - 2}{day[4:]}" < d < day for d in seen_abroad.get(c, ()))
                mean, sd = (-o["low"], o["s_new"]) if season != first else (o["top"], o["s_top"]) if abroad else (0.0, o["s_start"])
                x = np.append(x, mean)
                P = np.pad(P, (0, 1))
                P[-1, -1] = sd ** 2
            P[np.diag_indices(len(x))] += o["q"] * max(0, (when - clock).days) / 7
            clock = when
            H, z, noise = np.zeros((len(batch), len(x))), np.zeros(len(batch)), np.zeros(len(batch))
            for r, m in enumerate(batch):
                h, a = at[m["h"]], at[m["a"]]
                H[r, h], H[r, a] = 1, -1
                g = x[h] - x[a] + edge
                c = base * math.cosh(g / 2)
                margin, w = m["hg"] - m["ag"], o["r"]
                if xg and (seen := xg.get(m["id"])):
                    margin, w = (1 - o["xg"]) * margin + o["xg"] * (seen[0] - seen[1]), w * o["r_xg"]
                z[r] = max(-o["cap"], min(o["cap"], (margin - 2 * base * math.sinh(g / 2)) / c))
                noise[r] = w * 2 / c
            PH = P @ H.T
            S = H @ PH
            if told is not None:
                told += [(m, x[at[m["h"]]] - x[at[m["a"]]] + edge, S[r, r]) for r, m in enumerate(batch)]
            K = np.linalg.solve(S + np.diag(noise), PH.T).T
            x, P = x + K @ z, P - K @ PH.T
            for m in batch:
                edge += 0.002 * ((m["hg"] - m["ag"]) / base - edge)
                base += 0.002 * ((m["hg"] + m["ag"]) / 2 - base)
                for c in (m["h"], m["a"]):
                    days, mean, var = out[c]
                    days.append(day)
                    mean.append(x[at[c]])
                    var.append(P[at[c], at[c]])
    return dict(out)


def run(matches, coef, country, known, change=None, extra=None, prices=None):
    """Every European match with the gap's mean and variance before it, on `home`'s clubs. `extra`: match id -> a part of the gap known
    from elsewhere. `prices`: match id -> (gap, variance) somebody else saw in it, read after the match has been priced; only for
    measuring what a bookmaker's earlier odds would add, the model has none. -> dict of arrays, in the order of `matches`' European ones."""
    o = {**EURO, **(change or {})}
    rows = [m for m in matches if m["comp"]]
    euro = sorted({c for m in rows for c in (m["h"], m["a"])})
    nats = sorted({country.get(c, "?") for c in euro})
    at, lev = {c: i for i, c in enumerate(euro)}, {k: len(euro) + i for i, k in enumerate(nats)}
    he = len(euro) + len(nats)
    x, P = np.zeros(he + 1), np.zeros((he + 1, he + 1))
    year0 = min(coef)
    logs = {y: {k: math.log(v) for k, v in r.items() if v} for y, r in coef.items()}
    mid = float(np.mean(list(logs[year0].values())))

    def level(k, y):
        y = max(yy for yy in logs if yy <= max(y, year0))
        return o["lev_coef"] * (logs[y].get(k, min(logs[y].values())) - mid)
    diag = np.zeros(he + 1)
    diag[:len(euro)], diag[len(euro):he], diag[he] = o["s_eur"] ** 2, o["s_lev"] ** 2, 0.03 ** 2
    P[np.diag_indices(he + 1)] = diag
    drift = np.zeros(he + 1)
    drift[:len(euro)], drift[len(euro):he], drift[he] = o["q_eur"], o["q_lev"], o["q_h"]
    begun = {}
    for c, (days, *_) in known.items():
        begun[country.get(c)] = min(days[0], begun.get(country.get(c), "9"))
    out_of_sight = {k: o["lev_out"] * (begun.get(k, "9") > rows[0]["utc"][:10]) for k in lev}
    for k, i in lev.items():
        x[i] = level(k, year0) + out_of_sight[k]
    x[he] = o["h"]
    out = {k: [] for k in ("id", "m", "v", "home", "devs", "eurs", "levs")}

    dates = defaultdict(list)
    for c, (days, *_) in known.items():
        dates[country.get(c)] += days
    for days in dates.values():
        days.sort()

    def dev(c, day):
        days, mean, var = known.get(c, ((), (), ()))
        i = bisect.bisect_left(days, day) - 1
        seen = dates.get(country.get(c), ())
        upto = bisect.bisect_left(seen, day)
        if upto and (dt.date.fromisoformat(day) - dt.date.fromisoformat(seen[upto - 1])).days < 200 \
                and upto - bisect.bisect_right(seen, days[i] if i >= 0 else "") > 80:          # two entries a match
            return o["below"], o["s_below"] ** 2
        if c in known:
            if i >= 0 and (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[i])).days < 400:
                return mean[i], var[i] + 0.0009 * (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[i])).days / 7
        return o["top"], o["s_top"] ** 2
    path = []
    season, clock, i, b = rows[0]["season"], dt.date.fromisoformat(rows[0]["utc"][:10]), 0, o["beta"]
    while i < len(rows):
        day, j = rows[i]["utc"][:10], i
        while j < len(rows) and rows[j]["utc"][:10] == day:
            j += 1
        batch, i = rows[i:j], j
        when = dt.date.fromisoformat(day)
        P[np.diag_indices(he + 1)] += drift * (when - clock).days / 7
        clock = when
        if batch[0]["season"] != season:
            season, ii = batch[0]["season"], np.arange(len(euro))
            x[ii] *= o["keep_eur"]
            P[ii, :] *= o["keep_eur"]
            P[:, ii] *= o["keep_eur"]
            P[ii, ii] += (1 - o["keep_eur"] ** 2) * o["s_eur"] ** 2
            for k, n in lev.items():
                x[n] += o["lev_pull"] * (level(k, season) + out_of_sight[k] - x[n])
        path.append((day, x.copy()))
        H, z, noise = np.zeros((len(batch), he + 1)), np.zeros(len(batch)), np.zeros(len(batch))
        for r, m in enumerate(batch):
            h, a, nh, na = m["h"], m["a"], country.get(m["h"], "?"), country.get(m["a"], "?")
            (dh, vh), (da, va) = dev(h, day), dev(a, day)
            ground = 0.0 if m["neutral"] else 1.0
            H[r, at[h]], H[r, at[a]], H[r, he] = 1, -1, ground
            H[r, lev[nh]] += 1
            H[r, lev[na]] -= 1
            g = b * (dh - da) + float(H[r] @ x) + (extra.get(m["id"], 0.0) if extra else 0.0)
            doubt = b * b * (vh + va)
            for k, v in (("id", m["id"]), ("m", g), ("v", doubt), ("home", ground), ("devs", (dh, da)),
                         ("eurs", (x[at[h]], x[at[a]])), ("levs", (x[lev[nh]], x[lev[na]]))):
                out[k].append(v)
            margin, w, mu = m["hg"] - m["ag"], o["r"], 1.38
            if m["xg"]:
                margin, w = (1 - o["xg"]) * margin + o["xg"] * (m["xg"][0] - m["xg"][1]), w * o["r_xg"]
            c = mu * math.cosh(g / 2)
            z[r] = max(-2.5, min(2.5, (margin - 2 * mu * math.sinh(g / 2)) / c))
            noise[r] = w * 2 / c + o["beta_var"] * doubt
        PH = P @ H.T
        S = H @ PH
        for r in range(len(batch)):
            out["v"][r - len(batch)] += S[r, r]
        told = [(r, *prices[m["id"]]) for r, m in enumerate(batch) if m["id"] in prices] if prices else []
        if told:                                     # a second sight of the same gaps
            more = [r for r, *_ in told]
            H, z = np.vstack([H, H[more]]), np.append(z, [seen - out["m"][r - len(batch)] for r, seen, _ in told])
            noise = np.append(noise, [var for *_, var in told])
            PH = P @ H.T
            S = H @ PH
        K = np.linalg.solve(S + np.diag(noise), PH.T).T
        x, P = x + K @ z, P - K @ PH.T
    return {k: np.array(v) for k, v in out.items()} | {"x": x, "at": at, "lev": lev, "path": path}


TEMPO = dict(k=0.03, keep=0.9, share=1.0, k_eur=0.01, k_comp=0.01, k_lev=0.003, xg=0.5)
GROUP = {"cl": "cl", "el": "el", "ecl": "ecl"}


def tempo(matches, country, gaps, change=None, xg=None):
    """How many goals a European match should have beside an even one of its competition: log goals a side, as they stood before it.
    Every club's matches run higher or lower than its league's (`k`), every competition has a level of its own that moves (`k_comp`), and
    clubs of different leagues are told apart by what their European matches showed. `gaps`: match id -> the gap, for a favourite's goals.
    -> {match id: log goals a side}"""
    o = {**TEMPO, **(change or {})}
    club, abroad, league, comp = defaultdict(float), defaultdict(float), {}, defaultdict(lambda: 0.27)
    season, out = {}, {}
    for m in matches:
        h, a, total = m["h"], m["a"], (m["hg"] + m["ag"]) / 2
        if m["comp"] is None:
            k = m["country"]
            if season.get(k) != m["season"]:
                season[k] = m["season"]
                for c in {c for c in club if country.get(c) == k}:
                    club[c] *= o["keep"]
            level = league.setdefault(k, 0.29)
            said = math.exp(level + club[h] + club[a])
            if xg and (seen := xg.get(m["id"])):
                total = (1 - o["xg"]) * total + o["xg"] * sum(seen) / 2
            err = total - said
            league[k] += o["k_lev"] * err
            club[h] += o["k"] * err
            club[a] += o["k"] * err
            continue
        g = gaps.get(m["id"], 0.0)
        key = GROUP.get(m["comp"], "q")
        lift = math.log(math.cosh(g / 2))
        said = comp[key] + o["share"] * (club[h] + club[a]) + abroad[h] + abroad[a]
        out[m["id"]] = said
        if m["xg"]:
            total = (1 - o["xg"]) * total + o["xg"] * sum(m["xg"]) / 2
        if not m.get("et"):
            err = total - math.exp(min(said + lift, 1.5))
            comp[key] += o["k_comp"] * err
            abroad[h] += o["k_eur"] * err
            abroad[a] += o["k_eur"] * err
    return out


FACT = np.array([math.factorial(i) for i in range(11)], float)
NODES, WEIGHTS = np.polynomial.hermite_e.hermegauss(5)
WEIGHTS = WEIGHTS / WEIGHTS.sum()


def odds(m, v, w, level=0.0):
    """Home, draw, away from the gap's mean and variance. w: goals, slope, steeper, rho, spread. `level`: `tempo`'s log goals a side, or 0."""
    p = np.zeros((len(m), 3))
    k = np.arange(11)
    for node, share in zip(NODES, WEIGHTS):
        g = m + node * np.sqrt(np.maximum(v, 0)) * w[4]
        g = w[1] * g + w[2] * g * np.abs(g)
        lam, mu = np.exp(np.clip(w[0] + level + g / 2, -4, 2.2)), np.exp(np.clip(w[0] + level - g / 2, -4, 2.2))
        a = np.exp(-lam[:, None]) * lam[:, None] ** k / FACT
        b = np.exp(-mu[:, None]) * mu[:, None] ** k / FACT
        cb = np.cumsum(b, 1)
        ca = np.cumsum(a, 1)
        home = (a[:, 1:] * cb[:, :-1]).sum(1)
        away = (b[:, 1:] * ca[:, :-1]).sum(1)
        draw = (a * b).sum(1)
        draw = draw - w[3] * a[:, 0] * b[:, 0] * lam * mu - w[3] * a[:, 1] * b[:, 1]
        home = home + w[3] * a[:, 1] * b[:, 0] * mu
        away = away + w[3] * a[:, 0] * b[:, 1] * lam
        s = home + draw + away
        p += share * np.stack([home, draw, away], 1) / s[:, None]
    return np.clip(p, 1e-6, 1)


def loss(p, y):
    return -np.log(p[np.arange(len(y)), y])


START = [0.0, 1.4, 0.0, 0.04, 1.0]


def newton(f, w, ridge, steps=20, eps=1e-3):
    """The numbers with the lowest mean of f(w) (a loss per match), held toward where they start by `ridge`."""
    w = np.array(w, float)
    start, eye = w.copy(), np.eye(len(w))
    total = lambda v: f(v).mean() + float((ridge * (v - start) ** 2).sum())
    best = total(w)
    for _ in range(steps):
        slope = np.stack([(f(w + eps * d) - f(w - eps * d)) / (2 * eps) for d in eye], 1)
        step = np.linalg.solve(slope.T @ slope / len(slope) + 2 * np.diag(ridge) + 1e-9 * eye, slope.mean(0) + 2 * ridge * (w - start))
        size = 1.0
        while size > 1e-3 and total(w - size * step) > best:
            size /= 2
        if size <= 1e-3:
            break
        w = w - size * step
        now = total(w)
        done, best = best - now < 1e-8, now
        if done:
            break
    return w


def tstat(d):
    return float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))) if len(d) > 2 and d.std() else 0.0
