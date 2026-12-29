"""The seasons before 2021/22 for `europe_odds2.py` (research only): UEFA's competitions with qualifying from 2015/16,
the domestic leagues from 2014, and UEFA's association coefficients of 2015-2017.

    python experiments/improvements/fetch_europe_past.py pitchapi    # nine leagues, about a minute
    python experiments/improvements/fetch_europe_past.py fotmob      # the rest, 4-8 s apart, about 17 minutes

Adds to data/raw/europe_matches.json, europe_pitchapi.json and uefa_coefficients.json. Resumable; the fotmob part stops at
the first 403 or 429 (docs/data.md, "Scraping rules"). The season 2021 is read twice for a league whose source changes
there, so that its clubs can be joined by kick-off and score.
"""
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from elitetracker.sources import fotmob, pitchapi, uefa

RAW = Path("data/raw")
UEFA = ("10611", "42", "10613", "73")
FOTMOB = {"SWE": 67, "SCO": 64, "SUI": 69, "DEN": 46, "FIN": 51, "ISL": 215, "IRL": 126, "BEL": 40, "AUT": 38, "CZE": 122, "POL": 196,
          "CRO": 252, "GRE": 135, "ISR": 127, "SVK": 176, "SRB": 182, "ROU": 189, "LVA": 226}
PITCH = {"ENG": "l_4WFCIZ", "ESP": "l_0ErfuF", "GER": "l_1Isor4", "ITA": "l_0ALvwF", "FRA": "l_3FJFUl", "NED": "l_4H43wr",
         "POR": "l_4QexZg", "TUR": "l_0S1uaf", "RUS": "l_2Mh0jT"}
CL_EL = {"l_0bfbkO": "42", "l_38d9HA": "73"}


def save(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def from_pitchapi() -> None:
    path, key = RAW / "europe_pitchapi.json", pitchapi.api_key()
    data = json.loads(path.read_text(encoding="utf-8"))
    for nat, lid in PITCH.items():
        data["leagues"].setdefault(lid, {"name": nat, "country": nat})
    for lid in [*PITCH.values(), *CL_EL]:
        for y in range(2015 if lid in CL_EL else 2014, 2022):
            k = f"{lid}:{y}/{y + 1}"
            if k in data["pages"]:
                continue
            try:
                got = pitchapi._get(f"/v1/leagues/{lid}/matches?season={y}/{y + 1}&status=all", key=key)["matches"]
            except fotmob.FetchError as exc:
                print("  none:", k, str(exc)[:80])
                continue
            data["pages"][k] = [[m["id"], m["time_utc"], m["home_team"]["id"], m["away_team"]["id"], m["home_team"]["name"],
                                 m["away_team"]["name"], m["score_home"], m["score_away"], m["status"]] for m in got]
            print(k, len(got), dict(Counter(m["status"] for m in got)))
            time.sleep(0.3)
    save(path, data)
    path = RAW / "uefa_coefficients.json"
    coef = json.loads(path.read_text(encoding="utf-8"))
    for y in (2015, 2016, 2017):
        if str(y) not in coef:
            rows = json.loads(fotmob._download(uefa._URL.format(season=y)))["data"]["members"]
            coef[str(y)] = [[r["member"]["countryCode"], r["member"].get("countryName"), r["overallRanking"]["position"],
                             r["overallRanking"]["totalPoints"]] for r in rows]
            print("coefficients", y, len(rows), [r for r in coef[str(y)] if r[0] == "NOR"])
            time.sleep(2)
    save(path, dict(sorted(coef.items())))


def from_fotmob() -> None:
    path = RAW / "europe_matches.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    jobs = [(lid, None, 2015, 2020) for lid in UEFA] + [(str(i), nat, 2014, 2021) for nat, i in FOTMOB.items()]
    for lid, nat, first, last in jobs:
        held = data["leagues"].get(lid, {})
        summer = nat in ("SWE", "FIN", "ISL", "IRL", "LVA")
        for y in range(last, first - 1, -1):
            season = str(y) if summer else f"{y}/{y + 1}"
            if f"{lid}:{season}" in data["pages"] or (held and season not in held["seasons"]):
                continue
            url = f"https://www.fotmob.com/leagues/{lid}/matches/x?season={season}"
            time.sleep(random.uniform(4, 8))
            try:
                p = fotmob._page_props(fotmob._download(url), url)
            except fotmob.FetchError as exc:
                if "403" in str(exc) or "429" in str(exc):
                    print("STOPPED, refused:", exc)
                    return
                print("  skipped:", exc)
                continue
            d = p.get("details") or {}
            if str(d.get("selectedSeason")) != season or (nat and d.get("country") != nat):
                print(f"  !! {lid}:{season}: got {d.get('name')} {d.get('country')} {d.get('selectedSeason')}")
                continue
            held = data["leagues"].setdefault(lid, {"name": d.get("name"), "country": nat, "seasons": p.get("allAvailableSeasons") or []})
            rows = []
            for m in (p.get("fixtures") or {}).get("allMatches") or []:
                st = m.get("status") or {}
                rows.append([m["id"], st.get("utcTime"), m["home"]["id"], m["away"]["id"], m["home"]["name"], m["away"]["name"],
                             st.get("scoreStr") if st.get("finished") and not st.get("cancelled") else None,
                             (st.get("reason") or {}).get("short"), str(m.get("round")), bool(st.get("awarded"))])
            data["pages"][f"{lid}:{season}"] = rows
            save(path, data)
            print(f"{nat or 'UEFA'} {lid}:{season} {len(rows)}")
    print("done")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    {"pitchapi": from_pitchapi, "fotmob": from_fotmob}[sys.argv[1]]()
