"""The second divisions of ten countries into `data/europe_history.json` (to 2025) and `data/europe_results.json` (2026). Run once, January 2027;
the refresh keeps them from there (`sources/europe_results`, `SECOND`).

    PYTHONPATH=src python experiments/improvements/europe_second.py FOLDER            # FOLDER holds .env; about ten minutes
    PYTHONPATH=src python experiments/improvements/europe_second.py FOLDER crests     # once the clubs are rated: their crests, from PitchAPI

Results from PitchAPI, a request a league and season. A club not known yet is told by fotmob's page of the same season (`told`), 4 to 8 s
apart. This season's matches get their xG and touches too, two requests a match; the earlier ones are results alone.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from elitetracker.europe_view import rated_crests
from elitetracker.sources import europe_results as live, pitchapi
from elitetracker.sources.europe_details import crest_key, update_crests

LEAGUES = {"ENG": ("Championship", 48, "l_4DWyTT"), "GER": ("2. Bundesliga", 146, "l_3hvsne"), "ESP": ("LaLiga2", 140, "l_3kyHLd"),
           "ITA": ("Serie B", 86, "l_0jy5yE"), "FRA": ("Ligue 2", 110, "l_0275VP"), "NED": ("Eerste Divisie", 111, "l_49KZaB"),
           "BEL": ("Challenger Pro League", 264, "l_1pQOHK"), "DEN": ("1. Division", 85, "l_1rPvVD"), "SUI": ("Challenge League", 163, "l_4auCPk"),
           "TUR": ("1. Lig", 165, "l_1BFfna")}
FIRST = {"ENG": 2015, "GER": 2015, "NED": 2024, "DEN": 2024, "SUI": 2024, "TUR": 2024}      # what PitchAPI has; 2025 for the others


def main(folder):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    ask = live.asker(pitchapi.api_key(Path(folder) / ".env"))
    history, data = live._read(live.HISTORY_PATH), live._read(live.RESULTS_PATH)
    known = history["clubs"].keys() | data["clubs"].keys()
    for country, (league, page, theirs) in LEAGUES.items():
        where = country + live.SECOND
        data["countries"][where] = [league, page, "autumn"]
        data["pitchapi"]["leagues"][where] = theirs
        for year in sorted(range(FIRST.get(country, 2025), 2027), key=lambda y: -y - 1.5 * (y == 2019)):       # backwards: the clubs we know are today's
            rows, names, coming, ids = live.listed(data, where, f"{year}/{year + 1}", ask, live.fetch)
            if (country, year) == ("ENG", 2019):
                short = rows
            if (country, year) == ("ENG", 2020):                            # the list begins with the end of 2019/20, played in July: read after 2019's, which tells its clubs
                history["pages"][f"{where}:2019"] = live.pack(short + [r for r in rows if r[0] < "2020-08-15"])
                rows = [r for r in rows if r[0] >= "2020-08-15"]
            held = data if year == 2026 else history
            held["pages"][f"{where}:{year}"] = live.pack(rows)
            for club, name in names.items():
                if club not in known:
                    held["clubs"][club] = [name, country]
                    known |= {club}
            print(where, year, len(rows), "results,", len({c for r in rows for c in r[1:3]}), "clubs,", len(names), "new")
            if year == 2026:
                data["asked"][where], data["next"][where] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), coming
                data["waiting"] |= {match: [f"{where}:{year}", *key, home] for key, (match, home) in ids.items()}
    live._write(live.HISTORY_PATH, live._text(history).replace(",\n[", ",["))      # a page a line, as it was
    live._write(live.RESULTS_PATH, live._text(data))

    def filled(where):                                                      # a league by itself: no two threads on one page
        own = {"pages": data["pages"], "waiting": {m: w for m, w in data["waiting"].items() if w[0].startswith(where)}}
        got = 0
        while own["waiting"] and (new := live.fill(own, ask, datetime.now(timezone.utc))):
            got += new
        return where, got, own["waiting"]
    with ThreadPoolExecutor(4) as pool:
        for where, got, left in pool.map(filled, [c + live.SECOND for c in LEAGUES]):
            data["waiting"] = {m: w for m, w in data["waiting"].items() if not w[0].startswith(where)} | left
            print(where, got, "with xG,", len(left), "without")
            live._write(live.RESULTS_PATH, live._text(data))


def crests(folder):
    ask, data = live.asker(pitchapi.api_key(Path(folder) / ".env")), live._read(live.RESULTS_PATH)
    wanted, clubs = rated_crests(live.RESULTS_PATH.parent), data["pitchapi"]["clubs"]
    for country, (_, _, theirs) in LEAGUES.items():
        teams = [{**m[side], "club": clubs.get(m[side]["id"])} for m in ask(f"/v1/leagues/{theirs}/matches?season=2026/2027&status=all")["matches"] for side in ("home_team", "away_team")]
        # Under the name the page looks for; a club that has one already, from its matches in Europe, needs none.
        teams = [{**team, "id": f"fotmob/{team['club']}"} for team in teams if team["club"] in wanted and wanted[team["club"]][1] == crest_key(f"fotmob/{team['club']}")]
        print(country, update_crests([{"home_team": team, "away_team": team} for team in teams], set()), "crests")


if __name__ == "__main__":
    crests(sys.argv[1]) if sys.argv[2:] == ["crests"] else main(sys.argv[1])
