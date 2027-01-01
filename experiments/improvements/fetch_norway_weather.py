"""The weather at every match of Eliteserien and OBOS-ligaen 2015-2026 (research only, manual; asked for on 31 December 2026: do some clubs cope better with rain?).

    PYTHONPATH=src python experiments/improvements/fetch_norway_weather.py [count]

Open-Meteo's archive (reanalysis, no key, free for non-commercial use up to 600 calls a minute, 5,000 an hour and 10,000 a day; CC BY 4.0). One call holds up to 14 days at one
ground, which counts as one. One at a time (it refuses several at once), at most 150 a minute; the first 401, 403 or 429 ends the run. Resumable. Saves data/raw/norway_weather.json:
{match id: [temperature C, mm in the two hours of the match, mm in the six hours before, wind km/h, gusts km/h, snow depth m, snowfall cm over those eight hours, humidity %]}, at the home club's usual ground.
"""
import datetime as dt
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "experiments/improvements/ml")
from features import GROUND  # noqa: E402

from elitetracker.pipeline import load_slices  # noqa: E402

OUT = Path("data/raw/norway_weather.json")
NAMES = "temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m,snow_depth,snowfall,relative_humidity_2m"
stop = threading.Event()


def windows(held):
    """Each ground's matches in as few spans of 14 days as will hold them."""
    by, missing = defaultdict(list), 0
    for s in load_slices():
        for m in s.matches:
            if not (2015 <= s.season <= 2026 and m.played and m.match_id not in held):
                continue
            if m.home_id not in GROUND or not m.time:
                missing += 1
                continue
            by[m.home_id].append((m.date, int(m.time[:2]), m.match_id))
    out = []
    for club, rows in by.items():
        rows.sort()
        while rows:
            last = (dt.date.fromisoformat(rows[0][0]) + dt.timedelta(12)).isoformat()
            n = sum(r[0] <= last for r in rows)
            out.append((club, rows[:n])); rows = rows[n:]
    return out, missing


def one(job):
    club, rows = job
    if stop.is_set():
        return []
    began = time.monotonic(); lat, lon = GROUND[club]
    first, last = dt.date.fromisoformat(rows[0][0]) - dt.timedelta(1), rows[-1][0]
    url = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat:.3f}&longitude={lon:.3f}&start_date={first}&end_date={last}&hourly={NAMES}&timezone=Europe%2FOslo"
    got = None
    for wait in (5, 20, 0):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; weather research)"}), timeout=60) as r:
                got = json.load(r)["hourly"]
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 429):
                stop.set(); print("stopped:", exc.code, exc.read()[:200], flush=True)
                return []
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError):
            pass
        time.sleep(wait)
    out = []
    for date, hour, mid in rows if got else ():
        i = got["time"].index(f"{date}T{hour:02d}:00")
        pick = lambda k, a, b: [v for v in got[k][i + a:i + b] if v is not None]
        mean = lambda v: round(sum(v) / len(v), 2) if v else None
        # an hour's rain is what fell in the hour before the time it carries
        out.append((mid, [mean(pick("temperature_2m", 0, 3)), round(sum(pick("precipitation", 1, 3)), 1), round(sum(pick("precipitation", -5, 1)), 1), mean(pick("wind_speed_10m", 0, 3)), max(pick("wind_gusts_10m", 0, 3), default=None),
                          mean(pick("snow_depth", 0, 1)), round(sum(pick("snowfall", -5, 3)), 2), mean(pick("relative_humidity_2m", 0, 3))]))
    time.sleep(max(0.0, 0.4 - (time.monotonic() - began)))
    return out


def main():
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    jobs, missing = windows(held)
    print(len(jobs), "calls for", sum(len(r) for _, r in jobs), "matches; no ground or time:", missing, "; on file", len(held), flush=True)
    if "count" in sys.argv:
        return

    def save():
        temp = OUT.with_suffix(".tmp"); temp.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8"); os.replace(temp, OUT)
    with ThreadPoolExecutor(1) as pool:
        for i, rows in enumerate(pool.map(one, jobs), 1):
            held.update(rows)
            if i % 200 == 0:
                save(); print(i, "of", len(jobs), len(held), "matches", flush=True)
    save(); print("stopped early:" if stop.is_set() else "done:", len(held), "matches", flush=True)
    sys.exit(1 if stop.is_set() else 0)


if __name__ == "__main__":
    main()
