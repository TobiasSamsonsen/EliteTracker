"""The starting elevens and benches of the European matches and of the domestic matches in `fetch_europe_home_xg.py`'s lists, 2021 on,
from PitchAPI (research only, manual): one request a match, resumable.

    PYTHONPATH=src python experiments/improvements/fetch_europe_lineups.py

Writes data/raw/europe_lineups.json: {match: [[home player, position], ...11], [away ...], [home bench], [away bench]] or null}, PitchAPI's
ids. About 8 requests a second, a fifth of what the Pro plan allows; the first 401, 402, 403 or 429 ends the run.
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/europe_lineups.json")
UEFA = ("l_0bfbkO", "l_38d9HA", "l_2WZ2tt")
stop = threading.Event()


def main():
    key = pitchapi.api_key()
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    europe = json.loads(Path("data/raw/europe_pitchapi.json").read_text(encoding="utf-8"))["pages"]
    lists = json.loads(Path("data/raw/europe_home_xg.json").read_text(encoding="utf-8"))["lists"]
    rows = {k: v for k, v in europe.items() if k.split(":")[0] in UEFA and int(k.split(":")[1][:4]) >= 2021}
    names = {n for v in rows.values() for r in v for n in (r[2], r[3])}
    todo = [(0, r[1], r[0]) for v in rows.values() for r in v if r[8] == "finished"]
    todo += [(1 if {r[2], r[3]} & names else 2, r[1], r[0]) for v in lists.values() for r in v]
    todo = [m for _, _, m in sorted(sorted(todo, key=lambda t: t[1], reverse=True), key=lambda t: t[0]) if m not in held]
    print(len(todo), "matches to ask for,", len(held), "held", flush=True)

    def side(d):
        return ([[p.get("player_id"), p.get("position_id")] for p in d.get("starters") or []], [p.get("player_id") for p in d.get("subs") or []])

    def one(mid):
        if stop.is_set():
            return mid, "stopped"
        time.sleep(0.45)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{mid}/lineups", key=key) or {}
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
                print("stopped:", exc, flush=True)
            return mid, "failed"
        (h, hb), (a, ab) = side(got.get("home") or {}), side(got.get("away") or {})
        return mid, [h, a, hb, ab] if len(h) == len(a) == 11 else None

    def save():
        temp = OUT.with_suffix(".tmp")
        temp.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, OUT)
    failed = 0
    with ThreadPoolExecutor(5) as pool:
        for i, (mid, got) in enumerate(pool.map(one, todo), 1):
            if isinstance(got, str):
                failed += 1
            else:
                held[mid] = got
            if i % 1000 == 0:
                save()
                print(i, "of", len(todo), "failed", failed, "without", sum(v is None for v in held.values()), flush=True)
    save()
    print("done:", len(held), "held,", sum(v is None for v in held.values()), "without,", failed, "failed", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
