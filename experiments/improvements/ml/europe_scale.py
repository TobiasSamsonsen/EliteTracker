"""The scale every club in Europe is shown on, from the live code. Protocol: v10.md, "The scale".

    PYTHONPATH=src python experiments/improvements/ml/europe_scale.py
"""
import json
from bisect import bisect_left
from pathlib import Path

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import europe_rating as rating
from elitetracker.sources import europe_results as live

ROOT = Path("data/normalized")
W = {}


def start():
    history, now = live._read(live.HISTORY_PATH), live._read(live.RESULTS_PATH)
    slices = [(s.season, s.matches) for s in pl.load_slices(ROOT) if s.league == "eliteserien"]
    results = sorted([*live.results_of(history), *live.results_of(now), *live.norwegian(slices, json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"], pl.touches_table(ROOT))], key=lambda r: (r.day, r.home))
    clubs = history["clubs"] | now["clubs"]
    W.update(results=results, country={c: v[1] for c, v in clubs.items() if v[1]} | {c: "NOR" for r in results if r.country == "NOR" for c in (r.home, r.away)},
             coef=history["coefficients"], names={c: v[0] for c, v in clubs.items()}, days=[r.day for r in results],
             members={y: {t for m in ms for t in (str(m.home_id), str(m.away_id))} for y, ms in slices})


def careers():
    return {c: ([d for d, _ in v.points], [r for _, r in v.points]) for c, v in pl.build_all_careers(ROOT).items()}


def model(results):
    forms = rating.league_forms(results)
    found = rating.europe(results, W["country"], forms, W["coef"])
    return forms, found, rating.strengths(results, W["country"], forms, found)


def eve(held, forms, full=0.0):
    """The page as it stood on the eve of each of the Norwegian clubs' matches: (points between the clubs with ours at the site's rating,
    the same with ours by their strength, home or away, score, year), `full` more of each lead at home counted. One pass: the filter's state before each day is what the page had."""
    states, update = [], rating._update
    abroad = [r for r in W["results"] if r.comp]
    clubs = sorted({c for r in abroad for c in (r.home, r.away)})
    at = {c: i for i, c in enumerate(clubs)}
    level = {n: len(clubs) + i for i, n in enumerate(sorted({W["country"].get(c, "?") for c in clubs}))}
    rating._update = lambda x, *rest: (states.append(x.copy()), update(x, *rest))[1]
    try:
        rating.europe(W["results"], W["country"], forms, W["coef"])
    finally:
        rating._update = update
    out = []
    for day, x in zip(sorted({r.day for r in abroad}), states, strict=True):
        if day < "2019-06-01":
            continue

        def strength(c):
            n = bisect_left(forms[c][0], day) if c in forms else 0
            return x[level[W["country"].get(c, "?")]] + (x[at[c]] if c in at else 0.0) + (rating.BETA + full) * (forms[c][1][n - 1] if n else rating.E_TOP)
        ours = {c: held[c][1][bisect_left(held[c][0], day) - 1] for c in W["members"][int(day[:4])] if c in held and held[c][0][0] < day}
        zero = np.mean(list(ours.values())) - rating.POINTS_PER_STRENGTH * np.mean([strength(c) for c in ours])
        for r in (r for r in abroad if r.day == day and "NOR" in (W["country"].get(r.home), W["country"].get(r.away))):
            s = 1 if W["country"].get(r.home) == "NOR" else -1
            mine, other = (r.home, r.away)[::s]
            if mine in ours:
                far = zero + rating.POINTS_PER_STRENGTH * strength(other)
                out.append((ours[mine] - far, zero + rating.POINTS_PER_STRENGTH * strength(mine) - far, 0 if r.neutral else s,
                            (np.sign(r.home_goals - r.away_goals) * s + 1) / 2, int(day[:4]), ours[mine] - np.mean(list(ours.values()))))
    return out


def fit(x, y, edge, scale=400 / np.log(10)):
    """(points a unit of x is worth, points for the home edge, its standard error) by logistic regression on the score."""
    X, w = np.c_[x, edge], np.zeros(2)
    for _ in range(30):
        p = 1 / (1 + np.exp(-X @ w))
        H = (X * (p * (1 - p))[:, None]).T @ X
        w += np.linalg.solve(H, X.T @ (y - p))
    p = 1 / (1 + np.exp(-X @ w))
    e = X * (y - p)[:, None]
    return w * scale, np.sqrt(np.diag(np.linalg.solve(H, e.T @ e) @ np.linalg.inv(H))) * scale


def main():
    start()
    forms, found, strength = model(W["results"])
    rows = [(r, g) for r, g in found.gaps if r.season >= 2018]
    edge = np.array([0.0 if r.neutral else 1.0 for r, _ in rows])
    x, y = np.array([g for _, g in rows]) - rating.E_EDGE * edge, np.array([(np.sign(r.home_goals - r.away_goals) + 1) / 2 for r, _ in rows])
    w, se = fit(x, y, edge)
    print(f"{len(rows)} European matches from 2018/19: a unit of strength is worth {w[0]:.0f} points (+-{se[0]:.0f}), the home side {w[1]:.0f}")
    for lab, k in (("2018/19-2022/23", np.array([r.season < 2023 for r, _ in rows])), ("2023/24 on", np.array([r.season >= 2023 for r, _ in rows]))):
        print(f"  {lab}: {fit(x[k], y[k], edge[k])[0][0]:.0f}")
    held = careers()
    ours = {c: held[c][1][-1] for c in W["members"][2026]}
    shown = rating.on_the_scale(strength, ours)
    order = sorted(shown, key=lambda c: -shown[c])
    v = np.array([shown[c] for c in order])
    print("best:", ", ".join(f"{W['names'].get(c, c)} {shown[c]:.0f}" for c in order[:12]))
    print(f"{len(v)} clubs, above 2000: {(v > 2000).sum()}, median {np.median(v):.0f}, lowest {v[-1]:.0f}; Eliteserien {np.mean(list(ours.values())):.0f}")
    print("Norwegian clubs, shown and by their strength alone:", ", ".join(f"{W['names'].get(c, c)} {shown[c]:.0f}/{np.mean(list(ours.values())) + rating.POINTS_PER_STRENGTH * (strength[c] - np.mean([strength[o] for o in ours])):.0f} (#{order.index(c) + 1})" for c in order if c in ours))
    lands = {}
    for c in shown:
        lands.setdefault(W["country"][c], []).append(shown[c])
    print("leagues:", ", ".join(f"{n} {np.mean(r):.0f}" for n, r in sorted(lands.items(), key=lambda t: -np.mean(t[1])) if n not in ("AND", "GIB", "KOS", "MLT", "SMR")))
    lead_of = lambda c, day: forms[c][1][n - 1] if c in forms and (n := bisect_left(forms[c][0], day)) else rating.E_TOP
    more = x + (1 - rating.BETA) * np.array([lead_of(r.home, r.day) - lead_of(r.away, r.day) for r, _ in rows])
    for name, v in (("a lead at home counted 0.8", x), ("counted in full", more)):
        p = 1 / (1 + 10 ** (-(rating.POINTS_PER_STRENGTH * v + w[1] * edge) / 400))
        ww, ss = fit(rating.POINTS_PER_STRENGTH * v, y, edge)
        print(f"every European match, {name}: 100 points worth {100 * ww[0]:.0f} (+-{100 * ss[0]:.0f}), squared error {((y - p) ** 2).mean():.4f}")
    full = {c: s + (1 - rating.BETA) * forms[c][1][-1] if c in forms else s for c, s in strength.items()}
    shown = rating.on_the_scale(full, ours)
    order = sorted(shown, key=lambda c: -shown[c])
    v = np.array([shown[c] for c in order])
    print("counted in full, best:", ", ".join(f"{W['names'].get(c, c)} {shown[c]:.0f}" for c in order[:12]), f"; above 2000: {(v > 2000).sum()}, lowest {v[-1]:.0f}; Norwegian places", [order.index(c) + 1 for c in order if c in ours][:7])
    equal = np.array(eve(held, forms, 1 - rating.BETA)).T
    site, own, side, score, year, lead = np.array(eve(held, forms)).T
    for name, gap in (("the site's rating", site), ("their strength", own), ("the site's rating, a lead over the league counted 0.8", site - 0.2 * lead), ("the site's rating, every club's lead in full", equal[0])):
        for lab, k in (("all", year > 0), ("2019-2022", year < 2023), ("2023 on", year >= 2023)):
            p = 1 / (1 + 10 ** (-(gap[k] + w[1] * side[k]) / 400))
            d, y = score[k] - p, score[k]
            ww, ss = fit(gap[k], y, side[k])
            print(f"Norwegian clubs by {name}, {lab}: {k.sum()} matches, score {y.mean():.3f}, left over {d.mean():+.3f} (t {d.mean() / d.std() * len(d) ** .5:+.1f}), squared error {(d ** 2).mean():.4f}; 100 points worth {100 * ww[0]:.0f} (+-{100 * ss[0]:.0f})")


if __name__ == "__main__":
    main()
