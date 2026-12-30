"""The line-ups of the European qualifying matches since 2021 from their fotmob match pages, which PitchAPI does not have (research only, manual): one page a
match, one at a time, a jittered 4-8 s apart, saved after each, ended by the first 401, 403 or 429. Resumable. The page is one robots.txt allows.

    PYTHONPATH=src python experiments/improvements/fetch_europe_qualifying_lineups.py

Writes data/raw/europe_qualifying_lineups.json: {match: [[[player, name, shirt, position]x11], [...], [home bench], [away bench]] or null}, fotmob's ids.
"""
import json
import os
import random
import sys
import time
from pathlib import Path

from elitetracker.sources import fotmob

OUT = Path("data/raw/europe_qualifying_lineups.json")
sys.path.insert(0, "experiments/improvements")


def parse(payload):
    found = (payload.get("content") or {}).get("lineup") or {}
    row = lambda p: [p.get("id"), p.get("name"), p.get("shirtNumber"), p.get("positionId")]
    sides = [found.get("homeTeam") or {}, found.get("awayTeam") or {}]
    elevens = [[row(p) for p in s.get("starters") or []] for s in sides]
    return [*elevens, *([row(p) for p in s.get("subs") or []] for s in sides)] if all(len(x) == 11 for x in elevens) else None


def main():
    import europe_state
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [m["id"] for m in europe_state.load()[0] if m["comp"] and m["comp"] not in ("cl", "el", "ecl") and m["season"] >= 2021 and m["id"] not in held][::-1]
    print(len(todo), "matches to ask for,", len(held), "held")
    failed = 0
    for i, mid in enumerate(todo, 1):
        try:
            held[mid] = parse(fotmob.fetch_match_payload(mid))
            failed = 0
        except fotmob.FetchError as exc:
            print(mid, exc)
            if any(f"HTTP {n}" in str(exc) for n in (401, 403, 429)) or (failed := failed + 1) >= 5:
                print("stopped")
                return
        temp = OUT.with_suffix(".tmp")
        temp.write_text(json.dumps(held, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, OUT)
        if i % 100 == 0:
            print(i, "of", len(todo), "without", sum(v is None for v in held.values()))
        time.sleep(random.uniform(4, 8))
    print("done:", len(held))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
