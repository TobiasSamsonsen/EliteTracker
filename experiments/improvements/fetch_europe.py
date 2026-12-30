"""Results of Europe's top divisions and UEFA's three club competitions, for `europe_odds.py` (research only).

fotmob league pages (a season is one page), one at a time, 4-8 s apart, saved after every page, stopping at the
first 403 or 429 (docs/data.md, "Scraping rules"). Resumable: a page already held is not asked for again.
Clubs in Europe from a country without a league here are looked up on one club page each, which names the league.

    python experiments/improvements/fetch_europe.py          # writes data/raw/europe_matches.json
"""
import json
import random
import sys
import time
from pathlib import Path

from elitetracker.sources import fotmob

OUT = Path("data/raw/europe_matches.json")
UEFA = {"10611": "clq", "42": "cl", "10613": "elq", "73": "el", "10615": "eclq", "10216": "ecl"}
FIRST = 2021          # first season (its starting year) of the leagues PitchAPI covers and of UEFA's
FIRST_OTHER = 2023    # and of the other countries'
COVERED = {"ENG": 47, "ESP": 87, "GER": 54, "ITA": 55, "FRA": 53, "NED": 57, "POR": 61, "BEL": 40, "AUT": 38, "CRO": 252,
           "CZE": 122, "DEN": 46, "FIN": 51, "GRE": 135, "ISL": 215, "IRL": 126, "ISR": 127, "LVA": 226, "POL": 196,
           "ROU": 189, "SRB": 182, "SVK": 176}     # RUS, SCO, SWE, SUI and TUR: fetch_europe_pitchapi.py
PITCHAPI = {"RUS", "SCO", "SWE", "SUI", "TUR", "NOR"}
SAME = {"LAT": "LVA", "LTV": "LVA", "KVX": "KOS", "KSV": "KOS", "XKX": "KOS"}


class Blocked(Exception):
    pass


def pitchapi_home(path: Path) -> set[str]:
    """The clubs (fotmob ids) of the leagues read from PitchAPI."""
    d = json.loads(path.read_text(encoding="utf-8"))
    return {d["map"][c] for k, rows in d["pages"].items() if d["leagues"][k.split(":")[0]]["country"]
            for r in rows for c in r[2:4] if c in d["map"]}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"pages": {}, "leagues": {}, "clubs": {}}
    asked = 0

    def save() -> None:
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(OUT)

    def props(url: str) -> dict | None:
        nonlocal asked
        if asked:
            time.sleep(random.uniform(4, 8))
        asked += 1
        try:
            return fotmob._page_props(fotmob._download(url), url)
        except fotmob.FetchError as exc:
            if "403" in str(exc) or "429" in str(exc):
                raise Blocked(str(exc)) from exc
            print("  skipped:", exc)
            return None

    def page(lid, season: str | None) -> dict | None:
        p = props(f"https://www.fotmob.com/leagues/{lid}/matches/x" + (f"?season={season}" if season else ""))
        if not p or not p.get("details"):
            return None
        got = str(p["details"].get("selectedSeason") or "")
        if season and got != season:
            print(f"  {lid}: asked {season}, got {got}")
            return None
        rows = []
        for m in (p.get("fixtures") or {}).get("allMatches") or []:
            st = m.get("status") or {}
            rows.append([m["id"], st.get("utcTime"), m["home"]["id"], m["away"]["id"], m["home"]["name"], m["away"]["name"],
                         st.get("scoreStr") if st.get("finished") and not st.get("cancelled") else None,
                         (st.get("reason") or {}).get("short"), str(m.get("round")), bool(st.get("awarded"))])
        data["pages"][f"{lid}:{got}"] = rows
        save()
        print(f"{asked:4d} {lid}:{got} {len(rows)} matches")
        return p

    def league(lid, first: int, expect: str | None) -> None:
        info = data["leagues"].get(str(lid))
        if info is None:
            p = page(lid, None)
            if not p:
                return
            code = SAME.get(p["details"].get("country"), p["details"].get("country"))
            if expect and code != expect:
                print(f"  !! {lid} is {p['details'].get('name')} ({code}), not {expect}")
                data["pages"] = {k: v for k, v in data["pages"].items() if not k.startswith(f"{lid}:")}
                return
            info = data["leagues"][str(lid)] = {"name": p["details"].get("name"), "country": code,
                                               "seasons": p.get("allAvailableSeasons") or []}
            save()
        for season in info["seasons"]:
            if int(str(season)[:4]) >= first and f"{lid}:{season}" not in data["pages"]:
                page(lid, season)

    try:
        for lid in UEFA:
            league(lid, FIRST, None)
        for code, lid in COVERED.items():
            league(lid, FIRST, code)
        tried = set(data["clubs"])
        other = Path("data/raw/europe_pitchapi.json")
        joined = set(json.loads(other.read_text(encoding="utf-8"))["map"].values()) if other.exists() else set()
        joined_home = {c for c in joined if c in pitchapi_home(other)}
        while True:
            home = {str(r[i]) for k, rows in data["pages"].items() if k.split(":")[0] not in UEFA for r in rows for i in (2, 3)}
            home |= joined_home
            home |= {str(m[s]["id"]) for f in Path("data/raw").glob("fotmob_*_20??_matches.json")
                     for m in json.loads(f.read_text(encoding="utf-8")) for s in ("home", "away")}
            count: dict[str, int] = {}
            for k, rows in data["pages"].items():
                if k.split(":")[0] in UEFA and int(k.split(":")[1][:4]) >= FIRST_OTHER:
                    for r in rows:
                        for i in (2, 3):
                            count[str(r[i])] = count.get(str(r[i]), 0) + 1
            left = sorted((c for c in count if c not in home and c not in tried), key=lambda c: -count[c])
            if not left or len(tried) >= 70:
                print("clubs without a league:", len(left))
                break
            club = left[0]
            tried.add(club)
            p = props(f"https://www.fotmob.com/teams/{club}/overview/x")
            team = (p or {}).get("fallback", {}).get(f"team-{club}") or p or {}
            d = team.get("details") or {}
            data["clubs"][club] = [d.get("name"), d.get("country"), d.get("primaryLeagueId"), d.get("primaryLeagueName")]
            print("club", club, data["clubs"][club])
            save()
            if d.get("primaryLeagueId") and str(d["primaryLeagueId"]) not in data["leagues"] and d.get("country") not in PITCHAPI | set(COVERED):
                league(d["primaryLeagueId"], FIRST_OTHER, None)
        print("done", len(data["pages"]), "pages held,", asked, "asked")
    except Blocked as exc:
        print("STOPPED, refused:", exc)


if __name__ == "__main__":
    main()
