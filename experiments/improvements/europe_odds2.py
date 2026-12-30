"""Pricing the European matches of the Norwegian clubs, second round (research only): eleven seasons instead of five, the
site's own ratings, home advantage and breaks. After `europe_odds.py`'s sources and `fetch_europe_past.py`:

    python experiments/improvements/europe_odds2.py

Every club stands on one European scale: its league's level (ln of the association's UEFA coefficient, corrected by what
the country's clubs have shown in Europe) plus how far it is above its own league's mean. For Norway that distance comes from
the site's Elo (Eliteserien and OBOS-ligaen on one scale, xG in it), for the others from an Elo on league matches alone.
Walk-forward: every season from 2018/19 is priced with weights and learning rates picked on the seasons before it.
"""
import bisect
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402

FIRST_TEST = 2018
# Degrees, about where the country's clubs are: enough for a distance in thousands of km and for the latitude.
PLACE = dict(ENG=(52, -1), ESP=(40, -3), GER=(51, 9), ITA=(44, 11), FRA=(47, 2), NED=(52, 5), POR=(40, -8), BEL=(51, 4), AUT=(48, 15),
             CRO=(45, 16), CZE=(50, 15), DEN=(56, 11), FIN=(61, 24), GRE=(39, 23), ISL=(64, -22), IRL=(53, -7), ISR=(32, 35), LVA=(57, 24),
             POL=(52, 19), ROU=(45, 26), SRB=(44, 20), SVK=(48, 18), RUS=(55, 38), SCO=(56, -4), SWE=(59, 16), SUI=(47, 8), TUR=(40, 31),
             NOR=(62, 9), HUN=(47, 19), SVN=(46, 15), AZE=(40, 49), BUL=(43, 25), CYP=(35, 33), UKR=(50, 31), BIH=(44, 18), FRO=(62, -7),
             ARM=(40, 44), KAZ=(48, 70), MDA=(47, 29), NIR=(55, -6), WAL=(52, -3), ALB=(41, 20), MKD=(42, 21), BLR=(54, 28), LTU=(55, 24),
             GEO=(42, 44), EST=(59, 25), LUX=(50, 6), MNE=(42, 19), KOS=(43, 21), MLT=(36, 14), GIB=(36, -5), AND=(42, 2), SMR=(44, 12))


def distance(a, b):
    """Thousands of km."""
    (la, lo), (lb, lp) = PLACE[a], PLACE[b]
    la, lo, lb, lp = map(math.radians, (la, lo, lb, lp))
    return 6.371 * math.acos(min(1.0, math.sin(la) * math.sin(lb) + math.cos(la) * math.cos(lb) * math.cos(lo - lp)))


def site_ratings():
    """club -> (times, points above the Eliteserien mean at that time), from the site's own replay."""
    from elitetracker import pipeline as p
    from elitetracker.model.career import replay, team_ids
    root, out, level = p.NORMALIZED_DIR, defaultdict(lambda: ([], [])), []
    for season, slices, ratings, played in replay(p.load_slices(root), {c: getattr(v, "rating", v) for c, v in p.seed_ratings(root).items()}, shots=p.shot_table(root),
                                                  values=p.market_values(root), playoffs=p.playoff_played(root)):
        top = {c for s in slices if s.league == "eliteserien" for m in s.matches for c in team_ids(m)}
        both = {c for s in slices for m in s.matches for c in team_ids(m)}
        mean = lambda clubs: sum(ratings[c] for c in clubs) / len(clubs)
        base = mean(top)                        # zero-sum within a season but for the play-offs: one mean a season
        level.append((season, base, mean(both - top) if both - top else base))
        start = f"{season}-01-01T00:00:00+00:00"
        for c in both:
            out[c][0].append(dt.datetime.fromisoformat(start))
            out[c][1].append(ratings[c] - base)
        for m, _ in played:
            if not m.kickoff_utc:
                continue
            t = dt.datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00"))
            for c in team_ids(m):
                out[c][0].append(t)
                out[c][1].append(ratings[c] - base)
    return dict(out), level


def join(pitch, foto):
    """PitchAPI club -> fotmob club, by the matches both sources hold: a kick-off and score only one match has."""
    lid = {"l_0bfbkO": "42", "l_38d9HA": "73", "l_2WZ2tt": "10216"}
    nation = {k: v["country"] for k, v in foto["leagues"].items()}
    votes = defaultdict(lambda: defaultdict(int))
    ours, theirs = defaultdict(list), defaultdict(list)
    where = lambda l: lid.get(l) or pitch["leagues"][l]["country"]
    for k, rows in foto["pages"].items():
        l = k.split(":")[0]
        for r in rows:
            if r[6] and r[1]:
                ours[(l if l in e.UEFA else nation[l], r[1][:16], *(int(q) for q in r[6].split(" - ")))].append(r)
    for k, rows in pitch["pages"].items():
        for r in rows:
            theirs[(where(k.split(":")[0]), (r[1] or "")[:16], r[6], r[7])].append(r)
    for k, rows in theirs.items():
        if len(rows) == 1 and len(ours.get(k, ())) == 1:
            for i in (2, 3):
                votes[rows[0][i]][str(ours[k][0][i])] += 1
    best = {c: max(v, key=v.get) for c, v in votes.items() if max(v.values()) >= max(2, 0.8 * sum(v.values()))}
    out = {**best, **pitch["map"]}
    print("clubs joined", len(out))                # PitchAPI holds a few clubs under two ids
    return out


def load():
    foto = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))
    pitch = json.loads((e.RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    coef = {int(y): {r[0]: r[3] for r in rows} for y, rows in json.loads(e.COEF.read_text(encoding="utf-8")).items()}
    club, held = join(pitch, foto), json.loads((e.RAW / "europe_xg_pitchapi.json").read_text(encoding="utf-8"))
    xg = {ours: held[mid] for mid, ours in pitch["matches"].items() if held.get(mid)}
    matches, skipped, seen, have = [], defaultdict(int), set(), set()

    def add(rows, comp, season, nat):
        for mid, utc, h, a, hn, an, score, reason, rnd, awarded in rows:
            if not score or not utc or awarded:
                continue
            if reason not in ("FT", None):
                skipped[f"{'europe' if comp else 'home'} {reason}"] += 1
                continue
            key = (utc[:10], str(h), str(a))
            if key in seen:
                skipped["held twice"] += 1
                continue
            seen.add(key)
            hg, ag = (int(q) for q in score.split(" - "))
            matches.append(dict(id=str(mid), utc=utc, h=str(h), a=str(a), hn=hn, an=an, hg=hg, ag=ag, comp=comp, season=season,
                                country=nat, neutral=comp is not None and rnd.lower() == "final", xg=xg.get(str(mid))))

    for key, rows in foto["pages"].items():
        lid, season = key.split(":")
        nat = None if lid in e.UEFA else foto["leagues"][lid]["country"]
        have.add((nat, int(season[:4])))
        add(rows, e.UEFA.get(lid), int(season[:4]), nat)
    for y in range(2015, 2027):
        add([[m["id"], m["status"]["utcTime"], m["home"]["id"], m["away"]["id"], m["home"]["name"], m["away"]["name"],
              m["status"].get("scoreStr") if m["status"].get("finished") else None, (m["status"].get("reason") or {}).get("short"),
              str(m.get("round")), bool(m["status"].get("awarded"))]
             for m in json.loads((e.RAW / f"fotmob_eliteserien_{y}_matches.json").read_text(encoding="utf-8"))], None, y, "NOR")
    for key, rows in pitch["pages"].items():
        lid, season = key.split(":")
        nat = pitch["leagues"][lid]["country"]
        if nat and (nat, int(season[:4])) not in have:
            add([[r[0], r[1], club.get(r[2], r[2]), club.get(r[3], r[3]), r[4], r[5], f"{r[6]} - {r[7]}" if r[8] == "finished" else None,
                  "FT", "", False] for r in rows], None, int(season[:4]), nat)
    return sorted(matches, key=lambda m: m["utc"]), coef, dict(skipped)


def build():
    matches, coef, skipped = load()
    clubs = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))["clubs"]
    country = {c: {"KVX": "KOS"}.get(v[1], v[1]) for c, v in clubs.items() if v[1]}
    for m in matches:
        if m["country"]:
            country[m["h"]] = country[m["a"]] = m["country"]
    site, level = site_ratings()
    elo, last, games, spread = {}, {}, defaultdict(list), {}
    edge = defaultdict(lambda: [0.0, 0.0])            # a league's home points less away points, fading
    rows, unknown, widths = [], defaultdict(int), defaultdict(dict)
    for m in matches:
        t = dt.datetime.fromisoformat(m["utc"].replace("Z", "+00:00"))
        h, a, nat = m["h"], m["a"], m["country"]
        if m["comp"] is None:
            new = last.get(nat) != m["season"]
            for c in (h, a):
                if c not in elo:
                    elo[c] = 1500.0 if nat not in spread else 1400.0             # there from the first season, or promoted
                elif last.get(c, m["season"]) != m["season"]:
                    elo[c] = 1500 + e.KEEP * (elo[c] - 1500)
                last[c] = m["season"]
            if new and nat in last:
                spread[nat] = 1
            last[nat] = m["season"]
            exp = 1 / (1 + 10 ** (-(elo[h] + e.HFA_DOM - elo[a]) / 400))
            s = 1.0 if m["hg"] > m["ag"] else 0.5 if m["hg"] == m["ag"] else 0.0
            d = e.K_DOM * math.log1p(abs(m["hg"] - m["ag"]) or 1) / math.log(2) * (s - exp)
            elo[h] += d
            elo[a] -= d
            edge[nat][0] = 0.999 * edge[nat][0] + s - 0.5
            edge[nat][1] = 0.999 * edge[nat][1] + 1
            games[h].append(t)
            games[a].append(t)
            continue

        def sd(n):                                  # how far apart the clubs of a league stand
            if n not in width:
                pts = [elo[q] for q, v in last.items() if len(q) > 3 and v == last.get(n) and country.get(q) == n]
                width[n] = float(np.std(pts)) / 100 if len(pts) > 5 else 1.0
            return width[n]
        width = widths[(m["season"], t.month)]

        def parts(c):
            n = country.get(c)
            year = max(y for y in coef if y <= m["season"])
            value = coef[year].get(n) if n else None
            dom = (elo.get(c, 1500.0) - 1500) / 100
            own = None
            if n == "NOR" and c in site:
                times, points = site[c]
                i = bisect.bisect_left(times, t) - 1
                own = points[i] / 100 if i >= 0 else None
            g = games[c]
            idle = (t - g[-1]).days if g else None
            return dict(nat=n, coef=math.log(value) if value else None, dom=dom, own=dom if own is None else own,
                        std=dom / max(sd(n), 0.3) if n in last else 0.0, nor=0.0 if own is None else own, rest=dom if own is None else 0.0,
                        brk=float(idle is not None and 30 < idle < 200),
                        busy=min(8, sum((t - x).days < 60 for x in g[-20:])) / 8 if g else 0.5,
                        edge=edge[n][0] / (edge[n][1] + 100) if n in edge else 0.08)
        ph, pa = parts(h), parts(a)
        if ph["coef"] is None or pa["coef"] is None:
            for c, q in ((h, ph), (a, pa)):
                if q["coef"] is None:
                    unknown[(c, m["hn"] if c == h else m["an"])] += 1
            rows_nor = "NOR" in (ph["nat"], pa["nat"])
            unknown["norwegian"] += rows_nor
            continue
        home = 0.0 if m["neutral"] else 1.0
        rows.append(dict(m, t=t, ph=ph, pa=pa, y=0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2, home=home,
                         far=distance(ph["nat"], pa["nat"]) * home,
                         north=(PLACE[ph["nat"]][0] - PLACE[pa["nat"]][0]) / 10 * home,
                         cold=(PLACE[ph["nat"]][0] - PLACE[pa["nat"]][0]) / 10 * home * (t.month in (11, 12, 1, 2, 3))))
        # A European match keeps a club busy, too; it is not a league match for the break.
    return rows, dict(unknown), level, skipped, site


def column(rows, name):
    d = lambda k: np.array([r["ph"][k] - r["pa"][k] for r in rows], float)
    if name in ("coef", "dom", "own", "brk", "busy", "std", "nor", "rest"):
        return d(name)
    if name == "edge":                              # the league's own home edge, centred
        return np.array([r["home"] * (r["ph"]["edge"] - 0.08) * 10 for r in rows])
    if name == "own*brk":                           # the rating counts for less after a break
        return np.array([r["ph"]["own"] * r["ph"]["brk"] - r["pa"]["own"] * r["pa"]["brk"] for r in rows])
    if name == "turf":                              # a Norwegian ground of artificial turf; the others' are not known
        from elitetracker.normalize.surfaces import is_grass
        return np.array([r["home"] * (r["ph"]["nat"] == "NOR" and not is_grass(r["h"], r["utc"][:10])) for r in rows], float)
    if name == "norway":
        return np.array([r["home"] * (r["ph"]["nat"] == "NOR") for r in rows])
    return np.array([r[name] for r in rows], float)


def online(rows, z, cut, ku, kc, kh, half_xg=0.5, keep=0.7, tables=False, levels=None):
    """`europe_odds.with_euro` in plain floats, with a home advantage per country (kh) learnt the same way. `levels`: a list that
    gets each match's two club corrections as they stood before it."""
    u, c, hs, season, out = defaultdict(float), defaultdict(float), defaultdict(float), None, np.zeros(len(z))
    ec = math.exp(cut)
    for i, r in enumerate(rows):
        if r["season"] != season:
            season = r["season"]
            for table in (u, c):
                for k in table:
                    table[k] *= keep
        h, a, nh, na = r["h"], r["a"], r["ph"]["nat"], r["pa"]["nat"]
        gap = u[h] - u[a] + c[nh] - c[na] + r["home"] * hs[nh]
        out[i] = gap
        if levels is not None:
            levels.append((u[h] + c[nh], u[a] + c[na]))
        v = z[i] + gap
        pw, pl = 1 / (1 + math.exp(ec - v)), 1 / (1 + math.exp(ec + v))
        got = (1.0, 0.5, 0.0)[r["y"]]
        if r["xg"]:
            got = (1 - half_xg) * got + half_xg * r["xs"]
        err = got - (pw + (1 - pw - pl) / 2)
        u[h] += ku * err
        u[a] -= ku * err
        c[nh] += kc * err
        c[na] -= kc * err
        hs[nh] += r["home"] * kh * err
    return (out, u, c) if tables else out


def walk(job):
    name, parts, home_rates = job
    rows, y, s = R["rows"], R["y"], R["s"]
    x = np.stack([np.array([r["home"] for r in rows])] + [column(rows, p) for p in parts], 1)
    out, picks = np.full((len(rows), 3), np.nan), []
    for test in range(FIRST_TEST, int(s.max()) + 1):
        tr, te = s < test, s == test
        w = e.fit(x[tr], y[tr])
        z, best = x @ w[1:], None
        upto = int(np.searchsorted(s, test, side="right"))
        for ku in (0.0, 0.1, 0.2, 0.35):
            for kc in (0.0, 0.03, 0.08):
                for kh in home_rates:
                    p = e.probs(np.array([w[0], 1.0]), (z[:upto] + online(rows[:upto], z[:upto], w[0], ku, kc, kh))[:, None])
                    ll = e.score(p[tr[:upto]], y[tr]).mean()
                    if best is None or ll < best[0]:
                        best = (ll, ku, kc, kh, p)
        out[te] = best[4][te[:upto]]
        picks.append(best[1:4])
    return name, out, picks, w.round(3).tolist()


R = {}


def start(rows):
    from elitetracker.model.elo import xg_implied_score
    rows = sorted(rows, key=lambda r: (r["season"], r["utc"]))
    for r in rows:
        r["xs"] = xg_implied_score(*r["xg"]) if r["xg"] else None
    R.update(rows=rows, y=np.array([r["y"] for r in rows]), s=np.array([r["season"] for r in rows]))


VARIANTS = [
    ("simple home Elo (round one's best)", ["coef", "dom"], (0.0,)),
    ("the site's ratings for Norway", ["coef", "own"], (0.0,)),
    ("a slope of its own for Norway", ["coef", "rest", "nor"], (0.0,)),
    ("simple Elo, every league as wide", ["coef", "std"], (0.0,)),
    ("+ league's own home edge", ["coef", "own", "edge"], (0.0,)),
    ("+ distance", ["coef", "own", "far"], (0.0,)),
    ("+ north of the visitor", ["coef", "own", "north"], (0.0,)),
    ("+ north, November to March", ["coef", "own", "cold"], (0.0,)),
    ("+ home advantage learnt by country", ["coef", "own"], (0.0, 0.01, 0.03)),
    ("+ a Norwegian home bonus (reference)", ["coef", "own", "norway"], (0.0,)),
    ("+ Norwegian artificial turf", ["coef", "own", "turf"], (0.0,)),
    ("+ after a break", ["coef", "own", "brk"], (0.0,)),
    ("+ rating counts less after a break", ["coef", "own", "brk", "own*brk"], (0.0,)),
    ("+ league matches in the last 60 days", ["coef", "own", "busy"], (0.0,)),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows, unknown, level, skipped, _ = build()
    lost = unknown.pop("norwegian", 0)
    print("European matches used:", len(rows), "| left out:", skipped)
    print("no country or coefficient:", sum(unknown.values()), "club-matches, of Norway's matches", lost, sorted(unknown.items(), key=lambda q: -q[1])[:25])
    start(rows)
    rows, y, s = R["rows"], R["y"], R["s"]
    test = s >= FIRST_TEST
    nor = test & np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    side = np.array([1 if r["ph"]["nat"] == "NOR" else -1 for r in rows])
    base = np.zeros(len(rows))
    for q in range(FIRST_TEST, int(s.max()) + 1):
        f = np.array([np.mean(y[s < q] == k) for k in range(3)])
        base[s == q] = -np.log(f[y[s == q]])
    print("by season:", {int(q): (int((s == q).sum()), int((nor & (s == q)).sum())) for q in sorted(set(s))}, "(all, Norway tested)")
    print("Eliteserien and OBOS-ligaen means, site scale:", [(a, round(b), round(c)) for a, b, c in level])
    with Pool(6, start, (rows,)) as pool:
        done = pool.map(walk, VARIANTS, chunksize=1)
    ref = {}
    got = np.array([(1.0, 0.5, 0.0)[k] for k in y])
    print(f"\n{'':40s} all {test.sum()}: log loss, vs site ratings (t) | Norway {nor.sum()}: log loss, vs same odds for all (t), vs site ratings (t) | Norway home said/was, away said/was")
    for name, p, _, _ in done:
        ref[name] = e.score(np.where(np.isnan(p), 1, p), y)
    own = ref[VARIANTS[1][0]]
    for name, p, picks, w in done:
        ll = ref[name]
        d, dn, g = (ll - own)[test], (ll - own)[nor], (ll - base)[nor]
        said = np.where(side == 1, p[:, 0], p[:, 2]) + p[:, 1] / 2
        was = np.where(side == 1, got, 1 - got)
        ho, aw = nor & (side == 1), nor & (side == -1)
        print(f"{name:40s} {ll[test].mean():.4f} {d.mean():+.4f} ({e.tstat(d) if d.any() else 0:+.2f}) | {ll[nor].mean():.4f} {g.mean():+.4f} ({e.tstat(g):+.2f}) "
              f"{dn.mean():+.4f} ({e.tstat(dn) if dn.any() else 0:+.2f}) | {said[ho].mean():.3f}/{was[ho].mean():.3f} {said[aw].mean():.3f}/{was[aw].mean():.3f}")
    for name, _, picks, w in done:
        print(f"  {name}: weights {w}, last rates {picks[-1]}")
    np.savez("data/raw/europe_odds2.npz", **{f"p{i}": q[1] for i, q in enumerate(done)})


if __name__ == "__main__":
    main()
