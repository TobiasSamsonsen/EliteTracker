"""One season's played matches on the ratings it began with.

The loop is `career.play_season`, the one the careers and the backtest read off too, so the ratings the site serves cannot drift from
the ones the model was measured with.
"""

from __future__ import annotations

from typing import Iterable

from elitetracker.model.career import Ratings, play_season
from elitetracker.model.europe_rating import EuropeanEvent
from elitetracker.normalize.matches import Match


def build_rating_table(
    start: Ratings,
    matches: list[Match],
    *,
    shots: dict[str, tuple[float, ...]] | None = None,
    touches: dict[str, tuple[float, float]] | None = None,
    before: dict[str, tuple[float, float]] | None = None,
    europe: Iterable[EuropeanEvent] = (),
) -> dict[str, float]:
    """Every club's rating after the played ones of `matches`, both divisions' and the play-offs', from `start` (`career.replay`'s `starts`).

    `before`, when given, is filled with each played match's pre-match
    (home, away) ratings by match_id -- the same replay, not a second one.
    `europe`: the clubs' matches in Europe; those of the season's year count.
    """
    for match in matches:
        if match.home_id is None or match.away_id is None:
            raise ValueError(f"match {match.match_id} has no team ids; ratings join on ids, not names")
    state = start.copy()
    ratings = state.points()
    year = min((match.date for match in matches), default="")[:4]
    for match, pair in play_season(state, ratings, [match for match in matches if match.played], shots=shots or {}, touches=touches or {},
                                   europe=[event for event in europe if event.day[:4] == year]):
        if before is not None:
            before[match.match_id] = pair
    return ratings
