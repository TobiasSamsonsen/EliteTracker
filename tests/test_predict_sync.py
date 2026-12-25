"""The hourly Predict job, end to end against an in-memory store."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from elitetracker.normalize.matches import Match
from elitetracker.predict import boards, sync
from elitetracker.predict.scoring import score_match
from elitetracker.public_ids import match_public_id
from elitetracker.sources.firestore import Write
from tests.predict_fakes import FakeStore

SEASON = 2027
T0 = datetime(2027, 4, 4, 12, 0, tzinfo=timezone.utc)        # round 1's first kick-off
KEY = f"{SEASON}_eliteserien_1"


def match(mid, home, away, kickoff, played=False, goals=None, rnd=1, slug_ids=("h", "a")):
    return Match(match_id=str(mid), date=kickoff.date().isoformat(), time="12:00", home=home, away=away,
                 home_goals=goals[0] if goals else None, away_goals=goals[1] if goals else None, played=played,
                 kickoff_utc=kickoff.isoformat().replace("+00:00", "Z"), round=rnd,
                 home_id=f"{home}-id", away_id=f"{away}-id")


def season(played=()):
    """Round 1 of both divisions: three matches in Eliteserien, one in OBOS."""
    goals = dict(played)
    es = [match(101, "A", "B", T0, 101 in goals, goals.get(101)),
          match(102, "C", "D", T0 + timedelta(hours=3), 102 in goals, goals.get(102)),
          match(103, "E", "F", T0 + timedelta(days=1), 103 in goals, goals.get(103))]
    obos = [match(201, "G", "H", T0 + timedelta(hours=1), 201 in goals, goals.get(201))]
    return {"eliteserien": es, "obosligaen": obos}


REPORT = {"eliteserien": {"model": {"version": "elo-v99.0"},
                          "fixtures": [{"match_id": "101", "home_win": 0.5, "draw": 0.25, "away_win": 0.25},
                                       {"match_id": "102", "home_win": 0.3, "draw": 0.3, "away_win": 0.4}]},
          "obosligaen": {"model": {"version": "elo-v99.0"}, "fixtures": []}}


def put_entry(store, uid, key, slots, when):
    store.docs[f"entries/{uid}/rounds/{key}"] = {
        "curve": 1, "r": key,
        "p": {s: {"g": g, "k": 10, "h": h, "d": d, "a": a, "t": when} for s, (g, h, d, a) in slots.items()}}


def go(store, now, matches, tmp_path, **kwargs):
    return sync.run(store, now=now, matches_by_slug=matches, season=SEASON, report=kwargs.pop("report", REPORT),
                    data_dir=tmp_path / "predict", **kwargs)


def test_fixtures_get_stable_slots_and_a_seven_day_window(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(days=10), season(), tmp_path)
    doc = store.docs[f"fixtures/{KEY}"]
    assert [doc["slots"][s]["id"] for s in ("s1", "s2", "s3")] == [match_public_id(m) for m in ("101", "102", "103")]
    assert doc["closes"] == T0 and doc["opens"] == T0 - timedelta(days=7)
    assert store.docs[f"fixtures/{SEASON}_obosligaen_1"]["slots"]["s1"]["id"] == match_public_id("201")
    # a second run changes nothing in fixtures
    before = len(store.writes_to("fixtures/"))
    go(store, T0 - timedelta(days=9), season(), tmp_path)
    assert len(store.writes_to("fixtures/")) == before


def test_a_postponed_match_keeps_its_slot(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(days=3), season(), tmp_path)
    later = season()
    later["eliteserien"][0] = match(101, "A", "B", T0 + timedelta(days=30))   # moved to the end of the month
    go(store, T0 - timedelta(days=2), later, tmp_path)
    doc = store.docs[f"fixtures/{KEY}"]
    assert doc["slots"]["s1"]["id"] == match_public_id("101") and doc["slots"]["s1"]["kickoff"] == T0 + timedelta(days=30)
    assert doc["closes"] == T0 + timedelta(hours=3)


def test_the_model_odds_are_kept_fresh_until_kickoff_and_the_last_run_before_it_holds_the_final_ones(tmp_path):
    store = FakeStore()
    locked = tmp_path / "predict" / "locked_odds.json"
    summary = go(store, T0 - timedelta(hours=30), season(), tmp_path)
    snaps = json.loads(locked.read_text())
    assert summary["snapshots"] == 2 and snaps["101"]["h"] == 0.5 and snaps["101"]["v"] == "elo-v99.0"   # inside the window
    assert go(store, T0 - timedelta(hours=29), season(), tmp_path)["snapshots"] == 0            # unchanged odds: no rewrite
    newer = {**REPORT, "eliteserien": {**REPORT["eliteserien"], "fixtures": [
        {"match_id": "101", "home_win": 0.6, "draw": 0.2, "away_win": 0.2},
        {"match_id": "102", "home_win": 0.3, "draw": 0.3, "away_win": 0.4}]}}
    assert go(store, T0 - timedelta(hours=1), season(), tmp_path, report=newer)["snapshots"] == 1
    assert json.loads(locked.read_text())["101"]["h"] == 0.6            # the last run before kick-off is the one kept
    # later published odds (a new run) do not overwrite once the match has started
    changed = {**REPORT, "eliteserien": {**REPORT["eliteserien"], "fixtures": [
        {"match_id": "101", "home_win": 0.9, "draw": 0.05, "away_win": 0.05}]}}
    go(store, T0 + timedelta(minutes=1), season(), tmp_path, report=changed)
    assert json.loads(locked.read_text())["101"]["h"] == 0.6
    # a match further off than the window (four days) has no snapshot yet
    assert go(FakeStore(), T0 - timedelta(days=6), season(), tmp_path / "far")["snapshots"] == 0


def test_the_locked_odds_are_saved_even_if_the_commit_fails(tmp_path):
    class Failing(FakeStore):
        def commit(self, writes, batch=400):
            raise RuntimeError("firestore down")
    with pytest.raises(RuntimeError):
        go(Failing(), T0 - timedelta(hours=2), season(), tmp_path)
    assert "101" in json.loads((tmp_path / "predict" / "locked_odds.json").read_text())


def test_the_shadow_crowd_is_the_one_from_the_last_run_before_kickoff(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=3), season(), tmp_path)                       # snapshots 101
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
    summary = go(store, T0 - timedelta(minutes=30), season(), tmp_path)           # the last run before 101 kicks off
    shadow = json.loads((tmp_path / "predict" / "shadow.json").read_text())
    assert summary["shadow"] == 1 and shadow["101"]["n"] == 6 and "201" not in shadow    # 201 has no odds snapshot
    put_entry(store, "late", KEY, {"s1": (300, 90, 5, 5)}, T0 - timedelta(minutes=10))   # a pick after that run, before kick-off
    go(store, T0 + timedelta(minutes=5), season(), tmp_path)
    crowd = json.loads((tmp_path / "predict" / "crowd.json").read_text())
    shadow_after = json.loads((tmp_path / "predict" / "shadow.json").read_text())
    assert crowd["101"]["n"] == 7 and shadow_after["101"]["n"] == 6           # the final crowd has it; the shadow does not
    assert shadow_after["101"]["delta"] == shadow["101"]["delta"]


def test_a_dry_run_leaves_the_shadow_file_alone(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(minutes=30), season(), tmp_path, dry_run=True)
    assert not (tmp_path / "predict").exists()


def test_the_crowd_percentages_round_to_tenths_that_add_to_a_hundred():
    for means in [(33.3333, 33.3333, 33.3334), (45.55, 27.25, 27.2), (10 / 3, 10 / 3, 100 - 20 / 3), (62.5, 12.5, 25.0)]:
        assert sum(sync.tenths(*means)) == pytest.approx(100.0)
    assert sync.tenths(57.5, 20.0, 22.5) == (57.5, 20.0, 22.5)
    assert sync.tenths(33.34, 33.33, 33.33)[0] == 33.4


def test_the_round_index_carries_kickoffs_and_how_much_is_scored(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    first = next(r for r in store.docs["meta/rounds"]["rounds"] if r["key"] == KEY)
    assert first["ks"] == [T0, T0 + timedelta(hours=3), T0 + timedelta(days=1)] and first["settled"] == 0
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
    before = len(store.writes_to("meta/rounds"))
    go(store, T0 + timedelta(hours=5), season(played={101: (1, 0)}), tmp_path)        # one match settles: the index follows
    assert next(r for r in store.docs["meta/rounds"]["rounds"] if r["key"] == KEY)["settled"] == 1
    count = len(store.writes_to("meta/rounds"))
    assert count == before + 1
    go(store, T0 + timedelta(hours=6), season(played={101: (1, 0)}), tmp_path)        # nothing new: no rewrite
    assert len(store.writes_to("meta/rounds")) == count


def test_a_league_joined_between_matches_gets_its_board_at_once_and_only_once(tmp_path):
    store = FakeStore()
    store.docs["users/u0"] = {"nick": "Navn_u0", "hidden": False, "created": T0 - timedelta(days=9)}
    store.docs["users/u1"] = {"nick": "Navn_u1", "hidden": False, "created": T0 - timedelta(days=9)}
    store.docs["leagues/ABCD2345"] = {"name": "Kontoret", "owner": "u0", "created": T0 - timedelta(days=5)}
    store.docs["leagues/ABCD2345/members/u0"] = {"joined": T0 - timedelta(days=5)}
    summary = go(store, T0 - timedelta(days=4), season(), tmp_path)                  # no match has settled
    assert "league_ABCD2345" in summary["boards"] and store.docs["boards/league_ABCD2345"]["name"] == "Kontoret"
    writes = len(store.writes_to("boards/league_ABCD2345"))
    go(store, T0 - timedelta(days=3), season(), tmp_path)                            # nobody new: nothing rebuilt
    assert len(store.writes_to("boards/league_ABCD2345")) == writes
    store.docs["leagues/ABCD2345/members/u1"] = {"joined": T0 - timedelta(days=2, hours=12)}
    store.docs["leagues/EFGH6789"] = {"name": "Andre", "owner": "u1", "created": T0 - timedelta(days=2)}
    store.docs["leagues/EFGH6789/members/u1"] = {"joined": T0 - timedelta(days=2)}
    summary = go(store, T0 - timedelta(days=1), season(), tmp_path)
    assert sorted(b for b in summary["boards"] if b.startswith("league_")) == ["league_ABCD2345", "league_EFGH6789"]
    assert len(store.writes_to("boards/league_ABCD2345")) == writes + 1


def test_a_league_board_is_kept_per_season_and_the_season_before_does_not_overwrite_the_current_one(tmp_path):
    store = FakeStore()
    store.docs["leagues/ABCD2345"] = {"name": "Kontoret", "owner": "u0", "created": T0 - timedelta(days=5)}
    store.docs["leagues/ABCD2345/members/u0"] = {"joined": T0 - timedelta(days=5)}
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    assert store.docs[f"boards/league_{SEASON}_ABCD2345"]["season"] == SEASON and store.docs["boards/league_ABCD2345"]["season"] == SEASON
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
        store.docs[f"users/u{i}"] = {"nick": f"Navn_u{i}", "hidden": False, "created": T0 - timedelta(days=9)}
    store.docs["boards/league_ABCD2345"]["season"] = SEASON + 1                  # the next season's board has taken the page's id
    sync.run(store, now=T0 + timedelta(hours=5), matches_by_slug=season(played={101: (1, 0)}), season=SEASON, report=REPORT,
             data_dir=tmp_path / "predict", purge=False, publish=False)     # the season before, scored late
    assert store.docs["boards/league_ABCD2345"]["season"] == SEASON + 1
    assert store.docs[f"boards/league_{SEASON}_ABCD2345"]["rows"]


def test_a_missing_members_index_warns_instead_of_stopping_the_job(tmp_path):
    from elitetracker.sources.firestore import FirestoreError

    class NoIndex(FakeStore):
        def query_group_after(self, *args, **kwargs):
            raise FirestoreError("the query requires an index", 400)
    summary = go(NoIndex(), T0 - timedelta(days=4), season(), tmp_path)
    assert any("members.joined" in w for w in summary["warnings"])


def test_a_purge_removes_only_the_memberships_the_profile_lists(tmp_path):
    store = FakeStore()
    store.docs["users/u1"] = {"nick": "Tipper_1", "hidden": False, "created": T0 - timedelta(days=9),
                              "leagues": ["ABCD2345", "../not/a/code"]}
    store.docs["nicknames/tipper_1"] = {"uid": "u1"}
    for code in ("ABCD2345", "EFGH6789"):
        store.docs[f"leagues/{code}"] = {"name": code, "owner": "x", "created": T0}
    store.docs["leagues/ABCD2345/members/u1"] = {"joined": T0}
    store.docs["leagues/EFGH6789/members/u1"] = {"joined": T0}      # not on the profile: not touched
    store.docs["deleteRequests/u1"] = {"at": T0}
    deleted = [w.path for w in sync.purge_user(store, "u1")]
    assert "leagues/ABCD2345/members/u1" in deleted and "leagues/EFGH6789/members/u1" not in deleted
    assert not any("not/a" in path for path in deleted) and "users/u1" in deleted


def test_a_season_that_has_just_ended_is_finished_without_touching_the_current_ones_documents(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(days=20), season(), tmp_path)
    index_writes = len(store.writes_to("meta/rounds"))
    table_writes = len(store.writes_to("tablegames/"))
    store.docs["deleteRequests/u9"] = {"at": T0}
    summary = sync.run(store, now=T0 - timedelta(days=19), matches_by_slug=season(), season=SEASON, report=REPORT,
                       data_dir=tmp_path / "predict", publish=False)
    assert summary["purged"] == [] and "deleteRequests/u9" in store.docs      # deletions belong to the current pass
    assert len(store.writes_to("meta/rounds")) == index_writes and len(store.writes_to("tablegames/")) == table_writes


def test_a_settled_round_is_scored_boards_are_built_and_a_rerun_is_idempotent(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)          # opens the round, snapshots 101
    for i in range(6):                                              # six players tip match 101 (slot s1)
        put_entry(store, f"u{i}", KEY, {"s1": (0, 70 - i * 5, 20, 10 + i * 5)}, T0 - timedelta(days=2))
    for i in range(6):
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": i == 5, "created": T0 - timedelta(days=30)}
    summary = go(store, T0 + timedelta(hours=5), season(played={101: (2, 0)}), tmp_path)
    assert KEY in summary["rounds"] and summary["scored_players"] == 6   # (the other division's kicked-off match is aggregated too)
    # the crowd aggregate for the match that kicked off (six players: published)
    crowd = json.loads((tmp_path / "predict" / "crowd.json").read_text())
    assert crowd["101"]["n"] == 6 and crowd["101"]["h"] == pytest.approx(57.5)
    # a player's stats are the same numbers score_match gives for the match
    expected = score_match({f"u{i}": (70 - i * 5, 20, 10 + i * 5) for i in range(6)}, (0.5, 0.25, 0.25), "home_win")
    mine = store.docs["stats/u0"]["rounds"][KEY]
    assert mine["n"] == 1 and mine["m"] == 3
    assert mine["ab"] == pytest.approx(expected["players"]["u0"]["acc_brier"], abs=1e-5)
    # the board lists visible players, the model and the crowd; the hidden player is counted but not shown
    board = store.docs[f"boards/season_{SEASON}_eliteserien"]
    kinds = [r["kind"] for r in board["rows"]]
    assert kinds.count("player") == 5 and "model" in kinds and "crowd" in kinds
    assert board["players"] == 6 and len(board["pct"]) == 101
    assert board["rows"][0]["rank"] == 1 and all("uid" not in r for r in board["rows"])
    assert store.docs["meta/sync"]["scored"][KEY] == 1
    # the cheap documents the page reads: the round index and the reveal for the round
    index = store.docs["meta/rounds"]
    assert index["season"] == SEASON and {r["key"] for r in index["rounds"]} == {KEY, f"{SEASON}_obosligaen_1"}
    assert next(r for r in index["rounds"] if r["key"] == KEY)["last"] == T0 + timedelta(days=1)   # the page's "round is over"
    reveal = store.docs[f"reveal/{KEY}"]["matches"]
    assert set(reveal) == {"s1", "s2"}                               # the matches that have kicked off (s3 is tomorrow)
    assert reveal["s1"]["model"] == {"h": 0.5, "d": 0.25, "a": 0.25, "v": "elo-v99.0"}
    assert reveal["s1"]["crowd"]["n"] == 6 and reveal["s1"]["result"] == {"hg": 2, "ag": 0}
    assert json.loads((tmp_path / "predict" / "crowd.json").read_text())["101"]["med"]["b"] > 0   # the field's median, once settled
    # a second run with the same data does no scoring and rewrites no stats
    stats_writes = len(store.writes_to("stats/"))
    again = go(store, T0 + timedelta(hours=6), season(played={101: (2, 0)}), tmp_path)
    assert again["rounds"] == [] and len(store.writes_to("stats/")) == stats_writes


def test_a_match_publishes_crowd_aggregate_from_one_player_and_hides_empty(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    put_entry(store, "u0", KEY, {"s1": (0, 40, 30, 30)}, T0 - timedelta(days=1))
    go(store, T0 + timedelta(hours=4), season(), tmp_path)
    crowd = json.loads((tmp_path / "predict" / "crowd.json").read_text())
    assert crowd["101"]["n"] == 1 and crowd["101"]["h"] == pytest.approx(40.0)
    assert crowd["102"] == {"hidden": True}


def test_a_played_match_without_a_snapshot_is_reported_not_scored(tmp_path):
    store = FakeStore()
    put_entry(store, "u1", KEY, {"s1": (0, 40, 30, 30)}, T0 - timedelta(days=1))
    summary = go(store, T0 + timedelta(hours=5), season(played={101: (1, 1)}), tmp_path)   # no earlier run: no snapshot
    assert "101" in summary["unscorable"] and "rounds" not in store.docs.get("stats/u1", {})   # tipped, never scored


def test_a_deletion_request_erases_the_player_and_strips_the_boards(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": False, "created": T0 - timedelta(days=30)}
        store.docs[f"nicknames/tipper_{i}"] = {"uid": f"u{i}"}
    go(store, T0 + timedelta(hours=5), season(played={101: (1, 0)}), tmp_path)
    mark = boards.uid_hash("u2")
    assert any(r["u"] == mark for r in store.docs[f"boards/season_{SEASON}_eliteserien"]["rows"])
    store.docs["deleteRequests/u2"] = {"at": T0}
    store.docs["tables/u2/picks/x"] = {"order": []}
    go(store, T0 + timedelta(hours=7), season(played={101: (1, 0)}), tmp_path)
    assert not [p for p in store.docs if "u2" in p.split("/") or p == "nicknames/tipper_2"]
    for board_doc in (d for p, d in store.docs.items() if p.startswith("boards/")):
        assert all(r["u"] != mark for r in board_doc["rows"])


def test_a_deletion_in_a_scoring_run_does_not_write_the_old_boards_back(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25), "s2": (0, 50, 25, 25)}, T0 - timedelta(days=1))
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": False, "created": T0 - timedelta(days=30)}
        store.docs[f"nicknames/tipper_{i}"] = {"uid": f"u{i}"}
    go(store, T0 + timedelta(hours=5), season(played={101: (1, 0)}), tmp_path)
    board = f"boards/season_{SEASON}_eliteserien"
    before = next(r for r in store.docs[board]["rows"] if r["u"] == boards.uid_hash("u0"))
    store.docs["deleteRequests/u2"] = {"at": T0}
    go(store, T0 + timedelta(hours=8), season(played={101: (1, 0), 102: (0, 2)}), tmp_path)      # a second match settles in the same run
    rows = store.docs[board]["rows"]
    after = next(r for r in rows if r["u"] == boards.uid_hash("u0"))
    assert after["n"] == before["n"] + 1, "the board of the second match, not the stale one from the first"
    assert all(r["u"] != boards.uid_hash("u2") for r in rows)
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))


def test_one_run_names_each_document_once_in_a_commit(tmp_path):
    """The real service is stricter than the emulator about a document written twice in one commit
    (meta/sync was: once per fixture on the first run)."""
    store = FakeStore()
    go(store, T0 - timedelta(days=10), season(), tmp_path)
    paths = [w.path for w in store.commits[-1]]
    assert paths.count("meta/sync") == 1
    assert store.docs["meta/sync"]["fixtures"]["standings"] and len(store.docs["meta/sync"]["fixtures"]) >= 3


def test_an_account_unused_for_24_months_goes_but_its_past_board_row_stays(tmp_path):
    store = FakeStore()
    old = T0 - timedelta(days=800)
    store.docs["users/old"] = {"nick": "Gamle_Ola", "hidden": False, "created": old}
    store.docs["nicknames/gamle_ola"] = {"uid": "old"}
    store.docs["stats/old"] = {"rounds": {"2025_eliteserien_1": {"n": 1}}, "last": old}
    store.docs["entries/old/rounds/2025_eliteserien_1"] = {"p": {}, "r": "2025_eliteserien_1"}
    store.docs["boards/season_2025_eliteserien"] = {"rows": [{"u": boards.uid_hash("old"), "nick": "Gamle_Ola", "rank": 1}]}
    store.docs["users/new"] = {"nick": "Ny_Pia", "hidden": False, "created": T0 - timedelta(days=5)}
    store.docs["feedback/a"] = {"text": "gammel", "at": T0 - timedelta(days=400)}          # the contact form: 12 months
    store.docs["feedback/b"] = {"text": "ny", "at": T0 - timedelta(days=300)}
    summary = go(store, T0 - timedelta(days=3), season(), tmp_path)
    assert summary["purged"] == ["old"]
    assert "feedback/a" not in store.docs and "feedback/b" in store.docs
    assert "users/old" not in store.docs and "stats/old" not in store.docs and "users/new" in store.docs
    assert "entries/old/rounds/2025_eliteserien_1" not in store.docs and "nicknames/gamle_ola" not in store.docs
    assert store.docs["boards/season_2025_eliteserien"]["rows"][0]["nick"] == "Gamle_Ola"
    # the sweep runs once a week: it lists every profile and stats document
    store.docs["users/old2"] = {"nick": "Gamle_Per", "hidden": False, "created": old}
    assert go(store, T0 - timedelta(days=3, hours=-1), season(), tmp_path)["purged"] == []
    assert go(store, T0 - timedelta(days=3, hours=-1) + sync.timedelta(days=sync.SWEEP_EVERY_DAYS), season(), tmp_path)["purged"] == ["old2"]


def test_reported_or_blocked_names_are_hidden_from_the_boards(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    names = {"u0": "Greit_Navn", "u1": "Rapportert", "u2": "Sh1t_Show"}
    for i, (uid, nick) in enumerate(names.items()):
        put_entry(store, uid, KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
        store.docs[f"users/{uid}"] = {"nick": nick, "hidden": False, "created": T0 - timedelta(days=9)}
    for who in ("a", "b", "c"):
        store.docs[f"reports/{who}"] = {"nickLower": "rapportert", "by": who}
    go(store, T0 + timedelta(hours=5), season(played={101: (1, 0)}), tmp_path)
    shown = [r["nick"] for r in store.docs[f"boards/season_{SEASON}_eliteserien"]["rows"] if r["kind"] == "player"]
    assert shown == ["Greit_Navn"]


def test_mini_league_boards_cover_only_their_members(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    for uid in ("u0", "u1", "u2"):
        put_entry(store, uid, KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
        store.docs[f"users/{uid}"] = {"nick": f"Navn_{uid}", "hidden": False, "created": T0 - timedelta(days=9)}
    store.docs["leagues/ABCD2345"] = {"name": "Kontoret", "owner": "u0", "created": T0}
    store.docs["leagues/ABCD2345/members/u0"] = {"joined": T0}
    store.docs["leagues/ABCD2345/members/u1"] = {"joined": T0}
    go(store, T0 + timedelta(hours=5), season(played={101: (1, 0)}), tmp_path)
    board = store.docs["boards/league_ABCD2345"]
    assert board["name"] == "Kontoret" and sorted(r["nick"] for r in board["rows"]) == ["Navn_u0", "Navn_u1"]


def test_the_table_game_opens_with_the_fixtures_and_closes_at_the_first_kickoff(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(days=20), season(), tmp_path)
    doc = store.docs[f"tablegames/{SEASON}_eliteserien"]
    assert doc["closes"] == T0 and doc["opens"] == T0 - timedelta(days=20)
    assert doc["clubs"] == sorted(["A-id", "B-id", "C-id", "D-id", "E-id", "F-id"]) and doc["names"]["A-id"] == "A"
    go(store, T0 - timedelta(days=5), season(), tmp_path)
    assert store.docs[f"tablegames/{SEASON}_eliteserien"]["opens"] == T0 - timedelta(days=20)   # the opening day is kept
    go(store, T0 + timedelta(hours=1), season(), tmp_path)    # a ball has been kicked: no new table game doc


def test_dry_run_commits_and_writes_nothing(tmp_path):
    store = FakeStore()
    summary = go(store, T0 - timedelta(hours=2), season(), tmp_path, dry_run=True)
    assert summary["writes"] > 0 and store.docs == {} and not (tmp_path / "predict").exists()


def test_the_table_game_is_scored_when_the_season_is_complete(tmp_path):
    # a four-club division: A wins everything, then B, C, D by results
    def game(mid, home, away, hg, ag, day):
        return match(mid, home, away, T0 + timedelta(days=day), True, (hg, ag), rnd=day + 1)
    played = [game(1, "A", "B", 1, 0, 0), game(2, "C", "D", 1, 0, 1), game(3, "A", "C", 1, 0, 2),
              game(4, "B", "D", 1, 0, 3), game(5, "A", "D", 1, 0, 4), game(6, "B", "C", 1, 0, 5)]
    store = FakeStore()
    data = tmp_path / "predict"
    data.mkdir()
    key = f"{SEASON}_eliteserien"
    (data / "locked_tables.json").write_text(json.dumps({key: ["A-id", "C-id", "B-id", "D-id"]}))
    ids = lambda order: [f"{c}-id" for c in order]
    store.docs[f"tables/u1/picks/{key}"] = {"r": key, "order": ids("ABCD")}   # exactly right
    store.docs[f"tables/u2/picks/{key}"] = {"r": key, "order": ids("DCBA")}   # reversed
    store.docs["users/u1"] = {"nick": "Spot_On", "hidden": False, "created": T0}
    store.docs["users/u2"] = {"nick": "Upside_Down", "hidden": False, "created": T0}
    report = {"eliteserien": {"league": {"bands": [{"first": 1, "last": 1, "tone": "champion"}]}}}
    go_end = lambda days: sync.run(store, now=T0 + timedelta(days=days), matches_by_slug={"eliteserien": played, "obosligaen": []},
                                   season=SEASON, report=report, data_dir=data, purge=False)
    summary = go_end(30)
    assert summary["tables"] == [key]
    assert store.docs["stats/u1"]["tables"][key]["error"] == -6            # footrule 0, champion bonus 6
    board = store.docs[f"boards/tables_{key}"]
    assert board["rows"][0]["nick"] == "Spot_On" and [r["kind"] for r in board["rows"]].count("model") == 1
    assert "tables" not in go_end(31)                                      # scored once only


def test_every_round_scored_gets_its_own_board_and_the_standings_are_published(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 50, 25, 25)}, T0 - timedelta(days=1))
    go(store, T0 + timedelta(hours=5), season(played={101: (2, 0)}), tmp_path)
    assert f"boards/round_{SEASON}_eliteserien_1" in store.docs and f"boards/round_{SEASON}_eliteserien" in store.docs
    assert store.docs[f"boards/round_{SEASON}_eliteserien_1"]["round"] == 1
    standings = store.docs["meta/standings"]
    assert standings["leagues"]["eliteserien"]["order"][0] == "A-id" and standings["leagues"]["eliteserien"]["played"] == 1
    assert standings["leagues"]["eliteserien"]["names"]["A-id"] == "A"
    writes = len(store.writes_to("meta/standings"))
    go(store, T0 + timedelta(hours=6), season(played={101: (2, 0)}), tmp_path)           # nothing played since: not rewritten
    assert len(store.writes_to("meta/standings")) == writes


def test_the_odds_fall_back_to_the_local_build_when_the_live_report_cannot_be_read(tmp_path):
    from elitetracker import predict_sync

    local = tmp_path / "report.json"
    local.write_text(json.dumps({"eliteserien": {"fixtures": []}}), encoding="utf-8")
    report, warning = predict_sync.load_report_or_local("http://127.0.0.1:9/report.json", local=local, retries=())   # nothing listens there
    assert report == {"eliteserien": {"fixtures": []}} and "report.json" in warning
    report, warning = predict_sync.load_report_or_local(str(local), local=local)                          # a path is read as asked
    assert warning is None and report["eliteserien"]["fixtures"] == []
    with pytest.raises(OSError):
        predict_sync.load_report_or_local("http://127.0.0.1:9/report.json", local=tmp_path / "missing.json", retries=())   # no fallback: the error stands


def _fake_reply(payload: dict):
    class _Reply:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return json.dumps(payload).encode("utf-8")

    return _Reply()


def test_load_report_retries_transient_http_5xx_and_succeeds(monkeypatch):
    import urllib.error
    import urllib.request
    from elitetracker import predict_sync

    calls = 0
    slept = []

    def fake_urlopen(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.HTTPError(request.full_url, 500, "Internal Server Error", {}, None)
        if calls == 2:
            raise urllib.error.HTTPError(request.full_url, 503, "Service Unavailable", {}, None)
        return _fake_reply({"ok": True})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    result = predict_sync.load_report("https://example.test/report.json", retries=(1.0, 2.0, 3.0), sleep=slept.append)
    assert result == {"ok": True}
    assert calls == 3
    assert slept == [1.0, 2.0]


def test_load_report_does_not_retry_404(monkeypatch):
    import urllib.error
    import urllib.request
    from elitetracker import predict_sync

    calls = 0
    slept = []

    def fake_urlopen(request, timeout=60):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        predict_sync.load_report("https://example.test/report.json", retries=(1.0, 2.0), sleep=slept.append)
    assert exc_info.value.code == 404
    assert calls == 1
    assert slept == []


def test_load_report_retries_urlerror_and_succeeds(monkeypatch):
    import urllib.error
    import urllib.request
    from elitetracker import predict_sync

    calls = 0
    slept = []

    def fake_urlopen(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.URLError("timed out")
        return _fake_reply({"ok": "after_urlerror"})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    result = predict_sync.load_report("https://example.test/report.json", retries=(1.5,), sleep=slept.append)
    assert result == {"ok": "after_urlerror"}
    assert calls == 2
    assert slept == [1.5]


def test_load_report_or_local_falls_back_after_exhausting_500_retries(monkeypatch, tmp_path):
    import urllib.error
    import urllib.request
    from elitetracker import predict_sync

    calls = 0
    slept = []

    def fake_urlopen(request, timeout=60):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(request.full_url, 500, "Internal Server Error", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    local = tmp_path / "report.json"
    local.write_text(json.dumps({"eliteserien": {"fixtures": [{"match_id": "1"}]}}), encoding="utf-8")

    report, warning = predict_sync.load_report_or_local(
        "https://example.test/report.json",
        local=local,
        retries=(0.5, 1.0),
        sleep=slept.append,
    )
    assert report == {"eliteserien": {"fixtures": [{"match_id": "1"}]}}
    assert warning is not None and "500" in warning
    assert calls == 3
    assert slept == [0.5, 1.0]

    calls = 0
    slept.clear()
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        predict_sync.load_report_or_local(
            "https://example.test/report.json",
            local=tmp_path / "missing.json",
            retries=(0.5,),
            sleep=slept.append,
        )
    assert exc_info.value.code == 500
    assert calls == 2
    assert slept == [0.5]


def test_a_player_who_tipped_a_round_that_has_kicked_off_is_on_the_board_before_a_match_settles(tmp_path):
    store = FakeStore()
    go(store, T0 - timedelta(hours=2), season(), tmp_path)
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 60, 20, 20)}, T0 - timedelta(days=2))
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": False, "created": T0 - timedelta(days=30)}
    store.docs["users/idle"] = {"nick": "Idle_1", "hidden": False, "created": T0 - timedelta(days=30)}
    go(store, T0 + timedelta(hours=1), season(), tmp_path)           # match 101 has kicked off, none is played
    board = store.docs[f"boards/season_{SEASON}_eliteserien"]
    players = [r for r in board["rows"] if r["kind"] == "player"]
    assert len(players) == 6 and all(r["n"] == 0 and r["pts"] == 0 for r in players) and board["players"] == 6
    assert store.docs["stats/u0"]["tipped"] == {KEY: True} and "rounds" not in store.docs["stats/u0"]
    assert f"boards/season_{SEASON}_all" in store.docs and "stats/idle" not in store.docs
    # once a match settles the player is an ordinary scored row, and the placeholder no longer lifts anyone
    go(store, T0 + timedelta(hours=5), season(played={101: (2, 0)}), tmp_path)
    board = store.docs[f"boards/season_{SEASON}_eliteserien"]
    assert [r["n"] for r in board["rows"] if r["kind"] == "player"] == [1] * 6


def test_sync_tracks_reads_dedupes_meta_and_mirrors_nick_without_listing_users(tmp_path):
    class NoListUsers(FakeStore):
        def list(self, collection: str, page_size: int = 300):
            if collection == "users":
                raise AssertionError("list('users') should not be called during scoring/board rebuilds")
            return super().list(collection, page_size)

    store = NoListUsers()
    go(store, T0 - timedelta(hours=2), season(), tmp_path, purge=False)
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 60, 20, 20)}, T0 - timedelta(days=2))
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": False, "created": T0 - timedelta(days=30),
                                    "updatedAt": T0 - timedelta(days=10)}
    # also score obosligaen in the same run to prove stats/{uid} writes stay unique per commit
    put_entry(store, "u0", f"{SEASON}_obosligaen_1", {"s1": (0, 60, 20, 20)}, T0 - timedelta(days=2))
    store.docs["leagues/ABCD2345"] = {"name": "Kontoret", "owner": "u0", "created": T0 - timedelta(days=5)}
    store.docs["leagues/ABCD2345/members/u0"] = {"joined": T0 - timedelta(days=5)}
    store.docs["leagues/ABCD2345/members/u_nostats"] = {"joined": T0 - timedelta(days=5)}
    store.docs["users/u_nostats"] = {"nick": "NoStats", "hidden": False, "created": T0 - timedelta(days=5)}
    store.docs["stats/u_nostats"] = {"tipped": {KEY: True}}

    summary = go(store, T0 + timedelta(hours=5), season(played={101: (2, 0), 201: (1, 1)}), tmp_path, purge=False)
    assert summary["reads"] > 0
    paths = [w.path for w in store.commits[-1]]
    assert len(paths) == len(set(paths))
    assert store.docs["stats/u0"]["nick"] == "Tipper_0" and store.docs["stats/u0"]["hidden"] is False
    league_rows = store.docs["boards/league_ABCD2345"]["rows"]
    assert any(r["nick"] == "NoStats" for r in league_rows)

    # Nickname/hidden update propagates via updatedAt query without listing users
    store.docs["users/u0"]["nick"] = "Renamed_0"
    store.docs["users/u0"]["hidden"] = True
    store.docs["users/u0"]["updatedAt"] = T0 + timedelta(hours=6)
    go(store, T0 + timedelta(hours=8), season(played={101: (2, 0), 102: (1, 0), 201: (1, 1)}), tmp_path, purge=False)
    assert store.docs["stats/u0"]["nick"] == "Renamed_0" and store.docs["stats/u0"]["hidden"] is True
    board = store.docs[f"boards/season_{SEASON}_eliteserien"]
    assert all(r["u"] != boards.uid_hash("u0") for r in board["rows"])

    # Pre-fetched meta skips re-reading meta/sync
    before = store.reads
    idle = sync.run(store, now=T0 + timedelta(hours=9), matches_by_slug=season(played={101: (2, 0), 102: (1, 0), 201: (1, 1)}),
                    season=SEASON, report=REPORT, data_dir=tmp_path / "predict", meta=store.docs["meta/sync"], purge=False)
    assert idle["reads"] == store.reads - before == 1  # only _new_league_members


def test_static_export_writes_public_docs_and_skips_private_league_boards(tmp_path):
    store = FakeStore()
    static_dir = tmp_path / "static"
    for i in range(6):
        put_entry(store, f"u{i}", KEY, {"s1": (0, 60, 20, 20)}, T0 - timedelta(days=2))
        store.docs[f"users/u{i}"] = {"nick": f"Tipper_{i}", "hidden": False, "created": T0 - timedelta(days=30)}
    store.docs["leagues/ABCD2345"] = {"name": "Kontoret", "owner": "u0", "created": T0 - timedelta(days=5)}
    store.docs["leagues/ABCD2345/members/u0"] = {"joined": T0 - timedelta(days=5)}
    store.docs["boards/season_2026_eliteserien"] = {"scope": "season", "rows": []}

    first = sync.run(store, now=T0 + timedelta(hours=5), matches_by_slug=season(played={101: (2, 0)}),
                     season=SEASON, report=REPORT, data_dir=tmp_path / "predict", static_dir=static_dir)
    assert first["static"] > 0
    rounds_json = json.loads((static_dir / "meta" / "rounds.json").read_text(encoding="utf-8"))
    assert rounds_json["rounds"][0]["opens"].endswith("Z")
    assert (static_dir / "meta" / "standings.json").exists()
    assert (static_dir / "fixtures" / f"{KEY}.json").exists()
    assert (static_dir / "reveal" / f"{KEY}.json").exists()
    assert (static_dir / "boards" / f"season_{SEASON}_eliteserien.json").exists()
    assert (static_dir / "boards" / "season_2026_eliteserien.json").exists()  # bootstrapped
    assert not (static_dir / "boards" / "league_ABCD2345.json").exists()
    assert not (static_dir / "boards" / f"league_{SEASON}_ABCD2345.json").exists()

    # Unchanged rerun writes 0 static files
    second = sync.run(store, now=T0 + timedelta(hours=6), matches_by_slug=season(played={101: (2, 0)}),
                      season=SEASON, report=REPORT, data_dir=tmp_path / "predict", static_dir=static_dir)
    assert second["static"] == 0

def test_report_read_back_to_source_ids():
    """build_site publishes hashed match ids and club slugs (public_ids.py); Predict keys by fotmob's."""
    from elitetracker.public_ids import match_public_id

    match = Match(match_id="5105080", date="2026-12-13", time="17:00", home="Viking", away="HamKam",
                  home_goals=None, away_goals=None, played=False, home_id="8478", away_id="8448")
    back = sync.source_ids([match])
    report = {"eliteserien": {"model": {"version": "v9.0"},
                              "fixtures": [{"match_id": match_public_id("5105080"), "home_win": 0.6, "draw": 0.25, "away_win": 0.15}],
                              "table": [{"team_id": "hamkam", "mean_points": 30}, {"team_id": "viking", "mean_points": 50}]}}
    assert sync.report_odds(report, back) == {"5105080": {"h": 0.6, "d": 0.25, "a": 0.15, "v": "v9.0"}}
    assert sync.report_table_order(report, "eliteserien", back) == ["8478", "8448"]


def test_the_browser_gets_the_sites_ids_and_a_table_pick_is_read_back():
    """Predict keys by fotmob's ids; fixtures, reveal, tablegames and standings carry the site's."""
    viking = Match(match_id="5105080", date="2027-04-04", time="12:00", home="Viking", away="HamKam",
                   home_goals=2, away_goals=0, played=True, kickoff_utc="2027-04-04T12:00:00Z", round=1,
                   home_id="8478", away_id="8448")
    slot = sync.published_fixture(sync.build_fixtures({"eliteserien": [viking]}, SEASON)[KEY])["slots"]["s1"]
    assert (slot["id"], slot["home_id"], slot["away_id"]) == (match_public_id("5105080"), "viking", "hamkam")
    reveal = sync.reveal_doc(sync.build_fixtures({"eliteserien": [viking]}, SEASON)[KEY], {"5105080": viking}, {}, {}, T0)
    assert reveal["matches"]["s1"]["id"] == match_public_id("5105080")
    standings = sync.standings_doc({"eliteserien": [viking]}, SEASON)["leagues"]["eliteserien"]
    assert standings["order"] == ["viking", "hamkam"] and standings["names"]["viking"] == "Viking"
    upcoming = Match(**{**viking.__dict__, "played": False, "home_goals": None, "away_goals": None})
    game = sync.build_tablegames({"eliteserien": [upcoming]}, SEASON, T0 - timedelta(days=5), {})[f"{SEASON}_eliteserien"]
    assert game["clubs"] == ["hamkam", "viking"] and game["names"]["hamkam"] == "HamKam"
    with pytest.raises(KeyError):
        sync.public_team("999999")                     # a fotmob number with no slug fails, as in build_site


def test_reveal_documents_written_before_the_sites_ids_are_rewritten_once(tmp_path):
    store = FakeStore()
    go(store, T0 + timedelta(hours=6), season(played={101: (2, 0)}), tmp_path)
    store.docs[f"reveal/{KEY}"]["matches"]["s1"]["id"] = "101"      # as the job wrote it before the switch
    store.docs["meta/sync"].pop("public_ids")
    go(store, T0 + timedelta(hours=7), season(played={101: (2, 0)}), tmp_path)
    assert store.docs[f"reveal/{KEY}"]["matches"]["s1"]["id"] == match_public_id("101")
    assert store.docs["meta/sync"]["public_ids"] == {str(SEASON): True}
    reveals = len(store.writes_to("reveal/"))
    go(store, T0 + timedelta(hours=8), season(played={101: (2, 0)}), tmp_path)
    assert len(store.writes_to("reveal/")) == reveals                # done once


def test_a_table_pick_in_the_sites_ids_is_scored(tmp_path):
    def game(mid, home, away, day):
        return Match(match_id=str(mid), date="2027-04-04", time="12:00", home=home, away=away, home_goals=1,
                     away_goals=0, played=True, kickoff_utc=(T0 + timedelta(days=day)).isoformat().replace("+00:00", "Z"),
                     round=day + 1, home_id={"Viking": "8478", "Brann": "8468"}[home],
                     away_id={"Viking": "8478", "Brann": "8468"}[away])
    played = [game(1, "Viking", "Brann", 0), game(2, "Viking", "Brann", 1)]
    store = FakeStore()
    data = tmp_path / "predict"
    data.mkdir()
    key = f"{SEASON}_eliteserien"
    (data / "locked_tables.json").write_text(json.dumps({key: ["8478", "8468"]}))
    store.docs[f"tables/u1/picks/{key}"] = {"r": key, "order": ["viking", "brann"]}     # the site's ids
    store.docs[f"tables/u2/picks/{key}"] = {"r": key, "order": ["8468", "8478"]}        # fotmob's, from before
    store.docs["users/u1"] = {"nick": "Slug", "hidden": False, "created": T0}
    store.docs["users/u2"] = {"nick": "Number", "hidden": False, "created": T0}
    summary = sync.run(store, now=T0 + timedelta(days=30), matches_by_slug={"eliteserien": played, "obosligaen": []},
                       season=SEASON, report={}, data_dir=data, purge=False)
    assert summary["tables"] == [key]
    assert store.docs["stats/u1"]["tables"][key]["accuracy"] > store.docs["stats/u2"]["tables"][key]["accuracy"]


def test_a_message_cannot_steer_the_owners_terminal():
    from elitetracker.predict_sync import plain_text

    assert plain_text("Hei\x1b[2J på deg\r\nBodø 🙂\u202e") == "Hei [2J på deg \nBodø 🙂 "
