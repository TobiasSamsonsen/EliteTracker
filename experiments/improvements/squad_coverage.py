"""Squad coverage research (December 2026): what measures how much worse a club gets when a regular is out?

Eliteserien 2025-2026 from PitchAPI `data/lineups.json` (432 matches), fotmob npxG (`data/xg.json`) and
fotmob's current squads (`data/squads.json`: positions, transfer value, age). Display research only.

1. Rating reliability: split-half per player-season gives the per-90 noise and the true spread, hence the
   prior weight (minutes) an Empirical Bayes rating should carry.
2. Prior for a low-minute player: which mean predicts his later rating best? Position mean, replacement
   level, club mean, selection (start share), market value. 2026 first half -> second half.
3. Does lineup quality move results within a club-season? Match npxG difference on home/away club-season
   strengths plus beta * (XI quality home - away), XI quality from each signal, leave-the-match-out.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from elitetracker.pipeline import load_slices

ROOT = Path("data")
NAMED: list[dict] = []  # every player in a matchday squad, unused subs too
FORM: dict = {}


def fold(name: str) -> str:
    import unicodedata
    s = name.lower()
    for a, b in (("ø", "o"), ("æ", "a"), ("å", "a"), ("ð", "d"), ("þ", "th"), ("ł", "l"), ("ß", "ss")):
        s = s.replace(a, b)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = s.replace("oe", "o").replace("aa", "a").replace("ae", "a")
    return " ".join("".join(c for c in s if c.isalpha() or c == " ").split())


def line_of(pos) -> str | None:
    if pos is None:
        return None
    n = int(pos)
    if n in (0, 11):
        return "gk"
    if n == 1 or 30 <= n < 60:
        return "def"
    if n == 2 or 60 <= n < 100:
        return "mid"
    if n == 3 or n >= 100:
        return "fwd"
    return None


def load():
    lineups = json.loads((ROOT / "lineups.json").read_text(encoding="utf-8"))["matches"]
    xg = json.loads((ROOT / "xg.json").read_text(encoding="utf-8"))["matches"]
    slices = [s for s in load_slices() if s.league == "eliteserien" and s.season in (2025, 2026)]
    matches = []
    apps = []  # one row per player appearance
    for s in slices:
        for m in s.matches:
            if not m.played or m.match_id not in lineups or m.match_id not in xg:
                continue
            lu = lineups[m.match_id]
            x = xg[m.match_id]
            matches.append({"id": m.match_id, "season": s.season, "date": m.date, "home": m.home_id, "away": m.away_id,
                            "npxg": (x[4], x[5]) if len(x) > 5 and x[4] is not None else (x[0], x[1]),
                            "goals": (m.home_goals, m.away_goals)})
            for side, team in (("home", m.home_id), ("away", m.away_id)):
                sd = lu.get(side) or {}
                for start, rows in ((True, sd.get("starters") or []), (False, sd.get("subs") or [])):
                    for r in rows:
                        pid, name, pos, shirt, rating, mins = r[:6]
                        if pid:
                            NAMED.append({"match": m.match_id, "season": s.season, "team": team, "pid": pid,
                                          "start": start, "pos": pos})
                        if not pid or not mins or mins <= 0:
                            continue
                        apps.append({"match": m.match_id, "season": s.season, "date": m.date, "team": team,
                                     "side": side, "pid": pid, "name": name, "pos": pos, "start": start,
                                     "mins": float(mins), "rating": None if rating is None else float(rating)})
    return matches, apps


def wmean(vals, wts):
    w = sum(wts)
    return sum(v * x for v, x in zip(vals, wts)) / w if w else None


def reliability(apps):
    """Per-90 noise variance and true spread from odd/even match halves within player-seasons."""
    by = defaultdict(list)
    for a in apps:
        if a["rating"] is not None:
            by[(a["pid"], a["season"])].append(a)
    num = den = 0.0
    pairs = []
    means = []
    for rows in by.values():
        rows.sort(key=lambda a: a["date"])
        odd, even = rows[0::2], rows[1::2]
        mo, me = sum(a["mins"] for a in odd), sum(a["mins"] for a in even)
        if mo < 270 or me < 270:
            continue
        a = wmean([x["rating"] for x in odd], [x["mins"] for x in odd])
        b = wmean([x["rating"] for x in even], [x["mins"] for x in even])
        pairs.append((a, b, mo, me))
        num += (a - b) ** 2
        den += 90 / mo + 90 / me
    noise90 = num / den  # variance of a 90-minute rating around the player's true level
    # true variance: variance of full means minus average noise of those means
    full = [((a * mo + b * me) / (mo + me), mo + me) for a, b, mo, me in pairs]
    mu = sum(f for f, _ in full) / len(full)
    var_obs = sum((f - mu) ** 2 for f, _ in full) / (len(full) - 1)
    noise_avg = sum(noise90 * 90 / m for _, m in full) / len(full)
    tau2 = var_obs - noise_avg
    r = float(np.corrcoef([p[0] for p in pairs], [p[1] for p in pairs])[0, 1])
    return {"n": len(pairs), "noise90_sd": math.sqrt(noise90), "true_sd": math.sqrt(max(tau2, 1e-9)),
            "prior_mins": 90 * noise90 / max(tau2, 1e-9), "split_half_r": r}


def ols(X, y, w=None):
    X = np.asarray(X, float)
    y = np.asarray(y, float)
    if w is not None:
        sw = np.sqrt(np.asarray(w, float))
        X, y = X * sw[:, None], y * sw
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = max(1, len(y) - np.linalg.matrix_rank(X))
    s2 = resid @ resid / dof
    cov = s2 * np.linalg.pinv(X.T @ X)
    return beta, np.sqrt(np.diag(cov)), resid


def squads():
    data = json.loads((ROOT / "squads.json").read_text(encoding="utf-8"))["teams"]
    out = {}
    for tid, e in data.items():
        for name, shirt, line, injury, positions, value, age in e["players"]:
            out[(tid, fold(name))] = {"value": value, "age": age, "positions": positions, "line": line}
    return out


def prior_test(apps, rel):
    """2026: estimate from the first half, predict second-half ratings. Which prior mean wins?"""
    a26 = [a for a in apps if a["season"] == 2026 and a["rating"] is not None]
    dates = sorted({a["date"] for a in a26})
    cut = dates[len(dates) // 2]
    h1 = [a for a in a26 if a["date"] < cut]
    h2 = [a for a in a26 if a["date"] >= cut]
    sq = squads()
    k = rel["prior_mins"]

    def agg(rows):
        d = defaultdict(lambda: {"m": 0.0, "s": 0.0, "starts": 0, "apps": 0, "team": None, "lines": defaultdict(float), "name": ""})
        for a in rows:
            p = d[a["pid"]]
            p["m"] += a["mins"]
            p["s"] += a["rating"] * a["mins"]
            p["starts"] += a["start"]
            p["apps"] += 1
            p["team"] = a["team"]
            p["name"] = a["name"]
            ln = line_of(a["pos"])
            if ln:
                p["lines"][ln] += a["mins"]
        for p in d.values():
            p["r"] = p["s"] / p["m"]
            p["line"] = max(p["lines"], key=p["lines"].get) if p["lines"] else "mid"
        return d

    A, B = agg(h1), agg(h2)
    team_matches = defaultdict(set)
    for a in h1:
        team_matches[a["team"]].add(a["match"])
    # league position means and replacement levels from H1 regulars
    by_line = defaultdict(list)
    for p in A.values():
        if p["m"] >= 450:
            by_line[p["line"]].append(p["r"])
    pos_mean = {ln: float(np.mean(v)) for ln, v in by_line.items()}
    rep = {ln: float(np.percentile(v, 10)) for ln, v in by_line.items()}
    club_mean = {}
    for t in team_matches:
        ps = [p for p in A.values() if p["team"] == t]
        club_mean[t] = sum(p["s"] for p in ps) / sum(p["m"] for p in ps)
    league_mean = sum(p["s"] for p in A.values()) / sum(p["m"] for p in A.values())

    # features for a fitted prior: position offset, club offset, start share, log value, age
    rows = []
    for pid, p in A.items():
        share = p["starts"] / max(1, len(team_matches[p["team"]]))
        meta = sq.get((p["team"], fold(p["name"]))) or {}
        val = meta.get("value")
        rows.append((pid, p, share, math.log10(val) if val else None, meta.get("age")))

    def fit_prior(use):
        # regress H1 means on features, weighted by reliability m/(m+k), players with 180+ minutes
        X, y, w = [], [], []
        for pid, p, share, lv, age in rows:
            if p["m"] < 180:
                continue
            f = feat(p, share, lv, age, use)
            if f is None:
                continue
            X.append(f)
            y.append(p["r"])
            w.append(p["m"] / (p["m"] + k))
        beta, se, _ = ols(X, y, w)
        return beta

    def feat(p, share, lv, age, use):
        f = [1.0, pos_mean[p["line"]] - league_mean]
        if "club" in use:
            f.append(club_mean[p["team"]] - league_mean)
        if "share" in use:
            f.append(share)
        if "value" in use:
            if lv is None:
                return None
            f.append(lv)
        if "age" in use:
            if age is None:
                return None
            f += [age, age * age / 100]
        return f

    variants = {
        "replacement level, 270 min (old)": ("fixed", lambda p, *_: rep[p["line"]], 270),
        "position mean": ("fixed", lambda p, *_: pos_mean[p["line"]], k),
        "position + club mean": ("fit", ("club",), k),
        "position + club + start share": ("fit", ("club", "share"), k),
        "position + club + share + value": ("fit", ("club", "share", "value"), k),
        "position + club + share + value + age": ("fit", ("club", "share", "value", "age"), k),
        "position + value + age": ("fit", ("value", "age"), k),
    }
    print(f"\n2. Prior for the rating of a player with few minutes (2026, split {cut}; prior weight {k:.0f} min)")
    print(f"   {'prior mean':42s} {'all: r':>8s} {'RMSE':>6s} {'<450 min: r':>12s} {'RMSE':>6s} {'n':>4s}")
    for label, (kind, spec, kk) in variants.items():
        beta = fit_prior(spec) if kind == "fit" else None
        preds, truth, wts, low = [], [], [], []
        for pid, p, share, lv, age in rows:
            q = B.get(pid)
            if not q or q["m"] < 180:
                continue
            if kind == "fit":
                f = feat(p, share, lv, age, spec)
                if f is None:
                    continue
                mu = float(np.dot(beta, f))
            else:
                mu = spec(p)
            est = (p["s"] + kk * mu) / (p["m"] + kk)
            preds.append(est)
            truth.append(q["r"])
            wts.append(q["m"])
            low.append(p["m"] < 450)
        preds, truth, wts, low = map(np.asarray, (preds, truth, wts, low))
        def score(mask):
            e = preds[mask] - truth[mask]
            return float(np.corrcoef(preds[mask], truth[mask])[0, 1]), float(np.sqrt(np.average(e ** 2, weights=wts[mask])))
        r_all, rm_all = score(np.ones_like(low, bool))
        r_low, rm_low = score(low)
        print(f"   {label:42s} {r_all:8.3f} {rm_all:6.3f} {r_low:12.3f} {rm_low:6.3f} {len(preds):4d}")
    return pos_mean, league_mean


def team_effect(matches, apps, rel):
    """Within club-season: does the XI's quality move the npxG difference? One row a match."""
    k = rel["prior_mins"]
    sq = squads()
    by_ps = defaultdict(list)
    for a in apps:
        if a["rating"] is not None:
            by_ps[(a["pid"], a["season"])].append(a)
    team_n = defaultdict(set)
    for a in apps:
        team_n[(a["team"], a["season"])].add(a["match"])
    starters = defaultdict(list)
    for a in apps:
        if a["start"]:
            starters[(a["match"], a["side"])].append(a)
    # position means per season among regulars
    lines = defaultdict(list)
    for (pid, season), rows in by_ps.items():
        m = sum(r["mins"] for r in rows)
        if m >= 450:
            ln = max(("gk", "def", "mid", "fwd"), key=lambda L: sum(r["mins"] for r in rows if line_of(r["pos"]) == L))
            lines[(season, ln)].append(wmean([r["rating"] for r in rows], [r["mins"] for r in rows]))
    pos_mean = {key: float(np.mean(v)) for key, v in lines.items()}
    rep = {key: float(np.percentile(v, 10)) for key, v in lines.items()}

    def q_rating(a, match_id, prior, kk):
        rows = [r for r in by_ps[(a["pid"], a["season"])] if r["match"] != match_id]
        m = sum(r["mins"] for r in rows)
        s = sum(r["rating"] * r["mins"] for r in rows)
        mu = prior[(a["season"], line_of(a["pos"]) or "mid")]
        return (s + kk * mu) / (m + kk)

    def q_share(a, match_id):
        rows = [r for r in by_ps[(a["pid"], a["season"])] if r["match"] != match_id and r["start"]]
        return len(rows) / max(1, len(team_n[(a["team"], a["season"])]) - 1)

    def q_value(a, match_id):
        meta = sq.get((a["team"], fold(a["name"])))
        v = meta.get("value") if meta else None
        return math.log10(v) if v else None

    signals = {
        "rating, prior = position mean (EB)": lambda a, mid: q_rating(a, mid, pos_mean, k),
        "rating, prior = replacement, 270 (old)": lambda a, mid: q_rating(a, mid, rep, 270),
        "start share (coach's choice)": q_share,
        "log10 market value (2026 only)": q_value,
    }
    print("\n3. Does XI quality move results within a club-season? npxG diff ~ club-season strengths + beta * dXI")
    print(f"   {'signal':42s} {'beta':>8s} {'se':>7s} {'t':>6s} {'n':>4s}  {'beta per SD of XI change':>26s}")
    out = {}
    for label, fn in signals.items():
        rows = []
        for m in matches:
            qh = [fn(a, m["id"]) for a in starters[(m["id"], "home")]]
            qa = [fn(a, m["id"]) for a in starters[(m["id"], "away")]]
            if len(qh) != 11 or len(qa) != 11 or any(v is None for v in qh + qa):
                continue
            rows.append((m, sum(qh), sum(qa)))
        clubs = sorted({(m["home"], m["season"]) for m, *_ in rows} | {(m["away"], m["season"]) for m, *_ in rows})
        idx = {c: i for i, c in enumerate(clubs)}
        X, y, dxi = [], [], []
        for m, qh, qa in rows:
            f = [0.0] * len(clubs)
            f[idx[(m["home"], m["season"])]] += 1
            f[idx[(m["away"], m["season"])]] -= 1
            X.append([1.0] + f + [qh - qa])
            y.append(m["npxg"][0] - m["npxg"][1])
        # demeaned XI change, for the size of a typical change
        X = np.asarray(X)
        beta, se, _ = ols(X, y)
        # within-club SD of the XI quality sum
        per = defaultdict(list)
        for m, qh, qa in rows:
            per[(m["home"], m["season"])].append(qh)
            per[(m["away"], m["season"])].append(qa)
        sd = float(np.sqrt(np.mean([np.var(v) for v in per.values() if len(v) > 3])))
        b, s = beta[-1], se[-1]
        out[label] = (b, s, sd)
        print(f"   {label:42s} {b:8.3f} {s:7.3f} {b / s:6.2f} {len(rows):4d}  {b * sd:+.3f} npxG (XI SD {sd:.2f})")
    return out


def team_effect_split(matches, apps, rel):
    """As team_effect, but each match's XI is valued from the other half of its club-season (alternate
    matches), so a player's quality never contains the match it is tested on."""
    k = rel["prior_mins"]
    sq = squads()
    order = defaultdict(list)
    for m in matches:
        for t in (m["home"], m["away"]):
            order[(t, m["season"])].append((m["date"], m["id"]))
    half = {}
    for key, lst in order.items():
        for i, (_, mid) in enumerate(sorted(lst)):
            half[(key[0], mid)] = i % 2
    stats = defaultdict(lambda: {"m": 0.0, "s": 0.0, "starts": 0, "named": 0, "lines": defaultdict(float)})
    team_half_n = defaultdict(int)
    for m in matches:
        for t in (m["home"], m["away"]):
            team_half_n[(t, m["season"], half[(t, m["id"])])] += 1
    for a in apps:
        h = half[(a["team"], a["match"])]
        st = stats[(a["pid"], a["season"], h)]
        if a["rating"] is not None:
            st["m"] += a["mins"]
            st["s"] += a["rating"] * a["mins"]
        ln = line_of(a["pos"])
        if ln:
            st["lines"][ln] += a["mins"]
    for n in NAMED:
        h = half[(n["team"], n["match"])]
        st = stats[(n["pid"], n["season"], h)]
        st["named"] += 1
        st["starts"] += n["start"]
        st["team"] = n["team"]
    lines = defaultdict(list)
    for (pid, season, h), st in stats.items():
        if st["m"] >= 450:
            ln = max(st["lines"], key=st["lines"].get)
            lines[(season, ln)].append(st["s"] / st["m"])
    pos_mean = {key: float(np.mean(v)) for key, v in lines.items()}
    rep = {key: float(np.percentile(v, 10)) for key, v in lines.items()}

    def other(a, mid):
        h = half[(a["team"], mid)]
        return stats.get((a["pid"], a["season"], 1 - h)) or {"m": 0.0, "s": 0.0, "starts": 0, "named": 0}, team_half_n[(a["team"], a["season"], 1 - h)]

    def rating(prior, kk):
        def f(a, mid):
            st, _ = other(a, mid)
            mu = prior[(a["season"], line_of(a["pos"]) or "mid")]
            return (st["s"] + kk * mu) / (st["m"] + kk)
        return f

    def share(a, mid):
        st, n = other(a, mid)
        return st["starts"] / max(1, n)

    def avail(a, mid):
        st, n = other(a, mid)
        # starts per matchday squad, shrunk toward a quarter with two squads' weight
        return (st["starts"] + 0.5) / (st["named"] + 2)

    def mins_share(a, mid):
        st, n = other(a, mid)
        return st["m"] / max(1, 90 * n)

    def value(a, mid):
        meta = sq.get((a["team"], fold(a["name"])))
        v = meta.get("value") if meta else None
        return math.log10(v) if v else None

    starters = defaultdict(list)
    for a in apps:
        if a["start"]:
            starters[(a["match"], a["side"])].append(a)

    def fit(fns, label, show=True, season=None, form=False, target="npxg"):
        rows = []
        for m in matches:
            if season and m["season"] != season:
                continue
            hs, as_ = starters[(m["id"], "home")], starters[(m["id"], "away")]
            if len(hs) != 11 or len(as_) != 11:
                continue
            vals = []
            ok = True
            for fn in fns:
                qh = [fn(a, m["id"]) for a in hs]
                qa = [fn(a, m["id"]) for a in as_]
                if any(v is None for v in qh + qa):
                    ok = False
                    break
                vals.append(sum(qh) - sum(qa))
            if ok:
                rows.append((m, vals))
        clubs = sorted({(m["home"], m["season"]) for m, _ in rows} | {(m["away"], m["season"]) for m, _ in rows})
        idx = {c: i for i, c in enumerate(clubs)}
        X, y = [], []
        for m, vals in rows:
            f = [0.0] * len(clubs)
            f[idx[(m["home"], m["season"])]] += 1
            f[idx[(m["away"], m["season"])]] -= 1
            ctrl = [FORM.get((m["home"], m["id"]), 0.0) - FORM.get((m["away"], m["id"]), 0.0)] if form else []
            X.append([1.0] + f + ctrl + vals)
            y.append(m[target][0] - m[target][1])
        beta, se, resid = ols(X, y)
        b, e = beta[-len(fns):], se[-len(fns):]
        if show:
            parts = "  ".join(f"{bb:+.3f} (t {bb / ee:+.2f})" for bb, ee in zip(b, e))
            print(f"   {label:46s} {parts}   n {len(rows)}")
        return b, e

    print("\n3b. Same, XI valued from the other half of the club-season (no leak). beta (t) per unit of XI sum:")
    fit([rating(pos_mean, k)], "rating EB, prior position mean, 696 min")
    fit([rating(pos_mean, 270)], "rating EB, prior position mean, 270 min")
    fit([rating(rep, 270)], "rating, prior replacement, 270 (old)")
    fit([share], "start share of club matches")
    fit([avail], "start rate when in the squad")
    fit([mins_share], "minutes share")
    fit([rating(pos_mean, k), avail], "rating EB + start rate when in squad")
    fit([rating(pos_mean, k), mins_share], "rating EB + minutes share")
    # usual XI of the other half: its eleven most-started players
    usual = {}
    for (pid, season, h), st in stats.items():
        if st.get("team"):
            usual.setdefault((st["team"], season, h), []).append((st["starts"], pid))
    usual = {key: {pid for _, pid in sorted(v, reverse=True)[:11]} for key, v in usual.items()}

    def is_usual(a, mid):
        h = half[(a["team"], mid)]
        return 1.0 if a["pid"] in usual.get((a["team"], a["season"], 1 - h), set()) else 0.0

    # market value (2026, current squads): a starter no longer at the club takes the club's median
    club_vals = defaultdict(list)
    for (tid, _), meta in sq.items():
        if meta.get("value"):
            club_vals[tid].append(math.log10(meta["value"]))
    club_med = {t: float(np.median(v)) for t, v in club_vals.items()}

    def value_imp(a, mid):
        meta = sq.get((a["team"], fold(a["name"])))
        v = meta.get("value") if meta else None
        return math.log10(v) if v else club_med.get(a["team"])

    def value_known(a, mid):
        meta = sq.get((a["team"], fold(a["name"])))
        return 1.0 if meta and meta.get("value") else 0.0

    def gk_only(fn):
        return lambda a, mid: fn(a, mid) if line_of(a["pos"]) == "gk" else 0.0

    def outfield_only(fn):
        return lambda a, mid: fn(a, mid) if line_of(a["pos"]) != "gk" else 0.0

    # form: a club's npxG difference over its previous five matches
    seq = defaultdict(list)
    for m in sorted(matches, key=lambda m: m["date"]):
        for side, t in ((0, m["home"]), (1, m["away"])):
            past = seq[(t, m["season"])][-5:]
            FORM[(t, m["id"])] = float(np.mean(past)) if past else 0.0
            seq[(t, m["season"])].append((m["npxg"][side] - m["npxg"][1 - side]))

    print("\n3c. Robustness (other-half, no leak)")
    fit([is_usual], "usual starters in the XI (count)")
    fit([is_usual], "usual starters, form control", form=True)
    fit([avail], "start rate in squad, form control", form=True)
    fit([avail], "start rate in squad, 2025 only", season=2025)
    fit([avail], "start rate in squad, 2026 only", season=2026)
    fit([avail], "start rate in squad, target goals", target="goals")
    fit([gk_only(avail), outfield_only(avail)], "start rate: keeper | outfield")
    print("   market value, 2026 (club median for departed starters):")
    fit([value_imp], "log10 value", season=2026)
    fit([value_imp, value_known], "log10 value + known count", season=2026)
    fit([avail], "start rate (same 2026 rows)", season=2026)
    fit([avail, value_imp], "start rate + log10 value", season=2026)
    fit([is_usual, value_imp], "usual + log10 value", season=2026)
    return stats, half


def team_effect_chrono(matches, apps, rel, min_played=6):
    """Each match's XI valued only from the club's earlier matches that season, so a result can never
    reach back into the selection measure (coaches drop players after bad results)."""
    k = rel["prior_mins"]
    sq = squads()
    named_by = defaultdict(list)
    for n in NAMED:
        named_by[n["match"]].append(n)
    apps_by = defaultdict(list)
    for a in apps:
        apps_by[a["match"]].append(a)
    st = defaultdict(lambda: {"m": 0.0, "s": 0.0, "starts": 0, "named": 0, "line": defaultdict(float)})
    club_n = defaultdict(int)
    line_pool = defaultdict(list)  # (season, line) -> ratings of regulars, for the EB prior (previous season)
    rows = []
    club_vals = defaultdict(list)
    for (tid, _), meta in sq.items():
        if meta.get("value"):
            club_vals[tid].append(math.log10(meta["value"]))
    club_med = {t: float(np.median(v)) for t, v in club_vals.items()}
    pos_mean = {"gk": 6.9, "def": 6.9, "mid": 6.9, "fwd": 6.9}
    for m in sorted(matches, key=lambda m: m["date"]):
        feats = {}
        ok = True
        for side, team in (("home", m["home"]), ("away", m["away"])):
            n_before = club_n[(team, m["season"])]
            if n_before < min_played:
                ok = False
            starters = [a for a in apps_by[m["id"]] if a["side"] == side and a["start"]]
            if len(starters) != 11:
                ok = False
                continue
            usual = sorted(((v["starts"], pid) for (pid, season, t), v in st.items() if t == team and season == m["season"]), reverse=True)[:11]
            usual = {pid for _, pid in usual}
            f = {"avail": 0.0, "share": 0.0, "usual": 0.0, "rating": 0.0, "value": 0.0, "known": 0.0}
            for a in starters:
                v = st.get((a["pid"], m["season"], team)) or {"m": 0.0, "s": 0.0, "starts": 0, "named": 0}
                f["avail"] += (v["starts"] + 0.5) / (v["named"] + 2)
                f["share"] += v["starts"] / max(1, n_before)
                f["usual"] += a["pid"] in usual
                ln = line_of(a["pos"]) or "mid"
                f["rating"] += (v["s"] + k * pos_mean[ln]) / (v["m"] + k)
                meta = sq.get((team, fold(a["name"])))
                val = meta.get("value") if meta else None
                f["value"] += math.log10(val) if val else club_med.get(team, 5.5)
                f["known"] += bool(val)
            feats[side] = f
        if ok:
            rows.append((m, feats["home"], feats["away"]))
        # update after the match
        for side, team in (("home", m["home"]), ("away", m["away"])):
            club_n[(team, m["season"])] += 1
        for n in named_by[m["id"]]:
            v = st[(n["pid"], n["season"], n["team"])]
            v["named"] += 1
            v["starts"] += n["start"]
        for a in apps_by[m["id"]]:
            if a["rating"] is not None:
                v = st[(a["pid"], a["season"], a["team"])]
                v["m"] += a["mins"]
                v["s"] += a["rating"] * a["mins"]

    def fit(keys, label, season=None, target="npxg", form=False):
        sel = [r for r in rows if not season or r[0]["season"] == season]
        clubs = sorted({(m["home"], m["season"]) for m, *_ in sel} | {(m["away"], m["season"]) for m, *_ in sel})
        idx = {c: i for i, c in enumerate(clubs)}
        X, y = [], []
        for m, fh, fa in sel:
            f = [0.0] * len(clubs)
            f[idx[(m["home"], m["season"])]] += 1
            f[idx[(m["away"], m["season"])]] -= 1
            ctrl = [FORM.get((m["home"], m["id"]), 0.0) - FORM.get((m["away"], m["id"]), 0.0)] if form else []
            X.append([1.0] + f + ctrl + [fh[key] - fa[key] for key in keys])
            y.append(m[target][0] - m[target][1])
        beta, se, _ = ols(X, y)
        b, e = beta[-len(keys):], se[-len(keys):]
        parts = "  ".join(f"{bb:+.3f} (t {bb / ee:+.2f})" for bb, ee in zip(b, e))
        print(f"   {label:46s} {parts}   n {len(sel)}")
        return b, e

    print(f"\n3d. Chronological (only earlier matches that season; both clubs {min_played}+ played)")
    for target in ("npxg", "goals"):
        print(f"   target: {target} difference")
        fit(["avail"], "start rate in squad", target=target)
        fit(["share"], "start share", target=target)
        fit(["usual"], "usual starters in the XI (count)", target=target)
        fit(["usual"], "usual starters, form control", target=target, form=True)
        fit(["rating"], "rating EB (position prior, 696 min)", target=target)
        fit(["avail", "rating"], "start rate + rating", target=target)
        fit(["value"], "log10 value (2026)", season=2026, target=target)
        fit(["avail", "value"], "start rate + log10 value (2026)", season=2026, target=target)
    return rows


def elo_pre():
    from elitetracker.model.career import replay
    from elitetracker.model.elo import EloConfig
    from elitetracker.pipeline import NORMALIZED_DIR, market_values, playoff_played, seed_ratings, shot_table
    slices = load_slices(NORMALIZED_DIR)
    seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
    out = {}
    for season, _, _, pairs in replay(slices, seeds, EloConfig(), shots=shot_table(NORMALIZED_DIR),
                                      values=market_values(NORMALIZED_DIR), playoffs=playoff_played(NORMALIZED_DIR)):
        for m, (hb, ab) in pairs:
            out[m.match_id] = (hb, ab)
    return out


def team_effect_elo(matches, apps, rel, min_played=6):
    """Club strength from the pre-match Elo (chronological), each XI measured against the club's own usual
    XI so far: npxG diff ~ home + Elo diff + beta * (XI - usual XI) diff. No fixed effects, no look-ahead."""
    k = rel["prior_mins"]
    sq = squads()
    elo = elo_pre()
    named_by = defaultdict(list)
    for n in NAMED:
        named_by[n["match"]].append(n)
    apps_by = defaultdict(list)
    for a in apps:
        apps_by[a["match"]].append(a)
    st = defaultdict(lambda: {"m": 0.0, "s": 0.0, "starts": 0, "named": 0, "lines": defaultdict(float), "name": ""})
    club_n = defaultdict(int)
    club_vals = defaultdict(list)
    for (tid, _), meta in sq.items():
        if meta.get("value"):
            club_vals[tid].append(math.log10(meta["value"]))
    club_med = {t: float(np.median(v)) for t, v in club_vals.items()}
    prior = 6.9
    rows = []

    def q(pid, season, team, name):
        v = st.get((pid, season, team)) or {"m": 0.0, "s": 0.0, "starts": 0, "named": 0}
        meta = sq.get((team, fold(name)))
        val = meta.get("value") if meta else None
        return {"avail": (v["starts"] + 0.5) / (v["named"] + 2),
                "rating": (v["s"] + k * prior) / (v["m"] + k),
                "value": math.log10(val) if val else club_med.get(team, 5.5),
                "starts": v["starts"]}

    for m in sorted(matches, key=lambda m: m["date"]):
        feats = {}
        ok = m["id"] in elo
        for side, team in (("home", m["home"]), ("away", m["away"])):
            n_before = club_n[(team, m["season"])]
            starters = [a for a in apps_by[m["id"]] if a["side"] == side and a["start"]]
            if n_before < min_played or len(starters) != 11:
                ok = False
                continue
            cands = [(v["starts"], pid, v["name"]) for (pid, season, t), v in st.items() if t == team and season == m["season"]]
            usual = sorted(cands, reverse=True)[:11]
            uq = [q(pid, m["season"], team, name) for _, pid, name in usual]
            xq = [q(a["pid"], m["season"], team, a["name"]) for a in starters]
            uset = {pid for _, pid, _ in usual}
            f = {key: sum(x[key] for x in xq) - sum(x[key] for x in uq) for key in ("avail", "rating", "value")}
            f["missing"] = -float(len(uset - {a["pid"] for a in starters}))
            feats[side] = f
        if ok:
            rows.append((m, feats["home"], feats["away"], elo[m["id"]]))
        for side, team in (("home", m["home"]), ("away", m["away"])):
            club_n[(team, m["season"])] += 1
        for n in named_by[m["id"]]:
            v = st[(n["pid"], n["season"], n["team"])]
            v["named"] += 1
            v["starts"] += n["start"]
        for a in apps_by[m["id"]]:
            v = st[(a["pid"], a["season"], a["team"])]
            v["name"] = a["name"]
            if a["rating"] is not None:
                v["m"] += a["mins"]
                v["s"] += a["rating"] * a["mins"]

    def fit(keys, label, season=None, target="npxg"):
        sel = [r for r in rows if not season or r[0]["season"] == season]
        X = [[1.0, (e[0] - e[1]) / 100] + [fh[key] - fa[key] for key in keys] for m, fh, fa, e in sel]
        y = [m[target][0] - m[target][1] for m, *_ in sel]
        beta, se, _ = ols(X, y)
        b, e = beta[2:], se[2:]
        parts = "  ".join(f"{bb:+.3f} (t {bb / ee:+.2f})" for bb, ee in zip(b, e))
        print(f"   {label:40s} {parts}   elo/100 {beta[1]:+.3f}   n {len(sel)}")
        return beta, se

    print(f"\n3e. Pre-match Elo controls club strength; XI minus the club's usual XI so far ({min_played}+ played)")
    out = {}
    for target in ("npxg", "goals"):
        print(f"   target: {target} difference")
        out[(target, "avail")] = fit(["avail"], "start rate in squad (XI - usual)", target=target)
        fit(["missing"], "usual starters missing (count, neg)", target=target)
        fit(["rating"], "rating EB (XI - usual)", target=target)
        fit(["avail", "rating"], "start rate + rating", target=target)
        fit(["value"], "log10 value (XI - usual), 2026", season=2026, target=target)
        fit(["avail", "value"], "start rate + value, 2026", season=2026, target=target)
        fit(["avail"], "start rate, 2025", season=2025, target=target)
        fit(["avail"], "start rate, 2026", season=2026, target=target)
    # do strong clubs lose more per missing regular? missing x (club Elo - 1500) / 100
    for target in ("npxg", "goals"):
        X, y = [], []
        for m, fh, fa, e in rows:
            X.append([1.0, (e[0] - e[1]) / 100, fh["missing"] - fa["missing"],
                      fh["missing"] * (e[0] - 1500) / 100 - fa["missing"] * (e[1] - 1500) / 100])
            y.append(m[target][0] - m[target][1])
        beta, se, _ = ols(X, y)
        print(f"   {target}: per missing regular {beta[2]:+.3f} (t {beta[2] / se[2]:+.2f}),"
              f" x club Elo/100 above 1500 {beta[3]:+.3f} (t {beta[3] / se[3]:+.2f})")
    # typical size
    d = [fh["avail"] for _, fh, _, _ in rows] + [fa["avail"] for _, _, fa, _ in rows]
    mi = [fh["missing"] for _, fh, _, _ in rows] + [fa["missing"] for _, _, fa, _ in rows]
    print(f"   XI - usual start rate: mean {np.mean(d):+.2f}, SD {np.std(d):.2f}; per missing regular"
          f" {np.sum(d) / np.sum(mi):.3f} start rate")
    return rows, out


ROLE_LINE = {"gk": "gk", "cb": "def", "fb": "def", "cm": "mid", "w": "mid", "st": "fwd"}
RELATED = {frozenset(p) for p in (("cb", "fb"), ("fb", "w"), ("cm", "w"), ("w", "st"), ("cm", "st"), ("cb", "cm"))}


def role_of(pos) -> str | None:
    """Role group from fotmob's position id (row * 10 + column, column 1-9 right to left)."""
    if pos is None:
        return None
    n = int(pos)
    if n == 11:
        return "gk"
    row, col = (n // 10, n % 10) if n < 100 else (n // 10, n % 10)
    wide = col in (1, 2, 8, 9)
    if row <= 5:
        return "fb" if wide or row == 5 and col != 5 else "cb"
    if row == 6:
        return "cm"
    if row in (7, 8):
        return "w" if wide else "cm"
    if row in (9, 10):
        return "w" if col in (1, 2, 3, 7, 8, 9) else "st"
    return "st"


def fit_factor(roles: set, slot: str) -> float:
    if slot in roles:
        return 1.0
    if slot == "gk" or "gk" in roles and len(roles) == 1:
        return 0.0
    if any(frozenset((r, slot)) in RELATED for r in roles):
        return 0.85
    return 0.6


def hungarian(value):
    """Max-value assignment of rows (slots) to distinct columns (players); value is n x m, n <= m."""
    n, m = len(value), len(value[0])
    INF = float("inf")
    cost = [[-v for v in row] for row in value]
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [INF] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    out = [None] * n
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


def depth_2026(apps, elo_per_trust=25.0, not_named_weight=0.25):
    """Per club, current fotmob squad: the usual XI, then a second XI from the fit rest (each player once),
    each slot's drop in Elo = scale * (trust starter - trust backup * fit)."""
    sq_raw = json.loads((ROOT / "squads.json").read_text(encoding="utf-8"))["teams"]
    named = [n for n in NAMED if n["season"] == 2026]
    club_matches = defaultdict(list)
    for n in named:
        club_matches[n["team"]].append(n["match"])
    order = {}
    for t, ms in club_matches.items():
        uniq = sorted(set(ms), key=lambda mid: next(a["date"] for a in apps if a["match"] == mid) if False else mid)
        order[t] = uniq
    names = {}
    for a in apps:
        if a["season"] == 2026:
            names[(a["team"], a["pid"])] = a["name"]
    stat = defaultdict(lambda: {"starts": 0, "named": 0, "roles": defaultdict(int), "first": None})
    match_date = {a["match"]: a["date"] for a in apps}
    for n in sorted(named, key=lambda n: match_date.get(n["match"], "")):
        st = stat[(n["team"], n["pid"])]
        st["named"] += 1
        st["starts"] += n["start"]
        if st["first"] is None:
            st["first"] = match_date.get(n["match"], "")
        r = role_of(n["pos"])
        if r and n["start"]:
            st["roles"][r] += 1
    # sub appearances with 30+ minutes also show a role
    for a in apps:
        if a["season"] == 2026 and not a["start"] and a["mins"] >= 30:
            r = role_of(a["pos"])
            if r:
                stat[(a["team"], a["pid"])]["roles"][r] += 0  # known, not a start
                stat[(a["team"], a["pid"])]["roles"].setdefault(r, 0)
    dates_by_team = defaultdict(set)
    for n in named:
        dates_by_team[n["team"]].add(match_date.get(n["match"], ""))
    results = {}
    for tid, entry in sq_raw.items():
        # name -> lineup pid for this club
        by_fold = {fold(nm): pid for (t, pid), nm in names.items() if t == tid}
        pool = []
        for name, shirt, line, injury, positions, value, age in entry["players"]:
            pid = by_fold.get(fold(name))
            st = stat.get((tid, pid)) if pid else None
            roles = set()
            if positions:
                roles |= {role_of(int(x)) for x in str(positions).split(",") if x.strip().isdigit()}
            if st:
                roles |= set(st["roles"])
            roles.discard(None)
            if not roles:
                roles = {{"gk": "gk", "def": "cb", "mid": "cm", "fwd": "st"}[line]}
            if st:
                after = sum(1 for d in dates_by_team[tid] if d >= (st["first"] or ""))
                not_named = max(0, after - st["named"])
                trust = (st["starts"] + 0.5) / (st["named"] + 2 + not_named_weight * not_named)
            else:
                trust = 0.5 / (2 + not_named_weight * len(dates_by_team[tid]))
            pool.append({"name": name, "pid": pid, "roles": roles, "trust": trust, "starts": st["starts"] if st else 0,
                         "injured": injury is not None, "line": line, "value": value})
        # usual XI: most starts, one keeper, slot = most-started role
        ranked = sorted(pool, key=lambda p: -p["starts"])
        keeper = next(p for p in ranked if "gk" in p["roles"])
        xi = [keeper] + [p for p in ranked if p is not keeper and "gk" not in p["roles"]][:10]
        for p in xi:
            st = stat.get((tid, p["pid"]))
            p["slot"] = max(st["roles"], key=st["roles"].get) if st and st["roles"] else next(iter(p["roles"]))
        bench = [p for p in pool if p not in xi and not p["injured"]]
        slots = [p["slot"] for p in xi]
        val = [[b["trust"] * fit_factor(b["roles"], s) for b in bench] for s in slots]
        pick = hungarian(val)
        second = [bench[j] for j in pick]
        rest = [b for b in bench if b not in second]
        val3 = [[b["trust"] * fit_factor(b["roles"], s) for b in rest] for s in slots]
        third = [rest[j] for j in hungarian(val3)] if len(rest) >= 11 else [None] * 11
        rows = []
        for p, s, b, c in zip(xi, slots, second, third):
            drop = elo_per_trust * max(0.0, p["trust"] - b["trust"] * fit_factor(b["roles"], s))
            rows.append((s, p, b, c, drop))
        results[tid] = rows
    return results


def report_depth(results):
    from elitetracker.public_ids import team_public_id as club_slug
    print("\n6. Depth chart 2026 (current squad, injured out): Elo drop per slot, starter -> backup")
    summary = []
    for tid, rows in results.items():
        drops = [r[4] for r in rows]
        by_line = defaultdict(list)
        for s, p, b, c, d in rows:
            by_line[ROLE_LINE[s]].append(d)
        summary.append((float(np.mean(drops)), tid, {k: float(np.mean(v)) for k, v in by_line.items()},
                        sum(d < 8 for d in drops), rows))
    summary.sort()
    print(f"   {'club':16s} {'team':>5s} {'gk':>5s} {'def':>5s} {'mid':>5s} {'fwd':>5s} {'<8':>3s}")
    for mean, tid, lines, covered, rows in summary:
        print(f"   {club_slug(tid) if callable(club_slug) else tid:16s} {mean:5.1f} " + " ".join(f"{lines.get(k, float('nan')):5.1f}" for k in ("gk", "def", "mid", "fwd")) + f" {covered:3d}")
    for mean, tid, lines, covered, rows in summary:
        if club_slug(tid) in ("molde", "viking", "bodo-glimt", "kfum-oslo", "kristiansund"):
            print(f"   -- {club_slug(tid)}")
            for s, p, b, c, d in rows:
                print(f"      {s:3s} {p['name'][:20]:20s} {p['trust']:.2f} -> {b['name'][:20]:20s} {b['trust']:.2f}"
                      f" ({'/'.join(sorted(b['roles']))}) {d:5.1f}   3rd {c['name'][:18] if c else '-'}")


def squad_players_2026(apps, not_named_weight=0.25):
    """Every current-squad player per club with 2026 inputs: trust, minutes, rating, value, age, roles."""
    sq_raw = json.loads((ROOT / "squads.json").read_text(encoding="utf-8"))["teams"]
    match_date = {a["match"]: a["date"] for a in apps}
    named = sorted((n for n in NAMED if n["season"] == 2026), key=lambda n: match_date.get(n["match"], ""))
    dates = defaultdict(set)
    for n in named:
        dates[n["team"]].add(match_date.get(n["match"], ""))
    st = defaultdict(lambda: {"starts": 0, "named": 0, "roles": defaultdict(int), "first": None, "m": 0.0, "s": 0.0})
    names = {}
    for n in named:
        v = st[(n["team"], n["pid"])]
        v["named"] += 1
        v["starts"] += n["start"]
        v["first"] = v["first"] or match_date.get(n["match"], "")
        r = role_of(n["pos"])
        if r and n["start"]:
            v["roles"][r] += 1
    for a in apps:
        if a["season"] != 2026:
            continue
        names[(a["team"], a["pid"])] = a["name"]
        v = st[(a["team"], a["pid"])]
        if a["rating"] is not None:
            v["m"] += a["mins"]
            v["s"] += a["rating"] * a["mins"]
        r = role_of(a["pos"])
        if r and not a["start"] and a["mins"] >= 30:
            v["roles"].setdefault(r, 0)
    clubs = {}
    for tid, entry in sq_raw.items():
        by_fold = {fold(nm): pid for (t, pid), nm in names.items() if t == tid}
        pool = []
        for name, shirt, line, injury, positions, value, age in entry["players"]:
            pid = by_fold.get(fold(name))
            v = st.get((tid, pid)) if pid else None
            roles = {role_of(int(x)) for x in str(positions or "").split(",") if x.strip().isdigit()}
            if v:
                roles |= set(v["roles"])
            roles.discard(None)
            roles = roles or {{"gk": "gk", "def": "cb", "mid": "cm", "fwd": "st"}[line]}
            if v:
                after = sum(1 for d in dates[tid] if d >= (v["first"] or ""))
                trust = (v["starts"] + 0.5) / (v["named"] + 2 + not_named_weight * max(0, after - v["named"]))
            else:
                trust = 0.5 / (2 + not_named_weight * len(dates[tid]))
            main_role = max(v["roles"], key=v["roles"].get) if v and v["roles"] else sorted(roles)[0]
            pool.append({"name": name, "pid": pid, "roles": roles, "role": main_role, "trust": trust, "positions_raw": positions,
                         "starts": v["starts"] if v else 0, "mins": v["m"] if v else 0.0,
                         "rating": v["s"] / v["m"] if v and v["m"] else None, "rsum": v["s"] if v else 0.0,
                         "injured": injury is not None, "line": ROLE_LINE[main_role], "value": value, "age": age})
        clubs[tid] = pool
    return clubs


def quality_variants(clubs, k=696.0):
    """Several quality estimates per player, each as a z-score across the league's squad players."""
    allp = [p for pool in clubs.values() for p in pool]
    regs = [p for p in allp if p["mins"] >= 900]
    line_mean = {ln: float(np.mean([p["rating"] for p in regs if p["line"] == ln])) for ln in ("gk", "def", "mid", "fwd")}
    lg = float(np.mean([p["rating"] for p in regs]))
    club_off = {}
    for tid, pool in clubs.items():
        ps = [p for p in pool if p["mins"] > 0]
        club_off[tid] = (sum(p["rsum"] for p in ps) / sum(p["mins"] for p in ps)) - lg
    # value/age prior: regress regular ratings on club offset, line mean, log value, age
    X, y, w = [], [], []
    for tid, pool in clubs.items():
        for p in pool:
            if p["mins"] >= 450 and p["value"] and p["age"]:
                X.append([1.0, line_mean[p["line"]] - lg, club_off[tid], math.log10(p["value"]), p["age"], p["age"] ** 2 / 100])
                y.append(p["rating"])
                w.append(p["mins"] / (p["mins"] + k))
    beta, se, _ = ols(X, y, w)
    print(f"   rating prior fit: line {beta[1]:+.2f}, club {beta[2]:+.2f}, log10 value {beta[3]:+.3f} (t {beta[3] / se[3]:.1f}),"
          f" age {beta[4]:+.3f} age2 {beta[5]:+.3f}; n {len(y)}")
    vals = [math.log10(p["value"]) for p in allp if p["value"]]
    ages = [p["age"] for p in allp if p["value"] and p["age"]]
    vb, _, _ = ols([[1.0, a, a * a / 100] for a in ages], [math.log10(p["value"]) for p in allp if p["value"] and p["age"]])
    med_val = float(np.median(vals))
    for tid, pool in clubs.items():
        for p in pool:
            line_mu = line_mean[p["line"]]
            # 1 trust
            p["q_trust"] = p["trust"]
            # 2 rating EB, prior = line mean (league)
            p["q_rate_pos"] = (p["rsum"] + k * line_mu) / (p["mins"] + k)
            # 3 rating EB, prior = line mean + club offset
            p["q_rate_club"] = (p["rsum"] + k * (line_mu + club_off[tid])) / (p["mins"] + k)
            # 4 rating EB, prior from club, line, value, age
            lv = math.log10(p["value"]) if p["value"] else med_val
            age = p["age"] or 26
            mu = float(np.dot(beta, [1.0, line_mu - lg, club_off[tid], lv, age, age * age / 100]))
            p["q_rate_val"] = (p["rsum"] + k * mu) / (p["mins"] + k)
            # 5 age-adjusted log market value
            p["q_value"] = lv - float(np.dot(vb, [1.0, age, age * age / 100]))
    keys = ["q_trust", "q_rate_pos", "q_rate_club", "q_rate_val", "q_value"]
    for key in keys:
        xs = np.array([p[key] for p in allp])
        mu, sd = xs.mean(), xs.std()
        for p in allp:
            p[key] = (p[key] - mu) / sd
    return keys


def depth_table(clubs, key, related_pen=0.5, other_pen=1.5):
    """Usual XI by starts (one keeper); second XI by optimal assignment of the fit rest; drop per slot in z."""
    out = {}
    for tid, pool in clubs.items():
        ranked = sorted(pool, key=lambda p: -p["starts"])
        keeper = next(p for p in ranked if p["role"] == "gk")
        xi = [keeper] + [p for p in ranked if p is not keeper and p["role"] != "gk"][:10]
        bench = [p for p in pool if p not in xi and not p["injured"]]

        def score(p, slot):
            f = fit_factor(p["roles"], slot)
            if f == 0.0:
                return -9.0
            return p[key] - (0 if f == 1.0 else related_pen if f == 0.85 else other_pen)

        slots = [p["role"] for p in xi]
        pick = hungarian([[score(b, s) + 20 for b in bench] for s in slots])
        rows = []
        for p, s, j in zip(xi, slots, pick):
            b = bench[j]
            rows.append((s, p, b, max(0.0, p[key] - score(b, s))))
        out[tid] = rows
    return out


def compare_depth(apps, target_elo=12.0):
    from elitetracker.public_ids import team_public_id as slug
    clubs = squad_players_2026(apps)
    print("\n7. Depth by quality signal, 2026 current squads (Elo per absence, scaled so the league average is"
          f" {target_elo:.0f}; rank 1 = smallest drop)")
    keys = quality_variants(clubs)
    tables = {key: depth_table(clubs, key) for key in keys}
    res = {}
    for key, tab in tables.items():
        means = {tid: float(np.mean([r[3] for r in rows])) for tid, rows in tab.items()}
        scale = target_elo / float(np.mean(list(means.values())))
        res[key] = {tid: v * scale for tid, v in means.items()}
    order = sorted(res["q_rate_val"], key=res["q_rate_val"].get)
    print(f"   {'club':14s}" + "".join(f"{k[2:]:>13s}" for k in keys))
    for tid in order:
        cells = []
        for key in keys:
            rank = sorted(res[key], key=res[key].get).index(tid) + 1
            cells.append(f"{res[key][tid]:7.1f} ({rank:2d})")
        print(f"   {slug(tid):14s}" + "".join(f"{c:>13s}" for c in cells))
    return clubs, tables, res


def depth_detail(clubs, key="q_rate_val", target_elo=12.0, covered_elo=5.0, related_pen=0.5, other_pen=1.5,
                 show=("brann", "bodo-glimt", "fredrikstad", "molde", "viking", "kfum")):
    """Single-absence drop per slot (best fit replacement, a backup may cover several slots), the number of
    slots distinct backups can cover at once within covered_elo, and the expected drop with k random absences."""
    import itertools
    import random
    from elitetracker.public_ids import team_public_id as slug

    def score(p, slot):
        f = fit_factor(p["roles"], slot)
        if f == 0.0:
            return -9.0
        return p[key] - (0 if f == 1.0 else related_pen if f == 0.85 else other_pen)

    raw = {}
    for tid, pool in clubs.items():
        ranked = sorted(pool, key=lambda p: -p["starts"])
        keeper = next(p for p in ranked if p["role"] == "gk")
        xi = [keeper] + [p for p in ranked if p is not keeper and p["role"] != "gk"][:10]
        bench = [p for p in pool if p not in xi and not p["injured"]]
        single = []
        for p in xi:
            b = max(bench, key=lambda b: score(b, p["role"]))
            single.append((p, b, max(0.0, p[key] - score(b, p["role"]))))
        raw[tid] = (xi, bench, single)
    mean_z = float(np.mean([d for xi, bench, single in raw.values() for _, _, d in single]))
    scale = target_elo / mean_z
    print(f"\n8. Depth detail ({key}): 1 z = {scale:.1f} Elo; covered = a distinct backup within {covered_elo:.0f} Elo")
    rng = random.Random(7)
    table = []
    for tid, (xi, bench, single) in raw.items():
        thr = covered_elo / scale
        # max matching: slot -> distinct backup with drop <= thr
        ok = [[1.0 if p[key] - score(b, p["role"]) <= thr else 0.0 for b in bench] for p in xi]
        pick = hungarian(ok)
        covered = sum(ok[i][j] for i, j in enumerate(pick))
        curve = []
        for k in range(1, 6):
            subsets = list(itertools.combinations(range(11), k))
            if len(subsets) > 120:
                subsets = rng.sample(subsets, 120)
            tot = 0.0
            for sub in subsets:
                val = [[min(xi[i][key], score(b, xi[i]["role"])) + 20 for b in bench] for i in sub]
                pk = hungarian(val)
                tot += sum(xi[i][key] - (val[r][pk[r]] - 20) for r, i in enumerate(sub))
            curve.append(tot / len(subsets) * scale)
        lines = defaultdict(list)
        for p, b, d in single:
            lines[p["line"]].append(d * scale)
        table.append((float(np.mean([d for *_, d in single])) * scale, tid, covered, curve,
                      {ln: float(np.mean(v)) for ln, v in lines.items()}))
    table.sort()
    print(f"   {'club':14s} {'per abs':>7s} {'gk':>5s} {'def':>5s} {'mid':>5s} {'fwd':>5s} {'cov':>4s}   k=1..5 random absences")
    for mean, tid, covered, curve, lines in table:
        print(f"   {slug(tid):14s} {mean:7.1f} " + " ".join(f"{lines.get(ln, float('nan')):5.1f}" for ln in ("gk", "def", "mid", "fwd"))
              + f" {covered:4.0f}   " + " ".join(f"{c:5.1f}" for c in curve))
    for tid, (xi, bench, single) in raw.items():
        if slug(tid) in show:
            print(f"   -- {slug(tid)}")
            for p, b, d in single:
                print(f"      {p['role']:3s} {p['name'][:22]:22s} {p['mins']:5.0f}m {p[key]:+.2f} -> {b['name'][:22]:22s}"
                      f" {b['mins']:5.0f}m {b[key]:+.2f} ({'/'.join(sorted(b['roles']))}) {d * scale:5.1f}")
    return table, scale


def role_adjusted(clubs, apps, k=696.0):
    """Rating measured against its role's league mean (a centre-back's 6.9 is not a striker's 6.9), shrunk
    with k minutes toward a prior from club context, value and age. Adds p['adj'] and p['q_adj']."""
    from collections import Counter
    role_sum, role_m = defaultdict(float), defaultdict(float)
    for a in apps:
        if a["season"] == 2026 and a["rating"] is not None:
            r = role_of(a["pos"])
            if r:
                role_sum[r] += a["rating"] * a["mins"]
                role_m[r] += a["mins"]
    role_mean = {r: role_sum[r] / role_m[r] for r in role_sum}
    print("   role means: " + ", ".join(f"{r} {v:.2f}" for r, v in sorted(role_mean.items(), key=lambda x: x[1])))
    acc = defaultdict(lambda: [0.0, 0.0])
    for a in apps:
        if a["season"] == 2026 and a["rating"] is not None and role_of(a["pos"]):
            v = acc[(a["team"], a["pid"])]
            v[0] += (a["rating"] - role_mean[role_of(a["pos"])]) * a["mins"]
            v[1] += a["mins"]
    club_off = {}
    for tid, pool in clubs.items():
        tot = [acc[(tid, p["pid"])] for p in pool if p["pid"]]
        club_off[tid] = sum(x[0] for x in tot) / max(1.0, sum(x[1] for x in tot))
    X, y, w = [], [], []
    for tid, pool in clubs.items():
        for p in pool:
            s_, m_ = acc.get((tid, p["pid"]), (0.0, 0.0))
            p["adj_sum"], p["adj_m"] = s_, m_
            if m_ >= 450 and p["value"] and p["age"]:
                X.append([1.0, club_off[tid], math.log10(p["value"]), p["age"], p["age"] ** 2 / 100])
                y.append(s_ / m_)
                w.append(m_ / (m_ + k))
    beta, se, _ = ols(X, y, w)
    print(f"   prior fit: club {beta[1]:+.2f} (t {beta[1] / se[1]:.1f}), log10 value {beta[2]:+.3f} (t {beta[2] / se[2]:.1f}),"
          f" age {beta[3]:+.3f}, age2 {beta[4]:+.3f}")
    vals = sorted(math.log10(p["value"]) for pool in clubs.values() for p in pool if p["value"])
    low_val = vals[len(vals) // 5]
    for tid, pool in clubs.items():
        for p in pool:
            lv = math.log10(p["value"]) if p["value"] else low_val
            age = p["age"] or 22
            prior = float(np.dot(beta, [1.0, club_off[tid], lv, age, age * age / 100]))
            p["prior"] = prior
            p["q_adj"] = (p["adj_sum"] + k * prior) / (p["adj_m"] + k)
    # within-club: which absolute signals agree with the coach's choice?
    def within(key):
        xs, ys = [], []
        for tid, pool in clubs.items():
            ps = [p for p in pool if p["line"] != "gk"]
            if len(ps) < 5:
                continue
            mx = np.mean([p[key] for p in ps])
            mt = np.mean([p["trust"] for p in ps])
            for p in ps:
                xs.append(p[key] - mx)
                ys.append(p["trust"] - mt)
        return float(np.corrcoef(xs, ys)[0, 1])
    for p in (p for pool in clubs.values() for p in pool):
        p["lv"] = math.log10(p["value"]) if p["value"] else low_val
        p["rate_only"] = p["adj_sum"] / p["adj_m"] if p["adj_m"] >= 450 else np.nan
    print(f"   within-club r with the coach's trust (outfield): log value {within('lv'):+.2f},"
          f" age-adj value {within('q_value'):+.2f}, role-adj rating EB {within('q_adj'):+.2f}")
    xs = [(p["rate_only"], p["trust"]) for pool in clubs.values() for p in pool if not np.isnan(p["rate_only"]) and p["line"] != "gk"]
    print(f"   (450+ min players only) role-adj rating vs trust r {np.corrcoef(*zip(*xs))[0, 1]:+.2f}")
    # blend: age-adjusted value and role-adjusted rating, each standardised within role group
    allp = [p for pool in clubs.values() for p in pool]
    for key in ("q_adj", "lv"):
        for role in {p["role"] for p in allp}:
            grp = [p for p in allp if p["role"] == role]
            xs = np.array([p[key] for p in grp])
            mu, sd = xs.mean(), xs.std() or 1.0
            for p in grp:
                p[key + "_rz"] = (p[key] - mu) / sd
    ages = [(p["age"], p["lv_rz"]) for p in allp if p["value"] and p["age"]]
    vb, _, _ = ols([[1.0, a_, a_ * a_ / 100] for a_, _ in ages], [v for _, v in ages])
    for p in allp:
        age = p["age"] or 22
        p["val_rz"] = p["lv_rz"] - float(np.dot(vb, [1.0, age, age * age / 100]))
    sd = np.std([p["val_rz"] for p in allp])
    for p in allp:
        p["val_rz"] /= sd
        p["q_blend"] = 0.5 * (p["q_adj_rz"] + p["val_rz"])
        p["q_rateonly"] = p["q_adj_rz"]
        p["q_valonly"] = p["val_rz"]
    return role_mean


def club_depth_validation(matches, apps, rel, rows):
    """Does a club-season depth measure predict how much that club loses per missing regular?
    npxG diff ~ Elo diff + missing x (a + b * z(depth)). Depth from the club-season's own lineups."""
    k = rel["prior_mins"]
    role_sum, role_m = defaultdict(float), defaultdict(float)
    for a in apps:
        r = role_of(a["pos"])
        if r and a["rating"] is not None:
            role_sum[(a["season"], r)] += a["rating"] * a["mins"]
            role_m[(a["season"], r)] += a["mins"]
    role_mean = {key: role_sum[key] / role_m[key] for key in role_sum}
    pl = defaultdict(lambda: {"starts": 0, "named": 0, "adj": 0.0, "m": 0.0, "roles": defaultdict(int), "mins": 0.0})
    for n in NAMED:
        v = pl[(n["team"], n["season"], n["pid"])]
        v["named"] += 1
        v["starts"] += n["start"]
        r = role_of(n["pos"])
        if r and n["start"]:
            v["roles"][r] += 1
    for a in apps:
        v = pl[(a["team"], a["season"], a["pid"])]
        v["mins"] += a["mins"]
        r = role_of(a["pos"])
        if r and a["rating"] is not None:
            v["adj"] += (a["rating"] - role_mean[(a["season"], r)]) * a["mins"]
            v["m"] += a["mins"]
    clubs = defaultdict(list)
    for (team, season, pid), v in pl.items():
        clubs[(team, season)].append(v)
    depth = {}
    for key, ps in clubs.items():
        tot_adj = sum(v["adj"] for v in ps) / max(1.0, sum(v["m"] for v in ps))
        for v in ps:
            v["trust"] = (v["starts"] + 0.5) / (v["named"] + 2)
            v["q_rate"] = (v["adj"] + k * tot_adj) / (v["m"] + k)
            v["role"] = max(v["roles"], key=v["roles"].get) if v["roles"] else None
            v["role_set"] = {r for r, c in v["roles"].items() if c >= 2} | ({v["role"]} if v["role"] else set())
        ranked = sorted((v for v in ps if v["role"]), key=lambda v: -v["starts"])
        gk = next(v for v in ranked if v["role"] == "gk")
        xi = [gk] + [v for v in ranked if v is not gk and v["role"] != "gk"][:10]
        bench = [v for v in ps if v not in xi]
        out = {}
        for q in ("trust", "q_rate"):
            drops = []
            for v in xi:
                same = [b for b in bench if v["role"] in b["role_set"]]
                rel_ = [b for b in bench if any(frozenset((r, v["role"])) in RELATED for r in b["role_set"])]
                best = max([b[q] for b in same] + [b[q] - (0.15 if q == "trust" else 0.25) for b in rel_]
                           + [v[q] - (0.6 if q == "trust" else 1.0)])
                drops.append(max(0.0, v[q] - best))
            out[q] = float(np.mean(drops))
        # how many non-regulars have real minutes (450+)
        out["proven"] = float(sum(1 for b in bench if b["mins"] >= 450))
        depth[key] = out
    print("\n9. Does club depth predict the loss per missing regular? (2025-2026, Elo control; b per SD of depth)")
    for q in ("trust", "q_rate", "proven"):
        vals = np.array([d[q] for d in depth.values()])
        mu, sd = vals.mean(), vals.std()
        for target in ("npxg", "goals"):
            X, y = [], []
            for m, fh, fa, e in rows:
                zh = (depth[(m["home"], m["season"])][q] - mu) / sd
                za = (depth[(m["away"], m["season"])][q] - mu) / sd
                X.append([1.0, (e[0] - e[1]) / 100, fh["missing"] - fa["missing"], fh["missing"] * zh - fa["missing"] * za])
                y.append(m[target][0] - m[target][1])
            beta, se, _ = ols(X, y)
            sign = "thin clubs lose more" if q != "proven" else "clubs with more proven backups lose less"
            print(f"   {q:7s} {target:5s}: per missing {beta[2]:+.3f} (t {beta[2] / se[2]:+.2f}),"
                  f" x depth z {beta[3]:+.3f} (t {beta[3] / se[3]:+.2f})  [{sign} if the product is negative for drop]")
    # club-season slopes: is there any spread beyond noise?
    slopes = []
    for key in depth:
        X, y = [], []
        for m, fh, fa, e in rows:
            if (m["home"], m["season"]) == key:
                X.append([1.0, (e[0] - e[1]) / 100, fh["missing"]]); y.append(m["npxg"][0] - m["npxg"][1])
            elif (m["away"], m["season"]) == key:
                X.append([1.0, (e[1] - e[0]) / 100, fa["missing"]]); y.append(m["npxg"][1] - m["npxg"][0])
        if len(y) >= 12:
            b, se_, _ = ols(X, y)
            slopes.append((b[2], se_[2]))
    bs = np.array([b for b, _ in slopes]); ses = np.array([s_ for _, s_ in slopes])
    print(f"   club-season slopes on missing (npxG): n {len(bs)}, SD {bs.std():.3f}, mean sampling SE {np.sqrt(np.mean(ses ** 2)):.3f}"
          f"  -> true spread SD ~ {np.sqrt(max(0.0, bs.var() - np.mean(ses ** 2))):.3f}")
    return depth


STRICT_RELATED = {frozenset(p) for p in (("cb", "fb"), ("fb", "w"), ("cm", "w"), ("w", "st"))}


def depth_strict(clubs, apps, key="q_blend", target_elo=12.0, cap_elo=40.0, covered_elo=8.0, related_pen=0.5,
                 show=("brann", "bodo-glimt", "fredrikstad", "molde", "viking", "kfum", "rosenborg")):
    """Strict roles (fotmob positions + 2+ starts there), each backup covers one place (assignment that keeps
    the total drop smallest), drops capped; covered = a place whose backup costs under covered_elo."""
    from elitetracker.public_ids import team_public_id as slug
    starts_role = defaultdict(lambda: defaultdict(int))
    for n in NAMED:
        if n["season"] == 2026 and n["start"]:
            r = role_of(n["pos"])
            if r:
                starts_role[(n["team"], n["pid"])][r] += 1
    for tid, pool in clubs.items():
        for p in pool:
            fm = set()
            for x in str(p.get("positions_raw") or "").split(","):
                if x.strip().isdigit():
                    fm.add(role_of(int(x)))
            sr = starts_role.get((tid, p["pid"]), {})
            p["strict"] = ({r for r, c in sr.items() if c >= 2} | fm | {p["role"]}) - {None}

    def pen(p, slot):
        if slot in p["strict"]:
            return 0.0
        if slot == "gk" or "gk" in p["strict"]:
            return None
        if any(frozenset((r, slot)) in STRICT_RELATED for r in p["strict"]):
            return related_pen
        return None

    raw = {}
    for tid, pool in clubs.items():
        ranked = sorted(pool, key=lambda p: -p["starts"])
        keeper = next(p for p in ranked if p["role"] == "gk")
        xi = [keeper] + [p for p in ranked if p is not keeper and p["role"] != "gk"][:10]
        bench = [p for p in pool if p not in xi and not p["injured"]]
        big = 6.0  # no one who plays the role: a drop of six z (capped later)
        cost = []
        for p in xi:
            row = []
            for b in bench:
                pe = pen(b, p["role"])
                row.append(big if pe is None else max(0.0, p[key] - (b[key] - pe)))
            cost.append(row)
        pick = hungarian([[-c for c in row] for row in cost])
        raw[tid] = [(p, bench[j], cost[i][j]) for i, (p, j) in enumerate(zip(xi, pick))]
    # scale: mean drop -> target, after the cap (iterate a few times)
    scale = 20.0
    for _ in range(20):
        drops = [min(cap_elo, d * scale) for rows in raw.values() for *_, d in rows]
        scale *= target_elo / float(np.mean(drops))
    print(f"\n10. Strict depth ({key}): 1 z = {scale:.1f} Elo, cap {cap_elo:.0f}, covered = under {covered_elo:.0f} Elo")
    table = []
    for tid, rows in raw.items():
        d = [min(cap_elo, x * scale) for *_, x in rows]
        lines = defaultdict(list)
        for (p, b, _), x in zip(rows, d):
            lines[p["line"]].append(x)
        table.append((float(np.mean(d)), tid, sum(x < covered_elo for x in d), {k: (float(np.mean(v)), sum(x < covered_elo for x in v), len(v)) for k, v in lines.items()}))
    table.sort()
    print(f"   {'club':14s} {'per abs':>7s}  {'cov':>5s}   gk           def          mid          fwd")
    for mean, tid, cov, lines in table:
        cells = []
        for ln in ("gk", "def", "mid", "fwd"):
            if ln in lines:
                m_, c_, n_ = lines[ln]
                cells.append(f"{m_:5.1f} {c_}/{n_}  ")
            else:
                cells.append("   -        ")
        print(f"   {slug(tid):14s} {mean:7.1f}  {cov:2d}/11   " + " ".join(cells))
    for tid, rows in raw.items():
        if slug(tid) in show:
            print(f"   -- {slug(tid)}")
            for p, b, d in rows:
                print(f"      {p['role']:3s} {p['name'][:22]:22s} {p['mins']:5.0f}m {p[key]:+.2f} -> {b['name'][:22]:22s}"
                      f" {b['mins']:5.0f}m {b[key]:+.2f} ({'/'.join(sorted(b['strict']))}) {min(cap_elo, d * scale):5.1f}")
    return table


def lineup_changes(apps):
    """How many of a club's usual XI (its 11 most-started players) miss each match?"""
    starts = defaultdict(lambda: defaultdict(int))
    for a in apps:
        if a["start"]:
            starts[(a["team"], a["season"])][a["pid"]] += 1
    usual = {k: set(sorted(v, key=v.get, reverse=True)[:11]) for k, v in starts.items()}
    xi = defaultdict(set)
    for a in apps:
        if a["start"]:
            xi[(a["match"], a["team"], a["season"])].add(a["pid"])
    dist = defaultdict(int)
    for (mid, team, season), ids in xi.items():
        dist[len(usual[(team, season)] - ids)] += 1
    total = sum(dist.values())
    print("\n4. Usual starters missing per match (club-side, 2025-2026):")
    print("   " + "  ".join(f"{k}: {100 * v / total:.0f}%" for k, v in sorted(dist.items())))
    print(f"   mean {sum(k * v for k, v in dist.items()) / total:.2f}")


def value_vs_rating(apps):
    """Market value against the season rating of 2026 regulars."""
    sq = squads()
    by = defaultdict(list)
    for a in apps:
        if a["season"] == 2026 and a["rating"] is not None:
            by[(a["pid"], a["team"])].append(a)
    xs, ys, ages = [], [], []
    for (pid, team), rows in by.items():
        m = sum(r["mins"] for r in rows)
        if m < 900:
            continue
        meta = sq.get((team, fold(rows[0]["name"])))
        if not meta or not meta.get("value") or meta.get("age") is None:
            continue
        xs.append(math.log10(meta["value"]))
        ys.append(wmean([r["rating"] for r in rows], [r["mins"] for r in rows]))
        ages.append(meta["age"])
    xs, ys, ages = map(np.asarray, (xs, ys, ages))
    r = np.corrcoef(xs, ys)[0, 1]
    beta, se, _ = ols(np.c_[np.ones_like(xs), xs, ages, ages ** 2 / 100], ys)
    print(f"\n5. Market value vs rating, 2026 regulars (900+ min, n={len(xs)}): r = {r:.3f};"
          f" with age: value beta {beta[1]:.3f} (t {beta[1] / se[1]:.2f})")


def main():
    import os
    matches, apps = load()
    if os.environ.get("DEPTH_ONLY"):
        clubs, tables, res = compare_depth(apps)
        role_adjusted(clubs, apps)
        depth_strict(clubs, apps)
        return
    if os.environ.get("ELO_ONLY"):
        rel = reliability(apps)
        rows, _ = team_effect_elo(matches, apps, rel)
        club_depth_validation(matches, apps, rel, rows)
        return
    print(f"{len(matches)} matches, {len(apps)} appearances")
    rel = reliability(apps)
    print("\n1. Rating reliability (odd/even matches within player-season, 270+ min each half)")
    print(f"   n {rel['n']}, split-half r {rel['split_half_r']:.3f}, 90-min noise SD {rel['noise90_sd']:.3f},"
          f" true SD {rel['true_sd']:.3f}, prior weight {rel['prior_mins']:.0f} min")
    prior_test(apps, rel)
    team_effect(matches, apps, rel)
    team_effect_split(matches, apps, rel)
    team_effect_chrono(matches, apps, rel)
    team_effect_elo(matches, apps, rel)
    lineup_changes(apps)
    report_depth(depth_2026(apps))
    value_vs_rating(apps)


if __name__ == "__main__":
    main()
