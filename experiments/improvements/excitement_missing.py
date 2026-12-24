"""Excitement scores for matches without the data: how should they be scored?

`model/excitement.py` scores every match with V3, but only Eliteserien 2022-2026
has every input (xG, cards, shots, PitchAPI momentum). Elsewhere the missing
parts get fixed neutral baselines (or nothing: `chances` is 0 without xG), so
those matches bunch in the middle and never reach the top.

The test: take the full-data matches, hide what a tier lacks, and score them
the way that tier would be scored. A good rule for missing data should
  - order the matches like the full score (Spearman rho), and
  - spread them like the full score (median, p90, p99, the share above the
    "great" and "elite" ratings).
Every rule is fitted on the other seasons and scored on the held-out one.

Rules compared:
  current     the shipped baselines
  impute      each missing part replaced by its expected value given what the
              tier still has (ridge regression on the scoreline cell, and the
              xG / shot / card parts the tier has), fitted on full-data matches
  impute+map  the same, then a monotone quantile map from the tier's scores to
              the full scores (fixes the spread the expected values shrink)

    PYTHONPATH=src python experiments/improvements/excitement_missing.py [--export] [--fresh: score the matches again]
"""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np

from elitetracker.model import excitement as X

CACHE = Path(__file__).parent / "out" / "excitement_inputs.pkl"
# The quantile map stops at the full scores' range instead of extending its end slopes.
CLAMP = "--extrapolate" not in sys.argv

# Weights of the data-dependent parts in V3's combine().
W = {"cards": 0.05, "moment": 0.08, "screamer": 0.02, "comeback": 0.10, "momentum": 0.08, "chances": 0.05,
     "tight": 0.10}
TIERS = {  # what each tier has
    "no_momentum": {"xg", "cards", "shots"},
    "xg_only": {"xg"},
    "score_only": set(),
    "cards_only": {"cards"},  # the cards FotMob gave for every match (raw/fotmob_match_cards.json)
    "goals_cards": {"cards", "goals"},  # + goal times (NIFS, raw/nifs_goals.json)
    "xg_goals_cards": {"xg", "cards", "goals"},  # OBOS 2023-26 with both
}


def capture() -> list[dict]:
    if CACHE.exists() and "--fresh" not in sys.argv:
        return pickle.loads(CACHE.read_bytes())
    rec: list[dict] = []
    orig = X.score_historical_match

    def spy(*a, **k):
        f = sys._getframe(1).f_locals
        m = f["match"]
        out = orig(*a, **k)
        goals = X.goal_timeline(f["m_shots"], None, m.home_goals, m.away_goals) if f["m_shots"] else None
        drama = X.goal_moment(None if goals is None else [[abs(g), int(g < 0)] for g in goals])
        rec.append(dict(goal_moment=drama, mid=m.match_id, season=f["season"], league=f["slug"], args=a, kw=k, out=out))
        return out

    X.score_historical_match = spy
    try:
        X.exciting_matches_payload(reports_dir=Path("public/data"))
    finally:
        X.score_historical_match = orig
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_bytes(pickle.dumps(rec))
    return rec


def parts(r: dict) -> dict:
    """The data-dependent parts of the neutral score as V3 computes them (None: not available)."""
    hg, ag = r["args"][0], r["args"][1]
    k = r["kw"]
    tot = hg + ag
    margin = abs(hg - ag)
    goals_tight = X.clamp01(1.0 - margin / 3.0)
    xg = k["xg_pair"]
    p: dict = {}
    if xg:
        tot_xg = X.clamp01((xg[0] + xg[1] - 2.0) / 3.0)
        mut_xg = X.clamp01((math.sqrt(max(0.0, xg[0] * xg[1])) - 0.90) / 1.25)
        p["chances"] = 0.5 * tot_xg + 0.5 * mut_xg
        xg_tight = X.clamp01(1.0 - abs(xg[0] - xg[1]) / 1.5)
    else:
        p["chances"] = None
        xg_tight = None
    p["xg_tight"] = xg_tight
    p["cards"] = X.card_drama(k["cards"]) if k["cards"] is not None else None
    if k["shot_swing"] is not None:
        p["moment"] = X.moment_score(k["shot_swing"])
        p["screamer"] = X.screamer_score(k["low_xg_goals"] or [])
        p["comeback"] = X.clamp01(k["comeback"]) if k["comeback"] is not None else (0.0 if min(hg, ag) == 0 else X.MISSING_COMEBACK_BASELINE)
    else:
        p["moment"] = p["screamer"] = p["comeback"] = None
    p["momentum"] = X.clamp01(k["momentum_drama"]) if k["momentum_drama"] is not None else None
    p["goals_tight"] = goals_tight
    p["zero"] = tot == 0
    p["goal_moment"] = r["goal_moment"] or 0.0  # the goal minutes alone, as `excitement.goal_moment` reads them
    p.update(count_parts(r["mid"]))
    return p


NIFS_SHOTS = json.loads(Path("data/raw/nifs_shots.json").read_text(encoding="utf-8"))["matches"]
_SHOTS = __import__("elitetracker.pipeline", fromlist=["load_slices"]).load_slices()
SCALED = X.nifs_shot_counts([sl.matches for sl in _SHOTS])  # per league season to 20 shots a match, as production reads them
SOT = "--sot" in sys.argv  # also hand the fill-ins shots on target (the test of whether they add anything)


def count_parts(mid: str) -> dict:
    """NIFS team shot counts as features (`excitement.shot_count_parts`)."""
    v = NIFS_SHOTS.get(mid)
    if v is None:
        return {}
    out = X.shot_count_parts(SCALED[mid])
    if SOT:
        h, a = v[0][1], v[1][1]
        out["sot_total"] = X.clamp01((h + a) / 12.0)
        out["sot_mutual"] = X.clamp01(math.sqrt(h * a) / 6.0)
    return out


def contribution(p: dict) -> float:
    """The data-dependent share of the neutral score, from complete parts."""
    tight = (p["goals_tight"] + p["xg_tight"]) / 2.0
    if p["zero"]:
        tight *= 0.45
    return (W["cards"] * p["cards"] + W["moment"] * p["moment"] + W["screamer"] * p["screamer"]
            + W["comeback"] * p["comeback"] + W["momentum"] * p["momentum"] + W["chances"] * p["chances"]
            + W["tight"] * tight)


def current_fill(p: dict, hg: int, ag: int, has: set) -> dict:
    """The shipped baselines for what the tier lacks."""
    q = dict(p)
    tot = hg + ag
    if "xg" not in has:
        q["chances"] = 0.0
        q["xg_tight"] = p["goals_tight"]
    if "cards" not in has:
        q["cards"] = X.MISSING_CARDS_BASELINE
    if "shots" not in has:
        q["moment"] = 0.05 if tot == 0 else X.MISSING_MOMENT_BASELINE
        q["screamer"] = 0.0 if tot == 0 else X.MISSING_SCREAMER_BASELINE
        if "goals" not in has:
            q["comeback"] = 0.0 if min(hg, ag) == 0 else X.MISSING_COMEBACK_BASELINE
    q["momentum"] = X.missing_momentum_baseline(hg, ag)
    return q


def cell(hg: int, ag: int) -> tuple[int, int]:
    return (min(min(hg, ag), 3), min(abs(hg - ag), 3))


CELLS = sorted({(a, b) for a in range(4) for b in range(4)})


def features(p: dict, hg: int, ag: int, has: set) -> np.ndarray:
    """What a tier still knows: the scoreline cell, and the parts it has."""
    f = [1.0, min(hg + ag, 7) / 7.0, min(min(hg, ag), 3) / 3.0, min(abs(hg - ag), 3) / 3.0, float(hg == ag)]
    f += [1.0 if cell(hg, ag) == c else 0.0 for c in CELLS]
    if "xg" in has:
        f += [p["chances"], p["xg_tight"]]
    if "cards" in has:
        f.append(p["cards"])
    if "shots" in has:
        f += [p["moment"], p["screamer"], p["comeback"]]
    elif "goals" in has:
        f += [p["comeback"], p["goal_moment"]]
    if "count" in has:
        f += [p[n] for n in COUNT_NAMES]
        if SOT:
            f += [p["sot_total"], p["sot_mutual"]]
    return np.array(f)


COUNT_NAMES = ("shot_total", "shot_mutual", "shot_tight")


MISSING = {
    "no_momentum": ["momentum"],
    "xg_only": ["cards", "moment", "screamer", "comeback", "momentum"],
    "score_only": ["chances", "xg_tight", "cards", "moment", "screamer", "comeback", "momentum"],
    "cards_only": ["chances", "xg_tight", "moment", "screamer", "comeback", "momentum"],
    "goals_cards": ["chances", "xg_tight", "moment", "screamer", "momentum"],
    "xg_goals_cards": ["moment", "screamer", "momentum"],
}
TIERS["xg_shots"] = {"xg", "shots"}  # 63 Eliteserien 2020-21 matches without cards
MISSING["xg_shots"] = ["cards", "momentum"]
# The same tiers with NIFS's team shot counts (every match 2015-2026 but 6).
for _t in ("score_only", "cards_only", "goals_cards", "xg_goals_cards", "xg_only"):
    TIERS[_t + "+count"] = TIERS[_t] | {"count"}
    MISSING[_t + "+count"] = MISSING[_t]


SMOOTH = 5  # bias, total goals, losing side's goals, margin, draw: the trend a rare scoreline falls back on
CELL_LAMBDA = 10.0  # the scoreline cells only correct that trend


def ridge(Xm: np.ndarray, y: np.ndarray, lam: float = 1.0) -> np.ndarray:
    pen = np.full(Xm.shape[1], lam)
    pen[0] = 0.0
    pen[1:SMOOTH] = 0.01
    pen[SMOOTH:SMOOTH + len(CELLS)] = CELL_LAMBDA
    return np.linalg.solve(Xm.T @ Xm + np.diag(pen), Xm.T @ y)


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra = np.argsort(np.argsort(a))
    rb = np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def raw_for_rating(rating: float, med=0.275, floor=0.065, t10=0.730, a=2.8) -> float:
    """The post-match raw score a rating starts at (inverse of excitementRating, upper branch)."""
    frac = (rating - 6.0) / 3.95 * (1 - math.exp(-a))
    return med + (t10 - med) * (-math.log(1 - frac) / a)


GREAT, ELITE = raw_for_rating(8.0), raw_for_rating(9.0)


def qmap(train_from: np.ndarray, train_to: np.ndarray):
    """Monotone map matching train_from's quantiles to train_to's (linear beyond the ends)."""
    qs = np.linspace(0, 1, 41)
    x = np.quantile(train_from, qs)
    y = np.quantile(train_to, qs)
    x = np.maximum.accumulate(x + np.arange(len(x)) * 1e-9)

    def f(v):
        out = np.interp(v, x, y)
        if CLAMP:
            return out
        lo_slope = (y[1] - y[0]) / max(x[1] - x[0], 1e-9)
        hi_slope = (y[-1] - y[-2]) / max(x[-1] - x[-2], 1e-9)
        out = np.where(v < x[0], y[0] + (v - x[0]) * lo_slope, out)
        return np.where(v > x[-1], y[-1] + (v - x[-1]) * hi_slope, out)
    return f


def describe(v: np.ndarray) -> str:
    return (f"median {np.median(v):.3f} p90 {np.percentile(v, 90):.3f} p99 {np.percentile(v, 99):.3f} "
            f"max {v.max():.3f} great {100 * (v >= GREAT).mean():4.1f}% elite {100 * (v >= ELITE).mean():4.1f}%")


def main() -> int:
    rec = capture()
    full = [r for r in rec if r["kw"]["momentum_drama"] is not None and r["kw"]["cards"] is not None
            and r["kw"]["shot_swing"] is not None and r["kw"]["xg_pair"] is not None and r["mid"] in NIFS_SHOTS]
    print(f"{len(rec)} matches; full data: {len(full)} (Eliteserien {min(r['season'] for r in full)}-"
          f"{max(r['season'] for r in full)}); great >= {GREAT:.3f}, elite >= {ELITE:.3f}")
    P = [parts(r) for r in full]
    goals = [(r["args"][0], r["args"][1]) for r in full]
    true = np.array([r["out"][0] for r in full])
    base = true - np.array([contribution(p) for p in P])
    seasons = np.array([r["season"] for r in full])
    print(f"full scores: {describe(true)}\n")

    for tier, has in TIERS.items():
        cur = np.array([b + contribution(current_fill(p, *g, has)) for b, p, g in zip(base, P, goals)])
        F = np.array([features(p, *g, has) for p, g in zip(P, goals)])
        imp = np.zeros(len(full))
        mapped = np.zeros(len(full))
        cur_mapped = np.zeros(len(full))
        for s in sorted(set(seasons)):
            tr, te = seasons != s, seasons == s
            fill = {}
            for comp in MISSING[tier]:
                y = np.array([p[comp] for p in P])
                fill[comp] = np.clip(F[te] @ ridge(F[tr], y[tr]), 0, 1)
                fill[comp + "_tr"] = np.clip(F[tr] @ ridge(F[tr], y[tr]), 0, 1)

            def score(idx, suffix):
                out = []
                for n, i in enumerate(np.where(idx)[0]):
                    q = dict(P[i])
                    for comp in MISSING[tier]:
                        q[comp] = fill[comp + suffix][n]
                    out.append(base[i] + contribution(q))
                return np.array(out)
            imp_te, imp_tr = score(te, ""), score(tr, "_tr")
            imp[te] = imp_te
            mapped[te] = qmap(imp_tr, true[tr])(imp_te)
            cur_mapped[te] = qmap(cur[tr], true[tr])(cur[te])
        print(f"== {tier} (has: {', '.join(sorted(has)) or 'the score only'}) ==")
        for label, v in (("current", cur), ("current+map", cur_mapped), ("impute", imp), ("impute+map", mapped)):
            print(f"  {label:12} rho {spearman(v, true):.3f}  {describe(v)}")
        print()
    return 0




def fitted(rec: list[dict]):
    """Fit each tier's fill-ins and map on every full-data match; return a scorer
    for any match: (rule) -> neutral score."""
    full = [r for r in rec if r["kw"]["momentum_drama"] is not None and r["kw"]["cards"] is not None
            and r["kw"]["shot_swing"] is not None and r["kw"]["xg_pair"] is not None and r["mid"] in NIFS_SHOTS]
    P = [parts(r) for r in full]
    goals = [(r["args"][0], r["args"][1]) for r in full]
    true = np.array([r["out"][0] for r in full])
    base = true - np.array([contribution(p) for p in P])
    models = {}
    for tier, has in TIERS.items():
        F = np.array([features(p, *g, has) for p, g in zip(P, goals)])
        coef = {c: ridge(F, np.array([p[c] for p in P])) for c in MISSING[tier]}
        imp = []
        for i, (p, g) in enumerate(zip(P, goals)):
            q = dict(p)
            for c in MISSING[tier]:
                q[c] = float(np.clip(F[i] @ coef[c], 0, 1))
            imp.append(base[i] + contribution(q))
        models[tier] = (has, coef, qmap(np.array(imp), true))
    return models


def tier_of(r: dict) -> str | None:
    k = r["kw"]
    if k["momentum_drama"] is not None:
        return None
    if k["xg_pair"] is not None and k["shot_swing"] is not None and k["cards"] is not None:
        return "no_momentum"
    if k["xg_pair"] is not None and k["shot_swing"] is None:
        return "xg_only"
    if k["xg_pair"] is None:
        return "score_only"
    return None  # xG and shots without cards (63 Eliteserien 2020-21): left as they are


def _load(path: str, key: str = "matches") -> dict:
    f = Path(path)
    return __import__("json").loads(f.read_text(encoding="utf-8"))[key] if f.exists() else {}


EVENTS = _load("data/match_events.json")  # goal order (NIFS / FotMob) and cards, built by build_match_events.py
NIFS = {k: v["goals"] for k, v in EVENTS.items() if v.get("goals") is not None}
CARDS = {k: {"cards": v["cards"]} for k, v in EVENTS.items() if v.get("cards") is not None}


def extras(r: dict) -> tuple[tuple | None, float | None]:
    """The cards (fotmob's card file) and the comeback (NIFS goal order) of a
    match the shipped scoring had neither for."""
    cards = None
    c = CARDS.get(r["mid"])
    if c is not None:
        cs = c["cards"]
        y = [sum(1 for x in cs if x[1] == s and x[2] == "Yellow") - sum(1 for x in cs if x[1] == s and x[2] == "YellowRed")
             for s in (0, 1)]
        rd = [sum(1 for x in cs if x[1] == s and x[2] in ("Red", "YellowRed")) for s in (0, 1)]
        cards = (max(y[0], 0), max(y[1], 0), rd[0], rd[1])
    comeback = None
    g = NIFS.get(r["mid"])
    if g is not None:
        comeback = X.comeback_scores([[m, side, 0.0, 1, 0] for m, side in g])[0] if g else 0.0
    return cards, comeback


def apply_all(rec: list[dict], mapped: bool = True, use_extras: bool = False) -> np.ndarray:
    models = fitted(rec)
    out = []
    for r in rec:
        tier = tier_of(r)
        if tier is None:
            out.append(r["out"][0])
            continue
        hg, ag = r["args"][0], r["args"][1]
        p = parts(r)
        base = r["out"][0] - contribution(current_fill(p, hg, ag, TIERS[tier]))
        if use_extras and tier in ("score_only", "xg_only"):
            cards, comeback = extras(r)
            if cards is not None and comeback is not None:
                p = dict(p, cards=X.card_drama(cards), comeback=X.clamp01(comeback))
                tier = "xg_goals_cards" if tier == "xg_only" else "goals_cards"
            elif cards is not None and tier == "score_only":
                p = dict(p, cards=X.card_drama(cards))
                tier = "cards_only"
        has, coef, f = models[tier]
        F = features(p, hg, ag, has)
        q = current_fill(p, hg, ag, has)
        for c in MISSING[tier]:
            q[c] = float(np.clip(F @ coef[c], 0, 1))
        v = base + contribution(q)
        out.append(float(f(np.array([v]))[0]) if mapped else v)
    return np.array(out)


def report_real(rec: list[dict]) -> None:
    now = np.array([r["out"][0] for r in rec])
    groups = {
        "ES 2022-26 full": lambda r: tier_of(r) is None and r["league"] == "eliteserien" and r["kw"]["momentum_drama"] is not None,
        "ES 2020-26 no momentum": lambda r: tier_of(r) == "no_momentum",
        "OBOS 2023-26 xG only": lambda r: tier_of(r) == "xg_only",
        "ES 2015-19 score only": lambda r: tier_of(r) == "score_only" and r["league"] == "eliteserien",
        "OBOS 2015-24 score only": lambda r: tier_of(r) == "score_only" and r["league"] == "obosligaen",
    }
    for label, v in (("now", now), ("impute", apply_all(rec, False)),
                     ("impute + NIFS goals + cards", apply_all(rec, False, True))):
        print(f"== real matches: {label} ==")
        for g, f in groups.items():
            idx = np.array([f(r) for r in rec])
            print(f"  {g:26} n {idx.sum():4}  {describe(v[idx])}")
        top = np.argsort(-v)[:50]
        comp = {}
        for i in top:
            key = f"{'ES' if rec[i]['league'] == 'eliteserien' else 'OBOS'} {tier_of(rec[i]) or 'full'}"
            comp[key] = comp.get(key, 0) + 1
        print(f"  all-time top 50: {comp}")
        print("  top 5:", "; ".join(f"{rec[i]['season']} {rec[i]['league'][:4]} {rec[i]['args'][0]}-{rec[i]['args'][1]} {v[i]:.3f}" for i in top[:5]))


# -- export: the fill-ins `model/excitement.py` reads ------------------------
FILL_PATH = Path("src/elitetracker/model/excitement_fill.json")
# Production tiers, keyed as `excitement.missing_fill` names them: the parts a
# match has ("shots" brings moment, screamer and comeback; "goals" the comeback
# and `goal_moment` from the goal minutes alone).
EXPORT_TIERS = {
    "cards+shots+xg": {"xg", "cards", "shots"},
    "shots+xg": {"xg", "shots"},
    "cards+goals+xg": {"xg", "cards", "goals"},
    "cards+goals": {"cards", "goals"},
    "xg": {"xg"},
    "": set(),
    "cards+count+goals+xg": {"xg", "cards", "goals", "count"},
    "cards+count+goals": {"cards", "goals", "count"},
    "count+xg": {"xg", "count"},
    "count": {"count"},
}
PARTS = ("chances", "xg_tight", "cards", "moment", "screamer", "comeback", "momentum")


def feature_names(has: set) -> list[str]:
    names = ["bias", "total_goals", "min_goals", "margin", "draw"] + [f"cell_{a}_{b}" for a, b in CELLS]
    if "xg" in has:
        names += ["chances", "xg_tight"]
    if "cards" in has:
        names.append("cards")
    if "shots" in has:
        names += ["moment", "screamer", "comeback"]
    elif "goals" in has:
        names += ["comeback", "goal_moment"]
    if "count" in has:
        names += list(COUNT_NAMES)
    return names


def export(rec: list[dict]) -> None:
    full = [r for r in rec if r["kw"]["momentum_drama"] is not None and r["kw"]["cards"] is not None
            and r["kw"]["shot_swing"] is not None and r["kw"]["xg_pair"] is not None and r["mid"] in NIFS_SHOTS]
    P = [parts(r) for r in full]
    goals = [(r["args"][0], r["args"][1]) for r in full]
    tiers = {}
    for key, has in EXPORT_TIERS.items():
        names = feature_names(has)
        F = np.array([features(p, *g, has) for p, g in zip(P, goals)])
        assert F.shape[1] == len(names)
        missing = [c for c in PARTS if c not in names and not (c == "xg_tight" and "xg" in has)]
        tiers[key] = {c: {n: round(float(w), 5) for n, w in zip(names, ridge(F, np.array([p[c] for p in P])))
                          if abs(w) >= 5e-6} for c in missing}
    out = {"note": "Expected value of each excitement part a match lacks, given the parts it has: ridge "
                   "(a free bias, a smooth scoreline trend, scoreline cells as corrections at lambda 10, slopes "
                   "at lambda 1) on the full-data matches (Eliteserien 2022-2026: xG, cards, shots, momentum). "
                   "The count tiers also have NIFS's team shot counts (data/raw/nifs_shots.json). "
                   "Written by experiments/improvements/excitement_missing.py --export.",
           "fitted_on": len(full), "tiers": tiers}
    FILL_PATH.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {FILL_PATH}: {', '.join(f'{k or chr(39)*2}: {sorted(v)}' for k, v in tiers.items())}")


if __name__ == "__main__":
    if "--export" in sys.argv:
        export(capture())
    elif "--real" in sys.argv:
        report_real(capture())
    else:
        raise SystemExit(main())
