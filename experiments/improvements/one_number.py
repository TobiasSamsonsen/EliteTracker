"""Can a club have one number everywhere: the European list's method as the site's only rating? (January 2027)

After `europe_fair.py`. The list goes by the filters of `model/europe_rating.py`, the table by the site's Elo, so Bodø/Glimt is 1879 on one and 1964 in the other. The owner asked whether one scale is not possible. In Europe a club's
number with all of its lead at home in it (BETA 1) and its own rating there cost +0.00107 log loss (t +1.6). Not known: what the filters are worth in the league, where the site's rating is half of the odds.

Written before any score was seen:
- The number: 257 points x (form in the league + the club's own rating in Europe). Nothing is fitted: the site's home advantage, draws, surface, stakes, goals model and blend as they are; only the Elo's gap between the two clubs is swapped. What is known is
  from before the match's day.
- `joint`: one filter over Eliteserien and OBOS-ligaen, where a club takes its number along when it moves. `apart`: Eliteserien by its own filter, as the list and the odds in Europe have it, OBOS-ligaen by the joint one. Each also without the clubs' own rating in Europe.
- Scored: the published odds, and the rating's own, log loss against v10.1. Seasons with xG: Eliteserien 2021-2026, OBOS-ligaen 2024-2026. The others are shown and do not count.
- Abroad, for power: the filters against the site's Elo (v10.1's rules) on league matches of leagues with xG, by the gap alone, each through a curve of its own taught on the seasons before. The filters' constants were chosen on seasons to 2022/23, the Elo's on
  Norway, so 2024/25 on is the fair part.
- The rule: it can take over if the published odds on the two divisions' xG seasons together are not worse by more than 0.0005 and not by t 2. Of the two forms, the one with the better rating of its own.

    PYTHONPATH=src python experiments/improvements/one_number.py
"""
import inspect
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import europe_fair as ef
import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import backtest
from elitetracker.model import europe_rating as rt
from elitetracker.model.elo import era_config, updated_pair
from elitetracker.sources import europe_results as er

W, SEEN, REPLAY = ef.W, [], backtest.replay
FORMS = ("joint", "apart")


def seeing(name):
    """`league_forms` or `second_forms` with every match's gap before it noted, the home edge out of it."""
    if name == "second_forms":
        space = dict(vars(rt))

        class Seen(rt.Divisions):
            def play(self, day, batch):
                SEEN.extend((r, self.form(r.home) - self.form(r.away)) for r, _ in batch)
                super().play(day, batch)
        space["Divisions"] = Seen
        exec(inspect.getsource(rt.second_forms), space)
        return space[name]
    code, old = inspect.getsource(rt.league_forms), "                H[i, h], H[i, a] = 1, -1\n"
    assert code.count(old) == 1
    space = dict(vars(rt), note=lambda r, x, h, a: SEEN.append((r, float(x[h] - x[a]))))
    exec(code.replace(old, old + "                note(r, x, h, a)\n"), space)
    return space[name]


def noted(name, *args):
    SEEN.clear()
    seeing(name)(*args)
    return {(r.day, r.home, r.away): g for r, g in SEEN}


def abroad():
    """(club, day) -> its own rating in Europe as it stood before that day."""
    days, states, update = sorted({r.day for r in W["results"] if r.comp and r.home_goals is not None}), [], rt._update

    def keep(*args):
        x, P = update(*args)
        states.append(x.copy())
        return x, P
    rt._update = keep
    try:
        rt.europe(W["results"], W["country"], W["forms"], W["coef"])
    finally:
        rt._update = update
    at = {c: i for i, c in enumerate(sorted({c for r in W["results"] if r.comp for c in (r.home, r.away)}))}
    assert len(states) == len(days)
    return lambda club, day: float(states[i - 1][at[club]]) if club in at and (i := bisect_left(days, day)) else 0.0


def load():
    ef.load()
    W["slices"] = pl.load_slices()
    xg = pl.shot_table()
    rows = {lg: er.norwegian([(s.season, s.matches) for s in W["slices"] if s.league == lg], xg, pl.touches_table()) for lg in ("eliteserien", "obosligaen")}
    first, second = (sorted(v, key=lambda r: (r.day, r.home)) for v in rows.values())
    joint, own, W["own"] = noted("second_forms", first, second, rt.league_forms(first)), {}, abroad()
    alone = noted("league_forms", first)
    ids = {(m.date, str(m.home_id), str(m.away_id)): m.match_id for s in W["slices"] for m in s.matches if m.played}
    W["gaps"] = {"joint": {ids[k]: g for k, g in joint.items()}, "apart": {ids[k]: alone.get(k, g) for k, g in joint.items()}}
    W["lead"] = {ids[k]: W["own"](k[1], k[0]) - W["own"](k[2], k[0]) for k in joint}


def published(job, since=2016):
    """(the rating's own losses, the published odds'), a match each, with the Elo's gap swapped for the form's."""
    form, own = job
    args = dict(score_from_season=since, shots=pl.shot_table(), values=pl.market_values(), stakes=pl.prediction_shifts(), playoffs=pl.playoff_played(), reds=pl.red_table(), threat=pl.threat_table(),
                counts=pl.shot_count_table(), box_gaps=pl.box_gap_table(), europe=list(pl.europe_events()))
    gaps, missing = W["gaps"].get(form, {}), []

    def swapped(*a, **k):
        for season, in_season, ratings, matches in REPLAY(*a, **k):
            def told(matches=matches):
                for match, before in matches:
                    gap = gaps.get(match.match_id)
                    if gap is None:
                        missing.append(match.match_id)
                        yield match, before
                    else:
                        yield match, (1500.0 + rt.POINTS_PER_STRENGTH * (gap + own * W["lead"][match.match_id]), 1500.0)
            yield season, in_season, ratings, told()
    backtest.replay = swapped if form else REPLAY
    elo, shown = backtest.shipped_cards(W["slices"], {t: s.rating for t, s in pl.seed_ratings().items()}, **args)
    backtest.replay = REPLAY
    return elo.losses, shown.losses, len(missing)


def site_abroad(n):
    """(match -> the site's Elo gap before it) for a league abroad: `ef.engine` with each match's gap noted."""
    code, out = inspect.getsource(ef.engine), {}
    old = "            R[r.home], R[r.away] = updated_pair("
    assert code.count(old) == 1
    space = dict(vars(ef), note=lambda r, g: out.__setitem__((r.day, r.home, r.away), g), era_config=era_config, updated_pair=updated_pair)
    exec(code.replace(old, "            note(r, R[r.home] - R[r.away])\n" + old), space)
    space["engine"](n, "v10.1")
    return out


def leagues_abroad(pool):
    lands = sorted({n for n, y in W["full"] if y >= ef.FIRST and n != "NOR"})
    elo = {(n, *k): g for n, gaps in zip(lands, pool.map(site_abroad, lands)) for k, g in gaps.items()}
    rows = [(r, g) for r, g in SEEN_ABROAD if (r.country, r.day, r.home, r.away) in elo]
    s, y = np.array([r.season for r, _ in rows]), np.array([ef.outcome(r) for r, _ in rows])
    full = np.array([(r.country, r.season) in W["full"] and (r.country, r.season - 1) in W["full"] for r, _ in rows])
    own = np.array([W["own"](r.home, r.day) - W["own"](r.away, r.day) for r, _ in rows])
    form, ground = np.array([g for _, g in rows]), np.ones(len(rows))
    gaps = {"the site's Elo": np.array([elo[r.country, r.day, r.home, r.away] for r, _ in rows]) / rt.POINTS_PER_STRENGTH, "the filters": form, "the filters and the clubs' own in Europe": form + own}

    def lost(g):
        """Each season by a curve taught on the ones before it with xG."""
        out = np.zeros(len(g))
        for cut in range(ef.FIRST, s.max() + 1):
            k, now = (s < cut) & (s >= 2018), s == cut
            out[now] = ef.loss(curve(g[k], y[k]), g[now], ground[now], y[now])
        return out
    L, base = {name: lost(g) for name, g in gaps.items()}, "the site's Elo"
    print(f"\n== Abroad, league matches by the gap alone, {len(lands)} leagues with xG: log loss against the site's Elo's")
    for label, k in (("2021/22-2023/24", full & (s >= 2021) & (s < 2024)), ("2024/25 on", full & (s >= 2024))):
        lands_k = np.array([r.country for r, _ in rows])[k]
        for name in list(gaps)[1:]:
            d = (L[name] - L[base])[k]
            print(f"  {label} ({k.sum()}): the Elo {L[base][k].mean():.4f} | {name} {ef.say(d)}, better in {sum(d[lands_k == n].mean() < 0 for n in set(lands_k))} of {len(set(lands_k))} leagues")
    score = np.array([(1.0, 0.5, 0.0)[v] for v in y])
    k = full & (s >= 2021)
    print("  100 points are worth: " + " | ".join(f"{name} {ef.worths(g[k][:, None], ground[k], score[k])[0]}" for name, g in gaps.items()))


def curve(g, y):
    return ef.teach(g, np.ones(len(g)), y)


SEEN_ABROAD = []


def main():
    load()
    SEEN.clear()
    seeing("league_forms")(W["results"])
    SEEN_ABROAD[:] = SEEN
    jobs = [(None, 0), *[(form, own) for form in FORMS for own in (1, 0)]]
    with ProcessPoolExecutor(6, initializer=load) as pool:
        waiting = pool.map(published, jobs)
        leagues_abroad(pool)
        got = dict(zip(jobs, waiting))
    season = {m.match_id: (s.season, s.league) for s in W["slices"] for m in s.matches}
    ids = list(got[None, 0][0])
    y, top = np.array([season[i][0] for i in ids]), np.array([season[i][1] == "eliteserien" for i in ids])
    sets = [("both divisions, xG", (top & (y >= 2021)) | (~top & (y >= 2024))), ("Eliteserien 2021-26", top & (y >= 2021)), ("2021-23", top & (y >= 2021) & (y < 2024)), ("2024-26", top & (y >= 2024)), ("OBOS 2024-26", ~top & (y >= 2024)),
            ("OBOS 2021-23", ~top & (y >= 2021) & (y < 2024)), ("before xG", y < 2021)]
    for which, name in ((1, "The published odds"), (0, "The rating's own odds")):
        L = {j: np.array([v[which][i] for i in ids]) for j, v in got.items()}
        print(f"\n== {name}, log loss against v10.1: " + ", ".join(f"{n} {k.sum()} ({L[None, 0][k].mean():.4f})" for n, k in sets))
        for j in jobs[1:]:
            print(f"  {j[0]}, own in Europe {'yes' if j[1] else 'no '} | " + " | ".join(f"{n} {ef.say((L[j] - L[None, 0])[k])}" for n, k in sets))
    print("matches without a number of the filters':", {j: v[2] for j, v in got.items()})
    score = lambda m: 1.0 if m.home_goals > m.away_goals else 0.5 if m.home_goals == m.away_goals else 0.0
    rows = [(W["gaps"]["joint"][m.match_id] + W["lead"][m.match_id], score(m), s.league) for s in W["slices"] for m in s.matches if m.match_id in W["lead"] and s.season >= (2021 if s.league == "eliteserien" else 2024)]
    for league in ("eliteserien", "obosligaen"):
        g, v = (np.array([r[i] for r in rows if r[2] == league]) for i in (0, 1))
        print(f"100 points of the joint number are worth in {league}: {ef.worths(g[:, None], np.ones(len(g)), v)[0]}")


if __name__ == "__main__":
    main()
