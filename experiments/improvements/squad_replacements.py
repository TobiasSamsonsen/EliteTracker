"""Who replaces a missing regular, and what a club is worth without him (2026-12-12).

Follows `squad_coverage.py`. Three questions, each walk-forward on Eliteserien 2025-2026 (PitchAPI lineups):

1. How far back should "the usual eleven" look? Recency half-lives scored by how many of the next match's
   starters the usual XI named.
2. Who comes in when a regular is out? Each match's missing regulars (the usual XI before it) are paired
   with its newcomers by role; methods are scored on the actual newcomer: the coach's past choices for that
   regular, the coach's trust in the role, and the old card's best-quality backup.
3. Is the lineup a model signal? Pre-match Elo shifted by the club's lineup against its usual absence load
   (count of missing regulars, or their trust gap to who came in), scored on 1X2 log loss with the shipped
   walk-forward harness (`starting_xi._evaluate_shift`).

Run: .venv/Scripts/python -m experiments.improvements.squad_replacements
"""

from __future__ import annotations

import math
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

from elitetracker.model.squad_depth import role_of
from elitetracker.pipeline import load_slices

ROOT = Path("data")
RELATED = {frozenset(p) for p in (("cb", "fb"), ("cm", "w"), ("st", "w"))}
LINE = {"gk": "gk", "cb": "def", "fb": "def", "cm": "mid", "w": "mid", "st": "fwd"}


def load():
    import json

    lineups = json.loads((ROOT / "lineups.json").read_text(encoding="utf-8"))["matches"]
    xg = json.loads((ROOT / "xg.json").read_text(encoding="utf-8"))["matches"]
    sides = defaultdict(list)  # (club, season) -> chronological sides
    matches = {}
    for s in load_slices():
        if s.league != "eliteserien" or s.season not in (2025, 2026):
            continue
        for m in sorted(s.matches, key=lambda m: (m.date, m.match_id)):
            lu = lineups.get(m.match_id)
            if not m.played or not lu:
                continue
            x = xg.get(m.match_id)
            GOALS[m.match_id] = (m.home_goals, m.away_goals)
            matches[m.match_id] = {"season": s.season, "home": m.home_id, "away": m.away_id,
                                   "npxg": (x[4], x[5]) if x and len(x) > 5 and x[4] is not None else (x[0], x[1]) if x else None}
            for side, club in (("home", m.home_id), ("away", m.away_id)):
                d = lu.get(side) or {}
                st = [r for r in d.get("starters") or [] if r and r[0]]
                if len(st) != 11:
                    continue
                subs = [r for r in d.get("subs") or [] if r and r[0]]
                sides[(club, s.season)].append({
                    "match": m.match_id, "date": m.date,
                    "starters": {r[0]: r[2] for r in st},
                    "mins": {r[0]: float(r[5] or 0) for r in st + subs if len(r) > 5},
                    "bench": {r[0] for r in subs},
                    "names": {r[0]: r[1] for r in st + subs},
                })
    return sides, matches


def weights(n: int, half: float) -> list[float]:
    return [1.0 if not math.isfinite(half) else 0.5 ** ((n - 1 - i) / half) for i in range(n)]


def usual_xi(past: list[dict], half: float) -> dict[str, int]:
    """pid -> usual position: the line counts of the latest side, filled per line by weighted starts."""
    if not past:
        return {}
    w = weights(len(past), half)
    starts = defaultdict(float)
    pos_w = defaultdict(lambda: defaultdict(float))
    for wi, s in zip(w, past):
        for pid, pos in s["starters"].items():
            starts[pid] += wi
            pos_w[pid][pos] += wi
    main = {pid: max(p, key=p.get) for pid, p in pos_w.items()}
    line_of = {pid: LINE.get(role_of(pos) or "cm", "mid") for pid, pos in main.items()}
    need = defaultdict(int)
    for pos in past[-1]["starters"].values():
        need[LINE.get(role_of(pos) or "cm", "mid")] += 1
    out = {}
    for line, k in need.items():
        for pid in sorted((p for p in starts if line_of[p] == line), key=lambda p: -starts[p])[:k]:
            out[pid] = main[pid]
    return out


def role_cost(a: str | None, b: str | None) -> float:
    if a == b:
        return 0.0
    if a and b and frozenset((a, b)) in RELATED:
        return 1.0
    return 3.0


def hungarian(cost: list[list[float]]) -> list[int]:
    """Row -> column minimising the sum (rows <= columns)."""
    n, m = len(cost), len(cost[0]) if cost else 0
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [math.inf] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], math.inf, 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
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
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    out = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


def pairs_of(usual: dict[str, int], side: dict) -> list[tuple[str, str]]:
    """(missing regular, newcomer) pairs: by role, then by side of the pitch."""
    missing = [p for p in usual if p not in side["starters"]]
    new = [p for p in side["starters"] if p not in usual]
    if not missing or not new:
        return []
    cost = [[role_cost(role_of(usual[r]), role_of(side["starters"][c])) + 0.05 * abs(usual[r] % 10 - side["starters"][c] % 10)
             for c in new] for r in missing]
    pick = hungarian(cost) if len(missing) <= len(new) else None
    if pick is None:
        cols = hungarian([list(col) for col in zip(*cost)])
        return [(missing[cols[j]], new[j]) for j in range(len(new))]
    return [(missing[i], new[pick[i]]) for i in range(len(missing))]


# ---------------------------------------------------------------- 1. half-life of the usual XI
def test_half_life(sides):
    print("\n1. Usual XI: share of the starters h matches ahead it named (from match 6)")
    for half in (math.inf, 20, 12, 8, 6, 4, 3, 2, 1):
        parts = []
        for h in (1, 4, 8):
            hit = n = 0
            for seq in sides.values():
                for i in range(5, len(seq) - h + 1):
                    u = usual_xi(seq[:i], half)
                    hit += len(set(u) & set(seq[i + h - 1]["starters"]))
                    n += 11
            parts.append(f"h{h} {hit / n:.4f}")
        print(f"   half-life {half:>4}: " + "   ".join(parts))


# ---------------------------------------------------------------- 2. who comes in
def candidates(past: list[dict], usual: dict[str, int], half: float, hist_half: float | None = None):
    """Per pid: weighted minutes, weighted starts by role, and the coach's past replacements per regular."""
    w = weights(len(past), hist_half or half)
    trust = defaultdict(lambda: defaultdict(float))  # pid -> role -> weighted starts (+ sub mins / 90 * 0.5)
    seen = defaultdict(float)
    hist = defaultdict(lambda: defaultdict(float))  # regular -> newcomer -> weight
    for i, (wi, s) in enumerate(zip(w, past)):
        for pid, pos in s["starters"].items():
            trust[pid][role_of(pos) or "cm"] += wi
        for pid, mins in s["mins"].items():
            seen[pid] += wi * mins / 90
        if i >= 3:
            for r, c in pairs_of(usual_xi(past[:i], half), s):
                hist[r][c] += wi
    return trust, seen, hist


def dist_for(reg: str, role: str, usual: dict, trust, seen, hist, alpha: float, use_hist=True, use_trust=True):
    out = defaultdict(float)
    if use_hist:
        for c, wc in hist.get(reg, {}).items():
            if c not in usual:
                out[c] += wc
    if use_trust:
        pool = {}
        exact, near = {}, {}
        for pid, roles in trust.items():
            if pid in usual or pid == reg:
                continue
            fit = sum(v * (1.0 if r == role else REL_TRUST if frozenset((r, role)) in RELATED else 0.0) for r, v in roles.items())
            if fit > 0:
                pool[pid] = fit
            if roles.get(role, 0) > 0:
                exact[pid] = roles[role]
            elif any(frozenset((r, role)) in RELATED for r in roles):
                near[pid] = sum(v for r, v in roles.items() if frozenset((r, role)) in RELATED)
        if TIER is not None and (exact or near):
            share = (1 - TIER, TIER) if exact and near else (1.0, 0.0) if exact else (0.0, 1.0)
            for tier, mass in zip((exact, near), share):
                t = sum(tier.values())
                for pid, v in tier.items():
                    out[pid] += alpha * mass * v / t
        else:
            tot = sum(pool.values())
            for pid, v in pool.items():
                out[pid] += alpha * v / tot
    tot = sum(out.values())
    return {c: v / tot for c, v in out.items()} if tot else {}


def test_replacements(sides, half: float):
    print(f"\n2. Who came in for a missing regular (usual XI half-life {half}): pairs scored on the newcomer")
    methods = {
        "coach's past picks + trust (alpha 1)": dict(alpha=1.0),
        "coach's past picks + trust (alpha 0.3)": dict(alpha=0.3),
        "coach's past picks + trust (alpha 3)": dict(alpha=3.0),
        "trust in the role only": dict(alpha=1.0, use_hist=False),
        "past picks only": dict(alpha=0.0, use_trust=False),
    }
    import json
    pub = json.loads(Path(os.environ.get("SQUADS", "")).read_text(encoding="utf-8")) if os.environ.get("SQUADS") else None
    qual = {r[4]: (r[5], r[6].split()) for rows in (pub or {}).get("teams", {}).values() for r in rows if r[4]} if pub else {}
    q_hit = q_n = 0
    score = {k: [0, 0, 0.0, 0] for k in methods}  # top1 hits, n, log-lik, n covered
    for seq in sides.values():
        for i in range(6, len(seq)):
            past = seq[:i]
            usual = usual_xi(past, half)
            trust, seen, hist = candidates(past, usual, half, HIST_HALF)
            for reg, new in pairs_of(usual, seq[i]):
                role = role_of(usual[reg]) or "cm"
                if qual and seq[i]["match"] in MATCHES and MATCHES[seq[i]["match"]]["season"] == 2026:
                    # the old card: the best-quality squad player who plays the role (named that day: on the bench or in)
                    pool = [(qual[p][0] - (0 if role in qual[p][1] else 0.5), p) for p in set(seq[i]["names"]) - set(usual)
                            if p in qual and (role in qual[p][1] or any(frozenset((role, r)) in RELATED for r in qual[p][1]))]
                    if pool:
                        q_n += 1
                        q_hit += max(pool)[1] == new
                for k, kw in methods.items():
                    d = dist_for(reg, role, usual, trust, seen, hist, **kw)
                    s = score[k]
                    s[1] += 1
                    if d:
                        best = max(d, key=d.get)
                        s[0] += best == new
                        s[2] += math.log(max(d.get(new, 0.0), 1e-3))
                        s[3] += new in d
                    else:
                        s[2] += math.log(1e-3)
    if q_n:
        print(f"   {'old card: best quality in the role, 2026':42s} top-1 {q_hit / q_n:.3f}   (only from that day's named squad, n {q_n})")
    for k, (hit, n, ll, cov) in score.items():
        print(f"   {k:42s} top-1 {hit / n:.3f}   in list {cov / n:.3f}   mean log-lik {ll / n:+.3f}   n {n}")


# ---------------------------------------------------------------- 3. model signal
def lineup_features(sides, half: float):
    """match -> side -> features: missing regulars against the club's usual load so far, and the trust the
    newcomers had lost against the regulars they replaced."""
    feats = defaultdict(dict)
    for (club, season), seq in sides.items():
        loads, gaps = [], []
        for i in range(len(seq)):
            s = seq[i]
            if i < 5:
                usual = usual_xi(seq[:i], half) if i else {}
            else:
                usual = usual_xi(seq[:i], half)
            if i < 5:
                continue
            trust, seen, hist = candidates(seq[:i], usual, half)
            tot_w = sum(weights(i, half))
            share = {pid: sum(r.values()) / tot_w for pid, r in trust.items()}
            pr = pairs_of(usual, s)
            k = len([p for p in usual if p not in s["starters"]])
            gap = sum(share.get(r, 0) - share.get(c, 0) for r, c in pr)
            # the club's own load so far (recency-weighted), from the matches before this one
            mk = float(np.average(loads, weights=weights(len(loads), half))) if loads else k
            mg = float(np.average(gaps, weights=weights(len(gaps), half))) if gaps else gap
            side = "home" if s["match"] and club == MATCHES[s["match"]]["home"] else "away"
            feats[s["match"]][side] = {"k": k, "k_rel": mk - k, "gap": gap, "gap_rel": mg - gap}
            loads.append(k)
            gaps.append(gap)
    return feats


def test_signal(sides, matches, half: float):
    from experiments.improvements.starting_xi import _evaluate_shift
    from elitetracker.model.backtest import paired, restrict, shipped_cards
    from elitetracker.pipeline import (NORMALIZED_DIR, market_values, playoff_played, red_table, seed_ratings,
                                       shot_table, stakes_table)

    feats = lineup_features(sides, half)
    both = {m: f for m, f in feats.items() if "home" in f and "away" in f}
    print(f"\n3. Lineup as a model signal (usual XI half-life {half}; {len(both)} matches with both sides 6+ played)")
    from experiments.improvements.squad_coverage import elo_pre, ols
    elo = elo_pre()
    rows = [(m, f) for m, f in both.items() if m in elo and matches[m]["npxg"]]
    for key in ("k_rel", "gap_rel"):
        X = [[1.0, (elo[m][0] - elo[m][1]) / 100, f["home"][key] - f["away"][key]] for m, f in rows]
        for target in ("npxg",):
            y = [matches[m]["npxg"][0] - matches[m]["npxg"][1] for m, _ in rows]
            beta, se, _ = ols(X, y)
            print(f"   npxG diff ~ Elo + {key:8s}: {beta[2]:+.4f} (t {beta[2] / se[2]:+.2f}); Elo/100 {beta[1]:+.3f}; n {len(rows)}"
                  f"  => {100 * beta[2] / beta[1]:+.1f} Elo per unit")

    from elitetracker.pipeline import load_slices as _ls
    rnd = {m.match_id: (m.round or 0) for s in _ls() for m in s.matches}
    for key in ("k_rel", "gap_rel"):
        for label, sel in (("2025", lambda m: matches[m]["season"] == 2025), ("2026", lambda m: matches[m]["season"] == 2026),
                           ("rounds 1-22", lambda m: rnd.get(m, 0) <= 22), ("rounds 23+", lambda m: rnd.get(m, 0) > 22)):
            sub = [(m, f) for m, f in rows if sel(m)]
            X = [[1.0, (elo[m][0] - elo[m][1]) / 100, f["home"][key] - f["away"][key]] for m, f in sub]
            parts = []
            for target in ("npxg", "goals"):
                y = [(matches[m]["npxg"] if target == "npxg" else GOALS[m])[0] - (matches[m]["npxg"] if target == "npxg" else GOALS[m])[1] for m, _ in sub]
                beta, se, _ = ols(X, y)
                parts.append(f"{target} {beta[2]:+.3f} (t {beta[2] / se[2]:+.2f})")
            print(f"   {key:8s} {label:12s} n {len(sub):3d}  " + "   ".join(parts))
    if os.environ.get("NO_LOGLOSS"):
        return
    slices = load_slices(NORMALIZED_DIR)
    seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
    shots, values, stakes = shot_table(NORMALIZED_DIR), market_values(NORMALIZED_DIR), stakes_table(NORMALIZED_DIR)
    playoffs, reds = playoff_played(NORMALIZED_DIR), red_table(NORMALIZED_DIR)
    _, shipped = shipped_cards(slices, seeds, score_from_season=2025, shots=shots, values=values, league="eliteserien",
                               stakes=stakes, playoffs=playoffs, goals={}, reds=reds)
    ids = {m for m in both if m in shipped.predictions}
    by_season = {yr: {m for m in ids if matches[m]["season"] == yr} for yr in (2025, 2026)}
    base = {yr: restrict(shipped, by_season[yr], f"base {yr}") for yr in by_season}
    base_all = restrict(shipped, ids, "base")
    print(f"   baseline log loss {base_all.log_loss:.5f} (n {len(ids)})")
    for key, grid in (("k_rel", (0, 6, 12, 18, 25)), ("gap_rel", (0, 10, 20, 40, 60))):
        sig = {m: f["home"][key] - f["away"][key] for m, f in both.items()}
        cards = {}
        for k in grid:
            cards[k] = {yr: _evaluate_shift(slices, seeds, shots, values, stakes, playoffs, reds, by_season[yr], sig, k)
                        for yr in by_season}
        for k in grid:
            parts = []
            for yr in by_season:
                _, d, t = paired(cards[k][yr], base[yr])
                parts.append(f"{yr}: {d:+.5f} (t {t:+.2f})")
            print(f"   {key:8s} k {k:4}: " + "   ".join(parts))
        k25 = min(grid, key=lambda k: cards[k][2025].log_loss)
        k26 = min(grid, key=lambda k: cards[k][2026].log_loss)
        _, d26, t26 = paired(cards[k25][2026], base[2026])
        _, d25, t25 = paired(cards[k26][2025], base[2025])
        print(f"   {key:8s} out of sample: fit 2025 (k {k25}) -> 2026 {d26:+.5f} (t {t26:+.2f}); "
              f"fit 2026 (k {k26}) -> 2025 {d25:+.5f} (t {t25:+.2f})")


MATCHES: dict = {}
GOALS: dict = {}
HIST_HALF = float(os.environ.get("HIST_HALF", "0")) or None
REL_TRUST = float(os.environ.get("REL_TRUST", "0.35"))
TIER = float(os.environ["TIER"]) if os.environ.get("TIER") else None


def main():
    global MATCHES
    sides, MATCHES = load()
    half = float(os.environ.get("HALF", "6"))
    if not os.environ.get("SIGNAL_ONLY"):
        test_half_life(sides)
        test_replacements(sides, half)
    if not os.environ.get("NO_SIGNAL"):
        test_signal(sides, MATCHES, half)


if __name__ == "__main__":
    main()
