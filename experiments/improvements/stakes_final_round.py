"""Does the run-in's table stakes term (`model.stakes`) overrate sides in the
season's last rounds? (December 2026, owner's question before round 30.)

The term was fitted on rounds 25-30 pooled. Here every run-in match of both
divisions 2016+ is scored with the shipped model and with the stakes term off,
and split by how many matches the sides had left. Per bucket: the paired log
loss (shipped minus no stakes, negative = stakes help), and how the side the
term favours actually did: its point share against what the shipped odds and
the no-stakes odds expected.

    PYTHONPATH=src python experiments/improvements/stakes_final_round.py
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from elitetracker.model.backtest import paired, restrict, shipped_cards
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN
from elitetracker.pipeline import (
    load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table, stakes_table, threat_table,
)


def share(p, home: bool) -> float:
    """Expected point share (win 1, draw 1/3... as 3-1-0 points over 3) of one side."""
    w, d, l = (p.of(HOME_WIN), p.of(DRAW), p.of(AWAY_WIN)) if home else (p.of(AWAY_WIN), p.of(DRAW), p.of(HOME_WIN))
    return w + d / 3.0


def main() -> int:
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    stakes = stakes_table()
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    _, on = shipped_cards(slices, seeds, stakes=stakes, **kw)
    _, off = shipped_cards(slices, seeds, stakes={}, **kw)
    meta = {m.match_id: (s.league, s.season, m) for s in slices for m in s.matches if m.played}
    rounds = {(s.league, s.season): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1) for s in slices}

    def left(mid: str) -> int:
        lg, season, m = meta[mid]
        return rounds[(lg, season)] - (m.round or 0) + 1  # matches left including this one

    buckets = defaultdict(list)
    for mid, gap in stakes.items():
        if mid not in on.predictions or mid not in off.predictions or abs(gap) < 1e-9:
            continue
        r = left(mid)
        key = "last round" if r == 1 else "2nd last" if r == 2 else "3-6 left"
        buckets[key].append(mid)
        buckets["all run-in"].append(mid)
    print(f"{len(stakes)} run-in matches with a stakes gap; scored 2016+, both divisions\n")
    print(f"{'bucket':12} {'n':>4}  {'stakes vs none (t)':>22}   favoured side: points share  actual / shipped / no stakes  (t vs shipped)")
    for key in ("3-6 left", "2nd last", "last round", "all run-in"):
        ids = buckets[key]
        n, diff, t = paired(restrict(on, set(ids)), restrict(off, set(ids)))
        act, exp_on, exp_off = [], [], []
        for mid in ids:
            gap = stakes[mid]
            home = gap > 0  # the side with more pressure
            p_on, outcome = on.predictions[mid]
            p_off = off.predictions[mid][0]
            pts = (1.0 if outcome == (HOME_WIN if home else AWAY_WIN) else 1 / 3 if outcome == DRAW else 0.0)
            act.append(pts)
            exp_on.append(share(p_on, home))
            exp_off.append(share(p_off, home))
        res = np.array(act) - np.array(exp_on)
        tt = res.mean() / (res.std(ddof=1) / math.sqrt(len(res)))
        print(f"{key:12} {n:4}  {diff:+.5f} ({t:+.2f})   {np.mean(act):.3f} / {np.mean(exp_on):.3f} / {np.mean(exp_off):.3f}  ({tt:+.2f})")

    # The last round by the size of the gap.
    print("\nlast round by |P_home - P_away|:")
    for lo, hi in ((0.0, 0.3), (0.3, 0.7), (0.7, 1.01)):
        ids = [m for m in buckets["last round"] if lo <= abs(stakes[m]) < hi]
        if len(ids) < 5:
            continue
        n, diff, t = paired(restrict(on, set(ids)), restrict(off, set(ids)))
        act = [1.0 if on.predictions[m][1] == (HOME_WIN if stakes[m] > 0 else AWAY_WIN) else
               (1 / 3 if on.predictions[m][1] == DRAW else 0.0) for m in ids]
        exp_on = [share(on.predictions[m][0], stakes[m] > 0) for m in ids]
        exp_off = [share(off.predictions[m][0], stakes[m] > 0) for m in ids]
        print(f"  {lo:.1f}-{hi:.1f}: n {n:3}  stakes vs none {diff:+.5f} (t {t:+.2f})  favoured side "
              f"{np.mean(act):.3f} / {np.mean(exp_on):.3f} / {np.mean(exp_off):.3f}")
    return 0




def scaled() -> None:
    """The stakes gap scaled by k in the last round (and, separately, the
    second last) only: which k fits the results, and which the closing line?"""
    from elitetracker.model import benchmark

    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    stakes = stakes_table()
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    meta = {m.match_id: (s.league, s.season, m) for s in slices for m in s.matches if m.played}
    rounds = {(s.league, s.season): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1) for s in slices}
    left = {mid: rounds[meta[mid][:2]] - (meta[mid][2].round or 0) + 1 for mid in stakes if mid in meta}
    prices = benchmark.load_prices()
    for which, r_left in (("last round", 1), ("2nd last", 2)):
        ids = {m for m, r in left.items() if r == r_left and abs(stakes[m]) > 1e-9}
        base = None
        print(f"\n{which}: {len(ids)} matches with a gap ({sum(m in prices for m in ids)} with closing odds)")
        for k in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0):
            st = {m: (g * k if m in ids else g) for m, g in stakes.items()}
            _, card = shipped_cards(slices, seeds, stakes=st, **kw)
            card = restrict(card, ids)
            if base is None:
                base = card
            n, diff, t = paired(card, base)
            # Distance to the closing line's fair odds (power de-vig) on the matches it priced.
            close = [m for m in card.predictions if m in prices]
            gapc = np.mean([abs(card.predictions[m][0].of(HOME_WIN) - benchmark.devig(prices[m], "power")[0])
                            for m in close])
            fav = np.mean([share(card.predictions[m][0], stakes[m] > 0) for m in close])
            fav_mkt = np.mean([(lambda f: (f[0] + f[1] / 3) if stakes[m] > 0 else (f[2] + f[1] / 3))(
                benchmark.devig(prices[m], "power")) for m in close])
            print(f"  k {k:.1f}: log loss {card.log_loss:.5f} (vs k 0: {diff:+.5f}, t {t:+.2f}); favoured side's "
                  f"expected share {fav:.3f}, closing line {fav_mkt:.3f}; mean |home win - close| {gapc:.4f}")


if __name__ == "__main__":
    import sys
    if "--scaled" in sys.argv:
        scaled()
    else:
        raise SystemExit(main())
