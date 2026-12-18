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


def test_off_season_waits_the_longest_gap():
    now = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
    assert rs.next_run([match(K - timedelta(days=200), played=True)], now) == now + rs.MAX_GAP


def test_a_matchday_is_booked_two_hours_before_kick_off():
    now = K - timedelta(hours=5)
    assert rs.next_run([match()], now) == K - timedelta(minutes=120)


def test_every_quarter_hour_before_kick_off_then_the_full_time_window():
    assert rs.next_run([match()], K - timedelta(minutes=50)) == K - timedelta(minutes=35)
    assert rs.next_run([match()], K - timedelta(minutes=10)) == K
    assert rs.next_run([match()], K + timedelta(minutes=5)) == K + rs.KICKOFF_GRACE


def test_full_time_window_polls_then_slows_down():
    now = K + timedelta(minutes=118, seconds=20)
    assert rs.polling_due([match()], now)
    assert rs.next_run([match()], now) == K + timedelta(minutes=121)
    late = K + timedelta(hours=4)
    assert not rs.polling_due([match()], late)
    assert rs.next_run([match()], late) == late + rs.LATE_STEP
    assert not rs.polling_due([match(played=True)], now)


def test_the_xg_revisions_are_booked_after_a_result():
    now = K + timedelta(hours=2, minutes=30)
    assert rs.next_run([match(played=True)], now) == K + timedelta(hours=5)
    assert rs.next_run([match(played=True)], K + timedelta(hours=6)) == K + timedelta(hours=12)   # the gap
    assert rs.next_run([match(played=True)], K + timedelta(hours=25)) == K + timedelta(hours=26)


def test_the_earliest_of_several_matches_wins():
    later = match(K + timedelta(hours=3), mid="2")
    assert rs.next_run([match(), later], K - timedelta(hours=3)) == K - timedelta(minutes=120)


def test_book_sends_a_one_off_schedule():
    sent = []
    rs.book(datetime(2027, 4, 4, 17, 40, tzinfo=timezone.utc), "123", "secret", send=sent.append)
    request = sent[0]
    assert request.full_url == "https://api.cron-job.org/jobs/123" and request.get_method() == "PATCH"
    assert request.headers["Authorization"] == "Bearer secret"
    schedule = json.loads(request.data)["job"]["schedule"]
    assert schedule == {"timezone": "UTC", "expiresAt": 0, "months": [4], "mdays": [4], "hours": [17],
                        "minutes": [40], "wdays": [-1]}


def test_book_without_secrets_does_nothing(monkeypatch, capsys):
    monkeypatch.delenv("CRONJOB_API_KEY", raising=False)
    monkeypatch.delenv("CRONJOB_JOB_ID", raising=False)
    monkeypatch.setattr(rs, "current_matches", lambda: [])
    assert rs.main(["book", "--now", "2026-12-20T09:00:00+00:00"]) == 0
    assert "not booked" in capsys.readouterr().out
