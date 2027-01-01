"""Match odds: how one match is priced, wherever the model prices one.

The published fixtures, the season simulation (and its play-offs) and the
walk-forward backtest all price a match the same way, in this order:

1. The Elo side: the home side's rating plus the prediction-time terms the
   ratings never carry -- the surface edge (Eliteserien only,
   `normalize.surfaces`) and the table stakes (STAKES_ELO per unit of
   P_home - P_away, `model.stakes`) -- into the Elo odds
   (`model.probabilities`). Their `rating_gap` is the gap every
   gap-dependent term below reads.
2. The goals side: the attack/defence rates at that gap (`home_beta`), with
   the stakes on the goals (STAKES_GOALS), into the score grid. Between the
   two the clubs' share of the play lately (`with_box_share`, v10.0): it
   reads the goal difference both sides have come to so far and moves both.
3. The blend: the Elo odds and the grid's own, geometrically, at the gap's
   weight on Elo (`blend_gamma`).
4. The scorelines: who wins from the blend, how many goals from a second
   grid, the match's level stretched by `total_spread` instead of `spread`
   (`attack_defence.scoreline_rates`, elo-v19.1). The odds never read it.

`elo_odds` is step 1 alone, for the Elo-only scorecard and for callers that
price the goals side later; `match_odds` takes those odds through steps 2
and 3. The season simulation builds its grids as arrays, so it takes step 2's
ingredients, `goal_rates` and `blend_weight`, and does the rest itself
(`simulation.season._fixtures`).
"""

from __future__ import annotations

from dataclasses import dataclass

from elitetracker.model import box_share
from elitetracker.model.attack_defence import (
    OUTCOME_BLEND, AttackDefence, blend_outcomes, gap_blend_weight, score_grid, scoreline_rates, top_scorelines,
)
from elitetracker.model.career import team_ids
from elitetracker.model.elo import EloConfig
from elitetracker.model.probabilities import MatchProbabilities, _draw_model_probabilities, match_probabilities
from elitetracker.model.stakes import STAKES_ELO, STAKES_GOALS
from elitetracker.normalize.matches import Match
from elitetracker.normalize.surfaces import surface_edge

# The surface edge is measured on Eliteserien only.
SURFACE_LEAGUE = "eliteserien"


@dataclass(frozen=True)
class Priced:
    """A match's published odds and its scoreline grid (`scoreline_rates`:
    not the grid the odds were blended from, whose totals are stretched by
    `spread`)."""

    odds: MatchProbabilities
    grid: list[list[float]]
    box_elo: float = 0.0  # the rating points the box share moved the odds by, the home side's way

    def scorelines(self, n: int = 5) -> list[tuple[tuple[int, int], float]]:
        """The most likely scorelines: who wins from the odds, how many from the grid."""
        return top_scorelines(self.grid, self.odds, n)


def elo_odds(match: Match, home_rating: float, away_rating: float, config: EloConfig,
             league: str = "", stakes: float = 0.0) -> MatchProbabilities:
    """The Elo odds for `match` at these ratings. `league` is the division it
    is played in (the surface edge applies in SURFACE_LEAGUE); `stakes` is
    P_home - P_away in the run-in (`model.stakes`), 0 outside it."""
    home, away = team_ids(match)
    edge = surface_edge(home, away, match.date) if league == SURFACE_LEAGUE else 0.0
    return match_probabilities(home_rating + (edge + STAKES_ELO * stakes), away_rating, config)


def goal_rates(odds: list[MatchProbabilities], ad: AttackDefence, match: Match,
               stakes: list[float], box: list[float] | None = None) -> list[tuple[float, float]]:
    """Each side's expected goals for `match`, for each of `odds` (from
    `elo_odds`) with its `stakes`: at the gap it was priced at. `box`: the
    rating points `with_box_share` moved each by."""
    home, away = team_ids(match)
    return ad.rates_at(home, away, match.date, [(elo.rating_gap, STAKES_GOALS * s + box_share.GOALS_PER_POINT * b)
                                                for elo, s, b in zip(odds, stakes, box or [0.0] * len(odds))])


def with_box_share(odds: list[MatchProbabilities], ad: AttackDefence, match: Match, stakes: list[float],
                   gap: box_share.Gap | None, config: EloConfig) -> tuple[list[MatchProbabilities], list[float]]:
    """`odds` moved by the clubs' box share, and by how many rating points each
    (the home side's way): `gap` is the home side's form less the away side's
    (`box_share.BoxShare.gap`), None where there is none."""
    if gap is None:
        return odds, [0.0] * len(odds)
    points = [
        box_share.points(gap, (1.0 - OUTCOME_BLEND) * (lam - mu)
                         + OUTCOME_BLEND * 400.0 * elo.rating_gap / box_share.POINTS_PER_GOAL)
        for elo, (lam, mu) in zip(odds, goal_rates(odds, ad, match, stakes))]
    return [_draw_model_probabilities(400.0 * elo.rating_gap + p, config) for elo, p in zip(odds, points)], points


def blend_weight(elo: MatchProbabilities, ad: AttackDefence) -> float:
    """The weight on the Elo odds in the blend, at the gap `elo` was priced at."""
    return gap_blend_weight(elo.rating_gap, ad.config.blend_gamma)


def match_odds(elo: MatchProbabilities, ad: AttackDefence, match: Match, stakes: float = 0.0,
               box_gap: box_share.Gap | None = None, config: EloConfig | None = None) -> Priced:
    """The published odds: `elo` (from `elo_odds`, with the same `stakes` and
    `config`), moved by the clubs' box share (`box_gap`), blended with the
    attack/defence score grid."""
    (elo,), box = with_box_share([elo], ad, match, [stakes], box_gap, config or EloConfig())
    (rates,) = goal_rates([elo], ad, match, [stakes], box)
    odds = blend_outcomes(elo, score_grid(*rates, ad.config.rho), weight=blend_weight(elo, ad))
    return Priced(odds, score_grid(*scoreline_rates(*rates, ad.config, elo.rating_gap), ad.config.rho), box[0])
