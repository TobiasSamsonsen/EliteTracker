"""The pages of the Champions League, the Europa League and the Conference League (``/data/europe-cl.json`` and so on).

From ``data/europe.json`` (every match, `sources/europe.py`) and, when it is there, ``data/europe_strength.json``: a
strength per club and the goals model. Without the strengths, or with a club missing from them, the page has its table, its
matches and its bracket, and no odds: nothing is guessed. Clubs are numbered by their place in ``clubs``.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from elitetracker.simulation import europe as sim
from elitetracker.sources.europe import EUROPE_PATH, load_europe

STRENGTH_PATH = Path("data/europe_strength.json")
COMPS = tuple(sim.ROUNDS)
_OSLO = ZoneInfo("Europe/Oslo")
TOP = 5             # likely clubs named for one side of a tie


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def competition_payload(comp: str, data_dir: Path) -> dict[str, Any] | None:
    data = load_europe(data_dir / EUROPE_PATH.name)
    listed = data.get("all", {}).get(comp)
    if not listed:
        return None
    matches = [{"utc": utc, "home": h, "away": a, "hg": hg, "ag": ag} for utc, h, a, hg, ag in listed]
    state = sim.bracket(comp, matches, (data.get("champion") or {}).get(comp))
    clubs = [r["club"] for r in state["table"]]
    at = {c: i for i, c in enumerate(clubs)}
    ours = [c for c in clubs if c in data["clubs"]]
    odds = _odds(data_dir / STRENGTH_PATH.name, clubs)
    runs = sim.project(state, odds["strength"], odds["model"], draw=(data.get("draw") or {}).get(comp), follow=tuple(ours), edge=odds["edge"]) if odds else None

    def match(m: dict[str, Any], stage: str | int, neutral: bool = False) -> dict[str, Any]:
        when = datetime.fromisoformat(m["utc"].replace("Z", "+00:00")).astimezone(_OSLO)
        row = {"r": stage, "date": f"{when:%Y-%m-%d}", "time": f"{when:%H:%M}", "h": at[m["home"]], "a": at[m["away"]]}
        if m["hg"] is not None:
            row["score"] = [m["hg"], m["ag"]]
        elif odds:
            gap = odds["strength"][m["home"]] - odds["strength"][m["away"]]
            gap += 0 if neutral else odds["edge"].get(m["home"], 0)
            row["p"] = [_round(v, 3) for v in sim.match_odds(gap, 0 if neutral else 1, odds["model"])]
        return row

    table = []
    for r in state["table"]:
        row = {k: r[k] for k in ("place", "played", "won", "drawn", "lost", "gf", "ga", "points")}
        if runs:
            row["reach"] = {k: _round(v) for k, v in runs["reach"][r["club"]].items()}
            row["places"] = [_round(v, 3) for v in runs["places"][r["club"]]]
            row["xpts"] = _round(runs["points"][r["club"]], 1)
        table.append(row)

    ties = {}
    for stage in sim.STAGES:
        ties[stage] = []
        for tie in state["ties"][stage]:
            a, b = tie["clubs"]
            row = {"c": [at[a], at[b]], "goals": tie["goals"] if any(m["hg"] is not None for m in tie["legs"]) else None,
                   "legs": [match(m, stage, stage == "final") for m in tie["legs"]], "path": _path(state, stage, a)}
            if tie["winner"] is not None:
                row["won"] = at[tie["winner"]]
            elif runs:                                         # the chance of the first club, out of the two still in it
                after = {"playoff": "r16", "r16": "qf", "qf": "sf", "sf": "final", "final": "win"}[stage]
                row["p"] = _round(runs["reach"][a][after])
            ties[stage].append(row)

    out = {"comp": comp, "season": data["season"], "rounds": sim.ROUNDS[comp], "done": state["done"],
           "clubs": [{"name": data["names"][c][0], "nat": data["names"][c][1], "id": data["clubs"].get(c)} for c in clubs],
           "table": table, "matches": [match(m, m["round"]) for m in state["league"]], "ties": ties}
    if runs:
        likely = lambda side: [[at[c], _round(p, 3)] for c, p in sorted(side.items(), key=lambda q: -q[1])[:TOP] if p >= 0.005]

        def both(pair: list) -> list:                          # the two ties of one part of the bracket are alike until the draw
            sides = []
            for k in (0, 1):
                total: dict[str, float] = {}
                for spot in pair:
                    for c, p in spot[k].items():
                        total[c] = total.get(c, 0) + p
                sides.append(likely(total))
            return sides
        spots = runs["spots"]
        out["spots"] = {st: [both(spots[st][i:i + 2]) for i in range(0, len(spots[st]), 2)] for st in ("playoff", "r16", "qf", "sf")}
        total = {}
        for side in spots["final"][0]:
            for c, p in side.items():
                total[c] = total.get(c, 0) + p
        out["spots"]["final"] = [[likely(total)]]
        out["met"] = {st: {str(at[c]): [[at[o], _round(p, 3), _round(won, 3)] for o, p, won in rows[:TOP]] for c, rows in by.items() if rows}
                      for st, by in runs["met"].items()}
        out["swing"] = {str(at[c]): {k: v if k == "match" or v is None else [_round(p, 3) for p in v] for k, v in row.items()} for c, row in runs["swing"].items()}
        out["enough"] = {str(cut): [[p, _round(v, 3)] for p, v in curve] for cut, curve in runs["enough"].items()}
        out["runs"] = runs["runs"]
    return out


def _path(state: dict[str, Any], stage: str, club: str) -> int:
    """Which part of the bracket a tie belongs to: one of four paths, two halves, or the one."""
    place = next(r["place"] for r in state["table"] if r["club"] == club)
    path = next(i for i, groups in enumerate(sim.PATHS) if any(place in g for g in groups))
    return {"playoff": path, "r16": path, "qf": path // 2}.get(stage, 0)


def _odds(path: Path, clubs: list[str]) -> dict[str, Any] | None:
    if not path.exists():
        return None
    held = json.loads(path.read_text(encoding="utf-8"))
    if any(c not in held["clubs"] for c in clubs):
        print(f"Europe: no odds, no strength for {[c for c in clubs if c not in held['clubs']]}")
        return None
    return {"model": held["model"], "strength": {c: held["clubs"][c]["s"] for c in clubs},
            "edge": {c: held["clubs"][c].get("turf", 0.0) for c in clubs}}
