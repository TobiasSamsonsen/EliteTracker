"""The Predict job books its own next run from the fixtures (predict/schedule.py)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from elitetracker.normalize.matches import Match
from elitetracker.predict import schedule

K = datetime(2027, 4, 4, 16, 0, tzinfo=timezone.utc)


def match(kickoff=K, played=False):
    return Match(match_id="1", date=kickoff.date().isoformat(), time="18:00", home="A", away="B",
                 home_goals=1 if played else None, away_goals=0 if played else None, played=played,
                 kickoff_utc=kickoff.isoformat().replace("+00:00", "Z"), round=1, home_id="a", away_id="b")


def test_the_runs_around_a_kick_off():
    steps = [schedule.next_run([[match()]], K - timedelta(minutes=100))]
    while steps[-1] <= K:
        steps.append(schedule.next_run([[match()]], steps[-1] + timedelta(seconds=40)))     # a run takes a little while
    assert [int((step - K).total_seconds() // 60) for step in steps] == [-40, -5, 1]


def test_a_kick_off_about_to_come_is_put_off_a_little_not_dropped():
    now = K - timedelta(seconds=30)
    assert schedule.next_run([[match()]], now) == K + timedelta(minutes=2)


def test_hourly_from_the_week_before_the_season_and_every_three_hours_outside_it():
    hour, quiet = timedelta(hours=1), timedelta(hours=3)
    last = match(K + timedelta(days=200))
    for now, gap in ((K - timedelta(days=8), quiet), (K - timedelta(days=6), hour), (K + timedelta(days=100), hour),
                     (K + timedelta(days=202), quiet)):
        assert schedule.next_run([[], [match(played=True), last]], now) == now + gap
    assert schedule.next_run([], K) == K + quiet


def test_a_crash_still_books_a_run_and_a_missing_secret_books_none(monkeypatch, capsys):
    booked = []
    monkeypatch.setattr(schedule, "_book_with_retries", lambda moment, job, key: booked.append((moment, job)) or True)
    monkeypatch.setattr(schedule, "fixtures", lambda: 1 / 0)
    monkeypatch.setenv("CRONJOB_API_KEY", "k")
    monkeypatch.delenv("CRONJOB_PREDICT_JOB_ID", raising=False)
    assert schedule.main(["--now", "2026-12-20T09:00:30+00:00"]) == 0
    assert booked == [] and "not booked" in capsys.readouterr().out
    monkeypatch.setenv("CRONJOB_PREDICT_JOB_ID", "2")
    assert schedule.main(["--now", "2026-12-20T09:00:30+00:00"]) == 0
    assert booked == [(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc), "2")]
