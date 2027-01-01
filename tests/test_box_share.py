"""Box share (v10.0, `model.box_share`): each club's recent share of the touches in the box or of the shots, on the odds."""
import random
from datetime import date, timedelta

import pytest

from elitetracker import pipeline
from elitetracker.model import box_share
from elitetracker.model.attack_defence import AttackDefence
from elitetracker.model.elo import EloConfig
from elitetracker.model.pricing import elo_odds, match_odds
from elitetracker.normalize.matches import Match
from elitetracker.sources.fotmob import parse_box_touches


TOUCHES = box_share.SIGNALS["eliteserien"]
EMPTY = box_share.BoxShare(TOUCHES)


def match(mid, date, home, away, played=True):
    return Match(match_id=mid, date=date, time="18:00", home=home, away=away, home_goals=1 if played else None,
                 away_goals=1 if played else None, played=played, home_id=home, away_id=away)


def season(year=2026, rounds=10):
    """A and B meet C and D in turn, home and away."""
    out = []
    for r in range(rounds):
        day = f"{year}-04-{1 + r:02d}"
        pairs = [("A", "C"), ("B", "D")] if r % 2 == 0 else [("D", "A"), ("C", "B")]
        out += [(year, match(f"{year}-{r}-{h}", day, h, a)) for h, a in pairs]
    return out


def test_the_side_with_more_of_the_box_has_the_better_form():
    rows = season()
    touches = {m.match_id: (40, 10) if m.home_id == "A" else (10, 40) if m.away_id == "A" else (25, 25) for _, m in rows}
    state = box_share.replay(rows, touches, EMPTY)
    assert state.form("A") > 0.15 > abs(state.form("B")) and state.form("D") < 0
    assert state.gap("A", "B").share == -state.gap("B", "A").share > 0 and state.gap("A", "B").signal == TOUCHES
    assert state.form("unknown") is None and state.gap("A", "unknown") is None


def test_a_match_is_measured_from_the_days_before_it_only():
    rows, rng = season(), random.Random(1)
    touches = {m.match_id: (rng.randint(5, 50), rng.randint(5, 50)) for _, m in rows}
    gaps, noisy = {}, {}
    box_share.replay(rows, touches, EMPTY, gaps)
    late = [m for _, m in rows if m.date >= "2026-04-06"]
    box_share.replay(rows, {**touches, **{m.match_id: (rng.randint(5, 50), 9) for m in late}}, EMPTY, noisy)
    assert all(gaps[m.match_id] == noisy[m.match_id] for _, m in rows if m.date <= "2026-04-06" and m.match_id in gaps)
    assert any(gaps[m.match_id] != noisy[m.match_id] for m in late if m.date > "2026-04-06")


def test_a_match_without_a_count_fades_the_older_ones_and_a_winter_too():
    rows = season()
    touches = {m.match_id: (40, 10) if m.home_id == "A" else (10, 40) if m.away_id == "A" else (25, 25) for _, m in rows}
    full = box_share.replay(rows, touches, EMPTY)
    blank = box_share.replay(rows, {k: v for k, v in touches.items() if not k.startswith("2026-9")}, EMPTY)
    assert 0 < blank.form("A") < full.form("A")
    winter = full.copy()
    winter.start_season(2027)
    assert 0 < winter.form("A") < full.form("A") and full.season == 2026
    winter_again = winter.form("A")
    winter.start_season(2027)
    assert winter.form("A") == winter_again


def test_the_term_moves_the_odds_and_is_nothing_without_a_form():
    fixture, ad, config = match("x", "2026-05-01", "A", "B", played=False), AttackDefence(), EloConfig()
    elo = elo_odds(fixture, 1600, 1600, config, "eliteserien")
    plain = match_odds(elo, ad, fixture)
    more, less = (match_odds(elo, ad, fixture, box_gap=box_share.Gap(gap, TOUCHES), config=config) for gap in (0.15, -0.15))
    assert plain.box_elo == 0 and more.box_elo > 0 > less.box_elo
    assert more.odds.home_win > plain.odds.home_win > less.odds.home_win
    # A gap the expected goals already account for moves nothing.
    for signal, worth in ((TOUCHES, 0.5 * 2.4689), (box_share.SIGNALS["obosligaen"], 2.2073)):
        usual = signal.usual + signal.per_goal * 0.7
        assert box_share.points(box_share.Gap(usual, signal), 0.7) == pytest.approx(0.0)
        assert box_share.points(box_share.Gap(usual + 0.1, signal), 0.7) == pytest.approx(0.1 * 210 * worth)


@pytest.mark.parametrize(("slug", "day"), [("eliteserien", "2025-09-14"), ("obosligaen", "2025-09-13")])
def test_the_fixture_list_and_the_backtest_read_the_same_form(slug, day):
    """A view on the eve of a played round prices it with the gap the backtest used."""
    from elitetracker.simulation.history import as_of_date
    (season,) = [s for s in pipeline.load_slices() if s.league == slug and s.season == 2025]
    eve = as_of_date(season.matches, str(date.fromisoformat(day) - timedelta(days=1)))
    gaps, table = pipeline.fixture_box_gaps(slug, 2025, eve), pipeline.box_gap_table()
    todays = [m.match_id for m in season.matches if m.date == day]
    assert todays and all(gaps[mid].share == pytest.approx(table[mid].share, abs=1e-12) and gaps[mid].signal == box_share.SIGNALS[slug] for mid in todays)


def test_a_form_says_nothing_about_a_match_far_ahead():
    (season,) = [s for s in pipeline.load_slices() if s.league == "obosligaen" and s.season == 2025]
    from elitetracker.simulation.history import as_of_date
    ours = as_of_date(season.matches, "2025-05-20")
    last, until = max(m.date for m in ours if m.played), pipeline.box_until(ours)
    assert (date.fromisoformat(until) - date.fromisoformat(last)).days == box_share.DAYS_AHEAD
    dated = {m.match_id: m.date for m in ours if not m.played}
    moved = {dated[mid] for mid in pipeline.fixture_box_gaps("obosligaen", 2025, ours)}
    assert moved == {day for day in dated.values() if day <= until} and max(dated.values()) > until
    before = as_of_date(season.matches, "2025-01-01")
    assert pipeline.box_until(before) > min(m.date for m in before)


def test_obos_ligaen_has_it_from_its_first_season_with_xg():
    assert pipeline.fixture_box_gaps("obosligaen", 2022, []) == {} and pipeline.box_state("obosligaen", 2022, []) is None
    seasons = {m.match_id: s.season for s in pipeline.load_slices() if s.league == "obosligaen" for m in s.matches}
    assert {seasons[mid] for mid in pipeline.box_gap_table() if mid in seasons} == {2023, 2024, 2025, 2026}


def test_fotmob_gives_the_touches_pitchapi_lacks():
    stats = [{"stats": [{"key": "ShotsOnTarget", "stats": [3, 4]}, {"key": "touches_opp_box", "stats": [21, 34]}]}]
    assert parse_box_touches({"content": {"stats": {"Periods": {"All": {"stats": stats}}}}}) == [21, 34]
    assert parse_box_touches({"content": {"stats": None}}) is None and parse_box_touches({}) is None
