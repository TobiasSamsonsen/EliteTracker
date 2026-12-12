"""The lineup shift's settings, searched on the shipped model with xT (2026-12-12).

Follows `lineup_signal.py`; the features are `model.lineup`'s, the production code's. One walk-forward pass prices every variant of each match before the goals model
learns the result, so dozens of settings cost one replay. Each variant shifts the pre-match Elo (and the goals
grid, through the stakes term, as `pipeline.prediction_shifts` does) by

    w_k * (missing regulars, against the club's load) + w_g * (rating gap to the stand-ins, against the load)

for the home side less the away side. Settings searched: the usual XI's half-life, the load's half-life, the
rating prior's minutes, and the two weights. Each setting is scored three ways: how well its features explain
the closing market's move away from the model (market regression), its 1X2 log loss at the weights the market
puts on it, and leave-one-season-out with the weights fitted on results.

Run: .venv/Scripts/python -m experiments.improvements.lineup_search
"""

from __future__ import annotations

import itertools
import json
import math
import os
from collections import defaultdict

import numpy as np

from experiments.improvements import lineup_signal as ls


def features(half: float, load_half: float, prior: float):
    matches = ls.build(half, load_half, prior)
    both = {m: r for m, r in matches.items() if "home" in r["feats"] and "away" in r["feats"]}
    return {m: (r["feats"]["home"]["k"] - r["feats"]["away"]["k"], r["feats"]["home"]["gap"] - r["feats"]["away"]["gap"])
            for m, r in both.items()}, {m: r["season"] for m, r in both.items()}


def main():
    from elitetracker.model.attack_defence import ADConfig, AttackDefence
    from elitetracker.model.backtest import shipped_cards
    from elitetracker.model.career import replay
    from elitetracker.model.elo import EloConfig, era_config
    from elitetracker.model.pricing import elo_odds, match_odds
    from elitetracker.model.probabilities import outcome_of
    from elitetracker.model.stakes import STAKES_ELO
    from elitetracker.normalize.matches import Match
    from elitetracker.pipeline import (NORMALIZED_DIR, load_slices, market_values, playoff_played, red_table,
                                       seed_ratings, shot_table, stakes_table, threat_table)

    slices = load_slices(NORMALIZED_DIR)
    seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
    shots, values, stakes = shot_table(NORMALIZED_DIR), market_values(NORMALIZED_DIR), stakes_table(NORMALIZED_DIR)
    playoffs, reds, threat = playoff_played(NORMALIZED_DIR), red_table(NORMALIZED_DIR), threat_table(NORMALIZED_DIR)
    market = json.loads((ls.ROOT / "odds_closing.json").read_text(encoding="utf-8"))

    halves = [float(x) for x in os.environ.get("HALVES", "2,3,5,8").split(",")]
    loads = [float(x) for x in os.environ.get("LOADS", "4,8,16,1000").split(",")]
    priors = [float(x) for x in os.environ.get("PRIORS", "300,696,1500").split(",")]
    settings = list(itertools.product(halves, loads, priors))
    feats, season = {}, {}
    for st in settings:
        feats[st], season_st = features(*st)
        season.update(season_st)
        print(f"features {st}: {len(feats[st])} matches", flush=True)
    ids = set.intersection(*(set(f) for f in feats.values()))

    # The shipped model with xT, walk-forward: its odds (for the market test) and pre-match Elo.
    _, shipped = shipped_cards(slices, seeds, score_from_season=2021, shots=shots, values=values, league="eliteserien",
                               stakes=stakes, playoffs=playoffs, goals={}, reds=reds, threat=threat)
    ids &= set(shipped.predictions)
    elo_pre = {}
    league_of = {m.match_id: s.league for s in slices for m in s.matches}
    for yr, _, _, pairs in replay(slices, seeds, EloConfig(), shots=shots, values=values, playoffs=playoffs):
        for m, (hb, ab) in pairs:
            if m.match_id in ids:
                elo_pre[m.match_id] = (hb, ab, league_of[m.match_id], yr)
    ids &= set(elo_pre)
    print(f"\n{len(ids)} matches; shipped (with xT) log loss on them "
          f"{sum(shipped.losses[m] for m in ids) / len(ids):.5f}")

    # 1. Market regression per setting: the closing market's move from the model, on the two features.
    def elo_of(p):
        e = min(max(p[0] + 0.5 * p[1], 1e-4), 1 - 1e-4)
        return 400 * math.log10(e / (1 - e))

    mk = sorted(m for m in ids if m in market)
    move = {m: elo_of(market[m]) - elo_of((shipped.predictions[m][0].home_win, shipped.predictions[m][0].draw,
                                           shipped.predictions[m][0].away_win)) for m in mk}
    market_w = {}
    print(f"\n1. Market move on the features (n {len(mk)}): Elo per missing regular, per unit of gap, R^2")
    for st in settings:
        X = np.array([[1.0, *feats[st][m]] for m in mk])
        y = np.array([move[m] for m in mk])
        beta, se = ls.ols(X, y)
        r2 = 1 - np.sum((y - X @ beta) ** 2) / np.sum((y - y.mean()) ** 2)
        market_w[st] = (beta[1], beta[2])
        print(f"   XI {st[0]:>3} load {st[1]:>5} prior {st[2]:>5}: k {beta[1]:+.2f} (t {beta[1] / se[1]:+.2f})  "
              f"gap {beta[2]:+.2f} (t {beta[2] / se[2]:+.2f})  R2 {r2:.4f}")

    # 2. Walk-forward passes: each prices its variants (setting, w_k, w_g) before the goals model learns the result.
    loss = defaultdict(dict)  # variant -> match -> -log p
    base = {}

    def run(variants):
        ad = AttackDefence.from_slices(slices, ADConfig(), shots=shots, values=values, reds=reds, threat=threat)
        for match in sorted((m for s in slices for m in s.matches if m.played), key=Match.sort_key):
            mid = match.match_id
            if mid in ids:
                hb, ab, lg, yr = elo_pre[mid]
                st0 = stakes.get(mid, 0.0)
                cfg = era_config(yr, EloConfig())
                outcome = outcome_of(match)
                cache = {}

                def price(shift):
                    if shift not in cache:
                        eff = st0 + shift / STAKES_ELO
                        odds = match_odds(elo_odds(match, hb, ab, cfg, lg, stakes=eff), ad, match, stakes=eff).odds
                        cache[shift] = -math.log(max(1e-12, odds.of(outcome)))
                    return cache[shift]

                base[mid] = price(0.0)
                for v in variants:
                    st, a, b = v
                    k, g = feats[st][mid]
                    wk, wg = (market_w[st][0] * b, market_w[st][1] * b) if a == "market" else (a, b)
                    loss[v][mid] = price(round(wk * k + wg * g, 2))
            ad.observe(match)

    mults = [float(x) for x in os.environ.get("MULTS", "1,1.5").split(",")]
    variants = [(st, "market", x) for st in settings for x in mults]
    run(variants)
    seasons = sorted({season[m] for m in ids})
    by_season = {yr: [m for m in ids if season[m] == yr] for yr in seasons}

    def score(v, keep):
        d = np.array([loss[v][m] - base[m] for m in keep])
        return d.mean(), d.mean() / (d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 2 else float("nan")

    print(f"\n   baseline (with xT, as priced here) {np.mean([base[m] for m in ids]):.5f}")
    print("\n2. Log loss at the market's weights (x1, x1.5): all seasons, per season")
    rows = []
    for v in variants:
        if v[1] == "market":
            d, t = score(v, ids)
            rows.append((d, v, t))
    for d, v, t in sorted(rows)[:12]:
        per = "  ".join(f"{yr % 100}: {score(v, by_season[yr])[0]:+.4f}" for yr in seasons)
        print(f"   XI {v[0][0]:>3} load {v[0][1]:>5} prior {v[0][2]:>5} x{v[2]}: {d:+.5f} (t {t:+.2f})   {per}")

    top = []
    for _, v, _ in sorted(rows):
        if v[0] not in top:
            top.append(v[0])
    wk_grid = [float(x) for x in os.environ.get("WK", "0,3,5,8,12").split(",")]
    wg_grid = [float(x) for x in os.environ.get("WG", "0,5,8,12,16").split(",")]
    fitted = [(st, wk, wg) for st in top[:4] for wk in wk_grid for wg in wg_grid if (wk, wg) != (0, 0)]
    run(fitted)
    variants = variants + fitted
    print("\n3. Weights fitted on results (the four best settings): the best five, and leave-one-season-out")
    best = sorted(fitted, key=lambda v: score(v, ids)[0])[:5]
    for v in best:
        d, t = score(v, ids)
        per = "  ".join(f"{yr % 100}: {score(v, by_season[yr])[0]:+.4f}" for yr in seasons)
        print(f"   XI {v[0][0]:>3} load {v[0][1]:>5} prior {v[0][2]:>5} w_k {v[1]:>4} w_g {v[2]:>4}: {d:+.5f} (t {t:+.2f})   {per}")
    for pool_name, pool in (("all variants", fitted + [v for v in variants if v[1] == "market"]),
                            ("market weights only", [v for v in variants if v[1] == "market"])):
        tot, picks = [], []
        for yr in seasons:
            rest = [m for m in ids if season[m] != yr]
            pick = min(pool, key=lambda v: np.mean([loss[v][m] - base[m] for m in rest]))
            tot += [loss[pick][m] - base[m] for m in by_season[yr]]
            picks.append(f"{yr % 100}: {pick[0][0]:g}/{pick[0][1]:g}/{pick[0][2]:g} {pick[1] if pick[1] == 'market' else f'{pick[1]:g}'} {pick[2]:g}")
        tot = np.array(tot)
        print(f"   leave-one-season-out, {pool_name}: {tot.mean():+.5f} (t {tot.mean() / (tot.std(ddof=1) / math.sqrt(len(tot))):+.2f})")
        print("      picks: " + "; ".join(picks))


if __name__ == "__main__":
    main()
