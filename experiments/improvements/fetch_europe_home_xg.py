"""xG of the domestic matches of the leagues that send clubs to Europe, 2021 on, from PitchAPI's shots (research only, manual).

    PYTHONPATH=src python experiments/improvements/fetch_europe_home_xg.py lists    # about 200 requests
    PYTHONPATH=src python experiments/improvements/fetch_europe_home_xg.py shots    # one a match, resumable; Pro plan (the archive)

Writes data/raw/europe_home_xg.json: {"leagues": {PitchAPI league: country}, "lists": {"league:season": [[id, utc, home id, away id, home,
away, home goals, away goals]]}, "xg": {id: [home xG, away xG] or null}}. A league is told by the matches it shares with ours: the
same kick-off and score. About 8 requests a second, a fifth of what the plan allows; the first 401, 402, 403 or 429 ends the run.
"""
import json
import os
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/europe_home_xg.json")
SKIP = {"l_0uqFK8", "l_0bfbkO", "l_38d9HA", "l_2WZ2tt", "l_1XLtP0", "l_1SGwQT"}        # Eliteserien has its own; UEFA's; the World Cup; women's
stop = threading.Event()


def save(data):
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temp, OUT)


def ours():
    sys.path.insert(0, "experiments/improvements")
    import europe_odds2 as q
    matches, *_ = q.load()
    return [m for m in matches if m["comp"] is None], [m for m in matches if m["comp"]]


def lists(key, data):
    home, _ = ours()
    seen = defaultdict(set)
    for m in home:
        seen[(m["utc"][:16], m["hg"], m["ag"])].add(m["country"])
    found = pitchapi._get("/v1/leagues", key=key)
    for league in found.get("leagues", found) if isinstance(found, dict) else found:
        lid = league["id"]
        if lid in SKIP or data["leagues"].get(lid) == "-":
            continue
        for year in range(2026, 2020, -1):
            for season in (f"{year}/{year + 1}", str(year)):
                k = f"{lid}:{season}"
                if k in data["lists"]:
                    break
                try:
                    got = pitchapi._get(f"/v1/leagues/{lid}/matches?season={season}&status=all", key=key)["matches"]
                except pitchapi.FetchError as exc:
                    if getattr(exc, "status", None) in (401, 402, 403, 429):
                        raise SystemExit(f"stopped: {exc}")
                    continue
                finally:
                    time.sleep(0.15)
                rows = [[m["id"], m["time_utc"], m["home_team"]["id"], m["away_team"]["id"], m["home_team"]["name"], m["away_team"]["name"],
                         m["score_home"], m["score_away"]] for m in got if m.get("status") == "finished" and m.get("time_utc")]
                if not rows:
                    continue
                if lid not in data["leagues"]:
                    votes = Counter(c for r in rows for c in seen.get((r[1][:16], r[6], r[7]), ()))
                    best = votes.most_common(1)[0] if votes else ("-", 0)
                    data["leagues"][lid] = best[0] if best[1] > 0.6 * len(rows) else "-"
                    print(lid, league.get("name"), data["leagues"][lid], votes.most_common(2), len(rows), flush=True)
                if data["leagues"][lid] != "-":
                    data["lists"][k] = rows
                break
            if data["leagues"].get(lid) == "-":
                break
        save(data)


def shots(key, data):
    _, euro = ours()
    names = {n for m in euro for n in (m["hn"], m["an"])}
    todo = [(not ({r[4], r[5]} & names), -int(r[1][:4]), r) for rows in data["lists"].values() for r in rows if r[0] not in data["xg"]]
    todo = [r for *_, r in sorted(todo, key=lambda t: t[:2])]                             # the clubs seen in Europe first, the newest first
    print(len(todo), "matches to ask for,", len(data["xg"]), "held", flush=True)

    def one(r):
        if stop.is_set():
            return r[0], "stopped"
        time.sleep(0.45)
        try:
            got = pitchapi._get_optional(f"/v1/matches/{r[0]}/shots", key=key) or {}
            rows = pitchapi._flatten_shots(got)
        except pitchapi.FetchError as exc:
            if getattr(exc, "status", None) in (401, 402, 403, 429):
                stop.set()
                print("stopped:", exc, flush=True)
            return r[0], "failed"
        xg = [0.0, 0.0]
        for shot in rows:
            xg[0 if shot.get("team_id") == r[2] else 1] += shot.get("expected_goals") or 0.0
        return r[0], [round(v, 3) for v in xg] if rows and sum(xg) > 0 else None

    failed = 0
    with ThreadPoolExecutor(5) as pool:
        for i, (mid, xg) in enumerate(pool.map(one, todo), 1):
            if isinstance(xg, str):
                failed += 1
            else:
                data["xg"][mid] = xg
            if i % 1000 == 0:
                save(data)
                print(i, "of", len(todo), "failed", failed, "without", sum(v is None for v in data["xg"].values()), flush=True)
    save(data)
    print("done:", len(data["xg"]), "held,", sum(v is None for v in data["xg"].values()), "without shots,", failed, "failed", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"leagues": {}, "lists": {}, "xg": {}}
    {"lists": lists, "shots": shots}[sys.argv[1]](pitchapi.api_key(), held)
