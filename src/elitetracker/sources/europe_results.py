"""Every result of Europe's top divisions and UEFA's competitions, for the ratings that hold all their clubs (`model.europe_rating`).

``data/europe_history.json``: the seasons to 2025, gathered once (`experiments/improvements/europe_history.py`).
``data/europe_results.json``: the seasons from 2026, kept current here from fotmob, one page a league.

Both: ``{"countries": {code: [league, fotmob id, "autumn" | "spring"]}, "clubs": {id: [name, country]}, "pages": {"ENG:2026": {"from": day,
"rows": [[days after it, home, away, home goals, away goals, xG or null, neutral, touches in the other side's box or null]]}}}``, a
page's name its country, or UEFA's competition, and the year the season begins in; a row's last parts are left out when there is nothing
in them. The live one also has ``asked`` (country or competition -> when), ``next`` (-> its first kick-off without a result), ``xg`` and
``touches`` (below). Ids are fotmob's, the Norwegian clubs' ours.

A page is asked for only when a match on it should be over (`due`): UEFA's competitions on the next run, a league at most every third
day, a few leagues a run. Eliteserien is not asked for: its matches are the site's own.

A league's page has no match's xG, but its table has each club's for the season so far, where fotmob has xG at all. What a club's has grown
by since the page was last read (``xg``: page -> club -> [its matches then, played, xG for, against]) is its new match's (`new_xg`).
The touches come the same way from the list of them the page links to, one request more (``touches``: page -> club -> [its matches then,
played, touches]; `new_touches`). UEFA's matches have both on their own pages here (`fill_uefa`), which PitchAPI gave.

``data/europe_ratings.json`` is what comes of them (`update_ratings`): every club's strength, and each Norwegian club's European matches
with the gap expected before them. A match's gap is written once and never again, so a result found late changes no rating backwards.
"""

from __future__ import annotations

import gzip
import json
import os
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from random import uniform
from typing import Any

from elitetracker.model import europe_odds, europe_rating as rating
from elitetracker.normalize.matches import Match, on_pitch
from elitetracker.normalize.surfaces import is_grass
from elitetracker.simulation import europe as sim
from elitetracker.sources import fotmob
from elitetracker.sources.europe import matches_of
from elitetracker.sources.europe_details import match_key
from elitetracker.sources.fotmob import FetchError

HISTORY_PATH, RESULTS_PATH, RATINGS_PATH = Path("data/europe_history.json"), Path("data/europe_results.json"), Path("data/europe_ratings.json")
MODEL_PATH, TREES_PATH = Path("data/europe_model.json"), Path("data/europe_trees.json")            # the odds' weights and the qualifying's trees, by hand
STRENGTH_PATH = Path("data/europe_strength.json")                                                 # what the pages price with
UEFA = {"clq": "10611", "cl": "42", "elq": "10613", "el": "73", "eclq": "10615", "ecl": "10216"}
OVER = timedelta(minutes=150)                  # after kick-off a result is there, extra time and all
LEAGUE_EVERY, AGAIN = timedelta(days=3), timedelta(hours=20)      # a league's page; a page whose match has no result yet (postponed)
NEW_SEASON_EVERY = timedelta(days=7)           # a finished season's page: is the next one listed?
LEAGUES_A_RUN = 6
TOUCHES_LIST, MOST_TOUCHES = "touches_in_opp_box_team", 120      # fotmob's name for the list; more in one match is two matches' or a mistake
XG_WITHIN = timedelta(days=7)                  # a Norwegian club's match is looked at again this long for its xG
XG_APART = 0.5                                 # the two clubs' tables may say this different things of one match (an older one corrected)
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
    each = {"clubs": short, "pages": page, "countries": short, "asked": short, "next": short, "xg": short, "touches": short}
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
                                     comp, tuple(xg) if xg else None, bool(neutral), tuple(touches) if touches and None not in touches else None))
    return out


# -- fotmob ----------------------------------------------------------------
def season_name(where: str, calendar: str, now: datetime) -> tuple[int, str]:
    """The season a page is asked for: the year it begins in and fotmob's name for it."""
    if calendar == "spring":
        return now.year, str(now.year)
    year = now.year if now.month >= 7 else now.year - 1
    return year, f"{year}/{year + 1}"


Totals = dict[str, tuple[int, float, float]]   # club -> matches played, xG and xG against, the season so far
Touches = dict[str, tuple[int, int]]           # club -> matches played, touches in the other sides' boxes


def fetch(league: str, season: str) -> tuple[list[dict[str, Any]], Totals, Touches]:
    """A league's matches, its clubs' xG from its table and their touches from the list its page links to."""
    time.sleep(uniform(4, 8))
    url = f"https://www.fotmob.com/leagues/{league}/matches/x?season={season}"
    props = fotmob._page_props(fotmob._download(url), url)
    fotmob._assert_season(props, season, url)
    matches = (props.get("fixtures") or {}).get("allMatches")
    if not isinstance(matches, list):
        raise FetchError(f"{url}: matches are not a list")
    link = next((stat.get("fetchAllUrl") for stat in (props.get("stats") or {}).get("teams") or [] if stat.get("name") == TOUCHES_LIST), None)
    return matches, totals(props.get("table")), fetch_touches(str(link)) if link else {}


def fetch_touches(url: str) -> Touches:
    """A failure costs the touches alone, a refusal the page too: nothing more is asked for."""
    time.sleep(uniform(4, 8))
    try:
        raw = fotmob.download_bytes(url)
        listed = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        return {str(row["TeamId"]): (int(row["MatchesPlayed"]), int(row["StatValue"])) for row in listed["TopLists"][0]["StatList"]}
    except FetchError as exc:
        if refused(exc):
            raise
        print(f"Europe's results: no touches: {exc}")
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"Europe's results: no touches: {url}: {exc!r}")
    return {}


def refused(exc: Exception) -> bool:
    return "HTTP 403" in str(exc) or "HTTP 429" in str(exc)


def totals(tables: Any) -> Totals:
    """The xG table of a league's page, nothing where it has none. A league split in two in the spring has the table from before the split
    too: a club's row with the most matches is the season so far."""
    rows = [row for table in tables or [] if (data := table.get("data") or {})
            for part in ([data] if data.get("table") else data.get("tables") or []) for row in (part.get("table") or {}).get("xg") or []]
    return {str(row["id"]): (int(row["played"]), float(row["xg"]), float(row["xgConceded"])) for row in sorted(rows, key=lambda row: row["played"])}


def new_xg(rows: list[list[Any]], now: Totals, before: dict[str, list[float]] | None) -> dict[str, list[float]]:
    """Give the matches of `rows` (`pack`'s) that came since ``before`` their xG, from what each club's total has grown by; -> the totals to
    hold. A club with one new match tells that match's, and then its opponent's other one. No ``before``: a page not read with its table yet."""
    of: dict[str, list[list[Any]]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r[0]):
        of[row[1]].append(row)
        of[row[2]].append(row)
    held = {club: [len(of[club]), played, round(xg, 2), round(against, 2)] for club, (played, xg, against) in now.items()}
    if before is None:
        return held
    grown = {}
    for club, (matches, played, xg, against) in held.items():
        then = before.get(club, [0, 0, 0.0, 0.0])
        new = of[club][then[0]:]
        if len(new) == played - then[1]:
            grown[club] = (new, xg - then[2], against - then[3])
        elif len(new) <= 3:                     # the table is behind the matches: from the same place next time
            held[club] = then
    while True:
        told: dict[int, tuple[list[Any], list[tuple[float, float]]]] = {}
        for club, (new, xg, against) in grown.items():
            if len(missing := [row for row in new if row[5] is None]) == 1:
                row = missing[0]
                mine = [(r[5] if r[1] == club else r[5][::-1]) for r in new if r is not row]
                pair = (xg - sum(m[0] for m in mine), against - sum(m[1] for m in mine))
                told.setdefault(id(row), (row, []))[1].append(pair if row[1] == club else pair[::-1])
        found = False
        for row, pairs in told.values():
            home, away = (sum(p[side] for p in pairs) / len(pairs) for side in (0, 1))
            if min(home, away) > -0.05 and home + away > 0.1 and all(abs(p[side] - v) <= XG_APART / 2 for p in pairs for side, v in ((0, home), (1, away))):
                row[5], found = (max(home, 0.0), max(away, 0.0)), True
        if not found:
            return held


def new_touches(rows: list[list[Any]], now: Touches, before: dict[str, list[int]] | None) -> dict[str, list[int]]:
    """`new_xg` for the touches. A club's total has its own side alone, so a match has both only once both clubs have told theirs: until
    then its row keeps the one that is known."""
    of: dict[str, list[tuple[list[Any], int]]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r[0]):
        of[row[1]].append((row, 0))
        of[row[2]].append((row, 1))
    held = {club: [len(of[club]), played, touches] for club, (played, touches) in now.items()}
    for club, (_, played, touches) in held.items() if before is not None else ():
        then = before.get(club, [0, 0, 0])
        new = of[club][then[0]:]
        if len(new) != played - then[1]:
            if len(new) <= 3:                   # the list is behind the matches: from the same place next time
                held[club] = then
            continue
        known = lambda row, side: row[7][side] if row[7] else None
        missing = [(row, side) for row, side in new if known(row, side) is None]
        left = touches - then[2] - sum(known(row, side) or 0 for row, side in new)
        if len(missing) == 1 and 0 <= left <= MOST_TOUCHES:
            row, side = missing[0]
            row[7] = [left if k == side else known(row, k) for k in (0, 1)]
    return held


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


def due(data: dict[str, Any], now: datetime) -> list[str]:
    """The pages to ask for in this run, UEFA's first and then the leagues left the longest."""
    at = lambda stamp: datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    never, uefa, leagues = datetime(2000, 1, 1, tzinfo=timezone.utc), [], []
    for where in (*UEFA, *data["countries"]):
        asked, coming = at(data["asked"][where]) if where in data["asked"] else never, data["next"].get(where)
        if coming is None:
            ready = now - asked >= NEW_SEASON_EVERY
        elif where in UEFA:
            ready = now >= at(coming) + OVER and (asked < at(coming) + OVER or now - asked >= AGAIN)
        else:
            ready = now >= at(coming) + OVER and now - asked >= LEAGUE_EVERY
        if ready:
            (uefa if where in UEFA else leagues).append((asked, where))
    return [where for _, where in uefa] + [where for _, where in sorted(leagues)[:LEAGUES_A_RUN]]


def update_results(path: Path = RESULTS_PATH, *, now: datetime, only: tuple[str, ...] | None = None,
                   get: Callable[[str, str], tuple[list[dict[str, Any]], Totals, Touches]] = fetch) -> int:
    """The pages that can have something new; the matches gained. `only`: these pages alone, when due (UEFA's, on the runs that wait
    for a result). Stops at a refusal (403, 429), and never raises on a failed page: it is asked again when it is next due."""
    data = _read(path)
    if not data:
        return 0
    gained = 0
    for where in [w for w in due(data, now) if only is None or w in only]:
        league, calendar = (UEFA[where], "autumn") if where in UEFA else data["countries"][where][1:]
        year, season = season_name(where, calendar, now)
        stamp = now.strftime("%Y-%m-%dT%H:%MZ")
        try:
            matches, table, touched = get(str(league), season)
            rows, names, coming = parse(matches, where in UEFA)
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"Europe's results: {where} skipped: {exc}")
            if refused(exc):
                break
            data["asked"][where] = stamp
            continue
        name, held = f"{where}:{year}", data["pages"].get(f"{where}:{year}", {"rows": []})
        if len(rows) < len(held["rows"]):       # a page cut short: the results we hold stay
            print(f"Europe's results: {where} skipped: {len(rows)} results where {len(held['rows'])} are held")
        elif rows:
            start = date.fromisoformat(held["from"]) if held["rows"] else None
            known = {((start + timedelta(days=r[0])).isoformat(), str(r[1])): [*r[5:], None, None, None] for r in held["rows"]}
            for row in rows:
                row[5], _, row[7] = known.get((row[0], row[1]), [None] * 3)[:3]
            for kind, told, found in (("xg", new_xg, table), ("touches", new_touches, touched)):
                if found and where not in UEFA:
                    grown = data.setdefault(kind, {})
                    now_held = told(rows, found, grown.get(name) if held["rows"] else {})
                    data[kind] = {page: v for page, v in grown.items() if not page.startswith(f"{where}:")} | {name: now_held}
            data["pages"][name] = pack(rows)
            gained += len(rows) - len(held["rows"])
        for club, called in names.items():
            country = where if where not in UEFA else (data["clubs"].get(club) or [None, None])[1]
            data["clubs"][club] = [called, country]
        data["asked"][where] = stamp
        data["next"][where] = coming
    if data != _read(path):
        _write(path, _text(data))
    return gained


def page_xg(data_dir: Path, match_id: str) -> list[float] | None:
    """The home side's xG and the away side's over 90 minutes, from a UEFA match's own page (`europe_details`). Its result counts as it stood
    then too, and the shots after them are extra time's and a shoot-out's."""
    shots = (_read(data_dir / "europe" / f"{match_key(match_id)}.json").get("extras") or {}).get("shots")
    return [round(sum(float(s[4] or 0) for s in shots if s[1] == side and s[0] <= 90), 3) for side in (0, 1)] if shots else None


def page_touches(data_dir: Path, match_id: str) -> list[int] | None:
    """The two sides' touches in the other's box from the same page; none for a match that went on past 90 minutes, which are in them."""
    extras = _read(data_dir / "europe" / f"{match_key(match_id)}.json").get("extras") or {}
    pair = (extras.get("stats") or {}).get("touches_opp_box")
    return [int(v) for v in pair] if pair and None not in pair and all(s[0] <= 90 for s in extras.get("shots") or ()) else None


def fill_uefa(data_dir: Path) -> int:
    """UEFA's matches here without xG get it from their own pages, and their touches, told apart by day and names; how many did."""
    path, held = data_dir / RESULTS_PATH.name, _read(data_dir / "europe.json")
    data, filled = _read(path), 0
    for comp, listed in held.get("all", {}).items() if data else ():
        page = data["pages"].get(f"{comp}:{held['season']}")
        if not page or not page["rows"]:
            continue
        start, called = date.fromisoformat(page["from"]), lambda club: (data["clubs"].get(str(club)) or [None])[0]
        lacking = {((start + timedelta(days=row[0])).isoformat(), called(row[1]), called(row[2])): row for row in page["rows"] if len(row) < 6 or not row[5]}
        for utc, home, away, goals, _, *rest in listed:
            row = lacking.get((utc[:10], *((held["names"].get(club) or [""])[0] for club in (home, away)))) if goals is not None and rest else None
            if row and (xg := page_xg(data_dir, rest[0])):
                touches = page_touches(data_dir, rest[0])
                row[5:] = [[round(v, 2) for v in xg], *([row[6] if len(row) > 6 else 0, touches] if touches else row[6:])]
                filled += 1
    if filled:
        _write(path, _text(data))
    return filled


# -- the ratings -----------------------------------------------------------
def norwegian(slices: list[tuple[int, list[Match]]], xg: dict[str, Any], touches: dict[str, Any]) -> list[rating.Result]:
    """Eliteserien's matches, the site's own."""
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
            for club, at_home in ours if (xg := page_xg(data_dir, rest[0])) else ():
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
    found: rating.Europe


def club_of(held: dict[str, Any], names: dict[str, str]) -> dict[str, str | None]:
    """A club's id in ``europe.json`` -> its id here. Both sources call a club the same."""
    called = {name: club for club, name in names.items()}
    return {club: held["clubs"].get(club) or called.get(name) for club, (name, *_) in held.get("names", {}).items()}


def same_match(r: rating.Result, day: str) -> bool:
    return abs((date.fromisoformat(r.day) - date.fromisoformat(day)).days) <= 3


def fixtures(data_dir: Path, results: list[rating.Result], names: dict[str, str]) -> list[rating.Result]:
    """UEFA's matches, the qualifying's too, that have no result here yet: still to be played, or its page not read since."""
    held, before = _read(data_dir / "europe.json"), _read(data_dir / "europe_qualifying.json")
    have, ours, out = defaultdict(list), club_of(held, names), []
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


def world(data_dir: Path, slices: list[tuple[int, list[Match]]], xg: dict[str, Any], touches: dict[str, Any]) -> World | None:
    history, live = _read(data_dir / HISTORY_PATH.name), _read(data_dir / RESULTS_PATH.name)
    if not history or not live:
        return None
    clubs = history["clubs"] | live["clubs"]
    results = sorted([*results_of(history), *results_of(live), *norwegian(slices, xg, touches)], key=lambda r: (r.day, r.home))
    country = {c: v[1] for c, v in clubs.items() if v[1]} | {c: "NOR" for r in results if r.country == "NOR" for c in (r.home, r.away)}
    names = {c: v[0] for c, v in clubs.items()} | {c: n for _, ms in slices for m in ms for c, n in ((str(m.home_id), m.home), (str(m.away_id), m.away))}
    forms = rating.league_forms(results)
    results = sorted([*results, *fixtures(data_dir, results, names)], key=lambda r: (r.day, r.home))
    return World(results, country, names, {n: v[0] for n, v in (history["countries"] | live["countries"]).items()} | {"NOR": "Eliteserien"},
                 forms, rating.europe(results, country, forms, history["coefficients"]))


def update_ratings(data_dir: Path, known: World, *, now: datetime) -> int:
    """Work every club's strength out again and add the Norwegian clubs' new European matches; how many were added."""
    results, country, names, leagues, forms, found = (getattr(known, f) for f in known.__dataclass_fields__)
    path = data_dir / RATINGS_PATH.name
    before = _read(path)
    strength = rating.strengths(results, country, forms, found)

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
            "matches": [rows[k] for k in sorted(rows)]}
    if data != before:
        short = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        _write(path, "{\n" + f'"asof":{short(data["asof"])},\n"countries":{short(data["countries"])},\n"clubs":{{\n'
               + ",\n".join(f"{short(c)}:{short(v)}" for c, v in data["clubs"].items()) + '\n},\n"matches":[\n'
               + ",\n".join(short(r) for r in data["matches"]) + "\n]\n}\n")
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
    parts, ours, met = europe_odds.Parts.read(made), club_of(held, known.names), defaultdict(list)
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
    return [rating.european_event(day, club, gap, (goals, against), (xg[0], xg[1]) if xg else None)
            for day, club, _, _, _, gap, goals, against, *xg in _read(path).get("matches", [])]
