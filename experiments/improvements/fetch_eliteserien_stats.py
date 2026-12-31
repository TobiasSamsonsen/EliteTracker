"""`fetch_europe_stats.py` for Eliteserien 2021-2026, on our own match ids (research only, manual). About 3 requests a second; the first refusal ends the run.

    PYTHONPATH=src python experiments/improvements/fetch_eliteserien_stats.py FOLDER      # -> data/raw/europe_stats_nor.jsonl
"""
import json
import sys
import time

from elitetracker.pipeline import load_slices
from elitetracker.sources import pitchapi

sys.path.insert(0, "experiments/improvements")
from fetch_europe_stats import RAW, ROOT, compact  # noqa: E402

OUT = RAW / "europe_stats_nor.jsonl"
key = pitchapi.api_key(ROOT / ".env")
held = {json.loads(x)[0] for x in OUT.open(encoding="utf-8")} if OUT.exists() else set()
with OUT.open("a", encoding="utf-8", newline="\n") as f:
    for s in load_slices():
        if s.league != "eliteserien" or not 2021 <= s.season <= 2026:
            continue
        index, missing = pitchapi.match_index(pitchapi.fetch_season_matches(s.season, key=key)), 0
        for m in s.matches:
            if not m.played or m.match_id in held:
                continue
            found = pitchapi.find_pitch_match(m, index)
            if not found:
                missing += 1
                continue
            got = pitchapi._get_optional(f"/v1/matches/{found['id']}/stats", key=key)      # a 401, 402, 403 or 429 is raised and ends it
            stats = compact(got) if got else None
            f.write(json.dumps([m.match_id, None, stats or None], separators=(",", ":")) + "\n")
            time.sleep(0.2)
        f.flush()
        print(s.season, "not found", missing, flush=True)
