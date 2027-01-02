"""How far is OBOS-ligaen below Eliteserien: as the site's ratings say, or as the filters of Europe's second divisions say? (January 2027)

Goes with `europe_fair.py`. By the filters (`europe_rating.second_forms`, both divisions' league matches) OBOS-ligaen's clubs stand 107 points higher on Europe's list than at the site's own ratings. Seen before this was written; nothing of the cup was.

Ties in the Norwegian cup between a club of each division, 2019 and 2021-2026 (fotmob), which neither has read, and the play-offs between them, which the site's ratings read afterwards. Each tie is foretold from what both said the day before, on the list's scale
(the filters' 0.8 x 257 points a unit), 60 points for the home side. `too little`: how many points more there should have been between the divisions. OBOS-ligaen's clubs go by the filters if that is nearer 0 than by the site's, in the cup; otherwise by what the cup says of it.

    PYTHONPATH=src python experiments/improvements/europe_fair_obos.py CUP.json         # season -> fotmob's matches of league 206 (`europe_results.fetch`)
"""
import json
import sys
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import europe_rating as rt
from elitetracker.sources import europe_results as er

W = {}


def load():
    xg = json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"]
    cut = lambda league: [(s.season, s.matches) for s in pl.load_slices() if s.league == league]
    W["first"] = sorted(er.norwegian(cut("eliteserien"), xg, pl.touches_table()), key=lambda r: (r.day, r.home))
    W["second"] = sorted((replace(r, country="NOR2") for r in er.norwegian(cut("obosligaen"), xg, {})), key=lambda r: (r.day, r.home))


def forms(day):
    before = lambda rows: [r for r in rows if r.day < day]
    top = rt.league_forms(before(W["first"]))
    return {c: form[1][-1] for c, form in top.items()} | rt.second_forms(before(W["first"]), before(W["second"]), top)


def fit(gap, ground, score, scale=400 / np.log(10)):
    """(points missing between the divisions, its standard error)."""
    d = 0.0
    for _ in range(30):
        p = 1 / (1 + np.exp(-(gap + 60 * ground + d) / scale))
        d += (score - p).sum() / (p * (1 - p)).sum() * scale
    return d, scale * np.sqrt(((score - p) ** 2).sum()) / (p * (1 - p)).sum()


def main(path):
    load()
    careers = {c: ([d for d, _ in v.points], [x for _, x in v.points]) for c, v in pl.build_all_careers().items()}
    tier = {(r.season, c): t for t, rows in ((1, W["first"]), (2, W["second"])) for r in rows for c in (r.home, r.away)}
    ties = []
    for season, raw in json.loads(Path(path).read_text(encoding="utf-8")).items():
        ties += [("cup", *r[:5], len(r) > 6 and bool(r[6])) for r in er.parse(raw, True)[0]]                # level after 90 minutes where it went on
    for rows in pl.playoff_played().values():
        ties += [("play-off", m.date, str(m.home_id), str(m.away_id), m.home_goals, m.away_goals, False) for m in rows]
    ties = [t for t in ties if {tier.get((int(t[1][:4]), c)) for c in t[2:4]} == {1, 2}]
    days = sorted({t[1] for t in ties})
    with ProcessPoolExecutor(12, initializer=load) as pool:
        known = dict(zip(days, pool.map(forms, days)))
    site = lambda c, day: careers[c][1][bisect_left(careers[c][0], day) - 1]
    out = []
    for kind, day, home, away, hg, ag, neutral in ties:
        up = tier[int(day[:4]), home] == 1
        a, b = (home, away) if up else (away, home)
        if a not in known[day] or b not in known[day] or careers[b][0][0] >= day:
            continue
        out.append((kind == "cup", site(a, day) - site(b, day), rt.BETA * rt.POINTS_PER_STRENGTH * (known[day][a] - known[day][b]), 0 if neutral else 1 if up else -1,
                    (np.sign(hg - ag) * (1 if up else -1) + 1) / 2, int(day[:4]), (hg - ag) * (1 if up else -1)))
    v = np.array(out, float)
    for name, k in (("the cup", v[:, 0] == 1), ("  2019-2022", (v[:, 0] == 1) & (v[:, 5] < 2023)), ("  2023-2026", (v[:, 0] == 1) & (v[:, 5] >= 2023)), ("the play-offs", v[:, 0] == 0)):
        row = v[k]
        print(f"{name}: {len(row)} ties, Eliteserien's club at home in {(row[:, 3] > 0).mean():.0%}, its score {row[:, 4].mean():.3f}, goals {row[:, 6].mean():+.2f}")
        for who, j in (("the site", 1), ("the filters", 2)):
            d, se = fit(row[:, j], row[:, 3], row[:, 4])
            p = 1 / (1 + 10 ** (-(row[:, j] + 60 * row[:, 3]) / 400))
            print(f"    {who}: {row[:, j].mean():.0f} points between the two, too little {d:+.0f} (+-{se:.0f}), squared error {((row[:, 4] - p) ** 2).mean():.4f}")


if __name__ == "__main__":
    main(sys.argv[1])
