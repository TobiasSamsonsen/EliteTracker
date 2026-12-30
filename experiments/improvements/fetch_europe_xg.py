"""xG of the matches in data/raw/europe_pitchapi.json, from PitchAPI's shots (research only): one request a match, resumable.

    python experiments/improvements/fetch_europe_xg.py europe     # UEFA's competitions; `home` for the five leagues
Writes data/raw/europe_xg_pitchapi.json: {match: [home xG, away xG] or null}, shoot-outs left out.
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/europe_xg_pitchapi.json")
stop = threading.Event()


def main() -> None:
    key = pitchapi.api_key()
    data = json.loads(Path("data/raw/europe_pitchapi.json").read_text(encoding="utf-8"))
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    europe = sys.argv[1] == "europe"
    todo = [r for k, rows in data["pages"].items() if (data["leagues"][k.split(":")[0]]["country"] is None) == europe
            for r in rows if r[8] == "finished" and r[0] not in held]

    def one(r):
        if stop.is_set():
            return r[0], "stopped"
        time.sleep(0.2)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{r[0]}/shots", key=key) or {}
            shots = pitchapi._flatten_shots({"periods": [p for p in got.get("periods") or []
                                                         if "penalt" not in str(p.get("period")).lower()]})   # no shoot-out
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
            return r[0], "failed"
        if not shots:
            return r[0], None
        xg = [0.0, 0.0]
        for s in shots:
            xg[0 if s.get("team_id") == r[2] else 1] += s.get("expected_goals") or 0.0
        return r[0], [round(v, 3) for v in xg]

    def save():
        OUT.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8")

    failed = 0
    with ThreadPoolExecutor(4) as pool:
        for i, (mid, xg) in enumerate(pool.map(one, todo), 1):
            if isinstance(xg, str):
                failed += 1
            else:
                held[mid] = xg
            if i % 200 == 0:
                save()
                print(i, "of", len(todo), "failed", failed, flush=True)
    save()
    print("done", len(held), "held,", sum(v is None for v in held.values()), "without shots,", failed, "failed", "(STOPPED)" if stop.is_set() else "")


if __name__ == "__main__":
    main()
