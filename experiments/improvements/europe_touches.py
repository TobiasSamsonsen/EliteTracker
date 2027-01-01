"""The touches in the box of every match since 2021 that has them (PitchAPI, `fetch_europe_stats.py`) into the files behind the ratings of Europe's clubs, `data/europe_history.json` and
`data/europe_results.json`. Run once, January 2027; `sources/europe_results.py` adds the new matches' from fotmob.

    PYTHONPATH=src python experiments/improvements/europe_touches.py FOLDER      # FOLDER holds data/raw/europe_*.json

A match is found by its page, day, score and xG, which both have from the same source.
"""
import json
import sys
from collections import defaultdict
from datetime import date, timedelta

sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
import europe_rating as er  # noqa: E402
from elitetracker.sources import europe_results as live  # noqa: E402


def so_far(rows):
    """What `live.new_touches` holds of a season, club -> [its matches, played, touches]: up to the last one with touches, so that the next page read gives the ones after it. fotmob's totals are the same count."""
    of = defaultdict(list)
    for row in sorted(rows, key=lambda r: r[0]):
        for side in (0, 1):
            of[str(row[1 + side])].append(row[7][side] if len(row) > 7 and row[7] else None)
    held = {}
    for club, touches in of.items():
        n = next((i for i, v in enumerate(touches) if v is None), len(touches))
        if n and all(v is None for v in touches[n:]):
            held[club] = [n, n, sum(touches[:n])]
    return held


def main(folder: str) -> None:
    _, matches, _, _, xg = er.sources(folder)
    import europe_level as lv
    ids, _ = lv.our_ids(matches)
    touches = {}
    for line in (lv.e.RAW / "europe_stats.jsonl").open(encoding="utf-8"):
        mid, _, got = json.loads(line)
        if got and mid in ids and None not in (pair := got.get("touches_opp_box") or [None]):
            touches[ids[mid]] = [int(v) for v in pair]
    at = defaultdict(list)
    for m in matches:
        worth = m["xg"] if m["comp"] else xg.get(m["id"])
        if m["id"] in touches and worth:
            at[f"{m['comp'] or m['country']}:{m['season']}", m["utc"][:10], m["hg"], m["ag"], *(round(float(v), 2) for v in worth)].append(touches[m["id"]])
    print(len(touches), "matches with touches, Eliteserien's the site's own")
    for path in (live.HISTORY_PATH, live.RESULTS_PATH):
        text, n, lacking = path.read_text(encoding="utf-8"), 0, 0
        data = json.loads(text)
        for name, page in data["pages"].items():
            start = date.fromisoformat(page["from"]) if page["from"] else None
            for row in page["rows"]:
                if len(row) > 5 and row[5]:
                    found = at.get((name, (start + timedelta(days=row[0])).isoformat(), row[3], row[4], *row[5]), [])
                    if len(found) == 1:
                        row[:] = [*row[:6], row[6] if len(row) > 6 else 0, found[0]]
                        n += 1
                    else:
                        lacking += 1
        if path == live.RESULTS_PATH:
            data["touches"] = {name: held for name, page in data["pages"].items() if name.split(":")[0] not in live.UEFA and (held := so_far(page["rows"]))}
        out = live._text(data)
        live._write(path, out.replace(",\n[", ",[") if path == live.HISTORY_PATH else out)
        print(path, n, "matches got theirs,", lacking, "with xG have none;", round(len(text) / 1e6, 2), "->", round(path.stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main(sys.argv[1])
