"""The league matches of `data/europe_results.json` without xG, in leagues that have it: xG and touches in the box from PitchAPI (manual; needs PITCH_API_KEY in FOLDER/.env).

    PYTHONPATH=src python experiments/improvements/fill_europe_xg.py FOLDER          # one request a league, two a match; asks and tells
    PYTHONPATH=src python experiments/improvements/fill_europe_xg.py FOLDER write    # and writes them

The refresh reads a new match's xG from what the clubs' totals on fotmob's league page have grown by, which fails where both clubs have more than one new match, and did for the matches
just before the first totals were stored (1 January 2027). FOLDER/data/raw/europe_home_xg.json names PitchAPI's leagues. Its clubs are told by the matches both have: the same day and score. The first 401, 402, 403 or 429 ends the run.
"""
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from elitetracker.sources import europe_results as live, pitchapi


def main(folder, *what):
    sys.stdout.reconfigure(encoding="utf-8")
    key, asked = pitchapi.api_key(Path(folder) / ".env"), 0
    leagues = {c: l for l, c in json.loads((Path(folder) / "data/raw/europe_home_xg.json").read_text(encoding="utf-8"))["leagues"].items()}

    def get(path):
        nonlocal asked
        asked += 1
        time.sleep(0.5)
        return pitchapi._get_optional(path, key=key)

    data, filled = live._read(live.RESULTS_PATH), 0
    for name, page in data["pages"].items():
        country, year = name.split(":")
        day = lambda r: (date.fromisoformat(page["from"]) + timedelta(days=r[0])).isoformat()
        lacking = [r for r in page["rows"] if not (len(r) > 5 and r[5])]
        if country in live.UEFA or country not in leagues or not lacking or len(lacking) > len(page["rows"]) / 2:
            continue
        season = year if data["countries"][country][2] == "spring" else f"{year}/{int(year) + 1}"
        listed = [m for m in (get(f"/v1/leagues/{leagues[country]}/matches?season={season}&status=all") or {}).get("matches") or [] if m.get("score_home") is not None]
        same, votes = defaultdict(list), defaultdict(Counter)
        for r in page["rows"]:
            same[day(r), r[3], r[4]].append(r)
        for m in listed:
            for r in same[m["time_utc"][:10], m["score_home"], m["score_away"]]:
                votes[m["home_team"]["id"]][r[1]] += 1
                votes[m["away_team"]["id"]][r[2]] += 1
        club = {theirs: v.most_common(1)[0][0] for theirs, v in votes.items()}
        assert len(set(club.values())) == len(club), (name, "two clubs taken for one")
        theirs = {(m["time_utc"][:10], club.get(m["home_team"]["id"]), club.get(m["away_team"]["id"])): m for m in listed}
        for r in lacking:
            called = f"{name} {day(r)} {data['clubs'][str(r[1])][0]} - {data['clubs'][str(r[2])][0]} {r[3]}-{r[4]}"
            m = theirs.get((day(r), r[1], r[2]))
            if m is None or (m["score_home"], m["score_away"]) != (r[3], r[4]):
                print(called, "| not there" if m is None else "| another score there")
                continue
            shots = pitchapi._flatten_shots(get(f"/v1/matches/{m['id']}/shots"))
            if not shots:
                print(called, "| no shots there")
                continue
            xg = [round(sum(s.get("expected_goals") or 0.0 for s in shots if (s.get("team_id") == m["home_team"]["id"]) == home), 2) for home in (True, False)]
            items = [i for p in (get(f"/v1/matches/{m['id']}/stats") or {}).get("periods") or [] if str(p.get("period")).lower() == "all" for g in p.get("groups") or [] for i in g.get("items") or []]
            touches = next(([int(i["home"]), int(i["away"])] for i in items if i.get("key") == "touches_opp_box" and None not in (i.get("home"), i.get("away"))), None)
            print(called, "| xG", xg, "| touches", touches)
            r[:] = [*r[:5], xg, r[6] if len(r) > 6 else 0, *([touches] if touches else [])]
            filled += 1
    print("filled", filled, "with", asked, "requests")
    if what and filled:
        live._write(live.RESULTS_PATH, live._text(data))


if __name__ == "__main__":
    main(*sys.argv[1:])
