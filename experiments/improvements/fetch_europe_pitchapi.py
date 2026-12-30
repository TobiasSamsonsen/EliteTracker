"""PitchAPI's part of the European data for `europe_odds.py` (research only; needs PITCH_API_KEY and, for past seasons, Pro).

    python experiments/improvements/fetch_europe_pitchapi.py          # match lists, one request a season
Writes data/raw/europe_pitchapi.json: {"pages": {"<league>:<season>": rows}, "map": {PitchAPI club: fotmob club}}.
The clubs are joined through the UEFA matches both sources hold (`fetch_europe.py` first): same date, score and
opponents in the same competition, so no name is compared; a club never seen in Europe keeps PitchAPI's id.
"""
import json
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/europe_pitchapi.json")
FIRST = 2021
UEFA = {"Champions League": "42", "Europa League": "73", "Conference League": "10216"}
OWN = {"RUS", "SCO", "SWE", "SUI", "TUR"}     # their top division is read from here, the others' from fotmob
TOP = {"ENG": "Premier League", "ESP": "LaLiga", "GER": "Bundesliga", "ITA": "Serie A", "FRA": "Ligue 1", "RUS": "Premier League",
       "SCO": "Premiership", "SWE": "Allsvenskan", "SUI": "Super League", "TUR": "Super Lig"}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    key = pitchapi.api_key()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"pages": {}, "leagues": {}}
    raw = pitchapi._get("/v1/leagues", key=key)
    leagues = raw if isinstance(raw, list) else raw.get("leagues") or raw.get("data")
    wanted = [l for l in leagues if l["name"] in UEFA or (l["country_code"] in OWN and TOP[l["country_code"]] == l["name"])]
    for l in wanted:
        data["leagues"][l["id"]] = {"name": l["name"], "country": None if l["name"] in UEFA else l["country_code"]}
        for season in l["seasons"]:
            if int(season[:4]) < FIRST or f"{l['id']}:{season}" in data["pages"]:
                continue
            got = pitchapi._get(f"/v1/leagues/{l['id']}/matches?season={season}&status=all", key=key)["matches"]
            data["pages"][f"{l['id']}:{season}"] = [
                [m["id"], m["time_utc"], m["home_team"]["id"], m["away_team"]["id"], m["home_team"]["name"], m["away_team"]["name"],
                 m["score_home"], m["score_away"], m["status"]] for m in got]
            print(l["country_code"], l["name"], season, len(got), dict(Counter(m["status"] for m in got)))
            time.sleep(0.3)

    foto = json.loads(Path("data/raw/europe_matches.json").read_text(encoding="utf-8"))["pages"]
    votes, joined = defaultdict(Counter), {}
    for lid, info in data["leagues"].items():
        if info["country"]:
            continue
        ours = defaultdict(list)
        for k, rows in foto.items():
            if k.startswith(UEFA[info["name"]] + ":"):
                for r in rows:
                    if r[6] and r[1]:
                        ours[(r[1][:16], *(int(x) for x in r[6].split(" - ")))].append(r)
        for k, rows in data["pages"].items():
            if k.startswith(lid + ":"):
                for m in rows:
                    hit = ours.get(((m[1] or "")[:16], m[6], m[7]), [])
                    if len(hit) == 1:             # one match with that kick-off and score: no doubt which
                        votes[m[2]][str(hit[0][2])] += 1
                        votes[m[3]][str(hit[0][3])] += 1
    names = {c: n for rows in data["pages"].values() for r in rows for c, n in ((r[2], r[4]), (r[3], r[5]))}
    fnames = {str(c): n for rows in foto.values() for r in rows for c, n in ((r[2], r[4]), (r[3], r[5]))}
    data["map"] = {}
    for club, v in votes.items():
        best, n = v.most_common(1)[0]
        if n / sum(v.values()) < 0.8:
            print("  unsure:", names[club], [(fnames[c], k) for c, k in v.most_common(3)])
        else:
            data["map"][club] = best
    # A club of these leagues seen only in qualifying, which PitchAPI does not hold: by its folded name, once each way.
    fold = lambda n: "".join(ch for ch in unicodedata.normalize("NFKD", n.lower()) if ch.isalnum() and ch.isascii())
    euro_names = defaultdict(set)
    for k, rows in foto.items():
        if k.split(":")[0] in ("10611", "10613", "10615", "42", "73", "10216"):
            for r in rows:
                euro_names[fold(r[4])].add(str(r[2]))
                euro_names[fold(r[5])].add(str(r[3]))
    for club, name in names.items():
        ids = euro_names.get(fold(name), set()) - set(data["map"].values())
        if club not in data["map"] and len(ids) == 1:
            data["map"][club] = ids.pop()
            print("  by name:", name)
    assert len(set(data["map"].values())) == len(data["map"]), "two clubs on one id"
    back = {v: k for k, v in data["map"].items()}
    for k, rows in data["pages"].items():
        lid = k.split(":")[0]
        if data["leagues"][lid]["country"] is None:
            fid = UEFA[data["leagues"][lid]["name"]]
            for r in rows:
                h, a = data["map"].get(r[2]), data["map"].get(r[3])
                for q in foto.get(f"{fid}:{k.split(':')[1]}", []):
                    if str(q[2]) == h and str(q[3]) == a and (q[1] or "")[:10] == (r[1] or "")[:10]:
                        joined[r[0]] = str(q[0])
    data["matches"] = joined
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    europe = {c for k, rows in data["pages"].items() if data["leagues"][k.split(":")[0]]["country"] is None for r in rows for c in r[2:4]}
    print(f"clubs joined {len(data['map'])} of {len(europe)} in UEFA's competitions; not: {[names[c] for c in europe - set(data['map'])]}")
    print("names that differ:", [(names[c], fnames[f]) for c, f in data["map"].items() if names[c].lower()[:4] != fnames[f].lower()[:4]])
    print("European matches joined:", len(joined))


if __name__ == "__main__":
    main()
