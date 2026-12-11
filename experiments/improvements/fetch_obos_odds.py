"""OBOS-ligaen run-in odds from Sofascore, once (December 2026, for the
table-stakes fit in `stakes_market.py`; football-data has no OBOS-ligaen).

Rounds 25 on of every season 2015-2026: Sofascore's full-time 1X2 market,
the opening and the last (closing) price, decimal. One request at a time,
jittered waits, stop at 403/429, saved after every match to
data/raw/sofascore_obos_odds.json: {match_id: {"open": [h, d, a],
"close": [h, d, a], "event": id}}. Matched to our matches by season and the
two clubs' name keys (`sofascore._key`).

    PYTHONPATH=src python experiments/improvements/fetch_obos_odds.py
"""
from __future__ import annotations

import json
import random
import time
from fractions import Fraction
from pathlib import Path

from elitetracker.pipeline import load_slices
from elitetracker.sources import sofascore as sf

OUT = Path("data/raw/sofascore_obos_odds.json")
FROM_ROUND = 25


def decimal(fractional: str) -> float:
    return round(float(Fraction(fractional)) + 1.0, 4)


def wait() -> None:
    time.sleep(1.2 + random.random() * 1.0)


def main() -> None:
    seasons = {s["year"]: s["id"] for s in sf._get(
        "https://www.sofascore.com/api/v1/unique-tournament/22/seasons")["seasons"]}
    ours = {}
    for s in load_slices():
        if s.league == "obosligaen":
            for m in s.matches:
                if m.played:
                    ours[(s.season, sf._key(m.home), sf._key(m.away))] = m.match_id
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    unmatched = []
    for year in range(2015, 2027):
        sid = seasons.get(str(year))
        if not sid:
            print(year, "no Sofascore season")
            continue
        events, page = [], 0
        while True:
            wait()
            payload = sf._get(f"https://www.sofascore.com/api/v1/unique-tournament/22/season/{sid}/events/last/{page}")
            events += payload.get("events", [])
            if not payload.get("hasNextPage"):
                break
            page += 1
        late = [e for e in events if e.get("status", {}).get("type") == "finished"
                and (e.get("roundInfo") or {}).get("round", 0) >= FROM_ROUND]
        got = 0
        for e in late:
            mid = ours.get((year, sf._key(e["homeTeam"]["name"]), sf._key(e["awayTeam"]["name"])))
            if not mid:
                unmatched.append((year, e["homeTeam"]["name"], e["awayTeam"]["name"]))
                continue
            if mid in out:
                continue
            wait()
            try:
                od = sf._get(f"https://www.sofascore.com/api/v1/event/{e['id']}/odds/1/all")
            except Exception as exc:  # a match without odds answers 404 (curl_cffi's HTTPError)
                if "404" in str(exc):
                    continue
                raise
            market = next((mk for mk in od.get("markets", []) if mk.get("marketName") == "Full time"), None)
            if not market or len(market.get("choices", [])) != 3:
                continue
            ch = {c["name"]: c for c in market["choices"]}
            try:
                out[mid] = {"event": e["id"],
                            "open": [decimal(ch[k]["initialFractionalValue"]) for k in ("1", "X", "2")],
                            "close": [decimal(ch[k]["fractionalValue"]) for k in ("1", "X", "2")]}
            except (KeyError, ValueError, ZeroDivisionError):
                continue
            got += 1
            OUT.write_text(json.dumps(out, indent=0) + "\n", encoding="utf-8", newline="\n")
        print(f"{year}: {len(late)} run-in matches, {got} new odds, {len(out)} stored", flush=True)
    print("unmatched:", len(unmatched), unmatched[:10])


if __name__ == "__main__":
    main()
