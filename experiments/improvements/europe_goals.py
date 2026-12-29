"""The page's own odds, walked forward: goals from the strength gap (`simulation/europe.py`), beside the ordered logit of
`europe_odds2.py`; the stage chances of two past seasons as they stood in January; and the leagues on one scale.

    PYTHONPATH=src python experiments/improvements/europe_goals.py
"""
import json
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_odds2 as q  # noqa: E402
from europe_strengths import poisson_fit  # noqa: E402

KU, KC = 0.2, 0.03
COMPS = {"cl": "l_0bfbkO", "el": "l_38d9HA", "ecl": "l_2WZ2tt"}
SETS = {"site ratings": ["coef", "own"], "league width": ["coef", "std"], "league width + turf": ["coef", "std", "turf"]}


def gaps(rows, y, upto, parts, train):
    """The gap of every row before `upto`, home advantage apart, and what it was made with."""
    x = np.stack([np.array([r["home"] for r in rows[:upto]])] + [q.column(rows[:upto], p) for p in parts], 1)
    w = e.fit(x[train[:upto]], y[:upto][train[:upto]])
    z = x @ w[1:]
    extra, u, c = q.online(rows[:upto], z, w[0], KU, KC, 0.0, tables=True)
    return z + extra - w[1] * x[:, 0], w, z + extra, u, c


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    from elitetracker.simulation import europe as sim
    pitch = json.loads((e.RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    foto = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))
    club = q.join(pitch, foto)
    pages, fake = {}, []
    for season, label in ((2024, "2024/2025"), (2025, "2025/2026")):
        for comp, lid in COMPS.items():
            pages[season, comp] = pitch["pages"][f"{lid}:{label}"]
            for c in sorted({r[i] for r in pages[season, comp] for i in (2, 3)}):
                fake.append(dict(id=f"ask{season}{comp}{c}", utc=f"{season + 1}-01-05T12:00:00Z", h=club[c], a=club[c], hn=c, an=c, hg=0, ag=0,
                                 comp="ask", season=season, country=None, neutral=True, xg=None, who=(season, comp, c)))
    real = q.load

    def with_fake():
        matches, coef, skipped = real()
        return sorted(matches + fake, key=lambda m: m["utc"]), coef, skipped
    q.load = with_fake
    built, *_ = q.build()
    asked = {r["who"]: r for r in built if r["comp"] == "ask"}
    q.start([r for r in built if r["comp"] != "ask"])
    rows, y, s = q.R["rows"], q.R["y"], q.R["s"]
    home = np.array([r["home"] for r in rows])
    hg, ag = (np.array([r[k] for r in rows]) for k in ("hg", "ag"))
    test = s >= q.FIRST_TEST
    nor = test & np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    for name, parts in SETS.items():
        logit, goals = np.full((len(rows), 3), np.nan), np.full((len(rows), 3), np.nan)
        for k in range(q.FIRST_TEST, int(s.max()) + 1):
            upto = int(np.searchsorted(s, k, side="right"))
            gap, w, full, *_ = gaps(rows, y, upto, parts, s < k)
            te = np.flatnonzero(s == k)
            past = np.flatnonzero((s[:upto] < k) & (s[:upto] >= k - 5))
            g, slope, edge = poisson_fit(gap[past], home[past], hg[past], ag[past])
            model = dict(goals=g, slope=slope, home=edge)
            logit[te] = e.probs(np.array([w[0], 1.0]), full[te][:, None])
            goals[te] = [sim.match_odds(gap[i], home[i], model) for i in te]
        for label, p in (("ordered logit", logit), ("goals", goals)):
            ll = e.score(np.where(np.isnan(p), 1, p), y)
            print(f"\n{name}, {label}: all {ll[test].mean():.4f}, Norway {ll[nor].mean():.4f}, draws said/was {p[test, 1].mean():.3f}/{np.mean(y[test] == 1):.3f}")
            if name.endswith("turf"):
                print("   home win said/was:", " ".join(f"{p[m, 0].mean():.3f}/{np.mean(y[m] == 0):.3f}({m.sum()})" for m in
                      (test & (p[:, 0] >= lo) & (p[:, 0] < lo + 0.1) for lo in np.arange(0, 1, 0.1)) if m.sum() > 20))
                share = p[:, 0] + p[:, 1] / 2
                mine = nor & np.array([r["ph"]["nat"] == "NOR" for r in rows])
                print(f"   Norwegian home sides said/was {share[mine].mean():.3f}/{np.mean(np.array((1, .5, 0))[y[mine]]):.3f}")
    # The stages of two seasons, from what was known on 5 January.
    parts, shocks, told = SETS["league width + turf"], (0.0, 0.2, 0.4, 0.6), defaultdict(list)
    for season in (2024, 2025):
        upto = sum(r["utc"] < f"{season + 1}-01-05" for r in rows)
        gap, w, _, u, c = gaps(rows, y, upto, parts, s < season)
        past = np.flatnonzero((s[:upto] < season) & (s[:upto] >= season - 5))
        g, slope, edge = poisson_fit(gap[past], home[past], hg[past], ag[past])
        for comp in COMPS:
            ms = sorted(({"utc": r[1], "home": r[2], "away": r[3], "hg": r[6], "ag": r[7]} for r in pages[season, comp] if r[8] == "finished"), key=lambda m: m["utc"])
            end = sim.bracket(comp, ms)
            then = [dict(m, hg=None, ag=None) if m["utc"] >= f"{season + 1}-01-05" else m for m in ms[:18 * sim.ROUNDS[comp]]]
            state = sim.bracket(comp, then)
            strength = {}
            for row in state["table"]:
                r = asked[season, comp, row["club"]]
                strength[row["club"]] = w[2] * r["ph"]["coef"] + w[3] * r["ph"]["std"] + u[r["h"]] + c[r["ph"]["nat"]]
            place = {r["club"]: r["place"] for r in end["table"]}
            went = {"top24": {x for x, n in place.items() if n <= 24}, "top8": {x for x, n in place.items() if n <= 8}}
            for st in ("r16", "qf", "sf", "final"):
                went[st] = {x for t in end["ties"][st] for x in t["clubs"]}
            for shock in shocks:
                got = sim.project(state, strength, dict(goals=g, slope=slope, home=edge, shock=shock), runs=8000)
                for st, who in went.items():
                    for x in strength:
                        told[shock, st].append((got["reach"][x][st], x in who))
    print("\nStages of 2024/25 and 2025/26 from 5 January, log loss a club (and with the base rate for all):")
    for st in ("top24", "top8", "r16", "qf", "sf", "final"):
        line = []
        for shock in shocks:
            p, was = (np.array(v, float) for v in zip(*told[shock, st]))
            p = np.clip(p, 0.0005, 0.9995)
            line.append(f"{-np.mean(was * np.log(p) + (1 - was) * np.log(1 - p)):.4f}")
        b = was.mean()
        print(f"   {st:6s}", " ".join(f"shock {k}: {v}" for k, v in zip(shocks, line)), f"| base {-(b * np.log(b) + (1 - b) * np.log(1 - b)):.4f}")
    p, was = (np.array([v for st in ("top24", "top8", "r16", "qf", "sf", "final") for v in told[0.2, st]], float)[:, k] for k in (0, 1))
    print("   shock 0.2, said/was:", " ".join(f"{p[m].mean():.2f}/{was[m].mean():.2f}({m.sum()})" for m in
          ((p >= lo) & (p < hi) for lo, hi in ((0.02, .1), (.1, .25), (.25, .5), (.5, .75), (.75, .9), (.9, .98)))))
    # Every league on one scale, in Elo points (173.7 a logit), the average Eliteserien club at the site's 1650.
    gap, w, _, u, c = gaps(rows, y, len(rows), parts, s < 9999)
    coef = {r[k]["nat"]: r[k]["coef"] for r in rows if r["season"] == 2026 for k in ("ph", "pa")}
    level = {n: w[2] * v + c[n] for n, v in coef.items()}
    order = sorted(level.items(), key=lambda i: -i[1])
    print("\nweights", w.round(3), "| the average club of each top division, Eliteserien 1650:")
    print("  ", ", ".join(f"{n} {1650 + 173.7 * (v - level['NOR']):.0f}" for n, v in order))
    own = gaps(rows, y, len(rows), SETS["site ratings"], s < 9999)[1][3]
    print(f"   100 site points between two Norwegian clubs are {173.7 * own:.0f} points against Europe; OBOS-ligaen's mean, {1650 - 1382} below, lands on {1650 - (1650 - 1382) / 100 * 173.7 * own:.0f}")


if __name__ == "__main__":
    main()
