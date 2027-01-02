"""Should the leagues' levels in Europe move faster, or start further apart? (January 2027)

`rating_drift.py` found that clubs of the stronger leagues beat the others by some 0.18 goals a match more than expected, in every period since 2015.

Written before any score was seen:
- **The test.** `Q_LEVEL` (what a week may move a league's level) times 1 to 32, and `LEVEL_COEFFICIENT` (how far apart UEFA's coefficients start them) times 1 to 3, through the live run over every
  club in Europe. Log loss of win, draw and loss, two Poissons on the gap before the day, every match in UEFA's competitions, the qualifying too: that is where strong and weak meet. Goals are enough here, so
  every season counts; 2015/16 only warms up.
- **Chosen** on 2016/17-2021/22, **judged** on 2022/23-2026/27, for the ratings (BETA 1). The same for the odds' own run (BETA 0.8), told beside it: both read the constants.
- **Worth proposing** if the choice is below live on the judging seasons for the ratings, the odds' run is not worse there, and the Norwegian odds (both divisions, 2021 on) are not worse. Strict (|t| 2) is told beside it.
- **Checks:** the live constants give the committed standings; what is left of the stronger leagues' surplus is told for the choice.

    PYTHONPATH=src python experiments/improvements/europe_level_speed.py

The live run it starts from is v10.1's: run it on commit 6a1436d. v10.2 changed the levels in the ratings' run.
"""
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import europe_goal_share as g
from elitetracker.model import europe_rating as R

Q, C, EUROPE = R.Q_LEVEL, R.LEVEL_COEFFICIENT, R.europe
SPEEDS, STARTS, LIVE = (1, 2, 4, 8, 16, 32), (1, 1.5, 2, 3), (1, 1)
SHOWN = ("Bayern München", "Arsenal", "Benfica", "Bodø/Glimt", "Viking", "Brann", "Sabah FK")


def losses(whole):
    out = []
    for m in whole.meetings:
        r = m.result
        if r.home_goals is not None:
            k = 0 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 2
            out.append((r.season, "q" not in r.comp, -math.log(g.poisson(m.gap)[k]), r.home_goals - r.away_goals - 2 * R.MU * math.sinh(m.gap / 2)))
    return np.array(out)


def run(knob):
    R.Q_LEVEL, R.LEVEL_COEFFICIENT = Q * knob[0], C * knob[1]
    w, kept = g.W["world"], []
    R.europe = lambda *a, **k: kept.append(EUROPE(*a, **k)) or kept[-1]
    _, _, standing, _ = g.run(g.LIVE)
    R.europe = EUROPE
    whole = kept[0]
    odds = EUROPE(w.results, w.country, w.forms, w.coefficients)
    strong = {r.country for r in w.results if r.comp is None}
    sides = np.array([((w.country.get(m.result.home) in strong) - (w.country.get(m.result.away) in strong)) for m in whole.meetings if m.result.home_goals is not None])
    points = {w.names.get(c, c): R.points(v) for c, v in R.strengths(w.results, w.country, w.home, whole, 1.0).items()}
    return knob, losses(whole), losses(odds)[:, 2], standing, sides, {c: points.get(c) for c in SHOWN}, {n: whole.levels[n] * R.POINTS_PER_STRENGTH for n in ("ENG", "NOR", "SWE", "MLT")}


def main():
    began, say = time.time(), g.say
    with ProcessPoolExecutor(5, initializer=g.load) as pool:
        got = {k: v for k, *v in pool.map(run, [(q, c) for q in SPEEDS for c in STARTS])}
        rows, _, standing, sides, _, _ = got[LIVE]
        held = json.loads((g.DATA / "europe_ratings.json").read_text(encoding="utf-8"))["standing"]
        print("standing against the committed file:", max(abs(standing[d][0].get(c, 9) - v) for d in held for c, v in held[d][0].items()))
        season, proper = rows[:, 0], rows[:, 1] == 1
        sets = {"chosen": (season >= 2016) & (season <= 2021), "judged": season >= 2022, "judged, proper": (season >= 2022) & proper, "judged, qualifying": (season >= 2022) & ~proper}
        print({n: int(m.sum()) for n, m in sets.items()})
        rating, odds = {k: v[0][:, 2] for k, v in got.items()}, {k: v[1] for k, v in got.items()}
        print("\nspeed start | ratings: " + " | ".join(sets) + " || the odds' run: chosen | judged")
        for k in got:
            print(f"{k[0]:<5} {k[1]:<5} | " + " | ".join(say(rating[k][m] - rating[LIVE][m]) for m in sets.values()) + " || " + " | ".join(say(odds[k][sets[n]] - odds[LIVE][sets[n]]) for n in ("chosen", "judged")))
        top = min(got, key=lambda k: rating[k][sets["chosen"]].mean())
        other = min(got, key=lambda k: odds[k][sets["chosen"]].mean())
        print("\npicked for the ratings", top, "| for the odds' run", other)
        print("by season, the pick:", {int(a): say(rating[top][season == a] - rating[LIVE][season == a]) for a in range(2016, 2027)})
        for k in dict.fromkeys((LIVE, top, other)):
            left = [(lambda d: f"{d.mean():+.3f} +-{d.std() / len(d) ** .5:.3f}")((got[k][0][:, 3] * sides)[(sides != 0) & (season >= a) & (season <= b)]) for a, b in ((2015, 2018), (2019, 2022), (2023, 2026))]
            print(k, "stronger leagues' surplus, goals:", left, "| levels", {n: round(v) for n, v in got[k][5].items()}, "| clubs", {c: v and round(v) for c, v in got[k][4].items()})
        print(f"{time.time() - began:.0f} s", flush=True)
        tried = list(dict.fromkeys([LIVE, top, other]))
        cards = dict(zip(tried, pool.map(g.norway, [got[k][2] for k in tried])))
        league = {m.match_id: s.league for s in g.pl.load_slices() for m in s.matches}
        for k in tried[1:]:
            for which in ("eliteserien", "obosligaen"):
                print(k, which, "rating's own | published:", " | ".join(say(np.array([a.losses[i] - b.losses[i] for i in b.losses if league[i] == which])) for a, b in zip(cards[k], cards[LIVE])))
    print(f"{time.time() - began:.0f} s")


if __name__ == "__main__":
    main()
