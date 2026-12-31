"""The unified rating (`europe_state.py`: every club in Europe on one scale) before every match, league and Europe -> out/ml/europe/unified.npz (project's Python). Research only.

    PYTHONPATH=src python experiments/improvements/ml/export_unified.py FOLDER      # FOLDER holds data/raw/europe_*.json

A match's `gap` is what the rating said before it (home edge in it), `var` how unsure it was; OBOS-ligaen's clubs are in one filter with Eliteserien's. Also who started, for the load features.
"""
import datetime as dt
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
import europe_odds as e  # noqa: E402

ROOT = Path(sys.argv[1])
e.RAW, e.COEF = ROOT / "data/raw", ROOT / "data/raw/uefa_coefficients.json"
import europe_level as lv  # noqa: E402
import europe_state as st  # noqa: E402

OUT = Path("experiments/improvements/out/ml")


def main():
    t0 = time.time(); matches, coef, country = st.load(); ids, raw = lv.our_ids(matches); xg = lv.league_xg(matches, ids, raw)
    all2, no = dict(np.load(OUT / "general/all2.npz")), dict(np.load(OUT / "general/no.npz"))
    told, day0 = [], dt.date(2014, 1, 1).toordinal(); known = st.home(matches, xg=xg, told=told); europe = st.run(matches, coef, country, known)
    club = no["club"]; both = [dict(id=str(i), utc=dt.date.fromordinal(day0 + int(d)).isoformat() + "T12:00:00Z", h=str(club[h]), a=str(club[a]), hg=int(x), ag=int(y), comp=None, season=int(s), country="NO2")
                               for i, d, h, a, x, y, s in zip(no["id"], no["day"], no["h"], no["a"], no["hg"], no["ag"], no["season"])]
    norway = []; st.home(both, xg={str(i): tuple(x) for i, x in zip(no["id"], no["xg"]) if x[0] == x[0]}, told=norway)
    gap = {m["id"]: (g, v) for m, g, v in told} | {m["id"]: (g, v) for m, g, v in norway} | {i: (m, v) for i, m, v in zip(europe["id"].tolist(), europe["m"], europe["v"])}
    lines = json.loads((e.RAW / "europe_lineups.json").read_text(encoding="utf-8")); eleven = {ids[p]: [[q[0] for q in side] for side in v[:2]] for p, v in lines.items() if v and p in ids}
    for f in ("lineups", "lineups_archive"):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            eleven[i] = [[q[0] for q in v[s]["starters"] if q] for s in ("home", "away")]
    people, order = {}, all2["id"].tolist(); X = np.full((len(order), 2, 11), -1, np.int32)
    for k, i in enumerate(order):
        found = eleven.get(i)
        if found and len(found[0]) == 11 and len(found[1]) == 11:
            X[k] = [[people.setdefault(p, len(people)) for p in side] for side in found]
    G = np.array([gap.get(i, (np.nan, np.nan)) for i in order], float)
    np.savez_compressed(OUT / "europe/unified.npz", id=all2["id"], gap=G[:, 0], var=G[:, 1], eleven=X)
    print(f"{len(order)} matches, rated {(~np.isnan(G[:, 0])).sum()}, with both elevens {(X[:, 0, 0] >= 0).sum()}, players {len(people)}, {time.time() - t0:.0f} s")
    gd = all2["hg"] - all2["ag"]; k = ~np.isnan(G[:, 0]) & (all2["season"] >= 2018)
    for lab, g in (("leagues", ~all2["euro"]), ("UEFA proper", all2["euro"] & all2["proper"]), ("UEFA qualifying", all2["euro"] & ~all2["proper"])):
        print(lab, (k & g).sum(), "r of the gap with the goal difference", np.corrcoef(G[k & g, 0], gd[k & g])[0, 1].round(3))


if __name__ == "__main__":
    main()
