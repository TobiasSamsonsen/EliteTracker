"""When the Predict job runs: booked one run ahead, from the fixtures, as refresh_schedule.py does for the refresh.

cron-job.org starts `predict.yml` (docs/operations.md, "Starting the refresh on time"). Each live run it starts
books the next one:

    kick-off -5     the last odds before kick-off, and the crowd for the shadow test
    kick-off +1     the reveal: the model's odds and the crowd's picks
    otherwise       an hour on from a week before a season's first match (when its first round opens and
                    players make their leagues) until it is over, three hours on outside that

Scores follow the results without a booking: the deploy a refresh leads to starts the job.

    python -m elitetracker.predict.schedule

It needs CRONJOB_API_KEY and CRONJOB_PREDICT_JOB_ID (repository secrets); without them it says so, books
nothing, and the job keeps the schedule it has at cron-job.org.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Sequence

from elitetracker.normalize.matches import Match
from elitetracker.pipeline import NORMALIZED_DIR, current_season, load_matches
from elitetracker.predict.sync import LEAGUES, OPENS_BEFORE, kickoff_of
from elitetracker.refresh_schedule import FALLBACK, MIN_GAP, _book_with_retries

BEFORE = timedelta(minutes=5)
AFTER = timedelta(minutes=1)
SEASON_GAP = timedelta(hours=1)
QUIET_GAP = timedelta(hours=3)
SEASON_ENDS = timedelta(days=1)     # after the last kick-off


def next_run(seasons: Sequence[Sequence[Match]], now: datetime) -> datetime:
    """The next moment the job is needed, at least MIN_GAP ahead, to the minute. `seasons`: each season's matches."""
    earliest = now + MIN_GAP
    gap, wanted = QUIET_GAP, []
    for matches in seasons:
        kickoffs = [kickoff for match in matches if (kickoff := kickoff_of(match)) is not None]
        if kickoffs and min(kickoffs) - OPENS_BEFORE <= now <= max(kickoffs) + SEASON_ENDS:
            gap = SEASON_GAP
        for match in matches:
            if not match.played and (kickoff := kickoff_of(match)) is not None:
                # One that is nearly here is put off by a minute, not dropped.
                wanted += [max(moment, earliest) for moment in (kickoff - BEFORE, kickoff + AFTER) if moment > now]
    chosen = min([now + gap, *wanted])
    if chosen.second or chosen.microsecond:                                        # cron-job.org books minutes
        chosen = chosen.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return chosen


def fixtures() -> list[list[Match]]:
    """The matches of the season being played and, once they are out, of the next."""
    season = current_season(NORMALIZED_DIR)
    return [[match for slug in LEAGUES if (path := NORMALIZED_DIR / f"{slug}_{year}_matches.json").exists()
             for match in load_matches(path)] for year in (season, season + 1)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--now", help="override the clock (ISO 8601, for testing)")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        moment = next_run(fixtures(), now)
    except Exception as error:                      # whatever went wrong, the chain must not stop here
        moment = (now + FALLBACK).replace(second=0, microsecond=0)
        print(f"working out the next Predict run failed ({error!r}); booking {moment:%H:%M} UTC instead", file=sys.stderr)
    key, job_id = os.environ.get("CRONJOB_API_KEY"), os.environ.get("CRONJOB_PREDICT_JOB_ID")
    if not key or not job_id:
        print(f"next Predict run wanted at {moment:%Y-%m-%d %H:%M} UTC; not booked (CRONJOB_API_KEY/CRONJOB_PREDICT_JOB_ID unset)")
        return 0
    if not _book_with_retries(moment, job_id, key):
        return 1
    print(f"next Predict run booked at {moment:%Y-%m-%d %H:%M} UTC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
