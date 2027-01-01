"""The corrections taught abroad (`tuned.py`) on top of v10.0's published odds. Protocol: v10.md, "Before the release". No odds of a bookmaker.

    PYTHONPATH=src python experiments/improvements/ml/v10_on_top.py base      # project environment: v10.0's odds, out/ml/v10_base.npz
    PYTHONPATH=src python experiments/improvements/ml/v10_on_top.py           # the scores
"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import learn as L  # noqa: E402

OUT = Path("experiments/improvements/out/ml/v10_base.npz")


def make(out_path=OUT, box=True):
    import base
    from elitetracker import pipeline as p
    from elitetracker.model.backtest import shipped_cards
    goals = {}
    _, card = shipped_cards(p.load_slices(), {t: s.rating for t, s in p.seed_ratings().items()}, score_from_season=2016, shots=p.shot_table(), values=p.market_values(), stakes=p.prediction_shifts(),
                            playoffs=p.playoff_played(), reds=p.red_table(), threat=p.threat_table(), counts=p.shot_count_table(), box_gaps=p.box_gap_table() if box else {},
                            europe=p.europe_events(), goals=goals)
    ids = L.load()["id"].tolist()
    has = np.array([i in goals for i in ids])
    q = np.array([[getattr(card.predictions[i][0], k) for k in ("home_win", "draw", "away_win")] for i in ids if i in goals])
    total = np.array([sum(goals[i]) for i in ids if i in goals])
    d, slope = base.implied(q, total)
    out = {}
    for k, v in (("", q), ("_total", total), ("_diff", d), ("_slope", slope)):
        out["shipped" + k] = np.full((len(ids), *v.shape[1:]), np.nan)
        out["shipped" + k][has] = v
    np.savez(out_path, **out)
    print(has.sum(), "of", len(ids), "matches")


def score():
    import tuned
    N = tuned.norway()
    z = np.load(OUT)
    k = ~np.isnan(N["shipped_diff"]) & ~np.isnan(z["shipped_diff"]) & N["right"] & (N["season"] >= 2023)
    dv = L.ll(z["shipped"][k], N["y"][k]) - L.ll(N["shipped"][k], N["y"][k])
    print(f"v10.0 against v9.1 here, 2023-2026: {k.sum()} matches, {dv.mean():+.4f}")
    N |= {n: z[n] for n in z.files}
    tuned.norway, tuned.ARMS = lambda: N, {"shipped": "v10.0"}
    tuned.correct("shipped")


if __name__ == "__main__":
    if sys.argv[1:] == ["base"]:
        make()
        make(OUT.with_name("v10_nobox.npz"), False)
    else:
        score()
