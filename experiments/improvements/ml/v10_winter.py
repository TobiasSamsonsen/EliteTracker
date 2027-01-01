"""Does a club's recent play survive the winter? Protocol: v10.md, "Does a form survive the winter?". Taught and chosen abroad.

    PYTHONPATH=src python experiments/improvements/ml/v10_winter.py
"""
from collections import defaultdict
from itertools import groupby

import numpy as np

import learn as L
import plain_terms as pt
import recheck as R
import tuned as t
from v10_shot_form import load

K, SHORT, LONG, MEAN, FACTORS = 1.5, .5 ** (1 / 3), .5 ** (1 / 50), .5 ** (1 / 300), (0, .1, .2, .4, .8)


def forms(matches, counts, winter):
    """`plain_box.forms` with the last matches' own factor after a winter -> id: form gap, and the matches of this season behind the less tried club."""
    out, nth, club, home, seen, season = {}, {}, defaultdict(lambda: [0.0] * 4), 0.0, 0.0, None
    for day, same in groupby(matches, key=lambda m: m[0]):
        same = list(same)
        if same[0][1] != season:
            season, played = same[0][1], defaultdict(int)
            for c in club.values():
                c[:] = [c[0] * winter, c[1] * winter, c[2] * .8, c[3] * .8]
        for _, _, i, h, a in same:
            f = [club[q][0] / (club[q][1] + K) if club[q][1] >= .5 else np.nan for q in (h, a)]
            out[i], nth[i] = f[0] - f[1], min(played[h], played[a])
        for _, _, i, h, a in same:
            got = counts.get(i)
            new = {h: [0.0] * 4, a: [0.0] * 4}
            home, seen = home * MEAN, seen * MEAN
            if got is not None:
                edge, more = (home / seen if seen else 0.0), (got[0] + 2) / (got[0] + got[1] + 4) - .5
                usual = {q: club[q][2] / (club[q][3] + K) if club[q][3] >= .5 else 0.0 for q in (h, a)}
                new = {h: [more - edge + usual[a], 1.0] * 2, a: [edge - more + usual[h], 1.0] * 2}
                home, seen = home + more, seen + 1
            for q in (h, a):
                c = club[q]
                c[:] = [c[0] * SHORT + new[q][0], c[1] * SHORT + new[q][1], c[2] * LONG + new[q][2], c[3] * LONG + new[q][3]]
                played[q] += 1
    return out, nth


def main():
    for what, league in (("shots", "obosligaen"), ("box_touches", "eliteserien")):
        N, D, abroad, home = load(what, league)
        ids, s, good = D["id"].tolist(), D["season"], (D["season"] >= 2021) & D["has"].astype(bool) & ~np.isnan(D["base_diff"])
        r, w = np.full(len(ids), np.nan), np.full(len(ids), np.nan)
        r[good], w[good] = L.looks(D, np.nonzero(good)[0], "base")
        X, fits, errs = {}, {}, {}
        for f in FACTORS:
            x, n = {}, {}
            for rows, counts in abroad.values():
                a, b = forms(rows, counts, f)
                x |= a
                n |= b
            X[f], nth = np.array([x.get(i, np.nan) for i in ids]), np.array([n.get(i, -1) for i in ids])
            fits[f] = pt.coefficient(D, X[f], 10 ** 9, good & (s <= 2024))
            c, a, b = fits[f][:3]
            errs[f] = w * (r - np.nan_to_num(c * (X[f] - a - b * D["base_diff"]))) ** 2
        print(f"{what}: the worth of the form as it is (winter 0.8), by this season's matches behind it")
        for lo, hi in ((0, 0), (1, 2), (3, 5), (6, 99)):
            c = pt.coefficient(D, X[.8], 10 ** 9, good & (s > 2021) & (nth >= lo) & (nth <= hi))
            print(f"   {lo}-{hi}: {c[0]:+.2f} (t {c[3]:+.1f}, n {c[4]})")
        early = good & (nth >= 0) & (nth < 6) & (s > 2021)
        for lab, k in (("2022-2024, chosen on", early & (s <= 2024)), ("2025-2026, judged on", early & (s >= 2025))):
            print(f"   first six matches, {lab} (n {k.sum()}): squared error against 0.8: " + ", ".join(f"{f}: {(d := (errs[f] - errs[.8])[k]).mean():+.4f} (t {d.mean() / d.std() * k.sum() ** .5 if d.std() else 0:+.1f})" for f in FACTORS))
        amount = 1 if what == "shots" else .5
        here = {f: forms(*home, f) for f in FACTORS}
        o = (N["obos"] if what == "shots" else ~N["obos"]) & ~np.isnan(N["shipped_diff"]) & (N["season"] >= (2024 if what == "shots" else 2023))
        k = np.nonzero(o & np.array([0 <= here[.8][1].get(i, -1) < 6 for i in N["id"].tolist()]))[0]
        for f in FACTORS:
            c, a, b = fits[f][:3]
            add = np.nan_to_num(amount * c * (np.array([here[f][0].get(i, np.nan) for i in N["id"].tolist()]) - a - b * N["shipped_diff"]))
            print(f"   Norway's first six (decides nothing), winter {f}: n {len(k)} {R.line(t.won(N, 'shipped', add, k), N['day'][k])}", flush=True)


if __name__ == "__main__":
    main()
