"""The Norwegian clubs' matches in UEFA's club competitions (``data/europe.json``), display only.

PitchAPI's match list of each competition is one request; it holds the league phase and the knockout rounds,
not the qualifying (`europe_qualifying.py`). The model reads none of this.

``{"season": 2026, "checked": ..., "clubs": {PitchAPI id: our club id}, "matches": [{comp, utc, home, away,
home_id, away_id, home_goals, away_goals}]}``; an opponent's id is null, ``season`` the year it starts in. Beside them ``all``: every
match of each competition from the same lists, ``[utc, home, away, home goals, away goals, match id]`` with PitchAPI's ids, and
``names``: id -> [name, country code or null]. ``europe_view.py`` makes the competitions' own pages of those.

Who went on after a shoot-out PitchAPI does not say. ``shootouts`` (match id -> the club that went on) is read from fotmob's page of
the competition, and only when a tie has ended level (`update_shootouts`).
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from elitetracker.normalize.matches import Match
from elitetracker.simulation import europe as sim
from elitetracker.sources import fotmob, pitchapi
from elitetracker.sources.europe_details import update_crests
from elitetracker.sources.fotmob import FetchError

EUROPE_PATH = Path("data/europe.json")
COMPETITIONS = {"cl": "l_0bfbkO", "el": "l_38d9HA", "ecl": "l_2WZ2tt"}
RESULT_AFTER = timedelta(minutes=110)      # a result is not asked for before this long after kick-off
RESULT_UNTIL = timedelta(hours=12)         # later the twice-daily check finds it, as for the Norwegian leagues
NEW_LISTS = (8, 20)                        # month and day a new season's lists are asked for from: the league phases are drawn in late August
FOTMOB_LEAGUES = {"cl": 42, "el": 73, "ecl": 10216}      # the shoot-outs alone
SHOOTOUT_AT_ONCE = timedelta(hours=5)      # after kick-off: any run asks; later the twice-daily check, for SHOOTOUT_UNTIL
SHOOTOUT_UNTIL = timedelta(days=3)
PROBES = (115, 135, 165)                   # minutes after kick-off a run is booked for; the last allows for extra time
# What a club is called where a phone or the bracket has no room for its name; the others keep theirs.
SHORT_NAMES = {
    "AEK Athens": "AEK", "AFC Bournemouth": "Bournemouth", "AZ Alkmaar": "AZ", "Ararat Armenia": "Ararat", "Athletic Club": "Athletic",
    "Atlético Madrid": "Atlético", "Bayer Leverkusen": "Leverkusen", "Bayern München": "Bayern", "Borac Banja Luka": "Borac",
    "Borussia Dortmund": "Dortmund", "Brighton & Hove Albion": "Brighton", "CSKA Sofia": "CSKA", "Celta Vigo": "Celta",
    "Club Brugge": "Brugge", "Crystal Palace": "Palace", "Dinamo Zagreb": "D. Zagreb", "Eintracht Frankfurt": "Frankfurt",
    "FC København": "København", "FC Midtjylland": "Midtjylland", "FC Porto": "Porto", "FC Twente": "Twente",
    "FK Crvena Zvezda": "C. Zvezda", "FK Kauno Žalgiris": "Žalgiris", "Hajduk Split": "Hajduk", "Hapoel Beer Sheva": "Beer Sheva",
    "Heart of Midlothian": "Hearts", "Iberia 1999": "Iberia", "Inter Club d'Escaldes": "Escaldes", "Jagiellonia Białystok": "Jagiellonia",
    "Kairat Almaty": "Kairat", "Lech Poznań": "Lech", "Levski Sofia": "Levski", "Lincoln Red Imps FC": "Red Imps",
    "Manchester City": "Man. City", "Manchester United": "Man. United", "NEC Nijmegen": "NEC", "NK Celje": "Celje",
    "Newcastle United": "Newcastle", "Nottingham Forest": "Forest", "OFI Crete": "OFI", "Omonia Nicosia": "Omonia",
    "PSV Eindhoven": "PSV", "Pafos FC": "Pafos", "Panathinaikos": "Panathin.", "Paris Saint-Germain": "PSG", "RB Leipzig": "Leipzig",
    "Real Sociedad": "Sociedad", "Sabah FK": "Sabah", "Shakhtar Donetsk": "Shakhtar", "Slavia Prague": "Slavia",
    "Slovan Bratislava": "Slovan", "Sparta Prague": "Sparta", "Sporting CP": "Sporting", "Sturm Graz": "Sturm",
    "Tottenham Hotspur": "Tottenham", "Union St.Gilloise": "Union SG", "Universitatea Craiova": "Craiova", "VfB Stuttgart": "Stuttgart",
    "Viktoria Plzeň": "Plzeň",
}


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


def _states(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each competition's table and ties as its list stands."""
    return {comp: sim.bracket(comp, matches_of(data, comp), (data.get("champion") or {}).get(comp)) for comp in data.get("all", {})}


def matches_of(data: dict[str, Any], comp: str) -> list[dict[str, Any]]:
    """One competition's list as `simulation.europe.bracket` reads it, ``through`` the club a shoot-out sent on."""
    through = data.get("shootouts") or {}
    return [{"utc": utc, "home": h, "away": a, "hg": hg, "ag": ag, "id": (mid := rest[0] if rest else None),
             **({"through": through[mid]} if mid in through else {})} for utc, h, a, hg, ag, *rest in data["all"][comp]]


def lists_due(data: dict[str, Any], now: datetime, check: bool) -> list[str]:
    """The competitions whose list can have something new. A result just over: that competition's alone. The twice-daily check: every
    one whose final is not played (new rounds, moved kick-offs, a result long overdue), and a new season's from `NEW_LISTS`."""
    if data["checked"] is None:
        return list(COMPETITIONS)
    if data["season"] != european_season(now):
        return list(COMPETITIONS) if check and now >= datetime(european_season(now), *NEW_LISTS, tzinfo=timezone.utc) else []
    if check:
        over = {comp for comp, state in _states(data).items() if any(tie["played"] for tie in state["ties"]["final"])}
        return [comp for comp in COMPETITIONS if comp not in over]
    waiting = [(m["comp"], _kickoff(m)) for m in data["matches"] if m["home_goals"] is None and m.get("utc")]
    waiting += [(comp, _kickoff({"utc": m[0]})) for comp, rows in data.get("all", {}).items() for m in rows if m[3] is None]
    due = {comp for comp, at in waiting if RESULT_AFTER <= now - at < RESULT_UNTIL}
    return [comp for comp in COMPETITIONS if comp in due]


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


def usable(raw: list[dict[str, Any]], comp: str, year: int) -> list[dict[str, Any]]:
    """The matches of a list that the pages can draw: two named clubs, a kick-off that is a time, none from before September (a
    qualifying round), and after the league phase only its own clubs (else a side that is not known yet)."""
    out = []
    for pm in raw:
        try:
            at = _kickoff({"utc": pm["time_utc"]})
            if at < datetime(year, 9, 1, tzinfo=timezone.utc) or not all(pm[side]["id"] and pm[side]["name"] for side in ("home_team", "away_team")):
                continue
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if pm.get("score_home") is None or pm.get("score_away") is None:
            pm = pm | {"status": "scheduled"} if str(pm.get("status")).lower() in ("finished", "awarded") else pm
        out.append((at, pm))
    out.sort(key=lambda row: row[0])
    size = sim.ROUNDS[comp] * sim.CLUBS // 2
    phase = {pm[side]["id"] for _, pm in out[:size] for side in ("home_team", "away_team")}
    return [pm for n, (_, pm) in enumerate(out) if n < size or {pm["home_team"]["id"], pm["away_team"]["id"]} <= phase]


def wrong(rows: list[list[Any]], stored: list[list[Any]], comp: str) -> str | None:
    """Why a list must not replace what is stored: it has lost results (one may be annulled), or is no league phase."""
    results = lambda listed: sum(r[3] is not None for r in listed)
    if results(rows) < results(stored) - 1:
        return f"{results(rows)} results where {results(stored)} are stored"
    played = Counter(club for r in rows[:sim.ROUNDS[comp] * sim.CLUBS // 2] for club in r[1:3])
    if len(played) > sim.CLUBS or max(played.values(), default=0) > sim.ROUNDS[comp]:
        return f"{len(played)} clubs, one with {max(played.values())} league matches"
    return None


def update_europe(path: Path = EUROPE_PATH, *, key: str | None, now: datetime | None = None, fixture_check: bool = False,
                  clubs: dict[str, str] | None = None, ours: dict[str, str] | None = None, crests: Path | None = None,
                  fetch: Callable[[str, str], list[dict[str, Any]]] | None = None) -> int:
    """Read the match lists that are due (`lists_due`), else ask nothing. A competition that is not asked about, fails, or lists none
    of our clubs keeps what is stored, and so does one whose list has gone `wrong`. `clubs`: PitchAPI's id of our clubs, from the
    Eliteserien; `ours`: name -> our id of those from the qualifying, where a cup winner from OBOS-ligaen comes in.
    Returns the number of matches that are new or changed; never raises on an API error."""
    if not key and fetch is None:
        return 0
    now = now or datetime.now(timezone.utc)
    data = load_europe(path)
    known = {**data["clubs"], **(clubs or {})}
    asked = lists_due(data, now, fixture_check)
    if not known or not asked:
        return 0
    year = european_season(now)
    label = f"{year}/{year + 1}"
    get = fetch or (lambda league, season: pitchapi.fetch_season_matches(season, key=key or "", league_id=league))
    stored = data["matches"] if data["season"] == year else []
    every = dict(data.get("all", {})) if data["season"] == year else {}
    names = dict(data.get("names", {}))
    fresh = []
    for comp, league in COMPETITIONS.items():
        if comp not in asked:
            fresh += [m for m in stored if m["comp"] == comp]
            continue
        try:
            raw = usable(get(league, label), comp, year)
            listed, called = every_match(raw)
            if reason := wrong(listed, every.get(comp, []), comp):
                raise FetchError(f"list refused, {reason}")
            known |= {club: ours[name] for club, name in called.items() if ours and name in ours}
            rows = parse_matches(raw, comp, known)
            if crests is not None:
                update_crests(raw, set(known), crests)
            if listed:
                every[comp] = listed
                names.update({c: [name, (names.get(c) or [None, None])[1]] for c, name in called.items()})
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"::warning::Europe: {comp} skipped: {exc}")
            rows = []
        fresh += rows or [m for m in stored if m["comp"] == comp]
    if not every and not fresh and data["season"] != year:
        return 0                                    # the new season's lists are not out: last season stays
    fresh.sort(key=lambda m: (m["utc"], m["home"]))
    before = {json.dumps(m, sort_keys=True) for m in data["matches"]}
    changed = sum(json.dumps(m, sort_keys=True) not in before for m in fresh)
    old = {json.dumps(m) for rows in data.get("all", {}).values() for m in rows}
    changed = max(changed, sum(json.dumps(m) not in old for rows in every.values() for m in rows))   # ours are in both
    if fresh == data["matches"] and known == data["clubs"] and every == data.get("all", {}):
        return 0                                    # nothing to write: a commit for the time alone would deploy the site
    data = {"season": year, "checked": now.strftime("%Y-%m-%dT%H:%MZ"), "clubs": known, "matches": fresh,
            "all": every, "names": {c: names[c] for c in sorted(names) if any(c in m[1:3] for rows in every.values() for m in rows)},
            **({k: data[k] for k in ("draw", "champion", "shootouts") if k in data} if data["season"] == year else {})}
    _write(data, path)
    return changed


def _write(data: dict[str, Any], path: Path) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(_text(data), encoding="utf-8", newline="\n")
    os.replace(temp, path)


def fetch_fotmob(comp: str, season: str) -> list[dict[str, Any]]:
    """One competition's matches as fotmob lists them, with the club each shoot-out knocked out."""
    url = f"https://www.fotmob.com/leagues/{FOTMOB_LEAGUES[comp]}/matches/x?season={season}"
    props = fotmob._page_props(fotmob._download(url), url)
    fotmob._assert_season(props, season, url)
    return (props.get("fixtures") or {}).get("allMatches") or []


def update_shootouts(path: Path = EUROPE_PATH, *, now: datetime, fixture_check: bool = False,
                     fetch: Callable[[str, str], list[dict[str, Any]]] = fetch_fotmob) -> int:
    """Who went on in a tie that ended level, until the next round's list says it: one fotmob page for a competition with such a tie
    from the last hours, or at the twice-daily check for `SHOOTOUT_UNTIL`. Else asks nothing. The tie is found by its day and a
    club's name, which the two write alike. Returns the ties settled; never raises on a failed page."""
    data, found = load_europe(path), {}
    for comp, state in _states(data).items():
        level = [tie for stage, ties in state["ties"].items() for tie in ties if tie["played"] and tie["winner"] is None and tie["legs"][-1].get("id")
                 and (len(tie["legs"]) == 2 or stage == "final")                    # else the second leg is not listed yet
                 and now - _kickoff(tie["legs"][-1]) < (SHOOTOUT_UNTIL if fixture_check else SHOOTOUT_AT_ONCE)]
        if not level:
            continue
        try:
            listed = [m for m in fetch(comp, f"{data['season']}/{data['season'] + 1}") if m.get("eliminatedTeamId")]
            for tie in level:
                last, called = tie["legs"][-1], {data["names"][club][0]: club for club in tie["clubs"]}
                for m in listed:
                    sides = {str(m[side]["id"]): called.get(m[side]["name"]) for side in ("home", "away")}
                    if m["status"]["utcTime"][:10] != last["utc"][:10] or not any(sides.values()):
                        continue                                # one name alike is enough: a club has one match a day
                    gone, on = sides.pop(str(m["eliminatedTeamId"])), next(iter(sides.values()))
                    found[last["id"]] = on or next(club for club in tie["clubs"] if club != gone)
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"::warning::Europe: {comp} shoot-outs skipped: {exc}")
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                break
    if found:
        _write(data | {"shootouts": (data.get("shootouts") or {}) | found}, path)
    return len(found)


def _text(data: dict[str, Any]) -> str:
    """Indented, but a match or a club of the long lists on a line of its own."""
    short = lambda v: json.dumps(v, ensure_ascii=False)
    long = {"all": "{\n" + ",\n".join(f'  "{c}": [\n' + ",\n".join("   " + short(m) for m in rows) + "\n  ]" for c, rows in data["all"].items()) + "\n }",
            "names": "{\n" + ",\n".join(f"  {short(c)}: {short(v)}" for c, v in data["names"].items()) + "\n }"}
    head = json.dumps({k: v for k, v in data.items() if k not in long}, ensure_ascii=False, indent=1)
    return head[:-2] + "".join(f',\n "{k}": {v}' for k, v in long.items()) + "\n}\n"


def standings(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Where each of our clubs is in its competition: its place, the points over (or under) the line after 24th, and what it
    waits for (``now``): the league phase, a draw, a tie (``stage``), or nothing more ("out", "won"); ``meets``: the two clubs
    the play-off's draw can give it."""
    out = []
    for comp, state in _states(data).items():
        points = [r["points"] for r in state["table"]]
        for r in state["table"]:
            if r["club"] not in data["clubs"]:
                continue
            last = next(((stage, tie) for stage in reversed(sim.STAGES) for tie in state["ties"][stage] if r["club"] in tie["clubs"]), None)
            if not state["done"]:
                now, stage = "league", None
            elif last is None:
                now, stage = ("out", "league") if r["place"] > 24 else ("draw", "r16" if r["place"] <= 8 else "playoff")
            elif last[1]["winner"] is None:
                now, stage = "tie", last[0]
            elif last[1]["winner"] != r["club"]:
                now, stage = "out", last[0]
            elif last[0] == "final":
                now, stage = "won", "final"
            else:
                now, stage = "draw", sim.STAGES[sim.STAGES.index(last[0]) + 1]
            line = points[24 if r["place"] <= 24 else 23] if len(points) > 24 else r["points"]
            other = next((c if r["place"] in b else b for _, b, c in sim.PATHS if r["place"] in b + c), ()) if (now, stage) == ("draw", "playoff") else ()
            meets = [state["table"][place - 1]["club"] for place in other]
            out.append({"id": data["clubs"][r["club"]], "name": data["names"][r["club"]][0], "comp": comp, "place": r["place"], "points": r["points"],
                        "played": r["played"], "of": sim.ROUNDS[comp], "by": abs(r["points"] - line), "now": now, "stage": stage,
                        **({"meets": [data["names"][c][0] for c in meets]} if meets else {})})
    return sorted(out, key=lambda r: (list(COMPETITIONS).index(r["comp"]), r["place"]))
