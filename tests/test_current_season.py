"""Which season the site fronts, and when that changes."""

from datetime import date, datetime, timezone

import pytest

from elitetracker import pipeline


@pytest.mark.parametrize("utc, season", [("2026-12-31T22:59:59", 2026), ("2026-12-31T23:00:00", 2027), ("2027-12-31T23:30:00", 2027)])
def test_the_season_turns_at_midnight_in_norway_once_its_fixtures_are_in(tmp_path, monkeypatch, utc, season):
    for year in (2025, 2026, 2027):
        (tmp_path / f"eliteserien_{year}_matches.json").write_text("[]", encoding="utf-8")

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(utc).replace(tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(pipeline, "datetime", Clock)
    assert pipeline.current_season(tmp_path) == season
    assert pipeline.current_season(tmp_path, today=date(2026, 6, 1)) == 2026
