"""How far the European odds can come toward Norsk Tipping's (research only). After the sources of `europe_odds2.py`, `fetch_nt_odds.py`,
`fetch_europe_home_xg.py` and `fetch_europe_lineups.py`:

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/europe_level.py [earlier-odds]

`europe_state.py`'s strengths, then the season walked forward (2025/26 and 2026/27, each from the seasons before it):
- the gap's weights (the first leg's lead, how many of its usual starters a side sends out) are fitted to the bookmaker's chances of
  the seasons before, as v9.0's line-up weights were: a price says far more about a weight than a result does;
- the goals and draws (`tempo`: a level per competition and per club) are fitted to results alone.
No odds are read when a match is priced. `earlier-odds` is the reference that breaks that rule: the filter also sees what the bookmaker
said of the matches before. The settings in `europe_state.py` were picked on matches to June 2025. Numbers: PROJECT_STATUS.md, "European matches, round four".
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402
import europe_state as st  # noqa: E402

MAIN = ("cl", "el", "ecl")
TEST = "2025-07-01"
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
    matches, coef, country = st.load()
    ids, raw_xg = our_ids(matches)
    xg = league_xg(matches, ids, raw_xg)
    lineups = json.loads((e.RAW / "europe_lineups.json").read_text(encoding="utf-8"))
    regular = usual_starters(matches, {ids[p]: v for p, v in lineups.items() if v and p in ids})
    rows = [m for m in matches if m["comp"]]
    y = np.array([0 if m["hg"] > m["ag"] else 1 if m["hg"] == m["ag"] else 2 for m in rows])
    season, day = np.array([m["season"] for m in rows]), np.array([m["utc"][:10] for m in rows])
    proper = np.array([m["comp"] in MAIN for m in rows])
    odds = json.loads((e.RAW / "odds_nt.json").read_text(encoding="utf-8"))["odds"]
    priced = np.array([m["id"] in odds for m in rows])
    raw = np.array([[1 / v for v in odds.get(m["id"], (3, 3, 3))] for m in rows])
    book, flat = power(raw), raw / raw.sum(1, keepdims=True)
    known = st.home(matches, xg=xg)
    state = st.run(matches, coef, country, known)
    extra = np.array([[max(-3, min(3, m["first"] or 0)), regular.get(m["id"], 0.0)] for m in rows], float)

    def weights(state, k):
        """shape and the two weights, on the bookmaker's chances of the matches in k"""
        f = lambda w: -(book[k] * np.log(st.odds(state["m"][k] + extra[k] @ w[5:], state["v"][k], w[:5]))).sum(1)
        return st.newton(f, st.START + [0.0, 0.0], np.array([0, 0, .002, .002, .0005, 1e-6, 1e-6]))
    if "earlier-odds" in sys.argv:
        w = weights(state, priced & (season < 2025))
        line = np.linspace(-6, 6, 961)
        q = st.odds(line, np.full(961, 0.12), w[:5])
        gap = np.interp(book[:, 0] + book[:, 1] / 2, q[:, 0] + q[:, 1] / 2, line) - extra @ w[5:]
        state = st.run(matches, coef, country, known, prices={m["id"]: (g, 0.12) for m, g, has in zip(rows, gap, priced) if has})
    level = st.tempo(matches, country, dict(zip(state["id"], state["m"])), xg=xg)
    level = np.array([level[i] for i in state["id"]])
    p = np.full((len(rows), 3), np.nan)
    for test in (2025, 2026):
        w = weights(state, priced & (season < test))
        g = state["m"] + extra @ w[5:]

        def price(z, k):
            q = st.odds(g[k], state["v"][k], z[:5], z[5] * level[k])
            q[:, 1] *= np.exp(z[6] * proper[k])
            return q / q.sum(1, keepdims=True)
        past = (season < test) & (season >= test - 5)
        z = st.newton(lambda z: st.loss(price(z, past), y[past]), [0.0, w[1], 0.0, 0.04, 1.0, 0.7, 0.0], np.array([0, .02, .02, .02, .002, .02, .02]))
        p[season == test] = price(z, season == test)
        print(test, "gap weights", w.round(3), "goals and draws", z.round(3))
    second = np.array([m["first"] is not None for m in rows])
    nor = np.array([(country.get(m["h"]) == "NOR") != (country.get(m["a"]) == "NOR") for m in rows])
    late = priced & (day >= TEST)
    held = np.load(e.RAW / "europe_tuning_joint.npz")
    at = {str(i): k for k, i in enumerate(held["ids"])}
    page = np.array([held["p0"][at[m["id"]]] if m["id"] in at else [np.nan] * 3 for m in rows])
    for name, q in (("the page", page), ("this", p)):
        for label, k in (("all", late), ("not second legs", late & ~second), ("competitions proper", late & proper), ("  2025/26", late & proper & (season == 2025)),
                         ("  2026/27", late & proper & (season == 2026)), ("qualifying", late & ~proper), ("Norwegian clubs", late & nor)):
            d, d2 = st.loss(q[k], y[k]) - st.loss(book[k], y[k]), st.loss(q[k], y[k]) - st.loss(flat[k], y[k])
            print(f"{name:9s} {label:20s} n {k.sum():4d}  {st.loss(q[k], y[k]).mean():.4f}  against Norsk Tipping, power {d.mean():+.4f} (t {st.tstat(d):+.1f}), "
                  f"proportional {d2.mean():+.4f} (t {st.tstat(d2):+.1f}); draws said {100 * q[k, 1].mean():.1f}, were {100 * np.mean(y[k] == 1):.1f}")
    d = (st.loss(p, y) - st.loss(np.where(np.isnan(page), 1, page), y))
    print("against the page:", "; ".join(f"{label} {d[k].mean():+.4f} (t {st.tstat(d[k]):+.1f})" for label, k in (("all", late), ("proper", late & proper))))


if __name__ == "__main__":
    main()
