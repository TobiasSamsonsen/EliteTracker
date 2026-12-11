"""The refresh's PitchAPI step for the goals model's xT (elo-v20.0):
`pitchapi.update_match_extras` and the build's stamp over it."""
import json
from datetime import datetime, timezone

from elitetracker import pipeline
from elitetracker.normalize.matches import Match
from elitetracker.sources.pitchapi import load_match_extras, update_match_extras


def match(mid, date, home, away, played=True):
    return Match(match_id=mid, date=date, time="18:00", home=home, away=away,
                 home_goals=1 if played else None, away_goals=0 if played else None, played=played,
                 home_id=home, away_id=away)


def pitch(pid, home, away, status="finished"):
    return {"id": pid, "status": status, "home_team": {"id": f"t{home}", "name": home},
            "away_team": {"id": f"t{away}", "name": away}}


def bundle(home, away, xt=(1.2, 0.4)):
    if xt is None:  # PitchAPI has not rated the match yet
        return {"shots": None, "stats": None, "momentum": None, "advanced": None}
    teams = [{"team": {"id": f"t{home}"}, "actions": 500, "possession_value": {"xt_total": xt[0]}},
             {"team": {"id": f"t{away}"}, "actions": 450, "possession_value": {"xt_total": xt[1]}}]
    return {"shots": None, "stats": None, "momentum": None, "advanced": {"teams": teams}}


NOW = datetime(2026, 12, 13, 21, 0, tzinfo=timezone.utc)


def test_a_played_match_gets_its_xt_and_nothing_else_is_asked(tmp_path):
    path = tmp_path / "match_extras.json"
    matches = [match("1", "2026-12-13", "Brann", "Molde"), match("2", "2026-12-20", "Viking", "Start", played=False)]
    asked = []

    def fetch(pid):
        asked.append(pid)
        return bundle("Brann", "Molde")

    added = update_match_extras(matches, 2026, path, key="k", now=NOW, fetch_bundle=fetch,
                                season_matches=[pitch("m1", "Brann", "Molde"), pitch("m2", "Viking", "Start", "not_started")])
    assert added == 1 and asked == ["m1"]
    assert load_match_extras(path)["matches"]["1"]["advanced"]["xt"] == [1.2, 0.4]
    # Stored: the next run asks for nothing, not even the season list.
    assert update_match_extras(matches, 2026, path, key="k", now=NOW, fetch_bundle=fetch, season_matches=None) == 0


def test_a_match_not_rated_yet_is_asked_again_until_it_gives_up(tmp_path):
    path = tmp_path / "match_extras.json"
    matches = [match("1", "2026-12-13", "Brann", "Molde")]
    season = [pitch("m1", "Brann", "Molde")]
    unrated = lambda pid: bundle("Brann", "Molde", xt=None)
    assert update_match_extras(matches, 2026, path, key="k", now=NOW, fetch_bundle=unrated, season_matches=season) == 0
    assert not path.exists()  # nothing recorded: the next run asks again
    later = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
    update_match_extras(matches, 2026, path, key="k", now=later, fetch_bundle=unrated, season_matches=season)
    assert load_match_extras(path)["none"] == ["1"]


def test_without_a_key_nothing_is_fetched(tmp_path, monkeypatch):
    monkeypatch.setattr("elitetracker.sources.pitchapi.api_key", lambda *a, **k: None)
    assert update_match_extras([match("1", "2026-12-13", "Brann", "Molde")], 2026, tmp_path / "x.json") == 0


def test_xt_arriving_later_restamps_the_view(tmp_path):
    root = tmp_path / "normalized"
    root.mkdir()
    played = match("1", "2026-04-01", "Brann", "Molde")
    (root / "eliteserien_2026_matches.json").write_text(json.dumps([played.__dict__]), encoding="utf-8")
    pipeline.reload_inputs()
    before = pipeline.inputs_digest(root, 2026)
    extras = {"matches": {"1": {"advanced": {"xt": [1.0, 0.5]}}}, "none": []}
    (tmp_path / "match_extras.json").write_text(json.dumps(extras), encoding="utf-8")
    pipeline.reload_inputs()
    assert pipeline.inputs_digest(root, 2026) != before
    pipeline.reload_inputs()
