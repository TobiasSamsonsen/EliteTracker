"""When the scheduled refresh runs: booked one run ahead, from the fixtures.

cron-job.org starts `refresh.yml` (docs/operations.md, "Starting the refresh on time"). Instead of a fixed
15-minute ping, every run books the next one: the earliest moment the data can change (a lineup named, a
result due, an xG revision), and never more than MAX_GAP ahead, so a moved fixture or a new calendar is seen
within hours. Off-season and on days without matches that is a few runs a day; around a match, more.

Near full time the run itself polls (`poll`): `refresh.yml` repeats the refresh about once a minute while a
match is in its full-time window, pushing each result as it lands.

    python -m elitetracker.refresh_schedule poll   # exit 0 while a match is in its full-time window
    python -m elitetracker.refresh_schedule book   # point the cron-job.org job at the next run

`book` needs CRONJOB_API_KEY and CRONJOB_JOB_ID (repository secrets); without them it says so and does
nothing. The API allows 100 requests a day on a default account; a run makes one. GitHub's own daily cron
in refresh.yml, and a second cron-job.org job on a fixed three-hour schedule (docs/operations.md),
restart the chain if a booking is ever lost.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable

from elitetracker.normalize.matches import Match
from elitetracker.pipeline import NORMALIZED_DIR, current_season, load_matches
from elitetracker.refresh import KICKOFF_GRACE, STALE_AFTER
from elitetracker.sources.fotmob import MATCH_HOURS, REFETCH_HOURS

LEAGUES = ("eliteserien", "obosligaen")
MAX_GAP = timedelta(hours=6)            # the longest a booking looks ahead
MIN_GAP = timedelta(minutes=2)          # never book a moment cron-job.org may already have passed
STEP = timedelta(minutes=15)            # the cadence before kick-off (lineups) and for an overdue result
BEFORE = timedelta(minutes=120)         # the first run before kick-off: referee, then the confirmed XIs
POLL_UNTIL = timedelta(minutes=150)     # the full-time window ends here; later an overdue result is asked hourly
LATE_STEP = timedelta(hours=1)
API = "https://api.cron-job.org"


def _kickoff(match: Match) -> datetime | None:
    if not match.kickoff_utc:
        return None
    return datetime.fromisoformat(match.kickoff_utc.replace("Z", "+00:00"))


def polling_due(matches: Iterable[Match], now: datetime) -> bool:
    """A match without a result is in its full-time window (KICKOFF_GRACE to POLL_UNTIL after kick-off)."""
    for match in matches:
        kickoff = _kickoff(match)
        if kickoff is not None and not match.played and KICKOFF_GRACE <= now - kickoff <= POLL_UNTIL:
            return True
    return False


def next_run(matches: Iterable[Match], now: datetime) -> datetime:
    """The next moment a refresh is needed, at most MAX_GAP ahead and at least MIN_GAP, to the minute."""
    earliest = now + MIN_GAP
    wanted = [now + MAX_GAP]
    for match in matches:
        kickoff = _kickoff(match)
        if kickoff is None:
            continue
        since = now - kickoff
        if match.played:
            final = kickoff + timedelta(hours=MATCH_HOURS)
            wanted += [final + timedelta(hours=h) for h in REFETCH_HOURS]           # the xG revisions
        elif since < -BEFORE:
            wanted.append(kickoff - BEFORE)
        elif since < timedelta(0):
            wanted.append(min(now + STEP, kickoff))                                 # referee, confirmed XIs
        elif since < KICKOFF_GRACE:
            wanted.append(kickoff + KICKOFF_GRACE)                                  # the run that polls
        elif since <= POLL_UNTIL:
            wanted.append(earliest)                                                 # keep polling
        elif since < STALE_AFTER:
            wanted.append(now + LATE_STEP)                                          # overdue, maybe put off
    future = [moment for moment in wanted if moment >= earliest]
    chosen = min(future) if future else earliest
    if chosen.second or chosen.microsecond:                                        # cron-job.org books minutes
        chosen = chosen.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return chosen


def schedule_for(moment: datetime) -> dict:
    """A cron-job.org schedule that fires once at `moment` (UTC). It would recur on that date a year
    later, but the run it starts books the next one first."""
    moment = moment.astimezone(timezone.utc)
    return {"timezone": "UTC", "expiresAt": 0, "months": [moment.month], "mdays": [moment.day],
            "hours": [moment.hour], "minutes": [moment.minute], "wdays": [-1]}


def book(moment: datetime, job_id: str, key: str,
         send: Callable[[urllib.request.Request], object] | None = None) -> None:
    body = json.dumps({"job": {"schedule": schedule_for(moment)}}).encode("utf-8")
    request = urllib.request.Request(f"{API}/jobs/{job_id}", data=body, method="PATCH",
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json"})
    if send is not None:
        send(request)
        return
    with urllib.request.urlopen(request, timeout=30) as reply:
        reply.read()


def current_matches() -> list[Match]:
    season = current_season(NORMALIZED_DIR)
    found: list[Match] = []
    for slug in LEAGUES:
        path = NORMALIZED_DIR / f"{slug}_{season}_matches.json"
        if path.exists():
            found += load_matches(path)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("poll", "book"))
    parser.add_argument("--now", help="override the clock (ISO 8601, for testing)")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    matches = current_matches()
    if args.action == "poll":
        return 0 if polling_due(matches, now) else 1
    moment = next_run(matches, now)
    key, job_id = os.environ.get("CRONJOB_API_KEY"), os.environ.get("CRONJOB_JOB_ID")
    if not key or not job_id:
        print(f"next refresh wanted at {moment:%Y-%m-%d %H:%M} UTC; not booked (CRONJOB_API_KEY/CRONJOB_JOB_ID unset)")
        return 0
    for attempt in range(3):
        try:
            book(moment, job_id, key)
            break
        except OSError as error:                    # URLError, HTTPError (429: the daily quota)
            print(f"booking the next refresh at {moment:%Y-%m-%d %H:%M} UTC failed: {error}", file=sys.stderr)
            if attempt == 2:
                return 1
            time.sleep(5)
    print(f"next refresh booked at {moment:%Y-%m-%d %H:%M} UTC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
