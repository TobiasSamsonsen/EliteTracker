"""Should goals count more than xG in what a match in Europe does to a rating? (January 2027)

The owner, on Viking - Bayern München 3-3 (xG 0.6-3.5), which moved Viking by 0.0: it looks wrong. Live, the margin a match in UEFA's competitions
showed is 34 % goals and 66 % xG (`europe_rating.E_XG`), with the noise times 1.02 (`E_NOISE_XG`).

Written before any score was seen:
- **The test.** Goals' share 0.2 to 1, each at five sizes of the noise with xG, through the live run that places every club (BETA 1, the ratings'). Scored: log loss of win, draw and loss in the next
  matches, two Poissons on the gap before the day, UEFA's league phases and knockouts from 2021/22 on, the seasons with xG. Nothing else is changed.
- **Chosen** on 2021/22-2023/24 (share and noise together), **judged** on 2024/25-2026/27. Beside it each share at the live noise and at its own best noise of the choosing seasons.
- **Worth proposing** if the choosing seasons pick more goals than live, and that is below live on the judging seasons too; and the Norwegian odds (both divisions, 2021 on) are not worse. Strict (|t| 2) is told beside it.
- **Checks:** the live constants give the committed `data/europe_ratings.json`; matches before 2021 are the same for every share.

    PYTHONPATH=src python experiments/improvements/europe_goal_share.py

The live run it starts from is v10.1's: run it on commit 6a1436d. v10.2 changed the levels in the ratings' run.
"""
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from elitetracker import pipeline as pl
from elitetracker.model import europe_rating as R
from elitetracker.model.backtest import paired, shipped_cards
from elitetracker.model.career import home_forms
from elitetracker.sources import europe_results as er

DATA, LIVE, WORKERS = Path("data"), (round(1 - R.E_XG, 3), R.E_NOISE_XG), 5
SHARES, NOISES = (0.2, LIVE[0], 0.45, 0.55, 0.65, 0.8, 1.0), (0.5, 0.75, LIVE[1], 1.4, 2.0)
W = {}


def load():
    slices, seeds = pl.load_slices(), {t: s.rating for t, s in pl.seed_ratings().items()}
    xg, touches = pl.shot_table(), pl.touches_table()
    home = home_forms(slices, seeds, shots=json.loads((DATA / "xg.json").read_text(encoding="utf-8"))["matches"], touches=touches, playoffs=pl.playoff_played())
    raw = json.loads((DATA / "xg.json").read_text(encoding="utf-8"))["matches"]
    W.update(slices=slices, seeds=seeds, xg=xg, touches=touches,
             world=er.world(DATA, [(s.season, s.matches) for s in slices if s.league == "eliteserien"], raw, touches, home))


def poisson(gap):
    lam, mu = R.MU * math.exp(gap / 2), R.MU * math.exp(-gap / 2)
    a, b = (np.array([math.exp(-m) * m ** k / math.factorial(k) for k in range(16)]) for m in (lam, mu))
    grid = np.outer(a, b)
    p = np.array([np.tril(grid, -1).sum(), np.trace(grid), np.triu(grid, 1).sum()])
    return p / p.sum()


def run(knob):
    """(season, UEFA match known?, loss) of every match in Europe; the standing of ours as `update_ratings` keeps it; some matches' moves."""
    R.E_XG, R.E_NOISE_XG = 1 - knob[0], knob[1]
    w, standing, moves = W["world"], {}, {}

    def on_day(day, played, was, now):
        for r in played:
            moves[day, r.home, r.away] = [R.POINTS_PER_STRENGTH * (now(c) - was(c)) for c in (r.home, r.away)]
        ours = sorted({c for r in played for c in (r.home, r.away) if w.country.get(c) == "NOR"})
        if ours:
            level = now("", "NOR")
            start = (lambda c: level) if not standing else was
            own = {c: now(c) for c, n in w.country.items() if n == "NOR"}
            standing[day] = [{"": round(level, 4), **{c: round(v, 4) for c, v in sorted(own.items()) if abs(v - level) > 1e-9}}, {c: round(now(c) - start(c), 4) for c in ours}]

    whole = R.europe(w.results, w.country, w.home, w.coefficients, 1.0, {"NOR"}, on_day)
    rows = [(m.result.season, "q" not in m.result.comp, -math.log(poisson(m.gap)[0 if m.result.home_goals > m.result.away_goals else 1 if m.result.home_goals == m.result.away_goals else 2]))
            for m in whole.meetings if m.result.home_goals is not None]
    return knob, np.array(rows), standing, moves


def norway(standing):
    events = [replace(e, standing=standing[e.day][0], moved=standing[e.day][1].get(e.team_id, 0.0)) if e.day in standing else e for e in pl.europe_events()]
    return shipped_cards(W["slices"], W["seeds"], score_from_season=2021, shots=W["xg"], touches=W["touches"], values=pl.market_values(), stakes=pl.prediction_shifts(),
                         playoffs=pl.playoff_played(), reds=pl.red_table(), threat=pl.threat_table(), counts=pl.shot_count_table(), box_gaps=pl.box_gap_table(), europe=events)


def say(d):
    return "0" if not np.abs(d).any() else f"{d.mean():+.5f} (t {d.mean() / d.std(ddof=1) * len(d) ** .5:+.1f})"


def main():
    began = time.time()
    with ProcessPoolExecutor(WORKERS, initializer=load) as pool:
        got = {k: rest for k, *rest in pool.map(run, [(s, n) for s in SHARES for n in NOISES])}
        rows, standing, moves = got[LIVE]
        held = json.loads((DATA / "europe_ratings.json").read_text(encoding="utf-8"))["standing"]
        off = max(abs(standing[d][0].get(c, 9) - v) for d in held for c, v in held[d][0].items())
        season, proper = rows[:, 0], rows[:, 1] == 1
        sets = {"chosen": proper & (season >= 2021) & (season <= 2023), "judged": proper & (season >= 2024), "qualifying 2021 on": ~proper & (season >= 2021)}
        loss = {k: v[0][:, 2] for k, v in got.items()}
        print(f"standing against the committed file: {off:.4f} at most; before 2021 the same: {all((l[season < 2021] == loss[LIVE][season < 2021]).all() for l in loss.values())}")
        print("matches", {n: int(m.sum()) for n, m in sets.items()}, "live", {n: round(loss[LIVE][m].mean(), 5) for n, m in sets.items()})
        best = {s: min(NOISES, key=lambda n: loss[s, n][sets["chosen"]].mean()) for s in SHARES}
        name = {c: n for c, n in W_names().items()}
        ids = [k for k in moves if k[0] == "2026-10-13" and name.get(k[1]) == "Viking"]
        for title, of in (("live noise", lambda s: LIVE[1]), ("its own noise", best.get)):
            print(f"\n{title}\ngoals noise " + " | ".join(sets) + " | Viking - Bayern")
            for s in SHARES:
                k = (s, of(s))
                print(f"{s:<5} {k[1]:<5} " + " | ".join(say(loss[k][m] - loss[LIVE][m]) for m in sets.values()), "|", [round(v, 1) for v in got[k][2][ids[0]]] if ids else "")
        top = min(got, key=lambda k: loss[k][sets["chosen"]].mean())
        print("\npicked", top, {n: say(loss[top][m] - loss[LIVE][m]) for n, m in sets.items()})
        for a in range(2021, 2027):
            m = proper & (season == a)
            print(a, int(m.sum()), {s: say(loss[s, LIVE[1]][m] - loss[LIVE][m]) for s in (0.45, 0.55, 0.8)})
        print(f"{time.time() - began:.0f} s", flush=True)
        tried = list(dict.fromkeys([LIVE, top, (0.45, LIVE[1]), (0.55, LIVE[1]), (1.0, LIVE[1])]))
        cards = dict(zip(tried, pool.map(norway, [got[k][1] for k in tried])))
        league = {m.match_id: s.league for s in pl.load_slices() for m in s.matches}
        print("\nNorway 2021 on, against live: the rating's own odds | the published odds")
        for k in tried[1:]:
            for which in ("eliteserien", "obosligaen"):
                d = [np.array([a.losses[i] - b.losses[i] for i in b.losses if league[i] == which]) for a, b in zip(cards[k], cards[LIVE])]
                print(k, which, len(d[0]), " | ".join(map(say, d)))
    print(f"{time.time() - began:.0f} s")


def W_names():
    held = er._read(DATA / er.RATINGS_PATH.name)["clubs"]
    return {c: v[0] for c, v in held.items()}


if __name__ == "__main__":
    main()
