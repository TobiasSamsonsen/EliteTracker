"""Do the one rating's changes, which are not zero-sum, move the ratings over the years? (January 2027)

The owner asked, on v10.1. Two looks, with the live code (`model.europe_rating`):
- **History:** the mean and the spread of the ratings by year since 2015, and what their parts did (form at home, own in Europe, the league's level).
- **Made-up worlds** where no club ever gets better or worse, 60 seasons: what the ratings' mean, spread and error then do is the model's own doing.
  `norway`: the two divisions and sixteen clubs below them, which come up at random; `europe`: twenty leagues and UEFA's competition over them.

    PYTHONPATH=src python experiments/improvements/rating_drift.py

The live run it starts from is v10.1's: run it on commit 6a1436d. v10.2 changed the levels in the ratings' run.
"""
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from elitetracker.model import europe_rating as R

YEARS, P = 60, R.POINTS_PER_STRENGTH
MARKS = (5, 10, 20, 30, 40, 50, 60)


def play(rng, gap, mu=1.38):
    lam = mu * np.exp([gap / 2, -gap / 2])
    return *map(int, rng.poisson(lam)), tuple(float(v) for v in lam * np.exp(rng.normal(0, 0.35, 2)))


def rounds(clubs):
    """Home and away, a round a week."""
    c, out, n = list(clubs), [], len(clubs)
    for k in range(n - 1):
        out.append([(c[i], c[n - 1 - i]) if (k + i) % 2 else (c[n - 1 - i], c[i]) for i in range(n // 2)])
        c = [c[0], c[-1], *c[1:-1]]
    return out + [[(a, h) for h, a in day] for day in out]


def table(rng, clubs, truth, at):
    points, days = dict.fromkeys(clubs, 0.0), []
    for w, pairs in enumerate(rounds(clubs)):
        day = []
        for h, a in pairs:
            hg, ag, xg = play(rng, truth[h] - truth[a] + R.EDGE)
            points[h] += 3 * (hg > ag) + (hg == ag) + (hg - ag) / 100
            points[a] += 3 * (ag > hg) + (hg == ag) + (ag - hg) / 100
            day.append((h, a, hg, ag, xg))
        days.append((str(np.datetime64(f"{at}-03-20") + 7 * w), day))
    return sorted(clubs, key=lambda c: -points[c]), days


def norway(seed):
    rng = np.random.default_rng(seed)
    truth = {str(i): v for i, v in enumerate(np.r_[rng.normal(0, 0.4, 16), rng.normal(-0.7, 0.3, 16), rng.normal(-1.0, 0.3, 16)])}
    tiers = [[str(i) for i in range(k, k + 16)] for k in (0, 16, 32)]
    filt, out = R.Divisions(), []
    for n in range(YEARS):
        if n:
            filt.winter()
        for tier in (0, 1):
            for c in tiers[tier]:
                filt.enter(c, tier, *((0.0, R.S_START) if not n else ()))
        seasons = [table(rng, tiers[t], truth, 2000 + n) for t in (0, 1)]
        for (day, first), (_, second) in zip(seasons[0][1], seasons[1][1]):
            filt.play(day, [(R.Result(day, h, a, hg, ag, n, xg=xg), t) for t, b in ((0, first), (1, second)) for h, a, hg, ag, xg in b])
        for t in (0, 1):
            est, true = np.array([filt.form(c) for c in tiers[t]]), np.array([truth[c] for c in tiers[t]])
            out.append((t, n + 1, est.mean(), true.mean(), est.std(), true.std(), np.sqrt(np.mean(((est - est.mean()) - (true - true.mean())) ** 2))))
        (one, _), (two, _) = seasons
        up = list(rng.permutation(tiers[2]))
        tiers = [one[:-2] + two[:2], two[2:-2] + one[-2:] + up[:2], up[2:] + two[-2:]]
    return np.array(out)


def continent(seed, leagues=20, size=12):
    rng = np.random.default_rng(1000 + seed)
    level = np.linspace(0.8, -0.8, leagues)
    country = {f"{n}-{i}": f"L{n}" for n in range(leagues) for i in range(size)}
    form = {c: v for c, v in zip(country, rng.normal(0, 0.4, len(country)))}
    own = {c: v for c, v in zip(country, rng.normal(0, 0.1, len(country)))}
    clubs = {n: [f"{n}-{i}" for i in range(size)] for n in range(leagues)}
    for n in clubs:
        mean = np.mean([form[c] for c in clubs[n]])
        form.update({c: form[c] - mean for c in clubs[n]})
    truth = {c: level[int(c.split("-")[0])] + form[c] + own[c] for c in country}
    results, last = [], None
    for n in range(YEARS):
        order, now = {}, []
        for k, cs in clubs.items():
            order[k], days = table(rng, cs, form, 2000 + n)
            now += [R.Result(day, h, a, hg, ag, n, f"L{k}", None, xg) for day, b in days for h, a, hg, ag, xg in b]
        if last:
            entered = [c for k in clubs for c in last[k][:3]]
            for w in range(8):                       # eight rounds against clubs of other leagues, in their season
                entered, day = list(rng.permutation(entered)), str(np.datetime64(f"{2000 + n}-04-01") + 21 * w)
                for h, a in zip(entered[::2], entered[1::2]):
                    if country[h] != country[a]:
                        hg, ag, xg = play(rng, truth[h] - truth[a] + R.E_EDGE)
                        now.append(R.Result(day, str(h), str(a), hg, ag, n, None, "cl", xg))
        results += now
        last = order
    results.sort(key=lambda r: (r.day, r.home))
    forms, seen = R.league_forms(results), {}

    def on_day(day, played, was, standing):
        seen[int(day[:4]) - 1999] = {c: standing(c) for c in country}
    R.europe(results, country, forms, {f"L{k}": float(np.exp(level[k] / 0.22037 * 0.3)) for k in clubs}, 1.0, (), on_day)
    out, per = [], (size - 1) * 2
    for y, stand in seen.items():
        est = np.array([stand[c] + forms[c][1][min(y * per, len(forms[c][1])) - 1] for c in country])
        true = np.array([truth[c] for c in country])
        out.append((0, y, est.mean(), true.mean(), est.std(), true.std(), np.sqrt(np.mean(((est - est.mean()) - (true - true.mean())) ** 2))))
    return np.array(out)


def tell(title, runs, tier):
    a = np.array([r[r[:, 0] == tier] for r in runs])               # world, year, number
    bias = (a[:, :, 2] - a[:, :, 3]) * P
    bias -= bias[:, a[0, :, 1] == MARKS[0]]
    print(f"\n{title}: {len(a)} worlds, points. mean rating less the true mean since year 5 (+- its spread between worlds) | spread of ratings / true | error of one club")
    for y in MARKS:
        k = a[0, :, 1] == y
        b = bias[:, k].ravel()
        print(f"  year {y:<3} {b.mean():+6.1f} +-{b.std(ddof=1):4.1f} | {(a[:, k, 4] * P).mean():5.1f} / {(a[:, k, 5] * P).mean():5.1f} | {(a[:, k, 6] * P).mean():4.1f}")
    x = a[0, :, 1]
    late = x >= 10
    slope = np.array([np.polyfit(x[late], b[late], 1)[0] for b in bias])
    print(f"  trend from year 10: {slope.mean():+.2f} points a year (t {slope.mean() / slope.std(ddof=1) * len(slope) ** .5:+.1f})")


def history():
    import europe_goal_share as g
    g.load()
    w, seen = g.W["world"], {}

    def on_day(day, played, was, now):
        seen[day[:4]] = {c: (now("", n), now(c)) for c, n in w.country.items() if n in levels}
    levels = {n for c, n in w.country.items() if c in {x for r in w.results if r.comp for x in (r.home, r.away)}}
    whole = R.europe(w.results, w.country, w.home, w.coefficients, 1.0, {"NOR"}, on_day)
    at = {}
    for r in w.results:
        if r.comp is None and r.country in levels:
            at.setdefault((r.day[:4], r.country), set()).update((r.home, r.away))
    lines = ["\nhistory, points: every top division's clubs | Eliteserien: mean = form at home + league's level + own in Europe | spread"]
    for y in sorted(seen):
        def part(nations):
            got = []
            for n in nations:
                for c in at.get((y, n), ()):
                    days, mean, _ = w.home.get(c, ((), (), ()))
                    i = np.searchsorted(days, f"{y}-12-31", "right") - 1 if days else -1
                    if i >= 0:
                        lev, both = seen[y][c]
                        got.append((mean[i], lev, both - lev))
            return np.array(got) * P
        steady = [n for n in sorted(levels) if all((str(z), n) in at for z in range(2016, 2027))]
        e, no = part(steady), part(["NOR"])
        if len(e) and len(no):
            lines.append(f"  {y} {len(steady)} leagues {1500 + e.sum(1).mean():.0f} (form {e[:, 0].mean():+.0f}, level {e[:, 1].mean():+.0f}, own {e[:, 2].mean():+.0f}), spread {e.sum(1).std():.0f}"
                         f" | {1500 + no.sum(1).mean():.0f} = 1500 {no[:, 0].mean():+.0f} {no[:, 1].mean():+.0f} {no[:, 2].mean():+.0f} | {no.sum(1).std():.0f}")
    # Where the rise comes from: the levels of all countries together, and whether the gap that opens is there in the results.
    steady, rest = set(steady), levels - set(steady)
    of = lambda y, ns: np.mean([next(v[0] for c, v in seen[y].items() if w.country[c] == n) for n in ns]) * P
    lines += ["", f"level, points: all {len(levels)} countries | the {len(steady)} leagues above | the other {len(rest)} | Norway"]
    lines += [f"  {y} {of(y, levels):+7.2f} | {of(y, steady):+5.0f} | {of(y, rest):+5.0f} | {of(y, ['NOR']):+5.0f}" for y in sorted(seen)]
    lines += ["", "goals a match, seen less expected before the day (+- its error), for the side named first"]
    for title, a, b in (("the leagues above against the others", steady, rest), ("Norway against all", {"NOR"}, levels - {"NOR"})):
        for lo, hi in ((2015, 2018), (2019, 2022), (2023, 2026)):
            d, e = [], []
            for m in whole.meetings:
                r = m.result
                h, v = w.country.get(r.home), w.country.get(r.away)
                if r.home_goals is not None and lo <= r.season <= hi and ((h in a and v in b) or (v in a and h in b)):
                    sign = 1 if h in a else -1
                    e.append(sign * 2 * R.MU * np.sinh(m.gap / 2))
                    d.append(sign * (r.home_goals - r.away_goals) - e[-1])
            lines.append(f"  {title} {lo}-{hi}: {len(d)} matches, expected {np.mean(e):+.2f}, seen less that {np.mean(d):+.3f} +-{np.std(d) / len(d) ** .5:.3f}")
    return "\n".join(lines)


def main():
    began = time.time()
    with ProcessPoolExecutor(6) as pool:
        h = pool.submit(history)
        e = [pool.submit(continent, s) for s in range(10)]
        n = [pool.submit(norway, s) for s in range(40)]
        print(h.result())
        n, e = [f.result() for f in n], [f.result() for f in e]
    tell("Norway alone, the first division", n, 0)
    tell("Norway alone, the second", n, 1)
    tell("Europe, every club of twenty leagues", e, 0)
    print(f"{time.time() - began:.0f} s")


if __name__ == "__main__":
    main()
