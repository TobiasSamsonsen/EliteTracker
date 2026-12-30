"""OBOS-ligaen against Norsk Tipping's odds, 2023-2026 (research only): the division's first market benchmark. After
`fetch_nt_odds.py fetch` (`data/raw/odds_nt.json`):

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/obos_market.py

Today's model replayed walk-forward (`shipped_cards`), the margin taken out by the power method, Eliteserien on
`data/odds_norsktipping.json` beside it for scale. The model's constants are fitted on these seasons too, so its side is kind to it.
"""
import json
from pathlib import Path

import numpy as np

from elitetracker.model import benchmark
from elitetracker.model.elo import MODEL_VERSION
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN
from elitetracker.research import (load_slices, market_values, playoff_played, prediction_shifts, red_table, seed_ratings,
                                   shipped_cards, shot_table, threat_table)

SIDES = (HOME_WIN, DRAW, AWAY_WIN)


def t(d):
    return float(d.mean() / (d.std(ddof=1) / len(d) ** 0.5)) if len(d) > 2 and d.std() else 0.0


def loss(p, y):
    return -np.log(p[np.arange(len(y)), y])


def rps(p, y):
    hit = np.eye(3)[y]
    return ((np.cumsum(p, 1)[:, :2] - np.cumsum(hit, 1)[:, :2]) ** 2).sum(1) / 2


def main():
    slices = load_slices()
    prices = benchmark.load_norsk_tipping() | {m: tuple(p) for m, p in json.loads(Path("data/raw/odds_nt.json").read_text(encoding="utf-8"))["odds"].items()}
    seeds = {team: seed.rating for team, seed in seed_ratings().items()}
    _, card = shipped_cards(slices, seeds, score_from_season=2023, shots=shot_table(), values=market_values(), stakes=prediction_shifts(),
                            playoffs=playoff_played(), reds=red_table(), threat=threat_table())
    print(MODEL_VERSION)
    for league in ("obosligaen", "eliteserien"):
        rows = sorted(((m, s.season) for s in slices if s.league == league and s.season >= 2023 for m in s.matches
                       if m.played and m.match_id in prices and m.match_id in card.predictions), key=lambda r: (r[0].date, r[0].match_id))
        ids, year = [m.match_id for m, _ in rows], np.array([s for _, s in rows])
        total = sum(1 for s in slices if s.league == league and s.season >= 2023 for m in s.matches if m.played)
        ours = np.array([[card.predictions[i][0].of(k) for k in SIDES] for i in ids])
        book = np.array([benchmark.devig(tuple(prices[i]), "power") for i in ids])
        y = np.array([SIDES.index(card.predictions[i][1]) for i in ids])
        margin = np.array([sum(1 / v for v in prices[i]) - 1 for i in ids])
        a, b = loss(ours, y), loss(book, y)
        print(f"\n{league}: {len(ids)} of {total} matches priced, margin {100 * margin.mean():.1f} %")
        for name, k in [("all", year > 0)] + [(str(s), year == s) for s in sorted(set(year))]:
            d, r = (a - b)[k], (rps(ours, y) - rps(book, y))[k]
            print(f"  {name:5s} n {k.sum():4d}  model {a[k].mean():.4f}  Norsk Tipping {b[k].mean():.4f}  {d.mean():+.4f} (t {t(d):+.2f})  RPS {r.mean():+.4f} (t {t(r):+.2f})")
        weights = np.arange(0, 1.01, 0.05)
        mixed = [loss((m := book ** (1 - w) * ours ** w) / m.sum(1, keepdims=True), y).mean() for w in weights]
        best = int(np.argmin(mixed))
        print(f"  best mix {weights[best]:.2f} of the model: {mixed[best]:.4f} ({mixed[best] - b.mean():+.4f} on Norsk Tipping's alone)")
        for name, p in (("model", ours), ("Norsk Tipping", book)):
            print(f"  {name}: said less seen, in points: home {100 * (p[:, 0].mean() - (y == 0).mean()):+.1f}, draw {100 * (p[:, 1].mean() - (y == 1).mean()):+.1f}, away {100 * (p[:, 2].mean() - (y == 2).mean()):+.1f}")
        early = np.array([(m.round or 0) <= 8 for m, _ in rows])
        for name, k in (("rounds 1-8", early), ("rounds 9-30", ~early)):
            print(f"  {name}: {(a - b)[k].mean():+.4f} (t {t((a - b)[k]):+.2f}, n {k.sum()})")
        edge = ours * np.array([prices[i] for i in ids]) - 1
        pick = edge.argmax(1)
        top, won = edge.max(1), pick == y
        paid = np.where(won, np.array([prices[i] for i in ids])[np.arange(len(ids)), pick], 0) - 1
        for low, high in ((0.06, 9), (0.06, 0.15), (0.15, 9)):
            k = (top >= low) & (top < high)
            print(f"  bets, edge {low:.0%} to {'' if high == 9 else format(high, '.0%')}: {k.sum()}, flat {100 * paid[k].mean():+.1f} % (t {t(paid[k]):+.2f})  "
                  + " / ".join(f"{100 * paid[k & (year == s)].mean():+.0f}" for s in sorted(set(year)) if (k & (year == s)).any()))


if __name__ == "__main__":
    main()
