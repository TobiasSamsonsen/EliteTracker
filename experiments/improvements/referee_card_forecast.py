"""Can a match's card split be predicted before kick-off? (2026-12-02)

Out of sample: fit on 2020-2024, score 2025-2026. Each side's cards are predicted by
  A  the league's average cards per side
  B  the side's own average cards per match (from the fit seasons, league mean for new clubs)
  C  B, with the away and underdog effects from referee_bias_controls.py (Poisson, fitted here)
  D  C, times the referee's card factor (his cards per match against the league's, shrunk)
Scored by Poisson deviance (lower is better) and by how often the side predicted to get more cards
does (matches with an unequal split only). Pre-match only: fouls are not known before kick-off, so
nothing here uses them; the strength gap is the model's expected points.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
L, REFS = DATA["leagues"], DATA["referees"]
rows = [m for m in DATA["matches"] if L[m[3]] == "eliteserien"]
fit = [m for m in rows if m[2] <= 2024]
test = [m for m in rows if m[2] >= 2025]
SHRINK = 20          # referee factor shrunk towards 1 as if he had 20 more league-average matches


def sides(m):
    hc, ac = (m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0)
    gap = (m[9] or 0) - (m[10] or 0)        # home expected points minus away
    return [(str(m[5]), hc, 0, -gap, REFS[m[4]]), (str(m[6]), ac, 1, gap, REFS[m[4]])]


league = sum(c for m in fit for _, c, *_ in sides(m)) / (2 * len(fit))
club_c, club_n = defaultdict(float), defaultdict(int)
ref_c, ref_n = defaultdict(float), defaultdict(int)
for m in fit:
    for club, c, away, und, ref in sides(m):
        club_c[club] += c; club_n[club] += 1
        ref_c[ref] += c; ref_n[ref] += 1
club_rate = lambda club: club_c[club] / club_n[club] if club_n[club] >= 10 else league
ref_factor = lambda ref: ((ref_c[ref] + SHRINK * league) / (ref_n[ref] + SHRINK)) / league

# Fit the away and underdog effects on top of the club rate (offset), by a small grid search on
# the fit seasons' Poisson log-likelihood (two parameters; exact enough for this question).
def loglik(a, u, ms):
    ll = 0.0
    for m in ms:
        for club, c, away, und, ref in sides(m):
            mu = club_rate(club) * math.exp(a * away + u * und)
            ll += c * math.log(mu) - mu
    return ll

best = max(((a / 100, u / 100) for a in range(-10, 31, 2) for u in range(-10, 31, 2)), key=lambda p: loglik(*p, fit))
A_AWAY, A_UND = best
# Centre so the average prediction stays the club's rate (away and home sides balance out).
print(f"fit seasons 2020-2024 ({len(fit)} matches): away {A_AWAY:+.2f}, underdog {A_UND:+.2f} per xP of gap")


def predict(model, club, away, und, ref):
    if model == "A":
        return league
    base = club_rate(club)
    if model == "B":
        return base
    mu = base * math.exp(A_AWAY * away + A_UND * und) / math.exp(A_AWAY / 2)
    return mu if model == "C" else mu * ref_factor(ref)


def deviance(c, mu):
    return 2 * ((c * math.log(c / mu) if c > 0 else 0.0) - (c - mu))


print(f"test seasons 2025-2026 ({len(test)} matches):")
for model, name in (("A", "league average"), ("B", "club's own rate"), ("C", "+ away and underdog"), ("D", "+ referee's card rate")):
    dev = 0.0; right = 0; unequal = 0
    for m in test:
        (hclub, hc, *_hr), (aclub, ac, *_ar) = sides(m)
        ph = predict(model, *[sides(m)[0][i] for i in (0, 2, 3, 4)])
        pa = predict(model, *[sides(m)[1][i] for i in (0, 2, 3, 4)])
        dev += deviance(hc, ph) + deviance(ac, pa)
        if hc != ac and abs(ph - pa) > 1e-9:
            unequal += 1
            right += (ac > hc) == (pa > ph)
    share = f"{100 * right / unequal:.1f} % of {unequal}" if unequal else "n/a (no split predicted)"
    print(f"  {model} {name:24s} deviance {dev:8.1f}   more-carded side called right: {share}")
