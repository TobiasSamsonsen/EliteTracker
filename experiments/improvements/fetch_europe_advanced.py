"""xT and what else PitchAPI makes from every action (VAEP, box entries, pressing, pace ...) for the matches of `fetch_europe_stats.py` (research only, manual).

    PYTHONPATH=src python experiments/improvements/fetch_europe_advanced.py FOLDER

One request a match, UEFA's first and then the newest; resumable. About 17 a second, half that while `fetch_europe_stats.py` is running (the plan allows about 40); the first
401, 402, 403 or 429 ends the run. Appends to data/raw/europe_advanced.jsonl: [match id, {name: [home, away]}] with `match_extras.json`'s names, or null: it is there for most matches from
2023 on, for some of 2021 and few of 2022.
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

ROOT = Path(sys.argv[1])
RAW = ROOT / "data" / "raw"
OUT, OTHER = RAW / "europe_advanced.jsonl", RAW / "europe_stats.jsonl"
stop = threading.Event()


def main():
    key = pitchapi.api_key(ROOT / ".env")
    home = json.loads((RAW / "europe_home_xg.json").read_text(encoding="utf-8"))
    euro = json.loads((RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    held = {json.loads(line)[0] for line in OUT.open(encoding="utf-8")} if OUT.exists() else set()
    first = [r for k, rows in euro["pages"].items() if euro["leagues"][k.split(":")[0]]["country"] is None for r in rows if r[8] == "finished"]
    then = [r for rows in home["lists"].values() for r in rows if home["xg"].get(r[0])]
    rows = sorted(first, key=lambda r: r[1], reverse=True) + sorted(then, key=lambda r: r[1], reverse=True)
    todo = [(i, h) for i, h in dict((r[0], r[2]) for r in rows).items() if i not in held]
    print(len(todo), "to ask for", flush=True)

    def one(row):
        mid, side = row
        if stop.is_set():
            return mid, "stopped"
        time.sleep(1.3 if time.time() - OTHER.stat().st_mtime < 90 else 0.6)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{mid}/advanced", key=key)
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
                print("stopped:", exc, flush=True)
            return mid, "failed"
        found = (pitchapi.parse_match_extras(side, advanced_data=got) or {}).get("advanced") if got else None
        return mid, {k: v for k, v in found.items() if None not in v} if found else None

    failed = empty = 0
    t0 = time.time()
    with ThreadPoolExecutor(12) as pool, OUT.open("a", encoding="utf-8", newline="\n") as f:
        for i, (mid, got) in enumerate(pool.map(one, todo), 1):
            if isinstance(got, str):
                failed += 1
            else:
                empty += got is None
                f.write(json.dumps([mid, got], separators=(",", ":")) + "\n")
            if i % 500 == 0:
                f.flush()
                print(i, "of", len(todo), "failed", failed, "without", empty, f"{i / (time.time() - t0):.1f} a second", flush=True)
    print("done, failed", failed, "without", empty, flush=True)


if __name__ == "__main__":
    main()
