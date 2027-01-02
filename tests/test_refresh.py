"""Tests for the one-command data refresh.

Nothing touches the network: the fetch function is injected, so the whole
fetch -> normalize -> validate -> write pipeline runs on inline payloads.
"""

import json
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

import pytest

from elitetracker import refresh
from elitetracker.refresh import refresh_matches
from elitetracker.sources.fotmob import FetchError

TODAY = date(2026, 8, 9)

TEAMS = [f"Team {chr(ord('A') + i)}" for i in range(16)]
TEAM_IDS = {team: str(index + 1) for index, team in enumerate(TEAMS)}


def raw_match_for(mid, home, away, day, finished):
    status = {
        "utcTime": f"2026-03-{day:02d}T19:00:00Z",
        "finished": finished,
        "started": finished,
        "cancelled": False,
    }
    if finished:
        status["scoreStr"] = "1 - 0"
    return {
        "round": "1",
        "roundName": 1,
        "id": mid,
        "home": {"name": home, "id": TEAM_IDS[home]},
        "away": {"name": away, "id": TEAM_IDS[away]},
        "status": status,
    }


def raw_payload(played_ids=()):
    """A full 16-team double round-robin, with the given ids marked finished."""
    played = set(played_ids)
    matches, counter = [], 0
    for home in TEAMS:
        for away in TEAMS:
            if home == away:
                continue
            counter += 1
            mid = f"{counter:04d}"
            matches.append(raw_match_for(mid, home, away, 1 + counter // 10, mid in played))
    return matches


class TestRefreshMatches:
    def test_writes_a_valid_normalized_file(self, tmp_path):
        played = {"0001", "0033", "0155", "0240"}
        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            fetch=lambda slug, season: raw_payload(played),
            today=TODAY,
        )
        path = tmp_path / "eliteserien_2026_matches.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        assert len(records) == 240
        played_in_file = {m["match_id"] for m in records if m["played"]}
        assert played_in_file == played

    def test_refreshed_payload_updates_played_matches(self, tmp_path):
        """A second refresh sees results the first feed did not have."""
        first = raw_payload(played_ids={"0001"})
        second = raw_payload(played_ids={"0001", "0002"})

        refresh_matches(
            tmp_path, season=2026, leagues=["eliteserien"],
            fetch=lambda *a, **k: first, today=TODAY,
        )
        refresh_matches(                     # (the guard has its own tests below: these March kick-offs are long stale)
            tmp_path, season=2026, leagues=["eliteserien"],
            fetch=lambda *a, **k: second, today=TODAY, refresh_guard=False,
        )
        records = json.loads((tmp_path / "eliteserien_2026_matches.json").read_text(encoding="utf-8"))
        assert {m["match_id"] for m in records if m["played"]} == {"0001", "0002"}

    def test_refresh_defaults_to_both_leagues(self, tmp_path):
        refresh_matches(
            tmp_path, season=2026,
            fetch=lambda slug, season: raw_payload(),
            today=TODAY,
        )
        assert (tmp_path / "eliteserien_2026_matches.json").exists()
        assert (tmp_path / "obosligaen_2026_matches.json").exists()

    def test_season_defaults_to_the_latest_with_data(self, tmp_path):
        (tmp_path / "eliteserien_2021_matches.json").write_text("[]", encoding="utf-8")
        (tmp_path / "obosligaen_2021_matches.json").write_text("[]", encoding="utf-8")

        refresh_matches(
            tmp_path,
            fetch=lambda slug, season: raw_payload(),
            today=TODAY,
            refresh_guard=False,
        )
        assert (tmp_path / "eliteserien_2021_matches.json").exists()
        assert (tmp_path / "obosligaen_2021_matches.json").exists()

    def test_no_partial_tmp_files_left_behind(self, tmp_path):
        refresh_matches(
            tmp_path, season=2026, leagues=["eliteserien"],
            fetch=lambda *a, **k: raw_payload(), today=TODAY,
        )
        assert list(tmp_path.glob("*.tmp")) == []


class TestRefreshFailsafe:
    def test_bad_payload_raises_and_keeps_the_previous_file(self, tmp_path):
        path = tmp_path / "eliteserien_2026_matches.json"
        path.write_text("sentinel", encoding="utf-8")

        one_off = [raw_match_for("0001", "Team A", "Team B", 5, True)]
        with pytest.raises(SystemExit, match="refusing to write"):
            refresh_matches(
                tmp_path, season=2026, leagues=["eliteserien"],
                fetch=lambda *a, **k: one_off, today=TODAY,
            )
        assert path.read_text(encoding="utf-8") == "sentinel"

    def test_failed_fetch_keeps_the_previous_file(self, tmp_path):
        path = tmp_path / "eliteserien_2026_matches.json"
        path.write_text("sentinel", encoding="utf-8")

        def boom(slug, season):
            raise FetchError("unreachable")

        with pytest.raises(FetchError, match="unreachable"):
            refresh_matches(tmp_path, season=2026, leagues=["eliteserien"], fetch=boom, today=TODAY)
        assert path.read_text(encoding="utf-8") == "sentinel"

    def test_no_file_is_created_when_validation_fails(self, tmp_path):
        with pytest.raises(SystemExit):
            refresh_matches(
                tmp_path, season=2026, leagues=["eliteserien"],
                fetch=lambda *a, **k: [], today=TODAY,
            )
        assert not (tmp_path / "eliteserien_2026_matches.json").exists()


class TestCiSkipsObosXg:
    """Sofascore refuses runner IPs, so CI must not keep asking for it."""

    def _stub(self, monkeypatch, called, tmp_path, pending=True):
        # main() reads both league files, so they have to exist. The OBOS one
        # needs a played match, or there is nothing to fetch and the pull is
        # correctly skipped.
        (tmp_path / "eliteserien_2026_matches.json").write_text("[]", encoding="utf-8")
        rows = [{
            "match_id": "77", "date": "2026-10-03", "time": "18:00",
            "home": "Odds Ballklubb", "away": "Start",
            "home_goals": 2, "away_goals": 1, "played": True,
            "kickoff_utc": "2026-10-03T16:00:00Z",
            "home_id": "h77", "away_id": "a77",
        }]
        (tmp_path / "obosligaen_2026_matches.json").write_text(
            json.dumps(rows), encoding="utf-8")
        monkeypatch.setattr(
            refresh, "pending_obos_xg",
            lambda m: list(m) if pending else [])
        monkeypatch.setattr(refresh, "update_obos_xg", lambda *a, **k: called.append(a) or 0)
        monkeypatch.setattr(refresh, "update_xg", lambda *a, **k: 0)
        monkeypatch.setattr(refresh, "refresh_matches", lambda *a, **k: None)

    def test_ci_does_not_call_sofascore(self, monkeypatch, tmp_path, capsys):
        called = []
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        self._stub(monkeypatch, called, tmp_path)
        refresh.main(["--root", str(tmp_path), "--season", "2026"])
        assert called == []
        assert "skipped in CI" in capsys.readouterr().out

    def test_local_still_fetches(self, monkeypatch, tmp_path):
        called = []
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        self._stub(monkeypatch, called, tmp_path)
        refresh.main(["--root", str(tmp_path), "--season", "2026"])
        assert len(called) == 1

    def test_the_flag_forces_it_even_in_ci(self, monkeypatch, tmp_path):
        called = []
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        self._stub(monkeypatch, called, tmp_path)
        refresh.main(["--root", str(tmp_path), "--season", "2026", "--obos-xg"])
        assert len(called) == 1

    def test_nothing_pending_costs_no_request(self, monkeypatch, tmp_path, capsys):
        called = []
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        self._stub(monkeypatch, called, tmp_path, pending=False)
        refresh.main(["--root", str(tmp_path), "--season", "2026"])
        assert called == []
        assert "nothing outstanding" in capsys.readouterr().out

    def test_the_target_set_is_passed_through(self, monkeypatch, tmp_path):
        seen = {}

        def fake(matches, season, *, only=None, **k):
            seen["only"] = [m.match_id for m in only]
            return 0

        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        self._stub(monkeypatch, [], tmp_path)
        monkeypatch.setattr(refresh, "update_obos_xg", fake)
        refresh.main(["--root", str(tmp_path), "--season", "2026"])
        assert seen["only"] == ["77"]

def test_play_offs_are_asked_for_only_while_they_are_on(tmp_path):
    from datetime import datetime, timezone

    from elitetracker.normalize.matches import Match, dump
    from elitetracker.refresh import refresh_playoffs

    def obos(played):
        dump([Match(match_id="m", date="2026-11-15", time="15:00", home="A", away="B", home_goals=1 if played else None,
                    away_goals=0 if played else None, played=played, home_id="A", away_id="B",
                    kickoff_utc="2026-11-15T14:00:00Z")],
             tmp_path / "obosligaen_2026_matches.json")

    calls = []
    fixture = {"id": "1", "home": {"name": "Odd", "id": "7988"}, "away": {"name": "Bryne", "id": "8531"},
               "status": {"utcTime": "2026-11-29T13:30:00Z", "finished": False, "cancelled": False}}

    def fetch(season):
        calls.append(season)
        return [fixture]

    at = lambda day, hour: datetime(2026, 11, day, hour, 5, tzinfo=timezone.utc)
    obos(False)
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(22, 10))
    assert calls == []                                   # OBOS-ligaen still playing
    obos(True)
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(22, 10))
    assert calls == [2026]                               # first sight
    stored = json.loads((tmp_path / "playoff_fixtures.json").read_text(encoding="utf-8"))["2026"]
    assert stored[0]["home_id"] == "7988" and stored[0]["played"] is False
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(23, 10))
    assert calls == [2026]                               # nothing due, off-hours
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(23, 18))
    assert calls == [2026] * 2                           # a check hour
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(29, 15))
    assert calls == [2026] * 3                           # kicked off, no result yet

    def failing(season):
        raise FetchError("HTTP 429")
    refresh_playoffs(tmp_path, 2026, fetch=failing, now=at(29, 16))   # non-fatal, stored matches stand
    assert json.loads((tmp_path / "playoff_fixtures.json").read_text(encoding="utf-8"))["2026"] == stored
    (tmp_path / "playoff_outcomes.json").write_text('{"2026": {}}', encoding="utf-8")
    refresh_playoffs(tmp_path, 2026, fetch=fetch, now=at(29, 18))
    assert calls == [2026] * 3                           # on file by hand: done


def test_the_survival_tie_is_asked_for_until_the_14th_has_won_or_lost_it(tmp_path):
    from datetime import datetime, timezone

    from elitetracker.normalize.matches import Match, dump
    from elitetracker.refresh import refresh_survival

    # A 14-club division whose 14th, "N", has played every match.
    clubs = [f"C{i:02d}" for i in range(1, 14)] + ["N"]
    dump([Match(match_id=f"{home}{away}", date="2026-11-08", time="15:00", home=home, away=away, home_goals=1,
                away_goals=0, played=True, home_id=home, away_id=away, kickoff_utc="2026-11-08T14:00:00Z")
          for i, home in enumerate(clubs) for away in clubs[i + 1:]], tmp_path / "obosligaen_2026_matches.json")

    def leg(match_id, home, away, goals, day):
        return {"id": match_id, "home": {"name": home, "id": home}, "away": {"name": away, "id": away},
                "status": {"utcTime": f"2026-11-{day}T12:00:00Z", "finished": goals is not None, "cancelled": False,
                           "scoreStr": f"{goals[0]} - {goals[1]}" if goals else None}}

    calls = []
    listed = [[leg("1", "N", "B", (3, 3), 22), leg("2", "B", "N", None, 28)]]

    def fetch(season):
        calls.append(season)
        return listed[-1]

    at = lambda day, hour: datetime(2026, 11, day, hour, 5, tzinfo=timezone.utc)
    refresh_survival(tmp_path, 2026, fetch=fetch, now=at(23, 10))
    assert calls == [2026]                              # first sight
    refresh_survival(tmp_path, 2026, fetch=fetch, now=at(28, 13))
    assert calls == [2026] * 2                          # second leg kicked off, no result
    listed.append([leg("1", "N", "B", (3, 3), 22), leg("2", "B", "N", (1, 2), 28)])
    refresh_survival(tmp_path, 2026, fetch=fetch, now=at(28, 15))
    assert calls == [2026] * 3
    stored = json.loads((tmp_path / "survival_fixtures.json").read_text(encoding="utf-8"))["2026"]
    assert [match["played"] for match in stored] == [True, True]
    refresh_survival(tmp_path, 2026, fetch=fetch, now=at(28, 18))
    assert calls == [2026] * 3                          # decided: done


def _league_file(tmp_path, kickoff, played=False):
    record = {"match_id": "1", "date": kickoff.date().isoformat(), "time": "12:00", "home": "A", "away": "B",
              "home_goals": 1 if played else None, "away_goals": 0 if played else None, "played": played,
              "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z"), "round": 1, "home_id": "a", "away_id": "b"}
    (tmp_path / "eliteserien_2026_matches.json").write_text(json.dumps([record]), encoding="utf-8")


def test_fotmob_is_asked_only_once_a_result_can_be_there(tmp_path):
    kickoff = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
    _league_file(tmp_path, kickoff)
    asked = lambda minutes: refresh._needs_refresh("eliteserien", 2026, tmp_path, kickoff + timedelta(minutes=minutes))  # noqa: E731
    assert not asked(-30) and not asked(45) and not asked(99)     # before kick-off, and while the match is on
    assert asked(100) and asked(115) and asked(11 * 60)             # from about the end, every time the refresh runs
    # long past: probably put off, asked about at 06 and 18 UTC (first quarter of the hour) only
    late = kickoff.replace(hour=6, minute=5) + timedelta(days=1)
    assert refresh._needs_refresh("eliteserien", 2026, tmp_path, late)
    assert not refresh._needs_refresh("eliteserien", 2026, tmp_path, late.replace(minute=30))
    assert not refresh._needs_refresh("eliteserien", 2026, tmp_path, late.replace(hour=9))


def test_a_played_match_or_a_missing_file_is_decided_as_before(tmp_path):
    kickoff = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
    assert refresh._needs_refresh("eliteserien", 2026, tmp_path, kickoff)           # no file yet
    _league_file(tmp_path, kickoff, played=True)
    assert not refresh._needs_refresh("eliteserien", 2026, tmp_path, kickoff + timedelta(hours=4))
    # twice a day every league's fixtures are fetched, so a moved or added match is seen without a result due
    assert refresh._needs_refresh("eliteserien", 2026, tmp_path, kickoff + timedelta(hours=3))


class TestPitchApiPrimaryAndFallback:
    def _seed_eliteserien(self, tmp_path, played_ids=()):
        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            fetch=lambda *a, **k: raw_payload(played_ids),
            today=TODAY,
        )

    def test_eliteserien_uses_pitchapi_without_calling_fotmob_when_complete(self, tmp_path, capsys):
        self._seed_eliteserien(tmp_path, played_ids={"0001"})
        fotmob_calls = []
        # Mark all 240 matches finished in PitchAPI so none are overdue
        pitch_rows = [
            {
                "id": f"m_{i}",
                "status": "finished",
                "time_utc": "2026-03-10T18:00:00Z",
                "home_team": {"name": h},
                "away_team": {"name": a},
                "score_home": 2,
                "score_away": 1,
            }
            for i, (h, a) in enumerate((h, a) for h in TEAMS for a in TEAMS if h != a)
        ]
        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            refresh_guard=False,
            fetch=lambda *a, **k: fotmob_calls.append(a) or raw_payload(),
            pitch_fetch=lambda season: pitch_rows,
            today=TODAY,
        )
        assert fotmob_calls == []
        records = json.loads((tmp_path / "eliteserien_2026_matches.json").read_text(encoding="utf-8"))
        assert len(records) == 240
        assert all(m["played"] and m["home_goals"] == 2 and m["away_goals"] == 1 for m in records)

    def test_eliteserien_falls_back_to_fotmob_on_pitchapi_error_or_missing_overdue(self, tmp_path, capsys):
        self._seed_eliteserien(tmp_path, played_ids={"0001"})
        fotmob_calls = []

        def boom(season):
            raise FetchError("PitchAPI down")

        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            refresh_guard=False,
            fetch=lambda *a, **k: fotmob_calls.append("fotmob") or raw_payload({"0001", "0002"}),
            pitch_fetch=boom,
            today=TODAY,
        )
        assert fotmob_calls == ["fotmob"]
        assert "PitchAPI failed" in capsys.readouterr().out
        records = json.loads((tmp_path / "eliteserien_2026_matches.json").read_text(encoding="utf-8"))
        assert {m["match_id"] for m in records if m["played"]} == {"0001", "0002"}

        # Missing overdue match in PitchAPI (empty list) also triggers FotMob fallback
        # Set one unplayed match's kickoff to 3 hours ago so _result_due() is True
        recent = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        records[2]["kickoff_utc"] = recent
        (tmp_path / "eliteserien_2026_matches.json").write_text(json.dumps(records), encoding="utf-8")
        fotmob_calls.clear()
        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            refresh_guard=False,
            fetch=lambda *a, **k: fotmob_calls.append("fotmob") or raw_payload({"0001", "0002", "0003"}),
            pitch_fetch=lambda season: [],
            today=TODAY,
        )
        assert fotmob_calls == ["fotmob"]

        # Still being played (kick-off +110 min, not finished at PitchAPI): the polling run waits for
        # PitchAPI instead of asking fotmob every minute
        records = json.loads((tmp_path / "eliteserien_2026_matches.json").read_text(encoding="utf-8"))
        records[2].update(played=False, home_goals=None, away_goals=None,
                          kickoff_utc=(datetime.now(timezone.utc) - timedelta(minutes=110)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        (tmp_path / "eliteserien_2026_matches.json").write_text(json.dumps(records), encoding="utf-8")
        fotmob_calls.clear()
        refresh_matches(
            tmp_path,
            season=2026,
            leagues=["eliteserien"],
            refresh_guard=False,
            fetch=lambda *a, **k: fotmob_calls.append("fotmob") or raw_payload({"0001", "0002", "0003"}),
            pitch_fetch=lambda season: [],
            today=TODAY,
        )
        assert fotmob_calls == []



class TestKickoffsPostponementsAndPolling:
    """Eliteserien is read from PitchAPI on every run; fotmob only when a result is due and not polling."""

    def _seed(self, root, kickoff):
        """A season played but for its last match (0240), kicking off at `kickoff`."""
        root.mkdir()
        refresh_matches(root, season=2026, leagues=["eliteserien"], refresh_guard=False,
                        fetch=lambda *a, **k: raw_payload({f"{i:04d}" for i in range(1, 240)}), today=TODAY)
        path = root / "eliteserien_2026_matches.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        last = next(r for r in records if r["match_id"] == "0240")
        last["kickoff_utc"] = kickoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        last["date"] = kickoff.date().isoformat()
        path.write_text(json.dumps(records), encoding="utf-8")
        return last

    def _pitch(self, last, status, kickoff):
        return [{"id": "m_last", "status": status, "time_utc": kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "home_team": {"name": last["home"]}, "away_team": {"name": last["away"]}}]

    def _no_fotmob(self, *a, **k):
        raise AssertionError("fotmob asked")

    def test_a_kick_off_moved_earlier_is_seen_with_nothing_due_and_its_xi_dropped(self, tmp_path):
        root = tmp_path / "normalized"
        planned = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)
        last = self._seed(root, planned)
        (tmp_path / "lineups_confirmed.json").write_text(json.dumps({"matches": {"0240": {"home": {}}}, "none": []}))
        moved = planned - timedelta(days=1)
        refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob,
                        pitch_fetch=lambda season: self._pitch(last, "not_started", moved), today=TODAY)
        records = json.loads((root / "eliteserien_2026_matches.json").read_text(encoding="utf-8"))
        assert next(r for r in records if r["match_id"] == "0240")["kickoff_utc"] == moved.strftime("%Y-%m-%dT%H:%M:%SZ")
        assert json.loads((tmp_path / "lineups_confirmed.json").read_text())["matches"] == {}

    def test_a_postponed_match_sends_nobody_to_fotmob(self, tmp_path):
        root = tmp_path / "normalized"
        kickoff = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=140)
        last = self._seed(root, kickoff)
        off: set = set()
        refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob, off_out=off,
                        pitch_fetch=lambda season: self._pitch(last, "postponed", kickoff), today=TODAY)
        assert off == {"0240"}

    def test_a_polling_run_waits_for_pitchapi(self, tmp_path):
        root = tmp_path / "normalized"
        kickoff = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=140)
        last = self._seed(root, kickoff)
        added = refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob,
                                fotmob_fallback=False, today=TODAY,
                                pitch_fetch=lambda season: self._pitch(last, "in_progress", kickoff))
        assert added == 0
        done = [{**self._pitch(last, "finished", kickoff)[0], "score_home": 2, "score_away": 0}]
        assert refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob,
                               fotmob_fallback=False, today=datetime.now(timezone.utc).date(), pitch_fetch=lambda season: done) == 1


    def test_a_polling_run_asks_fotmob_when_pitchapi_is_down(self, tmp_path):
        root = tmp_path / "normalized"
        kickoff = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=110)
        self._seed(root, kickoff)
        asked = []

        def down(season):
            raise FetchError("PitchAPI down")
        refresh_matches(root, season=2026, leagues=["eliteserien"], fotmob_fallback=False, today=TODAY,
                        fetch=lambda *a, **k: asked.append(1) or raw_payload({f"{i:04d}" for i in range(1, 240)}),
                        pitch_fetch=down)
        assert asked == [1]

    def test_a_paused_match_is_not_postponed(self, tmp_path):
        root = tmp_path / "normalized"
        kickoff = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=110)
        last = self._seed(root, kickoff)
        off: set = set()
        refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob, off_out=off,
                        fotmob_fallback=False, today=TODAY,
                        pitch_fetch=lambda season: self._pitch(last, "interrupted", kickoff))
        assert off == set()

    def test_the_same_pitchapi_list_twice_changes_nothing(self, tmp_path):
        root = tmp_path / "normalized"
        planned = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)
        last = self._seed(root, planned)
        rows = self._pitch(last, "not_started", planned)
        refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob,
                        pitch_fetch=lambda season: rows, today=TODAY)
        (tmp_path / "lineups_confirmed.json").write_text(json.dumps({"matches": {"0240": {"home": {}}}, "none": []}))
        first = (root / "eliteserien_2026_matches.json").read_text(encoding="utf-8")
        refresh_matches(root, season=2026, leagues=["eliteserien"], fetch=self._no_fotmob,
                        pitch_fetch=lambda season: rows, today=TODAY)
        assert (root / "eliteserien_2026_matches.json").read_text(encoding="utf-8") == first
        assert "0240" in json.loads((tmp_path / "lineups_confirmed.json").read_text())["matches"]


def test_fotmob_names_the_xi_pitchapi_has_not_confirmed(tmp_path):
    from elitetracker.normalize.matches import Match

    now = datetime(2027, 4, 4, 15, 52, tzinfo=timezone.utc)
    upcoming = Match(match_id="9", date="2027-04-04", time="18:00", home="Viking", away="Brann", home_goals=None,
                     away_goals=None, played=False, kickoff_utc="2027-04-04T16:00:00Z", round=2,
                     home_id="8478", away_id="8468")
    before = Match(match_id="8", date="2027-03-30", time="18:00", home="Viking", away="Brann", home_goals=1,
                   away_goals=0, played=True, kickoff_utc="2027-03-30T16:00:00Z", round=1,
                   home_id="8478", away_id="8468")
    played = {"matches": {"8": {"home": {"starters": [["p_ost", "Arild Østbø", 11, "1"]]},
                                "away": {"starters": [["p_kn", "Mathias Knudsen", 11, "1"]]}}}, "none": []}
    (tmp_path / "lineups.json").write_text(json.dumps(played), encoding="utf-8")

    def side(keeper):
        return {"formation": "4-3-3", "starters": [{"id": 100 + i, "name": keeper if i == 0 else f"New Player {i}",
                                                     "positionId": 11 if i == 0 else 30 + i, "shirtNumber": str(i + 1)}
                                                    for i in range(11)]}
    page = {"content": {"lineup": {"lineupType": "standard", "homeTeam": side("Arild Ostbo"), "awayTeam": side("M. Knudsen")}}}
    path = tmp_path / "lineups_confirmed.json"
    assert refresh.update_fotmob_xis([upcoming, before], path, tmp_path / "lineups.json", now=now,
                                     fetch=lambda mid: page) == 1
    stored = json.loads(path.read_text(encoding="utf-8"))["matches"]["9"]
    assert stored["source"] == "fotmob"
    assert stored["home"]["starters"][0][0] == "p_ost"            # the model's player, by folded name
    assert stored["away"]["starters"][0][0] == "p_kn"             # by a surname unique in the club
    assert stored["home"]["starters"][1][0] == "fotmob:101"       # never listed by PitchAPI
    # predicted, or outside the last twelve minutes: nothing asked or stored
    assert refresh.update_fotmob_xis([upcoming], tmp_path / "other.json", tmp_path / "lineups.json",
                                     now=now - timedelta(minutes=30), fetch=lambda mid: 1 / 0) == 0
    predicted = {"content": {"lineup": {**page["content"]["lineup"], "lineupType": "predicted"}}}
    assert refresh.update_fotmob_xis([upcoming], tmp_path / "other.json", tmp_path / "lineups.json", now=now,
                                     fetch=lambda mid: predicted) == 0


def _obos_file(tmp_path, kickoff):
    record = {"match_id": "7", "date": kickoff.date().isoformat(), "time": "12:00", "home": "A", "away": "B",
              "home_goals": None, "away_goals": None, "played": False,
              "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z"), "round": 1, "home_id": "a", "away_id": "b"}
    (tmp_path / "obosligaen_2026_matches.json").write_text(json.dumps([record]), encoding="utf-8")


def test_obos_is_asked_at_four_minutes_in_its_full_time_window(tmp_path, monkeypatch):
    """Polls every 35 seconds from +100 to +150 ask fotmob for OBOS four times: +114, +117, +120, +130."""
    kickoff = datetime(2027, 4, 4, 13, 0, tzinfo=timezone.utc)
    _obos_file(tmp_path, kickoff)
    state = tmp_path / "probes.json"
    monkeypatch.setenv("OBOS_PROBE_STATE", str(state))
    asked = []
    now = kickoff + timedelta(minutes=100)
    while now < kickoff + timedelta(minutes=150):
        if refresh._needs_refresh("obosligaen", 2026, tmp_path, now, fixture_check=False):
            asked.append(round((now - kickoff).total_seconds() / 60, 1))
            _, taken = refresh._probe_state()
            matches = refresh.load_matches(tmp_path / "obosligaen_2026_matches.json")
            state.write_text(json.dumps(sorted(taken | refresh._due_probes(matches, now))))
        now += timedelta(seconds=35)
    assert [int(m) for m in asked] == [114, 117, 120, 130]
    assert all(m - int(m) < 0.6 for m in asked)                       # within 35 seconds of each minute


def test_obos_late_and_long_overdue(tmp_path, monkeypatch):
    monkeypatch.delenv("OBOS_PROBE_STATE", raising=False)
    kickoff = datetime(2027, 4, 4, 13, 0, tzinfo=timezone.utc)
    _obos_file(tmp_path, kickoff)
    asked = lambda minutes: refresh._needs_refresh("obosligaen", 2026, tmp_path, kickoff + timedelta(minutes=minutes),  # noqa: E731
                                                   fixture_check=False)
    assert not asked(100) and not asked(140) and asked(190) and not asked(200) and asked(250)
    assert refresh._needs_refresh("obosligaen", 2026, tmp_path, datetime(2027, 4, 5, 6, 5, tzinfo=timezone.utc),
                                  fixture_check=False)                 # 17 hours on, at the 06 UTC check


class TestSquadsComeLast:
    """The squad pages take two minutes, so a scheduled run pushes its results before it asks for them."""

    NOON = datetime(2026, 10, 3, 12, 0, tzinfo=timezone.utc)

    def _root(self, tmp_path, kickoff):
        root = tmp_path / "normalized"
        root.mkdir()
        row = {"match_id": "1", "date": "2026-10-03", "time": "18:00", "home": "A", "away": "B", "home_goals": None,
               "away_goals": None, "played": False, "home_id": "1", "away_id": "2",
               "kickoff_utc": kickoff.strftime("%Y-%m-%dT%H:%M:%SZ")}
        (root / "eliteserien_2026_matches.json").write_text(json.dumps([row]), encoding="utf-8")
        return root

    def _asked(self, monkeypatch):
        asked = []
        monkeypatch.setattr(refresh, "update_squads", lambda matches, path: asked.append(path) or 0)
        return asked

    def test_asked_for_when_nothing_else_is_due(self, monkeypatch, tmp_path):
        asked = self._asked(monkeypatch)
        root = self._root(tmp_path, self.NOON + timedelta(hours=9))
        assert refresh._squads_only(root, 2026, now=self.NOON) == 0
        assert asked == [tmp_path / "squads.json"]

    def test_the_qualifyings_crests_come_with_them_in_the_summers_check_hours(self, monkeypatch, tmp_path):
        self._asked(monkeypatch)
        root, asked = self._root(tmp_path, self.NOON + timedelta(days=9)), []
        monkeypatch.setattr(refresh, "fetch_crests", lambda data: asked.append(1) or 0)
        for month, hour in ((10, 6), (7, 12), (7, 6)):
            refresh._squads_only(root, 2026, now=datetime(2026, month, 20, hour, 8, tzinfo=timezone.utc))
        assert asked == [1]

    @pytest.mark.parametrize("since_kickoff", [98, 110])      # full time is near; a result is being waited for
    def test_left_for_later_around_full_time(self, monkeypatch, tmp_path, since_kickoff):
        asked = self._asked(monkeypatch)
        root = self._root(tmp_path, self.NOON - timedelta(minutes=since_kickoff))
        assert refresh._squads_only(root, 2026, now=self.NOON) == 0
        assert asked == []

    def test_the_two_flags_exclude_each_other(self):
        with pytest.raises(SystemExit):
            refresh.main(["--no-squads", "--squads-only"])


class TestEuropeInTheRefresh:
    """Nothing European stops the Norwegian leagues, nor the other way round, and nothing the site cannot build is stored."""

    CHECK = datetime(2027, 2, 1, 6, 5, tzinfo=timezone.utc)

    def _root(self, tmp_path):
        rows = json.loads((Path(__file__).parent / "fixtures" / "champions-league-2025.json").read_text(encoding="utf-8"))
        rows = [[*r, f"m{i}"] for i, r in enumerate(rows)]
        names = {c: [c, None] for r in rows for c in r[1:3]}
        (tmp_path / "europe.json").write_text(json.dumps({"season": 2025, "checked": "x", "clubs": {"Bodø/Glimt": "8402"}, "matches": [],
                                                          "all": {"cl": rows}, "names": names}), encoding="utf-8")
        (tmp_path / "europe").mkdir()
        root = tmp_path / "normalized"
        root.mkdir()
        return root

    def test_a_step_that_breaks_the_pages_is_put_back(self, tmp_path, capsys):
        self._root(tmp_path)
        path = tmp_path / "europe.json"
        before = path.read_bytes()

        def step(broken):
            data = json.loads(before)
            data["all"]["cl"][-1][1] = "t_tbd" if broken else data["all"]["cl"][-1][1]
            data["checked"] = "y"
            path.write_text(json.dumps(data), encoding="utf-8")
            return 1

        assert refresh._europe_step(tmp_path, lambda: step(True)) == 0 and path.read_bytes() == before
        assert "::warning::Europe: put back" in capsys.readouterr().out
        assert refresh._europe_step(tmp_path, lambda: step(False)) == 1 and b'"y"' in path.read_bytes()

    def test_of_the_matches_files_only_the_bad_one_goes(self, tmp_path):
        self._root(tmp_path)
        good, bad = (tmp_path / "europe" / f"{refresh.europe_view.match_key(m)}.json" for m in ("m0", "m1"))

        def step():
            good.write_text(json.dumps({"referee": "R", "stadium": None, "extras": None, "lineups": None}), encoding="utf-8")
            bad.write_text("[1", encoding="utf-8")
            return 2

        refresh._europe_step(tmp_path, step)
        assert json.loads(good.read_text(encoding="utf-8"))["referee"] == "R" and json.loads(bad.read_text(encoding="utf-8")) == refresh.NO_DETAILS

    def test_an_error_in_one_step_leaves_the_others(self, monkeypatch, tmp_path, capsys):
        root, asked = self._root(tmp_path), []

        def broken(*a, **k):
            raise RuntimeError("boom")

        for name in ("update_europe", "update_shootouts", "update_details", "update_qualifying", "update_coefficients"):
            monkeypatch.setattr(refresh, name, broken if name == "update_europe" else lambda *a, name=name, **k: asked.append(name) or 0)
        refresh.refresh_europe(root, 2026, [], None, "k", now=self.CHECK)
        assert asked == ["update_shootouts", "update_details", "update_qualifying", "update_coefficients"] and "boom" in capsys.readouterr().out
        asked.clear()
        refresh.refresh_europe(root, 2026, [], None, "k", now=self.CHECK, fotmob=False)
        assert asked == ["update_details", "update_coefficients"]

    def test_fotmob_down_still_fails_the_run_but_after_europe(self, monkeypatch, tmp_path):
        asked = []

        def down(*a, **k):
            raise refresh.FetchError("HTTP 403")

        (tmp_path / "eliteserien_2026_matches.json").write_text("[]", encoding="utf-8")
        monkeypatch.setattr(refresh, "refresh_matches", down)
        for name in ("refresh_uefa_rank", "refresh_playoffs", "refresh_survival"):
            monkeypatch.setattr(refresh, name, lambda *a: pytest.fail("fotmob asked again"))
        monkeypatch.setattr(refresh, "refresh_europe", lambda *a, fotmob: asked.append(fotmob))
        with pytest.raises(refresh.FetchError):
            refresh.main(["--root", str(tmp_path), "--season", "2026"])
        assert asked == [False]
