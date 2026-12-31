"""Gather every result behind the ratings of Europe's clubs into `data/europe_history.json` (seasons to 2025) and start
`data/europe_results.json` (from 2026), from the research's raw files. Run once, December 2026; `sources/europe_results.py` keeps the
second current.

    PYTHONPATH=src python experiments/improvements/europe_history.py FOLDER      # FOLDER holds data/raw/europe_*.json
"""
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
import europe_rating as er  # noqa: E402
from elitetracker.sources import europe_results as live  # noqa: E402

LIVE_FROM = 2026


def main(folder: str) -> None:
    st, matches, coef, country, xg = er.sources(folder)
    raw = Path(folder) / "data/raw/europe_matches.json"
    foto = json.loads(raw.read_text(encoding="utf-8"))
    asked = datetime.fromtimestamp(raw.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    seasons, coming, name = defaultdict(set), {}, {}
    for key, rows in foto["pages"].items():
        lid, season = key.split(":")
        seasons[lid].add(season)
    countries = {v["country"]: [v["name"], int(lid), "autumn" if "/" in max(seasons[lid]) else "spring"]
                 for lid, v in foto["leagues"].items() if lid not in live.UEFA.values() and v.get("country")}
    pages = defaultdict(list)
    for m in matches:
        for c, n in ((m["h"], m["hn"]), (m["a"], m["an"])):
            name[c] = n
        where = m["comp"] or m["country"]
        if where == "NOR":
            continue                                          # the site's own matches
        pages[f"{where}:{m['season']}"].append([m["utc"][:10], m["h"], m["a"], m["hg"], m["ag"], m["xg"] if m["comp"] else xg.get(m["id"]), bool(m["neutral"])])
    odd = {r[1] for rows in pages.values() for r in rows if not r[1].isdigit()} | {r[2] for rows in pages.values() for r in rows if not r[2].isdigit()}
    print("clubs without a fotmob id:", len(odd), "in", sorted({k for k, rows in pages.items() for r in rows if {r[1], r[2]} & odd})[:12])
    number = {c: str(900000000 + i) for i, c in enumerate(sorted(odd))}      # PitchAPI's clubs of old seasons no page of fotmob joins
    for rows in pages.values():
        for r in rows:
            r[1], r[2] = number.get(r[1], r[1]), number.get(r[2], r[2])
    clubs = {number.get(c, c): [n, country.get(c)] for c, n in name.items()}
    for where, lid in [*live.UEFA.items(), *((n, str(v[1])) for n, v in countries.items())]:
        latest = max((s for s in seasons[lid] if int(s[:4]) >= LIVE_FROM), default=None)
        waiting = [r[1] for r in foto["pages"].get(f"{lid}:{latest}", []) if r[1] and not r[6]]
        coming[where] = min(waiting, default=None)
    old = {k: live.pack(v) for k, v in pages.items() if int(k.split(":")[1]) < LIVE_FROM}
    new = {k: live.pack(v) for k, v in pages.items() if int(k.split(":")[1]) >= LIVE_FROM}
    inside = lambda p: {str(c) for page in p.values() for r in page["rows"] for c in r[1:3]}
    first = min(coef)
    live._write(live.HISTORY_PATH, live._text({"countries": {}, "coefficients": coef[first], "clubs": {c: clubs[c] for c in inside(old)}, "pages": old}).replace(",\n[", ",["))
    live._write(live.RESULTS_PATH, live._text({"countries": countries, "asked": dict.fromkeys(coming, asked), "next": coming, "clubs": {c: clubs[c] for c in inside(new)}, "pages": new}))
    for p in (live.HISTORY_PATH, live.RESULTS_PATH):
        d = json.loads(p.read_text(encoding="utf-8"))
        print(p, round(p.stat().st_size / 1e6, 2), "MB,", len(d["pages"]), "pages,", sum(len(v["rows"]) for v in d["pages"].values()), "matches,", len(d["clubs"]), "clubs")


if __name__ == "__main__":
    main(sys.argv[1])
