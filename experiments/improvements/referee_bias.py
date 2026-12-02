"""Is there a referee bias the data can see? (2026-12-02)

The rejected tests (PROJECT_STATUS.md, "Referee tracker & walk-forward test") looked for referee effects
in *results* (rating change against expected), the noisiest outcome there is. A referee's own decisions
are cards and fouls, so bias should show there first. Each hypothesis has a statistic, and its p-value
comes from shuffling referees between matches within a season (each referee keeps his matches per
season), 2,000 times: how often random referees produce a statistic at least as extreme.

  H1  league-wide home bias in cards: away sides get more cards per foul than home sides (paired test)
  H2  per-referee home bias in cards: the away-minus-home card gap differs between referees beyond chance
  H3  per-referee home bias in results: home rating change against expected differs between referees
  H4  per-referee favourite bias: cards per foul for the underdog minus the favourite, between referees
  H5  referee x club card bias: a club's cards with a referee against its own rate and his, beyond chance

Run: .venv/Scripts/python experiments/improvements/referee_bias.py
"""

from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
SHUFFLES = 2000
MIN_REF = 15          # matches a referee needs to enter a per-referee statistic
random.seed(20261202)

LEAGUES = DATA["leagues"]
REFS = DATA["referees"]
rows = []
for m in DATA["matches"]:
    if LEAGUES[m[3]] != "eliteserien":
        continue
    hy, ay, hr, ar, hf, af = m[11] or 0, m[12] or 0, m[13] or 0, m[14] or 0, m[15], m[16]
    rows.append({
        "season": m[2], "ref": REFS[m[4]], "home": str(m[5]), "away": str(m[6]),
        "hc": hy + hr, "ac": ay + ar, "hf": hf, "af": af,
        "hxp": m[9] or 0.0, "axp": m[10] or 0.0,
        "hperf": (m[17] or 0) - (m[18] or 0),
    })
print(f"Eliteserien matches with a referee: {len(rows)}; with fouls both sides: "
      f"{sum(r['hf'] is not None and r['af'] is not None for r in rows)}")


def shuffled_refs(rows):
    """Referees reassigned to matches at random within each season."""
    by_season = defaultdict(list)
    for i, r in enumerate(rows):
        by_season[r["season"]].append(i)
    out = [None] * len(rows)
    for idx in by_season.values():
        refs = [rows[i]["ref"] for i in idx]
        random.shuffle(refs)
        for i, ref in zip(idx, refs):
            out[i] = ref
    return out


def heterogeneity(values_by_ref):
    """Weighted variance of per-referee means around the grand mean, in units of the per-match
    variance: sum n_r (mean_r - mean)^2 / s^2. About k-1 under no referee effect."""
    allv = [v for vs in values_by_ref.values() for v in vs]
    if len(allv) < 3:
        return 0.0
    mu = sum(allv) / len(allv)
    s2 = sum((v - mu) ** 2 for v in allv) / (len(allv) - 1)
    return sum(len(vs) * (sum(vs) / len(vs) - mu) ** 2 for vs in values_by_ref.values()) / s2


def per_ref(rows, refs, value):
    groups = defaultdict(list)
    for r, ref in zip(rows, refs):
        v = value(r)
        if v is not None:
            groups[ref].append(v)
    return {k: v for k, v in groups.items() if len(v) >= MIN_REF}


def perm_test(name, stat_fn):
    real = stat_fn([r["ref"] for r in rows])
    null = [stat_fn(shuffled_refs(rows)) for _ in range(SHUFFLES)]
    p = (1 + sum(x >= real for x in null)) / (SHUFFLES + 1)
    mean_null = sum(null) / len(null)
    print(f"{name}: statistic {real:.1f} vs shuffled mean {mean_null:.1f}; p = {p:.4f}")
    return real, mean_null, p


results = {}

# H1: league-wide, cards per foul away vs home (matches with fouls)
fouled = [r for r in rows if r["hf"] and r["af"]]
diffs = [r["ac"] / r["af"] - r["hc"] / r["hf"] for r in fouled]
md = sum(diffs) / len(diffs)
sd = math.sqrt(sum((d - md) ** 2 for d in diffs) / (len(diffs) - 1))
z = md / (sd / math.sqrt(len(diffs)))
cards_away = sum(r["ac"] for r in rows) / len(rows)
cards_home = sum(r["hc"] for r in rows) / len(rows)
fouls_away = sum(r["af"] for r in fouled) / len(fouled)
fouls_home = sum(r["hf"] for r in fouled) / len(fouled)
print(f"H1 league: cards home {cards_home:.2f} away {cards_away:.2f}; fouls home {fouls_home:.1f} away {fouls_away:.1f}; "
      f"cards per foul away-home {md:+.4f} (z {z:.2f}, n {len(diffs)})")
results["H1"] = {"cards_home": cards_home, "cards_away": cards_away, "fouls_home": fouls_home, "fouls_away": fouls_away,
                 "cpf_diff": md, "z": z}

# H2: per-referee away-minus-home card gap
results["H2"] = perm_test("H2 ref home bias, cards (away-home)",
                          lambda refs: heterogeneity(per_ref(rows, refs, lambda r: r["ac"] - r["hc"])))
# H3: per-referee home bias in results
results["H3"] = perm_test("H3 ref home bias, results (home rating change vs expected)",
                          lambda refs: heterogeneity(per_ref(rows, refs, lambda r: r["hperf"])))


# H4: per-referee favourite bias: cards per foul for the underdog minus the favourite
def underdog_gap(r):
    if not (r["hf"] and r["af"]) or abs(r["hxp"] - r["axp"]) < 0.3:
        return None
    fav_home = r["hxp"] > r["axp"]
    cf, ff = (r["hc"], r["hf"]) if fav_home else (r["ac"], r["af"])
    cu, fu = (r["ac"], r["af"]) if fav_home else (r["hc"], r["hf"])
    return cu / fu - cf / ff


results["H4"] = perm_test("H4 ref favourite bias, cards per foul (underdog-favourite)",
                          lambda refs: heterogeneity(per_ref(rows, refs, underdog_gap)))
und = [g for g in (underdog_gap(r) for r in rows) if g is not None]
print(f"   league-wide underdog-favourite cards per foul: {sum(und)/len(und):+.4f} (n {len(und)})")


# H5: referee x club card bias: Poisson deviance of club cards with each referee against
# expected = club's card rate x referee's card factor; pairs with >= 5 matches.
def club_ref_stat(refs):
    club_c, club_n, ref_c, ref_n = defaultdict(float), defaultdict(int), defaultdict(float), defaultdict(int)
    pair_c, pair_n = defaultdict(float), defaultdict(int)
    for r, ref in zip(rows, refs):
        for club, c in ((r["home"], r["hc"]), (r["away"], r["ac"])):
            club_c[club] += c; club_n[club] += 1
            ref_c[ref] += c; ref_n[ref] += 1
            pair_c[(club, ref)] += c; pair_n[(club, ref)] += 1
    league = sum(club_c.values()) / sum(club_n.values())
    dev = 0.0
    for (club, ref), n in pair_n.items():
        if n < 5:
            continue
        exp = n * (club_c[club] / club_n[club]) * ((ref_c[ref] / ref_n[ref]) / league)
        obs = pair_c[(club, ref)]
        dev += 2 * ((obs * math.log(obs / exp) if obs > 0 else 0.0) - (obs - exp))
    return dev


results["H5"] = perm_test("H5 ref x club card bias (Poisson deviance)", club_ref_stat)

out = ROOT / "experiments" / "improvements" / "referee_bias_results.json"
out.write_text(json.dumps(results, indent=1), encoding="utf-8")
print(f"saved {out.relative_to(ROOT)}")
