"""What the one rating should read besides the league matches (January 2027). After `one_number.py`, before it is built.

The site's Elo reads three things the filter of both divisions did not in that test. Written before any score was seen; each against the filter without it, published odds and the rating's own, all seasons and those with xG:
- `playoffs`: the play-off matches, an OBOS-ligaen match between clubs of two divisions. In unless worse by t 1: a real match, and the site has counted them since v6.0.
- `seeds`: the clubs start 2015 from the 2014 tables (the site's ladder, in units of 257 points, doubt 0.35) and not all alike. Scored from 2015. In if better in 2015.
- `value`: a club relegated to OBOS-ligaen is moved part of the way (keeps 0.75 or 0.5) toward its squad's value there, 75 points a unit of log value, as in the Elo. In if better in the odds over OBOS-ligaen's seasons and in both halves of them.
Here the clubs' own rating in Europe comes from a run with all of a lead at home counted and the Norwegian clubs' form from this filter, as it will be on the site.

    PYTHONPATH=src python experiments/improvements/one_number_extras.py
"""
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby

import europe_fair as ef
import numpy as np
import one_number as on

from elitetracker import pipeline as pl
from elitetracker.model import europe_rating as rt
from elitetracker.model.career import relegated_values, team_ids
from elitetracker.sources import europe_results as er

W = ef.W


def filtered(playoffs, seeds, keep):
    """(match -> the gap before it, each club's form after each of its days) from both divisions together."""
    both, gaps, forms, before = rt.Divisions(), {}, {}, {}
    start = {t: s.rating for t, s in pl.seed_ratings().items()}
    xg, touches, post, values = pl.shot_table(), pl.touches_table(), pl.playoff_played(), pl.market_values()
    for season in sorted({s.season for s in W["slices"]}):
        tier = {c: int(s.league == "obosligaen") for s in W["slices"] if s.season == season for m in s.matches for c in team_ids(m)}
        ids, rows = {}, []
        for s in [s for s in W["slices"] if s.season == season]:
            for r in er.norwegian([(season, s.matches)], xg, touches):
                rows.append((r, int(s.league == "obosligaen")))
            ids |= {(m.date, *team_ids(m)): m.match_id for m in s.matches}
        if playoffs:
            rows += [(r, 1) for r in er.norwegian([(season, post.get(season, []))], {}, {}) if r.home in tier and r.away in tier]
        if before:
            both.winter()
        top = np.mean([start[c] for c, t in tier.items() if c in start and not t])
        for c, t in tier.items():
            both.enter(c, t, *(() if before else (0.0, rt.S_START) if not seeds or c not in start else ((start[c] - top) / rt.POINTS_PER_STRENGTH + t * rt.APART, 0.35)))
        if before and keep < 1:
            old = {c: ("eliteserien", "obosligaen")[t] for c, t in before.items()}
            for c, v in relegated_values("obosligaen", [c for c, t in tier.items() if t], old, values.get(season - 1, {})).items():
                i, A, add = both.at[c], np.eye(len(both.x)), np.zeros(len(both.x))
                A[i, i], A[i, 0], add[i] = keep, keep - 1, (1 - keep) * 75 / rt.POINTS_PER_STRENGTH * v
                both.x, both.P = A @ both.x + add, A @ both.P @ A.T
        before = tier
        for day, batch in groupby(sorted(rows, key=lambda p: (p[0].day, p[0].home)), key=lambda p: p[0].day):
            batch = list(batch)
            for r, _ in batch:
                if (key := (day, r.home, r.away)) in ids:
                    gaps[ids[key]] = both.form(r.home) - both.form(r.away)
            both.play(day, batch)
            for r, _ in batch:
                for c in (r.home, r.away):
                    for part, v in zip(forms.setdefault(c, ([], [], [])), (day, both.form(c), both.doubt(c))):
                        part.append(v)
    return gaps, forms


def losses(job):
    """(the rating's own, the published) losses for one set of extras; None: v10.1."""
    if job is None:
        return on.published((None, 0), 2015)[:2]
    gaps, forms = filtered(*job)
    held, rt.BETA, W["forms"] = (rt.BETA, W["forms"]), 1.0, W["forms"] | forms
    own = on.abroad()
    rt.BETA, W["forms"] = held
    sides = {m.match_id: (m.date, *team_ids(m)) for s in W["slices"] for m in s.matches}
    W["gaps"]["built"], W["lead"] = gaps, {i: own(sides[i][1], sides[i][0]) - own(sides[i][2], sides[i][0]) for i in gaps}
    return on.published(("built", 1), 2015)[:2]


def main():
    on.load()
    jobs = [None, (False, False, 1.0), (True, False, 1.0), (False, True, 1.0), (False, False, 0.75), (False, False, 0.5), (True, True, 1.0), (True, True, 0.75), (True, True, 0.5)]
    with ProcessPoolExecutor(5, initializer=on.load) as pool:
        got = dict(zip(jobs, pool.map(losses, jobs)))
    season = {m.match_id: (s.season, s.league == "eliteserien") for s in W["slices"] for m in s.matches}
    ids = list(got[None][1])
    y, top = np.array([season[i][0] for i in ids]), np.array([season[i][1] for i in ids])
    sets = [("xG seasons", (top & (y >= 2021)) | (~top & (y >= 2024))), ("all 2016 on", y >= 2016), ("2015", y == 2015), ("OBOS 2016-20", ~top & (y >= 2016) & (y <= 2020)), ("OBOS 2021-26", ~top & (y >= 2021)), ("Eliteserien 2021-26", top & (y >= 2021))]
    for base, name in ((None, "v10.1"), (jobs[1], "the filter without extras")):
        for which, what in ((1, "published odds"), (0, "the rating's own odds")):
            L = {j: np.array([v[which][i] for i in ids]) for j, v in got.items()}
            print(f"\n== {what}, log loss against {name}: " + ", ".join(f"{n} {k.sum()}" for n, k in sets))
            for j in jobs[1:]:
                if j != base:
                    print(f"  play-offs {'yes' if j[0] else 'no ':<3} seeds {'yes' if j[1] else 'no ':<3} relegated keep {j[2]:<4} | " + " | ".join(f"{n} {ef.say((L[j] - L[base])[k])}" for n, k in sets))


if __name__ == "__main__":
    main()
