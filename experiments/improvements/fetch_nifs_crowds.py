"""Attendance and stadium capacity from NIFS (api.nifs.no) for Eliteserien and
OBOS-ligaen 2015-2026. One-time backfill, December 2026, to test a crowd part
(attendance over capacity) in the excitement scoring.

The season match lists (`stages/{id}/matches/`) carry each match's attendance
and stadium id, but not the capacity; a match's detail (`matches/{id}/`)
carries its stadium's capacity, seating and attendance record. So: one request
per season list, then one detail per stadium and season (the first match played
there that season), so a stadium that grew or shrank shows it. One request at a
time, a jittered 0.8-1.2 s wait (the owner's pace for NIFS, an API), the file
saved after every season, a stop at the first 403 or 429; seasons and stadium
seasons already stored are skipped, so it resumes where it stopped.

Matches are paired as in `fetch_nifs_goals.py`: kickoff date and both clubs'
enetpulse ids, falling back to the date and the clubs' names.

    .venv/Scripts/python experiments/improvements/fetch_nifs_crowds.py

Output data/raw/nifs_crowds.json:
{"matches": {match_id: [attendance or null, stadium_id]},
 "stadiums": {stadium_id: {"name": str, "seasons": {season: [capacity, seating, record]}}},
 "unmatched": [match_id, ...], "seasons": ["eliteserien-2015", ...]}
"""
from __future__ import annotations

import json
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_nifs_goals import enet, norm  # noqa: E402

from elitetracker.pipeline import load_slices  # noqa: E402

OUT = Path("data/raw/nifs_crowds.json")
BASE = "https://api.nifs.no/"
TOURNAMENTS = {"eliteserien": 5, "obosligaen": 6}
SEASONS = range(2015, 2027)


class Stop(Exception):
    pass


def get(path: str):
    time.sleep(random.uniform(0.8, 1.2))
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop(f"HTTP {e.code} on {path}")
        raise


def main() -> int:
    data = (json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists()
            else {"matches": {}, "stadiums": {}, "unmatched": [], "seasons": []})
    ours = {(s.league, s.season): [m for m in s.matches if m.played] for s in load_slices()
            if s.league in TOURNAMENTS and s.season in SEASONS}

    def save():
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
                       encoding="utf-8", newline="\n")
        tmp.replace(OUT)

    requests = 0
    try:
        for league, tid in TOURNAMENTS.items():
            if all(f"{league}-{s}" in data["seasons"] for s in SEASONS):
                continue
            stages = {s.get("yearStart"): s["id"] for s in get(f"tournaments/{tid}/stages/")
                      if "kval" not in (s.get("fullName") or "").lower()}
            requests += 1
            for season in SEASONS:
                key = f"{league}-{season}"
                if key in data["seasons"] or season not in stages:
                    continue
                listing = get(f"stages/{stages[season]}/matches/")
                requests += 1
                by_ids, by_names = {}, {}
                for nm in listing:
                    day = (nm.get("timestamp") or "")[:10]
                    for h in enet(nm["homeTeam"]) or {""}:
                        for a in enet(nm["awayTeam"]) or {""}:
                            by_ids[(day, h, a)] = nm
                    by_names[(day, norm(nm["homeTeam"]["name"]), norm(nm["awayTeam"]["name"]))] = nm
                first_at: dict[str, dict] = {}
                for m in ours.get((league, season), []):
                    nm = by_ids.get((m.date, str(m.home_id), str(m.away_id))) or by_names.get((m.date, norm(m.home), norm(m.away)))
                    if nm is None:
                        if m.match_id not in data["unmatched"]:
                            data["unmatched"].append(m.match_id)
                        continue
                    stadium = nm.get("stadium") or {}
                    sid = str(stadium.get("id")) if stadium.get("id") is not None else None
                    att = nm.get("attendance")
                    data["matches"][m.match_id] = [att if isinstance(att, int) else None, sid]
                    if sid:
                        data["stadiums"].setdefault(sid, {"name": stadium.get("name"), "seasons": {}})
                        if sid not in first_at or (nm.get("timestamp") or "") < (first_at[sid].get("timestamp") or ""):
                            first_at[sid] = nm
                for sid, nm in sorted(first_at.items()):
                    if str(season) in data["stadiums"][sid]["seasons"]:
                        continue
                    detail = get(f"matches/{nm['id']}/")
                    requests += 1
                    st = detail.get("stadium") or {}
                    data["stadiums"][sid]["seasons"][str(season)] = [st.get("capacity"), st.get("sittingCapacity"),
                                                                    st.get("attendanceRecord")]
                data["seasons"].append(key)
                save()
                n = len(ours.get((league, season), []))
                with_att = sum(1 for m in ours.get((league, season), []) if (data["matches"].get(m.match_id) or [None])[0])
                print(f"{key}: {with_att}/{n} with attendance, {len(first_at)} stadiums, {requests} requests so far",
                      flush=True)
    except Stop as exc:
        print(f"stopped: {exc}", flush=True)
    save()
    print(f"done: {len(data['matches'])} matches, {len(data['stadiums'])} stadiums, "
          f"{len(data['unmatched'])} unmatched, {requests} requests", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
