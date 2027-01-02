"""How much should a match in Europe count, and how hard should the close season pull, with and without the clubs that were in Europe? (January 2027)

`EUROPE_SHARE` 0.5 was the best of 0, 0.25, 0.5, 1 and 2 in 48 leagues abroad, but in another engine (`ml/europe_rating.py`: a Kalman filter, where a share
divides the noise), and was carried over to Elo's K and the goals model's step untested. Here the live engine itself (`shipped_cards`: Elo, the goals model and
the blend, every other constant as shipped) is run on every top division abroad, each by itself, and on Norway.

Written before any score was seen:
- **Abroad.** A league's year is made a calendar year, from the middle of one close season to the middle of the next, so the pull falls there as it does here on
  1 January. A club that comes up starts where `europe_rating.LOW` puts it. No squad values, stakes, red cards or play-offs. What was expected of a European match is the live rating's, before the match.
- **Knobs:** the share in Elo and in the goals model (0 to 2), the pull (0 to 50 %, both engines) and the pull of the clubs with a European match since the last one (0 to 50 %), the league's mean held.
- **Chosen** abroad on the league years 2018-2022, by log loss of all league matches abroad, **judged** once on 2023-2026 against what is live (0.5 and 12 %).
  The share first, at the live pull; then the two pulls together at that share; then the share again at those pulls.
- **The share's doubt:** the lowest point of a parabola through the losses, leagues drawn again 2,000 times.
- **Norway** has the same sweeps (2016-2026). Its matches are too few to choose by; a number from abroad is proposed only if it is below 0 abroad in 2023-2026 and not above 0 in Norway.
  The pull is Norway's own to choose, since our close season is not theirs: each season by the seasons before, from 2019; abroad tells whether the clubs in Europe should be treated differently.

Added after the first scores, where no pull for the clubs in Europe was best in every row of every table (`after`):
- that alone, all else as live, with its doubt; and the same for the clubs above their league's mean that were not in Europe: is it Europe, or good clubs?
- OBOS-ligaen's pull in the goals model alone, which seemed to want more, picked each season on those before;
- a share of 0.67, where the parabola is lowest.

    PYTHONPATH=src python experiments/improvements/europe_weight.py [after]

It stretches the pulls and the share that v10.0 shipped: run it on commit f1d4b94. v10.1 changed them.
"""
import bisect
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import product
from pathlib import Path

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import attack_defence, backtest, career
from elitetracker.model import europe_rating as rt
from elitetracker.model.attack_defence import AttackDefence
from elitetracker.model.career import SeasonSlice
from elitetracker.normalize.matches import Match
from elitetracker.sources import europe_results as er

REPLAY, START, POINTS, STEP = backtest.replay, AttackDefence._start_season, career.europe_points, AttackDefence.abroad_step
SHARES = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0)
PULLS = (0.0, 0.06, 0.12, 0.18, 0.25, 0.35, 0.5)
SPLIT, LAST = 2023, 2026
WORKERS = 12


@dataclass(frozen=True)
class Knobs:
    elo: float = 0.5                    # the share, in each engine
    goals: float = 0.5
    pull: float = 0.12
    europe: float | None = None         # the clubs that were in Europe; None: as the others
    obos: tuple[float, float] = (0.12, 0.25)
    good: bool = False                  # `europe` is for the good clubs that were not there instead


class Place:
    """One pool of leagues with what the live engine wants to know of it."""

    def __init__(self, slices, seeds, events, args, abroad):
        self.slices, self.seeds, self.args, self.abroad = slices, seeds, {**args, "europe": events}, abroad
        self.division = {(s.season, str(t)): s.league for s in slices for m in s.matches for t in (m.home_id, m.away_id)}
        self.been = {(int(e.day[:4]) + 1, e.team_id) for e in events}
        days = defaultdict(list)
        for e in events:
            days[e.team_id].append(e.day)
        rows = sorted(((m, s.season, s.league) for s in slices for m in s.matches if m.played), key=lambda r: Match.sort_key(r[0]))
        self.rows = [r for r in rows if r[1] >= args["score_from_season"]]
        ago = lambda day: f"{int(day[:4]) - 1}{day[4:]}"
        self.touched = np.array([any(bisect.bisect_left(days[t], m.date) > bisect.bisect_left(days[t], ago(m.date)) for t in (m.home_id, m.away_id)) for m, _, _ in self.rows])
        self.season, self.league = np.array([r[1] for r in self.rows]), np.array([r[2] for r in self.rows])

    def known(self, season, division):
        """Whether the knobs hold in this year; as live where not (europe_weight_xg.py: the years with xG)."""
        return True

    def settle(self, k, season, before, after, goals):
        """The close season with the knobs' pulls in place of the shipped ones. The shipped move is linear in the pull, so it is stretched."""
        for division, shipped, asked in (("eliteserien", 0.12, k.pull), ("obosligaen", (0.12, 0.25)[goals], k.obos[goals])):
            mine = [t for t in before if self.division.get((season, t)) == division
                    and not (division == "obosligaen" and self.division.get((season - 1, t)) == "eliteserien")]
            if not mine or not self.known(season - 1, division):
                continue
            mean, middle = sum(after[t] for t in mine), sum(before[t] for t in mine) / len(mine)
            for t in mine:
                pull = k.europe if k.europe is not None and division == "eliteserien" and (before[t] > middle and (season, t) not in self.been if k.good else (season, t) in self.been) else asked
                after[t] = before[t] + pull / shipped * (after[t] - before[t])
            lift = (mean - sum(after[t] for t in mine)) / len(mine)
            for t in mine:
                after[t] += lift

    def losses(self, k):
        place = self

        def fresh(season):              # abroad: clubs that were not in the league last year
            return {t for (year, t) in place.division if year == season and (season - 1, t) not in place.division} if place.abroad else set()

        def replay(*args, **kwargs):
            before = None
            for season, slices, ratings, matches in REPLAY(*args, **kwargs):
                if before is not None:
                    new = fresh(season)
                    if new:                                     # the shipped pull had them in its mean: done again without them
                        stay = [t for t in before if (season, t) in place.division and t not in new]
                        mean = sum(before[t] for t in stay) / len(stay)
                        for t in stay:
                            ratings[t] = mean + 0.88 * (before[t] - mean)
                        for t in new:
                            ratings[t] = mean + rt.LOW * rt.POINTS_PER_STRENGTH
                    place.settle(k, season, {t: v for t, v in before.items() if t not in new}, ratings, False)
                yield season, slices, ratings, matches
                for _ in matches:
                    pass
                before = dict(ratings)

        def start(self, season):
            if self.season is None:
                return START(self, season)
            self._count_abroad(bisect.bisect_left(self.europe, f"{season}-01-01", key=lambda event: event.day))
            for t in fresh(season):
                for part in (self.attack, self.defence, self.finishing):
                    part.pop(t, None)
            before = [dict(part) for part in (self.attack, self.defence)]
            START(self, season)
            for part, was in zip((self.attack, self.defence), before):
                place.settle(k, season, was, part, True)

        def points(event, config):
            career.EUROPE_SHARE = k.elo if place.known(int(event.day[:4]), "eliteserien") else rt.EUROPE_SHARE
            return POINTS(event, config)

        def step(self, event):
            attack_defence.EUROPE_SHARE = k.goals if place.known(int(event.day[:4]), "eliteserien") else rt.EUROPE_SHARE
            return STEP(self, event)

        backtest.replay, AttackDefence._start_season, career.europe_points, AttackDefence.abroad_step = replay, start, points, step
        card = backtest.shipped_cards(self.slices, self.seeds, **self.args)[1].losses
        backtest.replay, AttackDefence._start_season, career.europe_points, AttackDefence.abroad_step = REPLAY, START, POINTS, STEP
        career.EUROPE_SHARE = attack_defence.EUROPE_SHARE = rt.EUROPE_SHARE
        return np.array([card[m.match_id] for m, _, _ in self.rows])


def norway(make=Place):
    args = dict(score_from_season=2016, shots=pl.shot_table(), values=pl.market_values(), stakes=pl.prediction_shifts(), playoffs=pl.playoff_played(), reds=pl.red_table(),
                threat=pl.threat_table(), counts=pl.shot_count_table(), box_gaps=pl.box_gap_table())
    return make(pl.load_slices(), {t: s.rating for t, s in pl.seed_ratings().items()}, list(pl.europe_events()), args, False)


def abroad(make=Place, first_year=0, threat=lambda r: None):
    """Every other country's top division as a Place of its own. `threat`: a result -> its xT, or None."""
    known = er.world(Path("data"), [(s.season, s.matches) for s in pl.load_slices() if s.league == "eliteserien"], pl.shot_table(), {})
    events, leagues, out = defaultdict(list), defaultdict(lambda: defaultdict(list)), {}
    for m in known.found.meetings:
        r = m.result
        if r.home_goals is not None:
            for club, gap, goals, xg in ((r.home, m.gap, (r.home_goals, r.away_goals), r.xg), (r.away, -m.gap, (r.away_goals, r.home_goals), r.xg and r.xg[::-1])):
                events[known.country.get(club)].append(rt.european_event(r.day, club, gap, goals, xg))
    for r in known.results:
        if r.comp is None and r.home_goals is not None and r.country != "NOR":
            leagues[r.country][r.season].append(r) if r.season >= first_year else None
    for n, years in leagues.items():
        span = {y: (date.fromisoformat(min(r.day for r in rows)), date.fromisoformat(max(r.day for r in rows))) for y, rows in years.items()}
        order = sorted(span)
        if len(order) < 4:
            continue
        begins = {y: span[y][0] - timedelta(days=30) if y - 1 not in span else span[y - 1][1] + (span[y][0] - span[y - 1][1]) / 2 for y in order}
        on = lambda y, day: (date(y, 1, 1) + timedelta(days=max(0, min(364, (date.fromisoformat(day) - begins[y]).days)))).isoformat()
        slices, shots, danger, number = [], {}, {}, 0
        for y in order:
            rows = []
            for r in sorted(years[y], key=lambda r: r.day):
                number += 1
                key = f"{n}{number:06d}"
                rows.append(Match(key, on(y, r.day), None, r.home, r.away, r.home_goals, r.away_goals, True, home_id=r.home, away_id=r.away))
                if r.xg:
                    shots[key] = tuple(r.xg)
                if xt := threat(r):
                    danger[key] = xt
            slices.append(SeasonSlice("eliteserien", n, y, rows))
        mine = []
        for e in events[n]:
            year = next((y for y in reversed(order) if begins[y] <= date.fromisoformat(e.day)), None)
            if year is not None:
                mine.append(rt.EuropeanEvent(on(year, e.day), e.team_id, e.beyond, e.goals, e.expected, e.xg))
        first = {t: 1500.0 for m in slices[0].matches for t in (m.home_id, m.away_id)}
        out[n] = make(slices, first, sorted(mine, key=lambda e: e.day), dict(score_from_season=max(2018, order[0] + 2), shots=shots, threat=danger), True)
    return out


def work(job):
    n, knobs = job
    return [PLACES[n].losses(k) for k in knobs]


def load():
    global PLACES
    PLACES = {**abroad(), "NOR": norway()}


def sweep(pool, knobs, only=None):
    """Knobs -> (losses abroad in one row, losses in Norway)."""
    knobs = list(dict.fromkeys(knobs))
    names = only or sorted(PLACES, key=lambda n: -len(PLACES[n].rows) - 10000 * (n == "NOR"))
    parts = {n: part for n, part in zip(names, pool.map(work, [(n, knobs) for n in names]))}
    return {k: (None if only else np.concatenate([parts[n][i] for n in NAMES]), parts["NOR"][i]) for i, k in enumerate(knobs)}


def told(d):
    return f"{d.mean():+.5f} (t {d.mean() / d.std(ddof=1) * len(d) ** .5:+.1f})" if d.std() else "+0.00000"


def lowest(shares, sums):
    """The parabola's lowest point through the losses at the shares to 1.5, kept within 0 and 2."""
    a, b, _ = np.polyfit(shares, sums, 2)
    return min(2.0, max(0.0, -b / (2 * a))) if a > 0 else float(shares[int(np.argmin(sums))])


def main():
    global NAMES
    load()
    NAMES = sorted(n for n in PLACES if n != "NOR")
    nor = PLACES["NOR"]
    season, touched = (np.concatenate([getattr(PLACES[n], f) for n in NAMES]) for f in ("season", "touched"))
    nation = np.concatenate([[n] * len(PLACES[n].rows) for n in NAMES])
    clubs = sum(1 for n in NAMES for year, t in PLACES[n].been if (year, t) in PLACES[n].division and year >= 2018)
    top = nor.league == "eliteserien"
    print(f"abroad: {len(NAMES)} leagues, {len(season)} matches, {touched.sum()} with a club in Europe the year before, {sum(len(PLACES[n].args['europe']) for n in NAMES)} club matches in Europe, {clubs} club close seasons after one")
    live, past, late = Knobs(), season < SPLIT, season >= SPLIT
    with ProcessPoolExecutor(WORKERS, initializer=load) as pool:
        def share(pull, europe):
            at = lambda e, g: Knobs(e, g, pull, europe)
            L = sweep(pool, [live, *(at(s, s) for s in SHARES), *(at(e, g) for e, g in product(SHARES[:6], repeat=2) if 0.5 in (e, g))])
            a0, n0 = L[live]
            print(f"\n== the share, pull {pull:.0%}, clubs from Europe {'the same' if europe is None else f'{europe:.0%}'}; against live")
            for s in SHARES:
                a, n = (x - y for x, y in zip(L[at(s, s)], (a0, n0)))
                print(f"  {s:<5} abroad, with a club from Europe: chosen on {told(a[past & touched])}, judged on {told(a[late & touched])}; neither {told(a[~touched])} | Eliteserien {told(n[top])}, 2021 on {told(n[top & (nor.season >= 2021)])}, its clubs from Europe {told(n[top & nor.touched])}")
            for name, f in (("Elo's alone, goals 0.5", lambda s: at(s, 0.5)), ("the goals' alone, Elo 0.5", lambda s: at(0.5, s))):
                print(f"  {name}: " + "  ".join(f"{s}: {(L[f(s)][0] - a0)[touched].mean():+.5f}" for s in SHARES[:6]))
            few = SHARES[:6]
            total = {n: np.array([(L[at(s, s)][0] - a0)[touched & (nation == n)].sum() for s in few]) for n in NAMES}
            rng = np.random.default_rng(0)
            draws = [lowest(few, sum(total[n] for n in rng.choice(NAMES, len(NAMES)))) for _ in range(2000)]
            years = np.unique(nor.season)
            home = {y: np.array([(L[at(s, s)][1] - n0)[top & (nor.season == y)].sum() for s in few]) for y in years}
            ours = [lowest(few, sum(home[y] for y in rng.choice(years, len(years)))) for _ in range(2000)]
            print(f"  lowest point abroad {lowest(few, sum(total.values())):.2f}, 95 % {np.quantile(draws, .025):.2f} to {np.quantile(draws, .975):.2f}; Norway {lowest(few, sum(home.values())):.2f}, 95 % {np.quantile(ours, .025):.2f} to {np.quantile(ours, .975):.2f}")
            return min(SHARES, key=lambda s: L[at(s, s)][0][past].sum())
        s = share(0.12, None)
        print(f"  CHOSEN abroad on 2018-2022: {s}")

        grid = {(p, e): Knobs(s, s, p, e) for p in PULLS for e in (None, *PULLS)}
        L = sweep(pool, [live, *grid.values()])
        a0, n0 = L[live]
        for label, f in (("abroad, all matches, chosen on 2018-2022", lambda a, n: a[past]), ("abroad, all matches, judged on 2023-2026", lambda a, n: a[late]), ("Eliteserien 2016-2026", lambda a, n: n[top]), ("Eliteserien 2021-2026", lambda a, n: n[top & (nor.season >= 2021)])):
            print(f"\n== the pull at share {s}, {label}: log loss x 100,000 against live\n  down: the others, across: the clubs from Europe\n         same " + "".join(f"{e:>8.0%}" for e in PULLS))
            for p in PULLS:
                print(f"  {p:>4.0%}" + "".join(f"{1e5 * f(*(x - y for x, y in zip(L[grid[p, e]], (a0, n0)))).mean():>8.0f}" for e in (None, *PULLS)))
        one = min(PULLS, key=lambda p: L[grid[p, None]][0][past].sum())
        both = min(((p, e) for p in PULLS for e in PULLS), key=lambda q: L[grid[q]][0][past].sum())
        print(f"\n  chosen abroad: one pull {one:.0%}; two {both[0]:.0%} and {both[1]:.0%} for the clubs from Europe")
        for name, q in (("one", (one, None)), ("two", both)):
            d = L[grid[q]][0] - a0
            print(f"    {name}: judged on {told(d[late])}, Eliteserien {told((L[grid[q]][1] - n0)[top])}")
        d = L[grid[both]][0] - L[grid[one, None]][0]
        print(f"    two against one, judged on: {told(d[late])}; with a club from Europe {told(d[late & touched])}; better in {sum(d[nation == n].mean() < 0 for n in NAMES)} of {len(NAMES)} leagues")
        for name, options in (("one pull", [(p, None) for p in PULLS]), ("two pulls", [(p, e) for p in PULLS for e in PULLS])):
            picks = {T: min(options, key=lambda q: L[grid[q]][1][top & (nor.season < T)].sum()) for T in range(2019, LAST + 1)}
            d = np.concatenate([(L[grid[q]][1] - n0)[top & (nor.season == T)] for T, q in picks.items()])
            print(f"  Eliteserien, {name} picked each season on those before: {told(d)}; {picks}")

        pairs = {(a, b): Knobs(s, s, obos=(a, b)) for a in PULLS for b in PULLS}
        L = sweep(pool, [Knobs(s, s), *pairs.values()], ["NOR"])
        n0, low = L[Knobs(s, s)][1], ~top
        for since in (2016, 2021):
            print(f"\n== OBOS-ligaen, its own pulls, {since}-2026: log loss x 100,000 against live (12 % and 25 %)\n  down: Elo, across: the goals model\n       " + "".join(f"{b:>8.0%}" for b in PULLS))
            for a in PULLS:
                print(f"  {a:>4.0%} " + "".join(f"{1e5 * (L[pairs[a, b]][1] - n0)[low & (nor.season >= since)].mean():>8.0f}" for b in PULLS))
        picks = {T: min(pairs, key=lambda q: L[pairs[q]][1][low & (nor.season < T)].sum()) for T in range(2019, LAST + 1)}
        print(f"  picked each season on those before: {told(np.concatenate([(L[pairs[q]][1] - n0)[low & (nor.season == T)] for T, q in picks.items()]))}; {picks}")

        print("\nThe share again at the pulls chosen abroad")
        print(f"  CHOSEN abroad on 2018-2022: {share(*both)}")


def after():
    global NAMES
    load()
    NAMES = sorted(n for n in PLACES if n != "NOR")
    nor = PLACES["NOR"]
    season, touched = (np.concatenate([getattr(PLACES[n], f) for n in NAMES]) for f in ("season", "touched"))
    nation = np.concatenate([[n] * len(PLACES[n].rows) for n in NAMES])
    top, late, recent = nor.league == "eliteserien", season >= SPLIT, nor.season >= 2021
    asked = {"no pull for the clubs in Europe": Knobs(europe=0.0), "half the pull for them": Knobs(europe=0.06), "no pull for good clubs not in Europe": Knobs(europe=0.0, good=True),
             "share 0.67": Knobs(0.67, 0.67), "share 0.67 and no pull for the clubs in Europe": Knobs(0.67, 0.67, europe=0.0)}
    harder = {b: Knobs(obos=(0.12, b)) for b in (0.25, 0.3, 0.35, 0.4, 0.5)}
    with ProcessPoolExecutor(WORKERS, initializer=load) as pool:
        L, O = sweep(pool, [Knobs(), *asked.values()]), sweep(pool, harder.values(), ["NOR"])
    for name, k in asked.items():
        a, n = (x - y for x, y in zip(L[k], L[Knobs()]))
        by = [n[top & (nor.season == y)].mean() for y in np.unique(nor.season)]
        print(f"{name}\n  abroad 2018-2022 {told(a[~late])}, 2023-2026 {told(a[late])}, with a club from Europe {told(a[touched])}, better in {sum(a[nation == c].mean() < 0 for c in NAMES)} of {len(NAMES)} leagues"
              f"\n  Eliteserien {told(n[top])}, 2021 on {told(n[top & recent])}, 2023 on {told(n[top & (nor.season >= 2023)])}, its clubs from Europe {told(n[top & nor.touched])}, better in {sum(v < 0 for v in by)} of {len(by)} seasons; OBOS-ligaen {told(n[~top])}")
    base = O[harder[0.25]][1]
    for b, k in harder.items():
        d = O[k][1] - base
        print(f"OBOS-ligaen, goals model {b:.0%}: {told(d[~top])}, 2021 on {told(d[~top & recent])}, 2023 on {told(d[~top & (nor.season >= 2023)])} | " + " ".join(f"{1e5 * d[~top & (nor.season == y)].mean():+.0f}" for y in np.unique(nor.season)))
    picks = {T: min(harder, key=lambda b: O[harder[b]][1][~top & (nor.season < T)].sum()) for T in range(2019, LAST + 1)}
    print("  picked each season on those before:", told(np.concatenate([(O[harder[b]][1] - base)[~top & (nor.season == T)] for T, b in picks.items()])), picks)


if __name__ == "__main__":
    after() if sys.argv[1:] == ["after"] else main()
