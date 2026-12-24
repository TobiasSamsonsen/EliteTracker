"""The match value's 1-10 scale, anchored on fictional matches (PROJECT_STATUS.md, "Match value: ...").

The top of the scale is not the best match played: a refit on that hands out a 10.0 as soon as the
scores move a little. It is the best match that could realistically be played. The matches below are
written out (goals, shots, cards, stakes) and scored by the real scorer, so parts that cannot go
together (a 0-3 comeback and a match level for ninety minutes) do not. 10.0 sits TOP_SHARE of the
way from the median match to the best of them.

    PYTHONPATH=src python experiments/improvements/excitement_scale.py [reports dir]

The reports dir (default public/data) must hold reports built by the current code: stale ones score
differently from the site. About 15 s; needs node for the pre-match scores.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from elitetracker.model import excitement as X
from elitetracker.model.probabilities import MatchProbabilities
from elitetracker.pipeline import match_extras_table

# Before a match there is no luck in the score, so a near-perfect one comes along more often.
TOP_SHARE = {"post": 0.85, "pre": 0.95}
NINES = {"post": 135, "pre": 159}  # matches at 9.0 or more, held since 2026-12-13
PRE_MEDIAN_Q = 0.41                # the pre scale's 6.0, as before


# -- the 1-10 curve (hero-model.js, excitementRating) --------------------------
def rating(raw, cal):
    raw, a = np.asarray(raw, float), cal["a"]
    up = 6 + 3.95 * (1 - np.exp(-a * (raw - cal["med"]) / (cal["t10"] - cal["med"]))) / (1 - math.exp(-a))
    b = cal["b"]
    down = 6 - 3.6 * (1 - np.exp(-b * (cal["med"] - raw) / (cal["med"] - cal["floor"]))) / (1 - math.exp(-b))
    return np.clip(np.floor(np.where(raw >= cal["med"], up, down) * 10 + 0.5) / 10, 1, 10)


def smooth_join(cal):
    """`b`, the curve below the median, that leaves it as steep as `a` does: no kink at 6.0."""
    steep = lambda k: k / (1 - math.exp(-k)) if abs(k) > 1e-9 else 1.0  # noqa: E731
    target = 3.95 * steep(cal["a"]) / (cal["t10"] - cal["med"]) * (cal["med"] - cal["floor"]) / 3.6
    lo, hi = -10.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if steep(mid) < target else (lo, mid)
    return {**cal, "b": round(lo, 2) or 0.01}


def fit(raw, t10, med, nines):
    cal = {"med": round(med, 3), "floor": round(float(raw.min()), 3), "t10": round(t10, 3)}
    curves = [smooth_join({**cal, "a": round(float(a), 1)}) for a in np.arange(1.5, 9.05, 0.1)]
    return min(curves, key=lambda c: abs(int((rating(raw, c) >= 9).sum()) - nines))


# -- fictional matches ---------------------------------------------------------
def poisson_grid(home, away, n=11):
    p = lambda m, k: math.exp(-m) * m ** k / math.factorial(k)  # noqa: E731
    return [[p(home, i) * p(away, j) for j in range(n)] for i in range(n)]


def match(goals, xg, cards, *, exp=(1.9, 1.65), stakes=None, left=1, quality=1.0, derby=0.0, crowd=1.0,
          league=1.0, curves=()):
    """`goals`: [minute, side, xG]. The rest of `xg` is spread on misses through the match. `stakes`: per
    club (chance of the band after a win, draw, loss, band weight's tone), one band for both; None for nothing."""
    # `exp` defaults to what Brann - Viking, the title decider of 2024, had: sqrt(home x away) = 1.76.
    grid = poisson_grid(*exp)
    odds = MatchProbabilities(home_win=sum(p for i, r in enumerate(grid) for j, p in enumerate(r) if i > j),
                              draw=sum(grid[i][i] for i in range(len(grid))),
                              away_win=sum(p for i, r in enumerate(grid) for j, p in enumerate(r) if i < j))
    shots = [[m, s, x, 1, 0] for m, s, x in goals]
    for side in (0, 1):
        rest, n = xg[side] - sum(x for _, s, x in goals if s == side), 9
        shots += [[5 + 9.5 * i + 3 * side, side, max(rest, 0.0) / n, 0, 0] for i in range(n)]
    shots.sort(key=lambda s: s[0])
    hg, ag = (sum(1 for g in goals if g[1] == s) for s in (0, 1))
    swing = impact = 0.0
    if stakes:
        races, moved = [], []
        for tid, (win, draw, loss, tone) in zip("ha", stakes):
            p = (odds.home_win, odds.draw, odds.away_win) if tid == "h" else (odds.away_win, odds.draw, odds.home_win)
            base = p[0] * win + p[1] * draw + p[2] * loss
            fav, unfav = (loss, win) if tone == "relegation" else (win, loss)
            races.append({"team_id": tid, "p_baseline": base, "p_favourable": fav, "p_draw": draw,
                          "p_unfavourable": unfav, "band_tone": tone, "band_label": tone})
            after = draw if hg == ag else win if (hg > ag) == (tid == "h") else loss
            moved.append(abs(after - base) * X.STAKE_TONE_WEIGHT[tone])
        swing = X.expected_swing(races, [], odds, "h")
        impact = min(1.0, X._combine_pair(moved) / X.IMPACT_SWING)
    swing_shot, low_xg, comeback = X.match_shot_drama(shots, xg)
    # Momentum: real curves from the thrillers played, read against this match's own goals; the one in ten best.
    momentum = [X.momentum_drama_score(c, shots=shots, home_goals=hg, away_goals=ag, xg_pair=xg) for c in curves]
    momentum = float(np.quantile([m for m in momentum if m is not None], 0.9))
    tension = league * X.tension_score(swing, left)
    post = X.score_historical_match(
        hg, ag, odds, grid, xg_pair=xg, impact_val=league * impact, quality=quality, derby=derby, cards=cards,
        shot_swing=swing_shot, low_xg_goals=low_xg, comeback=comeback, momentum_drama=momentum, crowd=crowd,
        tension=tension)[0]
    # Before the match (hero-model.js, scoreFixtures).
    threat = X.clamp01(math.sqrt(exp[0] * exp[1]) - 0.9)
    football = 0.36 * (1 - abs(odds.home_win - odds.away_win)) + 0.24 * threat + 0.24 * quality + 0.16 * derby
    late = X.TENSION_FLOOR + (1 - X.TENSION_FLOOR) / math.sqrt(left)
    pre = 0.5 * tension + 0.5 * football * (1 - 0.40 * late * (1 - X.clamp01(swing / X.TENSION_SWING)))
    return {"post": post, "pre": pre, "score": f"{hg}-{ag}", "moment": X.moment_score(swing_shot),
            "comeback": comeback, "momentum": momentum, "tension": tension, "impact": impact}


H, A = 0, 1
# 0-2, 3-2, 3-3, and the winner in stoppage time.
CLASSIC = [[14, A, .30], [37, A, .12], [52, H, .35], [66, H, .02], [78, H, .40], [86, A, .25], [90.04, H, .30]]
RALLY = [[14, A, .30], [30, A, .12], [48, A, .25], [55, H, .35], [66, H, .02], [78, H, .40], [90.04, H, .30]]
GOALS = [[9, A, .30], [21, A, .25], [40, H, .35], [55, H, .02], [63, A, .30], [71, H, .30], [80, H, .25], [87, A, .3], [90.04, H, .30]]
TITLE = [(1.0, .5, 0.0, "champion")] * 2       # level at the top: the winner is champion
DROP = [(0.0, .5, 1.0, "relegation")] * 2      # level at the bottom: the loser goes down
PROMOTION = [(1.0, .5, 0.0, "top")] * 2
SPRING = [(.45, .37, .30, "champion")] * 2     # a big match with most of the season to go
FICTIONAL = {
    "perfect: Brann 4-3 Viking, title, last round": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=TITLE, derby=.9),
    "same, from 0-3 down": dict(goals=RALLY, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=TITLE, derby=.9),
    "same, outsider at home wins 5-4": dict(goals=GOALS, xg=(2.8, 3.0), cards=(3, 3, 0, 1), stakes=TITLE, derby=.9, exp=(1.25, 2.1)),
    "same, no rivalry": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=TITLE),
    "same, ordinary cards and no wonder goal": dict(goals=[[m, s, max(x, .12)] for m, s, x in CLASSIC], xg=(3.0, 2.4), cards=(2, 2, 0, 0), stakes=TITLE, derby=.9),
    "derby 4-3, loser relegated": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=DROP, derby=1.0, quality=.45, crowd=.8, exp=(1.5, 1.3)),
    "OBOS 4-3, promotion, last round": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=PROMOTION, quality=.35, crowd=.6, league=.8),
    "title, last round, 2-1 in the 94th": dict(goals=[[31, A, .2], [70, H, .3], [90.04, H, .2]], xg=(1.9, 1.3), cards=(2, 3, 0, 0), stakes=TITLE, derby=.9),
    "title, last round, dull 0-0": dict(goals=[], xg=(.6, .5), cards=(1, 1, 0, 0), stakes=TITLE, derby=.9),
    "the perfect 4-3 in round 5": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), stakes=SPRING, derby=.9, left=26),
    "the same 4-3, mid-table, nothing on it": dict(goals=CLASSIC, xg=(3.0, 2.4), cards=(3, 3, 0, 1), quality=.5, crowd=.37, left=8),
    "mid-table 2-1, nothing on it": dict(goals=[[25, H, .3], [55, A, .3], [71, H, .2]], xg=(1.5, 1.2), cards=(2, 2, 0, 0), quality=.5, crowd=.37, left=8),
    "mid-table 0-0, nothing on it": dict(goals=[], xg=(.7, .6), cards=(1, 1, 0, 0), quality=.45, crowd=.3, left=3),
}

PRE_JS = r"""
const fs = require('node:fs'), path = require('node:path');
const [dir, jobsFile, pub] = process.argv.slice(2);
globalThis.localStorage = { getItem: () => 'en', setItem() {} };
globalThis.document = { querySelectorAll: () => [], getElementById: () => null, addEventListener() {}, documentElement: {} };
for (const f of ['i18n.js', 'app/helpers.js', 'season-sim.js', 'app/grid.js', 'app/compare.js', 'app/matches.js', 'app/hero-model.js']) Object.assign(globalThis, require(path.join(pub, f)));
const out = [];
for (const [file, items] of Object.entries(JSON.parse(fs.readFileSync(jobsFile, 'utf8')))) {
  const doc = JSON.parse(fs.readFileSync(path.join(dir, file), 'utf8'));
  for (const [slug, date, home, away] of items) {
    const fx = doc[slug]?.fixtures.find((f) => f.date === date && f.home_id === home && f.away_id === away);
    if (fx) out.push([scoreFixtures(doc[slug], [fx])[0].score, date, home, away]);
  }
}
process.stdout.write(JSON.stringify(out));
"""


def pre_scores(payload, reports: Path):
    """Each played match's pre-match score on its eve, by the browser's own code."""
    days: dict[int, list[str]] = {}
    for p in reports.glob("report-????-????-??-??.json"):
        days.setdefault(int(p.name[7:11]), []).append(p.name[12:-5])
    pub, jobs = (lambda t: X.TEAM_SLUGS.get(str(t), str(t))), {}
    for r in payload["matches"]:
        eve = max((d for d in days.get(r[2], []) if d < r[1]), default=None)
        if eve:
            jobs.setdefault(f"report-{r[2]}-{eve}.json", []).append([payload["leagues"][r[3]], r[1], pub(r[5]), pub(r[6])])
    with tempfile.TemporaryDirectory() as tmp:
        js, job = Path(tmp) / "pre.js", Path(tmp) / "jobs.json"
        js.write_text(PRE_JS, encoding="utf-8")
        job.write_text(json.dumps(jobs), encoding="utf-8")
        run = subprocess.run(["node", str(js), str(reports.resolve()), str(job), str(Path("public").resolve())],
                             capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(run.stdout)


def main() -> None:
    reports = Path(sys.argv[1] if len(sys.argv) > 1 else "public/data")
    payload = X.exciting_matches_payload(reports_dir=reports)
    extras = match_extras_table()
    curves = [m for r in payload["matches"] if r[7] + r[8] >= 5 and abs(r[7] - r[8]) <= 1
              and (m := (extras.get(r[0]) or {}).get("momentum")) and len(m) >= 10]
    fictional = {name: match(**spec, curves=curves) for name, spec in FICTIONAL.items()}
    pub = lambda t: X.TEAM_SLUGS.get(str(t), str(t))  # noqa: E731
    played = {"post": sorted(((r[9], r[1], pub(r[5]), pub(r[6])) for r in payload["matches"]), reverse=True),
              "pre": sorted(map(tuple, pre_scores(payload, reports)), reverse=True)}
    cals = {}
    for kind, rows in played.items():
        raw = np.array([r[0] for r in rows])
        med = float(np.quantile(raw, 0.5 if kind == "post" else PRE_MEDIAN_Q))
        ceiling = max(f[kind] for f in fictional.values())
        t10 = med + TOP_SHARE[kind] * (ceiling - med)
        cals[kind] = cal = fit(raw, t10, med, NINES[kind])
        r10 = rating(raw, cal)
        top = np.sort(raw)[::-1][:56]  # the best 1 %: an exponential tail above it
        u, mean = top[-1], float((top - top[-1]).mean())
        years = 12 / (len(top) * math.exp(-(cal["t10"] - u) / mean))
        print(f"\n{kind}: {len(raw)} matches, ceiling {ceiling:.3f}, {cal}")
        print("  at " + ", ".join(f"{k}+ {(r10 >= k).sum()}" for k in (6, 7, 8, 9, 9.5, 9.9, 10)), f"range {r10.min()}-{r10.max()},"
              f" one 10.0 in about {years:.0f} seasons")
        for r in rows[:8]:
            print(f"  {rating(r[0], cal):4.1f} {r[0]:.3f} {r[1]} {r[2]} - {r[3]}")
    print(f"\n{'fictional':46s} post          pre")
    for name, f in fictional.items():
        print(f"{name:46s} {f['post']:.3f} {rating(f['post'], cals['post']):4.1f}    {f['pre']:.3f} {rating(f['pre'], cals['pre']):4.1f}   "
              + " ".join(f"{k} {f[k]:.2f}" for k in ("moment", "comeback", "momentum", "tension", "impact")))


if __name__ == "__main__":
    main()
