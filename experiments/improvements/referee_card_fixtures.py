"""Reference for the match view's expected cards (public/app/explore-referees-data.js, expectedCards)
and the node test's fixtures. Same model as referee_team_card_forecast.py's shipped row, with a strict
date cutoff (matches before the match's day only), rows in (date, match id) order.
Run: python experiments/improvements/referee_card_fixtures.py > tests/fixtures/expected_cards.json
It also writes tests/fixtures/referee_card_rows.json: the Eliteserien rows the cases read, in referees.json's
format with only what expectedCards uses (CI has no public/data, which the site build makes)."""
from __future__ import annotations
import json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = json.loads((ROOT / "public" / "data" / "referees.json").read_text(encoding="utf-8"))
C = dict(b0=0.3839, away=0.1253, underdog=0.0624, club=0.8556, drawn=0.6554, referee=1.3278, derby=0.4294)
import sys; sys.path.insert(0, str(Path(__file__).resolve().parent))
from rivalries import R  # noqa: E402
from elitetracker.pipeline import NORMALIZED_DIR  # noqa: E402
from elitetracker.public_ids import publish  # noqa: E402  (the site's ids, as the frontend sees them)
CLUB_DEC, CLUB_S, REF_DEC, REF_S = 0.5 ** (1 / 38), 15.0, 0.5 ** (1 / 60), 40.0
rows = sorted((m for m in D["matches"] if D["leagues"][m[3]] == "eliteserien"), key=lambda m: (m[1], str(m[0])))

def cards(m): return (m[11] or 0) + (m[13] or 0), (m[12] or 0) + (m[14] or 0)

def expected(cutoff, home, away, ref, gap):
    cv, cw, dv, dw, rv, rw = {}, {}, {}, {}, {}, {}
    tot = n = 0
    for m in rows:
        if m[1] >= cutoff: break
        h, a, r = str(m[5]), str(m[6]), D["referees"][m[4]]
        hc, ac = cards(m)
        for club, own, drawn in ((h, hc, ac), (a, ac, hc)):
            cv[club] = cv.get(club, 0) * CLUB_DEC + own; cw[club] = cw.get(club, 0) * CLUB_DEC + 1
            dv[club] = dv.get(club, 0) * CLUB_DEC + drawn; dw[club] = dw.get(club, 0) * CLUB_DEC + 1
        rv[r] = rv.get(r, 0) * REF_DEC + hc + ac; rw[r] = rw.get(r, 0) * REF_DEC + 1
        tot += hc + ac; n += 2
    if not n: return None
    lc = tot / n
    rate = lambda v, w, k, prior, s: (v.get(k, 0) + s * prior) / (w.get(k, 0) + s)
    reff = (rate(rv, rw, ref, 2 * lc, REF_S) / (2 * lc)) ** C["referee"]
    riv = R.get(frozenset((home, away)), 0.0)
    derby = math.exp(C["derby"] * riv * math.exp(-abs(gap)))
    out = {"league": 2 * lc, "referee": reff, "rivalry": riv, "derby": derby}
    for side, club, opp, aw, und in (("home", home, away, 0, -gap), ("away", away, home, 1, gap)):
        own = (rate(cv, cw, club, lc, CLUB_S) / lc) ** C["club"]
        drawn = (rate(dv, dw, opp, lc, CLUB_S) / lc) ** C["drawn"]
        venue = math.exp(C["away"] * aw + C["underdog"] * und)
        out[side] = {"mu": math.exp(C["b0"]) * own * drawn * venue * reff * derby, "own": own, "opp": drawn, "venue": venue}
    return out

if __name__ == "__main__":
    ids = {"3237634", "3237614"}
    by_season = {}
    for m in rows: by_season.setdefault(m[2], []).append(m)
    ids.add(next(str(m[0]) for m in by_season[2025] if R.get(frozenset((str(m[5]), str(m[6]))), 0) >= 0.85))
    ids.add(str(by_season[2023][0][0])); ids.add(str(by_season[2026][-1][0])); ids.add(str(by_season[2024][120][0]))
    fx = []
    for m in rows:
        if str(m[0]) not in ids: continue
        gap = (m[9] or 0) - (m[10] or 0)
        ref = D["referees"][m[4]]
        fx.append({"match_id": str(m[0]), "date": m[1], "home_id": m[5], "away_id": m[6], "referee": ref, "gap": gap,
                   "expected": expected(m[1], str(m[5]), str(m[6]), ref, gap)})
    fx.append({"match_id": "new-ref", "date": "2026-07-01", "home_id": rows[-1][5], "away_id": rows[-1][6], "referee": "Nobody Newman", "gap": 0.4,
               "expected": expected("2026-07-01", str(rows[-1][5]), str(rows[-1][6]), "Nobody Newman", 0.4)})
    last = max(f["date"] for f in fx)
    keep = [[*m[:7], 0, 0, 0, 0, *m[11:15]] for m in rows if m[1] < last]
    out = {"leagues": D["leagues"], "referees": D["referees"], "matches": keep}
    (ROOT / "tests" / "fixtures" / "referee_card_rows.json").write_text(
        json.dumps(publish(out, NORMALIZED_DIR), separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    rivalry = [[*sorted(k), v] for k, v in sorted(R.items(), key=lambda kv: sorted(kv[0]))]
    print(json.dumps(publish({"rivalry": rivalry, "cases": fx}, NORMALIZED_DIR), indent=1))
