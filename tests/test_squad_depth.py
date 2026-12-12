from elitetracker.model.squad_depth import fold_name, match_squads, role_of, squad_depth
from elitetracker.normalize.matches import Match


def test_role_of_reads_fotmobs_position_grid():
    assert [role_of(n) for n in (11, 32, 34, 36, 38, 33, 51, 59, 64, 73, 72, 78, 83, 85, 87, 103, 105, 107, 104, 115)] == [
        "gk", "fb", "cb", "cb", "fb", "cb", "fb", "fb", "cm", "cm", "w", "w", "w", "cm", "w", "w", "st", "w", "st", "st",
    ]
    assert role_of(None) is None
    assert role_of(3) is None


def test_fold_name_treats_accents_and_nordic_letters_as_their_plain_or_spelled_out_forms():
    assert fold_name("Zlatko Tripić") == fold_name("Zlatko Tripic")
    assert fold_name("Øystein Øvretveit") == fold_name("Oeystein Oevretveit")
    assert fold_name("Nicholas D'Agostino") == "nicholas dagostino"


def test_match_squads_by_name_then_initial_and_surname_then_anywhere_in_the_league():
    apps = [
        {"club": "v", "pid": "a", "name": "Zlatko Tripic"},
        {"club": "v", "pid": "b", "name": "Henrik Rørvik Bjørdal"},
        {"club": "h", "pid": "d", "name": "Sakarias Opsahl"},
        {"club": "v", "pid": "c", "name": "Edvin Austbø"},
    ]
    found = match_squads({"v": [["Zlatko Tripić"], ["Henrik Bjørdal"], ["Sakarias Opsahl"], ["New Boy"]]}, apps)
    assert found == {"v": ["a", "b", "d", None]}


def _match(mid, date, home, away, home_side, away_side):
    m = Match(match_id=mid, date=date, time=None, home=home.upper(), away=away.upper(), home_goals=1, away_goals=0,
              played=True, home_id=home, away_id=away)
    return m, {"home": home_side, "away": away_side}


def test_squad_depth_scores_every_row_and_lists_the_roles_a_player_fills():
    def side(prefix, rating):
        starters = [[f"{prefix}gk", f"{prefix} Keeper", 11, 1, rating, 90]]
        starters += [[f"{prefix}{i}", f"{prefix} Player{i}", pos, i, rating + i / 100, 90]
                     for i, pos in enumerate((32, 34, 36, 38, 73, 75, 77, 103, 105, 107), start=2)]
        return {"starters": starters, "subs": [[f"{prefix}sub", f"{prefix} Sub", 105, 20, rating - 0.5, 30]]}

    games = [_match(f"m{i}", f"2026-04-{i + 1:02d}", "v", "h", side("V", 7.2), side("H", 6.8)) for i in range(3)]
    matches = [m for m, _ in games]
    lineups = {m.match_id: lu for m, lu in games}
    squads = {
        "v": [["V Keeper", 1, "gk", None, "11", 900000, 30], ["V Player2", 2, "def", None, "32,34", 500000, 25],
              ["V Sub", 20, "fwd", None, "105", 200000, 20], ["Unknown Youth", 40, "mid", None, None, None, None]],
        "h": [["H Player9", 9, "fwd", None, "103", 300000, 27]],
    }
    depth = squad_depth(squads, matches, lineups)
    assert [d["pid"] for d in depth["v"]] == ["Vgk", "V2", "Vsub", None]
    assert depth["v"][1]["roles"] == ["fb", "cb"], "his main role, then fotmob's other position"
    assert depth["v"][3]["roles"] == ["cm"], "one yet to play takes his line's role"
    assert all(isinstance(d["q"], float) for rows in depth.values() for d in rows)
