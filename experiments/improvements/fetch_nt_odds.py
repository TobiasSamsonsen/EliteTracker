"""Norsk Tipping's odds before kick-off, as FotMob keeps them, for the matches with no market benchmark yet (research only,
manual, opt-in): OBOS-ligaen 2023-2026, and the UEFA club matches from November 2022 on, where FotMob's odds begin.

    PYTHONPATH=src python experiments/improvements/fetch_nt_odds.py probe | fetch

By the scraping rules (docs/data.md): one request at a time, 4-8 s apart, saved after every match, a stop at the first refusal.
`data/raw/odds_nt.json`: {"odds": {match id: [home, draw, away]}, "none": [ids FotMob has no settled odds for]}. Safe to run again.
"""
import json
import os
import random
import sys
import time
from pathlib import Path

from elitetracker.pipeline import load_slices
from elitetracker.sources import fotmob

OUT = Path("data/raw/odds_nt.json")
UEFA = {"42": 0, "73": 0, "10216": 0, "10611": 1, "10613": 1, "10615": 1}      # the competitions, then their qualifying


def groups():
    """The matches to ask for, most wanted first: (group, id, date, home goals, away goals)."""
    pages = json.loads(Path("data/raw/europe_matches.json").read_text(encoding="utf-8"))["pages"]
    ours, obos = set(), []
    for s in load_slices():
        for m in s.matches:
            if s.league == "eliteserien":
                ours |= {str(m.home_id), str(m.away_id)}
            elif m.played and 2023 <= s.season <= 2026:
                obos.append((f"obos {s.season}", m.match_id, m.date, m.home_goals, m.away_goals))
    out = []
    for key, rows in pages.items():
        lid, season = key.split(":")
        if lid not in UEFA:
            continue
        for mid, utc, h, a, hn, an, score, reason, _, awarded in rows:
            if not score or awarded or reason != "FT" or utc[:10] < "2022-11-15":
                continue
            hg, ag = (int(q) for q in score.split(" - "))
            nor = str(h) in ours or str(a) in ours
            out.append((-1 if nor else UEFA[lid] * 10 + (2026 - int(season[:4])), f"{'nor' if nor else lid} {season}", str(mid), utc[:10], hg, ag))
    out = [(g, *rest) for g, *rest in sorted(out, key=lambda q: (q[0], -int(q[3].replace("-", ""))))]
    main = [q[1:] for q in out if q[0] < 2]                          # Norway's clubs, this season and the last
    rest = [q[1:] for q in out if q[0] >= 2]
    return main + sorted(obos, key=lambda q: q[2], reverse=True) + rest


def main(mode):
    todo = groups()
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"odds": {}, "none": []}
    if mode == "probe":                                               # two matches a group: is there anything to fetch?
        seen, few = {}, []
        for q in todo:
            seen[q[0]] = seen.get(q[0], 0) + 1
            if seen[q[0]] in (1, 40):
                few.append(q)
        todo = few
    todo = [q for q in todo if q[1] not in held["odds"] and q[1] not in held["none"]]
    print(len(todo), "matches to ask for,", len(held["odds"]), "held", flush=True)
    for n, (group, mid, date, hg, ag) in enumerate(todo, 1):
        if n > 1:
            time.sleep(random.uniform(4, 8))
        try:
            answer = fotmob.fetch_match_odds(mid)
            prices = fotmob.parse_match_odds(answer, hg, ag) if answer else None
        except fotmob.OddsRefused as exc:
            print("stopped at", group, mid, date, exc, flush=True)
            return
        except fotmob.FetchError as exc:
            print("  skipped", group, mid, date, exc, flush=True)     # not marked: asked again next time
            continue
        if prices:
            held["odds"][mid] = prices
        else:
            held["none"].append(mid)
        temp = OUT.with_suffix(".tmp")
        temp.write_text(json.dumps(held), encoding="utf-8")
        os.replace(temp, OUT)
        if mode == "probe" or n % 50 == 0:
            print(f"  {n}/{len(todo)} {group} {date} {prices}", flush=True)
    print("done:", len(held["odds"]), "held,", len(held["none"]), "without", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
