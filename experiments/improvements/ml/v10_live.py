"""The live code's share of the play lately (`model/box_share.py`): what it gives, and how many days ahead it holds. Protocol: v10.md, "Shot form". Project environment.

    PYTHONPATH=src python experiments/improvements/ml/v10_live.py gain | ahead
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model.attack_defence import AttackDefence  # noqa: F401
from elitetracker.model.backtest import shipped_cards
from elitetracker.model.elo import EloConfig, era_config
from elitetracker.model.pricing import elo_odds, match_odds
from elitetracker.model.ratings import build_rating_table
from elitetracker.simulation.history import as_of_date

BUCKETS = ((1, 7), (8, 14), (15, 30), (31, 60), (61, 100), (101, 300))
line = lambda v: f"{v.mean():+.4f} (t {v.mean() / v.std(ddof=1) * len(v) ** .5:+.1f})"


def gain():
    args = dict(score_from_season=2016, shots=pl.shot_table(), values=pl.market_values(), stakes=pl.prediction_shifts(), playoffs=pl.playoff_played(), reds=pl.red_table(),
                threat=pl.threat_table(), counts=pl.shot_count_table(), europe=pl.europe_events())
    seeds = {t: s.rating for t, s in pl.seed_ratings().items()}
    run = lambda gaps: shipped_cards(pl.load_slices(), seeds, box_gaps=gaps, **args)[1].losses
    with_it, without = run(pl.box_gap_table()), run({})
    for slug, first in (("eliteserien", 2023), ("obosligaen", 2024)):
        d = {m.match_id: s.season for s in pl.load_slices() if s.league == slug and s.season >= first for m in s.matches if m.match_id in with_it}
        v = np.array([with_it[i] - without[i] for i in d])
        s = np.array(list(d.values()))
        print(f"{slug} {first}-2026, {len(v)} matches, with it against without: {line(v)} | " + " ".join(f"{v[s == T].mean():+.4f}" for T in np.unique(s)) + f" | 2025-2026 {line(v[s >= 2025])}")


def ahead_of(a):
    slug, T = a
    root, careers = pl.NORMALIZED_DIR, pl.build_all_careers()
    seeds, prior, out = pl._season_seeds(careers, T), pl.prior_attack_defence(root, T), []
    everything = [m for s in pl.load_slices() if s.season == T for m in s.matches]
    league = [m for s in pl.load_slices() if s.season == T and s.league == slug for m in s.matches]
    result = {m.match_id: m for m in league if m.played}
    for day in [f"{T}-{month:02d}-{d:02d}" for month in range(3, 13) for d in (1, 15)]:
        then = as_of_date(everything, day)
        ratings, ad, ours = build_rating_table(seeds, then, shots=pl.shot_table()), prior.copy().replay(then), as_of_date(league, day)
        gaps = pl.fixture_box_gaps(slug, T, ours)
        for m in ours:
            if not m.played and m.match_id in gaps and (r := result.get(m.match_id)):
                elo = elo_odds(m, ratings[m.home_id], ratings[m.away_id], era_config(T, EloConfig()), slug)
                y = "home_win" if r.home_goals > r.away_goals else "draw" if r.home_goals == r.away_goals else "away_win"
                loss = [-np.log(match_odds(elo, ad, m, box_gap=g).odds.of(y)) for g in (None, gaps[m.match_id])]
                out.append((slug, (np.datetime64(m.date) - np.datetime64(day)).astype(int), loss[1] - loss[0], m.match_id))
    return out


def ahead():
    with ProcessPoolExecutor(5) as pool:
        rows = [r for part in pool.map(ahead_of, [("eliteserien", T) for T in range(2021, 2027)] + [("obosligaen", T) for T in range(2023, 2027)]) for r in part]
    for slug in ("eliteserien", "obosligaen"):
        for a, b in BUCKETS:
            k = [r for r in rows if r[0] == slug and a <= r[1] <= b]
            by = {}
            for r in k:
                by.setdefault(r[3], []).append(r[2])
            v = np.array([np.mean(x) for x in by.values()])
            print(f"{slug} {a:3d}-{b:3d} days ahead: {len(k):5d} prices, {len(v)} matches, a match {line(v)}")


if __name__ == "__main__":
    {"gain": gain, "ahead": ahead}[sys.argv[1]]()
