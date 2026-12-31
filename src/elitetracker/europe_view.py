"""The pages of the Champions League, the Europa League and the Conference League (``/data/europe-cl.json`` and so on).

From ``data/europe.json`` (every match, `sources/europe.py`) and, when it is there, ``data/europe_strength.json``: a
strength per club and the goals model. With ``"show": "places"`` in it the page has each club's chance of every place in the
league phase and no other odds. Without the strengths, or with a club missing from them, the page has its table, its
matches and its bracket, and no odds: nothing is guessed. Clubs are numbered by their place in ``clubs``. `match_payloads`
makes each match's own file (``/data/europe-match/<id>.json``) from the same page and what was read of the match itself.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from elitetracker import europe_excitement as fun
from elitetracker.simulation import europe as sim
from elitetracker.sources.europe import EUROPE_PATH, SHORT_NAMES, load_europe
from elitetracker.sources.europe_details import crest_key, load_details, match_key

STRENGTH_PATH = Path("data/europe_strength.json")
COMPS = tuple(sim.ROUNDS)
_OSLO = ZoneInfo("Europe/Oslo")
TOP = 5             # likely clubs named for one side of a tie
SCORERS = 5         # the competition's top scorers, and up to OURS of them from each Norwegian club
OURS = 3


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def with_places(europe: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """``europe.json`` with each of our clubs' chance of every place (``places``), while its league phase is on."""
    known = {(page["comp"], club["id"]): row["places"] for page in pages if not page["done"]
             for club, row in zip(page["clubs"], page["table"]) if club["id"] and "places" in row}
    return europe | {"clubs": [club | ({"places": p} if (p := known.get((club["comp"], club["id"]))) else {}) for club in europe["clubs"]]}


def competition_payload(comp: str, data_dir: Path) -> dict[str, Any] | None:
    data = load_europe(data_dir / EUROPE_PATH.name)
    listed = data.get("all", {}).get(comp)
    if not listed:
        return None
    matches = [{"utc": utc, "home": h, "away": a, "hg": hg, "ag": ag, "id": rest[0] if rest else None} for utc, h, a, hg, ag, *rest in listed]
    state = sim.bracket(comp, matches, (data.get("champion") or {}).get(comp))
    clubs = [r["club"] for r in state["table"]]
    at = {c: i for i, c in enumerate(clubs)}
    ours = [c for c in clubs if c in data["clubs"]]
    odds = _odds(data_dir / STRENGTH_PATH.name, clubs)
    places = None
    if odds and odds["show"] == "places":       # where the league phase can end, and nothing else
        places, odds = (None if state["done"] else sim.project(state, odds["strength"], odds["model"], edge=odds["edge"], pace=odds["pace"])), None
    runs = sim.project(state, odds["strength"], odds["model"], draw=(data.get("draw") or {}).get(comp), follow=tuple(ours), edge=odds["edge"],
                       pace=odds["pace"]) if odds else None

    def match(m: dict[str, Any], stage: str | int, neutral: bool = False) -> dict[str, Any]:
        when = datetime.fromisoformat(m["utc"].replace("Z", "+00:00")).astimezone(_OSLO)
        row = {"r": stage, "date": f"{when:%Y-%m-%d}", "time": f"{when:%H:%M}", "h": at[m["home"]], "a": at[m["away"]]}
        if m.get("id"):
            row["id"] = match_key(m["id"])
        if m["hg"] is not None:
            row["score"] = [m["hg"], m["ag"]]
            if m.get("id") and (xg := _xg(load_details(data_dir, m["id"]))):
                row["xg"] = xg
        if goals := _goals(odds, m, neutral):
            before = m.get("id") in odds["played"]
            row["goals"] = [_round(v, 3) for v in goals]
            row["p"] = [_round(v, 3) for v in sim.score_odds(*goals, odds["eve"]["model"] if before else odds["model"])]
        return row

    table = []
    for r in state["table"]:
        row = {k: r[k] for k in ("place", "played", "won", "drawn", "lost", "gf", "ga", "points")}
        if runs:
            row["reach"] = {k: _round(v) for k, v in runs["reach"][r["club"]].items()}
        if known := runs or places:
            row["places"] = [_round(v) for v in known["places"][r["club"]]]
            row["xpts"] = _round(known["points"][r["club"]], 1)
        table.append(row)

    league = [match(m, m["round"]) for m in state["league"]]
    ties = {}
    # The bracket's two halves, once the last 16 is drawn: its seeded clubs from the top to the bottom, four in each.
    drawn = {c: i // 4 for i, c in enumerate((data.get("draw") or {}).get(comp) or [])}
    half = {c: drawn[one] for tie in state["ties"]["r16"] for one in tie["clubs"] if one in drawn for c in tie["clubs"]}
    for stage in sim.STAGES:
        ties[stage] = []
        for tie in state["ties"][stage]:
            a, b = tie["clubs"]
            row = {"c": [at[a], at[b]], "goals": tie["goals"] if any(m["hg"] is not None for m in tie["legs"]) else None,
                   "legs": [match(m, stage, stage == "final") for m in tie["legs"]], "path": _path(state, stage, a)}
            if (side := next((half[c] for c in (a, b) if c in half), None)) is not None and stage != "final":
                row["half"] = side
            if tie["winner"] is not None:
                row["won"] = at[tie["winner"]]
            elif runs:                                         # the chance of the first club, out of the two still in it
                after = {"playoff": "r16", "r16": "qf", "qf": "sf", "sf": "final", "final": "win"}[stage]
                row["p"] = _round(runs["reach"][a][after])
            ties[stage].append(row)

    if odds:
        _entertainment(comp, state, odds, league, ties, data_dir)
    out = {"comp": comp, "season": data["season"], "rounds": sim.ROUNDS[comp], "done": state["done"],
           "clubs": [{"name": data["names"][c][0], "id": data["clubs"].get(c),
                      **({"short": short} if (short := SHORT_NAMES.get(data["names"][c][0])) else {}),
                      **({} if c in data["clubs"] else {"crest": f"europe/{crest_key(c)}"})} for c in clubs],
           "table": table, "matches": league, "ties": ties, **_scorers(matches, at, ours, data_dir)}
    if places:
        out["runs"] = places["runs"]
    if runs:
        # Once the halves are drawn the page parts the clubs between them, so all are listed (eight at most).
        likely = lambda side: [[at[c], _round(p, 3)] for c, p in sorted(side.items(), key=lambda q: -q[1])[:None if half else TOP] if p >= 0.005]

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


def _scorers(matches: list[dict[str, Any]], at: dict[str, int], ours: list[str], data_dir: Path) -> dict[str, Any]:
    """The players with most goals, ``[name, club, goals, assists]``: level on goals, assists first and then the fewest
    minutes, as UEFA has it. An own goal is nobody's."""
    total: dict[tuple[str, int], list] = {}
    for m in matches:
        if m["hg"] is None or not m.get("id") or not (sides := (load_details(data_dir, m["id"]) or {}).get("lineups")):
            continue
        for side in ("home", "away"):
            for player, name, *rest in sides[side]["starters"] + sides[side]["subs"]:
                row = total.setdefault((player, at[m[side]]), [name, at[m[side]], 0, 0, 0])
                minutes, goals, assists = rest[3:6]
                row[2], row[3], row[4] = row[2] + (goals or 0), row[3] + (assists or 0), row[4] + (minutes or 0)
    ranked = [row[:4] for row in sorted(total.values(), key=lambda r: (-r[2], -r[3], r[4], r[0])) if row[2]]
    own = [row for c in ours for row in [r for r in ranked if r[1] == at[c]][:OURS]]
    return {"scorers": ranked[:SCORERS], "ourScorers": sorted(own, key=ranked.index)} if ranked else {}


def _goals(odds: dict[str, Any] | None, m: dict[str, Any], neutral: bool) -> tuple[float, float] | None:
    """The two sides' expected goals before kick-off. A match played by the day the strengths are from has them only if they were
    worked out before it (`played`): the strengths themselves have seen its result."""
    if not odds:
        return None
    if held := odds["played"].get(m.get("id")):
        return held[0], held[1]
    if m["hg"] is not None and m["utc"][:10] <= odds["asof"]:
        return None
    gap = odds["strength"][m["home"]] - odds["strength"][m["away"]] + (0 if neutral else odds["edge"].get(m["home"], 0))
    home, away = sim.rates(gap, 0 if neutral else 1, odds["model"], odds["pace"][m["home"]] + odds["pace"][m["away"]])
    return float(home), float(away)


def _entertainment(comp: str, state: dict[str, Any], odds: dict[str, Any], league: list[dict[str, Any]],
                   ties: dict[str, list[dict[str, Any]]], data_dir: Path) -> None:
    """`fun` on every match with odds: its raw entertainment score before kick-off, and after once played (`europe_excitement`).
    A played league match is judged on its round's eve, with the strengths the clubs had then."""
    names = [r["club"] for r in state["table"]]
    floor = odds["floor"]

    def rate(row: dict[str, Any], m: dict[str, Any], races: list, pair: tuple[float, float], field: list[float], left: float, weight: float) -> None:
        score = row.get("score")
        outcome = None if score is None else 0 if score[0] > score[1] else 1 if score[0] == score[1] else 2
        swing, did = fun.moves(races, row["p"], outcome)
        strength = fun.quality(comp, pair, field, floor)
        row["fun"] = [fun.before(row["p"], row["goals"], strength, swing, left, weight)]
        if score is not None:
            row["fun"].append(fun.after(score, row["p"], row["goals"], load_details(data_dir, m["id"]) if m.get("id") else None,
                                        strength, swing, did, left, weight))

    weight = fun.STAKES_WEIGHT[comp]
    ahead = None                                                               # one run of the rounds not yet started
    for n in range(1, sim.ROUNDS[comp] + 1):
        mine = [i for i, m in enumerate(state["league"]) if m["round"] == n]
        held = [odds["eve"]["s"].get(state["league"][i].get("id")) for i in mine]
        if mine and all(held):
            strength = {c: v for i, pair in zip(mine, held) for c, v in zip((state["league"][i]["home"], state["league"][i]["away"]), pair)}
            model, edge = odds["eve"]["model"], {c: odds["eve"]["turf"] if odds["edge"].get(c) else 0.0 for c in names}
        elif all(state["league"][i]["utc"][:10] > odds["asof"] for i in mine):
            strength, model, edge = odds["strength"], odds["model"], odds["edge"]
        else:
            continue
        played = any(state["league"][i]["hg"] is not None for i in mine)
        if len(strength) < len(names):
            continue
        if played or ahead is None:
            eve = {**state, "done": False, "league": [{**m, "hg": None, "ag": None} if m["round"] >= n else m for m in state["league"]]}
            stakes = sim.league_stakes(eve, strength, model, edge=edge, pace=odds["pace"])
            ahead = None if played else stakes
        else:
            stakes = ahead
        for i in mine:
            m = state["league"][i]
            if "p" in league[i]:
                rate(league[i], m, fun.league_races(stakes[i]), (strength[m["home"]], strength[m["away"]]), list(strength.values()),
                     (sim.ROUNDS[comp] - n + 1) * fun.SEASON / sim.ROUNDS[comp], weight)
    for stage, rows in ties.items():
        for tie, listed in zip(rows, state["ties"][stage]):
            legs = [(row, m) for row, m in zip(tie["legs"], listed["legs"]) if "p" in row]
            for k, (row, m) in enumerate(legs):
                first = stage != "final" and m is listed["legs"][0]
                back = next((r["goals"] for r, o in legs if o is not m), row["goals"][::-1])
                lead = 0
                if not first and stage != "final":
                    if listed["legs"][0]["hg"] is None:
                        continue                                                # not known before the first leg is played
                    lead = listed["legs"][0]["ag"] - listed["legs"][0]["hg"]
                races = fun.tie_races(row["goals"], lead, back[::-1] if first else None)
                pair = odds["eve"]["s"].get(m.get("id")) or (odds["strength"][m["home"]], odds["strength"][m["away"]])
                rate(row, m, races, pair, list(odds["strength"].values()), 2 if first else 1, weight * fun.STAGE_WEIGHT[stage])


def _xg(details: dict[str, Any] | None) -> list[float] | None:
    """Each side's expected goals, from its shots."""
    shots = ((details or {}).get("extras") or {}).get("shots")
    return [_round(sum(s[4] or 0 for s in shots if s[1] == side and not s[7]), 1) for side in (0, 1)] if shots else None


def match_payloads(page: dict[str, Any], data_dir: Path) -> dict[str, dict[str, Any]]:
    """Each match of one competition's page with a page of its own: id -> the two clubs with their places and their form
    before it, the odds or the result, the other leg, and the match itself (`sources/europe_details.py`)."""
    listed = load_europe(data_dir / EUROPE_PATH.name)["all"][page["comp"]]
    pitch = {match_key(row[5]): row[5] for row in listed if len(row) > 5}
    every = page["matches"] + [leg for ties in page["ties"].values() for tie in ties for leg in tie["legs"]]
    name = lambda i: {k: page["clubs"][i].get(k) for k in ("name", "id", "crest")}
    when = lambda m: (m["date"], m["time"])
    out = {}
    for n, m in enumerate(every):
        if "id" not in m:
            continue

        def club(i: int) -> dict[str, Any]:
            past = sorted((o for o in every if "score" in o and i in (o["h"], o["a"]) and when(o) < when(m)), key=when)[-5:]
            form = [{"id": o.get("id"), "date": o["date"], "home": o["h"] == i, "score": o["score"], "other": name(o["a"] if o["h"] == i else o["h"])}
                    for o in reversed(past)]
            return {**name(i), **{k: page["table"][i][k] for k in ("place", "played", "won", "drawn", "lost", "gf", "ga", "points")}, "form": form}
        row = {k: m[k] for k in ("id", "r", "date", "time", "score", "p", "goals", "xg", "fun") if k in m}
        row |= {"comp": page["comp"], "season": page["season"], "rounds": page["rounds"], "home": club(m["h"]), "away": club(m["a"])}
        other = next((o for o in every if o is not m and o["r"] == m["r"] and isinstance(m["r"], str) and {o["h"], o["a"]} == {m["h"], m["a"]}), None)
        if other:
            row["leg"] = {"n": 2 if when(other) < when(m) else 1, **{k: other[k] for k in ("id", "date", "time", "score") if k in other},
                          "home": other["h"] == m["h"]}
        swing = {side: page["swing"][str(m[k])] for side, k in (("home", "h"), ("away", "a")) if page.get("swing", {}).get(str(m[k]), {}).get("match") == n}
        if swing:
            row["swing"] = swing
        row |= {k: v for k, v in (load_details(data_dir, pitch[m["id"]]) or {}).items() if v} if "score" in m else {}
        out[m["id"]] = row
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
    return {"model": held["model"], "show": held.get("show"), "asof": held.get("asof", "9999"), "played": held.get("played", {}),
            "eve": {"model": held["model"], "s": {}} | held.get("eve", {}), "floor": float(np.percentile([v["s"] for v in held["clubs"].values()], 5)), "strength": {c: held["clubs"][c]["s"] for c in clubs},
            "edge": {c: held["clubs"][c].get("turf", 0.0) for c in clubs}, "pace": {c: held["clubs"][c].get("pace", 0.0) for c in clubs}}
