"""What each side's squad was worth before every European match (research only, manual), from the open dataset `transfermarkt-datasets`
(github.com/dcaribou/transfermarkt-datasets, CC0; its files, no request to Transfermarkt). Its last prices are from June 2026.

    PYTHONPATH=src python experiments/improvements/fetch_europe_values.py FOLDER [OUTFILE]
    PYTHONPATH=src python experiments/improvements/fetch_europe_values.py FOLDER --june OUTFILE      # the European matches at the prices of 1 July before the season

With OUTFILE alone every match of every league is written there instead, not only the European ones. FOLDER holds its player_valuations, appearances, transfers, games and game_lineups .csv.gz, and gets the ones missing. Writes data/raw/europe_values.json:
{match: [home, away]}, the log of the mean price of the 18 dearest, or null. A squad is who PitchAPI had in the club's match squads the 150 days before (its players are
matched to the dataset's by the matches both list them in), or, without that, who last played for or moved to the club in the dataset.
"""
import bisect
import csv
import datetime as dt
import gzip
import json
import math
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_level as lv  # noqa: E402
import europe_state as st  # noqa: E402

SOURCE = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/"
UEFA = {"CL", "EL", "UCOL", "CLQ", "ELQ", "ECLQ"}
DAY = dt.date.fromisoformat
TOP, ENOUGH, FRESH = 18, 11, 150


def shift(day, n):
    return (DAY(day) + dt.timedelta(days=n)).isoformat()


def main():
    folder, june = Path(sys.argv[1]), "--june" in sys.argv

    def rows(name):
        path = folder / f"{name}.csv.gz"
        if not path.exists():
            print("fetching", name)
            urllib.request.urlretrieve(SOURCE + path.name, path)
        with gzip.open(path, "rt", encoding="utf-8") as f:
            yield from csv.DictReader(f)
    matches = st.load()[0]
    price = defaultdict(list)
    for r in rows("player_valuations"):
        if r["market_value_in_eur"]:
            price[r["player_id"]].append((r["date"][:10], float(r["market_value_in_eur"])))
    for v in price.values():
        v.sort()
    games = {r["game_id"]: r for r in rows("games") if r["date"] >= "2014-07" and r["home_club_goals"] and r["away_club_goals"]}
    # its clubs to ours: matches on the day (or the next) with the same score
    same, votes = defaultdict(list), defaultdict(Counter)
    for m in matches:
        for off in (0, 1):
            same[shift(m["utc"][:10], off), m["hg"], m["ag"], bool(m["comp"])].append(m)
    for g in games.values():
        found = same.get((g["date"][:10], int(float(g["home_club_goals"])), int(float(g["away_club_goals"])), g["competition_id"] in UEFA), [])
        for m in found:
            votes[g["home_club_id"]][m["h"]] += 1 / len(found)
            votes[g["away_club_id"]][m["a"]] += 1 / len(found)
    best = {}
    for theirs, v in votes.items():
        ours, n = v.most_common(1)[0]
        if n >= 2.5 and (ours not in best or n > best[ours][1]):
            best[ours] = (theirs, n)
    club = {t: c for c, (t, n) in best.items() if len(votes[t]) == 1 or n > 1.6 * votes[t].most_common(2)[1][1]}
    print("clubs", len(club))
    # their squads: a stay ends with the next club or 300 days after the last sign of it
    events, stays = defaultdict(list), defaultdict(list)
    for r in rows("appearances"):
        events[r["player_id"]].append((r["date"][:10], r["player_club_id"]))
    for r in rows("transfers"):
        if "2013" <= r["transfer_date"][:4] <= "2026":
            events[r["player_id"]].append((r["transfer_date"][:10], r["to_club_id"]))
    for p, seen in events.items():
        now = since = last = None
        for day, c in sorted(seen):
            if c != now:
                if now in club:
                    stays[club[now]].append((since, min(day, shift(last, 300)), p))
                now, since = c, day
            last = day
        if now in club:
            stays[club[now]].append((since, shift(last, 300), p))
    # their players to PitchAPI's
    ids, _ = lv.our_ids(matches)
    elevens = {ids[p]: v for p, v in json.loads((lv.e.RAW / "europe_lineups.json").read_text(encoding="utf-8")).items() if v and p in ids}
    theirs = defaultdict(lambda: defaultdict(list))
    for r in rows("game_lineups"):
        if r["game_id"] in games and r["type"].startswith("start") and games[r["game_id"]]["date"] >= "2021":
            theirs[r["game_id"]][r["club_id"]].append(r["player_id"])
    game = {(shift(g["date"][:10], off), club[g["home_club_id"]], club[g["away_club_id"]]): g for g in games.values()
            if g["home_club_id"] in club and g["away_club_id"] in club for off in (0, -1)}
    together, times = defaultdict(Counter), Counter()
    for m in matches:
        g = game.get((m["utc"][:10], m["h"], m["a"]))
        if g and m["id"] in elevens:
            for side, c in zip(elevens[m["id"]], (g["home_club_id"], g["away_club_id"])):
                for p, _ in side:
                    times[p] += 1
                    together[p].update(theirs[g["game_id"]].get(c, ()))
    pair = {}
    for p, c in together.items():
        top = c.most_common(2)
        if top and top[0][1] >= max(2, 0.8 * times[p]) and (len(top) == 1 or top[0][1] > top[1][1]):
            if top[0][0] not in pair or times[p] > times[pair[top[0][0]]]:
                pair[top[0][0]] = p
    pair = {p: t for t, p in pair.items()}
    print("players", len(pair), "of", len(times))

    def worth(p, day):
        v = price.get(p, ())
        i = bisect.bisect_left(v, (day,)) - 1
        return v[i][1] if i >= 0 and (DAY(day) - DAY(v[i][0])).days < 900 else None

    def value(prices):
        top = sorted(prices, reverse=True)[:TOP]
        return round(math.log(sum(top) / len(top)), 4)
    squad, out = defaultdict(dict), {}
    for m in matches:
        day, both = m["utc"][:10], []
        at = min(day, f"{m['season']}-07-01") if june else day
        if m["comp"] or len(sys.argv) > 2 and not june:
            for c in (m["h"], m["a"]):
                named = [p for p, last in squad[c].items() if last >= shift(day, -FRESH)]
                w = [x for p in named if p in pair and (x := worth(pair[p], at))]
                if len(w) < max(ENOUGH, 0.6 * len(named)):
                    w = [x for a, b, p in stays.get(c, ()) if a < day <= b and (x := worth(p, at))]
                    if len(w) < (16 if m["season"] >= 2026 else ENOUGH):       # the dataset has no squads of 2026/27, only who was left
                        w = []
                both.append(value(w) if w else None)
            out[m["id"]] = both
        for c, j in ((m["h"], 0), (m["a"], 1)):
            if m["id"] in elevens:
                squad[c].update({p: day for p in [p for p, _ in elevens[m["id"]][j]] + elevens[m["id"]][j + 2] if p})
    (Path(sys.argv[-1]) if len(sys.argv) > 2 else lv.e.RAW / "europe_values.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    known = np.array([v is not None for b in out.values() for v in b])
    print("matches", len(out), f"sides with a value {known.mean():.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
