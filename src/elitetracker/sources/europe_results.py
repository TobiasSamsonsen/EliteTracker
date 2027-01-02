"""Every result of Europe's top divisions and UEFA's competitions, for the ratings that hold all their clubs (`model.europe_rating`).

``data/europe_history.json``: the seasons to 2025, gathered once (`experiments/improvements/europe_history.py`).
``data/europe_results.json``: the seasons from 2026, kept current here.

Both: ``{"countries": {code: [league, fotmob id, "autumn" | "spring"]}, "clubs": {id: [name, country]}, "pages": {"ENG:2026": {"from": day,
"rows": [[days after it, home, away, home goals, away goals, xG or null, neutral, touches in the other side's box or null]]}}}``, a
page's name its country, or UEFA's competition, and the year the season begins in; a row's last parts are left out when there is nothing
in them. Ids are fotmob's, the Norwegian clubs' ours. The live one also has ``asked`` (country or competition -> when), ``next`` (-> its
first kick-off without a result), ``pitchapi`` ({"leagues": {country: its id there}, "clubs": {its id there: ours}}) and ``waiting``.

A country's second division is there as ``ENG2``, in the same form (ten of them, `SECOND`); OBOS-ligaen's matches are the site's own, as
Eliteserien's. The ratings that move our clubs and make the odds never see one: `world` holds them by themselves, for the page of Europe's
clubs alone.

PitchAPI has everything it can (`listed`, `fill`): the results of the 27 leagues it covers, a list a league at most once a day, and then
each new match's xG and touches, two requests a match; ``waiting`` is the matches that have not got theirs yet. UEFA's league phases and
knockouts cost no request: the European pages have them from PitchAPI already (`update_proper`).

fotmob has the rest, one page a league and results alone: the 21 leagues PitchAPI lacks and UEFA's qualifying. It is also where a club new
in one of the 27 is told who it is, and their results come from if PitchAPI has not answered for three days. A page is asked for only when
a match on it should be over (`due`), a league at most every third day, a few leagues a run. Eliteserien is not asked for: its matches
are the site's own.

``data/europe_ratings.json`` is what comes of them (`update_ratings`): every club's strength, and each Norwegian club's European matches
with the gap expected before them. A match's gap is written once and never again, so a result found late changes no rating backwards.
"""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from random import uniform
from typing import Any

from elitetracker.model import europe_odds, europe_rating as rating
from elitetracker.normalize.matches import Match, on_pitch
from elitetracker.normalize.surfaces import is_grass
from elitetracker.simulation import europe as sim
from elitetracker.sources import fotmob, pitchapi
from elitetracker.sources.europe import matches_of
from elitetracker.sources.europe_details import GIVE_UP, load_details, match_key
from elitetracker.sources.fotmob import FetchError

HISTORY_PATH, RESULTS_PATH, RATINGS_PATH = Path("data/europe_history.json"), Path("data/europe_results.json"), Path("data/europe_ratings.json")
MODEL_PATH, TREES_PATH = Path("data/europe_model.json"), Path("data/europe_trees.json")            # the odds' weights and the qualifying's trees, by hand
STRENGTH_PATH = Path("data/europe_strength.json")                                                 # what the pages price with
UEFA = {"clq": "10611", "cl": "42", "elq": "10613", "el": "73", "eclq": "10615", "ecl": "10216"}
SECOND = "2"                                   # after a country's code: its second division
PROPER = ("cl", "el", "ecl")                   # the league phases and knockouts, PitchAPI's; the qualifying is fotmob's
OVER = timedelta(minutes=150)                  # after kick-off a result is there, extra time and all
LEAGUE_EVERY, AGAIN = timedelta(days=3), timedelta(hours=20)      # a league's page at fotmob; its list at PitchAPI, and a page whose match has no result yet (postponed)
NEW_SEASON_EVERY = timedelta(days=7)           # a finished season's page: is the next one listed?
LEAGUES_A_RUN = 6                              # fotmob's
MATCHES_A_RUN, FAILURES, PACE = 150, 3, 0.15   # PitchAPI's: matches asked about, failures before a run leaves it alone, seconds between requests
NO_SHOTS = timedelta(days=7)                   # a match without shots or touches at PitchAPI is asked about again this long
DETAILS_WAIT = GIVE_UP + timedelta(hours=6)    # a UEFA match without its page is counted by its result after this
XG_WITHIN = timedelta(days=7)                  # a Norwegian club's match is looked at again this long for its xG
DECIMALS = 4


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def _text(data: dict[str, Any]) -> str:
    """A club, and a match, on a line of its own: a round adds its lines to a commit and no more."""
    short = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    lines = lambda d, each: "{\n" + ",\n".join(f"{short(k)}:{each(v)}" for k, v in sorted(d.items())) + "\n}"
    page = lambda p: '{"from":' + short(p["from"]) + ',"rows":[\n' + ",\n".join(short(r) for r in p["rows"]) + "\n]}"
    each = {"clubs": short, "pages": page, "countries": short, "asked": short, "next": short, "waiting": short,
            "pitchapi": lambda part: lines(part, short)}
    return "{\n" + ",\n".join(f"{short(k)}:{lines(v, each[k]) if k in each else short(v)}" for k, v in data.items()) + "\n}\n"


def pack(rows: list[list[Any]]) -> dict[str, Any]:
    """[day, home, away, home goals, away goals, xG or None, neutral, touches or None] -> a page."""
    rows = sorted(rows, key=lambda r: (r[0], r[1]))
    start, out = rows[0][0] if rows else None, []
    for day, home, away, hg, ag, xg, neutral, touches in rows:
        row = [(date.fromisoformat(day) - date.fromisoformat(start)).days, int(home), int(away), hg, ag, xg and [round(v, 2) for v in xg], int(neutral), touches]
        while row[-1] in (None, 0) and len(row) > 5:
            row.pop()
        out.append(row)
    return {"from": start, "rows": out}


def results_of(data: dict[str, Any]) -> list[rating.Result]:
    out = []
    for name, page in data.get("pages", {}).items():
        where, season = name.split(":")
        start = date.fromisoformat(page["from"]) if page["from"] else None
        comp = where if where in UEFA else None
        for days, home, away, hg, ag, *rest in page["rows"]:
            xg, neutral, touches = [*rest, None, None, None][:3]
            out.append(rating.Result((start + timedelta(days=days)).isoformat(), str(home), str(away), hg, ag, int(season), None if comp else where,
                                     comp, tuple(xg) if xg else None, bool(neutral), tuple(touches) if touches else None))
    return out


# -- fotmob ----------------------------------------------------------------
def season_name(where: str, calendar: str, now: datetime) -> tuple[int, str]:
    """The season a page is asked for: the year it begins in and fotmob's name for it."""
    if calendar == "spring":
        return now.year, str(now.year)
    year = now.year if now.month >= 7 else now.year - 1
    return year, f"{year}/{year + 1}"


def fetch(league: str, season: str) -> list[dict[str, Any]]:
    """A league's matches."""
    time.sleep(uniform(4, 8))
    url = f"https://www.fotmob.com/leagues/{league}/matches/x?season={season}"
    props = fotmob._page_props(fotmob._download(url), url)
    fotmob._assert_season(props, season, url)
    matches = (props.get("fixtures") or {}).get("allMatches")
    if not isinstance(matches, list):
        raise FetchError(f"{url}: matches are not a list")
    return matches


def refused(exc: Exception) -> bool:
    return any(f"HTTP {code}" in str(exc) for code in (401, 403, 429))


def parse(raw: list[dict[str, Any]], uefa: bool) -> tuple[list[list[Any]], dict[str, str], str | None]:
    """A page's results as `pack` takes them, its clubs' names and its first kick-off without a result. An awarded match says
    nothing and is left out. One that went to extra time counts as it stood after 90 minutes: level over the two legs."""
    rows, names, waiting, legs = [], {}, [], {}
    for m in sorted(raw, key=lambda m: str((m.get("status") or {}).get("utcTime"))):
        status = m.get("status") or {}
        utc, reason = status.get("utcTime"), (status.get("reason") or {}).get("short")
        home, away = (str((m.get(side) or {}).get("id") or "") for side in ("home", "away"))
        if not utc or status.get("cancelled") or status.get("awarded") or not (home.isdigit() and away.isdigit()) or "0" in (home, away):
            continue
        names |= {home: str(m["home"].get("name")), away: str(m["away"].get("name"))}
        if not status.get("finished"):
            waiting.append(utc)
            continue
        parts = str(status.get("scoreStr") or "").split(" - ")
        if len(parts) != 2 or reason not in ("FT", None, *(("AET", "Pen") if uefa else ())):
            continue
        hg, ag = (int(p) for p in parts)
        day = utc[:10]
        if reason in ("AET", "Pen"):
            first = legs.get((away, home))
            lead = first[1] - first[2] if first and (date.fromisoformat(day) - date.fromisoformat(first[0])).days < 35 else 0
            low = max(0, (hg + ag - (reason == "AET") - abs(lead)) // 2)
            hg, ag = low + max(lead, 0), low + max(-lead, 0)
        else:
            legs[home, away] = (day, hg, ag)
        rows.append([day, home, away, hg, ag, None, uefa and str(m.get("round")).lower() == "final", None])
    return rows, names, min(waiting, default=None)


# -- PitchAPI --------------------------------------------------------------
Ask = Callable[[str], Any]                     # an address at PitchAPI -> what it has there, None if nothing


def asker(key: str | None) -> Ask | None:
    if not key:
        return None

    def ask(path: str) -> Any:
        time.sleep(PACE)
        return pitchapi._get_optional(path, key=key)
    return ask


def told(raw: list[dict[str, Any]], page: list[dict[str, Any]], clubs: dict[str, str]) -> dict[str, list[str]]:
    """Who the clubs of PitchAPI's list `raw` that are not in `clubs` are: its id -> [ours, name], by fotmob's `page` of the same season. The
    two may spell a name differently, so a club is told by its matches: the same kick-off, and the other side known."""
    at = {(str((m.get("status") or {}).get("utcTime"))[:16], side, str(m[other].get("id"))): m[side]
          for m in page if m.get("home") and m.get("away") for side, other in (("home", "away"), ("away", "home"))}
    found: dict[str, list[str]] = {}
    while True:
        new = {}
        for m in raw:
            for side, other in (("home", "away"), ("away", "home")):
                club, known = m[f"{side}_team"]["id"], m[f"{other}_team"]["id"]
                ours = clubs.get(known) or (found.get(known) or [None])[0]
                if club not in clubs and club not in found and ours and (one := at.get((m["time_utc"][:16], side, ours))):
                    new[club] = [str(one["id"]), str(one.get("name"))]
        if not new:
            return found
        found |= new


def listed(data: dict[str, Any], where: str, season: str, ask: Ask, get: Callable[[str, str], list[dict[str, Any]]]
           ) -> tuple[list[list[Any]], dict[str, str], str | None, dict[tuple[str, str], tuple[str, str]]]:
    """A league's list at PitchAPI as `parse` gives a page, and (day, home club) -> (the match's id there, the home club's)."""
    clubs = data["pitchapi"]["clubs"]
    raw = [m for m in (ask(f"/v1/leagues/{data['pitchapi']['leagues'][where]}/matches?season={season}&status=all") or {}).get("matches") or []
           if m.get("time_utc") and str(m.get("status")).lower() not in pitchapi.OFF_STATUSES]
    names: dict[str, str] = {}
    if any(m[side]["id"] not in clubs for m in raw for side in ("home_team", "away_team")):
        try:
            for theirs, (club, name) in told(raw, get(str(data["countries"][where][1]), season), clubs).items():
                clubs[theirs], names[club] = club, name
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:      # asked again with the next list
            print(f"Europe's results: {where}: the new clubs are not told yet: {exc}")
    rows, waiting, ids = [], [], {}
    for m in raw:
        home, away = (clubs.get(m[side]["id"]) for side in ("home_team", "away_team"))
        status, score = str(m.get("status")).lower(), (m.get("score_home"), m.get("score_away"))
        if not home or not away:
            print(f"Europe's results: {where}: {m['home_team']['name']} - {m['away_team']['name']} left out, a club not known")
        elif status == "finished" and None not in score:
            rows.append([m["time_utc"][:10], home, away, *score, None, False, None])
            ids[m["time_utc"][:10], home] = m["id"], m["home_team"]["id"]
        elif status not in ("finished", "awarded"):
            waiting.append(m["time_utc"])
    return rows, names, min(waiting, default=None), ids


def fill(data: dict[str, Any], ask: Ask, now: datetime) -> int:
    """Give the matches in ``waiting`` their xG and their touches in the box; how many got them."""
    filled = failed = 0
    for match, (name, day, home, theirs) in list(data.get("waiting", {}).items())[:MATCHES_A_RUN]:
        page = data["pages"][name]
        row = next((r for r in page["rows"] if str(r[1]) == home and (date.fromisoformat(page["from"]) + timedelta(days=r[0])).isoformat() == day), None)
        try:
            shots = pitchapi._flatten_shots(ask(f"/v1/matches/{match}/shots")) if row else []
            touches = pitchapi._all_stats_map(ask(f"/v1/matches/{match}/stats")).get("touches_opp_box") if shots else None
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"Europe's results: match {match} skipped: {exc}")
            failed += 1
            if refused(exc) or failed == FAILURES:
                break
            continue
        if shots:
            xg = [round(sum(float(s.get("expected_goals") or 0) for s in shots if (s.get("team_id") == theirs) == at_home), 2) for at_home in (True, False)]
            had, row[5:] = row[5:], [xg, *([0, touches] if touches else [])]
            filled += row[5:] != had
        if touches or not row or now.date() - date.fromisoformat(day) > NO_SHOTS:
            del data["waiting"][match]
    return filled


# -- both ------------------------------------------------------------------
def due(data: dict[str, Any], now: datetime, pitch: bool = True) -> list[str]:
    """The lists and pages to ask for in this run, UEFA's qualifying first and then the leagues left the longest. `pitch`: PitchAPI can be asked."""
    at = lambda stamp: datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    never, uefa, leagues = datetime(2000, 1, 1, tzinfo=timezone.utc), [], []
    theirs = data.get("pitchapi", {}).get("leagues", {}) if pitch else {}
    for where in (*(w for w in UEFA if w not in PROPER), *data["countries"]):
        asked, coming = at(data["asked"][where]) if where in data["asked"] else never, data["next"].get(where)
        if coming is None:
            ready = now - asked >= NEW_SEASON_EVERY
        elif where in UEFA:
            ready = now >= at(coming) + OVER and (asked < at(coming) + OVER or now - asked >= AGAIN)
        else:
            ready = now >= at(coming) + OVER and now - asked >= (AGAIN if where in theirs else LEAGUE_EVERY)
        if ready:
            (uefa if where in UEFA else leagues).append((asked, where))
    return [where for _, where in uefa] + [where for _, where in sorted(leagues)]


def update_results(path: Path = RESULTS_PATH, *, now: datetime, only: tuple[str, ...] | None = None, ask: Ask | None = None,
                   get: Callable[[str, str], list[dict[str, Any]]] = fetch) -> int:
    """What is `due`, from PitchAPI where it has it and it answers (`ask`), else from fotmob (`get`); the matches gained, with a result or
    with their xG. `only`: these alone (UEFA's, on the runs that wait for a result). A refusal (401, 403, 429) ends the round at that
    source, and a page that fails never raises: it is asked again when it is next due."""
    data = _read(path)
    if not data:
        return 0
    theirs = data.get("pitchapi", {}).get("leagues", {}) if ask else {}
    gained = failed = pages = 0
    barred = False

    def page_at(league: str, season: str) -> list[dict[str, Any]]:
        """fotmob's page, a few leagues' a run, and none after a refusal."""
        nonlocal pages, barred
        if barred or pages >= LEAGUES_A_RUN:
            raise FetchError("fotmob is left for a later run")
        pages += league not in UEFA.values()
        try:
            return get(league, season)
        except FetchError as exc:
            barred = refused(exc)
            raise
    for where in [w for w in due(data, now, ask is not None) if only is None or w in only]:
        league, calendar = (UEFA[where], "autumn") if where in UEFA else data["countries"][where][1:]
        year, season = season_name(where, calendar, now)
        stamp, name = now.strftime("%Y-%m-%dT%H:%MZ"), f"{where}:{year}"
        held, found, ids = data["pages"].get(name, {"from": None, "rows": []}), None, {}
        if where in theirs:
            try:
                if failed < FAILURES:
                    *found, ids = listed(data, where, season, ask, page_at)
                    if held["rows"] and not ids:
                        raise FetchError("no results in the list")
            except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
                print(f"Europe's results: {where} skipped at PitchAPI: {exc}")
                found, failed = None, FAILURES if refused(exc) else failed + 1
            last = data["asked"].get(where)
            if found is None and last and now - datetime.fromisoformat(last.replace("Z", "+00:00")) < LEAGUE_EVERY:
                continue                        # the next run asks PitchAPI again
        if found is None:
            if barred or (where not in UEFA and pages >= LEAGUES_A_RUN):
                continue
            try:
                found = parse(page_at(str(league), season), where in UEFA)
            except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
                print(f"Europe's results: {where} skipped: {exc}")
                if not barred:
                    data["asked"][where] = stamp
                continue
        rows, names, coming = found
        day = lambda r: (date.fromisoformat(held["from"]) + timedelta(days=r[0])).isoformat()
        known = {(day(r), str(r[1])): r for r in held["rows"]}
        for row in rows:
            row[5], _, row[7] = [*known.get((row[0], row[1]), [])[5:], None, None, None][:3]
        if ids:                                 # the one match in a thousand PitchAPI lacks stays as it is held
            there = [(r[1], r[2], date.fromisoformat(r[0])) for r in rows]
            rows += [[key[0], str(r[1]), str(r[2]), *r[3:5], *[*r[5:], *(None, 0, None)[len(r) - 5:]]] for key, r in known.items()
                     if not any((str(r[1]), str(r[2])) == pair[:2] and abs((pair[2] - date.fromisoformat(key[0])).days) <= 3 for pair in there)]
        if len(rows) < len(held["rows"]):       # a page cut short: the results we hold stay
            print(f"Europe's results: {where} skipped: {len(rows)} results where {len(held['rows'])} are held")
        elif rows:
            data["pages"][name] = pack(rows)
            gained += len(rows) - len(held["rows"])
            lacking = {(r[0], r[1]) for r in rows if r[5] is None and ((r[0], r[1]) not in known or now.date() - date.fromisoformat(r[0]) <= NO_SHOTS)}
            data["waiting"] = data.get("waiting", {}) | {match: [name, *key, home] for key, (match, home) in ids.items() if key in lacking}
        for club, called in names.items():
            country = where.removesuffix(SECOND) if where not in UEFA else (data["clubs"].get(club) or [None, None])[1]
            data["clubs"][club] = [called, country]
        data["asked"][where] = stamp
        data["next"][where] = coming
    if ask and only is None and failed < FAILURES:
        gained += fill(data, ask, now)
    if data != _read(path):
        _write(path, _text(data))
    return gained


# -- UEFA's league phases and knockouts ------------------------------------
def page_xg(details: dict[str, Any]) -> list[float] | None:
    """The home side's xG and the away side's over 90 minutes, from a UEFA match's own page (`europe_details`). Its result counts as it stood
    then too, and the shots after them are extra time's and a shoot-out's."""
    shots = (details.get("extras") or {}).get("shots")
    return [round(sum(float(s[4] or 0) for s in shots if s[1] == side and s[0] <= 90), 3) for side in (0, 1)] if shots else None


def page_touches(details: dict[str, Any]) -> list[int] | None:
    """The two sides' touches in the other's box from the same page; none for a match that went on past 90 minutes, which are in them."""
    pair = ((details.get("extras") or {}).get("stats") or {}).get("touches_opp_box")
    return [int(v) for v in pair] if pair and None not in pair and not details.get("ninety") else None


def update_proper(data_dir: Path, now: datetime) -> int:
    """UEFA's league phases and knockouts from what the European pages have from PitchAPI: the list, and each match's own page for its
    xG, its touches and, where it went to extra time, the score after 90 minutes. A match waits for its page (`europe_details`), a day
    at the most. The matches new or changed."""
    path, held = data_dir / RESULTS_PATH.name, _read(data_dir / "europe.json")
    data, changed = _read(path), 0
    if not data:
        return 0
    ours = club_of(held, data, {c: v[0] for c, v in (_read(data_dir / HISTORY_PATH.name).get("clubs", {}) | data["clubs"]).items()})
    for comp, matches in held.get("all", {}).items():
        last = sim.bracket(comp, matches_of(held, comp))["ties"]["final"]
        name, rows = f"{comp}:{held['season']}", []
        before = data["pages"].get(name, {"from": None, "rows": []})
        for utc, home, away, hg, ag, *rest in matches:
            if hg is None or not rest or not ours.get(home) or not ours.get(away):
                continue
            details = load_details(data_dir, rest[0])
            if details is None and now - datetime.fromisoformat(utc.replace("Z", "+00:00")) < DETAILS_WAIT:
                continue
            details = details or {}
            rows.append([utc[:10], ours[home], ours[away], *(details.get("ninety") or (hg, ag)), page_xg(details), bool(last) and utc == last[0]["legs"][0]["utc"], page_touches(details)])
        page = pack(rows)
        if len(rows) >= len(before["rows"]) and page != before:
            old = [json.dumps([before["from"], *r]) for r in before["rows"]]
            changed += max(1, sum(json.dumps([page["from"], *r]) not in old for r in page["rows"]))
            data["pages"][name] = page
    if changed:
        _write(path, _text(data))
    return changed


# -- the ratings -----------------------------------------------------------
def norwegian(slices: list[tuple[int, list[Match]]], xg: dict[str, Any], touches: dict[str, Any]) -> list[rating.Result]:
    """A Norwegian division's matches, the site's own."""
    out = []
    for season, matches in slices:
        for m in matches:
            if m.played and (on := on_pitch(m)) is not None:
                pair = xg.get(m.match_id)
                out.append(rating.Result(m.date, str(m.home_id), str(m.away_id), on.home_goals, on.away_goals, season, "NOR", None,
                                         tuple(pair[:2]) if pair else None, touches=touches.get(m.match_id)))
    return out


def own_xg(data_dir: Path) -> dict[tuple[str, str], tuple[float, float]]:
    """(day, our club) -> xG for and against in its European match, from the matches' own pages (`europe_details`)."""
    held, out = _read(data_dir / "europe.json"), {}
    for comp_rows in held.get("all", {}).values():
        for utc, home, away, hg, _, *rest in comp_rows:
            ours = [(held["clubs"][c], c == home) for c in (home, away) if c in held.get("clubs", {})]
            if hg is None or not rest or not ours:
                continue
            for club, at_home in ours if (xg := page_xg(load_details(data_dir, rest[0]) or {})) else ():
                out[utc[:10], club] = tuple(xg if at_home else xg[::-1])
    return out


def ratings_due(data_dir: Path, now: datetime) -> bool:
    """A Norwegian club's match in Europe has its xG by now, and its row here has not."""
    recent, own = (now - XG_WITHIN).date().isoformat(), own_xg(data_dir)
    return any(len(r) == 8 and r[0] >= recent and (r[0], r[1]) in own for r in _read(data_dir / RATINGS_PATH.name).get("matches", []))


@dataclass(frozen=True)
class World:
    """Every result there is, UEFA's matches still without one, and what the ratings' filters make of them."""

    results: list[rating.Result]
    country: dict[str, str]
    names: dict[str, str]
    leagues: dict[str, str]
    forms: dict[str, rating.Form]
    second: dict[str, list[rating.Result]]      # a country's second division, by itself
    found: rating.Europe
    ours: dict[str, str | None]         # `club_of`
    coefficients: dict[str, float]
    home: dict[str, rating.Form]        # the forms as the ratings have them: the Norwegian clubs' from both divisions (`career.home_forms`)


def club_of(held: dict[str, Any], data: dict[str, Any], names: dict[str, str]) -> dict[str, str | None]:
    """A club's id in ``europe.json``, PitchAPI's -> its id here: one of ours, one of the leagues' PitchAPI covers, or told by its name."""
    told_by, called = data.get("pitchapi", {}).get("clubs", {}), {name: club for club, name in names.items()}
    return {club: held["clubs"].get(club) or told_by.get(club) or called.get(name) for club, (name, *_) in held.get("names", {}).items()}


def same_match(r: rating.Result, day: str) -> bool:
    return abs((date.fromisoformat(r.day) - date.fromisoformat(day)).days) <= 3


def fixtures(data_dir: Path, results: list[rating.Result], ours: dict[str, str | None]) -> list[rating.Result]:
    """UEFA's matches, the qualifying's too, that have no result here yet: still to be played, or its page not read since."""
    held, before = _read(data_dir / "europe.json"), _read(data_dir / "europe_qualifying.json")
    have, out = defaultdict(list), []
    for r in results:
        if r.comp:
            have[r.comp, r.home, r.away].append(r)
    for comp, rows in held.get("all", {}).items():
        last = sim.bracket(comp, matches_of(held, comp))["ties"]["final"]
        for utc, home, away, *_ in rows:
            out.append((utc[:10], ours.get(home), ours.get(away), held["season"], comp, bool(last) and utc == last[0]["legs"][0]["utc"]))
    for comp, rows in before.get("matches", {}).items():
        out += [(utc[:10], home, away, before["season"], f"{comp}q", False) for utc, home, away, *_ in rows]
    return [rating.Result(day, home, away, None, None, season, None, comp, None, neutral) for day, home, away, season, comp, neutral in out
            if home and away and not any(same_match(r, day) for r in have[comp, home, away])]


def world(data_dir: Path, slices: list[tuple[int, list[Match]]], xg: dict[str, Any], touches: dict[str, Any],
          home: dict[str, rating.Form] | None = None) -> World | None:
    """`slices`: Eliteserien's seasons. ``home``: the Norwegian clubs' form in both divisions, for the ratings."""
    history, live = _read(data_dir / HISTORY_PATH.name), _read(data_dir / RESULTS_PATH.name)
    if not history or not live:
        return None
    clubs = history["clubs"] | live["clubs"]
    results, second = [], defaultdict(list)
    for r in sorted([*results_of(history), *results_of(live), *norwegian(slices, xg, touches)], key=lambda r: (r.day, r.home)):
        below = r.country and r.country.endswith(SECOND)
        (second[r.country.removesuffix(SECOND)] if below else results).append(r)
    country = {c: v[1] for c, v in clubs.items() if v[1]} | {c: "NOR" for r in results if r.country == "NOR" for c in (r.home, r.away)}
    names = {c: v[0] for c, v in clubs.items()} | {c: n for _, ms in slices for m in ms for c, n in ((str(m.home_id), m.home), (str(m.away_id), m.away))}
    forms = rating.league_forms(results)
    ours = club_of(_read(data_dir / "europe.json"), live, names)
    results = sorted([*results, *fixtures(data_dir, results, ours)], key=lambda r: (r.day, r.home))
    return World(results, country, names, {n: v[0] for n, v in (history["countries"] | live["countries"]).items()} | {"NOR": "Eliteserien"},
                 forms, dict(second), rating.europe(results, country, forms, history["coefficients"]), ours, history["coefficients"], forms | (home or {}))


def _pages(data_dir: Path, ours: dict[str, str | None]) -> Iterator[tuple[str, str, str, str, Any]]:
    """The season's matches that have a page: (competition, home, away, kick-off, the match's id where it is from), the clubs by their ids here."""
    for comp, rows in _read(data_dir / "europe.json").get("all", {}).items():
        yield from ((comp, ours.get(home), ours.get(away), utc, rest[0]) for utc, home, away, _, _, *rest in rows if rest)
    for comp, rows in _read(data_dir / "europe_qualifying.json").get("matches", {}).items():
        yield from ((f"{comp}q", str(home), str(away), utc, f"fotmob/{match}") for utc, home, away, _, _, match, *_ in rows)


def update_ratings(data_dir: Path, known: World, *, now: datetime) -> int:
    """Work every club's strength out again and add the Norwegian clubs' new European matches; how many were added.

    The strengths count a club's whole lead at home, as the ratings do. ``standing`` is what the Norwegian clubs were in Europe after each day
    one of them played, and what the day moved those that did; ``rated`` each match of the season with a page (`match_key`): the home side's rating after it and its change, the away side's."""
    results, country, names, leagues, forms, found = (getattr(known, f) for f in ("results", "country", "names", "leagues", "forms", "found"))
    path = data_dir / RATINGS_PATH.name
    before = _read(path)
    standing: dict[str, list[dict[str, float]]] = {}
    moves: dict[tuple[str, str, str], list[float]] = {}

    def on_day(day: str, played: list[rating.Result], was: rating.Standing, now_: rating.Standing) -> None:
        for r in played:
            moves[r.day, r.home, r.away] = [v for club in (r.home, r.away) for v in (now_(club), now_(club) - was(club))]
        if ours := sorted({club for r in played for club in (r.home, r.away) if country.get(club) == "NOR"}):
            level = now_("", "NOR")
            start = (lambda club: level) if not standing else was      # the first day places the league: that is no club's doing
            own = {club: now_(club) for club, nat in country.items() if nat == "NOR"}
            standing[day] = [{"": round(level, DECIMALS), **{club: round(v, DECIMALS) for club, v in sorted(own.items()) if abs(v - level) > 1e-9}},
                             {club: round(now_(club) - start(club), DECIMALS) for club in ours}]

    whole = rating.europe(results, country, known.home, known.coefficients, 1.0, {"NOR"}, on_day, rating.RATED_LEVELS)
    strength = rating.strengths(results, country, known.home, whole, 1.0)
    met = defaultdict(list)
    for m in whole.meetings:
        met[m.result.comp, m.result.home, m.result.away].append(m)
    rated = {}
    for comp, home, away, utc, match in _pages(data_dir, known.ours):
        m = next((m for m in met[comp, home, away] if same_match(m.result, utc[:10])), None)
        if m and (row := moves.get((m.result.day, home, away))):
            rated[match_key(match)] = [round(v, 1) for side, i in ((m.home, 0), (m.away, 2))
                                       for v in (rating.points(side.form + row[i]), rating.POINTS_PER_STRENGTH * row[i + 1])]

    rows = {(r[0], r[1]): r for r in before.get("matches", [])}
    fresh, own = 0, own_xg(data_dir)
    recent = (now - XG_WITHIN).date().isoformat()
    for r, gap in ((m.result, m.gap) for m in found.meetings if m.result.home_goals is not None):
        for club, other, sign in ((r.home, r.away, 1), (r.away, r.home, -1)):
            if country.get(club) != "NOR":
                continue
            goals = [r.home_goals, r.away_goals][::sign]
            held, seen = rows.get((r.day, club)), own.get((r.day, club)) or (r.xg[::sign] if r.xg else None)
            if held is None:
                rows[r.day, club] = [r.day, club, r.comp, other, names.get(other, other), round(sign * gap, DECIMALS), *goals, *([round(v, 3) for v in seen] if seen else [])]
                fresh += 1
            elif len(held) == 8 and seen and r.day >= recent:
                rows[r.day, club] = held + [round(v, 3) for v in seen]
    last = max(r.day for r in results if r.home_goals is not None)
    data = {"asof": last, "countries": {n: leagues.get(n) for n in sorted({country[c] for c in strength})},
            "clubs": {c: [names.get(c, c), country[c], round(s, DECIMALS)] for c, s in sorted(strength.items(), key=lambda t: -t[1])},
            "matches": [rows[k] for k in sorted(rows)], "standing": standing, "rated": rated}
    if below := {c: v for c, v in rating.second_strengths(results, known.second, forms, whole, 1.0).items() if c not in strength}:
        data["second"] = {"countries": {n: leagues[n + SECOND] for n in sorted({n for n, _ in below.values()})},
                          "clubs": {c: [names.get(c, c), n, round(s, DECIMALS)] for c, (n, s) in sorted(below.items(), key=lambda t: -t[1][1])}}
    if data != before:
        short = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        lines = lambda part: f'"countries":{short(part["countries"])},\n"clubs":{{\n' + ",\n".join(f"{short(c)}:{short(v)}" for c, v in part["clubs"].items()) + "\n}"
        _write(path, "{\n" + f'"asof":{short(data["asof"])},\n{lines(data)},\n' + (f'"second":{{\n{lines(data["second"])}\n}},\n' if below else "") + '"matches":[\n'
               + ",\n".join(short(r) for r in data["matches"]) + '\n],\n"standing":{\n' + ",\n".join(f"{short(d)}:{short(v)}" for d, v in standing.items())
               + '\n},\n"rated":{\n' + ",\n".join(f"{short(k)}:{short(v)}" for k, v in rated.items()) + "\n}\n}\n")
    return fresh


# -- what the odds are made of ---------------------------------------------
def strengths_due(data_dir: Path, now: datetime) -> bool:
    """A match has begun without its odds kept, a club is new among the league phases', or a qualifying match is newly drawn."""
    held, before, known = _read(data_dir / "europe.json"), _read(data_dir / "europe_qualifying.json"), _read(data_dir / STRENGTH_PATH.name)
    rows = [row for listed in held.get("all", {}).values() for row in listed]
    drawn = [str(row[5]) for listed in before.get("matches", {}).values() for row in listed] if (data_dir / TREES_PATH.name).exists() else []
    return (data_dir / MODEL_PATH.name).exists() and (any(c not in known.get("clubs", {}) for row in rows for c in row[1:3])
                                                      or any(row[5] not in known["played"] for row in rows if len(row) > 5 and begun(row[0], now))
                                                      or any(match not in known.get("qualifying", {}) for match in drawn))


def begun(utc: str, now: datetime) -> bool:
    return datetime.fromisoformat(utc.replace("Z", "+00:00")) <= now


def update_strengths(data_dir: Path, known: World, *, now: datetime) -> int:
    """What the European pages price with: the league phases' clubs as they stand now, every match that has begun as it stood before its
    day (written once), and the qualifying's matches. 1 if anything is new."""
    made, path = _read(data_dir / MODEL_PATH.name), data_dir / STRENGTH_PATH.name
    held, before = _read(data_dir / "europe.json"), _read(path)
    if not made:
        return 0
    parts, ours, met = europe_odds.Parts.read(made), known.ours, defaultdict(list)
    for m in known.found.meetings:
        met[m.result.comp, m.result.home, m.result.away].append(m)
    key = lambda m: (m.result.day, m.result.home, m.result.away)
    paces, pace_of = europe_odds.paces(known.results, {key(m): m.gap for m in known.found.meetings})
    records = europe_odds.records(known.results)
    tomorrow, clubs, played = (now + timedelta(days=1)).date().isoformat(), {}, {}
    on_turf = lambda club, day: known.country.get(club) == "NOR" and not is_grass(club, day)
    meeting = lambda comp, home, away, utc: next((m for m in met[comp, home, away] if same_match(m.result, utc[:10])), None)

    def apart(m: rating.Meeting) -> tuple[list[float], float, bool]:
        """Both sides' strength before the match, what parts them, and whether it is on a Norwegian club's turf."""
        pair, turf = [parts.strength(c, side, m.result.day) for c, side in ((m.result.home, m.home), (m.result.away, m.away))], not m.result.neutral and on_turf(m.result.home, m.result.day)
        return pair, pair[0] - pair[1] + parts.turf * turf + sim.held_back(records[key(m)][0], parts.model), turf
    for comp, rows in held.get("all", {}).items():
        for utc, home, away, _, _, *rest in rows:
            for c in (home, away):
                if c not in clubs and ours.get(c):
                    strength = parts.strength(ours[c], known.found.side(ours[c], tomorrow), tomorrow)
                    clubs[c] = {"s": round(strength, DECIMALS), "nat": known.country.get(ours[c]), "pace": round(parts.pace * pace_of(ours[c], comp), DECIMALS),
                                **({"turf": parts.turf} if on_turf(ours[c], tomorrow) else {})}
            if not rest or not begun(utc, now):
                continue
            if rest[0] in before.get("played", {}):
                played[rest[0]] = before["played"][rest[0]]
            elif m := meeting(comp, ours.get(home), ours.get(away), utc):
                pair, gap, _ = apart(m)
                played[rest[0]] = [*(round(v, 3) for v in parts.goals(gap, 0 if m.result.neutral else 1, paces[key(m)])), *(round(v, DECIMALS) for v in pair)]
    data = {"asof": max(r.day for r in known.results if r.home_goals is not None), "model": parts.model, "clubs": clubs, "played": played}
    qualifying = {}
    if taught := _read(data_dir / TREES_PATH.name):
        ahead = []
        for comp, rows in _read(data_dir / "europe_qualifying.json").get("matches", {}).items():
            for utc, home, away, _, _, match, *_ in rows:
                if begun(utc, now) and str(match) in before.get("qualifying", {}):
                    qualifying[str(match)] = before["qualifying"][str(match)]
                elif m := meeting(f"{comp}q", str(home), str(away), utc):
                    ahead.append((str(match), m, apart(m)))
        seen = [europe_odds.columns(m, (parts.price(m.result.home, m.result.day), parts.price(m.result.away, m.result.day)), parts.line, turf, paces[key(m)], records[key(m)])
                for _, m, (_, _, turf) in ahead]
        for (match, m, (_, gap, _)), trees in zip(ahead, europe_odds.Trees(taught).odds(seen) if seen else ()):
            goals, odds = europe_odds.qualifying_odds(parts, gap, 0 if m.result.neutral else 1, paces[key(m)], trees)
            qualifying[match] = [round(v, 3) for v in (*goals, *odds)]
        data["qualifying"] = qualifying
    if data == before:
        return 0
    short = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    _write(path, "{\n" + ",\n".join(f"{short(k)}:" + ("{\n" + ",\n".join(f"{short(c)}:{short(x)}" for c, x in v.items()) + "\n}" if k in ("clubs", "played", "qualifying") else short(v)) for k, v in data.items()) + "\n}\n")
    return 1


def load_ratings(path: Path = RATINGS_PATH) -> dict[str, Any]:
    return _read(path)


def events(path: Path = RATINGS_PATH) -> list[rating.EuropeanEvent]:
    """The Norwegian clubs' European matches, for `career.replay` and `AttackDefence`."""
    held = _read(path)
    standing = held.get("standing", {})
    return [replace(rating.european_event(day, club, gap, (goals, against), (xg[0], xg[1]) if xg else None),
                    **({"standing": standing[day][0], "moved": standing[day][1].get(club, 0.0)} if day in standing else {}))
            for day, club, _, _, _, gap, goals, against, *xg in held.get("matches", [])]
