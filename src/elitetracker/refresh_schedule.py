"""When the scheduled refresh runs: booked one run ahead, from the fixtures.

cron-job.org starts `refresh.yml` (docs/operations.md, "Starting the refresh on time"). Instead of a fixed
15-minute ping, every run books the next one: the earliest moment the data can change, and never more than
MAX_GAP ahead. Off-season and on days without matches that is about four runs a day; around a match, more:

    kick-off -120      the referee, a moved kick-off
    -60 -45 -30 -15    the confirmed XIs (none for a match whose XI is already stored)
    -5                 the last chance: fotmob's XI where PitchAPI has none (refresh.update_fotmob_xis)
    +100               the run that polls about once a minute until the result is in (to +150)
    +5 h               the xG revision (the later one, +26 h, is picked up by the six-hourly runs)
    06:02, 18:02 UTC   every league's fixtures fetched whatever is due (refresh._fixture_check_due)
    New Year, Oslo     the site moves on to the new season (pipeline.current_season; refresh.yml starts the deploy)

A match PitchAPI marks postponed, abandoned or the like is neither polled nor booked for. Only Eliteserien is
polled; OBOS-ligaen (fotmob alone) is asked about at +114, +117, +120 and +130, then hourly
(refresh.OBOS_PROBES), and those minutes are booked too.

    python -m elitetracker.refresh_schedule poll   # exit 0 while a match is in its full-time window
    python -m elitetracker.refresh_schedule book   # point the cron-job.org job at the next run

`book` needs CRONJOB_API_KEY and CRONJOB_JOB_ID (repository secrets); without them it says so and does
nothing. The API allows 100 requests a day on a default account; a run makes one. If working out the next
run fails, it books one an hour on rather than none. GitHub's own daily cron in refresh.yml, and a second
cron-job.org job on a fixed schedule (docs/operations.md), restart the chain if a booking is ever lost.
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
from elitetracker.pipeline import NORMALIZED_DIR, OSLO, current_season, load_matches
from elitetracker.refresh import KICKOFF_GRACE, STALE_AFTER, STALE_CHECK_HOURS, _off_ids, _probe_minutes
from elitetracker.sources.europe import EUROPE_PATH, PROBES as EUROPE_PROBES, load_europe, open_kickoffs
from elitetracker.sources import europe_qualifying as quali
from elitetracker.sources import pitchapi
from elitetracker.sources.fotmob import MATCH_HOURS, REFETCH_HOURS

LEAGUES = ("eliteserien", "obosligaen")
MAX_GAP = timedelta(hours=6)            # the longest a booking looks ahead
MIN_GAP = timedelta(minutes=2)          # never book a moment cron-job.org may already have passed
BEFORE = (120, 60, 45, 30, 15, 5)       # minutes before kick-off
XI_FROM = 60                            # from here on the runs are for the XIs, skipped once one is stored
POLL_UNTIL = timedelta(minutes=150)     # the full-time window ends here; later an overdue result is asked hourly
LATE_STEP = timedelta(hours=1)
FALLBACK = timedelta(hours=1)           # booked when working out the next run fails
API = "https://api.cron-job.org"


def _kickoff(match: Match) -> datetime | None:
    if not match.kickoff_utc:
        return None
    return datetime.fromisoformat(match.kickoff_utc.replace("Z", "+00:00"))


def polling_due(matches: Iterable[Match], now: datetime, off: Iterable[str] = ()) -> bool:
    """A match without a result is in its full-time window (KICKOFF_GRACE to POLL_UNTIL after kick-off)
    and not marked postponed or the like (`off`)."""
    off = set(off)
    for match in matches:
        kickoff = _kickoff(match)
        if (kickoff is not None and not match.played and match.match_id not in off
                and KICKOFF_GRACE <= now - kickoff <= POLL_UNTIL):
            return True
    return False


def _fixture_checks(now: datetime) -> list[datetime]:
    day = now.replace(minute=2, second=0, microsecond=0)
    return [day.replace(hour=h) + timedelta(days=d) for d in (0, 1) for h in STALE_CHECK_HOURS]


def next_run(matches: Iterable[Match], now: datetime, confirmed: Iterable[str] = (),
             off: Iterable[str] = (), obos: Iterable[Match] = (), europe: Iterable[datetime] = ()) -> datetime:
    """The next moment a refresh is needed, at most MAX_GAP ahead and at least MIN_GAP, to the minute.
    `matches`: Eliteserien's; `confirmed`: matches whose XIs are stored; `off`: matches PitchAPI marks
    postponed or the like; `obos`: OBOS-ligaen's, which are not polled but asked about at fixed minutes after
    kick-off (refresh.OBOS_PROBES, then hourly), one fotmob page each; `europe`: the kick-offs of the clubs'
    European matches without a result, asked about at europe.PROBES minutes, then hourly."""
    confirmed, off = set(confirmed), set(off)
    earliest = now + MIN_GAP
    wanted = [now + MAX_GAP, *_fixture_checks(now), datetime(now.astimezone(OSLO).year + 1, 1, 1, tzinfo=OSLO).astimezone(timezone.utc)]
    for kickoff in europe:
        wanted += [kickoff + timedelta(minutes=m) for m in EUROPE_PROBES]
        if timedelta(minutes=EUROPE_PROBES[-1]) <= now - kickoff < STALE_AFTER:
            wanted.append(now + LATE_STEP)
    for match in obos:
        kickoff = _kickoff(match)
        if kickoff is not None and not match.played:
            wanted += [kickoff + timedelta(minutes=m) for m in _probe_minutes()]
    for match in matches:
        kickoff = _kickoff(match)
        if kickoff is None or match.match_id in off:
            continue
        since = now - kickoff
        if match.played:
            final = kickoff + timedelta(hours=MATCH_HOURS)
            wanted.append(final + timedelta(hours=REFETCH_HOURS[0]))               # the first xG revision
        elif since < timedelta(0):
            wanted += [kickoff - timedelta(minutes=m) for m in BEFORE
                       if m > XI_FROM or match.match_id not in confirmed]
            wanted.append(kickoff + KICKOFF_GRACE)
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
    # enabled: a job cron-job.org switched off after failed runs is switched on again with the booking
    body = json.dumps({"job": {"enabled": True, "schedule": schedule_for(moment)}}).encode("utf-8")
    request = urllib.request.Request(f"{API}/jobs/{job_id}", data=body, method="PATCH",
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json"})
    if send is not None:
        send(request)
        return
    with urllib.request.urlopen(request, timeout=30) as reply:
        reply.read()


def current_matches(slug: str = "eliteserien") -> list[Match]:
    path = NORMALIZED_DIR / f"{slug}_{current_season(NORMALIZED_DIR)}_matches.json"
    return load_matches(path) if path.exists() else []


def stored_xis() -> set[str]:
    return set(pitchapi.load_lineups(NORMALIZED_DIR.parent / pitchapi.CONFIRMED_LINEUPS_PATH.name)["matches"])


def off_matches(matches: list[Match], now: datetime) -> set[str]:
    """The overdue Eliteserien matches PitchAPI marks postponed or the like: one request, made only when a
    match is overdue (OBOS has no PitchAPI; a postponed OBOS match is asked about hourly until STALE_AFTER)."""
    overdue = [m for m in matches if not m.played and (k := _kickoff(m)) is not None
               and KICKOFF_GRACE <= now - k < STALE_AFTER]
    key = pitchapi.api_key()
    if not overdue or not key:
        return set()
    try:
        raw = pitchapi.fetch_season_matches(current_season(NORMALIZED_DIR), key=key)
    except pitchapi.FetchError as exc:
        print(f"PitchAPI statuses skipped: {exc}")
        return set()
    return _off_ids(overdue, raw)


def _book_with_retries(moment: datetime, job_id: str, key: str) -> bool:
    for attempt in range(3):
        try:
            book(moment, job_id, key)
            return True
        except OSError as error:                    # URLError, HTTPError (429: the daily quota)
            print(f"booking the next refresh at {moment:%Y-%m-%d %H:%M} UTC failed: {error}", file=sys.stderr)
            if attempt < 2:
                time.sleep(5)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("poll", "book"))
    parser.add_argument("--now", help="override the clock (ISO 8601, for testing)")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if args.action == "poll":
        return 0 if polling_due(current_matches(), now) else 1
    try:
        matches = current_matches()
        moment = next_run(matches, now, confirmed=stored_xis(), off=off_matches(matches, now),
                          obos=current_matches("obosligaen"),
                          europe=[*open_kickoffs(load_europe(NORMALIZED_DIR.parent / EUROPE_PATH.name)),
                                  *quali.open_kickoffs(quali.load_qualifying(NORMALIZED_DIR.parent / quali.QUALIFYING_PATH.name))])
    except Exception as error:                      # whatever went wrong, the chain must not stop here
        moment = (now + FALLBACK).replace(second=0, microsecond=0)
        print(f"working out the next refresh failed ({error!r}); booking {moment:%H:%M} UTC instead", file=sys.stderr)
    key, job_id = os.environ.get("CRONJOB_API_KEY"), os.environ.get("CRONJOB_JOB_ID")
    if not key or not job_id:
        print(f"next refresh wanted at {moment:%Y-%m-%d %H:%M} UTC; not booked (CRONJOB_API_KEY/CRONJOB_JOB_ID unset)")
        return 0
    if not _book_with_retries(moment, job_id, key):
        return 1
    print(f"next refresh booked at {moment:%Y-%m-%d %H:%M} UTC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
