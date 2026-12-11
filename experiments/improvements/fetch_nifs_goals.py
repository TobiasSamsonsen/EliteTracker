"""Goal times from NIFS (api.nifs.no) for the matches without shot data:
Eliteserien 2015-2019 and OBOS-ligaen 2015-2026. One-time backfill, December
2026, for the excitement scoring of matches without the data
(`excitement_missing.py`): the goal order gives the comeback part exactly.

NIFS has no bulk event endpoint, so: one request per season for its match list
(`stages/{id}/matches/`), then one per match (`matches/{id}/`), whose events
carry the running score ("2-1") and the minute. One request at a time, a
jittered 0.7-1.4 s wait, the file saved every 25 matches, a stop at the first
403 or 429; stored matches are skipped, so it resumes where it stopped.

Matches are paired by kickoff date and both clubs' enetpulse ids (NIFS keeps
them in `externalIds`, and they are our club ids), falling back to the date
and the clubs' names. A match whose goals do not add up to our final score is
put in "mismatch", not stored.

    .venv/Scripts/python experiments/improvements/fetch_nifs_goals.py [--limit N]
    .venv/Scripts/python experiments/improvements/fetch_nifs_goals.py --fotmob

`--fotmob` fills the "mismatch" matches from FotMob's matchDetails instead (the
scraping rules' 4-8 s wait, a stop at the first 403 or 429): each goal event's
running score (`newScore`), its minute moved to NIFS's count (one lower, 45 and
90 and later as they are). Those ids are listed under "fotmob".

Output data/raw/nifs_goals.json: {"matches": {match_id: [[minute, side], ...]},
"mismatch": [...], "unmatched": [...]}; side 0 is the home side, minute
`time + overtime / 100` (45+2 is 45.02), in the order NIFS lists the goals.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from elitetracker.pipeline import load_slices

OUT = Path("data/raw/nifs_goals.json")
BASE = "https://api.nifs.no/"
TOURNAMENTS = {"eliteserien": 5, "obosligaen": 6}
WANTED = {"eliteserien": range(2015, 2020), "obosligaen": range(2015, 2027)}


class Stop(Exception):
    pass


def get(path: str):
    time.sleep(random.uniform(0.7, 1.4))
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop(f"HTTP {e.code} on {path}")
        raise


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    return "".join(c for c in s if c.isalnum())


def enet(team: dict) -> set[str]:
    return {str(x) for x in ((team.get("externalIds") or {}).get("enetpulse") or [])}


def goals_of(detail: dict, home_nifs_id: int) -> list[list[float]]:
    """[[minute, side], ...] from the events' running score, in NIFS's order."""
    events = sorted(detail.get("matchEvents") or [],
                    key=lambda e: (e.get("periodSorting") or 0, e.get("sorting") or 0))
    out, prev = [], (0, 0)
    for e in events:
        score = e.get("score")
        if not score or "-" not in score:
            continue
        try:
            h, a = (int(x) for x in score.split("-"))
        except ValueError:
            continue
        if (h, a) == prev:
            continue
        if (h, a) == (prev[0] + 1, prev[1]):
            side = 0
        elif (h, a) == (prev[0], prev[1] + 1):
            side = 1
        else:
            return []  # a jump: the events are incomplete
        minute = (e.get("time") or 0) + (e.get("overtime") or 0) / 100.0
        out.append([round(minute, 2), side])
        prev = (h, a)
    return out


def fotmob_goals(payload: dict) -> list[list[float]]:
    """[[minute, side], ...] from FotMob's goal events, in NIFS's minute count."""
    events = ((payload.get("content") or {}).get("matchFacts") or {}).get("events") or {}
    out, prev = [], (0, 0)
    for e in events.get("events") or []:
        if not isinstance(e, dict) or e.get("type") != "Goal" or not e.get("newScore"):
            continue
        h, a = e["newScore"]
        if (h, a) == (prev[0] + 1, prev[1]):
            side = 0
        elif (h, a) == (prev[0], prev[1] + 1):
            side = 1
        else:
            return []
        t = int(e.get("time") or 0)
        extra = int(e.get("overloadTime") or 0)
        minute = t + extra / 100.0 if extra or t in (45, 90) or t > 90 else t - 1
        out.append([round(float(minute), 2), side])
        prev = (h, a)
    return out


def fill_from_fotmob(data: dict) -> None:
    from elitetracker.sources.fotmob import fetch_match_payload

    ours = {m.match_id: m for s in load_slices() for m in s.matches}
    data.setdefault("fotmob", [])
    for n, mid in enumerate(list(data["mismatch"])):
        if n:
            time.sleep(random.uniform(4, 8))
        try:
            goals = fotmob_goals(fetch_match_payload(mid))
        except Exception as exc:  # FetchError carries the status
            if "403" in str(exc) or "429" in str(exc):
                print(f"stopped: {exc}", flush=True)
                return
            print(f"  {mid}: {exc}", flush=True)
            continue
        m = ours[mid]
        if [sum(1 for _, s in goals if s == 0), sum(1 for _, s in goals if s == 1)] == [m.home_goals, m.away_goals]:
            data["matches"][mid] = goals
            data["mismatch"].remove(mid)
            data["fotmob"].append(mid)
            print(f"  {mid} {m.home} - {m.away} {m.home_goals}-{m.away_goals}: filled", flush=True)
        else:
            print(f"  {mid} {m.home} - {m.away} {m.home_goals}-{m.away_goals}: FotMob's goals do not add up either", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--fotmob", action="store_true", help="fill the mismatched matches from FotMob")
    args = ap.parse_args()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"matches": {}, "mismatch": [], "unmatched": []}
    if args.fotmob:
        fill_from_fotmob(data)
        OUT.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        print(f"done: {len(data['matches'])} stored, {len(data['mismatch'])} still mismatched", flush=True)
        return 0
    done = set(data["matches"]) | set(data["mismatch"])
    ours = {(s.league, s.season): [m for m in s.matches if m.played] for s in load_slices()
            if s.league in WANTED and s.season in WANTED[s.league]}

    def save():
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(OUT)

    fetched = 0
    try:
        for league, tid in TOURNAMENTS.items():
            stages = {s.get("yearStart"): s["id"] for s in get(f"tournaments/{tid}/stages/")
                      if "kval" not in (s.get("fullName") or "").lower()}
            for season in WANTED[league]:
                todo = [m for m in ours.get((league, season), []) if m.match_id not in done]
                if not todo:
                    continue
                listing = get(f"stages/{stages[season]}/matches/")
                by_ids = {}
                by_names = {}
                for nm in listing:
                    day = (nm.get("timestamp") or "")[:10]
                    for h in enet(nm["homeTeam"]) or {""}:
                        for a in enet(nm["awayTeam"]) or {""}:
                            by_ids[(day, h, a)] = nm
                    by_names[(day, norm(nm["homeTeam"]["name"]), norm(nm["awayTeam"]["name"]))] = nm
                print(f"{league} {season}: {len(todo)} to fetch of {len(listing)} NIFS matches", flush=True)
                for m in todo:
                    nm = by_ids.get((m.date, str(m.home_id), str(m.away_id))) or by_names.get((m.date, norm(m.home), norm(m.away)))
                    if nm is None:
                        if m.match_id not in data["unmatched"]:
                            data["unmatched"].append(m.match_id)
                        continue
                    detail = get(f"matches/{nm['id']}/")
                    goals = goals_of(detail, nm["homeTeam"]["id"])
                    if [sum(1 for _, s in goals if s == 0), sum(1 for _, s in goals if s == 1)] == [m.home_goals, m.away_goals]:
                        data["matches"][m.match_id] = goals
                    else:
                        data["mismatch"].append(m.match_id)
                    fetched += 1
                    if fetched % 25 == 0:
                        save()
                        print(f"  {fetched} fetched, {len(data['matches'])} stored, {len(data['mismatch'])} mismatched",
                              flush=True)
                    if args.limit and fetched >= args.limit:
                        raise Stop(f"--limit {args.limit}")
    except Stop as exc:
        print(f"stopped: {exc}", flush=True)
    save()
    print(f"done: {len(data['matches'])} stored, {len(data['mismatch'])} mismatched, "
          f"{len(data['unmatched'])} unmatched", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
