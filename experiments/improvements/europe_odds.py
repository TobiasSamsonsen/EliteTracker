"""Can UEFA club matches be priced from domestic results and UEFA's association coefficient? (research only)

    python experiments/improvements/fetch_europe.py              # once: fotmob
    python experiments/improvements/fetch_europe_pitchapi.py     # once: PitchAPI's five leagues
    python experiments/improvements/fetch_europe_xg.py europe    # once: xG of the European matches
    python experiments/improvements/europe_odds.py

A club's strength is a sum of parts, each known before the match, weighed by an ordered logit on the difference:
  coef  ln of its association's UEFA coefficient at the end of the season before (five years of results)
  dom   how dominant it is at home: an Elo on its own league's matches only (every league's mean is 1500)
  table the same from the table alone: goal difference a match, last and this season (what a league without
        match data would give), shrunk toward 0 with 10 matches
  euro  what its own and its country's European results have shown beyond those parts (u and c, updated by match)
Everything is walk-forward: a season is priced with weights fitted on the seasons before it.
"""
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from elitetracker.model.elo import xg_implied_score

RAW = Path("data/raw")
UEFA = {"10611": "clq", "42": "cl", "10613": "elq", "73": "el", "10615": "eclq", "10216": "ecl"}
COEF = RAW / "uefa_coefficients.json"
K_DOM, HFA_DOM, KEEP = 20.0, 60.0, 0.88     # the site's own Elo constants, not tuned here
FIRST_TEST = 2023                           # 2021 is burn-in, 2022 the first fit


def load():
    data = json.loads((RAW / "europe_matches.json").read_text(encoding="utf-8"))
    coef = {int(y): {r[0]: r[3] for r in rows} for y, rows in json.loads(COEF.read_text(encoding="utf-8")).items()}
    matches, skipped = [], defaultdict(int)

    def add(rows, comp, season, country):
        for mid, utc, h, a, hn, an, score, reason, rnd, awarded in rows:
            if not score or not utc or awarded:
                skipped["no result"] += not awarded
                continue
            if reason not in ("FT", None):
                skipped[f"{'europe' if comp else 'home'} {reason}"] += 1     # the 90-minute score is not on the page
                continue
            hg, ag = (int(x) for x in score.split(" - "))
            matches.append(dict(id=str(mid), utc=utc, h=str(h), a=str(a), hn=hn, an=an, hg=hg, ag=ag, comp=comp,
                                season=season, country=country, neutral=comp is not None and rnd.lower() == "final"))

    for key, rows in data["pages"].items():
        lid, season = key.split(":")
        comp = UEFA.get(lid)
        add(rows, comp, int(season[:4]), None if comp else data["leagues"][lid]["country"])
    for y in range(2021, 2027):
        rows = json.loads((RAW / f"fotmob_eliteserien_{y}_matches.json").read_text(encoding="utf-8"))
        add([[m["id"], m["status"]["utcTime"], m["home"]["id"], m["away"]["id"], m["home"]["name"], m["away"]["name"],
              m["status"].get("scoreStr") if m["status"].get("finished") else None, (m["status"].get("reason") or {}).get("short"),
              str(m.get("round")), bool(m["status"].get("awarded"))] for m in rows], None, y, "NOR")
    pitch = json.loads((RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    club = pitch["map"]
    for key, rows in pitch["pages"].items():
        lid, season = key.split(":")
        nat = pitch["leagues"][lid]["country"]
        if nat:
            add([[r[0], r[1], club.get(r[2], r[2]), club.get(r[3], r[3]), r[4], r[5], f"{r[6]} - {r[7]}" if r[8] == "finished" else None,
                  "FT", "", False] for r in rows], None, int(season[:4]), nat)
    held = RAW / "europe_xg_pitchapi.json"
    held = json.loads(held.read_text(encoding="utf-8")) if held.exists() else {}
    xg = {ours: held[mid] for mid, ours in pitch["matches"].items() if held.get(mid)}
    seen, out = set(), []
    for m in sorted(matches, key=lambda m: m["utc"]):
        if m["id"] not in seen:
            seen.add(m["id"])
            m["xg"] = xg.get(m["id"])
            out.append(m)
    return out, coef, dict(skipped)


def features(matches, coef):
    """One row per UEFA match, every part read before it; the home side's less the away side's."""
    country = {}
    for m in matches:
        if m["country"]:
            country[m["h"]] = country[m["a"]] = m["country"]
    elo, last, games = {}, {}, defaultdict(list)
    rows = []
    for m in matches:
        t = dt.datetime.fromisoformat(m["utc"].replace("Z", "+00:00"))
        h, a = m["h"], m["a"]
        if m["comp"] is None:
            for c in (h, a):
                if c not in elo:
                    elo[c] = 1500.0 if m["season"] == 2021 or not last.get(m["country"]) else 1400.0   # promoted
                elif last.get(c, m["season"]) != m["season"]:
                    elo[c] = 1500 + KEEP * (elo[c] - 1500)
                last[c] = m["season"]
            last[m["country"]] = m["season"]
            e = 1 / (1 + 10 ** (-(elo[h] + HFA_DOM - elo[a]) / 400))
            s = 1.0 if m["hg"] > m["ag"] else 0.5 if m["hg"] == m["ag"] else 0.0
            d = K_DOM * math.log1p(abs(m["hg"] - m["ag"]) or 1) / math.log(2) * (s - e)
            elo[h] += d
            elo[a] -= d
            games[h].append((t, m["hg"] - m["ag"]))
            games[a].append((t, m["ag"] - m["hg"]))
            continue

        def parts(c):
            nat = country.get(c)
            year = max(y for y in coef if y <= m["season"])       # ranking at the end of the season before
            value = coef[year].get(nat) if nat else None
            recent = [g for when, g in games[c][-50:] if (t - when).days < 550]
            return dict(nat=nat, coef=math.log(value) if value else None, dom=(elo.get(c, 1500.0) - 1500) / 100,
                        table=sum(recent) / (len(recent) + 10), n=len(recent))
        ph, pa = parts(h), parts(a)
        rows.append(dict(m, t=t, ph=ph, pa=pa, y=0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2,
                         home=0.0 if m["neutral"] else 1.0))
    return rows


def probs(w, x):
    """Ordered logit: w = [cut, home, *weights], P(home) / draw / away."""
    z = x @ w[1:]
    cut = np.exp(w[0])
    ph, pa = 1 / (1 + np.exp(cut - z)), 1 / (1 + np.exp(cut + z))
    return np.clip(np.stack([ph, 1 - ph - pa, pa], 1), 1e-9, 1)


def fit(x, y, ridge=1e-3):
    w = np.zeros(x.shape[1] + 1)
    w[0] = -0.5

    def loss(v):
        return -np.mean(np.log(probs(v, x)[np.arange(len(y)), y])) + ridge * float(v[2:] @ v[2:])
    n, eps = len(w), 1e-4
    for _ in range(25):
        base = loss(w)
        g, hess, e = np.zeros(n), np.zeros((n, n)), np.eye(n) * eps
        up, dn = [loss(w + e[i]) for i in range(n)], [loss(w - e[i]) for i in range(n)]
        for i in range(n):
            g[i] = (up[i] - dn[i]) / (2 * eps)
            hess[i, i] = (up[i] - 2 * base + dn[i]) / eps ** 2
            for j in range(i):
                hess[i, j] = hess[j, i] = (loss(w + e[i] + e[j]) - up[i] - up[j] + base) / eps ** 2
        step = np.linalg.solve(hess + 1e-6 * np.eye(n), g)
        size = 1.0
        while loss(w - size * step) > base and size > 1e-3:
            size /= 2
        w = w - size * step
        if np.abs(step).max() < 1e-5:
            break
    return w


def design(rows, parts):
    return np.array([[r["home"], *(r["ph"][p] - r["pa"][p] for p in parts)] for r in rows], float)


def with_euro(rows, z, cut, ku, kc, use_xg=0.0):
    """The logit gap plus what the clubs' (u) and countries' (c) earlier European matches have shown beyond it."""
    u, c, season, out = defaultdict(float), defaultdict(float), None, np.zeros(len(z))
    for i, r in enumerate(rows):
        if r["season"] != season:
            season = r["season"]
            for table in (u, c):
                for k in table:
                    table[k] *= 0.7
        h, a, nh, na = r["h"], r["a"], r["ph"]["nat"], r["pa"]["nat"]
        gap = u[h] - u[a] + c[nh] - c[na]
        out[i] = gap
        p = probs(np.array([cut, 1.0]), np.array([[z[i] + gap]]))[0]
        got = 1.0 if r["y"] == 0 else 0.5 if r["y"] == 1 else 0.0
        if use_xg and r["xg"]:
            got = (1 - use_xg) * got + use_xg * xg_implied_score(*r["xg"])
        err = got - (p[0] + p[1] / 2)
        u[h] += ku * err
        u[a] -= ku * err
        c[nh] += kc * err
        c[na] -= kc * err
    return out


def score(p, y):
    ll = -np.log(p[np.arange(len(y)), y])
    return ll


def walk(rows, parts, euro=False, use_xg=0.0):
    y = np.array([r["y"] for r in rows])
    s = np.array([r["season"] for r in rows])
    x = design(rows, parts)
    out = np.full((len(rows), 3), np.nan)
    picks = []
    for test in sorted(set(s[s >= FIRST_TEST])):
        tr, te = s < test, s == test
        w = fit(x[tr], y[tr])
        if euro:
            best = None
            for ku in (0.0, 0.1, 0.2, 0.35):
                for kc in (0.0, 0.03, 0.08):
                    extra = with_euro(rows, x @ w[1:], w[0], ku, kc, use_xg)
                    p = probs(np.array([w[0], 1.0]), (x @ w[1:] + extra)[:, None])
                    ll = score(p[tr], y[tr]).mean()
                    if best is None or ll < best[0]:
                        best = (ll, ku, kc, p)
            out[te] = best[3][te]
            picks.append((int(test), best[1], best[2]))
        else:
            out[te] = probs(w, x[te])
    return out, picks, w


def tstat(d):
    return d.mean() / (d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 2 else float("nan")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    matches, coef, skipped = load()
    rows = features(matches, coef)
    print(f"{len(matches)} matches, {len(rows)} European; left out: {skipped}")
    gone = [r for r in rows if r["ph"]["coef"] is None or r["pa"]["coef"] is None]
    rows = [r for r in rows if r["ph"]["coef"] is not None and r["pa"]["coef"] is not None]
    print(f"no country for a club: {len(gone)}; used {len(rows)}: " + str({s: sum(r['season'] == s for r in rows) for s in range(2021, 2027)}))
    y = np.array([r["y"] for r in rows])
    test = np.array([r["season"] >= FIRST_TEST for r in rows])
    freq = np.array([np.mean(y[~test] == k) for k in range(3)])
    models = {"always the same odds": (np.tile(freq, (len(rows), 1)), None)}
    for name, parts, euro in (("coefficient only", ["coef"], False), ("coefficient + European results", ["coef"], True),
                              ("coefficient + table", ["coef", "table"], False), ("coefficient + home Elo", ["coef", "dom"], False),
                              ("coefficient + home Elo + table", ["coef", "dom", "table"], False),
                              ("coefficient + home Elo + European results", ["coef", "dom"], True),
                              ("coefficient + table + European results", ["coef", "table"], True)):
        p, picks, w = walk(rows, parts, euro)
        models[name] = (p, (picks, w.round(3).tolist()))
    for share in (0.5, 0.75):
        p, picks, w = walk(rows, ["coef", "dom"], True, share)
        models[f"  the same, European results {share:.0%} xG"] = (p, (picks, w.round(3).tolist()))
    print("European matches with xG:", sum(r["xg"] is not None for r in rows))
    covered = set("ENG ESP GER ITA FRA NED POR BEL AUT CRO CZE DEN FIN GRE ISL IRL ISR LVA POL ROU RUS SCO SRB SVK SWE SUI TUR NOR".split())
    ref = score(models["coefficient + European results"][0], y)
    groups = {"all": test,
              "Norwegian clubs": test & np.array([("NOR" in (r["ph"]["nat"], r["pa"]["nat"])) for r in rows]),
              "league phase and on": test & np.array([not r["comp"].endswith("q") for r in rows]),
              "qualifying": test & np.array([r["comp"].endswith("q") for r in rows]),
              "a club of an uncovered league": test & np.array([not {r["ph"]["nat"], r["pa"]["nat"]} <= covered for r in rows])}
    seen, few = defaultdict(int), []
    for r in rows:
        few.append(min(seen[r["h"]], seen[r["a"]]))
        seen[r["h"]] += 1
        seen[r["a"]] += 1
    few = np.array(few)
    groups["a club's first 3 European matches"] = test & (few < 3)
    groups["both with 10 or more"] = test & (few >= 10)
    for g, mask in groups.items():
        print(f"\n== {g} ({mask.sum()} matches)")
        for name, (p, _) in models.items():
            ll = score(p, y)
            d = ll[mask] - ref[mask]
            hit = p[mask].argmax(1) == y[mask]
            print(f"  {name:44s} log loss {ll[mask].mean():.4f}   vs European results only {d.mean():+.4f} (t {tstat(d):+.2f})   right {100 * hit.mean():.0f} %")
    print("\nweights [ln cut, home, parts...] of the last fit, and the picked (season, club K, country K):")
    for name, (_, info) in models.items():
        if info:
            print(f"  {name}: {info[1]} {info[0]}")
    p = models["coefficient + home Elo + European results"][0]
    print("\nCalibration, home win:")
    for lo in np.arange(0, 1, 0.1):
        k = test & (p[:, 0] >= lo) & (p[:, 0] < lo + 0.1)
        if k.sum() >= 15:
            print(f"  {lo:.1f}-{lo + 0.1:.1f}: said {p[k, 0].mean():.3f}, was {np.mean(y[k] == 0):.3f} (n {k.sum()})")
    for s in range(FIRST_TEST, 2027):
        k = np.array([r["season"] == s for r in rows])
        print(s, k.sum(), {n: round(float(score(q, y)[k].mean()), 4) for n, (q, _) in models.items()})


if __name__ == "__main__":
    main()
