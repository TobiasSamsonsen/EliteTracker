"""Goal order and cards from a FotMob match page (`fotmob.parse_match_events`)
and the refresh step that adds OBOS-ligaen's newly played matches."""
from datetime import datetime, timezone

from elitetracker.normalize.matches import Match
from elitetracker.sources.fotmob import FetchError, load_match_events, parse_match_events, update_match_events


def goal(t, score, extra=None):
    return {"type": "Goal", "time": t, "overloadTime": extra, "newScore": list(score), "isHome": True}


def card(t, kind, home):
    return {"type": "Card", "time": t, "card": kind, "isHome": home}


def page(events, awarded=False):
    return {"general": {"homeTeam": {"id": 1}}, "header": {"status": {"awarded": awarded}},
            "content": {"matchFacts": {"events": {"events": events}}}}


def match(mid="1", hg=2, ag=1, played=True, date="2027-04-10"):
    return Match(match_id=mid, date=date, time="18:00", home="Lyn", away="Moss", home_goals=hg if played else None,
                 away_goals=ag if played else None, played=played, home_id="a", away_id="b")


def test_goals_follow_the_running_score_and_cards_keep_their_side():
    # 1-0, 1-1 (an own goal by the home side: the score says away), 2-1 in stoppage time.
    events = [goal(10, (1, 0)), card(30, "Yellow", False), goal(55, (1, 1)), card(80, "YellowRed", True),
              goal(90, (2, 1), extra=3)]
    assert parse_match_events(page(events)) == {
        "goals": [[10.0, 0], [55.0, 1], [90.03, 0]],
        "cards": [[30.0, 1, "Yellow"], [80.0, 0, "YellowRed"]],
    }


def test_a_jump_in_the_score_or_no_events_tells_nothing_and_a_walkover_is_marked():
    assert parse_match_events(page([goal(10, (2, 0))])) is None
    assert parse_match_events(page([])) is None
    assert parse_match_events(page([], awarded=True)) == {"goals": [], "cards": [], "awarded": True}


def test_the_refresh_step_stores_once_retries_and_gives_up(tmp_path):
    path = tmp_path / "match_events.json"
    good = page([goal(10, (1, 0)), goal(20, (2, 0)), goal(70, (2, 1))])
    asked = []

    def fetch(mid):
        asked.append(mid)
        if mid == "3":
            raise FetchError("HTTP 500")
        return good if mid == "1" else page([])

    now = datetime(2027, 4, 11, 12, tzinfo=timezone.utc)
    matches = [match("1"), match("2"), match("3"), match("4", played=False)]
    assert update_match_events(matches, path, now=now, fetch=fetch, delay=0) == 1
    assert asked == ["1", "2", "3"]
    data = load_match_events(path)
    assert data["matches"]["1"]["goals"] == [[10.0, 0], [20.0, 0], [70.0, 1]] and data["none"] == []
    # A week on: the stored match is not asked again; the one without events is given up.
    asked.clear()
    later = datetime(2027, 4, 18, tzinfo=timezone.utc)
    update_match_events(matches, path, now=later, fetch=fetch, delay=0)
    assert asked == ["2", "3"] and load_match_events(path)["none"] == ["2"]
