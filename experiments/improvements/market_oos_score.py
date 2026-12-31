"""The scoring step of market_oos.md: the only one that reads odds. Predictions come from `market_oos.py predict` (written
and hashed before this ran) and, for the published arm, from `market_oos_published.py`.

    PYTHONPATH=src python experiments/improvements/market_oos_score.py
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from elitetracker import pipeline
from elitetracker.model import benchmark
from elitetracker.normalize.matches import on_pitch

OUT = Path("experiments/improvements/out/market_oos")
DRAWS, MARGIN = 10_000, 0.005

MATCHES = {m.match_id: (m, s.league, s.season) for s in pipeline.load_slices() for m in s.matches if m.played}
# Odds are settled on what happened on the pitch: Vålerenga - Kristiansund 2025 is a draw here, a home win in the table.
OUTCOME = {mid: 0 if p.home_goals > p.away_goals else 1 if p.home_goals == p.away_goals else 2
           for mid, (m, _, _) in MATCHES.items() if (p := on_pitch(m))}
CLOSE, NT, BOOKS = benchmark.load_prices(), benchmark.load_norsk_tipping(), benchmark.load_books()


def arm(name: str) -> dict:
    path = OUT / f"odds_free_{name}.pred"
    return json.loads(path.read_text()) if path.exists() else {}


def fair(prices: dict, method: str = "power") -> dict:
    return {mid: benchmark.devig(p, method) for mid, p in prices.items()}


def pick(*tables: dict, league: str, first: int, last: int = 2026) -> list[str]:
    ids = set.intersection(*(set(t) for t in tables)) & OUTCOME.keys()
    return sorted((i for i in ids if MATCHES[i][1] == league and first <= MATCHES[i][2] <= last),
                  key=lambda i: MATCHES[i][0].sort_key())


def losses(table: dict, ids: list[str]) -> dict[str, np.ndarray]:
    p = np.array([table[i] for i in ids], dtype=float)
    p = p / p.sum(axis=1, keepdims=True)
    y = np.array([OUTCOME[i] for i in ids])
    hot = np.eye(3)[y]
    return {"log": -np.log(np.maximum(p[np.arange(len(y)), y], 1e-12)), "brier": ((p - hot) ** 2).sum(1),
            "rps": ((np.cumsum(p, 1) - np.cumsum(hot, 1))[:, :2] ** 2).sum(1) / 2}


def interval(d: np.ndarray, ids: list[str], seed: int = 1) -> tuple[float, float]:
    """95 % for the mean, match days drawn whole."""
    days = np.unique([MATCHES[i][0].date for i in ids], return_inverse=True)[1]
    total, count = np.bincount(days, d), np.bincount(days)
    draw = np.random.default_rng(seed).integers(0, len(count), (DRAWS, len(count)))
    return tuple(np.percentile(total[draw].sum(1) / count[draw].sum(1), [2.5, 97.5]))


def t(d: np.ndarray) -> float:
    return d.mean() / (d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 1 and d.std() else float("nan")


def verdict(lo: float, hi: float) -> str:
    return "behind" if lo > 0 else "ahead" if hi < 0 else "level" if lo > -MARGIN and hi < MARGIN else "not settled"


def line(label: str, model: dict, book: dict, **which) -> None:
    ids = pick(model, book, **which)
    if len(ids) < 2:
        return
    a, b = losses(model, ids), losses(book, ids)
    d = a["log"] - b["log"]
    if np.abs(d).max() < 1e-9:
        print(f"{label:<46} n {len(ids):<5} the same odds")
        return
    lo, hi = interval(d, ids)
    print(f"{label:<46} n {len(ids):<5} {a['log'].mean():.4f} v {b['log'].mean():.4f}  {d.mean():+.4f} "
          f"[{lo:+.4f}, {hi:+.4f}] t {t(d):+.2f}  Brier t {t(a['brier'] - b['brier']):+.2f} RPS t {t(a['rps'] - b['rps']):+.2f}  "
          f"{verdict(lo, hi)}")


def bets(label: str, model: dict, prices: dict, edge: float, **which) -> None:
    ids, got, seasons = pick(model, prices, **which), [], defaultdict(list)
    kept = []
    for i in ids:
        value, side = max((model[i][k] * prices[i][k] - 1, k) for k in range(3))
        if value >= edge:
            got.append(prices[i][side] - 1 if OUTCOME[i] == side else -1.0)
            kept.append(i)
            seasons[MATCHES[i][2]].append(got[-1])
    if len(got) < 2:
        print(f"{label:<46} {len(got)} bets")
        return
    d = np.array(got)
    lo, hi = interval(d, kept)
    years = " ".join(f"{str(s)[2:]}:{100 * np.mean(v):+.0f}" for s, v in sorted(seasons.items()))
    print(f"{label:<46} {len(d):>4} bets {100 * d.mean():+6.1f} % [{100 * lo:+.0f}, {100 * hi:+.0f}] t {t(d):+.2f}   {years}")


def mix(a: dict, b: dict, w: float) -> dict:
    out = {}
    for i in a.keys() & b.keys():
        raw = [max(x, 1e-12) ** w * max(y, 1e-12) ** (1 - w) for x, y in zip(a[i], b[i])]
        out[i] = [r / sum(raw) for r in raw]
    return out


def mixes(label: str, model: dict, book: dict, league: str, learn: int, first: int) -> None:
    """The weight on the model picked on the test seasons before each season (from `learn`), scored from `first`."""
    grid = {w / 20: mix(model, book, w / 20) for w in range(21)}
    chosen, weights = {}, {}
    for season in range(first, 2027):
        past = pick(model, book, league=league, first=learn, last=season - 1)
        weights[season] = min(grid, key=lambda w: losses(grid[w], past)["log"].mean())
        chosen |= {i: grid[weights[season]][i] for i in pick(model, book, league=league, first=season, last=season)}
    line(label, chosen, book, league=league, first=first)
    print(f"{'':<46} weight on the model by season: " + " ".join(f"{s}:{w:.2f}" for s, w in weights.items()))


def main() -> None:
    close, nt = fair(CLOSE), fair(NT)
    full = arm("full")
    es, ob = {"league": "eliteserien"}, {"league": "obosligaen"}
    print("== PRIMARY")
    line("full v close, Eliteserien 2021-26", full, close, **es, first=2021)
    ids = pick(full, close, **es, first=2021)
    base = {}
    for season in range(2021, 2027):  # the shares of home wins, draws and away wins in the seasons before
        past = [OUTCOME[i] for i in OUTCOME if MATCHES[i][1] == "eliteserien" and MATCHES[i][2] < season]
        base |= {i: [past.count(k) / len(past) for k in range(3)] for i in ids if MATCHES[i][2] == season}
    score = {n: losses(x, ids)["log"].mean() for n, x in (("base", base), ("close", close), ("full", full), ("average", arm("average")))}
    print(f"the same odds for every match {score['base']:.4f}; of what the close gains on that, full gets "
          f"{(score['base'] - score['full']) / (score['base'] - score['close']):.0%}, average {(score['base'] - score['average']) / (score['base'] - score['close']):.0%}")
    print("== the same matches, other arms")
    for name in ("full-early", "core", "full-lag1", "hindsight", "shipped"):
        line(f"{name} v close, 2021-26", arm(name), close, **es, first=2021)
    print("== longer, and season by season")
    for name in ("full", "core", "shipped"):
        line(f"{name} v close, 2018-26", arm(name), close, **es, first=2018)
    for season in range(2018, 2027):
        line(f"full v close, {season}", full, close, **es, first=season, last=season)
    print("== the margin taken out otherwise")
    for method in ("proportional", "shin"):
        line(f"full v close ({method}), 2021-26", full, fair(CLOSE, method), **es, first=2021)
    print("== other ways to fit on the past (tried after the primary result was known)")
    for name in ("strict", "es", "late", "average"):
        line(f"{name} v close, 2021-26", arm(name), close, **es, first=2021)
    for league, which in (("Eliteserien", es), ("OBOS-ligaen", ob)):
        line(f"average v Norsk Tipping, {league}", arm("average"), nt, **which, first=2023)
    print("== Norsk Tipping, 2023-26")
    for league, which in (("Eliteserien", es), ("OBOS-ligaen", ob)):
        for name in ("full", "full-early", "core", "full-lag1", "shipped"):
            if not (league == "OBOS-ligaen" and name == "full-early"):
                line(f"{name} v Norsk Tipping, {league}", arm(name), nt, **which, first=2023)
    both = {i: close[i] for i in nt if i in close}
    line("the close v Norsk Tipping, Eliteserien", both, nt, **es, first=2023)
    print("== what hindsight was worth: arm against arm, 2021-26")
    for league, which in (("Eliteserien", es), ("OBOS-ligaen", ob)):
        for a, b in (("shipped", "full"), ("hindsight", "full"), ("full", "core"), ("full-lag1", "full")):
            line(f"{a} v {b}, {league}", arm(a), arm(b), **which, first=2021)
    print("== does the model add to the bookmaker?")
    mixes("close + full, 2021-26", full, close, "eliteserien", 2018, 2021)
    mixes("close + core, 2021-26", arm("core"), close, "eliteserien", 2018, 2021)
    mixes("Norsk Tipping + full, Eliteserien 2024-26", full, nt, "eliteserien", 2023, 2024)
    mixes("Norsk Tipping + full, OBOS-ligaen 2024-26", full, nt, "obosligaen", 2023, 2024)
    mixes("close + average, 2022-26", arm("average"), close, "eliteserien", 2021, 2022)
    for name in ("full", "average", "shipped"):  # with hindsight, for the size only
        ids = pick(arm(name), close, **es, first=2021)
        score = {w / 20: losses(mix(arm(name), close, w / 20), ids)["log"].mean() for w in range(21)}
        best = min(score, key=score.get)
        print(f"best weight on {name} beside the close, seen afterwards: {best:.2f}, worth {score[best] - score[0]:+.5f}")
    print("== one unit on the best edge")
    for edge in (0.03, 0.06):
        for name in ("full", "average", "shipped"):
            bets(f"{name}, {edge:.0%}+, closing prices 2021-26", arm(name), CLOSE, edge, **es, first=2021)
            bets(f"{name}, {edge:.0%}+, Norsk Tipping Eliteserien", arm(name), NT, edge, **es, first=2023)
            bets(f"{name}, {edge:.0%}+, Norsk Tipping OBOS-ligaen", arm(name), NT, edge, **ob, first=2023)
    published = arm("published")
    if published:
        print("== published: code and data as committed before each kick-off, August-December 2026")
        line("published v close, Eliteserien", published, close, **es, first=2026)
        line("published v Norsk Tipping, Eliteserien", published, nt, **es, first=2026)
        line("published v Norsk Tipping, OBOS-ligaen", published, nt, **ob, first=2026)
        a, b = losses(published, sorted(published)), losses(nt, sorted(published))
        d, ids = a["log"] - b["log"], sorted(published)
        lo, hi = interval(d, ids)
        print(f"{'published v Norsk Tipping, both divisions':<46} n {len(d):<5} {d.mean():+.4f} [{lo:+.4f}, {hi:+.4f}] t {t(d):+.2f}")
        same = {i: arm("shipped")[i] for i in published}
        line("today's v9.1 v close, the same matches", same, close, **es, first=2026)
        line("today's v9.1 v Norsk Tipping, same, OBOS", same, nt, **ob, first=2026)
        bets("published, 3%+, Norsk Tipping, Eliteserien", published, NT, 0.03, **es, first=2026)
        bets("published, 3%+, Norsk Tipping, OBOS-ligaen", published, NT, 0.03, **ob, first=2026)


if __name__ == "__main__":
    main()
