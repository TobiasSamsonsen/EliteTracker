"""Walk-forward evaluation of PitchAPI team signals & coaching changes (2025-2026).

Tests three hypotheses marginally against shipped `elo-v19.1`:
  A. Rolling per-club EWMA of net match dominance (xT, VAEP, PV, field_tilt,
     box_entries, final_third_entries, progressive_passes, SCA, xAG, PPDA,
     high_turnovers, big_chances, momentum) as a prediction-time shift.
  B. Blending non-xG attacking metrics directly into the Elo + Attack/Defence
     xG observation (`shots` table) for 2025-2026.
  C. New-manager bounce (first 3, 5, 8 matches after a coaching change).
"""

from __future__ import annotations

import json
import math
import statistics
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any

from elitetracker.model.attack_defence import ADConfig, AttackDefence
from elitetracker.model.backtest import Scorecard, paired, restrict, shipped_cards
from elitetracker.model.career import replay
from elitetracker.model.elo import EloConfig, era_config
from elitetracker.model.pricing import elo_odds, match_odds
from elitetracker.model.probabilities import outcome_of
from elitetracker.model.stakes import STAKES_ELO
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import (
    NORMALIZED_DIR,
    load_slices,
    market_values,
    playoff_played,
    red_table,
    seed_ratings,
    shot_table,
    stakes_table,
)
from elitetracker.sources.pitchapi import LINEUPS_PATH, MATCH_EXTRAS_PATH, load_lineups, load_match_extras


def _pearson(xs: list[float], ys: list[float]) -> tuple[float, float]:
    n = len(xs)
    if n < 3:
        return float("nan"), float("nan")
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    if den == 0:
        return 0.0, 0.0
    r = num / den
    t = r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r))
    return r, t


def _norm_coach(name: str | None) -> str:
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return " ".join(s.lower().strip().split())


def _extract_pair(entry: dict[str, Any], name: str, shots_row: tuple[float, ...] | None) -> tuple[float, float] | None:
    if name == "xg":
        return (shots_row[0], shots_row[1]) if shots_row else None
    if name == "momentum":
        pts = entry.get("momentum") or []
        if not pts:
            return None
        m = sum(v for _, v in pts) / len(pts)
        return (m, -m)
    if name == "big_chances":
        st = (entry.get("stats") or {}).get("big_chances")
        return (float(st[0]), float(st[1])) if st else None
    adv = entry.get("advanced") or {}
    pair = adv.get(name)
    if not pair or pair[0] is None or pair[1] is None:
        return None
    if name == "ppda":
        # Lower PPDA = more intense pressing; invert sign so higher = stronger press
        return (-float(pair[0]), -float(pair[1]))
    return (float(pair[0]), float(pair[1]))


def _evaluate_shift(
    slices, seeds, shots, values, stakes, playoffs, reds,
    target_ids: set[str], signal_by_mid: dict[str, float], k_elo: float,
) -> Scorecard:
    elo_pre: dict[str, tuple[float, float, str, int]] = {}
    match_league = {m.match_id: s.league for s in slices for m in s.matches}
    for season, _, _, pairs in replay(slices, seeds, EloConfig(), shots=shots, values=values, playoffs=playoffs):
        for m, (hb, ab) in pairs:
            if m.match_id in target_ids:
                elo_pre[m.match_id] = (hb, ab, match_league[m.match_id], season)
    card = Scorecard(name=f"k={k_elo}")
    ad = AttackDefence.from_slices(slices, ADConfig(), shots=shots, values=values, reds=reds)
    for match in sorted((m for s in slices for m in s.matches if m.played), key=Match.sort_key):
        if match.match_id in target_ids and match.match_id in elo_pre:
            hb, ab, lg, season = elo_pre[match.match_id]
            sig = signal_by_mid.get(match.match_id, 0.0)
            st = stakes.get(match.match_id, 0.0)
            eff_st = st + (k_elo * sig / STAKES_ELO)
            eo = elo_odds(match, hb, ab, era_config(season, EloConfig()), lg, stakes=eff_st)
            priced = match_odds(eo, ad, match, stakes=eff_st)
            card.observe(priced.odds, outcome_of(match), match.match_id)
        ad.observe(match)
    return card


def main() -> int:
    slices = load_slices(NORMALIZED_DIR)
    seeds = {tid: s.rating for tid, s in seed_ratings(NORMALIZED_DIR).items()}
    shots = shot_table(NORMALIZED_DIR)
    values = market_values(NORMALIZED_DIR)
    stakes = stakes_table(NORMALIZED_DIR)
    playoffs = playoff_played(NORMALIZED_DIR)
    reds = red_table(NORMALIZED_DIR)

    extras = load_match_extras(MATCH_EXTRAS_PATH)["matches"]
    lineups = load_lineups(LINEUPS_PATH)["matches"]

    exp_goals: dict[str, tuple[float, float]] = {}
    _, shipped = shipped_cards(
        slices, seeds, score_from_season=2025,
        shots=shots, values=values, league="eliteserien",
        stakes=stakes, playoffs=playoffs, goals=exp_goals, reds=reds,
    )

    elite_25_26 = sorted(
        (m for s in slices if s.league == "eliteserien" and s.season in (2025, 2026) for m in s.matches if m.played),
        key=Match.sort_key,
    )
    by_id = {m.match_id: m for m in elite_25_26}
    ids_2026 = {m.match_id for m in elite_25_26 if m.date >= "2026" and m.match_id in extras and m.match_id in shipped.predictions}
    ids_25h2 = {m.match_id for m in elite_25_26 if m.date < "2026" and (m.round or 0) >= 16 and m.match_id in extras and m.match_id in shipped.predictions}
    ids_comb = ids_25h2 | ids_2026

    base_26 = restrict(shipped, ids_2026, "shipped 2026")
    base_25 = restrict(shipped, ids_25h2, "shipped 25H2")
    base_comb = restrict(shipped, ids_comb, "shipped 25H2+26")
    print("Baseline:", base_26.summary())
    print("Baseline:", base_25.summary())
    print("Baseline:", base_comb.summary())

    # ---------------- TEST A: Rolling team dominance EWMA ----------------
    print("\n================ TEST A: Rolling Team Dominance EWMA (decay=0.88) ================")
    metrics = [
        "xt", "vaep", "pv", "field_tilt", "box_entries", "final_third_entries",
        "progressive_passes", "sca", "xag", "ppda", "high_turnovers", "big_chances", "momentum", "xg",
    ]
    decay = 0.88
    for name in metrics:
        ewma: dict[str, float] = {}
        sig_by_mid: dict[str, float] = {}
        for m in elite_25_26:
            # Pre-match signal
            if m.home in ewma and m.away in ewma:
                sig_by_mid[m.match_id] = ewma[m.home] - ewma[m.away]
            # Post-match update
            ent = extras.get(m.match_id)
            if not ent:
                continue
            pair = _extract_pair(ent, name, shots.get(m.match_id))
            if pair is None:
                continue
            net = pair[0] - pair[1]
            for club, val in ((m.home, net), (m.away, -net)):
                ewma[club] = val if club not in ewma else decay * ewma[club] + (1.0 - decay) * val

        xs, gr, xgr = [], [], []
        for mid in sorted(ids_comb):
            if mid not in sig_by_mid or mid not in exp_goals:
                continue
            m = by_id[mid]
            eh, ea = exp_goals[mid]
            xs.append(sig_by_mid[mid])
            gr.append((m.home_goals - m.away_goals) - (eh - ea))
            xp = shots.get(mid)
            if xp:
                xgr.append((xp[0] - xp[1]) - (eh - ea))
        sd = statistics.stdev(xs) if len(xs) > 1 else 1.0
        rg, tg = _pearson(xs, gr)
        rxg, txg = _pearson(xs[:len(xgr)], xgr) if len(xgr) == len(xs) else (float("nan"), float("nan"))

        # Normalize signal by its SD so one grid of Elo SDs (0, 5, 10, 20, 35) works for every metric
        norm_sig = {mid: v / sd for mid, v in sig_by_mid.items()}
        grid = (0.0, 5.0, 10.0, 20.0, 35.0)
        c26 = {k: _evaluate_shift(slices, seeds, shots, values, stakes, playoffs, reds, ids_2026, norm_sig, k) for k in grid}
        c25 = {k: _evaluate_shift(slices, seeds, shots, values, stakes, playoffs, reds, ids_25h2, norm_sig, k) for k in grid}
        k26 = min(grid, key=lambda k: c26[k].log_loss)
        k25 = min(grid, key=lambda k: c25[k].log_loss)
        _, d26, t26 = paired(c26[k26], base_26)
        _, oos26, ot26 = paired(c26[k25], base_26)
        _, oos25, ot25 = paired(c25[k26], base_25)
        print(
            f"  {name:20s}: g_r={rg:+.3f}(t={tg:+.2f}) xg_r={rxg:+.3f}(t={txg:+.2f}) | "
            f"best26 k={k26:2.0f} Δ={d26:+.5f}(t={t26:+.2f}) | OOS(25->26 k={k25:2.0f}): Δ={oos26:+.5f}(t={ot26:+.2f}) | OOS(26->25): Δ={oos25:+.5f}(t={ot25:+.2f})"
        )

    # ---------------- TEST B: Blend metric into xG observation ----------------
    print("\n================ TEST B: Blending Metric into xG Observation (2025-2026) ================")
    # Calibrate per-side mean ratio strictly on 2025 so 2026 is out-of-sample
    xg_25_mean = statistics.fmean(
        v for m in elite_25_26 if m.date < "2026" and m.match_id in shots for v in shots[m.match_id][:2]
    )
    for name in ("xt", "xag", "box_entries", "final_third_entries", "sca", "big_chances"):
        vals_25 = []
        for m in elite_25_26:
            if m.date < "2026" and m.match_id in extras:
                p = _extract_pair(extras[m.match_id], name, shots.get(m.match_id))
                if p is not None:
                    vals_25.extend(p)
        scale = xg_25_mean / max(1e-6, statistics.fmean(vals_25))
        print(f"  -- {name} (2025 scale={scale:.4f}) --")
        for w in (0.10, 0.20, 0.35, 0.50):
            blended = dict(shots)
            for m in elite_25_26:
                mid = m.match_id
                if mid not in extras or mid not in shots:
                    continue
                p = _extract_pair(extras[mid], name, shots[mid])
                if p is None:
                    continue
                orig = list(shots[mid])
                sh_h, sh_a = p[0] * scale, p[1] * scale
                orig[0] = (1.0 - w) * orig[0] + w * sh_h
                orig[1] = (1.0 - w) * orig[1] + w * sh_a
                if len(orig) >= 6:
                    orig[4] = (1.0 - w) * orig[4] + w * sh_h
                    orig[5] = (1.0 - w) * orig[5] + w * sh_a
                blended[mid] = tuple(orig)
            _, card = shipped_cards(
                slices, seeds, score_from_season=2025,
                shots=blended, values=values, league="eliteserien",
                stakes=stakes, playoffs=playoffs, reds=reds,
            )
            _, d26, t26 = paired(restrict(card, ids_2026), base_26)
            _, d25, t25 = paired(restrict(card, ids_25h2), base_25)
            _, dc, tc = paired(restrict(card, ids_comb), base_comb)
            print(f"    w={w:.2f}: Δ26={d26:+.5f}(t={t26:+.2f}) | Δ25H2={d25:+.5f}(t={t25:+.2f}) | Δcomb={dc:+.5f}(t={tc:+.2f})")

    # ---------------- TEST C: New-Manager Bounce ----------------
    print("\n================ TEST C: New-Manager Bounce (2025-2026) ================")
    last_coach: dict[str, str] = {}
    since_change: dict[str, int] = {}
    changes_seen: list[tuple[str, str, str, str]] = []
    team_matches_after: dict[int, list[tuple[float, float, float]]] = {3: [], 5: [], 8: []}

    for m in elite_25_26:
        ld = lineups.get(m.match_id)
        if not ld or m.match_id not in exp_goals or m.match_id not in shipped.predictions:
            continue
        eh, ea = exp_goals[m.match_id]
        probs, _ = shipped.predictions[m.match_id]
        xg_pair = shots.get(m.match_id)
        for side, club, gf, ga, egf, ega, p_win, p_draw in (
            ("home", m.home, m.home_goals, m.away_goals, eh, ea, probs.home_win, probs.draw),
            ("away", m.away, m.away_goals, m.home_goals, ea, eh, probs.away_win, probs.draw),
        ):
            coach = _norm_coach((ld.get(side) or {}).get("coach"))
            if not coach:
                continue
            prev = last_coach.get(club)
            if prev is not None and coach != prev:
                since_change[club] = 1
                changes_seen.append((m.date, club, prev, coach))
            elif club in since_change:
                since_change[club] += 1
            last_coach[club] = coach

            n_since = since_change.get(club)
            if n_since is not None:
                pts = 3.0 if gf > ga else (1.0 if gf == ga else 0.0)
                xpts = 3.0 * p_win + p_draw
                g_res = (gf - ga) - (egf - ega)
                xg_res = ((xg_pair[0] - xg_pair[1]) if side == "home" else (xg_pair[1] - xg_pair[0])) - (egf - ega) if xg_pair else 0.0
                for win in (3, 5, 8):
                    if n_since <= win:
                        team_matches_after[win].append((pts - xpts, g_res, xg_res))

    print(f"  Coaching changes detected (2025-2026): {len(changes_seen)}")
    for win in (3, 5, 8):
        rows = team_matches_after[win]
        n = len(rows)
        if n < 2:
            continue
        for label, idx in (("pts - xPts", 0), ("goal_resid", 1), ("xg_resid", 2)):
            vals = [r[idx] for r in rows]
            mean = statistics.fmean(vals)
            sd = statistics.stdev(vals)
            t = mean / (sd / math.sqrt(n)) if sd else 0.0
            print(f"    first {win} matches (n={n:3d}) {label:10s}: mean={mean:+.3f} (t={t:+.2f})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
