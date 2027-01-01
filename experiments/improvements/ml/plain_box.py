"""Box share (the last 8 matches' share of the touches in the box, opponents allowed for) written anew from the site's own data/match_extras.json, one day at a time,
against the column the plain term used. Project environment, after plain_terms.py build. Protocol: plain.md."""
import json
from collections import defaultdict
from itertools import groupby
from pathlib import Path

import numpy as np

from elitetracker.pipeline import load_slices

K, SHORT, LONG, SEASON, MEAN = 1.5, .5 ** (1 / 8), .5 ** (1 / 50), .8, .5 ** (1 / 300)


def forms(matches, touches):
    """match id -> home less away, from the matches of earlier days alone. `matches`: (day, season, id, home, away) in order."""
    out, club, home, seen, season = {}, defaultdict(lambda: [0.0, 0.0, 0.0, 0.0]), 0.0, 0.0, None      # club: sum and weight over 8 matches, over 50
    for day, same in groupby(matches, key=lambda m: m[0]):
        same = list(same)
        if same[0][1] != season:
            season = same[0][1]
            for c in club.values():
                c[:] = [v * SEASON for v in c]
        for _, _, i, h, a in same:
            f = [club[t][0] / (club[t][1] + K) if club[t][1] >= .5 else np.nan for t in (h, a)]
            out[i] = f[0] - f[1]
        for _, _, i, h, a in same:
            if i in touches:
                x, y = touches[i]
                edge = home / seen if seen else 0.0
                more = (x + 2) / (x + y + 4) - .5                                                      # the home side's share beyond half
                usual = {t: club[t][2] / (club[t][3] + K) if club[t][3] >= .5 else 0.0 for t in (h, a)}
                for t, v in ((h, more - edge + usual[a]), (a, -more + edge + usual[h])):
                    c = club[t]
                    c[:] = [c[0] * SHORT + v, c[1] * SHORT + 1, c[2] * LONG + v, c[3] * LONG + 1]
                home, seen = home * MEAN + more, seen * MEAN + 1
            else:                                                                                      # a match without the number still lets the older ones fade
                for t in (h, a):
                    c = club[t]
                    c[:] = [c[0] * SHORT, c[1] * SHORT, c[2] * LONG, c[3] * LONG]
                home, seen = home * MEAN, seen * MEAN
    return out


if __name__ == "__main__":
    rows = sorted((m.date, s.season, m.match_id, m.home, m.away) for s in load_slices() if s.league == "eliteserien" and s.season >= 2021 for m in s.matches)
    extras = json.loads(Path("data/match_extras.json").read_text(encoding="utf-8"))
    touches = {i: b for i, v in extras.get("matches", extras).items() if (b := (v.get("stats") or {}).get("touches_opp_box")) and None not in b}
    f = forms(rows, touches)
    late = min(r[0] for r in rows if r[1] == 2025)
    rng, noisy = np.random.default_rng(0), {i: b for i, b in touches.items()}
    for r in rows:
        if r[0] >= late and r[2] in noisy:
            noisy[r[2]] = rng.integers(0, 60, 2).tolist()
    g = forms(rows, noisy)
    same = lambda i: f[i] == g[i] or (np.isnan(f[i]) and np.isnan(g[i]))
    print("noise in the touches from 2025's first day on: changed up to that day", sum(not same(r[2]) for r in rows if r[0] <= late), "of", sum(r[0] <= late for r in rows), "; after", sum(not same(r[2]) for r in rows if r[0] > late), "of", sum(r[0] > late for r in rows))
    z = np.load("experiments/improvements/out/ml/plain/terms.npz")
    used = dict(zip(z["id"].tolist(), z["X"][:, z["names"].tolist().index("box share")]))
    for T in range(2021, 2027):
        p = np.array([(f[r[2]], used[r[2]]) for r in rows if r[1] == T and r[2] in used])
        both = np.isfinite(p).all(1)
        print(T, "matches", len(p), "known in both", both.sum(), "in one only", (np.isfinite(p[:, 0]) != np.isfinite(p[:, 1])).sum(), "largest difference", abs(np.diff(p[both])).max().round(4) if both.any() else "-", "r", np.corrcoef(p[both].T)[0, 1].round(4) if both.sum() > 2 else "-")
