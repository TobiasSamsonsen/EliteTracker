"""Where the clubs in Europe play and who coached them, from their fotmob team pages (research only, manual): one page a club, one at a
time, a jittered 4-8 s apart, saved after each, ended by the first 401, 403 or 429. Resumable. The page is one robots.txt allows.

    PYTHONPATH=src python experiments/improvements/fetch_europe_clubs.py

Writes data/raw/europe_clubs.json: {club: {name, stadium, city, at: [latitude, longitude], surface, capacity, opened, coaches: [[name, season,
league, matches, points a match]]} or null}, today's ground: a club that moved, or played its European matches elsewhere, is not told apart.
"""
import json
import os
import random
import re
import sys
import time
from pathlib import Path

from elitetracker.sources import fotmob

OUT = Path("data/raw/europe_clubs.json")
sys.path.insert(0, "experiments/improvements")


def parse(props):
    team = next((v for k, v in (props.get("fallback") or {}).items() if k.startswith("team-")), None) or {}
    over = team.get("overview") or {}
    venue = over.get("venue") or {}
    widget, stats = venue.get("widget") or {}, {p[0]: p[1] for p in venue.get("statPairs") or [] if len(p) == 2}
    at = [float(v) for v in widget.get("location") or [] if v not in (None, "")]
    coaches = [[c.get("name"), c.get("season"), c.get("leagueId"), (c.get("win") or 0) + (c.get("draw") or 0) + (c.get("loss") or 0), c.get("pointsPerGame")]
               for c in over.get("coachHistory") or []]
    return dict(name=(team.get("details") or {}).get("name"), stadium=widget.get("name"), city=widget.get("city"), at=at if len(at) == 2 else None,
                surface=stats.get("Surface"), capacity=stats.get("Capacity"), opened=stats.get("Opened"), coaches=coaches)


def main():
    import europe_state
    last = {}
    for m in europe_state.load()[0]:
        if m["comp"]:
            for q in "ha":
                last[m[q]] = (m["utc"], m[q + "n"])
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [c for c in sorted(last, key=lambda c: last[c][0], reverse=True) if c not in held and c.isdigit()]
    print(len(todo), "clubs to ask for,", len(held), "held")
    failed = 0
    for i, c in enumerate(todo, 1):
        slug = re.sub(r"[^a-z0-9]+", "-", last[c][1].lower()).strip("-") or "team"
        url = f"https://www.fotmob.com/teams/{c}/overview/{slug}"
        try:
            held[c] = parse(fotmob._page_props(fotmob._download(url), url))
            failed = 0
        except fotmob.FetchError as exc:
            print(c, last[c][1], exc)
            if any(f"HTTP {n}" in str(exc) for n in (401, 403, 429)) or (failed := failed + 1) >= 5:
                print("stopped")
                return
        temp = OUT.with_suffix(".tmp")
        temp.write_text(json.dumps(held, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, OUT)
        if i % 50 == 0:
            print(i, "of", len(todo), "with a place", sum(bool(v and v["at"]) for v in held.values()))
        time.sleep(random.uniform(4, 8))
    print("done:", len(held))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
