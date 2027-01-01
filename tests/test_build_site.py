"""`build_site` writes one file per view, and can rebuild a single season only."""

from concurrent.futures import Future
from multiprocessing import Pool

import pytest

from elitetracker import build_site


class _SyncExecutor:
    """Runs the worker calls inline so monkeypatched stubs stay in effect."""

    def __init__(self, max_workers=None, initializer=None, initargs=()):
        if initializer:
            initializer(*initargs)

    def submit(self, fn, *args):
        future: Future = Future()
        try:
            future.set_result(fn(*args))
        except BaseException as exc:  # surfaced by future.result(), as in the pool
            future.set_exception(exc)
        return future

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _SyncPool:
    """Synchronous replacement for multiprocessing.Pool."""

    def __init__(self, processes=None, initializer=None, initargs=(), maxtasksperchild=None):
        if initializer:
            initializer(*initargs)

    def imap_unordered(self, fn, iterable):
        for item in iterable:
            yield fn(item)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def stubbed(monkeypatch, tmp_path):
    written = []

    def fake_write(path, _payload, _root=None):
        written.append(path.relative_to(tmp_path).as_posix())
        return 100

    # _build_view runs for real -- naming the files is what is worth testing.
    monkeypatch.setattr(build_site, "write_payload", fake_write)
    monkeypatch.setattr(build_site, "build_report", lambda *a, **kw: {})
    monkeypatch.setattr(build_site, "build_history_snapshot", lambda *a, **kw: None)
    monkeypatch.setattr(
        build_site, "matchday_dates", lambda root, season: ["2026-05-01", "2026-05-08"]
    )
    monkeypatch.setattr(build_site, "preseason_date", lambda season, root: "2026-04-30")
    monkeypatch.setattr(build_site, "build_all_careers", lambda root, **kw: {})
    monkeypatch.setattr(build_site, "careers_payload", lambda careers, **kw: {})
    monkeypatch.setattr(build_site, "h2h_payload", lambda *a, **kw: {})
    monkeypatch.setattr(build_site, "referees_payload", lambda *a, **kw: {})
    monkeypatch.setattr(build_site, "performance_payload", lambda *a, **kw: {})
    monkeypatch.setattr(build_site, "calibration_payload", lambda **kw: {})
    monkeypatch.setattr(build_site, "Pool", _SyncPool)
    monkeypatch.setattr(build_site, "available_seasons", lambda root: [2024, 2025, 2026])
    monkeypatch.setattr(build_site, "current_season", lambda root: 2026)
    monkeypatch.setattr("elitetracker.pipeline.current_season", lambda root, **kw: 2026)     # the squads' file asks there

    return written


def test_only_season_builds_just_that_season(stubbed, tmp_path):
    build_site.build_site(out_dir=tmp_path, only_season=2026)

    matches = [name for name in stubbed if name.startswith("europe-match/")]
    assert len(set(matches)) == len(matches) > 300                       # one file per match of the three competitions
    assert [name for name in stubbed if name not in set(matches)] == [
        "report-2026.json",
        "more/report-2026.json",   # the parts only What if reads
        "report.json",
        "more/report.json",
        "report-2026-2026-04-30.json",
        "more/report-2026-2026-04-30.json",
        "report-2026-2026-05-01.json",
        "more/report-2026-2026-05-01.json",
        "report-2026-2026-05-08.json",
        "more/report-2026-2026-05-08.json",
        "careers.json",
        "h2h.json",
        "referees.json",           # the route pages read it and Europe's
        "europe.json",
        "uefa.json",
        "europe-cl.json",
        "europe-el.json",
        "europe-ecl.json",
        "match-extras-2024.json",  # every season's, from data/: no archive carries them
        "match-extras-2025.json",
        "lineups-2025.json",
        "players-2025.json",
        "match-extras-2026.json",
        "lineups-2026.json",
        "players-2026.json",
        "squads-2026.json",
        "exciting-matches.json",   # the slow ones, side by side in a real pool
        "performance.json",
        "luck-shots.json",
        "calibration.json",
    ]
    # No past-season views are written.
    assert not any(name.startswith(("report-2024", "report-2025")) for name in stubbed)


def test_default_build_covers_every_season(stubbed, tmp_path):
    build_site.build_site(out_dir=tmp_path)

    for season in (2024, 2025, 2026):
        assert f"report-{season}.json" in stubbed
        assert f"report-{season}-2026-05-01.json" in stubbed
    assert "report.json" in stubbed
    # Only the current season gets the fixed-name copy.
    assert stubbed.count("report.json") == 1


def test_live_views_are_queued_before_the_rewinds(stubbed, tmp_path):
    """A 50,000-simulation view started last would set the finishing time."""
    build_site.build_site(out_dir=tmp_path)

    rewinds = [name for name in stubbed if name.startswith("report-") and name.count("-") > 1]
    live = [name for name in stubbed if name.startswith("report-") and name not in rewinds]
    assert stubbed.index(live[-1]) < stubbed.index(rewinds[0])


def test_a_season_not_yet_started_has_no_preseason_view(stubbed, monkeypatch, tmp_path):
    """Before the first match the live view already is the pre-season."""
    monkeypatch.setattr(build_site, "preseason_date", lambda season, root: None)
    build_site.build_site(out_dir=tmp_path, only_season=2026)

    assert "report-2026-2026-04-30.json" not in stubbed
    assert "report-2026-2026-05-01.json" in stubbed


def test_only_season_rejects_unknown_season(stubbed, tmp_path):
    with pytest.raises(ValueError):
        build_site.build_site(out_dir=tmp_path, only_season=1999)


def test_history_snapshot_specs_deduplicates_across_views():
    assert build_site._history_snapshot_specs(build_site.NORMALIZED_DIR, []) == []
    specs = [
        (2016, None, False),
        (2016, "2016-05-01", False),
        (2016, "2016-07-10", False),
    ]
    needed = build_site._history_snapshot_specs(build_site.NORMALIZED_DIR, specs)
    assert len(needed) == len(set(needed))
    # All 3 views share early-season dates, so total unique snapshots is far
    # below the sum of per-view snapshots.
    assert 0 < len(needed) < 70


def test_build_report_with_history_cache_matches_uncached_byte_for_byte():
    import json
    from elitetracker.pipeline import NORMALIZED_DIR, build_all_careers, build_history_snapshot, build_report, load_matches
    from elitetracker.simulation.history import HistoryConfig, as_of_date, round_snapshot_dates
    from elitetracker.simulation.season import SimulationConfig

    season = 2016
    slug = "eliteserien"
    asof = "2016-07-10"
    sim_cfg = SimulationConfig(simulations=200)
    hist_cfg = HistoryConfig(simulations=200, by_round=True)
    careers = build_all_careers(NORMALIZED_DIR)

    rewound = as_of_date(load_matches(NORMALIZED_DIR / f"{slug}_{season}_matches.json"), asof)
    cache = {
        (on, hist_cfg.simulations, hist_cfg.seed): build_history_snapshot(
            slug, season, on, root=NORMALIZED_DIR, careers=careers, config=hist_cfg,
        )
        for on in round_snapshot_dates(rewound)
    }

    uncached = build_report(
        slug, season, root=NORMALIZED_DIR, careers=careers,
        simulation=sim_cfg, history=hist_cfg, asof=asof, history_cache=None,
    )
    cached = build_report(
        slug, season, root=NORMALIZED_DIR, careers=careers,
        simulation=sim_cfg, history=hist_cfg, asof=asof, history_cache=cache,
    )
    assert json.dumps(cached) == json.dumps(uncached)


def test_exciting_matches_stamp_changes_when_match_extras_changes(tmp_path):
    from elitetracker.build_site import exciting_matches_stamp

    root = tmp_path / "normalized"
    root.mkdir()
    s0 = exciting_matches_stamp(root, season_regression=0.88)
    extras = tmp_path / "match_extras.json"
    extras.write_text('{"matches": {"1": {"momentum": [[0, 10]]}}}', encoding="utf-8")
    s1 = exciting_matches_stamp(root, season_regression=0.88)
    extras.write_text('{"matches": {"1": {"momentum": [[0, 20]]}}}', encoding="utf-8")
    s2 = exciting_matches_stamp(root, season_regression=0.88)
    assert s0 != s1 != s2
