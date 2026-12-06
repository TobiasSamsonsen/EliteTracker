"""Referee x club bias, re-tested in decisions (2026-12-06).

Logged before (PROJECT_STATUS.md): H5 referee x club card bias p 0.999 (within-season shuffle), split-half r
+0.05 (points) / +0.13 (rating change), walk-forward t +0.6 to +1.07. All results-based or raw cards.

Three measures, fixed before running (one side of one match each, Eliteserien 2020-2026):
  A  card residual    the club's cards minus its expected cards, the shipped expected-cards model
                      (explore-referees-data.js expectedCards: club rate, cards drawn by the opponent,
                      home/away, strength, derby, the referee's own rate), walk-forward by day.
  B  cards per foul   the club's cards minus its fouls x the referee's own cards per foul (walk-forward,
                      shrunk to the league) x the league's away tilt in cards per foul.
  C  foul share       the club's share of the match's fouls minus its own usual share (walk-forward,
                      shrunk to the league's home or away share).
Each is judged on whether a pairing's value persists, never on its size in-sample:
  1. year split: a pairing's mean in 2020-2023 against 2024-2026 (5+ matches in both), correlation;
  2. walk-forward: the pairing's shrunk past mean against the next residual, correlation and t;
  3. a null for both: the referees shuffled among the matches of the same ISO week (keeps who was
     working when; the within-season shuffle behind H5 did not), 500 times;
  4. noise share: the spread of pairing means split into true (tau^2) and sampling variance.
Run: python experiments/improvements/referee_club_bias_v2.py
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from rivalries import R  # noqa: E402  (the derby ratings the shipped model reads)

D = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
C = dict(b0=0.3839, away=0.1253, underdog=0.0624, club=0.8556, drawn=0.6554, referee=1.3278, derby=0.4294)
CLUB_DEC, CLUB_S, REF_DEC, REF_S = 0.5 ** (1 / 38), 15.0, 0.5 ** (1 / 60), 40.0
CPF_S, SHARE_S = 40.0, 15.0      # shrinkage, in matches, of a referee's cards per foul and a club's foul share
rows = sorted((m for m in D["matches"] if D["leagues"][m[3]] == "eliteserien"), key=lambda m: (m[1], str(m[0])))
rng = np.random.default_rng(20261206)


def side_rows(refs: list[str]) -> list[dict]:
    """One record per side, every measure walk-forward (matches of earlier days only)."""
    cv, cw, dv, dw, rv, rw = {}, {}, {}, {}, {}, {}
    rc, rf = defaultdict(float), defaultdict(float)          # referee cards and fouls (cards per foul)
    sv, sw = defaultdict(float), defaultdict(float)          # club foul share sums, by venue
    tot = n = 0
    lg_cards = [0.0, 0.0]; lg_fouls = [0.0, 0.0]; lg_share = [0.0, 0.0]; lg_m = 0
    out: list[dict] = []
    day_rows: list = []

    def flush():
        nonlocal tot, n, lg_m
        for m, ref in day_rows:
            h, a = str(m[5]), str(m[6])
            hc, ac = m[11] + m[13], m[12] + m[14]
            hf, af = m[15], m[16]
            for club, own, drawn in ((h, hc, ac), (a, ac, hc)):
                cv[club] = cv.get(club, 0) * CLUB_DEC + own; cw[club] = cw.get(club, 0) * CLUB_DEC + 1
                dv[club] = dv.get(club, 0) * CLUB_DEC + drawn; dw[club] = dw.get(club, 0) * CLUB_DEC + 1
            rv[ref] = rv.get(ref, 0) * REF_DEC + hc + ac; rw[ref] = rw.get(ref, 0) * REF_DEC + 1
            tot += hc + ac; n += 2
            if hf is not None and af is not None and hf + af > 0:
                rc[ref] += hc + ac; rf[ref] += hf + af
                lg_cards[0] += hc; lg_cards[1] += ac; lg_fouls[0] += hf; lg_fouls[1] += af
                share = hf / (hf + af)
                lg_share[0] += share; lg_share[1] += 1 - share; lg_m += 1
                sv[(h, 0)] += share; sw[(h, 0)] += 1
                sv[(a, 1)] += 1 - share; sw[(a, 1)] += 1
        day_rows.clear()

    last_day = None
    for m, ref in zip(rows, refs):
        if m[1] != last_day:
            flush(); last_day = m[1]
        day_rows.append((m, ref))
        if not n or not lg_m:
            continue
        lc = tot / n
        rate = lambda v, w, k, prior, s: (v.get(k, 0) + s * prior) / (w.get(k, 0) + s)
        reff = (rate(rv, rw, ref, 2 * lc, REF_S) / (2 * lc)) ** C["referee"]
        h, a = str(m[5]), str(m[6])
        gap = (m[9] or 0) - (m[10] or 0)
        derby = math.exp(C["derby"] * R.get(frozenset((h, a)), 0.0) * math.exp(-abs(gap)))
        cpf_lg = (lg_cards[0] + lg_cards[1]) / (lg_fouls[0] + lg_fouls[1])
        cpf_side = [lg_cards[0] / lg_fouls[0], lg_cards[1] / lg_fouls[1]]
        ref_cpf = (rc[ref] + CPF_S * cpf_lg * 22.0) / (rf[ref] + CPF_S * 22.0)   # 22 fouls a match
        for side, club, opp, aw, und in ((0, h, a, 0, -gap), (1, a, h, 1, gap)):
            own = (rate(cv, cw, club, lc, CLUB_S) / lc) ** C["club"]
            drawn_f = (rate(dv, dw, opp, lc, CLUB_S) / lc) ** C["drawn"]
            mu = math.exp(C["b0"]) * own * drawn_f * math.exp(C["away"] * aw + C["underdog"] * und) * reff * derby
            cards = (m[11] + m[13]) if side == 0 else (m[12] + m[14])
            rec = {"ref": ref, "club": club, "season": m[2], "date": m[1], "A": cards - mu, "A_var": mu}
            f_own, f_opp = (m[15], m[16]) if side == 0 else (m[16], m[15])
            if f_own is not None and f_opp is not None and f_own + f_opp > 0:
                e_b = f_own * ref_cpf * cpf_side[side] / cpf_lg
                rec["B"] = cards - e_b; rec["B_var"] = max(e_b, 0.1)
                lg_s = lg_share[side] / lg_m
                usual = (sv[(club, side)] + SHARE_S * lg_s) / (sw[(club, side)] + SHARE_S)
                share = f_own / (f_own + f_opp)
                rec["C"] = share - usual; rec["C_var"] = usual * (1 - usual) / (f_own + f_opp)
            out.append(rec)
    flush()
    return out


def pair_means(recs, key, seasons=None):
    by = defaultdict(list)
    for r in recs:
        if key in r and (seasons is None or r["season"] in seasons):
            by[(r["ref"], r["club"])].append(r[key])
    return {k: (np.mean(v), len(v)) for k, v in by.items()}


def year_split_r(recs, key):
    early = pair_means(recs, key, set(range(2020, 2024)))
    late = pair_means(recs, key, set(range(2024, 2027)))
    both = [k for k in early if k in late and early[k][1] >= 5 and late[k][1] >= 5]
    if len(both) < 10:
        return float("nan"), len(both)
    x = np.array([early[k][0] for k in both]); y = np.array([late[k][0] for k in both])
    return float(np.corrcoef(x, y)[0, 1]), len(both)


def walk_forward(recs, key, k_shrink):
    """The pairing's past mean, shrunk by n/(n+K), against the next residual; side-matches with 3+ past."""
    past = defaultdict(list); xs, ys = [], []
    for r in sorted((r for r in recs if key in r), key=lambda r: r["date"]):
        p = past[(r["ref"], r["club"])]
        if len(p) >= 3:
            xs.append(np.mean(p) * len(p) / (len(p) + k_shrink)); ys.append(r[key])
        p.append(r[key])
    x, y = np.array(xs), np.array(ys)
    rr = float(np.corrcoef(x, y)[0, 1]); t = rr * math.sqrt((len(x) - 2) / (1 - rr ** 2))
    return rr, t, len(x)


def noise_share(recs, key, min_n=5):
    """Method of moments on pairings with min_n+ matches: share of the spread of pairing means that sampling
    alone gives, and tau (the true spread) where any is left."""
    by = defaultdict(list)
    for r in recs:
        if key in r:
            by[(r["ref"], r["club"])].append(r[key])
    resid = np.concatenate([np.array(v) - np.mean(v) for v in by.values() if len(v) >= 2])
    dof = sum(len(v) - 1 for v in by.values() if len(v) >= 2)
    sigma2 = float((resid ** 2).sum() / dof)
    means = np.array([np.mean(v) for v in by.values() if len(v) >= min_n])
    ns = np.array([len(v) for v in by.values() if len(v) >= min_n])
    total = float(means.var(ddof=1)); sampling = float(np.mean(sigma2 / ns))
    tau2 = max(0.0, total - sampling)
    return {"pairs": len(means), "sigma2": sigma2, "total": total, "sampling": sampling, "tau2": tau2,
            "noise_pct": 100 * min(1.0, sampling / total), "K": sigma2 / tau2 if tau2 > 0 else float("inf")}


def week_shuffle(refs):
    """The referees permuted among the matches of each ISO week."""
    weeks = defaultdict(list)
    for i, m in enumerate(rows):
        y, w, _ = date.fromisoformat(m[1]).isocalendar()
        weeks[(y, w)].append(i)
    out = list(refs)
    for idx in weeks.values():
        perm = rng.permutation(idx)
        for i, j in zip(idx, perm):
            out[i] = refs[j]
    return out


if __name__ == "__main__":
    real_refs = [D["referees"][m[4]] for m in rows]
    recs = side_rows(real_refs)
    print(f"{len(rows)} matches, {len(recs)} side-matches scored (walk-forward)")
    stats = {}
    for key, name in (("A", "card residual"), ("B", "cards per foul"), ("C", "foul share")):
        ns = noise_share(recs, key)
        r_split, n_split = year_split_r(recs, key)
        k = ns["K"] if math.isfinite(ns["K"]) else 1e6
        r_wf, t_wf, n_wf = walk_forward(recs, key, min(k, 1e6))
        stats[key] = dict(name=name, noise=ns, split=(r_split, n_split), wf=(r_wf, t_wf, n_wf))
    # the null: referees shuffled within the week, every measure rebuilt
    NULL_RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    null = {k: {"split": [], "wf": [], "noise": []} for k in stats}
    for _ in range(NULL_RUNS):
        nrec = side_rows(week_shuffle(real_refs))
        for key in stats:
            null[key]["split"].append(year_split_r(nrec, key)[0])
            k = stats[key]["noise"]["K"]
            null[key]["wf"].append(walk_forward(nrec, key, min(k if math.isfinite(k) else 1e6, 1e6))[0])
            null[key]["noise"].append(noise_share(nrec, key)["total"])
    for key, s in stats.items():
        ns = s["noise"]; nl = null[key]
        p_split = float(np.mean(np.array(nl["split"]) >= s["split"][0]))
        p_wf = float(np.mean(np.array(nl["wf"]) >= s["wf"][0]))
        p_spread = float(np.mean(np.array(nl["noise"]) >= ns["total"]))
        print(f"\n{key} {s['name']}")
        print(f"  pairings 5+: {ns['pairs']}, spread of means {ns['total']:.4f}, sampling alone {ns['sampling']:.4f}"
              f" -> {ns['noise_pct']:.0f} % chance, tau {math.sqrt(ns['tau2']):.3f} (sigma {math.sqrt(ns['sigma2']):.3f})")
        print(f"  spread vs week-shuffle null: p {p_spread:.3f} (null mean {np.mean(nl['noise']):.4f})")
        print(f"  year split r {s['split'][0]:+.3f} on {s['split'][1]} pairings; null mean {np.nanmean(nl['split']):+.3f}, p {p_split:.3f}")
        print(f"  walk-forward r {s['wf'][0]:+.4f} t {s['wf'][1]:+.2f} on {s['wf'][2]} side-matches;"
              f" null mean {np.mean(nl['wf']):+.4f}, p {p_wf:.3f}")
