"""Everything we hold about a played match, as numbers per side: (home, away) -> `extract()`. Pure per-match functions: nothing here
looks at another match, so what may be known when is decided in one place, `features.py`."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from elitetracker import pipeline
from elitetracker.normalize.matches import on_pitch

RAW = Path("C:/Users/tobia/documents/projects/elitetracker/data/raw") if not Path("data/raw/nifs_crowds.json").exists() else Path("data/raw")
FAMILY: dict[str, str] = {}          # stat -> family
STATS: list[str] = []


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _put(row, family, name, home, away):
    if name not in FAMILY:
        FAMILY[name] = family
        STATS.append(name)
    row[name] = (np.nan if home is None else float(home), np.nan if away is None else float(away))


def ratio(a, b, floor=1e-9):
    return a / b if a is not None and b is not None and b > floor else None


def xpts(x, y):
    """Expected points of two Poisson sides."""
    k = np.arange(11)
    f = np.array([math.factorial(i) for i in k], float)
    p, q = np.exp(-x) * x ** k / f, np.exp(-y) * y ** k / f
    m = np.outer(p, q)
    w, d = np.tril(m, -1).sum(), np.trace(m)
    return 3 * w + d, 3 * (1 - w - d) + d


def results(row, h, a):
    _put(row, "results", "goals", h, a)
    _put(row, "results", "points", 3 * (h > a) + (h == a), 3 * (a > h) + (h == a))
    _put(row, "results", "win", h > a, a > h)
    _put(row, "results", "draw", h == a, h == a)
    _put(row, "results", "scoreless", h == 0, a == 0)
    _put(row, "results", "both_score", h > 0 and a > 0, h > 0 and a > 0)
    _put(row, "results", "over25", h + a > 2, h + a > 2)
    _put(row, "results", "narrow_win", h - a == 1, a - h == 1)
    _put(row, "results", "big_win", h - a > 2, a - h > 2)
    _put(row, "results", "goals_capped", min(h, 3), min(a, 3))


def timing(row, goals, h, a):
    """goals: [(minute, side)] in order."""
    c = lambda lo, hi: [sum(1 for t, s in goals if s == z and lo <= t < hi) for z in (0, 1)]
    _put(row, "goal timing", "goals_first_half", *c(0, 45.99))
    _put(row, "goal timing", "goals_second_half", *c(46, 200))
    _put(row, "goal timing", "goals_early", *c(0, 16))
    _put(row, "goal timing", "goals_late", *c(76, 200))
    first = goals[0][1] if goals else None
    _put(row, "goal timing", "scored_first", first == 0, first == 1)
    lead, score, last, peak = [0.0, 0.0], [0, 0], 0.0, [0, 0]
    for t, s in goals + [(90.0, None)]:
        t = min(float(t), 90.0)
        if score[0] != score[1]:
            lead[0 if score[0] > score[1] else 1] += max(0.0, t - last)
        last = max(last, t)
        if s is not None:
            score[s] += 1
            peak = [max(peak[0], score[0] - score[1]), max(peak[1], score[1] - score[0])]
    _put(row, "goal timing", "minutes_ahead", *lead)
    _put(row, "goal timing", "lead_lost", peak[0] > 0 and h <= a, peak[1] > 0 and a <= h)
    _put(row, "goal timing", "came_back", peak[1] > 0 and h >= a, peak[0] > 0 and a >= h)


def shot_mix(row, shots, goals):
    """shots: [(minute, side, xg, situation)]; goals as in `timing`."""
    out = {k: [0.0, 0.0] for k in ("open", "set", "fast", "pen", "big", "level", "ahead", "behind", "first_half", "last30", "n")}
    top = [0.0, 0.0]
    for t, s, x, kind in shots:
        out["n"][s] += 1
        top[s] = max(top[s], x)
        kind = kind or ""
        out["pen" if "Penalty" in kind else "fast" if "FastBreak" in kind else "open" if kind in ("RegularPlay", "IndividualPlay") else "set"][s] += x
        out["big"][s] += x >= 0.3
        margin = sum(1 if z == 0 else -1 for g, z in goals if g < t) * (1 if s == 0 else -1)
        out["level" if margin == 0 else "ahead" if margin > 0 else "behind"][s] += x
        out["first_half"][s] += x * (t <= 45.99)
        out["last30"][s] += x * (t >= 60)
    for k in ("open", "set", "fast", "pen", "big", "level", "ahead", "behind", "first_half", "last30"):
        _put(row, "kinds of chance", "xg_" + k, *out[k])
    _put(row, "kinds of chance", "xg_a_shot", ratio(out["open"][0] + out["set"][0] + out["fast"][0], out["n"][0]),
         ratio(out["open"][1] + out["set"][1] + out["fast"][1], out["n"][1]))
    _put(row, "kinds of chance", "best_chance", *top)


def momentum(row, points):
    v = np.array([p[1] for p in points], float)
    t = np.array([p[0] for p in points], float)
    if len(v) < 60:
        return
    both = lambda name, z: _put(row, "momentum", name, z, -z)
    both("mom_mean", v.mean())
    both("mom_share", (v > 0).mean() - (v < 0).mean())
    both("mom_first15", v[t <= 15].mean())
    both("mom_last15", v[t >= 76].mean() if (t >= 76).any() else 0.0)
    both("mom_fade", (v[t >= 60].mean() if (t >= 60).any() else 0.0) - v[t <= 30].mean())
    _put(row, "momentum", "mom_swing", v.std(), v.std())
    runs, best = [0, 0], [0, 0]
    for z in v:
        for s in (0, 1):
            runs[s] = runs[s] + 1 if (z > 0) == (s == 0) and z != 0 else 0
            best[s] = max(best[s], runs[s])
    _put(row, "momentum", "mom_spell", *best)


def shot_places(row, shots):
    """PitchAPI's rows: minute, side, x, y, xg, xgot, goal, own goal, on target, situation, foot, name."""
    for name, f in (("shot_distance", lambda q: np.mean([math.hypot(105 - q_[2], 34 - q_[3]) for q_ in q])),
                    ("headers", lambda q: np.mean([q_[10] == "Header" for q_ in q])),
                    ("shot_centre", lambda q: np.mean([abs(34 - q_[3]) for q_ in q])),
                    ("shooters", lambda q: len({q_[11] for q_ in q}))):
        side = [[r for r in shots if r[1] == s and not r[7] and r[2] is not None and r[3] is not None] for s in (0, 1)]
        _put(row, "shot places", name, *[f(q) if q else None for q in side])


KEYS = "aer gdw drb pas lb".split()


def player_sums(row, side_rows):
    """What the two teams' players did, from the line-ups' rows."""
    got = []
    for data in side_rows:
        xi = [r for r in data.get("starters") or [] if r and r[0]]
        subs = [r for r in data.get("subs") or [] if r and r[0] and r[5]]
        both = xi + subs
        s = [r[12].get("s") or {} for r in both if len(r) > 12 and isinstance(r[12], dict)]
        tot = lambda k: sum(q.get(k) or 0 for q in s) if s else None
        pair = lambda k: ratio(sum((q.get(k) or [0, 0])[0] for q in s), sum((q.get(k) or [0, 0])[1] for q in s)) if s else None
        num = lambda rows, i: [r[i] for r in rows if isinstance(r[i], (int, float))]
        off = [float(str(r[12]["on"]).split("+")[0]) for r in subs if len(r) > 12 and isinstance(r[12], dict) and r[12].get("on")]
        got.append({
            "rating_xi": np.mean(num(xi, 4)) if len(num(xi, 4)) > 8 else None, "rating_subs": np.mean(num(subs, 4)) if num(subs, 4) else None,
            "rating_low": min(num(xi, 4)) if len(num(xi, 4)) > 8 else None, "rating_top": max(num(xi, 4)) if len(num(xi, 4)) > 8 else None,
            "xa": sum(num(both, 9)) if num(both, 9) else None, "aerials": pair("aer"), "ground_duels": pair("gdw"), "dribbles": pair("drb"),
            "pass_share": pair("pas"), "long_balls": ratio(sum((q.get("lb") or [0, 0])[1] for q in s), sum((q.get("pas") or [0, 0])[1] for q in s)) if s else None,
            "touches": tot("tch"), "box_touches": tot("box"), "recoveries": tot("rec"), "interceptions": tot("int"), "tackles": tot("tkl"),
            "clearances": tot("clr"), "blocks": tot("blk"), "errors": tot("err"), "dispossessed": tot("dsp"), "key_passes": tot("kp"),
            "dribbled_past": tot("dpast"), "keeper_saved": tot("gpr"), "subs_minutes": sum(num(subs, 5)) if subs else None,
            "first_sub": min(off) if off else None})
    for k in got[0]:
        _put(row, "what the players did", k, got[0][k], got[1][k])


def extract():
    """-> matches in order [(Match, season, league)], stats array [match, stat, side], the raw tables features.py needs."""
    slices = [s for s in pipeline.load_slices() if s.season <= 2026]
    order = sorted([(m, s.season, s.league) for s in slices for m in s.matches if m.played and on_pitch(m) is not None],
                   key=lambda g: (g[0].date, g[0].match_id))
    xg, shots, extras = pipeline.shot_table(), pipeline.raw_shot_table(), read("data/match_extras.json")["matches"]
    events, refs = read("data/match_events.json")["matches"], read("data/referees.json")["matches"]
    fot, nshots = read(RAW / "fotmob_match_extras.json"), read(RAW / "nifs_shots.json")
    suspect = set(map(str, nshots["suspect"])) | set(map(str, nshots["empty"]))
    lineups = pipeline.lineup_history()
    rows, odd = [], {"goals": 0, "sides": 0}
    for m, season, league in order:
        row, mid, p = {}, m.match_id, on_pitch(m)
        h, a = p.home_goals, p.away_goals
        results(row, h, a)
        goals = None
        if mid in events:
            goals = [(float(t), s) for t, s in events[mid].get("goals", [])]
        elif mid in shots:
            goals = [(float(r[0]), r[1]) for r in shots[mid] if r[3]]
            if (sum(s == 0 for _, s in goals), sum(s == 1 for _, s in goals)) != (h, a):     # own goals sit with the shooter's side
                goals = [(float(r[0]), 1 - r[1] if r[4] else r[1]) for r in shots[mid] if r[3]]
        if goals is not None and (sum(s == 0 for _, s in goals), sum(s == 1 for _, s in goals)) != (h, a):
            odd["goals"] += 1
            goals = None
        if goals is not None:
            timing(row, sorted(goals), h, a)
        n = nshots["matches"].get(mid)
        if n and mid not in suspect:
            (hs, ht), (as_, at) = n
            _put(row, "shots", "shots", hs, as_)
            _put(row, "shots", "on_target", ht, at)
            _put(row, "shots", "accuracy", ratio(ht, hs), ratio(at, as_))
            _put(row, "shots", "conversion", ratio(min(h, ht), ht), ratio(min(a, at), at))
            _put(row, "shots", "shot_share", ratio(ht + 1, ht + at + 2), ratio(at + 1, ht + at + 2))
        x = xg.get(mid)
        if x:
            _put(row, "xG", "xg", x[0], x[1])
            _put(row, "xG", "over_xg", h - x[0], a - x[1])
            _put(row, "xG", "xg_points", *xpts(x[0], x[1]))
            _put(row, "xG", "xg_share", (x[0] + .2) / (x[0] + x[1] + .4), (x[1] + .2) / (x[0] + x[1] + .4))
            _put(row, "xG", "points_over_xg", 3 * (h > a) + (h == a) - xpts(x[0], x[1])[0], 3 * (a > h) + (h == a) - xpts(x[0], x[1])[1])
            if len(x) >= 6:
                _put(row, "xG", "np_xg", x[4], x[5])
            if len(x) >= 4 and x[2] is not None:
                _put(row, "xG on target", "xgot", x[2], x[3])
                _put(row, "xG on target", "placement", x[2] - x[0], x[3] - x[1])
                _put(row, "xG on target", "over_xgot", h - x[2], a - x[3])
        f = fot.get(mid)
        if f and x and goals is not None:
            sums = [sum(r[2] or 0 for r in f["shots"] if r[1] == s) for s in (0, 1)]
            flip = abs(sums[1] - x[0]) + abs(sums[0] - x[1]) < abs(sums[0] - x[0]) + abs(sums[1] - x[1])
            if min(abs(sums[1] - x[0]) + abs(sums[0] - x[1]), abs(sums[0] - x[0]) + abs(sums[1] - x[1])) > .6:
                odd["sides"] += 1
            else:
                shot_mix(row, [(float(r[0]), 1 - r[1] if flip else r[1], r[2] or 0.0, r[3]) for r in f["shots"] if not r[4]], goals)
        elif mid in extras and goals is not None and extras[mid].get("shots"):
            shot_mix(row, [(float(r[0]), r[1], r[4] or 0.0, r[9]) for r in extras[mid]["shots"] if not r[7]], goals)
        e = extras.get(mid)
        if e:
            for k, v in (e.get("advanced") or {}).items():
                _put(row, "team play", k, *v)
            for k, v in (e.get("stats") or {}).items():
                _put(row, "team play", k, *v)
            if e.get("momentum"):
                momentum(row, e["momentum"])
            if e.get("shots"):
                shot_places(row, e["shots"])
        r = refs.get(mid)
        if r:
            for k in ("yellow", "red", "fouls", "penalties"):
                if r.get(k):
                    _put(row, "discipline", k, *r[k])
        elif mid in events:
            c = events[mid].get("cards", [])
            _put(row, "discipline", "yellow", *[sum(q[1] == s and "Yellow" in q[2] and "Red" not in q[2] for q in c) for s in (0, 1)])
            _put(row, "discipline", "red", *[sum(q[1] == s and "Red" in q[2] for q in c) for s in (0, 1)])
        ln = lineups.get(mid)
        if ln and ln.get("home") and ln.get("away"):
            player_sums(row, (ln["home"], ln["away"]))
        rows.append(row)
    V = np.full((len(rows), len(STATS), 2), np.nan)
    at = {k: i for i, k in enumerate(STATS)}
    for i, row in enumerate(rows):
        for k, v in row.items():
            V[i, at[k]] = v
    return order, V, {"lineups": lineups, "referees": {k: pipeline.normalize_referee_name(v["referee"]) for k, v in refs.items() if v.get("referee")},
                      "crowds": read(RAW / "nifs_crowds.json")["matches"], "stadiums": read(RAW / "nifs_crowds.json")["stadiums"],
                      "other": read(RAW / "fotmob_other_matches.json")["matches"], "values": pipeline.market_values(),
                      "country": {k: v[1] for k, v in read("data/player_info.json").items() if v and len(v) > 1},
                      "capacity": read("data/stadium_capacity.json")["stadiums"]}, odd


if __name__ == "__main__":
    import time
    from collections import Counter
    t = time.time()
    order, V, raw, odd = extract()
    lg = np.array([g[2] for g in order]); s = np.array([g[1] for g in order])
    print(len(order), "matches", len(STATS), "stats", round(time.time() - t, 1), "s; dropped:", odd, Counter(FAMILY.values()))
    for i, k in enumerate(STATS):
        ok = ~np.isnan(V[:, i, 0]); f = lambda j: f"{ok[j].mean():.2f}"
        print(f"{FAMILY[k]:22s}{k:20s} ES15-19 {f((lg == 'eliteserien') & (s < 2020))} ES20 {f((lg == 'eliteserien') & (s == 2020))} ES21+ {f((lg == 'eliteserien') & (s > 2020))} "
              f"OB {f((lg != 'eliteserien') & (s < 2023))} OB23+ {f((lg != 'eliteserien') & (s >= 2023))} mean {np.nanmean(V[:, i, 0]):.3f} {np.nanmean(V[:, i, 1]):.3f}")
