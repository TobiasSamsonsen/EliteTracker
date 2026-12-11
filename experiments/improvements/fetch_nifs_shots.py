"""Shots and shots on target from NIFS (api.nifs.no), Eliteserien and
OBOS-ligaen 2015-2026. One-time backfill, December 2026: a shot-count stand-in
for xG in the excitement scoring of matches without shot data, and an overlap
with FotMob's stats (Eliteserien 2021-) to measure how well NIFS agrees.

Same fetch rules and match pairing as `fetch_nifs_goals.py` (one request at a
time, a jittered 0.35-0.7 s wait (half the goals script's), a stop at the first 403 or 429, resumable).

    .venv/Scripts/python experiments/improvements/fetch_nifs_shots.py [--limit N]

Output data/raw/nifs_shots.json: {"matches": {match_id: [[h_shots, h_on_target],
[a_shots, a_on_target]]}, "empty": [...], "suspect": [...], "unmatched": [...]}.
"empty" has no NIFS numbers; "suspect" is stored but has on target above total.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fetch_nifs_goals  # noqa: E402
from fetch_nifs_goals import Stop, enet, get, norm  # noqa: E402

fetch_nifs_goals.random.uniform = lambda a, b, _u=fetch_nifs_goals.random.uniform: _u(a / 2, b / 2)

from elitetracker.pipeline import load_slices  # noqa: E402

OUT = Path("data/raw/nifs_shots.json")
TOURNAMENTS = {"eliteserien": 5, "obosligaen": 6}
SEASONS = range(2015, 2027)


def side(team: dict) -> list[int] | None:
    s = team.get("matchStatistics") or {}
    tot, on = s.get("totalShots"), s.get("shotsOnGoal")
    if tot is None or on is None:
        return None
    return [int(tot), int(on)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {
        "matches": {}, "empty": [], "suspect": [], "unmatched": []}
    done = set(data["matches"]) | set(data["empty"])
    ours = {(s.league, s.season): [m for m in s.matches if m.played] for s in load_slices()
            if s.league in TOURNAMENTS and s.season in SEASONS}

    def save():
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(OUT)

    fetched = 0
    try:
        for league, tid in TOURNAMENTS.items():
            stages = {s.get("yearStart"): s["id"] for s in get(f"tournaments/{tid}/stages/")
                      if "kval" not in (s.get("fullName") or "").lower()}
            for season in SEASONS:
                todo = [m for m in ours.get((league, season), []) if m.match_id not in done]
                if not todo or season not in stages:
                    continue
                listing = get(f"stages/{stages[season]}/matches/")
                by_ids, by_names = {}, {}
                for nm in listing:
                    day = (nm.get("timestamp") or "")[:10]
                    for h in enet(nm["homeTeam"]) or {""}:
                        for a in enet(nm["awayTeam"]) or {""}:
                            by_ids[(day, h, a)] = nm
                    by_names[(day, norm(nm["homeTeam"]["name"]), norm(nm["awayTeam"]["name"]))] = nm
                print(f"{league} {season}: {len(todo)} to fetch", flush=True)
                for m in todo:
                    nm = by_ids.get((m.date, str(m.home_id), str(m.away_id))) or by_names.get((m.date, norm(m.home), norm(m.away)))
                    if nm is None:
                        if m.match_id not in data["unmatched"]:
                            data["unmatched"].append(m.match_id)
                        continue
                    d = get(f"matches/{nm['id']}/")
                    h, a = side(d["homeTeam"]), side(d["awayTeam"])
                    if h is None or a is None:
                        data["empty"].append(m.match_id)
                    else:
                        data["matches"][m.match_id] = [h, a]
                        if h[1] > h[0] or a[1] > a[0]:
                            data["suspect"].append(m.match_id)
                    fetched += 1
                    if fetched % 25 == 0:
                        save()
                        print(f"  {fetched} fetched, {len(data['matches'])} stored", flush=True)
                    if args.limit and fetched >= args.limit:
                        raise Stop(f"--limit {args.limit}")
    except Stop as exc:
        print(f"stopped: {exc}", flush=True)
    save()
    print(f"done: {len(data['matches'])} stored, {len(data['empty'])} empty, "
          f"{len(data['suspect'])} suspect, {len(data['unmatched'])} unmatched", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
