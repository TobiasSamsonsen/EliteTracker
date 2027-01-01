"""Every team statistic PitchAPI has (shots, on target, big chances, possession, corners, duels, cards ...) for the matches whose xG
`fetch_europe_home_xg.py` and `fetch_europe_xg.py` hold: 27 leagues and UEFA's three competitions, 2021 on (research only, manual).

    PYTHONPATH=src python experiments/improvements/fetch_europe_stats.py FOLDER [LIMIT]     # FOLDER: the project's root with data/raw and .env

One request a match, about 15 a second (the plan allows about 40), resumable; the first 401, 402, 403 or 429 ends the run. The archive before
2025 needs the Pro plan. Appends to data/raw/europe_stats.jsonl: [match id, home team id, {key: [home, away]}] a line, or [match id, null, null]
where there is nothing. A statistic written "345 (85%)" is held as `key` and `key%`.
"""
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

ROOT = Path(sys.argv[1])
RAW = ROOT / "data" / "raw"
OUT = RAW / "europe_stats.jsonl"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
stop = threading.Event()


def numbers(text):
    return [float(x) for x in NUMBER.findall(str(text))] if text is not None else []


def compact(data):
    out = {}
    for period in data.get("periods") or []:
        if str(period.get("period")).lower() != "all":
            continue
        for group in period.get("groups") or []:
            for item in group.get("items") or []:
                h, a = numbers(item.get("home")), numbers(item.get("away"))
                if h and a and item.get("key"):
                    out.setdefault(item["key"], [h[0], a[0]])
                    if len(h) > 1 and len(a) > 1:
                        out.setdefault(item["key"] + "%", [h[1], a[1]])
    return out


def main():
    key = pitchapi.api_key(ROOT / ".env")
    home = json.loads((RAW / "europe_home_xg.json").read_text(encoding="utf-8"))
    euro = json.loads((RAW / "europe_pitchapi.json").read_text(encoding="utf-8"))
    held = {json.loads(line)[0] for line in OUT.open(encoding="utf-8")} if OUT.exists() else set()
    first = [r[0] for k, rows in euro["pages"].items() if euro["leagues"][k.split(":")[0]]["country"] is None for r in rows if r[8] == "finished"]
    then = [r[0] for r in sorted((r for rows in home["lists"].values() for r in rows if home["xg"].get(r[0])), key=lambda r: r[1], reverse=True)]
    todo = [i for i in dict.fromkeys(first + then) if i not in held][:int(sys.argv[2]) if len(sys.argv) > 2 else None]
    print(len(first), "European,", len(then), "league;", len(todo), "to ask for", flush=True)

    def one(mid):
        if stop.is_set():
            return mid, "stopped"
        time.sleep(0.6)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{mid}/stats", key=key)
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
                print("stopped:", exc, flush=True)
            return mid, "failed"
        found = compact(got) if got else None
        return mid, [(got.get("home_team") or {}).get("id"), found] if found else [None, None]

    failed = empty = 0
    t0 = time.time()
    with ThreadPoolExecutor(12) as pool, OUT.open("a", encoding="utf-8", newline="\n") as f:
        for i, (mid, got) in enumerate(pool.map(one, todo), 1):
            if isinstance(got, str):
                failed += 1
            else:
                empty += got[1] is None
                f.write(json.dumps([mid, *got], separators=(",", ":")) + "\n")
            if i % 500 == 0:
                f.flush()
                print(i, "of", len(todo), "failed", failed, "empty", empty, f"{i / (time.time() - t0):.1f} a second", flush=True)
    print("done, failed", failed, "empty", empty, flush=True)


if __name__ == "__main__":
    main()
