"""Value bets in the run-in under v8.0's and v8.1's table stakes (December
2026, owner's question): the bets the model would have placed (edge >= 6 %
at Norsk Tipping's fitted prices, the value test's rule) in the last two
rounds and earlier in the run-in, by whether the bet backed the side under
more pressure. Matches are grouped by v8.0's pressure gap for both versions.

    PYTHONPATH=src python experiments/improvements/stakes_value_bets.py
"""
from __future__ import annotations

import math

import numpy as np

from elitetracker.model import benchmark
from elitetracker.model.backtest import shipped_cards
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN
from elitetracker.pipeline import (load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table,
                                   stakes_table, threat_table)
from stakes_stronger import gaps

MIN_EDGE = 0.06
K = (HOME_WIN, DRAW, AWAY_WIN)


def main() -> None:
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    old_gaps = gaps(slices, 0.8, 1.0)
    # pricing now multiplies by v8.1's 60 Elo and 0.10: half of v8.0's gap is v8.0's 30 and 0.05.
    _, old = shipped_cards(slices, seeds, stakes={m: 0.5 * g for m, g in old_gaps.items()}, **kw)
    _, new = shipped_cards(slices, seeds, stakes=stakes_table(), **kw)
    prices = benchmark.load_prices()
    shape = benchmark.norsk_tipping_shape(benchmark.load_norsk_tipping(), prices, benchmark.load_books())
    nt = benchmark.reprice(prices, shape["fit"])
    meta = {m.match_id: (s, m) for s in slices for m in s.matches if m.played}
    rounds = {id(s): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1) for s in slices}

    def bets(card, ids):
        rows = []
        for mid in ids:
            p, out = card.predictions[mid]
            g = old_gaps[mid]
            for i, k in enumerate(K):
                if p.of(k) * nt[mid][i] - 1 < MIN_EDGE:
                    continue
                side = ("draw" if k == DRAW else "with pressure" if (k == HOME_WIN) == (g > 0) else "against pressure")
                rows.append((side, nt[mid][i] - 1 if out == k else -1.0))
        return rows

    ids = [m for m in old_gaps if m in old.predictions and m in new.predictions and m in nt]
    for label, test in (("last two rounds", lambda r: r <= 2), ("3-6 left", lambda r: r > 2)):
        print(f"\n{label}:")
        for big in (True, False):
            pick = [m for m in ids if test(rounds[id(meta[m][0])] - (meta[m][1].round or 0) + 1)
                    and (abs(old_gaps[m]) >= 0.5) == big]
            print(f"  {'pressure gap >= 0.5' if big else 'pressure gap < 0.5'} ({len(pick)} matches)")
            for side in ("with pressure", "draw", "against pressure", "all"):
                cells = []
                for name, card in (("v8.0", old), ("v8.1", new)):
                    x = np.array([r for s_, r in bets(card, pick) if side == "all" or s_ == side])
                    if len(x) > 1:
                        cells.append(f"{name} {len(x):3} bets {100 * x.mean():+6.1f}% ({x.sum():+6.1f} u, "
                                     f"t {x.mean() / (x.std(ddof=1) / math.sqrt(len(x))) if x.std() else 0:+.2f})")
                    else:
                        cells.append(f"{name} {len(x):3} bets")
                print(f"    {side:17} " + "   ".join(cells))


if __name__ == "__main__":
    main()
