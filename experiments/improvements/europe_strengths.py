"""The weights behind the odds of UEFA's matches, and the squads' prices -> `data/europe_model.json`. By hand once a summer, and after a window with new prices (`fetch_europe_values.py`); what moves
from round to round the refresh works out itself (`model/europe_odds.py`, `sources/europe_results.py`). No odds are read.

    PYTHONPATH=src python experiments/improvements/europe_strengths.py FOLDER            # the walk forward: every season priced by the six before it
    PYTHONPATH=src python experiments/improvements/europe_strengths.py FOLDER write      # the weights for SEASON, by the six before it

The results, xG and touches are the site's own files; FOLDER holds data/raw/europe_values.json and europe_matches.json. Numbers: PROJECT_STATUS.md, "v10.0, part two".
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_k, "4")
import numpy as np  # noqa: E402

sys.path.insert(0, "experiments/improvements")
import europe_state as st  # noqa: E402

SEASON = 2026
# The open dataset's prices stop in June, and it lacks many players of Norway's clubs. Theirs are renewed from `data/market_values.json`, SEASON's totals, for matches from this day on, the day after they
# were read: the log of a total is 2.97 above that of the 18 dearest's mean, and prices rise 0.087 from July to January, which the clubs not renewed have not been given (`ml/europe_better.md`, R4). None: not renewed.
RENEWED, TOTAL, RISE = "2027-01-01", 2.97, 0.087
SCALE = dict(dominance=0.54, value=0.73, turf=0.3, lead=1.0)        # about each part's spread, so that one number holds all the weights
PARTS = ("dominance", "value", "turf", "lead")
#         goals slope rho spread tempo draws, then PARTS
START = np.array([0.0, 1.4, 0.04, 1.0, 0.7, 0.0] + [0.0] * len(PARTS))
SPREAD = np.array([1, 1, 0.05, 0.1, 1, 0.3] + [0.1] * len(PARTS))


def price(w, gap, var, level, x, proper):
    p = st.odds(gap + x @ w[6:], var, [w[0], w[1], 0.0, w[2], w[3]], w[4] * level)
    p[:, 1] *= np.exp(w[5] * proper)
    return p / p.sum(1, keepdims=True)


def total(w, gap, var, level, x):
    """Goals expected in the match, both sides together"""
    return 2 * np.exp(w[0] + w[4] * level + (w[1] * w[3]) ** 2 * var / 8) * np.cosh(w[1] * (gap + x @ w[6:]) / 2)


def fit(gap, var, level, x, proper, y, scored, k):
    """The weights on the matches in k: how many goals (`goals`, `tempo`) by the goals `scored`, who wins by the results, in turn. Results
    alone leave the goals a fifth too few."""
    gap, var, level, x, proper, y, scored = (v[k] for v in (gap, var, level, x, proper, y, scored))
    amount, rest = np.array([0, 4]), np.array([1, 2, 3, 5, *range(6, len(START))])
    z, w = np.column_stack([np.ones(len(y)), level]), START.copy()
    for _ in range(4):
        def whole(part):
            v = w.copy()
            v[rest] = part
            return v
        w = whole(st.newton(lambda part: st.loss(price(whole(part), gap, var, level, x, proper), y), w[rest], 1 / (2 * SPREAD[rest] ** 2 * len(y))))
        for _ in range(20):
            mu = total(w, gap, var, level, x)
            w[amount] += np.linalg.lstsq(z.T @ (z * mu[:, None]), z.T @ (scored - mu), rcond=None)[0]      # no tempo: a column of zeros
    return w


def known(folder):
    """Every European match since 2015 as it stood before its day, from the site's own files and code."""
    from elitetracker import pipeline as pl
    from elitetracker.model import europe_odds, europe_rating as rating
    from elitetracker.normalize.surfaces import is_grass
    from elitetracker.sources import europe_results as live
    root = Path("data/normalized")
    world = live.world(Path("data"), [(s.season, s.matches) for s in pl.load_slices(root) if s.league == "eliteserien"],
                       json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"], pl.touches_table(root))
    rows = [m for m in world.found.meetings if m.result.home_goals is not None]
    key = [(m.result.day, m.result.home, m.result.away) for m in rows]
    raw = Path(folder) / "data/raw"
    prices, held = json.loads((raw / "europe_values.json").read_text(encoding="utf-8")), {}
    for page in json.loads((raw / "europe_matches.json").read_text(encoding="utf-8"))["pages"].values():
        held |= {(r[1][:10], str(r[2]), str(r[3])): prices[str(r[0])] for r in page if r[1] and str(r[0]) in prices}
    worth = np.array([[np.nan if v is None else v for v in held.get(k, (None, None))] for k in key], float)
    level, _ = europe_odds.paces(world.results, {k: m.gap for k, m in zip(key, rows)})
    of = lambda f: np.array([[f(m.home), f(m.away)] for m in rows])
    season, base = np.array([m.result.season for m in rows]), of(lambda s: s.strength)
    past = europe_odds.records(world.results)
    lines, extra = {}, np.zeros_like(worth)
    for t in range(2016, SEASON + 1):                         # a squad's price against the club's strength, by the five seasons before
        k = np.repeat((season < t) & (season >= t - 5), 2) & ~np.isnan(worth.ravel())
        lines[t] = np.polyfit(base.ravel()[k], worth.ravel()[k], 1)
        now = season == t
        extra[now] = np.nan_to_num(worth[now] - lines[t][0] * base[now] - lines[t][1])
    lead = of(lambda s: s.level * s.form)
    turf = np.array([not m.result.neutral and world.country.get(m.result.home) == "NOR" and not is_grass(m.result.home, m.result.day) for m in rows])
    ground = np.array([0.0 if m.result.neutral else 1.0 for m in rows])
    return dict(names=world.names, met=rows, past=past, turf=turf, key=key, season=season, gap=np.array([m.gap for m in rows]), var=np.array([m.doubt for m in rows]), level=np.array([level[k] for k in key]), base=base, worth=worth, lines=lines, ground=ground,
                x=np.column_stack([(lead[:, 0] - lead[:, 1]) / SCALE["dominance"], (extra[:, 0] - extra[:, 1]) / SCALE["value"], turf / SCALE["turf"], [past[k][0] for k in key]]),
                proper=np.array([m.result.comp in ("cl", "el", "ecl") for m in rows]), y=np.array([0 if m.result.home_goals > m.result.away_goals else 1 if m.result.home_goals == m.result.away_goals else 2 for m in rows]),
                scored=np.array([m.result.home_goals + m.result.away_goals for m in rows], float), nor=np.array([(world.country.get(m.result.home) == "NOR") != (world.country.get(m.result.away) == "NOR") for m in rows]))


def one(a):
    D, T = a
    s = D["season"]
    w = fit(*(D[k] for k in ("gap", "var", "level", "x", "proper", "y", "scored")), (s < T) & (s >= T - 6))
    now = s == T
    return w, price(w, *(D[k][now] for k in ("gap", "var", "level", "x", "proper")))


def walk(D, years):
    """-> the weights of every year, and each match's odds by its year's."""
    p = np.full((len(D["y"]), 3), np.nan)
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(one, [({k: v for k, v in D.items() if k not in ("names", "met", "past")}, T) for T in years]))
    for T, (_, q) in zip(years, got):
        p[D["season"] == T] = q
    return dict(zip(years, (w for w, _ in got))), p


def write(D, w):
    """The page's numbers from the weights: `simulation/europe.py`'s model, each part's weight and the squads' prices this season."""
    last = (D["season"] == SEASON - 1) & D["proper"]                # a new season has no matches to measure on yet
    edge = float(np.mean((D["gap"] - (D["base"][:, 0] - D["base"][:, 1]))[last & (D["ground"] > 0)]))
    shock = w[3] * np.sqrt(D["var"][last].mean() / 2)
    worth = {}
    for (day, *clubs), prices, on in zip(D["key"], D["worth"], D["season"] >= SEASON - 1):
        for club, v in zip(clubs, prices):
            v = None if np.isnan(v) else round(float(v), 3)          # null: too few of its players are priced, until it says otherwise
            if on and v != (worth[club][-1][1] if club in worth else None):
                worth.setdefault(club, []).append([day, v])
    playing = {c for (_, *pair), on in zip(D["key"], (D["season"] == SEASON) & D["proper"]) if on for c in pair}
    for club, held in json.loads(Path("data/market_values.json").read_text(encoding="utf-8")).get(str(SEASON), {}).items() if RENEWED else ():
        if club in playing:
            worth.setdefault(club, []).append([RENEWED, round(float(np.log(held["total"])) - TOTAL - RISE, 3)])
    r = lambda v: round(float(v), 4)
    data = {"season": SEASON, "model": dict(goals=r(w[0]), slope=r(w[1] / 2), home=r(w[1] * edge), shock=r(shock), rho=r(w[2]), draws=r(w[5]), lead=r(w[9])),
            **{k: r(v / SCALE[k]) for k, v in zip(PARTS[:3], w[6:])}, "pace": r(w[4]), "line": [r(v) for v in D["lines"][SEASON]], "worth": dict(sorted(worth.items()))}
    short = lambda v: json.dumps(v, separators=(",", ":"))
    Path("data/europe_model.json").write_text("{\n" + ",\n".join(f"{short(k)}:" + ("{\n" + ",\n".join(f"{short(c)}:{short(p)}" for c, p in v.items()) + "\n}" if k == "worth" else short(v)) for k, v in data.items()) + "\n}\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in data.items() if k != "worth"}, len(worth), "squads")
    print("in the league phases without a price, judged by their results alone:", [D["names"].get(c, c) for c in sorted(playing) if worth.get(c, [[0, None]])[-1][1] is None], "of", len(playing))


def main(folder, *what):
    sys.stdout.reconfigure(encoding="utf-8")
    D = known(folder)
    if what:
        return write(D, one((D, SEASON))[0])
    weights, p = walk(D, range(2018, SEASON + 1))
    loss, s = st.loss(p, D["y"]), D["season"]
    for lab, k in (("2018-2026", s >= 2018), ("2022-2026", s >= 2022), ("  proper", (s >= 2022) & D["proper"]), ("  qualifying", (s >= 2022) & ~D["proper"]), ("  Norwegian clubs", (s >= 2022) & D["nor"])):
        print(f"{lab:18s} n {k.sum()} {loss[k].mean():.4f}; draws said {p[k, 1].mean():.3f}, were {(D['y'][k] == 1).mean():.3f}")
    np.savez("experiments/improvements/out/ml/better/odds.npz", p=p, loss=loss, **{k: D[k] for k in ("season", "proper", "nor", "y")}, key=np.array(["|".join(k) for k in D["key"]]))
    print("weights", {T: [round(float(v), 3) for v in w] for T, w in weights.items() if T >= 2024})


if __name__ == "__main__":
    main(*sys.argv[1:])
