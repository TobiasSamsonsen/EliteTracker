"""Incremental rebuild: a view is reused when its date prefix has not moved.

The load-bearing claim is that a rewound report is a pure function of the
results played on or before its rewind date, so a later result cannot change
it. These tests pin that claim at the stamp level, which is what the reuse
logic actually reads, and they pin the safety rule that a stamp without its
file on disk is never enough to skip.
"""

import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from elitetracker import build_site
from elitetracker.normalize.matches import Match
from tests.test_build_site import _SyncPool


def match(match_id: str, date: str, played: bool = True) -> Match:
    return Match(
        match_id=match_id, date=date, time="15:00", home="Home", away="Away",
        home_goals=2 if played else None, away_goals=1 if played else None,
        played=played,
    )


def write_league(root, matches, league="eliteserien", season=2026):
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{league}_{season}_matches.json").write_text(
        json.dumps([asdict(m) for m in matches]), encoding="utf-8"
    )


@pytest.fixture
def two_matches(tmp_path):
    """A season already played to 2026-05-08, plus a later fixture."""
    root = tmp_path / "normalized"
    write_league(root, [
        match("1", "2026-05-01"),
        match("2", "2026-05-08"),
        match("3", "2026-09-01", played=False),
    ])
    return root


def write_xg(root, matches):
    """xg.json sits beside the normalized directory, as data/xg.json does."""
    (root.parent / "xg.json").write_text(json.dumps({"matches": matches, "none": []}), encoding="utf-8")


def stamp(root, asof=None, regression=0.88):
    return build_site.view_stamp(root, 2026, asof, season_regression=regression)


class TestSeasonScoping:
    """A season's view reads its own season and the ones before it."""

    def both(self, root, season, played=True):
        for league in ("eliteserien", "obosligaen"):
            write_league(root, [match(f"{season}-{league}", f"{season}-05-01", played=played)], league, season)

    def stamp_of(self, root, season):
        return build_site.view_stamp(root, season, None, season_regression=0.88)

    def test_a_new_weekend_leaves_an_earlier_season_alone(self, tmp_path):
        root = tmp_path / "normalized"
        self.both(root, 2018)
        self.both(root, 2026, played=False)
        write_xg(root, {"2018-eliteserien": [1.0, 0.5], "2026-eliteserien": [1.2, 0.4]})
        before = (self.stamp_of(root, 2018), self.stamp_of(root, 2026), build_site.careers_stamp(root, season_regression=0.88))
        self.both(root, 2026, played=True)
        write_xg(root, {"2018-eliteserien": [1.0, 0.5], "2026-eliteserien": [1.9, 0.1]})
        after = (self.stamp_of(root, 2018), self.stamp_of(root, 2026), build_site.careers_stamp(root, season_regression=0.88))
        assert after[0] == before[0]                      # 2018 reads nothing of 2026
        assert after[1] != before[1] and after[2] != before[2]

    def test_a_change_to_the_season_itself_still_restamps_it(self, tmp_path):
        root = tmp_path / "normalized"
        self.both(root, 2018)
        before = self.stamp_of(root, 2018)
        write_league(root, [match("changed", "2018-05-01")], "eliteserien", 2018)
        assert self.stamp_of(root, 2018) != before

    def test_a_new_season_file_restamps_every_season_through_the_seasons_on_offer(self, tmp_path):
        root = tmp_path / "normalized"
        self.both(root, 2018)
        before = self.stamp_of(root, 2018)
        self.both(root, 2019)
        assert self.stamp_of(root, 2018) != before


class TestPrefixStamping:
    def test_a_later_result_leaves_an_earlier_rewind_alone(self, two_matches):
        """The whole point: September's data must not invalidate May's view."""
        before = stamp(two_matches, "2026-05-08")
        write_league(two_matches, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("3", "2026-09-01"),  # the September fixture now played
        ])
        assert stamp(two_matches, "2026-05-08") == before

    def test_a_later_result_does_change_the_live_view(self, two_matches):
        before = stamp(two_matches)
        write_league(two_matches, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("3", "2026-09-01"),
        ])
        assert stamp(two_matches) != before

    def test_a_result_inside_the_rewind_invalidates_it(self, two_matches):
        """A corrected result before the rewind date is new knowledge."""
        before = stamp(two_matches, "2026-05-08")
        write_league(two_matches, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("4", "2026-05-04"),  # new result inside the prefix
        ])
        assert stamp(two_matches, "2026-05-08") != before

    def test_a_rescheduled_future_fixture_invalidates_the_view(self, two_matches):
        """Unplayed fixtures count whatever their date: the view lists them."""
        before = stamp(two_matches, "2026-05-08")
        write_league(two_matches, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("3", "2026-09-07", played=False),  # pushed back a week
        ])
        assert stamp(two_matches, "2026-05-08") != before

    def test_xg_after_the_rewind_does_not_invalidate_it(self, two_matches):
        """xG keeps arriving late; a later match's must not disturb May."""
        write_xg(two_matches, {})
        before = stamp(two_matches, "2026-05-08")
        write_xg(two_matches, {"3": [2.1, 0.4]})  # match 3 is the September fixture, after the rewind
        assert stamp(two_matches, "2026-05-08") == before

    def test_xg_before_the_rewind_does_invalidate_it(self, two_matches):
        write_xg(two_matches, {})
        before = stamp(two_matches, "2026-05-08")
        write_xg(two_matches, {"2": [1.9, 0.8]})
        assert stamp(two_matches, "2026-05-08") != before

    def test_a_red_card_restamps_the_views_from_its_match_on(self, two_matches):
        """The goals model reads them (elo-v19.0); one can arrive or be corrected after the result."""
        cards = two_matches.parent / "red_cards.json"
        views = lambda: (stamp(two_matches, "2026-05-01"), stamp(two_matches, "2026-05-08"), stamp(two_matches))
        before = views()
        cards.write_text(json.dumps({"2": [[30, 0]]}), encoding="utf-8")
        added = views()
        cards.write_text(json.dumps({"2": [[31, 0]]}), encoding="utf-8")
        corrected = views()
        assert before[0] == added[0] == corrected[0]            # the match is a week later
        assert len({before[1], added[1], corrected[1]}) == len({before[2], added[2], corrected[2]}) == 3

    def test_squad_values_before_the_season_invalidate_it(self, two_matches):
        """The goals model's offseason pull reads the season before's values."""
        before = stamp(two_matches, "2026-05-08")
        values = two_matches.parent / "market_values.json"
        values.write_text(json.dumps({"2026": {"A": {"total": 1.0}}}), encoding="utf-8")
        assert stamp(two_matches, "2026-05-08") == before  # this season's own: read next season
        values.write_text(json.dumps({"2025": {"A": {"total": 1.0}}}), encoding="utf-8")
        assert stamp(two_matches, "2026-05-08") != before

    def test_a_confirmed_lineup_rebuilds_the_live_view_only(self, two_matches):
        """v9.0: a fixture's confirmed XIs move its odds in the live view; a rewound view never knew them."""
        live, rewound = stamp(two_matches), stamp(two_matches, "2026-05-08")
        played = two_matches.parent / "lineups.json"
        played.write_text(json.dumps({"matches": {"2": {"home": {}}}, "none": []}), encoding="utf-8")
        assert stamp(two_matches) == live  # without a confirmed XI the live view reads no lineup
        confirmed = two_matches.parent / "lineups_confirmed.json"
        confirmed.write_text(json.dumps({"matches": {"3": {"home": {"starters": [["p", "P", 11, 1]]}}}}), encoding="utf-8")
        assert stamp(two_matches) != live
        assert stamp(two_matches, "2026-05-08") == rewound
        with_xi = stamp(two_matches)
        played.write_text(json.dumps({"matches": {"2": {"home": {"x": 1}}}, "none": []}), encoding="utf-8")
        assert stamp(two_matches) != with_xi  # the XIs are measured against the lineups played so far

    def test_careers_follow_the_played_lineups(self, two_matches):
        """careers.json's performance tables come from the backtest, which reads every played lineup."""
        before = build_site.careers_stamp(two_matches, season_regression=0.88)
        (two_matches.parent / "lineups.json").write_text(json.dumps({"matches": {}, "none": []}), encoding="utf-8")
        assert build_site.careers_stamp(two_matches, season_regression=0.88) != before

    def test_careers_follow_the_squad_values_and_the_seed_tables(self, two_matches):
        """careers.json replays every season with the values pull, from the
        2014 tables: a change to either must rebuild it."""
        before = build_site.careers_stamp(two_matches, season_regression=0.88)
        (two_matches.parent / "market_values.json").write_text(
            json.dumps({"2025": {"A": {"total": 1.0}}}), encoding="utf-8")
        after_values = build_site.careers_stamp(two_matches, season_regression=0.88)
        assert after_values != before
        (two_matches / "eliteserien_2014_standings.json").write_text("[]", encoding="utf-8")
        assert build_site.careers_stamp(two_matches, season_regression=0.88) != after_values

    def test_model_version_change_invalidates_everything(self, two_matches, monkeypatch):
        before = stamp(two_matches, "2026-05-08")
        monkeypatch.setattr(build_site, "MODEL_VERSION", "elo-v99.0")
        assert stamp(two_matches, "2026-05-08") != before

    def test_regression_change_invalidates_everything(self, two_matches):
        assert stamp(two_matches, "2026-05-08", regression=0.5) != stamp(two_matches, "2026-05-08")

    def test_a_live_and_a_rewound_view_differ(self, two_matches):
        """They run different simulation settings, so they need different stamps."""
        assert stamp(two_matches) != stamp(two_matches, "2026-05-08")


class TestManifest:
    def test_missing_manifest_reads_as_empty(self, tmp_path):
        assert build_site._read_manifest(tmp_path) == {}

    def test_corrupt_manifest_reads_as_empty(self, tmp_path):
        """A truncated manifest must rebuild everything, never skip."""
        (tmp_path / build_site.MANIFEST_NAME).write_text("{not json", encoding="utf-8")
        assert build_site._read_manifest(tmp_path) == {}

    def test_round_trip(self, tmp_path):
        build_site._write_manifest(tmp_path, {"report-2026.json": "abc"})
        assert build_site._read_manifest(tmp_path) == {"report-2026.json": "abc"}
        assert not list(tmp_path.glob("*.tmp"))  # atomic: no leftover temp

    def test_reused_views_keep_their_stamp(self, tmp_path, two_matches):
        """A view that was reused must stay in the manifest under its own stamp.

        Dropping it would look fine on this run and rebuild everything on the
        next, so the saving would quietly disappear after one extra deploy.
        """
        out = tmp_path / "out"
        out.mkdir()
        # Both leagues must exist before any stamp is taken: build_site reads
        # every match file in the root, so adding one later would change it.
        write_league(two_matches, [match("1", "2026-05-01")], league="obosligaen")

        live = stamp(two_matches)
        rewind = stamp(two_matches, "2026-05-08")
        build_site._write_manifest(out, {
            "report-2026.json": live,
            "report.json": live,
            "report-2026-2026-05-08.json": rewind,
            "careers.json": build_site.careers_stamp(two_matches, season_regression=0.88),
        })
        for name in ("report-2026.json", "report.json",
                     "report-2026-2026-05-08.json", "careers.json"):
            (out / name).write_text("{}", encoding="utf-8")

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(build_site, "build_report", lambda *a, **kw: {"stub": True})
        monkeypatch.setattr(build_site, "build_history_snapshot", lambda *a, **kw: None)
        monkeypatch.setattr(build_site, "matchday_dates", lambda root, season: ["2026-05-08"])
        monkeypatch.setattr(build_site, "build_all_careers", lambda root, **kw: {})
        monkeypatch.setattr(build_site, "careers_payload", lambda careers, **kw: {})
        monkeypatch.setattr(build_site, "h2h_payload", lambda *a, **kw: {})
        monkeypatch.setattr(build_site, "performance_payload", lambda *a, **kw: {})
        monkeypatch.setattr(build_site, "calibration_payload", lambda **kw: {})
        monkeypatch.setattr(build_site, "Pool", _SyncPool)
        try:
            build_site.build_site(root=two_matches, out_dir=out, jobs=1, only_season=2026)
        finally:
            monkeypatch.undo()

        manifest = build_site._read_manifest(out)
        # The rewind was reused (its file is untouched), so its entry must survive.
        assert manifest.get("report-2026-2026-05-08.json") == rewind
        assert "careers.json" in manifest

    def test_a_stamp_without_its_file_is_not_enough(self, tmp_path):
        """The safety rule: a matching stamp with a missing file still rebuilds,
        so a wiped or partial out_dir can never ship an empty view."""
        out = tmp_path / "out"
        out.mkdir()
        names = ["report-2026.json"]
        previous = {"report-2026.json": "abc"}

        assert not build_site.reusable(names, "abc", previous, out)  # file missing
        (out / "report-2026.json").write_text("{}", encoding="utf-8")
        assert build_site.reusable(names, "abc", previous, out)     # file present
        assert not build_site.reusable(names, "different", previous, out)  # inputs moved

    def test_report_json_counts_too(self, tmp_path):
        """The current season's live view is written twice, so both copies must
        be present before either may be skipped."""
        out = tmp_path / "out"
        out.mkdir()
        names = ["report-2026.json", "report.json"]
        previous = {name: "abc" for name in names}
        assert not build_site.reusable(names, "abc", previous, out)
        (out / "report-2026.json").write_text("{}", encoding="utf-8")
        assert not build_site.reusable(names, "abc", previous, out)  # report.json still missing
        (out / "report.json").write_text("{}", encoding="utf-8")
        assert build_site.reusable(names, "abc", previous, out)


class TestCareersStamp:
    def test_careers_span_every_season(self, tmp_path):
        root = tmp_path / "normalized"
        write_league(root, [match("1", "2016-05-01")], season=2016)
        before = build_site.careers_stamp(root, season_regression=0.88)
        write_league(root, [match("1", "2016-05-01"), match("2", "2016-06-01")], season=2016)
        assert build_site.careers_stamp(root, season_regression=0.88) != before


class TestRewriteInvariance:
    def test_rewound_view_is_independent_of_later_results(self, tmp_path):
        """The invariant the whole scheme rests on, at file level: building a
        report from full data and from data truncated to the rewind date gives
        the same stamp, so the view may safely be reused.

        (Byte-identical payloads were confirmed by hand; the stamp is what the
        build actually compares.)
        """
        live = tmp_path / "live"
        write_league(live, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("3", "2026-09-01"),
        ])
        truncated = tmp_path / "truncated"
        write_league(truncated, [
            match("1", "2026-05-01"),
            match("2", "2026-05-08"),
            match("3", "2026-09-01", played=False),  # not yet played back then
        ])
        assert (
            build_site.view_stamp(live, 2026, "2026-05-08", season_regression=0.88)
            == build_site.view_stamp(truncated, 2026, "2026-05-08", season_regression=0.88)
        )


class TestReportSources:
    """Only the code behind the reports restamps them: a missed file would leave stale reports online."""

    def test_the_model_counts_and_the_pages_do_not(self):
        names = {path.relative_to(build_site._PACKAGE_DIR).as_posix() for path in build_site.report_sources()}
        assert {"__init__.py", "build_site.py", "pipeline.py", "public_ids.py", "slices.py", "model/elo.py", "model/luck.py",
                "model/excitement.py", "model/excitement_fill.json", "simulation/season.py", "normalize/matches.py"} <= names
        assert not names & {"pages.py", "publish.py", "share_cards.py", "refresh.py", "predict_sync.py", "predict/sync.py"}

    def test_everything_a_report_loads_is_counted(self):
        """What Python really loads for the report modules, against what the reading of their imports found."""
        code = ("import sys, elitetracker.pipeline, elitetracker.public_ids, elitetracker.slices, "
                "elitetracker.model.excitement, elitetracker.model.luck\n"
                "print(*(m.__file__ for n, m in sys.modules.items() if n.split('.')[0] == 'elitetracker' and m.__file__), sep='\\n')")
        loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split("\n")
        assert {Path(name).resolve() for name in loaded if name} <= set(build_site.report_sources())

    def test_imports_are_followed_inside_functions_and_packages(self, tmp_path):
        package = tmp_path / "pkg"
        for name, text in {"__init__.py": "", "a.py": "def f():\n    from pkg.sub import b\n", "sub/__init__.py": "import pkg.c",
                           "sub/b.py": "import json", "c.py": "", "alone.py": ""}.items():
            (package / name).parent.mkdir(parents=True, exist_ok=True)
            (package / name).write_text(text, encoding="utf-8")
        first = build_site._imported(package / "a.py", package)
        assert {path.relative_to(package).as_posix() for path in first} == {"__init__.py", "sub/__init__.py", "sub/b.py"}
        assert package / "c.py" in build_site._imported(package / "sub" / "__init__.py", package)


class TestKeptPayloads:
    """careers.json and the like are kept from deploy to deploy, so all they read has to be in their stamps."""

    def test_any_data_file_restamps_them(self, two_matches):
        before = build_site.careers_stamp(two_matches, season_regression=0.88)
        (two_matches.parent / "raw").mkdir()
        for name in ("red_cards.json", "raw/nifs_shots.json"):
            (two_matches.parent / name).write_text("{}", encoding="utf-8")
            after = build_site.careers_stamp(two_matches, season_regression=0.88)
            assert after != before
            before = after

    def test_the_match_ratings_follow_the_rewound_reports(self, two_matches, tmp_path):
        """A rebuilt past-seasons archive changes the stakes they read, and nothing else."""
        out = tmp_path / "out"
        out.mkdir()
        stamp_of = lambda: build_site.exciting_matches_stamp(two_matches, season_regression=0.88, reports_dir=out)
        before = stamp_of()
        (out / "report-2018-2018-05-01.json").write_text("{}", encoding="utf-8")
        added = stamp_of()
        (out / "report-2018-2018-05-01.json").write_text("[]", encoding="utf-8")
        assert len({before, added, stamp_of()}) == 3
