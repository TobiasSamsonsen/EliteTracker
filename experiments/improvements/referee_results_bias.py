"""Referee x club bias in results, re-tested (2026-12-06).

Logged before (PROJECT_STATUS.md): the walk-forward log-loss test (referee x club independent, in-sample t
-1.46 to -1.66, halves +0.84/-2.53, OOS t -0.16), H3 per-referee home bias in results p 0.88 (within-season
shuffle), and the 2026-12-06 decisions re-test (referee_club_bias_v2.py: no pairing measure persists).
Why again: the week-shuffle null now exists (referees permuted among the matches of the same ISO week,
which keeps who was working when; the older nulls did not), penalties per side are in the data (1,545
matches), and one structural hypothesis can be tested with one coefficient instead of 573 free pairings.

Three measures, fixed before running (one side of one match each, Eliteserien 2020-2026), all reported:
  R1  points minus expected points: the side's points minus 3 P(win) + P(draw) from the shipped model's
      pre-match odds (referees.json rows 9/10). The old question under the new null.
  R2  what the whistle decided: penalties taken for minus against, and the opponent's red cards minus the
      side's own, each valued in points (one fixed fit of R1 on the two counts over every side; a valuation,
      it reads no pairing), minus the same value expected walk-forward from the club's rates of drawing and
      conceding penalties and reds, its opponent's, venue, and the referee's own rates (decayed and shrunk
      as expectedCards: club half-life 38 / shrink 15, referee 60 / 40). Matches with penalties known only.
  R3  physical side meets strict referee: the club's fouls committed per match (walk-forward) as a z-score
      times the referee's cards per match (walk-forward) as a z-score; prediction fixed: R1 falls with it
      (a negative correlation). One coefficient over every side-match.
R1 and R2 are judged on persistence (year split, walk-forward, spread vs the week-shuffle null, noise share)
as in v2; R3 on its correlation against the same null. A signal needs p < 0.05/3 against the null and, for
R1/R2, to hold in both the year split and walk-forward; anything less is a trace, not backed.
Added the same day at the owner's request, after the three above had run (so not part of the fixed set):
  R4  rating change minus the model's expected rating change (referees.json rows 17/18), the referee tool's
      old measure; the mean per match, since the expected change is itself a mean (a median would credit
      favourites, who usually gain a little and sometimes lose a lot). Judged as R1.
Power: a synthetic pairing effect (+-delta points a match on 5 % of pairings with 8+ matches) added to R1,
to say how large an effect the data could have shown.
Run: python experiments/improvements/referee_results_bias.py [null_runs]
"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from referee_club_bias_v2 import D, noise_share, rows, walk_forward, week_shuffle, year_split_r  # noqa: E402

CLUB_DEC, CLUB_S, REF_DEC, REF_S = 0.5 ** (1 / 38), 15.0, 0.5 ** (1 / 60), 40.0
rng = np.random.default_rng(20261207)


def points(gf, ga):
    return 3 if gf > ga else 1 if gf == ga else 0


def side_rows(refs: list[str], weights=None) -> list[dict]:
    """One record per side, every expectation from matches of earlier days only."""
    dec = defaultdict(lambda: [0.0, 0.0])   # key -> [decayed sum, decayed count]

    def add(key, x, d):
        cur = dec[key]
        cur[0] = cur[0] * d + x
        cur[1] = cur[1] * d + 1

    def rate(key, prior, shrink):
        v, w = dec[key]
        return (v + shrink * prior) / (w + shrink)

    lg = defaultdict(float)                 # league sums: pens / reds by venue, fouls, cards, matches
    out: list[dict] = []
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j][1] == rows[i][1]:
            j += 1
        day = [(rows[k], refs[k]) for k in range(i, j)]
        n = lg["m"]
        for m, ref in day:
            h, a = str(m[5]), str(m[6])
            pens = (m[21], m[22]) if len(m) > 22 and m[21] is not None else None
            reds = (m[13] or 0, m[14] or 0)
            for side, club, opp in ((0, h, a), (1, a, h)):
                gf, ga = (m[7], m[8]) if side == 0 else (m[8], m[7])
                xp = m[9] if side == 0 else m[10]
                rec = {"ref": ref, "club": club, "season": m[2], "date": m[1], "R1": points(gf, ga) - xp,
                       "R4": (m[17] - m[18]) * (1 if side == 0 else -1)}
                if n >= 50:
                    # R3: the club's fouls committed and the referee's cards, walk-forward deviations
                    lf = lg["fouls"] / max(lg["fm"], 1)
                    lc = lg["cards"] / n
                    rec["club_fouls"] = rate(("fouls", club), lf / 2, CLUB_S) - lf / 2
                    rec["ref_cards"] = rate(("rcards", ref), lc, REF_S) / lc - 1
                    if pens is not None and weights is not None and lg["pm"] >= 50:
                        pm = lg["pm"]
                        lp = [lg["pens0"] / pm, lg["pens1"] / pm]
                        lr = [lg["reds0"] / n, lg["reds1"] / n]
                        lpa, lra = (lp[0] + lp[1]) / 2, (lr[0] + lr[1]) / 2
                        refp = rate(("rpens", ref), lp[0] + lp[1], REF_S) / (lp[0] + lp[1])
                        refr = rate(("rreds", ref), lr[0] + lr[1], REF_S) / (lr[0] + lr[1])

                        def exp_(kind, base, s_for, s_opp, ref_f, la):
                            return base * (rate((kind + "_drawn", s_for), la, CLUB_S) / la) \
                                * (rate((kind + "_given", s_opp), la, CLUB_S) / la) * ref_f
                        e_pf = exp_("pen", lp[side], club, opp, refp, lpa)
                        e_pa = exp_("pen", lp[1 - side], opp, club, refp, lpa)
                        e_rown = exp_("red", lr[side], club, opp, refr, lra)
                        e_ropp = exp_("red", lr[1 - side], opp, club, refr, lra)
                        pf, pa = pens[side], pens[1 - side]
                        rown, ropp = reds[side], reds[1 - side]
                        wp, wr = weights
                        rec["pen_diff"], rec["red_diff"] = pf - pa, ropp - rown
                        rec["R2"] = wp * ((pf - pa) - (e_pf - e_pa)) + wr * ((ropp - rown) - (e_ropp - e_rown))
                elif pens is not None:
                    rec["pen_diff"], rec["red_diff"] = pens[side] - pens[1 - side], reds[1 - side] - reds[side]
                if pens is not None and "pen_diff" not in rec:
                    rec["pen_diff"], rec["red_diff"] = pens[side] - pens[1 - side], reds[1 - side] - reds[side]
                out.append(rec)
        # the day's matches into the rates
        for m, ref in day:
            h, a = str(m[5]), str(m[6])
            cards = sum(m[11:15])
            lg["m"] += 1
            lg["cards"] += cards
            add(("rcards", ref), cards, REF_DEC)
            add(("rreds", ref), (m[13] or 0) + (m[14] or 0), REF_DEC)
            lg["reds0"] += m[13] or 0
            lg["reds1"] += m[14] or 0
            if m[15] is not None and m[16] is not None:
                lg["fouls"] += m[15] + m[16]
                lg["fm"] += 1
                add(("fouls", h), m[15], CLUB_DEC)
                add(("fouls", a), m[16], CLUB_DEC)
            for club, own, opp in ((h, m[13] or 0, m[14] or 0), (a, m[14] or 0, m[13] or 0)):
                add(("red_drawn", club), own, CLUB_DEC)      # reds the club receives (its own side)
                add(("red_given", club), opp, CLUB_DEC)      # reds its opponents receive against it
            if len(m) > 22 and m[21] is not None:
                lg["pm"] += 1
                lg["pens0"] += m[21]
                lg["pens1"] += m[22]
                add(("rpens", ref), m[21] + m[22], REF_DEC)
                for club, pf, pa in ((h, m[21], m[22]), (a, m[22], m[21])):
                    add(("pen_drawn", club), pf, CLUB_DEC)   # penalties the club wins
                    add(("pen_given", club), pa, CLUB_DEC)   # penalties it concedes
        i = j
    return out


def fix_weights(recs):
    """Points worth of a penalty and of a red card: R1 on the two counts, every side with penalties known."""
    x = np.array([[r["pen_diff"], r["red_diff"]] for r in recs if "pen_diff" in r], float)
    y = np.array([r["R1"] for r in recs if "pen_diff" in r], float)
    coef, *_ = np.linalg.lstsq(np.c_[np.ones(len(x)), x], y, rcond=None)
    return float(coef[1]), float(coef[2])


def r3_corr(recs):
    use = [r for r in recs if "club_fouls" in r]
    cf = np.array([r["club_fouls"] for r in use]); rc = np.array([r["ref_cards"] for r in use])
    x = ((cf - cf.mean()) / cf.std()) * ((rc - rc.mean()) / rc.std())
    y = np.array([r["R1"] for r in use])
    rr = float(np.corrcoef(x, y)[0, 1])
    return rr, rr * math.sqrt((len(x) - 2) / (1 - rr ** 2)), len(x)


def pairing_stats(recs, key, k_fixed=None):
    ns = noise_share(recs, key)
    k = k_fixed if k_fixed is not None else (ns["K"] if math.isfinite(ns["K"]) else 1e6)
    split = year_split_r(recs, key)
    wf = walk_forward(recs, key, min(k, 1e6))
    return ns, split, wf, k


def inject(recs, delta, share=0.05, min_n=8):
    """R1 plus a pairing effect: +-delta on `share` of the pairings with min_n+ matches."""
    count = defaultdict(int)
    for r in recs:
        count[(r["ref"], r["club"])] += 1
    eligible = [k for k, v in count.items() if v >= min_n]
    picked = rng.choice(len(eligible), max(1, round(share * len(eligible))), replace=False)
    effect = {eligible[i]: delta * rng.choice([-1, 1]) for i in picked}
    return [{**r, "R1": r["R1"] + effect.get((r["ref"], r["club"]), 0.0)} for r in recs], len(effect), len(eligible)


if __name__ == "__main__":
    NULL_RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    real = [D["referees"][m[4]] for m in rows]
    weights = fix_weights(side_rows(real))
    print(f"points worth: a penalty taken {weights[0]:+.3f}, an opponent's red card {weights[1]:+.3f}")
    recs = side_rows(real, weights)
    print(f"{len(rows)} matches, {len(recs)} sides; R2 on {sum('R2' in r for r in recs)}, R3 on {sum('club_fouls' in r for r in recs)}")

    stats = {key: pairing_stats(recs, key) for key in ("R1", "R2", "R4")}
    r3 = r3_corr(recs)
    null = {key: {"split": [], "wf": [], "spread": []} for key in stats}
    null_r3 = []
    for _ in range(NULL_RUNS):
        nrec = side_rows(week_shuffle(real), weights)
        for key in stats:
            ns, split, wf, _k = pairing_stats(nrec, key, k_fixed=stats[key][3])
            null[key]["split"].append(split[0]); null[key]["wf"].append(wf[0]); null[key]["spread"].append(ns["total"])
        null_r3.append(r3_corr(nrec)[0])

    for key, name in (("R1", "points minus expected points"), ("R2", "what the whistle decided"), ("R4", "rating change minus expected")):
        ns, split, wf, k = stats[key]
        nl = null[key]
        p_split = float(np.mean(np.array(nl["split"]) >= split[0]))
        p_wf = float(np.mean(np.array(nl["wf"]) >= wf[0]))
        p_spread = float(np.mean(np.array(nl["spread"]) >= ns["total"]))
        print(f"\n{key} {name}")
        print(f"  pairings 5+: {ns['pairs']}, spread {ns['total']:.4f}, sampling alone {ns['sampling']:.4f}"
              f" -> {ns['noise_pct']:.0f} % chance, tau {math.sqrt(ns['tau2']):.3f} (sigma {math.sqrt(ns['sigma2']):.3f})")
        print(f"  spread vs week-shuffle null: p {p_spread:.3f}")
        print(f"  year split r {split[0]:+.3f} on {split[1]} pairings; null mean {np.nanmean(nl['split']):+.3f}, p {p_split:.3f}")
        print(f"  walk-forward r {wf[0]:+.4f} t {wf[1]:+.2f} on {wf[2]} sides; null mean {np.mean(nl['wf']):+.4f}, p {p_wf:.3f}")
    p_r3 = float(np.mean(np.array(null_r3) <= r3[0]))     # the prediction is negative
    print(f"\nR3 physical side x strict referee: r {r3[0]:+.4f} t {r3[1]:+.2f} on {r3[2]} sides;"
          f" null mean {np.mean(null_r3):+.4f} sd {np.std(null_r3):.4f}, p (one-sided, negative) {p_r3:.3f}")

    # Power on R1: how often a planted effect clears both the year split and walk-forward at p < 0.05/3.
    cut_split = np.nanquantile(null["R1"]["split"], 1 - 0.05 / 3)
    cut_wf = np.quantile(null["R1"]["wf"], 1 - 0.05 / 3)
    k1 = stats["R1"][3]
    print(f"\npower (R1, 5 % of pairings with 8+ matches, 40 plants each; cut split r {cut_split:+.3f}, wf r {cut_wf:+.4f}):")
    for delta in (0.2, 0.3, 0.5, 0.75, 1.0):
        hits_wf = hits_both = 0
        for _ in range(40):
            planted, n_eff, n_elig = inject(recs, delta)
            s = year_split_r(planted, "R1")[0]
            w = walk_forward(planted, "R1", min(k1, 1e6))[0]
            hits_wf += w > cut_wf
            hits_both += (w > cut_wf) and (s > cut_split)
        print(f"  +-{delta:.2f} points a match on {n_eff} of {n_elig} pairings: walk-forward {hits_wf / 40:.0%}, both {hits_both / 40:.0%}")
