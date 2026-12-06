"""One-off, local (no network), 2026-12-06: penalties taken per side, from the shot lists in
data/raw/fotmob_match_extras.json (situation "Penalty"; in that file side 1 is the home side: its goals match
the home score in 1,123 of 1,153 decided matches), and card minutes (side 0 home there), from
data/raw/fotmob_match_cards.json where it covers a match, into data/referees.json for the referee pages.
New matches get both from the refresh (parse_match_referee); what is still missing comes from
`python -m elitetracker.research referees --details` (manual, polite, 4-8 s a page).
Card minutes already there are never overwritten; penalties are rewritten from the shot lists (a first run
read side 0 as home and swapped them). Run: python experiments/improvements/referee_details_from_extras.py
"""
from __future__ import annotations

import json
from pathlib import Path

from elitetracker.sources.fotmob import REFEREES_PATH, load_referees, save_referees

ROOT = Path(__file__).resolve().parents[2]
extras = json.loads((ROOT / "data" / "raw" / "fotmob_match_extras.json").read_text(encoding="utf-8"))
cards = json.loads((ROOT / "data" / "raw" / "fotmob_match_cards.json").read_text(encoding="utf-8"))["matches"]
path = ROOT / REFEREES_PATH
data = load_referees(path)
pens = minutes = 0
for mid, entry in data["matches"].items():
    shots = (extras.get(mid) or {}).get("shots")
    if shots:
        count = [0, 0]
        for _minute, side, _xg, situation, *_ in shots:
            if situation == "Penalty":
                count[1 - side] += 1     # side 1 is home in the extras file
        entry["penalties"] = count
        pens += 1
    events = (cards.get(mid) or {}).get("cards")
    total = sum(entry.get("yellow") or [0, 0]) + sum(entry.get("red") or [0, 0])
    # Only when the events hold every card the stats count.
    if events is not None and "cards_at" not in entry and len(events) == total:
        entry["cards_at"] = [[int(m), int(s), "Y" if kind == "Yellow" else "R"] for m, s, kind in events]
        minutes += 1
save_referees(data, path)
have_p = sum("penalties" in e for e in data["matches"].values())
have_m = sum("cards_at" in e for e in data["matches"].values())
print(f"added penalties to {pens}, card minutes to {minutes}; now {have_p} and {have_m} of {len(data['matches'])}")
