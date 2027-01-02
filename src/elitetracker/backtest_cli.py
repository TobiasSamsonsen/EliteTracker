"""Walk-forward backtest runner over every season we hold.

Used to fit how a gap between two ratings is read (home advantage) and how it blends with the goals model
by log loss rather than by eyeballing one season. How the ratings learn is `model/europe_rating.py`'s, chosen on leagues all over Europe. The harness itself lives in
`model.backtest`; this is just the driver that loads the corpus, sweeps a grid
of `EloConfig` values, and reports each against the current defaults.

Run:

    python -m elitetracker.backtest_cli
    python -m elitetracker.backtest_cli --home-min 55 --home-max 95 --home-step 10
    python -m elitetracker.backtest_cli --blend --split-season 2023
    python -m elitetracker.backtest_cli --market --score-from 2016
    python -m elitetracker.backtest_cli --calibration public/data/calibration.json

The grid is exhaustive and deterministic; no randomness enters the scoring.
The --blend flag runs a forward-split sweep of the blend_gamma parameter:
fit on [score_from, split_season), test on [split_season, ...]. --market
scores the shipped odds against the closing line (proportional, power and
Shin de-vigging) and stakes quarter Kelly on them; --calibration writes the
Explore view's calibration file (build_site writes the same one).
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from elitetracker.model.backtest import Scorecard, compare, paired, walk_forward
from elitetracker.model.elo import EloConfig
from elitetracker.pipeline import europe_events, load_slices, market_values, red_table, seed_ratings, shot_count_table, shot_table, stakes_table, threat_table, touches_table


def _frange(start: float, stop: float, step: float) -> list[float]:
    return [round(start + i * step, 6) for i in range(int((stop - start) / step + 1e-9) + 1)]


def _blend_forward_split(slices, seeds, shots, score_from, split_season, gamma_values, top):
    """Forward-split sweep of blend_gamma: fit on first half, test on second."""
    from elitetracker.model.attack_defence import ADConfig, AttackDefence
    from elitetracker.model.pricing import match_odds
    from elitetracker.model.probabilities import outcome_of
    from elitetracker.normalize.matches import Match

    dates = {m.match_id: m.date for s in slices for m in s.matches}

    # Elo-only card for all matches (the baseline to blend against).
    stakes = stakes_table()
    elo_card = walk_forward(slices, seeds, EloConfig(), score_from_season=score_from,
                            name="elo", shots=shots, touches=touches_table(), league="eliteserien", stakes=stakes, europe=europe_events())

    # Replay AD over the full corpus once per gamma value.
    cards = []
    for gamma in gamma_values:
        ad_config = replace(ADConfig(), blend_gamma=gamma)
        ad = AttackDefence.from_slices(slices, ad_config, shots=shots, values=market_values(), reds=red_table(),
                                       threat=threat_table(), counts=shot_count_table(), europe=europe_events())
        card = Scorecard(name=f"g={gamma:.2f}")
        for match in sorted((m for s in slices for m in s.matches if m.played), key=Match.sort_key):
            if match.match_id not in elo_card.predictions:
                continue
            blended = match_odds(elo_card.predictions[match.match_id][0], ad, match,
                                 stakes=stakes.get(match.match_id, 0.0)).odds
            card.observe(blended, outcome_of(match), match.match_id)
            ad.observe(match)

        # Split into train/test by season.
        train = Scorecard(name=f"g={gamma:.2f} train")
        test = Scorecard(name=f"g={gamma:.2f} test")
        for match_id, (probs, outcome) in card.predictions.items():
            # Find the season this match belongs to.
            season = int(dates[match_id][:4]) if match_id in dates else 0
            target = train if season < split_season else test
            target.observe(probs, outcome, match_id)
        cards.append((gamma, train, test))

    # Report.
    elo_split = Scorecard(name="elo test")
    for match_id, (probs, outcome) in elo_card.predictions.items():
        season = int(dates[match_id][:4]) if match_id in dates else 0
        if season >= split_season:
            elo_split.observe(probs, outcome, match_id)

    print(f"Forward split: fit on <{split_season}, test on {split_season}+\n")
    print(f"{'config':<20} {'train ll':>10} {'test ll':>10} {'vs elo':>10} {'t':>8}")
    print("-" * 62)
    for gamma, train, test in cards:
        _, mean, t = paired(test, elo_split)
        better = "better" if mean < 0 else "worse"
        print(f"g={gamma:<17} {train.log_loss:>10.5f} {test.log_loss:>10.5f} {mean:>+10.5f} {t:>+7.2f}  {better}")

    best = min(cards, key=lambda c: c[2].log_loss)
    print(f"\nbest: g={best[0]:.2f}  test_log_loss={best[2].log_loss:.5f}  (elo baseline {elo_split.log_loss:.5f})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--score-from", type=int, default=2022,
                        help="first season scored (earlier seasons warm up the ratings)")
    parser.add_argument("--home-min", type=float, default=50.0)
    parser.add_argument("--home-max", type=float, default=100.0)
    parser.add_argument("--home-step", type=float, default=5.0)
    parser.add_argument("--beta-min", type=float, default=-0.5,
                        help="home_advantage_beta minimum (0.0 = constant)")
    parser.add_argument("--beta-max", type=float, default=0.5)
    parser.add_argument("--beta-step", type=float, default=0.1)
    parser.add_argument("--top", type=int, default=10, help="how many configs to show")
    # Forward-split blend sweep mode.
    parser.add_argument("--blend", action="store_true",
                        help="run forward-split sweep of blend_gamma instead of the Elo grid")
    parser.add_argument("--split-season", type=int, default=2023,
                        help="season boundary for the forward split")
    parser.add_argument("--gamma-min", type=float, default=0.0)
    parser.add_argument("--gamma-max", type=float, default=1.0)
    parser.add_argument("--gamma-step", type=float, default=0.1)
    parser.add_argument("--market", action="store_true",
                        help="the shipped odds against the de-vigged closing line, plus quarter-Kelly staking")
    parser.add_argument("--calibration", type=Path, metavar="PATH",
                        help="write the Explore view's match-odds calibration JSON (scored from 2016) to PATH")
    args = parser.parse_args(argv)

    if args.market or args.calibration:
        from elitetracker.research import calibration_payload, market_comparison
        if args.calibration:
            args.calibration.write_text(json.dumps(calibration_payload(), ensure_ascii=False), encoding="utf-8")
            print(f"wrote {args.calibration}")
            return 0
        return market_comparison(args.score_from)

    slices = load_slices()
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings().items()}
    shots = shot_table()

    if args.blend:
        gammas = _frange(args.gamma_min, args.gamma_max, args.gamma_step)
        return _blend_forward_split(slices, seeds, shots, args.score_from,
                                    args.split_season, gammas, args.top)

    card = lambda config, name: walk_forward(slices, seeds, config, score_from_season=args.score_from, name=name, league="eliteserien",
                                             shots=shots, touches=touches_table(), stakes=stakes_table(), europe=europe_events())
    cards = [card(EloConfig(), "base")]
    for home in _frange(args.home_min, args.home_max, args.home_step):
        for beta in _frange(args.beta_min, args.beta_max, args.beta_step):
            cards.append(card(EloConfig(home_advantage=home, home_advantage_beta=beta), f"ha={home:.0f} b={beta:.2f}"))

    shown = sorted(cards, key=lambda card: card.log_loss)[: max(1, args.top)]
    print(f"Scored from season {args.score_from}  |  {len(cards) - 1} configs + baseline\n")
    print(compare(shown, baseline="base"))
    best = min(cards, key=lambda card: card.log_loss)
    if best.name != "base":
        print(f"\nbest: {best.name}  log_loss={best.log_loss:.5f}  (baseline {cards[0].log_loss:.5f})")
    else:
        print("\nbaseline is best; no grid config beat the current defaults.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
