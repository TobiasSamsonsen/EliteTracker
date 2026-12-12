"""Is the starting XI worth an odds update at lineup time? (2026-12-12)

Eliteserien 2021-2026: PitchAPI lineups from `data/lineups.json` (2025-) and `data/lineups_archive.json`
(2021-2024, fetched for this test on the one-month Pro plan). Each side's XI against the club's usual XI before
the match (recency-weighted, from its 6th match of the season), as `model.lineup` measures it (the production
code, so research and the site agree):

- `k`: usual starters missing, against the club's own recent load (so a side that always rotates is not
  marked down twice: its Elo already carries that);
- `gap`: the rating gap between the missing regulars and the newcomers who came in (FotMob rating against
  the role, shrunk toward the role's mean, from every earlier match of the player's career), against the load.

The test here is the market's: closing odds are set after the lineups, the shipped model's walk-forward odds
before them. If bookmakers price the XI, the market's edge over the model (in Elo, from home expected score)
moves with these features, far less noisily than results. Then npxG, with the model's edge as the control.
Results (1X2 log loss) for every setting: `lineup_search.py`.

Run: .venv/Scripts/python -m experiments.improvements.lineup_signal
Env: HALF (usual XI half-life), LOAD_HALF (the club's load), PRIOR (minutes); default the shipped ones.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np

from elitetracker.model import lineup
from elitetracker.pipeline import NORMALIZED_DIR, lineup_history, load_slices

ROOT = Path("data")
SEASONS = range(2021, 2027)


def build(half: float = lineup.XI_HALF_LIFE, load_half: float = lineup.LOAD_HALF_LIFE,
          prior: float = lineup.PRIOR_MINUTES) -> dict:
    """match -> {season, home, away, goals, npxg, feats: {home: {k, gap}, away: {k, gap}}} (a side present once it
    can be measured), walk-forward."""
    lineups = lineup_history(NORMALIZED_DIR)
    xg = json.loads((ROOT / "xg.json").read_text(encoding="utf-8"))["matches"]
    played = [(s.season, m) for s in load_slices(NORMALIZED_DIR) if s.league == "eliteserien" and s.season in SEASONS
              for m in s.matches if m.played]
    matches = {}

    def record(season, m, model):
        x = xg.get(m.match_id)
        rec = {"season": season, "home": m.home_id, "away": m.away_id, "goals": (m.home_goals, m.away_goals),
               "npxg": ((x[4], x[5]) if len(x) > 5 and x[4] is not None else (x[0], x[1])) if x else None, "feats": {}}
        for side, club in (("home", m.home_id), ("away", m.away_id)):
            xi = lineup.xi_of(lineups[m.match_id].get(side))
            f = model.features(club, season, xi) if xi else None
            if f is not None:
                rec["feats"][side] = f
        matches[m.match_id] = rec

    lineup.walk(played, lineups, on_match=record,
                model=lineup.LineupModel(xi_half=half, load_half=load_half, prior=prior))
    return matches


def ols(X, y):
    X, y = np.asarray(X, float), np.asarray(y, float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    s2 = resid @ resid / max(1, len(y) - X.shape[1])
    se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    return beta, se


def elo_of(p) -> float:
    e = min(max(p[0] + 0.5 * p[1], 1e-4), 1 - 1e-4)
    return 400 * math.log10(e / (1 - e))


def main():
    half = float(os.environ.get("HALF", lineup.XI_HALF_LIFE))
    load_half = float(os.environ.get("LOAD_HALF", lineup.LOAD_HALF_LIFE))
    prior = float(os.environ.get("PRIOR", lineup.PRIOR_MINUTES))
    matches = build(half, load_half, prior)
    both = {m: r for m, r in matches.items() if "home" in r["feats"] and "away" in r["feats"]}
    print(f"usual XI half-life {half}, load half-life {load_half}, prior {prior}: {len(both)} matches with both sides")
    for yr in SEASONS:
        print(f"   {yr}: {sum(r['season'] == yr for r in both.values())}")
    diff = {m: {k: r["feats"]["home"][k] - r["feats"]["away"][k] for k in ("k", "gap")} for m, r in both.items()}
    print("   SD of the home-away difference: " + "  ".join(
        f"{k} {float(np.std([d[k] for d in diff.values()])):.3f}" for k in ("k", "gap")))

    from elitetracker.model.backtest import shipped_cards
    from elitetracker.pipeline import market_values, playoff_played, red_table, seed_ratings, shot_table, stakes_table, threat_table

    slices = load_slices(NORMALIZED_DIR)
    seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
    # The model without the lineup term (table stakes only): what the market moved away from.
    _, shipped = shipped_cards(slices, seeds, score_from_season=2021, shots=shot_table(NORMALIZED_DIR),
                               values=market_values(NORMALIZED_DIR), league="eliteserien",
                               stakes=stakes_table(NORMALIZED_DIR), playoffs=playoff_played(NORMALIZED_DIR), goals={},
                               reds=red_table(NORMALIZED_DIR), threat=threat_table(NORMALIZED_DIR))
    market = json.loads((ROOT / "odds_closing.json").read_text(encoding="utf-8"))

    def model_odds(mid):
        p = shipped.predictions[mid][0]
        return p.home_win, p.draw, p.away_win

    rows = [(mid, elo_of(market[mid]) - elo_of(model_odds(mid)), diff[mid])
            for mid in both if mid in market and mid in shipped.predictions]
    print(f"\nClosing market minus the model, in Elo, against the XI (n {len(rows)})")
    print(f"   market edge: mean {np.mean([r[1] for r in rows]):+.1f}, SD {np.std([r[1] for r in rows]):.1f}")
    for keys in (["k"], ["gap"], ["k", "gap"]):
        beta, se = ols([[1.0] + [d[k] for k in keys] for _, _, d in rows], [e for _, e, _ in rows])
        print(f"   {'+'.join(keys):6s} " + "  ".join(f"{k} {b:+.2f} Elo (t {b / s:+.2f})" for k, b, s in zip(keys, beta[1:], se[1:])))
    for yr in SEASONS:
        sub = [r for r in rows if both[r[0]]["season"] == yr]
        if len(sub) > 30:
            beta, se = ols([[1.0, d["k"]] for _, _, d in sub], [e for _, e, _ in sub])
            print(f"   {yr} k: {beta[1]:+.2f} Elo (t {beta[1] / se[1]:+.2f}), n {len(sub)}")

    # npxG, the result's cleaner cousin, against the XI with the model's Elo edge as the control.
    rows_x = [(mid, d) for mid, _, d in rows if both[mid]["npxg"]]
    X = [[1.0, elo_of(model_odds(m)) / 100, d["k"], d["gap"]] for m, d in rows_x]
    y = [both[m]["npxg"][0] - both[m]["npxg"][1] for m, _ in rows_x]
    beta, se = ols(X, y)
    print(f"\nnpxG diff ~ model Elo edge/100 {beta[1]:+.3f}; k {beta[2]:+.4f} (t {beta[2] / se[2]:+.2f}); "
          f"gap {beta[3]:+.4f} (t {beta[3] / se[3]:+.2f}); n {len(rows_x)}  => k worth {100 * beta[2] / beta[1]:+.1f} Elo")


if __name__ == "__main__":
    main()
