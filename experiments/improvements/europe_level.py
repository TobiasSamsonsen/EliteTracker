"""The European odds from results, line-ups and squads, beside Norsk Tipping's (research only). After the sources of `europe_odds2.py`, `fetch_nt_odds.py`,
`fetch_europe_home_xg.py`, `fetch_europe_lineups.py` and `fetch_europe_values.py`:

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/europe_level.py [final]

`europe_state.py`'s strengths and, on top of them, `signals`. Every weight is fitted to results, before each season on the six before it. The odds are
the yardstick alone: nothing here is fitted to them (`europe_state.py` says where its numbers began).
Without `final` the seasons 2018/19 to 2024/25, on which everything was chosen; with it 2025/26 and 2026/27.
Numbers: PROJECT_STATUS.md, "European matches, round four" and "round five".
"""
import datetime as dt
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_state as st  # noqa: E402
from elitetracker.normalize.surfaces import is_grass  # noqa: E402

MAIN = ("cl", "el", "ecl")
FIRST = 2018                       # the first season walked forward
HALF = 0.5 ** (1 / 8)              # an earlier eleven counts half as much eight matches on
ENOUGH = 5                         # matches with a line-up before a club's usual eleven is known


def our_ids(matches):
    """PitchAPI's match -> ours: the league lists by day, score and the clubs' votes, the European ones by the held map."""
    held = json.loads((e.RAW / "europe_home_xg.json").read_text(encoding="utf-8"))
    pitch = json.loads((e.RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    by, ours, votes = defaultdict(list), {}, defaultdict(Counter)
    for m in matches:
        if m["comp"] is None:
            by[m["country"], m["utc"][:10], m["hg"], m["ag"]].append(m)
            ours[m["country"], m["utc"][:10], m["h"], m["a"]] = m["id"]
    rows = [(held["leagues"][k.split(":")[0]], r) for k, v in held["lists"].items() for r in v]
    for nat, r in rows:
        if len(same := by.get((nat, r[1][:10], r[6], r[7]), [])) == 1:
            votes[r[2]][same[0]["h"]] += 1
            votes[r[3]][same[0]["a"]] += 1
    club = {c: v.most_common(1)[0][0] for c, v in votes.items() if v.most_common(1)[0][1] >= 0.6 * sum(v.values())}
    out = {r[0]: i for nat, r in rows if (i := ours.get((nat, r[1][:10], club.get(r[2]), club.get(r[3]))))}
    club.update(pitch["map"])
    europe = {(m["utc"][:10], m["h"], m["a"]): m["id"] for m in matches if m["comp"]}
    known = set(europe.values())
    out.update({p: i for p, i in pitch["matches"].items() if i in known})
    for k, v in pitch["pages"].items():
        if k.split(":")[0] in ("l_0bfbkO", "l_38d9HA", "l_2WZ2tt"):
            for r in v:
                if i := europe.get((r[1][:10], club.get(r[2]), club.get(r[3]))):
                    out.setdefault(r[0], i)
    return out, held["xg"]


def league_xg(matches, ids, raw):
    out = {ids[p]: x for p, x in raw.items() if x and p in ids}
    site = json.loads(Path("data/xg.json").read_text(encoding="utf-8"))["matches"]
    return out | {m["id"]: site[m["id"]][:2] for m in matches if m["country"] == "NOR" and m["id"] in site}


def usual_starters(matches, elevens):
    """European match -> the home side's share of its usual starters less the away side's: the recency-weighted starts of the eleven over
    those of the club's eleven most used, before the match. Left out where a club has fewer than ENOUGH line-ups."""
    starts, seen, out = defaultdict(dict), Counter(), {}
    for m in matches:
        if m["season"] < 2021 or not (found := elevens.get(m["id"])):
            continue
        share = []
        for c, eleven in ((m["h"], found[0]), (m["a"], found[1])):
            past, names = starts[c], [p for p, _ in eleven]
            top = sum(sorted(past.values(), reverse=True)[:11])
            share.append(sum(past.get(p, 0.0) for p in names) / top if seen[c] >= ENOUGH and top else None)
            for p in past:
                past[p] *= HALF
            for p in names:
                past[p] = past.get(p, 0.0) + 1
            seen[c] += 1
        if m["comp"] and None not in share:
            out[m["id"]] = share[0] - share[1]
    return out


PLAYERS = dict(half=1200, player=20, club=8, league=0.5)       # days a match's weight halves in; how hard each is held to 0


def player_ratings(matches, elevens, xg, country):
    """What the eleven men are worth: every line-up since 2021, league and Europe, explained at once by its 22 players, the two clubs and their leagues (ridge),
    again every three weeks on the matches before. Players who change club tie the leagues together. -> {European match with both elevens: gap}"""
    o, start = PLAYERS, dt.date(2021, 1, 1)
    at = [{}, {}, {}]
    index = lambda kind, key: at[kind].setdefault(key, len(at[kind]))
    rows, ask = [], defaultdict(list)
    for m in matches:
        found = elevens.get(m["id"])
        if m["season"] < 2021 or not found:
            continue
        day = (dt.date.fromisoformat(m["utc"][:10]) - start).days
        who = [index(0, p) for side in found[:2] for p, _ in side]
        rest = [index(1, m["h"]), index(1, m["a"]), index(2, country.get(m["h"], "?")), index(2, country.get(m["a"], "?"))]
        seen, margin = m["xg"] if m["comp"] else xg.get(m["id"]), m["hg"] - m["ag"]
        if seen:
            margin = 0.35 * margin + 0.65 * (seen[0] - seen[1])
        rows.append((day, who, rest, 0 if m["neutral"] else 1, 2 * math.asinh(max(-4, min(4, margin)) / 2.7), 1.0 if seen else 0.6))
        if m["comp"]:
            ask[day // 21].append((m["id"], rows[-1]))
    n1, n2, n3 = map(len, at)
    n = n1 + n2 + n3 + 1
    place = lambda r: [*r[1], n1 + r[2][0], n1 + r[2][1], n1 + n2 + r[2][2], n1 + n2 + r[2][3], n - 1]
    sign = lambda r: [1] * 11 + [-1] * 11 + [1, -1, 1, -1, r[3]]
    where, how = np.array([place(r) for r in rows]), np.array([sign(r) for r in rows], float)
    days, z, w0 = (np.array([r[k] for r in rows], float) for k in (0, 4, 5))
    hold = np.concatenate([np.full(n1, o["player"]), np.full(n2, o["club"]), np.full(n3, o["league"]), [0.01]]).astype(float)
    out, b = {}, np.zeros(n)
    for block in sorted(ask):
        k = days < block * 21
        if k.sum() < 3000:
            continue
        i, v, w = where[k], how[k], w0[k] * 0.5 ** ((block * 21 - days[k]) / o["half"])
        back = lambda q: np.bincount(i.ravel(), (q[:, None] * v).ravel(), n)
        times = lambda q: back((v * q[i]).sum(1) * w) + hold * q
        scale = np.bincount(i.ravel(), (v * v * w[:, None]).ravel(), n) + hold
        left = back(z[k] * w) - times(b)                     # conjugate gradients, from where the last block ended
        step = left / scale
        size = left @ (left / scale)
        for _ in range(120):
            turned = times(step)
            a = size / (step @ turned)
            b, left = b + a * step, left - a * turned
            if np.abs(left).max() < 1e-3:
                break
            now = left @ (left / scale)
            step, size = left / scale + now / size * step, now
        for mid, r in ask[block]:
            out[mid] = float(b[place(r)] @ sign(r))
    return out


def beyond(gap, strength, fit):
    """What is in `gap` that `strength` does not say, by the line through the matches in `fit`; 0 where it is not known"""
    known = ~np.isnan(gap)
    if (fit & known).sum() < 100:
        return np.zeros_like(gap)
    return np.where(known, gap - np.polyval(np.polyfit(strength[fit & known], gap[fit & known], 1), strength), 0.0)


# signal -> about its spread, so that one number holds all the weights
SIGNALS = dict(lead=1.0, regular=0.2, dominance=0.54, players=0.31, value=0.73, europe=1.05, turf=0.3)


def of_the_clubs(rows, state, values):
    """`dominance`, `value` and `europe` of the home side and of the away side, on what was known before each match"""
    season, n = np.array([m["season"] for m in rows]), len(rows)
    strength = st.EURO["beta"] * state["devs"] + state["eurs"] + state["levs"]
    worth = np.array([[np.nan if v is None else v for v in values.get(m["id"], (None, None))] for m in rows], float)
    extra = np.zeros_like(worth)
    for t in range(2015, int(season.max()) + 1):              # a squad's price against the club's strength, by the five seasons before
        fit, now = (season < t) & (season >= t - 5) if t > 2015 else season == t, season == t
        extra[now] = beyond(worth.ravel(), strength.ravel(), np.repeat(fit, 2)).reshape(-1, 2)[now]
    form, seen = defaultdict(float), np.zeros((n, 2))
    for i, m in enumerate(rows):                              # goals beyond what was expected in the club's last European matches
        seen[i] = form[m["h"]], form[m["a"]]
        more = m["hg"] - m["ag"] - 2.7 * math.sinh(state["m"][i] / 2)
        for c, sign in ((m["h"], 1), (m["a"], -1)):
            form[c] = 0.7 * form[c] + 0.3 * sign * more
    return dict(dominance=state["levs"] * state["devs"],      # a lead at home says more in a strong league
                value=extra, europe=seen)


def signals(rows, state, country, regular, rated, values):
    """The columns of SIGNALS for each European match, on what was known before it"""
    season, clubs = np.array([m["season"] for m in rows]), of_the_clubs(rows, state, values)
    diff = lambda name: clubs[name][:, 0] - clubs[name][:, 1]
    eleven = np.array([rated.get(m["id"], np.nan) for m in rows])
    norway = np.array([not m["neutral"] and country.get(m["h"]) == "NOR" and not is_grass(m["h"], m["utc"][:10]) for m in rows], float)
    out = dict(lead=np.array([max(-3, min(3, m["first"] or 0)) for m in rows], float),       # the first leg's margin
               regular=np.array([regular.get(m["id"], 0.0) for m in rows]),                  # its usual starters in the eleven
               players=beyond(eleven, state["m"], season <= 2022),
               dominance=diff("dominance"), value=diff("value"), europe=diff("europe"), turf=norway)
    return np.stack([out[k] / s for k, s in SIGNALS.items()], 1)


def power(raw):
    """The margin out by the power method, which leaves a favourite more of its price than a proportional cut."""
    lo, hi = np.full(len(raw), 0.5), np.full(len(raw), 4.0)
    for _ in range(60):
        k = (lo + hi) / 2
        over = (raw ** k[:, None]).sum(1) > 1
        lo, hi = np.where(over, k, lo), np.where(over, hi, k)
    p = raw ** k[:, None]
    return p / p.sum(1, keepdims=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    final = "final" in sys.argv
    matches, coef, country = st.load()
    ids, raw_xg = our_ids(matches)
    xg = league_xg(matches, ids, raw_xg)
    lineups = json.loads((e.RAW / "europe_lineups.json").read_text(encoding="utf-8"))
    elevens = {ids[p]: v for p, v in lineups.items() if v and p in ids}
    values = json.loads((e.RAW / "europe_values.json").read_text(encoding="utf-8"))
    rows = [m for m in matches if m["comp"]]
    y = np.array([0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m in rows])
    season = np.array([m["season"] for m in rows])
    proper = np.array([m["comp"] in MAIN for m in rows])
    state = st.run(matches, coef, country, st.home(matches, xg=xg))
    level = st.tempo(matches, country, dict(zip(state["id"], state["m"])), xg=xg)
    level = np.array([level[i] for i in state["id"]])
    extra = signals(rows, state, country, usual_starters(matches, elevens), player_ratings(matches, elevens, xg, country), values)

    def price(w, k, on=slice(None)):
        """goals, slope, steeper, rho, spread, share of `tempo`, fewer draws in the competitions proper, then the signals"""
        q = st.odds(state["m"][k] + extra[k][:, on] @ w[7:], state["v"][k], w[:5], w[5] * level[k])
        q[:, 1] *= np.exp(w[6] * proper[k])
        return q / q.sum(1, keepdims=True)

    def walk(on):
        n = len(SIGNALS) if on == slice(None) else len(on)
        p = np.full((len(rows), 3), np.nan)
        spread = np.array([1, 1, 0.05, 0.05, 0.1, 1, 0.3] + [0.1] * n)
        for test in range(*((2025, int(season.max()) + 1) if final else (FIRST, 2025))):
            k = (season < test) & (season >= test - 6)
            w = st.newton(lambda w: st.loss(price(w, k, on), y[k]), [0.0, 1.4, 0.0, 0.04, 1.0, 0.7, 0.0] + [0.0] * n, 1 / (2 * spread ** 2 * k.sum()))
            p[season == test] = price(w, season == test, on)
        return p, w
    p, w = walk(slice(None))
    print("weights, last season:", dict(zip(["goals", "slope", "steeper", "rho", "spread", "tempo", "draws"], w[:7].round(3))), dict(zip(SIGNALS, (w[7:]).round(3))))
    done = ~np.isnan(p[:, 0])
    nor = np.array([(country.get(m["h"]) == "NOR") != (country.get(m["a"]) == "NOR") for m in rows])
    groups = [("all", done), ("competitions proper", done & proper), ("qualifying", done & ~proper), ("Norwegian clubs", done & nor)]
    for j, name in enumerate(SIGNALS):
        q, _ = walk([i for i in range(len(SIGNALS)) if i != j])
        print(f"  without {name:10s}", "; ".join(f"{label} {(st.loss(q[k], y[k]) - st.loss(p[k], y[k])).mean():+.4f} (t {st.tstat(st.loss(q[k], y[k]) - st.loss(p[k], y[k])):+.1f})"
                                                   for label, k in groups))
    held = np.load(e.RAW / "europe_tuning_joint.npz")
    at = {str(i): k for k, i in enumerate(held["ids"])}
    page = np.array([held["p0"][at[m["id"]]] if m["id"] in at else [np.nan] * 3 for m in rows])
    for label, k in groups:
        k = k & ~np.isnan(page[:, 0])
        d = st.loss(p[k], y[k]) - st.loss(page[k], y[k])
        print(f"against the page, {label}: n {k.sum()} {st.loss(p[k], y[k]).mean():.4f} {d.mean():+.4f} (t {st.tstat(d):+.1f})")
    odds = json.loads((e.RAW / "odds_nt.json").read_text(encoding="utf-8"))["odds"]
    priced = np.array([m["id"] in odds for m in rows])
    raw = np.array([[1 / v for v in odds.get(m["id"], (3, 3, 3))] for m in rows])
    book, flat = power(raw), raw / raw.sum(1, keepdims=True)
    second = np.array([m["first"] is not None for m in rows])
    seasons = [(f"  proper {t}/{t - 1999}", done & proper & (season == t)) for t in sorted(set(season[done & priced].tolist()))]
    for name, q in (("the page", page), ("this", p)):
        for label, k in groups + [("not second legs", done & ~second)] + seasons:
            k = k & priced & ~np.isnan(page[:, 0])
            d, d2 = st.loss(q[k], y[k]) - st.loss(book[k], y[k]), st.loss(q[k], y[k]) - st.loss(flat[k], y[k])
            print(f"{name:9s} {label:20s} n {k.sum():4d}  {st.loss(q[k], y[k]).mean():.4f}  against Norsk Tipping, power {d.mean():+.4f} (t {st.tstat(d):+.1f}), "
                  f"proportional {d2.mean():+.4f} (t {st.tstat(d2):+.1f}); draws said {100 * q[k, 1].mean():.1f}, were {100 * np.mean(y[k] == 1):.1f}")


if __name__ == "__main__":
    main()
