"""A strength for every club of this season's CL, EL and ECL, for the page's odds (`simulation/europe.py`). Provisional: from
`europe_odds2_checks.py`'s best model (league width + artificial turf), fitted on every match so far.

    python experiments/improvements/europe_strengths.py out.json

{"asof", "model": {goals, slope, home, shock}, "clubs": {PitchAPI id: {"s": strength in logits, "nat", "turf": more at home}},
"played": {PitchAPI match id: [home, away] expected goals before kick-off}, "eve": {"model", "turf", "s": {match id: the two
clubs' strengths before it}}}. `played` is this season's matches as they stood: the
weights and the goals model from the seasons before, each club's own correction from the matches before that one. The goals model
(two Poissons from the strength gap) is fitted here; its odds are checked against the ordered logit's.
"""
import json
import sys

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_odds2 as q  # noqa: E402

PARTS = ["coef", "std", "turf"]
KU, KC = 0.2, 0.03          # what the walk-forward picks


def poisson_fit(gap, home, hg, ag):
    """goals, slope, home by Newton on two Poissons sharing them."""
    x = np.concatenate([np.stack([np.ones_like(gap), gap, home / 2], 1), np.stack([np.ones_like(gap), -gap, -home / 2], 1)])
    y, w = np.concatenate([hg, ag]).astype(float), np.zeros(3)
    for _ in range(30):
        mu = np.exp(x @ w)
        w += np.linalg.solve(x.T @ (x * mu[:, None]), x.T @ (y - mu))
    return w


def before(known, x, y, season=2026):
    """This season's matches priced with nothing from the match or after it: (known's index, home goals, away goals, the two
    clubs' strengths), the goals model and what turf adds."""
    old = np.array([r["season"] < season for r in known])
    w = e.fit(x[old], y[old])
    z = x @ w[1:]
    home = np.array([r["home"] for r in known])
    levels = []
    gap = z + q.online(known, z, w[0], KU, KC, 0.0, levels=levels) - w[1] * home
    own = [[w[2] * r[k]["coef"] + w[3] * r[k]["std"] + level for k, level in zip(("ph", "pa"), pair)] for r, pair in zip(known, levels)]
    assert np.allclose([h - a for h, a in own] + w[4] * x[:, 3], gap)
    fit = old & np.array([r["season"] >= 2021 for r in known])
    hg, ag = (np.array([r[k] for r in known]) for k in ("hg", "ag"))
    goals, slope, edge = poisson_fit(gap[fit], home[fit], hg[fit], ag[fit])
    tilt = slope * gap + edge / 2 * home
    model = dict(goals=round(float(goals), 4), slope=round(float(slope), 4), home=round(float(edge), 4), shock=0.2)
    return [(i, float(np.exp(goals + tilt[i])), float(np.exp(goals - tilt[i])), own[i]) for i in np.flatnonzero(~old)], model, float(w[4])


def main(out):
    sys.stdout.reconfigure(encoding="utf-8")
    from elitetracker.normalize.surfaces import is_grass
    from elitetracker.simulation.europe import match_odds, score_odds
    pitch = json.loads((e.RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    foto = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))
    club = q.join(pitch, foto)
    now, names = {}, {}
    for lid in ("l_0bfbkO", "l_38d9HA", "l_2WZ2tt"):
        for r in pitch["pages"][f"{lid}:2026/2027"]:
            for i in (2, 3):
                now[r[i]], names[r[i]] = club[r[i]], r[i + 2]
    # Every club asked about once, on the day after the last league round, in a match that is not played.
    real = q.load
    fake = [dict(id=f"ask{i}", utc="2027-01-19T12:00:00Z", h=f, a=f, hn=names[p], an=names[p], hg=0, ag=0, comp="ask", season=2026,
                 country=None, neutral=True, xg=None) for i, (p, f) in enumerate(now.items())]

    def with_fake():
        matches, coef, skipped = real()
        return matches + fake, coef, skipped
    q.load = with_fake
    rows, unknown, *_ = q.build()
    q.start(rows)
    rows, y = q.R["rows"], q.R["y"]
    ask = np.array([r["comp"] == "ask" for r in rows])
    x = np.stack([np.array([r["home"] for r in rows])] + [q.column(rows, p) for p in PARTS], 1)
    w = e.fit(x[~ask], y[~ask])
    known = [r for r, a in zip(rows, ask) if not a]
    z = x[~ask] @ w[1:]
    extra, u, c = q.online(known, z, w[0], KU, KC, 0.0, tables=True)
    gap = z + extra - w[1] * x[~ask][:, 0]
    recent = np.array([r["season"] >= 2021 for r in known])
    home = np.array([r["home"] for r in known])
    hg, ag = (np.array([r[k] for r in known]) for k in ("hg", "ag"))
    goals, slope, edge = poisson_fit(gap[recent], home[recent], hg[recent], ag[recent])
    model = dict(goals=round(float(goals), 4), slope=round(float(slope), 4), home=round(float(edge), 4), shock=0.2)
    p = np.array([match_odds(g, h, model) for g, h in zip(gap[recent], home[recent])])
    ll = -np.log(p[np.arange(len(p)), y[~ask][recent]]).mean()
    logit = e.probs(np.array([w[0], 1.0]), (z + extra)[recent][:, None])
    print("goals model", model, "| log loss", round(ll, 4), "| ordered logit", round(float(e.score(logit, y[~ask][recent]).mean()), 4),
          "| draws said", round(p[:, 1].mean(), 3), "were", round(np.mean(y[~ask][recent] == 1), 3))
    back = {f: p for p, f in now.items()}
    clubs = {}
    for r in (r for r, a in zip(rows, ask) if a):
        s = w[2] * r["ph"]["coef"] + w[3] * r["ph"]["std"] + u[r["h"]] + c[r["ph"]["nat"]]
        clubs[back[r["h"]]] = {"s": round(float(s), 4), "nat": r["ph"]["nat"]}
        if r["ph"]["nat"] == "NOR" and not is_grass(r["h"], "2027-01-19"):
            clubs[back[r["h"]]]["turf"] = round(float(w[4]), 4)
    middle = float(np.mean([v["s"] for v in clubs.values()]))
    for v in clubs.values():
        v["s"] = round(v["s"] - middle, 4)
    ids = {(r[1][:10], club[r[2]], club[r[3]]): r[0] for lid in ("l_0bfbkO", "l_38d9HA", "l_2WZ2tt") for r in pitch["pages"][f"{lid}:2026/2027"]}
    played, lls, flat = {}, [], []
    rows, then, turf = before(known, x[~ask], y[~ask])
    eve = {"model": then, "turf": round(turf, 4), "s": {}}
    base = np.bincount(y[~ask][recent], minlength=3) / recent.sum()
    for i, a, b, own in rows:
        r = known[i]
        if mid := ids.get((r["utc"][:10], r["h"], r["a"])):
            played[mid] = [round(a, 3), round(b, 3)]
            eve["s"][mid] = [round(float(v) - middle, 4) for v in own]
            lls.append(-np.log(score_odds(a, b)[r["y"]]))
            flat.append(-np.log(base[r["y"]]))
    print("played", len(played), "of", sum(len([1 for r in pitch["pages"][f"{lid}:2026/2027"] if r[8] == "finished"]) for lid in ("l_0bfbkO", "l_38d9HA", "l_2WZ2tt")),
          "| log loss", round(float(np.mean(lls)), 4), "| flat", round(float(np.mean(flat)), 4))
    print("clubs", len(clubs), "of", len(now), "| without:", [names[p] for p in now if p not in clubs])
    print([(names[p], v["nat"], v["s"]) for p, v in sorted(clubs.items(), key=lambda i: -i[1]["s"])])
    json.dump({"asof": "2026-12-30", "model": model, "clubs": clubs, "played": played, "eve": eve}, open(out, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
