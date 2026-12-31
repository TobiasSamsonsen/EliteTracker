"""The refresh books its own next run from the fixtures (refresh_schedule.py)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from elitetracker import refresh_schedule as rs
from elitetracker.normalize.matches import Match

K = datetime(2027, 4, 4, 16, 0, tzinfo=timezone.utc)


def match(kickoff=K, played=False, mid="1"):
    return Match(match_id=mid, date=kickoff.date().isoformat(), time="18:00", home="A", away="B",
                 home_goals=1 if played else None, away_goals=0 if played else None, played=played,
                 kickoff_utc=kickoff.isoformat().replace("+00:00", "Z"), round=1, home_id="a", away_id="b")


def test_off_season_waits_the_longest_gap_or_the_fixture_check():
    now = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
    assert rs.next_run([match(K - timedelta(days=200), played=True)], now) == now + rs.MAX_GAP
    # 06:02 and 18:02 UTC: every league's fixtures are fetched, so a run is booked then
    assert rs.next_run([], datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 20, 18, 2, tzinfo=timezone.utc)
    assert rs.next_run([], datetime(2026, 12, 20, 22, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)


def test_the_runs_before_kick_off():
    kickoff = datetime(2027, 4, 4, 13, 0, tzinfo=timezone.utc)      # clear of the fixture checks
    steps = [rs.next_run([match(kickoff)], kickoff - timedelta(hours=4))]
    while steps[-1] < kickoff:
        steps.append(rs.next_run([match(kickoff)], steps[-1]))
    assert [int((kickoff - s).total_seconds() // 60) for s in steps] == [120, 60, 45, 30, 15, 5, -100]


def test_a_stored_xi_ends_the_lineup_runs():
    kickoff = datetime(2027, 4, 4, 13, 0, tzinfo=timezone.utc)
    assert rs.next_run([match(kickoff)], kickoff - timedelta(minutes=50), confirmed={"1"}) == kickoff + rs.KICKOFF_GRACE


def test_full_time_window_polls_then_slows_down():
    now = K + timedelta(minutes=118, seconds=20)
    assert rs.polling_due([match()], now)
    assert rs.next_run([match()], now) == K + timedelta(minutes=121)
    late = K + timedelta(hours=4)
    assert not rs.polling_due([match()], late)
    assert rs.next_run([match()], late) == late + rs.LATE_STEP
    assert not rs.polling_due([match(played=True)], now)


def test_a_postponed_match_is_neither_polled_nor_booked_for():
    now = K + timedelta(minutes=110)
    assert not rs.polling_due([match()], now, off={"1"})
    assert rs.next_run([match()], now, off={"1"}) == K + timedelta(hours=2, minutes=2)   # 18:02 fixture check


def test_only_the_first_xg_revision_is_booked():
    assert rs.next_run([match(played=True)], K + timedelta(hours=2, minutes=30)) == K + timedelta(hours=5)
    noon = datetime(2027, 4, 4, 9, 0, tzinfo=timezone.utc)
    assert rs.next_run([match(noon, played=True)], noon + timedelta(hours=2, minutes=30)) == noon + timedelta(hours=5)
    assert rs.next_run([match(noon, played=True)], noon + timedelta(hours=6)) == noon + timedelta(hours=9, minutes=2)


def test_book_sends_a_one_off_schedule_and_switches_the_job_on():
    sent = []
    rs.book(datetime(2027, 4, 4, 17, 40, tzinfo=timezone.utc), "123", "secret", send=sent.append)
    request = sent[0]
    assert request.full_url == "https://api.cron-job.org/jobs/123" and request.get_method() == "PATCH"
    assert request.headers["Authorization"] == "Bearer secret"
    job = json.loads(request.data)["job"]
    assert job["enabled"] is True
    assert job["schedule"] == {"timezone": "UTC", "expiresAt": 0, "months": [4], "mdays": [4], "hours": [17],
                               "minutes": [40], "wdays": [-1]}


def test_book_without_secrets_does_nothing(monkeypatch, capsys):
    monkeypatch.delenv("CRONJOB_API_KEY", raising=False)
    monkeypatch.delenv("CRONJOB_JOB_ID", raising=False)
    monkeypatch.setattr(rs, "current_matches", lambda: [])
    monkeypatch.setattr(rs, "stored_xis", lambda: set())
    assert rs.main(["book", "--now", "2026-12-20T09:00:00+00:00"]) == 0
    assert "not booked" in capsys.readouterr().out


def test_a_crash_working_out_the_next_run_still_books_one(monkeypatch):
    def broken():
        raise ValueError("bad file")
    booked = []
    monkeypatch.setenv("CRONJOB_API_KEY", "k")
    monkeypatch.setenv("CRONJOB_JOB_ID", "1")
    monkeypatch.setattr(rs, "current_matches", broken)
    monkeypatch.setattr(rs, "book", lambda moment, job, key: booked.append(moment))
    assert rs.main(["book", "--now", "2026-12-20T09:00:30+00:00"]) == 0
    assert booked == [datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)]


def test_obos_is_booked_at_its_probe_minutes_and_not_polled():
    kickoff = datetime(2027, 4, 4, 13, 0, tzinfo=timezone.utc)
    now = kickoff + timedelta(minutes=101)
    assert rs.next_run([], now, obos=[match(kickoff)]) == kickoff + timedelta(minutes=114)
    assert rs.next_run([], kickoff + timedelta(minutes=121), obos=[match(kickoff)]) == kickoff + timedelta(minutes=130)
    assert rs.next_run([], kickoff - timedelta(hours=3), obos=[match(kickoff)]) == kickoff + timedelta(minutes=114)


def test_a_run_is_booked_for_new_year_in_norway():
    midnight = datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc)
    assert rs.next_run([], datetime(2026, 12, 31, 19, 30, tzinfo=timezone.utc)) == midnight
    assert rs.next_run([], midnight + timedelta(minutes=1)) == datetime(2027, 1, 1, 5, 1, tzinfo=timezone.utc)   # and only once
