"""Who was in the squads at the World Cups of 2022 and 2026, from PitchAPI (research only, manual; `ml/seven.md`, "National teams"): one request a match, about 170, one at a time.

    PYTHONPATH=src python experiments/improvements/fetch_world_cups.py ENV_FILE        # -> data/raw/world_cup_squads.json: {match: [day, [starters], [bench]]}, PitchAPI's player ids
"""
import json
import sys
import time
from pathlib import Path

from elitetracker.sources import pitchapi

OUT = Path("data/raw/world_cup_squads.json")


def main():
    key = pitchapi.api_key(Path(sys.argv[1])); held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}; games = []
    for season in ("2022", "2026"):
        got = pitchapi._get(f"/v1/leagues/l_1XLtP0/matches?season={season}", key=key); got = got if isinstance(got, list) else got.get("matches", []); games += got; print(season, len(got), "matches", str(got[0])[:200] if got else ""); time.sleep(.5)
    for g in games:
        if g["id"] in held:
            continue
        time.sleep(.35)
        try:
            v = pitchapi._get_optional(f"/v1/matches/{g['id']}/lineups", key=key) or {}
        except pitchapi.FetchError as exc:
            print("stopped:", exc); break
        s = [[p.get("player_id") for side in ("home", "away") for p in (v.get(side) or {}).get(k) or []] for k in ("starters", "subs")]
        if len(s[0]) == 22:
            held[g["id"]] = [next(str(g[k])[:10] for k in ("utc_time", "kickoff", "start_time", "date", "utc", "kickoff_utc", "match_date", "time") if g.get(k)), *s]
    OUT.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8"); print("held", len(held), "of", len(games))


if __name__ == "__main__":
    main()
