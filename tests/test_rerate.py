"""The what-if page re-rates the clubs in the browser (`public/season-sim.js`,
`rerateSeason`): a port of the rating filter and the attack/defence update, run
over `pipeline.rerate_payload`. This builds a small season with everything the
real one has (xG and xG on target, keeping windows, a club promoted from the
other division, matches in both divisions, a play-off match, a played match changed and a fixture taken as played), has the
Python model replay it, and writes both the payload and what Python made of it
to `tests/fixtures/rerate.json`, which tests/frontend.test.js holds the port to.

After a deliberate model change, rewrite the golden file from the repo root
with `python -m tests.test_rerate`, then bring the port up to it."""

import dataclasses
import json
import random
from datetime import date, timedelta
from itertools import permutations
from pathlib import Path

from elitetracker.model.attack_defence import ADConfig, AttackDefence, KEEPING_LEAGUE_ROWS
from elitetracker.model.career import SeasonSlice, replay
from elitetracker.model.europe_rating import EuropeanEvent
from elitetracker.model.ratings import build_rating_table
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import rerate_payload

GOLDEN = Path(__file__).with_name("fixtures") / "rerate.json"

ELITE = ["A", "B", "C", "D"]
OBOS = ["E", "F", "G", "D"]  # D plays OBOS-ligaen in 2025 and is promoted for 2026


def season(year, league, clubs, rounds, rng, shots, *, played=True, first_id=0):
    """`rounds` double round robins of `clubs`, one match a day, a match in
    five without xG; shots are the model's (home xG, away xG, home xGoT, away xGoT)."""
    day = date(year, 4, 1)
    matches = []
    for number, (home, away) in enumerate(pair for _ in range(rounds) for pair in permutations(clubs, 2)):
        match_id = f"{year}-{league[0]}-{first_id + number}"
        goals = (rng.randint(0, 4), rng.randint(0, 3)) if played else (None, None)
        matches.append(Match(match_id=match_id, date=(day + timedelta(days=number)).isoformat(), time=None,
                             home=home, away=away, home_goals=goals[0], away_goals=goals[1], played=played,
                             home_id=home, away_id=away))
        if played and rng.random() < 0.8:
            xg = (round(rng.uniform(0.2, 3.0), 2), round(rng.uniform(0.2, 2.5), 2))
            shots[match_id] = (*xg, round(xg[0] * rng.uniform(0.3, 0.6), 2), round(xg[1] * rng.uniform(0.3, 0.6), 2))
    return matches


def build():
    """(payload, edits, expected before, expected after): the payload the
    report would carry, the changes made, and the Python model's ratings."""
    rng = random.Random(7)
    shots: dict[str, tuple[float, ...]] = {}
    last = season(2025, "eliteserien", ELITE, 5, rng, shots) + season(2025, "obosligaen", OBOS, 5, rng, shots)
    this = season(2026, "eliteserien", ELITE, 2, rng, shots)
    below = season(2026, "obosligaen", ["E", "F", "G", "H"], 1, rng, shots)
    played, fixtures = this[:16], this[16:]
    # Half the 2026 matches are still to play, and have no xG.
    for match in fixtures:
        shots.pop(match.match_id, None)
    this = played + [dataclasses.replace(m, home_goals=None, away_goals=None, played=False) for m in fixtures]
    slices = [SeasonSlice("eliteserien", "Eliteserien", 2025, [m for m in last if m.match_id.startswith("2025-e")]),
              SeasonSlice("obosligaen", "OBOS-ligaen", 2025, [m for m in last if m.match_id.startswith("2025-o")]),
              SeasonSlice("eliteserien", "Eliteserien", 2026, this), SeasonSlice("obosligaen", "OBOS-ligaen", 2026, below)]
    tie = dataclasses.replace(below[0], match_id="tie", date="2026-04-14", home="E", home_id="E", away="C", away_id="C", home_goals=2, away_goals=1)
    touches = {mid: (float(rng.randint(8, 40)), float(rng.randint(8, 40))) for mid in shots if mid.startswith("202") and "-e-" in mid}
    # PitchAPI's xT on every match with xG, so xT's scale is known by 2026 (elo-v20.0).
    threat = {mid: (round(v[0] * 0.6, 3), round(v[1] * 0.7, 3)) for mid, v in shots.items()}
    # Matches in Europe (v10.0): before the season's first match, between two, after the last played one, and one of another year.
    abroad = [EuropeanEvent("2025-08-01", "A", 0.4, (3.0, 0.0), (1.2, 1.4), None, {"": 0.3, "A": 0.42}, 0.12),
              EuropeanEvent("2026-02-20", "A", -0.3, (0.0, 2.0), (1.7, 1.1), (0.6, 1.9), {"": 0.28, "A": 0.35}, -0.07),
              EuropeanEvent("2026-04-05", "B", 0.6, (2.0, 0.0), (0.9, 2.1), None, {"": 0.33, "A": 0.37, "B": 0.5}, 0.17),
              EuropeanEvent("2026-04-16", "D", 0.25, (1.0, 1.0), (0.8, 2.4), (1.1, 1.3), {"": 0.34, "A": 0.37, "B": 0.5, "D": 0.4}, 0.06)]
    prior = AttackDefence.from_slices(slices, ADConfig(), shots=shots, threat=threat, europe=abroad).replay(last)
    start = prior.copy()
    start.start_season(2026)
    seeds = {team: round(1450 + 40 * i + rng.uniform(-5, 5), 1) for i, team in enumerate(ELITE)}
    starts = {}
    for _ in replay(slices, seeds, shots=shots, touches=touches, playoffs={2026: [tie]}, europe=abroad, starts=starts):
        pass
    begun = starts[2026]
    payload = rerate_payload("eliteserien", this, this + below + [tie], begun, shots, touches, start, abroad[1:])

    def expected(matches):
        ratings = build_rating_table(begun, matches + below + [tie], shots=shots, touches=touches, europe=abroad)
        ad = prior.copy().replay(matches)
        ad.through("2026-12-31")
        return {"ratings": {t: ratings[t] for t in ELITE},
                "teams": {t: [ad.attack[t], ad.defence[t], ad.finishing.get(t, 0.0), ad.keeping(t)] for t in ELITE}}

    # One played match with another score, and the next fixture taken as played.
    changed_id = played[3].match_id
    new_score = [played[3].away_goals + 2, played[3].home_goals]
    taken = fixtures[0]
    edited = [dataclasses.replace(m, home_goals=new_score[0], away_goals=new_score[1]) if m.match_id == changed_id else m
              for m in this]
    edited = [dataclasses.replace(m, home_goals=1, away_goals=3, played=True) if m.match_id == taken.match_id else m
              for m in edited]
    edits = {"changed": {changed_id: new_score},
             "appended": [[taken.match_id, taken.home_id, taken.away_id, 1, 3, None, None, None, None, None, None, taken.date]]}
    return payload, edits, expected(this), expected(edited)


def golden() -> dict:
    payload, edits, before, after = build()
    return {"payload": payload, "edits": edits, "expected": {"as_played": before, "edited": after}}


def rounded(value):
    """The golden numbers to 9 places, so the file survives another machine's last bit."""
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(item) for item in value]
    return value


def test_the_golden_file_is_what_the_model_makes():
    assert json.loads(GOLDEN.read_text(encoding="utf-8")) == rounded(json.loads(json.dumps(golden())))


def test_the_ratings_part_has_every_match_that_moves_them():
    rating = golden()["payload"]["rating"]
    assert rating["clubs"][:4] == ELITE and set(rating["clubs"][4:]) == {"E", "F", "G", "H"}
    assert [len(row) for row in rating["P"]] == list(range(1, len(rating["x"]) + 1)) and len(rating["x"]) == 9
    assert len(rating["matches"]) == 16 + 12 + 1 and sum(row[0] is not None for row in rating["matches"]) == 16   # the others' ids are no one's to change
    assert {row[3] for row in rating["matches"]} == {0, 1} and [row[4] for row in rating["matches"]] == sorted(row[4] for row in rating["matches"])


def test_the_payload_carries_each_clubs_start_and_the_played_matches():
    payload = golden()["payload"]
    assert set(payload["start"]) == set(ELITE)
    assert len([row for row in payload["matches"] if row[0]]) == 16
    abroad = [(i, row[1]) for i, row in enumerate(payload["matches"]) if row[0] is None]
    assert abroad == [(0, "A"), (6, "B"), (18, "D")]          # after the matches to its day, before the next
    assert payload["windows"].keys() == {"eliteserien", "obosligaen"}  # D is still keeping against OBOS-ligaen
    assert payload["start"]["D"]["reference"] == "obosligaen"
    assert all(len(window) <= KEEPING_LEAGUE_ROWS for window in payload["windows"].values())
    assert any(row[5] is not None and row[7] is not None for row in payload["matches"] if row[0])  # xG and xG on target
    assert any(row[5] is None for row in payload["matches"] if row[0])  # and a match without
    # The goals model's own signal rides along, xT blended in (elo-v20.0).
    assert any(row[9] is not None and abs(row[9] - row[5]) > 1e-3 for row in payload["matches"] if row[0])


if __name__ == "__main__":
    GOLDEN.write_text(json.dumps(rounded(json.loads(json.dumps(golden()))), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {GOLDEN}")
