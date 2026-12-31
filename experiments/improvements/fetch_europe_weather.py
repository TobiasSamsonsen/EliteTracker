"""The weather at every European match and the usual climate at each club's ground (research only, manual). After `fetch_europe_clubs.py`.

    PYTHONPATH=src python experiments/improvements/fetch_europe_weather.py

- Open-Meteo's archive (ERA5; free without a key for non-commercial use up to 10,000 calls a day, CC BY 4.0): the match day at the home ground,
  one call a match, newest first, 70 a minute and at most 9,000 a run.
- NASA POWER's climatology (free, no key): the mean temperature of each month at each ground, one call a club, about 1 a second.
Saves data/raw/europe_weather.json: {matches: {id: [temperature C, precipitation mm over the match, wind km/h, snow depth m]}, climate:
{club: [January, ... December]}, height: {club: metres}}. Resumable; the first 401, 403 or 429 ends that source. A neutral match and a home match moved to another
ground are read at the home club's own ground.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path("data/raw/europe_weather.json")
sys.path.insert(0, "experiments/improvements")


class Refused(Exception):
    pass


def get(url):
    for wait in (5, 20, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; weather research)"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 429):
                raise Refused(exc.code) from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            pass
        if wait:
            time.sleep(wait)
    return None


def save(held):
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8")
    os.replace(temp, OUT)


def main():
    import europe_state
    clubs = json.loads(Path("data/raw/europe_clubs.json").read_text(encoding="utf-8"))
    at = {c: v["at"] for c, v in clubs.items() if v and v["at"]}
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"matches": {}, "climate": {}, "height": {}}
    months = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
    try:
        for c in [c for c in at if c not in held["climate"]]:
            got = get(f"https://power.larc.nasa.gov/api/temporal/climatology/point?parameters=T2M&community=AG&longitude={at[c][1]:.3f}&latitude={at[c][0]:.3f}&format=JSON")
            if got:
                t = got["properties"]["parameter"]["T2M"]
                held["climate"][c] = [round(t[m], 1) for m in months]
                save(held)
            time.sleep(1)
    except Refused as exc:
        print("NASA POWER stopped:", exc)
    print("climate", len(held["climate"]))
    rows = [m for m in europe_state.load()[0] if m["comp"] and m["h"] in at and m["id"] not in held["matches"]]
    rows = sorted(rows, key=lambda m: m["utc"], reverse=True)[:9000]
    print(len(rows), "matches to ask for")
    try:
        for i, m in enumerate(rows, 1):
            began = time.monotonic()
            day, hour = m["utc"][:10], int(m["utc"][11:13])
            got = get(f"https://archive-api.open-meteo.com/v1/archive?latitude={at[m['h']][0]:.3f}&longitude={at[m['h']][1]:.3f}&start_date={day}&end_date={day}"
                      "&hourly=temperature_2m,precipitation,wind_speed_10m,snow_depth&timezone=UTC")
            if got and got.get("hourly"):
                h, span = got["hourly"], slice(hour, hour + 2)
                pick = lambda k: [v for v in h[k][span] if v is not None]
                mean = lambda v: round(sum(v) / len(v), 2) if v else None
                held["matches"][m["id"]] = [mean(pick("temperature_2m")), round(sum(pick("precipitation")), 1), mean(pick("wind_speed_10m")), mean(pick("snow_depth"))]
                held["height"][m["h"]] = got.get("elevation")
            if i % 100 == 0:
                save(held)
            if i % 1000 == 0:
                print(i, "of", len(rows))
            time.sleep(max(0.0, 60 / 70 - (time.monotonic() - began)))
    except Refused as exc:
        print("Open-Meteo stopped:", exc)
    save(held)
    print("done:", len(held["matches"]), "matches")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
