"""Which of the model's edges are worth betting at Norsk Tipping's prices?

A full sweep of betting rules on the shipped model (Eliteserien xG seasons,
2021 on, the value test's matches), priced at the close re-cut to Norsk
Tipping's shape (`benchmark.norsk_tipping_shape`, `reprice`), the way the
value test on the site does it. A rule is:

  lam        the model's chance shrunk toward the market's fair chance,
             p = lam * model + (1 - lam) * market (1 = the model alone)
  min_edge   bet only where p * price - 1 is at least this ...
  max_edge   ... and below this
  outcomes   which results may be backed (H, D, A)
  price      the price band backed

One bet per match: the best edge inside the rule. Scored in flat units
(one unit a bet), which is what the selection uses; quarter Kelly is shown
for the picks.

The best rule over all seasons is in-sample by construction, so it is
checked out of sample two ways: walk-forward (pick on the seasons before,
bet the next one, 2022-2026) and leave one season out (pick on the other
five). The picked rule's real Norsk Tipping prices (119 matches) close it.

    PYTHONPATH=src python experiments/improvements/nt_strategy.py
"""
from __future__ import annotations

import itertools
import math
import sys

import numpy as np

from elitetracker.model import benchmark
from elitetracker.model.backtest import restrict, shipped_cards
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN
from elitetracker.pipeline import (
    load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table, stakes_table, threat_table,
)

FROM = 2021
KEYS = (HOME_WIN, DRAW, AWAY_WIN)
LAMS = (1.0, 0.75, 0.5, 0.35, 0.25)
MIN_EDGES = (0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15, 0.20, 0.25, 0.30)
MAX_EDGES = (0.05, 0.10, 0.15, 0.20, 0.30, 0.50, math.inf)
OUTCOMES = {"HDA": (0, 1, 2), "H": (0,), "D": (1,), "A": (2,), "HA": (0, 2), "HD": (0, 1), "DA": (1, 2)}
PRICES = {"any": (1.0, math.inf), "<2.5": (1.0, 2.5), "<4": (1.0, 4.0), "2-7": (2.0, 7.0), ">=2.5": (2.5, math.inf),
          "<7": (1.0, 7.0)}
MIN_BETS_PER_SEASON = 15  # a rule must bet this often on average to be picked


def data():
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    shots = shot_table()
    _, shipped = shipped_cards(slices, seeds, score_from_season=2016, shots=shots, values=market_values(),
                               stakes=stakes_table(), playoffs=playoff_played(), reds=red_table(),
                               threat=threat_table())
    dates = {m.match_id: m.date for s in slices for m in s.matches}
    league = {m.match_id: s.league for s in slices for m in s.matches}
    prices = benchmark.load_prices()
    books = benchmark.load_books()
    nt_real = benchmark.load_norsk_tipping()
    shape = benchmark.norsk_tipping_shape(nt_real, prices, books)
    ids = sorted((m for m in shipped.predictions if m in prices and m in shots and league[m] == "eliteserien"
                  and int(dates[m][:4]) >= FROM), key=lambda m: (dates[m], m))
    card = restrict(shipped, set(ids), "model")
    nt = benchmark.reprice({m: prices[m] for m in ids}, shape["fit"])
    model = np.array([[card.predictions[m][0].of(k) for k in KEYS] for m in ids])
    market = np.array([benchmark.devig(prices[m], "power") for m in ids])
    price = np.array([nt[m] for m in ids])
    won = np.array([[card.predictions[m][1] == k for k in KEYS] for m in ids], dtype=float)
    season = np.array([int(dates[m][:4]) for m in ids])
    real = [i for i, m in enumerate(ids) if m in nt_real]
    real_price = np.array([nt_real[ids[i]] for i in real])
    return ids, model, market, price, won, season, real, real_price, shape


def rules():
    for lam, lo, hi, out, band in itertools.product(LAMS, MIN_EDGES, MAX_EDGES, OUTCOMES, PRICES):
        if hi > lo:
            yield (lam, lo, hi, out, band)


def picks(rule, model, market, price):
    """Per match the outcome backed (-1: no bet) and its edge."""
    lam, lo, hi, out, band = rule
    p = lam * model + (1 - lam) * market
    edge = p * price - 1.0
    pmin, pmax = PRICES[band]
    ok = (edge >= lo) & (edge < hi) & (price >= pmin) & (price < pmax)
    mask = np.zeros(3, dtype=bool)
    mask[list(OUTCOMES[out])] = True
    ok &= mask
    scored = np.where(ok, edge, -np.inf)
    side = scored.argmax(axis=1)
    bet = np.isfinite(scored.max(axis=1))
    return np.where(bet, side, -1), scored.max(axis=1), p


def flat(side, price, won):
    """Flat profit per match (0 where no bet)."""
    rows = np.arange(len(side))
    s = np.clip(side, 0, 2)
    gain = np.where(won[rows, s] > 0, price[rows, s] - 1.0, -1.0)
    return np.where(side >= 0, gain, 0.0)


def summary(profit, side):
    n = int((side >= 0).sum())
    if n < 2:
        return {"bets": n, "units": float(profit.sum()), "roi": float("nan"), "t": float("nan")}
    g = profit[side >= 0]
    return {"bets": n, "units": float(g.sum()), "roi": float(g.mean()), "t": float(g.mean() / (g.std(ddof=1) / math.sqrt(n)))}


def kelly(side, edge, price, won, frac=0.25, cap=0.025):
    bank = peak = 1.0
    dd = staked = prof = 0.0
    for i, s in enumerate(side):
        if s < 0:
            continue
        pr = price[i, s]
        stake = min(cap, frac * edge[i] / (pr - 1.0))
        g = stake * (pr - 1.0) if won[i, s] else -stake
        staked += stake
        prof += g
        bank *= 1 + g
        peak = max(peak, bank)
        dd = max(dd, 1 - bank / peak)
    return {"roi": prof / staked if staked else float("nan"), "bankroll": bank, "drawdown": dd}


def fmt(rule):
    lam, lo, hi, out, band = rule
    return f"lam {lam:.2f} edge {lo:.2f}-{'inf' if math.isinf(hi) else f'{hi:.2f}'} {out:3} price {band}"


def main() -> int:
    ids, model, market, price, won, season, real, real_price, shape = data()
    seasons = sorted(set(season))
    print(f"{len(ids)} matches {seasons[0]}-{seasons[-1]}; NT shape on {shape['n']}, margin {shape['margin']:.4f}")
    family = sys.argv[1] if len(sys.argv) > 1 else "full"
    families = {
        "full": lambda r: True,
        "min_edge": lambda r: r[0] == 1.0 and math.isinf(r[2]) and r[3] == "HDA" and r[4] == "any",
        "edge_band": lambda r: r[0] == 1.0 and r[3] == "HDA" and r[4] == "any",
        "min_edge+outcomes": lambda r: r[0] == 1.0 and math.isinf(r[2]) and r[4] == "any",
        "min_edge+lam": lambda r: math.isinf(r[2]) and r[3] == "HDA" and r[4] == "any",
        "min_edge+price": lambda r: r[0] == 1.0 and math.isinf(r[2]) and r[3] == "HDA",
    }
    all_rules = [r for r in rules() if families[family](r)]
    print(f"family: {family}")
    print(f"{len(all_rules)} rules")
    # Per rule, per season: units and bets (selection works on these).
    units = np.zeros((len(all_rules), len(seasons)))
    bets = np.zeros_like(units)
    profits = []
    sides = []
    for r, rule in enumerate(all_rules):
        side, _, _ = picks(rule, model, market, price)
        profit = flat(side, price, won)
        for j, y in enumerate(seasons):
            sel = season == y
            units[r, j] = profit[sel].sum()
            bets[r, j] = (side[sel] >= 0).sum()
        if r % 4000 == 0:
            print(f"  {r}/{len(all_rules)}", file=sys.stderr)

    def best(train):
        tr = [seasons.index(y) for y in train]
        u = units[:, tr].sum(axis=1)
        b = bets[:, tr].sum(axis=1)
        u = np.where(b >= MIN_BETS_PER_SEASON * len(tr), u, -np.inf)
        return int(u.argmax())

    def show(rule, label):
        side, edge, _ = picks(rule, model, market, price)
        profit = flat(side, price, won)
        s = summary(profit, side)
        k = kelly(side, edge, price, won)
        per = " ".join(f"{y}:{profit[season == y].sum():+.1f}/{int((side[season == y] >= 0).sum())}" for y in seasons)
        print(f"{label:34} {fmt(rule):44} bets {s['bets']:4} flat {s['roi']*100:+5.1f}% (t {s['t']:+.2f}) "
              f"units {s['units']:+6.1f} | kelly {k['roi']*100:+5.1f}% x{k['bankroll']:.2f} dd {k['drawdown']*100:.0f}%")
        print(f"{'':34} by season (units/bets): {per}")

    def oos(label, splits):
        side_all = np.full(len(ids), -1)
        edge_all = np.zeros(len(ids))
        chosen = []
        for train, test in splits:
            rule = all_rules[best(train)]
            chosen.append((test, rule))
            side, edge, _ = picks(rule, model, market, price)
            sel = season == test
            side_all[sel] = side[sel]
            edge_all[sel] = edge[sel]
        profit = flat(side_all, price, won)
        s = summary(profit, side_all)
        k = kelly(side_all, edge_all, price, won)
        print(f"\n== {label} ==")
        for test, rule in chosen:
            sel = season == test
            print(f"  {test}: {fmt(rule):44} -> {profit[sel].sum():+6.1f} units on {int((side_all[sel] >= 0).sum())} bets")
        print(f"  pooled out of sample: {s['bets']} bets, flat {s['roi']*100:+.1f}% (t {s['t']:+.2f}), "
              f"units {s['units']:+.1f}; kelly {k['roi']*100:+.1f}% x{k['bankroll']:.2f} dd {k['drawdown']*100:.0f}%")
        # The site's rule on the same test seasons.
        tests = [t for _, t in splits]
        sel = np.isin(season, tests)
        side, _, _ = picks((1.0, 0.03, math.inf, "HDA", "any"), model, market, price)
        side = np.where(sel, side, -1)
        b = summary(flat(side, price, won), side)
        print(f"  site rule, same seasons: {b['bets']} bets, flat {b['roi']*100:+.1f}% (t {b['t']:+.2f}), units {b['units']:+.1f}")

    if family != "full":
        total = np.where(bets.sum(axis=1) >= MIN_BETS_PER_SEASON * len(seasons), units.sum(axis=1), -np.inf)
        show(all_rules[int(total.argmax())], "in-sample best")
        oos("Walk-forward", [(seasons[:i], seasons[i]) for i in range(1, len(seasons))])
        oos("Leave one season out", [([y for y in seasons if y != t], t) for t in seasons])
        return 0
    print("\n== Reference rules, all seasons (in sample) ==")
    show((1.0, 0.03, math.inf, "HDA", "any"), "site: edge >= 3 %")
    show((1.0, 0.03, 0.15, "HDA", "any"), "site band 3-15 %")
    show((1.0, 0.15, math.inf, "HDA", "any"), "site band >= 15 %")

    print("\n== Best rules over all seasons (in sample: the ceiling, not a result) ==")
    total = np.where(bets.sum(axis=1) >= MIN_BETS_PER_SEASON * len(seasons), units.sum(axis=1), -np.inf)
    for r in np.argsort(-total)[:10]:
        show(all_rules[r], f"#{list(np.argsort(-total)).index(r)+1}")

    # How each knob does on its own: the best rule holding it fixed.
    print("\n== Best in-sample units per knob value ==")
    for k, name in enumerate(("lam", "min_edge", "max_edge", "outcomes", "price")):
        vals = sorted({rule[k] for rule in all_rules}, key=str)
        row = []
        for v in vals:
            idx = [i for i, rule in enumerate(all_rules) if rule[k] == v]
            row.append(f"{v}:{total[idx].max():+.0f}")
        print(f"  {name:9} " + "  ".join(row))

    oos("Walk-forward: pick on the seasons before, bet the next",
        [(seasons[:i], seasons[i]) for i in range(1, len(seasons))])
    oos("Leave one season out: pick on the other five", [([y for y in seasons if y != t], t) for t in seasons])

    # The overall pick at Norsk Tipping's real prices (119 matches, 2024 and 2026).
    print("\n== Real Norsk Tipping prices (119 matches) ==")
    m_, mk_, w_ = model[real], market[real], won[real]
    for label, rule in [("site: edge >= 3 %", (1.0, 0.03, math.inf, "HDA", "any")),
                        ("in-sample best", all_rules[int(total.argmax())]),
                        ("site band >= 15 %", (1.0, 0.15, math.inf, "HDA", "any"))]:
        side, _, _ = picks(rule, m_, mk_, real_price)
        s = summary(flat(side, real_price, w_), side)
        print(f"  {label:20} {fmt(rule):44} bets {s['bets']:3} flat {s['roi']*100:+6.1f}% (t {s['t']:+.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
