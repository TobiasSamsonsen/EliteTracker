"""The Norwegian clubs' matches in UEFA's club competitions (``data/europe.json``), display only.

PitchAPI's match list of each competition is one request; it holds the league phase and the knockout rounds,
not the qualifying, which was read once from fotmob for 2026/27 and is kept. The model reads none of this.

``{"season": 2026, "checked": ..., "clubs": {PitchAPI id: our club id}, "matches": [{comp, utc, home, away,
home_id, away_id, home_goals, away_goals}]}``; an opponent's id is null, ``season`` the year it starts in. Beside them ``all``: every
match of each competition from the same lists, ``[utc, home, away, home goals, away goals, match id]`` with PitchAPI's ids, and
``names``: id -> [name, country code or null]. ``europe_view.py`` makes the competitions' own pages of those.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from elitetracker.normalize.matches import Match
from elitetracker.sources import pitchapi
from elitetracker.sources.europe_details import crest_key, match_key, update_crests
from elitetracker.sources.fotmob import FetchError

EUROPE_PATH = Path("data/europe.json")
COMPETITIONS = {"cl": "l_0bfbkO", "el": "l_38d9HA", "ecl": "l_2WZ2tt"}
RESULT_AFTER = timedelta(minutes=110)      # a result is not asked for before this long after kick-off
RESULT_UNTIL = timedelta(days=2)           # later the twice-daily check finds it
PROBES = (115, 135, 165)                   # minutes after kick-off a run is booked for; the last allows for extra time
_OSLO = ZoneInfo("Europe/Oslo")


def european_season(now: datetime) -> int:
    return now.year if now.month >= 7 else now.year - 1


def load_europe(path: Path = EUROPE_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"season": None, "checked": None, "clubs": {}, "matches": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _kickoff(match: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(match["utc"].replace("Z", "+00:00"))


def open_kickoffs(data: dict[str, Any]) -> list[datetime]:
    """The kick-offs of the matches without a result, the other clubs' among them."""
    ours = {_kickoff(m) for m in data["matches"] if m["home_goals"] is None and m.get("utc")}
    return sorted(ours | {_kickoff({"utc": m[0]}) for rows in data.get("all", {}).values() for m in rows if m[3] is None})


def result_due(data: dict[str, Any], now: datetime) -> bool:
    return any(RESULT_AFTER <= now - at <= RESULT_UNTIL for at in open_kickoffs(data))


def club_ids(pitch_matches: Iterable[dict[str, Any]], matches: Iterable[Match]) -> dict[str, str]:
    """PitchAPI's id of each Eliteserien club -> ours, by the names the results are joined on."""
    ours = {pitchapi._stem(name): str(cid) for m in matches for name, cid in ((m.home, m.home_id), (m.away, m.away_id)) if cid}
    found = {}
    for pm in pitch_matches:
        for side in ("home_team", "away_team"):
            club = ours.get(pitchapi._stem(pm[side]["name"]))
            if club:
                found[pm[side]["id"]] = club
    return found


def parse_matches(raw: list[dict[str, Any]], comp: str, clubs: dict[str, str]) -> list[dict[str, Any]]:
    """The Norwegian clubs' matches of one competition's list."""
    out = []
    for pm in raw:
        home, away = pm["home_team"], pm["away_team"]
        status = str(pm.get("status") or "").lower()
        if not pm.get("time_utc") or status in pitchapi.OFF_STATUSES or not {home["id"], away["id"]} & set(clubs):
            continue
        done = status in ("finished", "awarded")
        out.append({"comp": comp, "utc": pm["time_utc"], "home": home["name"], "away": away["name"],
                    "home_id": clubs.get(home["id"]), "away_id": clubs.get(away["id"]),
                    "home_goals": pm.get("score_home") if done else None, "away_goals": pm.get("score_away") if done else None})
    return out


def every_match(raw: list[dict[str, Any]]) -> tuple[list[list[Any]], dict[str, str]]:
    """One competition's list as rows, a score only once it is final, and its clubs' names."""
    rows, names = [], {}
    for pm in raw:
        status = str(pm.get("status") or "").lower()
        if not pm.get("time_utc") or status in pitchapi.OFF_STATUSES:
            continue
        for side in (pm["home_team"], pm["away_team"]):
            names[side["id"]] = side["name"]
        done = status in ("finished", "awarded")
        rows.append([pm["time_utc"], pm["home_team"]["id"], pm["away_team"]["id"],
                     pm.get("score_home") if done else None, pm.get("score_away") if done else None, pm["id"]])
    return sorted(rows, key=lambda r: (*r[:3], r[5])), names


def update_europe(path: Path = EUROPE_PATH, *, key: str | None, now: datetime | None = None, fixture_check: bool = False,
                  clubs: dict[str, str] | None = None, crests: Path | None = None,
                  fetch: Callable[[str, str], list[dict[str, Any]]] | None = None) -> int:
    """Read the three match lists when a result is due or at the twice-daily check (new rounds and moved
    kick-offs), else ask nothing. A competition that fails, or lists none of our clubs, keeps what is stored.
    Returns the number of matches that are new or changed; never raises on an API error."""
    if not key and fetch is None:
        return 0
    now = now or datetime.now(timezone.utc)
    data = load_europe(path)
    known = {**data["clubs"], **(clubs or {})}
    if not known or not (fixture_check or result_due(data, now) or data["checked"] is None):
        return 0
    year = european_season(now)
    label = f"{year}/{year + 1}"
    get = fetch or (lambda league, season: pitchapi.fetch_season_matches(season, key=key or "", league_id=league))
    stored = data["matches"] if data["season"] == year else []
    every = dict(data.get("all", {})) if data["season"] == year else {}
    names = dict(data.get("names", {}))
    fresh = []
    for comp, league in COMPETITIONS.items():
        try:
            raw = get(league, label)
            rows = parse_matches(raw, comp, known)
            listed, called = every_match(raw)
            if crests is not None:
                update_crests(raw, set(known), crests)
            if listed:
                every[comp] = listed
                names.update({c: [name, (names.get(c) or [None, None])[1]] for c, name in called.items()})
        except (FetchError, KeyError, TypeError) as exc:
            print(f"Europe: {comp} skipped: {exc}")
            rows = []
        fresh += rows or [m for m in stored if m["comp"] == comp]
    if not fresh and data["season"] != year:
        return 0                                    # the new season's lists are not out: last season stays
    fresh += [m for m in stored if m["comp"] not in COMPETITIONS]
    fresh.sort(key=lambda m: (m["utc"], m["home"]))
    before = {json.dumps(m, sort_keys=True) for m in data["matches"]}
    changed = sum(json.dumps(m, sort_keys=True) not in before for m in fresh)
    old = {json.dumps(m) for rows in data.get("all", {}).values() for m in rows}
    changed = max(changed, sum(json.dumps(m) not in old for rows in every.values() for m in rows))   # ours are in both
    if fresh == data["matches"] and known == data["clubs"] and every == data.get("all", {}):
        return 0                                    # nothing to write: a commit for the time alone would deploy the site
    data = {"season": year, "checked": now.strftime("%Y-%m-%dT%H:%MZ"), "clubs": known, "matches": fresh,
            "all": every, "names": {c: names[c] for c in sorted(names) if any(c in m[1:3] for rows in every.values() for m in rows)},
            **({k: data[k] for k in ("draw", "champion") if k in data} if data["season"] == year else {})}
    temp = path.with_suffix(".tmp")
    temp.write_text(_text(data), encoding="utf-8", newline="\n")
    os.replace(temp, path)
    return changed


def _text(data: dict[str, Any]) -> str:
    """Indented, but a match or a club of the long lists on a line of its own."""
    short = lambda v: json.dumps(v, ensure_ascii=False)
    long = {"all": "{\n" + ",\n".join(f'  "{c}": [\n' + ",\n".join("   " + short(m) for m in rows) + "\n  ]" for c, rows in data["all"].items()) + "\n }",
            "names": "{\n" + ",\n".join(f"  {short(c)}: {short(v)}" for c, v in data["names"].items()) + "\n }"}
    head = json.dumps({k: v for k, v in data.items() if k not in long}, ensure_ascii=False, indent=1)
    return head[:-2] + "".join(f',\n "{k}": {v}' for k, v in long.items()) + "\n}\n"


def europe_payload(path: Path = EUROPE_PATH) -> dict[str, Any] | None:
    """What the site shows: each match with its Norwegian date and time, the id of its page (none for the qualifying) and the
    other club's crest."""
    data = load_europe(path)
    if not data["matches"]:
        return None
    listed = {(comp, r[0], data["names"].get(r[1], [None])[0]): r for comp, all_rows in data.get("all", {}).items() for r in all_rows}
    rows = []
    for m in data["matches"]:
        at = _kickoff(m).astimezone(_OSLO)
        rows.append({"comp": m["comp"], "date": f"{at:%Y-%m-%d}", "time": f"{at:%H:%M}",
                     **{k: m[k] for k in ("home", "away", "home_id", "away_id", "home_goals", "away_goals")}})
        if (row := listed.get((m["comp"], m["utc"], m["home"]))) and len(row) > 5:
            rows[-1] |= {"id": match_key(row[5]), "crest": f"europe/{crest_key(row[2] if m['home_id'] else row[1])}"}
    return {"season": data["season"], "matches": rows}
