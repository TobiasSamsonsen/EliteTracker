"""The winter's pull (`season_regression`) again on v10.0, now that matches in Europe move a club's rating (January 2027).

Every winter a club is pulled toward its division's mean: 12 % of the way in Elo and, in the goals model, 12 % (Eliteserien) or 25 %
(OBOS-ligaen) toward a mean shifted by squad value. The question: should it be weaker, for everybody or for the clubs Europe has told us about?

Written before any score was seen:
- A variant multiplies the whole of a club's winter move, in both engines, by `s`: 0 no pull, 1 as shipped, 2 twice as far. Clubs relegated
  into OBOS-ligaen keep their own rule throughout.
- Who: `all`; `es` and `obos`, one division; `europe`, the clubs with a European match in July to December before; `deep`, those with six or more
  of them; `winter`, those with one from January to March, before the league starts. The others stay as shipped.
- Scored: the published odds (`shipped_cards`), 2016-2026, log loss against s = 1 on the same matches: all matches, 2021 on, the group's own
  matches, and its first six of a season, where the pull matters most.
- The rule: s is picked each season as the best on the seasons before (from 2016, first picked for 2019), and that walk-forward has to gain. |t| is reported beside it.
- The matches in Europe themselves: what the Norwegian clubs' January to March results showed beyond the expected, beside their autumn's. The expected comes from
  Europe's own rating, which has no pull on 1 January, so clubs that really fall back over the winter are below zero there.

Added after the first scores (the clubs in Europe did a little better without the pull), to see whether that is real:
- `europe=`, `deep=` and `winter=`: the same, with the division's mean put back where the shipped pull leaves it. Without that, sparing the best clubs lifts
  Eliteserien's mean every winter and OBOS-ligaen is left behind.
- `good=`: Eliteserien's clubs above its mean that were not in Europe. If they gain as much, it is not Europe that does it.
- What a winter without the pull does to the ratings, in points, for the clubs with a match from January to March.

    PYTHONPATH=src python experiments/improvements/winter_pull.py

It stretches the pulls and the share that v10.0 shipped: run it on commit f1d4b94. v10.1 changed them.
"""
import bisect
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import backtest
from elitetracker.model.attack_defence import AttackDefence

GRID = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
GROUPS = ("all", "es", "obos", "europe", "deep", "winter", "europe=", "deep=", "winter=", "good=")
FIRST, PICKED, EARLY = 2016, 2019, 6
REPLAY, START = backtest.replay, AttackDefence._start_season


def load():
    global SLICES, DIVISION, AUTUMN, WINTER, EVENTS, ARGS, SEEDS, GOOD, PULLED
    SLICES, EVENTS = pl.load_slices(), list(pl.europe_events())
    DIVISION = {(s.season, str(t)): s.league for s in SLICES for m in s.matches for t in (m.home_id, m.away_id)}
    AUTUMN = Counter((int(e.day[:4]) + 1, e.team_id) for e in EVENTS if e.day[5:7] >= "06")
    WINTER = Counter((int(e.day[:4]), e.team_id) for e in EVENTS if e.day[5:7] <= "03")
    ARGS = dict(score_from_season=FIRST, shots=pl.shot_table(), values=pl.market_values(), stakes=pl.prediction_shifts(), playoffs=pl.playoff_played(), reds=pl.red_table(),
                threat=pl.threat_table(), counts=pl.shot_count_table(), box_gaps=pl.box_gap_table(), europe=EVENTS)
    SEEDS = {t: s.rating for t, s in pl.seed_ratings().items()}
    GOOD, PULLED, before = set(), {}, None           # (season, club): above the mean and not in Europe; a club with winter matches -> points the pull took
    for season, _, ratings, matches in REPLAY(SLICES, SEEDS, backtest.EloConfig(), shots=ARGS["shots"], config_for=lambda _, year: backtest.era_config(year, backtest.EloConfig()),
                                              values=ARGS["values"], playoffs=ARGS["playoffs"], europe=EVENTS):
        top = [t for t in ratings if DIVISION.get((season, t)) == "eliteserien"]
        mean = sum(ratings[t] for t in top) / len(top)
        GOOD |= {(season, t) for t in top if ratings[t] > mean and not AUTUMN[season, t]}
        PULLED |= {(season, t): ratings[t] - before[t] for t in top if before and WINTER[season, t]}
        for _ in matches:
            pass
        before = dict(ratings)


def member(group, season, team):
    group = group.rstrip("=")
    now = DIVISION.get((season, team))
    if now is None or (now == "obosligaen" and DIVISION.get((season - 1, team)) == "eliteserien"):
        return False
    return {"all": True, "es": now == "eliteserien", "obos": now == "obosligaen", "europe": AUTUMN[season, team] > 0, "deep": AUTUMN[season, team] >= 6,
            "winter": WINTER[season, team] > 0, "good": (season, team) in GOOD}[group]


def moved(group, s, season, before, after):
    """`after` the shipped winter, with the group's move times `s`; for a group with `=`, its division's mean kept."""
    for team in before:
        if member(group, season, team):
            change = (s - 1) * (after[team] - before[team])
            after[team] += change
            if group.endswith("="):
                mates = [t for t in after if DIVISION.get((season, t)) == DIVISION[season, team]]
                for t in mates:
                    after[t] -= change / len(mates)


def run(job):
    """One variant's log loss per match."""
    group, s = job

    def replay(*args, **kwargs):
        before = None
        for season, slices, ratings, matches in REPLAY(*args, **kwargs):
            if before is not None:
                moved(group, s, season, before, ratings)
            yield season, slices, ratings, matches
            for _ in matches:                   # the season's end, play-offs and December in Europe too
                pass
            before = dict(ratings)

    def start(self, season):
        if self.season is None:
            return START(self, season)
        self._count_abroad(bisect.bisect_left(self.europe, f"{season}-01-01", key=lambda event: event.day))
        before = [dict(part) for part in (self.attack, self.defence)]
        START(self, season)
        for part, was in zip((self.attack, self.defence), before):
            moved(group, s, season, was, part)

    backtest.replay, AttackDefence._start_season = (replay, start) if s != 1 else (REPLAY, START)
    return job, backtest.shipped_cards(SLICES, SEEDS, **ARGS)[1].losses


def told(d):
    d = np.asarray(d)
    return f"{d.mean():+.5f} (t {d.mean() / d.std(ddof=1) * len(d) ** .5:+.1f}, n {len(d)})" if len(d) > 2 and d.std() else "0"


def main():
    load()
    with ProcessPoolExecutor(6, initializer=load) as pool:
        losses = dict(pool.map(run, [(None, 1.0)] + [(g, s) for g in GROUPS for s in GRID if s != 1]))
    base = losses.pop((None, 1.0))
    seen, rows = defaultdict(int), []
    for season, m in sorted(((sl.season, m) for sl in SLICES for m in sl.matches if m.played), key=lambda r: (r[1].date, r[1].match_id)):
        sides = [str(m.home_id), str(m.away_id)]
        for t in sides:
            seen[season, t] += 1
        if m.match_id in base:
            rows.append((m.match_id, season, sides, [seen[season, t] for t in sides]))
    ids, seasons = [r[0] for r in rows], np.array([r[1] for r in rows])
    flat = np.array([base[i] for i in ids])
    print(f"as shipped {flat.mean():.5f}, n {len(ids)}")
    for group in GROUPS:
        inside = np.array([any(member(group, r[1], t) for t in r[2]) for r in rows])
        early = np.array([any(member(group, r[1], t) and n <= EARLY for t, n in zip(r[2], r[3])) for r in rows])
        clubs = sum(member(group, *key) for key in DIVISION if FIRST <= key[0])
        d = {s: np.array([losses[group, s][i] for i in ids]) - flat if s != 1 else np.zeros(len(ids)) for s in GRID}
        print(f"\n== {group}: {clubs} club-winters")
        for s in GRID:
            if s != 1:
                print(f"  x{s:<4} all {told(d[s])} | 2021 on {told(d[s][seasons >= 2021])} | its own {told(d[s][inside])} | first six {told(d[s][early])}")
        picks = {T: min(GRID, key=lambda s: d[s][seasons < T].sum()) for T in range(PICKED, seasons.max() + 1)}
        ahead = np.concatenate([d[s][seasons == T] for T, s in picks.items()])
        print(f"  picked each season: {' '.join(f'{T}:{s}' for T, s in picks.items())}\n  walk-forward {told(ahead)}")
    print("\n== in Europe: score beyond the expected, a match")
    for name, when in (("July to December", lambda e: e.day[5:7] >= "06"), ("January to March", lambda e: e.day[5:7] <= "03")):
        for since in ("2015", "2021"):
            v = np.array([e.beyond for e in EVENTS if when(e) and e.day >= since])
            print(f"  {name}, {since} on: {told(v)}, standard error {v.std(ddof=1) / len(v) ** .5:.3f}")
    points = list(PULLED.values())
    print(f"  the pull for those with January to March matches: {' '.join(f'{v:+.0f}' for v in points)}, mean {np.mean(points):+.0f} points")


if __name__ == "__main__":
    main()
