"""The names behind PitchAPI's player ids, to match FotMob's line-ups of the qualifying matches to them (research only, manual): the
line-ups of the listed matches once more, starters and bench. Resumable; stops at the first 401, 402, 403 or 429.

    PYTHONPATH=src python experiments/improvements/fetch_europe_player_names.py MATCHES.json

MATCHES.json: a list of PitchAPI match ids. Writes data/raw/europe_player_names.json: {"done": [match], "names": {player: name}}.
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/europe_player_names.json")
stop = threading.Event()


def main(wanted):
    key = pitchapi.api_key()
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"done": [], "names": {}}
    done = set(held["done"])
    todo = [m for m in json.loads(Path(wanted).read_text(encoding="utf-8")) if m not in done]
    print(len(todo), "matches to ask for", flush=True)

    def one(mid):
        if stop.is_set():
            return mid, None
        time.sleep(0.45)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{mid}/lineups", key=key) or {}
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
                print("stopped:", exc, flush=True)
            return mid, None
        return mid, {p["player_id"]: p.get("name") or p.get("player_name") for side in ("home", "away") for part in ("starters", "subs")
                     for p in (got.get(side) or {}).get(part) or [] if p.get("player_id")}

    def save():
        temp = OUT.with_suffix(".tmp")
        temp.write_text(json.dumps(held, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, OUT)
    with ThreadPoolExecutor(5) as pool:
        for i, (mid, got) in enumerate(pool.map(one, todo), 1):
            if got is not None:
                held["done"].append(mid)
                held["names"].update({p: n for p, n in got.items() if n})
            if i % 500 == 0:
                save()
                print(i, "of", len(todo), "| names", len(held["names"]), flush=True)
    save()
    print("done:", len(held["done"]), "matches,", len(held["names"]), "names", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main(sys.argv[1])
