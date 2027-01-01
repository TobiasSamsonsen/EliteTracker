"""Walk-forward evaluation of the rating model against real results.

Every match is predicted using only what was known before it kicked off, then
the result is revealed and the model updates. That ordering is the whole point:
a model tuned on results it has already absorbed will always look good.

Scoring uses log loss as the headline (it punishes confident mistakes, which is
what matters for a probability model) with the Brier score, the ranked
probability score and hit rate alongside. RPS treats home/draw/away as ordered,
so a draw is a smaller miss than the wrong winner. Lower is better for all three.

A burn-in period is excluded from scoring so every variant starts from ratings
that have already settled, and none is judged on its first, wildest guesses.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Callable, Iterable

from elitetracker.model.attack_defence import ADConfig, AttackDefence, conditional_scorelines
from elitetracker.model.box_share import Gap
from elitetracker.model.career import SeasonSlice, replay
from elitetracker.model.elo import EloConfig, era_config
from elitetracker.model.europe_rating import EuropeanEvent
from elitetracker.model.pricing import elo_odds, match_odds
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN, MatchProbabilities, outcome_of
from elitetracker.model.scores import brier as brier_score, rps as rps_score
from elitetracker.normalize.matches import Match

# Guards log(0) when a model is certain and wrong.
_FLOOR = 1e-12


def ranked_probability_score(probabilities: MatchProbabilities, outcome: str) -> float:
    """RPS over the ordered outcomes home win < draw < away win: the mean squared
    gap between the predicted and realised cumulative distributions."""
    return rps_score(probabilities.home_win, probabilities.draw, probabilities.away_win, outcome)


@dataclass
class Scorecard:
    name: str = ""
    matches: int = 0
    log_loss_total: float = 0.0
    brier_total: float = 0.0
    rps_total: float = 0.0
    hits: int = 0
    # Reliability: predicted vs realised, bucketed by predicted probability.
    buckets: dict[int, list[float]] = field(default_factory=dict)
    # match_id -> -log p(outcome), so two cards can be compared match by match;
    # the Brier and RPS per match alongside, for `paired(..., metric=...)`.
    losses: dict[str, float] = field(default_factory=dict)
    brier_losses: dict[str, float] = field(default_factory=dict)
    rps_losses: dict[str, float] = field(default_factory=dict)
    # match_id -> (probabilities, outcome), so cards can be blended or restricted.
    predictions: dict[str, tuple[MatchProbabilities, str]] = field(default_factory=dict)

    @property
    def log_loss(self) -> float:
        return self.log_loss_total / self.matches if self.matches else float("nan")

    @property
    def brier(self) -> float:
        return self.brier_total / self.matches if self.matches else float("nan")

    @property
    def rps(self) -> float:
        return self.rps_total / self.matches if self.matches else float("nan")

    @property
    def accuracy(self) -> float:
        return self.hits / self.matches if self.matches else float("nan")

    def observe(self, probabilities: MatchProbabilities, outcome: str, match_id: str = "") -> None:
        predicted = {
            HOME_WIN: probabilities.home_win,
            DRAW: probabilities.draw,
            AWAY_WIN: probabilities.away_win,
        }
        self.matches += 1
        loss = -math.log(max(predicted[outcome], _FLOOR))
        self.log_loss_total += loss
        brier = brier_score(probabilities.home_win, probabilities.draw, probabilities.away_win, outcome)
        rps = ranked_probability_score(probabilities, outcome)
        if match_id:
            self.losses[match_id] = loss
            self.brier_losses[match_id] = brier
            self.rps_losses[match_id] = rps
            self.predictions[match_id] = (probabilities, outcome)
        self.brier_total += brier
        self.rps_total += rps
        if max(predicted, key=predicted.get) == outcome:
            self.hits += 1

        for key, value in predicted.items():
            bucket = min(9, int(value * 10))
            entry = self.buckets.setdefault(bucket, [0.0, 0.0, 0.0])
            entry[0] += value                                  # predicted mass
            entry[1] += 1.0 if key == outcome else 0.0         # realised count
            entry[2] += 1.0                                    # predictions in bucket

    def calibration_error(self) -> float:
        """Count-weighted mean gap between predicted and realised frequency.

        A model can score well on log loss while being systematically over- or
        under-confident; this is the check for that.
        """
        gap = 0.0
        total = 0.0
        for predicted_sum, realised_sum, count in self.buckets.values():
            if not count:
                continue
            gap += abs(predicted_sum - realised_sum)
            total += count
        return gap / total if total else float("nan")

    def summary(self) -> str:
        return (
            f"{self.name:<34} n={self.matches:<5} "
            f"logloss={self.log_loss:.5f}  brier={self.brier:.5f}  rps={self.rps:.5f}  hit={self.accuracy:.4f}  calib={self.calibration_error():.4f}"
        )


def walk_forward(
    slices: list[SeasonSlice],
    seeds: dict[str, float],
    config: EloConfig | None = None,
    *,
    score_from_season: int,
    name: str = "",
    shots: dict[str, tuple[float, ...]] | None = None,
    league: str | None = None,
    config_for: Callable[[str, int], EloConfig] | None = None,
    values: dict[int, dict[str, float]] | None = None,
    stakes: dict[str, float] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> Scorecard:
    """Replay every season in order, scoring only from `score_from_season` on.

    ``playoffs`` (season -> the play-off matches after it, `pipeline.playoff_played`)
    move the ratings as in production (elo-v18.0) but are never scored; so do
    the clubs' matches in Europe (``europe``, `pipeline.europe_events`, v10.0).

    Both divisions share one rating pool and the offseason regression is applied
    per division, exactly as in production (see `career.replay`).

    ``shots`` is an optional mapping of match_id to (home_xg, away_xg, ...)
    from fotmob; when provided and config.xg_alpha > 0, the rating update
    blends the binary result with the xG-implied score (elo-v8).

    ``league`` restricts scoring to matches in that league slug (ratings still
    warm on both divisions).

    ``config_for(league, season)`` picks the Elo config each match is rated and
    predicted with -- the shipped era switch by default (see `elo.era_config`),
    a per-division variant when one is being fitted.

    ``values`` (squad values by season, `pipeline.market_values`) places the
    clubs relegated into OBOS-ligaen as production does (elo-v15.0).

    ``stakes`` (match_id -> P_home - P_away in the run-in,
    `pipeline.stakes_table`) moves each prediction by the table-stakes term
    (`model.stakes`, elo-v16.0); like the surface edge, never the ratings.
    """
    config = config or EloConfig()
    stakes = stakes or {}
    config_for = config_for or (lambda lg, season: era_config(season, config))
    card = Scorecard(name=name)
    match_league = {m.match_id: s.league for s in slices for m in s.matches}
    for season, _, _, matches in replay(slices, seeds, config, shots=shots, config_for=config_for, values=values,
                                        playoffs=playoffs, europe=europe):
        for match, (home_before, away_before) in matches:
            if match.match_id not in match_league:
                continue  # a play-off match: rated, not scored
            match_in = match_league[match.match_id]
            if season >= score_from_season and (league is None or match_in == league):
                card.observe(
                    elo_odds(match, home_before, away_before, config_for(match_in, season), match_in,
                             stakes=stakes.get(match.match_id, 0.0)),
                    outcome_of(match), match.match_id,
                )
    return card


def shipped_cards(
    slices: list[SeasonSlice],
    seeds: dict[str, float],
    *,
    score_from_season: int,
    shots: dict[str, tuple[float, ...]] | None = None,
    values: dict[int, dict[str, float]] | None = None,
    league: str | None = None,
    scorelines: dict[tuple[int, int], list[float]] | None = None,
    scoreline_ids: set[str] | None = None,
    stakes: dict[str, float] | None = None,
    playoffs: dict[int, list[Match]] | None = None,
    goals: dict[str, tuple[float, float]] | None = None,
    reds: dict[str, float] | None = None,
    threat: dict[str, tuple[float, float]] | None = None,
    counts: dict[str, tuple[int, int]] | None = None,
    box_gaps: dict[str, Gap] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> tuple[Scorecard, Scorecard]:
    """Elo alone and the odds the site shows (Elo blended with the
    attack/defence grid), walk-forward on the same matches.

    `scorelines`, when given, collects per scoreline (goals capped at
    SCORELINE_CAP a side, "4" meaning 4 or more) [the summed predicted chance,
    the times it happened] over the scored matches (or `scoreline_ids` when
    given): the site's scoreline model (`conditional_scorelines`) against the
    results. `stakes` as in `walk_forward`, in both models; `playoffs` in Elo
    only, as in production. `box_gaps` (`pipeline.box_gap_table`) in the shown odds only; `europe` as in `walk_forward`, in both."""
    stakes = stakes or {}
    box_gaps = box_gaps or {}
    elo = walk_forward(slices, seeds, EloConfig(), score_from_season=score_from_season, name="elo",
                       shots=shots, league=league, values=values, stakes=stakes, playoffs=playoffs, europe=europe)
    shipped = Scorecard(name="elo + attack/defence")
    ad = AttackDefence.from_slices(slices, ADConfig(), shots=shots, values=values, reds=reds, threat=threat, counts=counts,
                                   europe=europe)
    for match in sorted((m for s in slices for m in s.matches if m.played), key=Match.sort_key):
        if match.match_id in elo.predictions:
            priced = match_odds(elo.predictions[match.match_id][0], ad, match, stakes=stakes.get(match.match_id, 0.0),
                                box_gap=box_gaps.get(match.match_id))
            shipped.observe(priced.odds, outcome_of(match), match.match_id)
            if goals is not None:
                goals[match.match_id] = (
                    sum(i * p for i, row in enumerate(priced.grid) for p in row),
                    sum(j * p for row in priced.grid for j, p in enumerate(row)),
                )
            if scorelines is not None and (scoreline_ids is None or match.match_id in scoreline_ids):
                for (i, j), chance in conditional_scorelines(priced.grid, priced.odds).items():
                    scorelines.setdefault((min(i, SCORELINE_CAP), min(j, SCORELINE_CAP)), [0.0, 0])[0] += chance
                happened = (min(match.home_goals, SCORELINE_CAP), min(match.away_goals, SCORELINE_CAP))
                scorelines.setdefault(happened, [0.0, 0])[1] += 1
        ad.observe(match)
    return elo, shipped


# Goals per side beyond which scorelines are pooled in the scoreline check.
SCORELINE_CAP = 4


def reliability(card: Scorecard, bins: int = 10) -> dict[str, list[dict[str, float]]]:
    """Predicted against realised frequency, per outcome and pooled, in equal
    bins of predicted probability; empty bins are left out."""
    out: dict[str, list[dict[str, float]]] = {}
    for key in (HOME_WIN, DRAW, AWAY_WIN, "all"):
        cells = [[0, 0.0, 0.0] for _ in range(bins)]
        for probabilities, outcome in card.predictions.values():
            for name in ((HOME_WIN, DRAW, AWAY_WIN) if key == "all" else (key,)):
                p = probabilities.of(name)
                cell = cells[min(bins - 1, int(p * bins))]
                cell[0] += 1
                cell[1] += p
                cell[2] += 1.0 if outcome == name else 0.0
        out[key] = [
            {"lo": i / bins, "hi": (i + 1) / bins, "n": n, "predicted": round(p / n, 4), "observed": round(o / n, 4)}
            for i, (n, p, o) in enumerate(cells) if n
        ]
    return out


def restrict(card: Scorecard, keep: set[str], name: str | None = None) -> Scorecard:
    """The same predictions, scored only on `keep`."""
    out = Scorecard(name=name or card.name)
    for match_id, (probabilities, outcome) in card.predictions.items():
        if match_id in keep:
            out.observe(probabilities, outcome, match_id)
    return out


def paired(a: Scorecard, b: Scorecard, metric: str = "log_loss") -> tuple[int, float, float]:
    """(n, mean of a-b per-match loss, t-stat) over the matches both scored.

    `metric` is "log_loss", "brier" or "rps". Negative means `a` is better. For
    the ship rule (|t| >= 2, or the out-of-sample rule for one-knob changes)
    see PROJECT_STATUS.md, "elo-v12.0".
    """
    pick = {"log_loss": "losses", "brier": "brier_losses", "rps": "rps_losses"}[metric]
    first, second = getattr(a, pick), getattr(b, pick)
    ids = first.keys() & second.keys()
    diffs = [first[i] - second[i] for i in ids]
    n = len(diffs)
    if n < 2:
        return n, float("nan"), float("nan")
    mean = statistics.fmean(diffs)
    sd = statistics.stdev(diffs)
    return n, mean, mean / (sd / math.sqrt(n)) if sd else float("inf")


def compare(cards: Iterable[Scorecard], baseline: str | None = None) -> str:
    """Table of results, with the change against a named baseline."""
    cards = list(cards)
    reference = next((card for card in cards if card.name == baseline), None)
    lines = []
    for card in cards:
        line = card.summary()
        if reference is not None and card is not reference:
            delta = card.log_loss - reference.log_loss
            better = "better" if delta < 0 else "worse"
            line += f"   [{delta:+.5f} log loss, {better}]"
        lines.append(line)
    return "\n".join(lines)
