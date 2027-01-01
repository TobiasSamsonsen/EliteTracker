"""A strength for every club of this season's CL, EL and ECL, for the page's odds (`simulation/europe.py`): `europe_level.py`'s model
without what is not known days ahead (the line-ups) or belongs to one tie (the first leg's lead). No odds are read.

    PYTHONPATH=src python experiments/improvements/europe_strengths.py out.json

{"asof", "model": {goals, slope, home, shock, rho, draws}, "clubs": {PitchAPI id: {"s": strength in log goals, "nat", "pace": log goals a side
its matches have beyond the usual, "turf": more at home}}, "played": {PitchAPI match id: [home, away] expected goals before kick-off},
"eve": {"model", "turf", "s": {match id: the two clubs' strengths before it}}}. `played` is this season's matches as they stood: the weights
from the seasons before, everything about the clubs from the matches before that one.
"""
import json
import sys

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_level as lv  # noqa: E402
import europe_odds2 as q  # noqa: E402
import europe_state as st  # noqa: E402

COMPS = {"l_0bfbkO": "cl", "l_38d9HA": "el", "l_2WZ2tt": "ecl"}
SEASON, ASOF, ASK = 2026, "2026-12-30", "2027-01-19"
PARTS = ("dominance", "value", "europe", "turf")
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


def main(out):
    sys.stdout.reconfigure(encoding="utf-8")
    from elitetracker.normalize.surfaces import is_grass
    from elitetracker.simulation.europe import match_odds, rates, score_odds
    pitch = json.loads((lv.e.RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    foto = json.loads((lv.e.RAW / "europe_matches.json").read_text(encoding="utf-8"))
    club, pages = q.join(pitch, foto), {comp: pitch["pages"][f"{lid}:{SEASON}/{SEASON + 1}"] for lid, comp in COMPS.items()}
    now = {r[i]: (club[r[i]], r[i + 2], comp) for comp, rows in pages.items() for r in rows for i in (2, 3)}
    matches, coef, country = st.load()
    values = json.loads((lv.e.RAW / "europe_values.json").read_text(encoding="utf-8"))
    last = {m[side]: v for m in matches for side, v in zip("ha", values.get(m["id"], ())) if v is not None}
    # Every club asked about once, after the last league round, in a match that is not played.
    for i, (pid, (c, name, comp)) in enumerate(now.items()):
        matches.append(dict(id=f"ask{i}", utc=ASK + "T12:00:00Z", h=c, a=c, hn=name, an=name, hg=0, ag=0, comp=comp, season=SEASON, country=None, neutral=True,
                            xg=None, first=None))
        values[f"ask{i}"] = [last.get(c)] * 2
    ids, raw_xg = lv.our_ids(matches)
    xg = lv.league_xg(matches, ids, raw_xg)
    rows = [m for m in matches if m["comp"]]
    state = st.run(matches, coef, country, st.home(matches, xg=xg))
    assert [m["id"] for m in rows] == list(state["id"])
    level = st.tempo(matches, country, dict(zip(state["id"], state["m"])), xg=xg)
    level = np.array([level[m["id"]] for m in rows])
    season, ask = np.array([m["season"] for m in rows]), np.array([m["id"].startswith("ask") for m in rows])
    proper = np.array([m["comp"] in lv.MAIN for m in rows])
    y = np.array([0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m in rows])
    scored = np.array([m["hg"] + m["ag"] for m in rows], float)
    own = lv.of_the_clubs(rows, state, values)
    sides = np.stack([own[k] / lv.SIGNALS[k] for k in PARTS[:-1]], 2)                    # match, side, part
    turf = np.array([not m["neutral"] and country.get(m["h"]) == "NOR" and not is_grass(m["h"], m["utc"][:10]) for m in rows]) / lv.SIGNALS["turf"]
    x = np.column_stack([sides[:, 0] - sides[:, 1], turf])
    base = st.EURO["beta"] * state["devs"] + state["eurs"] + state["levs"]                # both sides' strength
    ground = np.array([0.0 if m["neutral"] else 1.0 for m in rows])
    edge = float(np.mean((state["m"] - (base[:, 0] - base[:, 1]))[(ground > 0) & (season == SEASON)]))

    def shaped(w, k):
        """`simulation/europe.py`'s model from the weights, and the clubs' strengths and paces of the matches in k"""
        shock = w[3] * np.sqrt(state["v"][(season == SEASON) & proper & ~ask].mean() / 2)
        model = dict(goals=w[0], slope=w[1] / 2, home=w[1] * edge, shock=shock, rho=w[2], draws=w[5])
        return {n: round(float(v), 4) for n, v in model.items()}, base[k] + sides[k] @ w[6:-1], w[4] * level[k] / 2, float(w[-1] / lv.SIGNALS["turf"])

    # As they stood: this season's matches, and last season's as a check of the page's own arithmetic
    held = {}
    for test in (SEASON - 1, SEASON):
        w = fit(state["m"], state["v"], level, x, proper, y, scored, (season < test) & (season >= test - 6))
        k = np.flatnonzero((season == test) & proper & ~ask)
        then, s, pace, more = shaped(w, k)
        held[test] = [then, more, {}]
        p, exact = [], price(w, *(v[k] for v in (state["m"], state["v"], level, x, proper)))
        for i, pair, open_play in zip(k, s, 2 * pace):
            goals = rates(pair[0] - pair[1] + more * (turf[i] > 0), ground[i], then, open_play)
            p.append(score_odds(*map(float, goals), then))
            held[test][2][i] = (goals, pair)
        print(f"{test}/{test - 1999}: competitions proper n {len(k)}, log loss by the page's arithmetic {st.loss(np.array(p), y[k]).mean():.4f},",
              f"by the model itself {st.loss(exact, y[k]).mean():.4f}; goals said {np.mean([sum(v[0]) for v in held[test][2].values()]):.2f}, were {scored[k].mean():.2f}; draws said {np.mean([v[1] for v in p]):.3f}, were {np.mean(y[k] == 1):.3f}")
    # From here on: every match so far
    w = fit(state["m"], state["v"], level, x, proper, y, scored, ~ask & (season > SEASON - 6))
    k = np.flatnonzero(ask)
    model, s, pace, more = shaped(w, k)
    middle, clubs = float(s[:, 0].mean()), {}
    for (pid, (c, name, comp)), i, pair, mine in zip(now.items(), k, s, pace):
        clubs[pid] = {"s": round(float(pair[0]) - middle, 4), "nat": country.get(c), "pace": round(float(mine), 4)}
        if country.get(c) == "NOR" and not is_grass(c, ASK):
            clubs[pid]["turf"] = round(more, 4)
    then, more, before = held[SEASON]
    listed = {(r[1][:10], club[r[2]], club[r[3]]): r[0] for rs in pages.values() for r in rs}
    played, eve = {}, {"model": then, "turf": round(more, 4), "s": {}}
    for i, (goals, pair) in before.items():
        if mid := listed.get((rows[i]["utc"][:10], rows[i]["h"], rows[i]["a"])):
            played[mid] = [round(float(v), 3) for v in goals]
            eve["s"][mid] = [round(float(v) - middle, 4) for v in pair]
    print("played", len(played), "of", sum(r[8] == "finished" for rs in pages.values() for r in rs), "| clubs", len(clubs), "| without a squad value",
          [name for c, name, _ in now.values() if c not in last])
    print("model", model, "| before this season", then)
    print([(now[p][1], v["nat"], v["s"], v["pace"]) for p, v in sorted(clubs.items(), key=lambda i: -i[1]["s"])])
    print("two middling clubs", [round(v, 3) for v in match_odds(0, 1, model, 2 * float(np.mean([v["pace"] for v in clubs.values()])))])
    json.dump({"asof": ASOF, "model": model, "clubs": clubs, "played": played, "eve": eve}, open(out, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
