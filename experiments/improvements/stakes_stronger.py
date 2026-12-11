"""A stronger, and a steeper, table-stakes term head to head with the shipped
one (December 2026, owner's request after `stakes_possible.py`).

The shipped pressure is P = exp(-max(0, d - 1) / (tau r)), tau 0.8, at 30 Elo
and 0.05 on the goals model per unit of P_home - P_away. Here

    P = exp(-max(0, d - 1) / (tau r^a))

over tau (lower: steeper in the distance) and a (below 1: lower when many
matches are left), the gap scaled by k (Elo and goals model together, so k 2
is 60 Elo and 0.10), each against the shipped term (k 1, tau 0.8, a 1): all
2016+, the run-in, the last two rounds and 3+ left, and a walk-forward over
the whole grid (picked on the seasons before, 2019+).

    PYTHONPATH=src python experiments/improvements/stakes_stronger.py
"""
from __future__ import annotations

import itertools
import math

import numpy as np

from elitetracker.model import stakes as S
from elitetracker.model.backtest import paired, restrict, shipped_cards
from elitetracker.pipeline import (load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table,
                                   stakes_lines, threat_table)

TAUS = (0.3, 0.5, 0.8)
POWERS = (1.0, 0.5)
KS = (1.0, 1.5, 2.0, 2.5, 3.0)


def gaps(slices, tau: float, a: float) -> dict[str, float]:
    shipped = S.pressure
    S.pressure = lambda d, left, tau_=tau: math.exp(-max(0, d - 1) / (tau * max(left, 1) ** a))
    try:
        out: dict[str, float] = {}
        for s in slices:
            out.update(S.season_gaps(s.matches, stakes_lines(s.league, s.season, s.matches)))
        return out
    finally:
        S.pressure = shipped


def main() -> None:
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    meta = {m.match_id: (s.league, s.season, m) for s in slices for m in s.matches if m.played}
    rounds = {(s.league, s.season): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1)
              for s in slices}
    base_gaps = gaps(slices, 0.8, 1.0)
    _, base = shipped_cards(slices, seeds, stakes=base_gaps, **kw)
    run_in = {m for m, g in base_gaps.items() if m in base.losses}
    left = {m: rounds[meta[m][:2]] - (meta[m][2].round or 0) + 1 for m in run_in}
    last2 = {m for m in run_in if left[m] <= 2}
    early = run_in - last2
    print(f"run-in {len(run_in)} matches (last two rounds {len(last2)}, 3+ left {len(early)}); "
          f"each against the shipped term (k 1, tau 0.8, a 1), negative = better\n")
    cards = {}
    for tau, a in itertools.product(TAUS, POWERS):
        g = gaps(slices, tau, a)
        for k in KS:
            if (tau, a, k) == (0.8, 1.0, 1.0):
                cards[tau, a, k] = base
                continue
            _, card = shipped_cards(slices, seeds, stakes={m: k * v for m, v in g.items()}, **kw)
            cards[tau, a, k] = card
            al = paired(card, base)
            ri = set(card.losses) & (run_in | {m for m, v in g.items() if abs(v) > 1e-9})
            r = paired(restrict(card, ri), restrict(base, ri))
            l2 = paired(restrict(card, last2), restrict(base, last2))
            e = paired(restrict(card, early), restrict(base, early))
            br = paired(card, base, "brier")
            print(f"  tau {tau} a {a} k {k}: all {al[1]:+.5f} (t {al[2]:+.2f}, Brier t {br[2]:+.2f})  run-in "
                  f"{r[1]:+.5f} (t {r[2]:+.2f})  last two {l2[1]:+.5f} (t {l2[2]:+.2f})  3+ left {e[1]:+.5f} "
                  f"(t {e[2]:+.2f})", flush=True)
    seasons = sorted({meta[m][1] for m in base.losses})
    by_season = {s_: [m for m in base.losses if meta[m][1] == s_] for s_ in seasons}

    def walk(keys) -> tuple[float, float, list]:
        diffs, picks = [], []
        for s_ in seasons:
            if s_ < 2019:
                continue
            past = [m for t in seasons if t < s_ for m in by_season[t]]
            best = min(keys, key=lambda key: sum(cards[key].losses[m] for m in past))
            picks.append(best)
            diffs += [cards[best].losses[m] - base.losses[m] for m in by_season[s_]]
        d = np.array(diffs)
        return d.mean(), d.mean() / (d.std(ddof=1) / math.sqrt(len(d))), picks

    print("\nwalk-forward against the shipped term (2019+):")
    for label, keys in (("strength only (tau 0.8, a 1)", [(0.8, 1.0, k) for k in KS]),
                        ("whole grid", list(cards))):
        mean, t, picks = walk(keys)
        print(f"  {label}: {mean:+.5f} (t {t:+.2f})  picks {picks}")


def fine(tau: float, out_dir: str) -> None:
    """One tau of the finer sweep: a x k, each card's per-match losses saved to
    `out_dir` for `combine` (one process per tau, run side by side)."""
    import json
    from pathlib import Path
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    keys = [(0.8, 1.0, 1.0)] if tau == 0.8 else []
    keys += [(tau, a, k) for a in FINE_POWERS for k in FINE_KS]
    for key in keys:
        g = gaps(slices, key[0], key[1])
        _, card = shipped_cards(slices, seeds, stakes={m: key[2] * v for m, v in g.items()}, **kw)
        Path(out_dir, f"{key[0]}_{key[1]}_{key[2]}.json").write_text(json.dumps(card.losses))
        print("done", key, flush=True)


FINE_TAUS = (0.15, 0.2, 0.3, 0.4)
FINE_POWERS = (0.25, 0.4, 0.5, 0.65)
FINE_KS = (1.5, 1.75, 2.0, 2.25, 2.5)


def combine(out_dir: str) -> None:
    import json
    from pathlib import Path
    slices = load_slices()
    meta = {m.match_id: (s.league, s.season, m) for s in slices for m in s.matches if m.played}
    rounds = {(s.league, s.season): 2 * (len({t for m in s.matches for t in (m.home_id, m.away_id)}) - 1)
              for s in slices}
    cards = {tuple(float(x) for x in f.stem.split("_")): json.loads(f.read_text()) for f in Path(out_dir).glob("*.json")}
    base = cards.pop((0.8, 1.0, 1.0))
    run_in = set(gaps(slices, 0.8, 1.0)) & set(base)
    last2 = {m for m in run_in if rounds[meta[m][:2]] - (meta[m][2].round or 0) + 1 <= 2}

    def vs(losses, ids):
        d = np.array([losses[m] - base[m] for m in ids])
        return d.mean(), d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))

    rows = []
    for key, losses in cards.items():
        ids = list(base)
        a_, t_ = vs(losses, ids)
        rows.append((a_, t_, key, vs(losses, last2), vs(losses, run_in - last2)))
    print("best 12 by log loss against the shipped term (all 2016+):")
    for a_, t_, key, l2, e in sorted(rows)[:12]:
        print(f"  tau {key[0]} a {key[1]} k {key[2]}: {a_:+.5f} (t {t_:+.2f})  last two {l2[0]:+.5f}  3+ left {e[0]:+.5f}")
    print("by knob (mean over the others):")
    for i, name in enumerate(("tau", "a", "k")):
        vals = sorted({k[i] for k in cards})
        print(f"  {name}: " + "  ".join(f"{v}: {np.mean([r[0] for r in rows if r[2][i] == v]):+.5f}" for v in vals))
    seasons = sorted({meta[m][1] for m in base})
    by = {s_: [m for m in base if meta[m][1] == s_] for s_ in seasons}
    diffs, picks = [], []
    for s_ in seasons:
        if s_ < 2019:
            continue
        past = [m for t in seasons if t < s_ for m in by[t]]
        best = min(cards, key=lambda key: sum(cards[key][m] for m in past))
        picks.append(best)
        diffs += [cards[best][m] - base[m] for m in by[s_]]
    d = np.array(diffs)
    print(f"walk-forward over the fine grid (2019+): {d.mean():+.5f} (t {d.mean() / (d.std(ddof=1) / math.sqrt(len(d))):+.2f})"
          f"  picks {picks}")


if __name__ == "__main__":
    import sys
    if "--fine" in sys.argv:
        fine(float(sys.argv[2]), sys.argv[3])
    elif "--combine" in sys.argv:
        combine(sys.argv[2])
    else:
        main()
