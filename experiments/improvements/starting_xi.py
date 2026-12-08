"""Walk-forward re-test of starting-XI strength on Eliteserien 2025-2026.

Uses chronological, leak-free player usual-strength ratings (`model.player_strength`)
built from PitchAPI `data/lineups.json` (FotMob rating, VAEP/90, xT/90, composite,
and squad-continuity regularity), tested against the shipped `elo-v19.1` model.
"""

from __future__ import annotations

import math
import statistics
from pathlib import Path

from elitetracker.model.attack_defence import ADConfig, AttackDefence
from elitetracker.model.backtest import Scorecard, paired, restrict, shipped_cards
from elitetracker.model.career import replay
from elitetracker.model.elo import EloConfig, era_config
from elitetracker.model.player_strength import PlayerStrengthConfig, load_player_strength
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


def _signal_value(snap, metric: str, mode: str) -> float | None:
    if metric == "regularity":
        if snap.home_regularity is None or snap.away_regularity is None:
            return None
        return snap.home_regularity - snap.away_regularity
    if mode == "delta":
        return getattr(snap, f"home_delta_{metric}") - getattr(snap, f"away_delta_{metric}")
    return getattr(snap, f"home_{metric}") - getattr(snap, f"away_{metric}")


def _evaluate_shift(
    slices,
    seeds,
    shots,
    values,
    stakes,
    playoffs,
    reds,
    target_ids: set[str],
    signal_by_mid: dict[str, float],
    k_elo: float,
    *,
    with_goals_shift: bool = True,
) -> Scorecard:
    """Walk-forward shipped blend with a prediction-time Elo (+ optional goals) shift."""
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
            eff_st = st + (k_elo * sig / STAKES_ELO) if with_goals_shift else st
            eo = elo_odds(match, hb + (0.0 if with_goals_shift else k_elo * sig), ab, era_config(season, EloConfig()), lg, stakes=eff_st)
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

    exp_goals: dict[str, tuple[float, float]] = {}
    _, shipped = shipped_cards(
        slices,
        seeds,
        score_from_season=2025,
        shots=shots,
        values=values,
        league="eliteserien",
        stakes=stakes,
        playoffs=playoffs,
        goals=exp_goals,
        reds=reds,
    )

    elite_by_id = {m.match_id: m for s in slices if s.league == "eliteserien" for m in s.matches if m.played}

    for unseen_pen in (0.0, 0.5):
        cfg = PlayerStrengthConfig(unseen_penalty=unseen_pen)
        snaps, players = load_player_strength(NORMALIZED_DIR, config=cfg)

        if unseen_pen == 0.0:
            ranked = sorted((p for p in players.values() if p["minutes"] >= 900), key=lambda x: -x["composite"])
            print("=== TOP 10 PLAYERS BY USUAL COMPOSITE (>=900 mins) ===")
            for p in ranked[:10]:
                print(f"  {p['name']:24s} ({p['club']:15s}) mins={p['minutes']:4d} comp={p['composite']:+.3f} rat={p['rating']:.2f} vaep90={p['vaep90']:+.3f} xt90={p['xt90']:+.3f}")

        ids_2026 = {mid for mid, sn in snaps.items() if sn.season == 2026 and mid in shipped.predictions}
        ids_25h2 = {
            mid for mid, sn in snaps.items()
            if sn.season == 2025 and (elite_by_id[mid].round or 0) >= 16 and mid in shipped.predictions
        }
        ids_comb = ids_25h2 | ids_2026

        base_26 = restrict(shipped, ids_2026, "shipped 2026")
        base_comb = restrict(shipped, ids_comb, "shipped 25H2+26")
        print(f"\n================ unseen_penalty={unseen_pen} ================")
        print("Baseline:", base_26.summary())
        print("Baseline:", base_comb.summary())
        mean_km = statistics.fmean((snaps[m].home_known_mins + snaps[m].away_known_mins) / 2.0 for m in ids_2026)
        print(f"2026 mean starter prior mins: {mean_km:.0f}")

        print("\n--- Residual correlation (2025 H2 + 2026, n=%d) ---" % len(ids_comb))
        for metric in ("rating", "vaep90", "xt90", "composite", "regularity"):
            modes = ("raw",) if metric == "regularity" else ("delta", "raw")
            for mode in modes:
                xs, g_res, xg_res = [], [], []
                for mid in sorted(ids_comb):
                    v = _signal_value(snaps[mid], metric, mode)
                    if v is None or mid not in exp_goals:
                        continue
                    m = elite_by_id[mid]
                    eh, ea = exp_goals[mid]
                    xs.append(v)
                    g_res.append((m.home_goals - m.away_goals) - (eh - ea))
                    xg_pair = shots.get(mid)
                    if xg_pair:
                        xg_res.append((xg_pair[0] - xg_pair[1]) - (eh - ea))
                sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
                rg, tg = _pearson(xs, g_res)
                rxg, txg = _pearson(xs[:len(xg_res)], xg_res) if len(xg_res) == len(xs) else (float("nan"), float("nan"))
                print(f"  {metric:10s} ({mode:5s}): n={len(xs):3d} sd={sd:.4f} | goal_resid r={rg:+.3f} (t={tg:+.2f}) | xg_resid r={rxg:+.3f} (t={txg:+.2f})")

        print("\n--- Walk-forward 1X2 sweep (2026 n=%d) & 2-fold OOS (25H2 <-> 26) ---" % len(ids_2026))
        for metric, mode, grid in (
            ("composite", "delta", (0.0, 10.0, 20.0, 40.0, 60.0)),
            ("composite", "raw", (0.0, 10.0, 20.0, 40.0, 60.0)),
            ("rating", "delta", (0.0, 25.0, 50.0, 100.0, 150.0)),
            ("vaep90", "delta", (0.0, 50.0, 100.0, 200.0, 300.0)),
            ("xt90", "delta", (0.0, 100.0, 200.0, 400.0)),
            ("regularity", "raw", (0.0, 20.0, 40.0, 80.0, 120.0)),
        ):
            sig_map = {
                mid: v for mid in ids_comb
                if (v := _signal_value(snaps[mid], metric, mode)) is not None
            }
            sd = statistics.stdev(sig_map[m] for m in ids_2026 if m in sig_map)
            best_26 = None
            cards_25h2 = {}
            cards_26 = {}
            for k in grid:
                c26 = _evaluate_shift(slices, seeds, shots, values, stakes, playoffs, reds, ids_2026, sig_map, k)
                c25 = _evaluate_shift(slices, seeds, shots, values, stakes, playoffs, reds, ids_25h2, sig_map, k)
                cards_26[k] = c26
                cards_25h2[k] = c25
                if best_26 is None or c26.log_loss < best_26[1].log_loss:
                    best_26 = (k, c26)
            k_best_26, c_best_26 = best_26
            _, d26, t26 = paired(c_best_26, base_26)
            # 2-fold OOS: pick best k on 25H2 -> score on 26; pick best k on 26 -> score on 25H2
            k_from_25 = min(grid, key=lambda k: cards_25h2[k].log_loss)
            _, oos_d26, oos_t26 = paired(cards_26[k_from_25], base_26)
            _, oos_d25, oos_t25 = paired(cards_25h2[k_best_26], restrict(shipped, ids_25h2, "base25"))
            print(
                f"  {metric:10s} ({mode:5s}): best26 k={k_best_26:5.1f} (EloSD={k_best_26*sd:4.1f}) "
                f"Δ26={d26:+.5f} (t={t26:+.2f}) | OOS(fit25->26 k={k_from_25:4.0f}): Δ={oos_d26:+.5f} (t={oos_t26:+.2f}) "
                f"| OOS(fit26->25): Δ={oos_d25:+.5f} (t={oos_t25:+.2f})"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
