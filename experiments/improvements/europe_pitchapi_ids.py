"""PitchAPI's ids of the leagues it covers and of their clubs into `data/europe_results.json` (``pitchapi``). Run once, January 2027; the refresh tells new clubs itself (`sources/europe_results.told`).

    PYTHONPATH=src python experiments/improvements/europe_pitchapi_ids.py FOLDER      # FOLDER holds .env and data/raw/europe_home_xg.json; one request a league and season

A club is told by its matches of 2025 and 2026: the only one that day in its league with that score. Both sources' results are compared on the way.
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from elitetracker.sources import europe_results as live, pitchapi


def main(folder):
    sys.stdout.reconfigure(encoding="utf-8")
    ask = live.asker(pitchapi.api_key(Path(folder) / ".env"))
    data, history = live._read(live.RESULTS_PATH), live._read(live.HISTORY_PATH)
    theirs = json.loads((Path(folder) / "data/raw/europe_home_xg.json").read_text(encoding="utf-8"))["leagues"]
    leagues = {c: l for l, c in sorted(theirs.items(), key=lambda t: t[1]) if c in data["countries"]}
    votes, seen = defaultdict(Counter), []
    for country, league in leagues.items():
        for year in (2025, 2026):
            page = (data if f"{country}:{year}" in data["pages"] else history)["pages"][f"{country}:{year}"]
            season = str(year) if data["countries"][country][2] == "spring" else f"{year}/{year + 1}"
            at = defaultdict(list)
            for r in page["rows"]:
                at[(date.fromisoformat(page["from"]) + timedelta(days=r[0])).isoformat(), r[3], r[4]].append(r)
            for m in ask(f"/v1/leagues/{league}/matches?season={season}&status=all")["matches"]:
                hit = at.get(((m["time_utc"] or "")[:10], m["score_home"], m["score_away"]), [])
                seen.append(bool(hit))
                if len(hit) == 1:
                    votes[m["home_team"]["id"]][str(hit[0][1])] += 1
                    votes[m["away_team"]["id"]][str(hit[0][2])] += 1
    clubs = {club: v.most_common(1)[0][0] for club, v in votes.items()}
    assert all(len(v) == 1 for v in votes.values()) and len(set(clubs.values())) == len(clubs), "a club taken for another"
    data["pitchapi"], data["waiting"] = {"leagues": leagues, "clubs": clubs}, {}
    for old in ("xg", "touches"):               # the clubs' totals at fotmob, no longer read
        data.pop(old, None)
    live._write(live.RESULTS_PATH, live._text(data))
    print(len(leagues), "leagues,", len(clubs), "clubs")


if __name__ == "__main__":
    main(*sys.argv[1:])
