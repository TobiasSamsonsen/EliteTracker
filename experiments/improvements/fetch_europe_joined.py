"""The leagues the research read from PitchAPI, from fotmob's pages instead, so that every club has the id the live refresh meets
(`europe_history.py`). One page at a time, 4-8 s apart, saved after each, stopping at the first 403 or 429. Resumable.

    PYTHONPATH=src python experiments/improvements/fetch_europe_joined.py
"""
import json
from pathlib import Path

from elitetracker.sources import europe_results as live

OUT = Path("experiments/improvements/out/europe_joined.json")
AUTUMN, SPRING = [f"{y}/{y + 1}" for y in range(2021, 2027)], [str(y) for y in range(2022, 2027)]
PAGES = {"TUR": ("71", AUTUMN), "RUS": ("63", AUTUMN), "SCO": ("64", AUTUMN[1:]), "SUI": ("69", AUTUMN[1:]), "SWE": ("67", SPRING)}


def main():
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for where, (league, seasons) in PAGES.items():
        for season in seasons:
            if (name := f"{where}:{season[:4]}") in data:
                continue
            try:
                raw = live.fetch(league, season)
            except live.FetchError as exc:
                print("skipped:", exc, flush=True)
                if "403" in str(exc) or "429" in str(exc):
                    return
                continue
            rows, names, coming = live.parse(raw, False)
            data[name] = dict(rows=rows, names=names, next=coming)
            OUT.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            print(name, len(rows), sorted(names.values())[:4], flush=True)


if __name__ == "__main__":
    main()
