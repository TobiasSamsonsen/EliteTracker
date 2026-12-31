"""UEFA's qualifying rounds (``data/europe_qualifying.json``), display only: PitchAPI has none, so fotmob's lists are read.

One page per competition (three in all), and only from July to the middle of September, until the last tie is settled: at the
06 and 18 UTC checks, which find the draws, and for a competition with a Norwegian club's match just over at a few fixed
minutes after kick-off (`PROBES`). The other clubs' results wait for the next page asked for.

``{"season": 2026, "checked": ..., "clubs": [our clubs' ids], "names": {fotmob id: [name, crest]}, "matches": {"cl": [[utc, home, away,
home goals, away goals, match id, round, end, out], ...], "el": ..., "ecl": ...}}``: the ids are fotmob's, which our clubs have
on the site too; ``crest`` its file's name in `CREST_DIR` (`fetch_crests` gets those missing); ``round`` q1, q2, q3 or qpo (the play-offs); the goals count extra time; ``end`` "aet" or "pen", else null;
``out`` the club a shoot-out knocked out, else null.
"""

from __future__ import annotations

import io
import json
import os
import random
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from elitetracker.simulation import europe as sim
from elitetracker.sources import fotmob
from elitetracker.sources.europe import european_season
from elitetracker.sources.europe_details import CREST_DIR, crest_key
from elitetracker.sources.fotmob import FetchError

QUALIFYING_PATH = Path("data/europe_qualifying.json")
LEAGUES = {"cl": 10611, "el": 10613, "ecl": 10615}
ROUNDS = {"1": "q1", "2": "q2", "3": "q3", "final": "qpo"}
ORDER = tuple(ROUNDS.values())
FALLS = {"cl": "el", "el": "ecl"}            # where a club knocked out goes on; out of the Conference League's it is out
_ENDS = {"AET": "aet", "Pen": "pen"}
PROBES = (115, 135, 165, *range(225, 721, 60))   # minutes after kick-off a page is asked for, for a result of ours
CRESTS_PER_RUN = 15                              # a minute and a half; a summer's 81 to 130 new clubs take about four days
PROBE_ROOM = 10                                  # and for how long each of them is due
CREST_URL = "https://images.fotmob.com/image_resources/logo/teamlogo/{}.png"


def load_qualifying(path: Path = QUALIFYING_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"season": None, "checked": None, "clubs": [], "names": {}, "matches": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _at(utc: str) -> datetime:
    return datetime.fromisoformat(utc.replace("Z", "+00:00"))


def fetch_page(comp: str, season: str) -> list[dict[str, Any]]:
    """One competition's qualifying matches as fotmob lists them (none yet: empty)."""
    url = f"https://www.fotmob.com/leagues/{LEAGUES[comp]}/matches/x?season={season}"
    props = fotmob._page_props(fotmob._download(url), url)
    fotmob._assert_season(props, season, url)
    matches = (props.get("fixtures") or {}).get("allMatches") or []
    if not isinstance(matches, list):
        raise FetchError(f"{url}: qualifying matches are not a list")
    return matches


def parse_page(raw: list[dict[str, Any]]) -> tuple[list[list[Any]], dict[str, str]]:
    """The matches as rows, a score only once it is final, and the clubs' names. A pairing called off and a side that is not
    a club yet (the winner of a tie still open) are left out."""
    rows, names = [], {}
    for m in raw:
        status, round_ = m.get("status") or {}, ROUNDS.get(str(m.get("round")))
        sides = [(str(m[side].get("id") or ""), str(m[side].get("name") or "")) for side in ("home", "away")]
        if status.get("cancelled") or not status.get("utcTime") or round_ is None:
            continue
        if any(not club.isdigit() or club == "0" or name.lower().startswith(("winner", "loser", "tbd")) for club, name in sides):
            continue
        score = [int(part) for part in str(status.get("scoreStr") or "").split("-")] if status.get("finished") else [None, None]
        if len(score) != 2:
            continue
        out = m.get("eliminatedTeamId")
        rows.append([status["utcTime"], sides[0][0], sides[1][0], *score, str(m["id"]), round_,
                     _ENDS.get((status.get("reason") or {}).get("short")) if status.get("finished") else None, str(out) if out else None])
        names.update(sides)
    return sorted(rows, key=lambda r: (r[0], r[5])), names


def ties(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Every tie of the season, in the order they were begun: `simulation.europe._tie` with its ``comp``, ``round`` and ``end``."""
    pairs: dict[tuple, list[dict[str, Any]]] = {}
    for comp, rows in data["matches"].items():
        for row in rows:
            leg = dict(zip(("utc", "home", "away", "hg", "ag", "id", "round", "end", "out"), row))
            pairs.setdefault((comp, leg["round"], frozenset(row[1:3])), []).append(leg)
    found = []
    for (comp, round_, _), legs in pairs.items():
        tie = sim._tie(sorted(legs, key=lambda leg: leg["utc"])) | {"comp": comp, "round": round_}
        if len(legs) == 1:                                     # the second leg is not listed yet, or never was
            tie["winner"] = None
        if out := next((leg["out"] for leg in legs if leg["out"]), None):
            tie["winner"] = next(club for club in tie["clubs"] if club != out)
        tie["end"] = tie["legs"][-1]["end"]
        found.append(tie)
    return sorted(found, key=lambda t: (t["legs"][0]["utc"], t["legs"][0]["id"]))


def standing(club: str, listed: list[dict[str, Any]]) -> dict[str, Any] | None:
    """What one club's qualifying has come to, from every tie of the season: its competition now (one knocked out goes on in the
    next one down), and the tie it is in, the draw it waits for, or the round it went out in."""
    mine = [tie for tie in listed if club in tie["clubs"]]
    if not mine:
        return None
    last = mine[-1]
    comp, round_ = last["comp"], last["round"]
    if last["winner"] is None:
        return {"comp": comp, "now": "tie", "stage": round_}
    if last["winner"] == club:
        return {"comp": comp, "now": "draw", "stage": "league" if round_ == ORDER[-1] else ORDER[ORDER.index(round_) + 1]}
    return {"comp": FALLS[comp], "now": "down", "stage": None, "from": comp} if comp in FALLS else {"comp": comp, "now": "out", "stage": round_}


def finished(data: dict[str, Any]) -> bool:
    """Every competition's play-offs are drawn and every tie is settled."""
    listed = ties(data)
    return bool(listed) and all(t["winner"] is not None for t in listed) and {t["comp"] for t in listed if t["round"] == ORDER[-1]} == set(LEAGUES)


def in_season(now: datetime) -> bool:
    return now.month in (7, 8) or (now.month == 9 and now.day <= 15)


def _ours_open(data: dict[str, Any]) -> list[tuple[str, datetime]]:
    return [(comp, _at(r[0])) for comp, rows in data["matches"].items() for r in rows if r[3] is None and set(r[1:3]) & set(data["clubs"])]


def open_kickoffs(data: dict[str, Any]) -> list[datetime]:
    """The kick-offs of our clubs' matches without a result, which a refresh is booked for."""
    return sorted(at for _, at in _ours_open(data))


def _due(data: dict[str, Any], now: datetime) -> set[str]:
    since = lambda at: (now - at).total_seconds() / 60
    return {comp for comp, at in _ours_open(data) if any(p <= since(at) < p + PROBE_ROOM for p in PROBES)}


def update_qualifying(path: Path = QUALIFYING_PATH, *, ours: Iterable[str] = (), now: datetime | None = None, fixture_check: bool = False,
                      known: dict[str, str] | None = None, fetch: Callable[[str, str], list[dict[str, Any]]] = fetch_page,
                      wait: Callable[[], None] = lambda: time.sleep(random.uniform(4, 8))) -> int:
    """Read the lists that are due (the module docstring says when), else ask nothing. A page that fails or lists nothing keeps
    what is stored, and a refusal (403, 429) ends the round. `known`: a club's name -> PitchAPI's id, for the crests held already
    (the two write the names alike). Returns the number of matches that are new or changed; never
    raises on a failed page."""
    now = now or datetime.now(timezone.utc)
    if not in_season(now):
        return 0
    year, data = european_season(now), load_qualifying(path)
    new = data["season"] != year
    if new:
        data = {"season": year, "checked": None, "clubs": [], "names": {}, "matches": {}}
    elif finished(data):
        return 0
    asked = list(LEAGUES) if fixture_check else [comp for comp in LEAGUES if comp in _due(data, now)]
    matches, names = dict(data["matches"]), dict(data["names"])
    for n, comp in enumerate(asked):
        if n:
            wait()
        try:
            rows, called = parse_page(fetch(comp, f"{year}/{year + 1}"))
            had, has = (sum(r[3] is not None for r in listed) for listed in (matches.get(comp, []), rows))
            if had - 1 > has:
                raise FetchError(f"page refused, {has} results where {had} are stored")
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"::warning::Europe: {comp} qualifying skipped: {exc}")
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                break
            continue
        if rows:
            matches[comp] = rows
            names.update({c: [name, names[c][1] if c in names else crest_key((known or {}).get(name) or f"fotmob/{c}")] for c, name in called.items()})
    before = {json.dumps(r) for rows in data["matches"].values() for r in rows}
    if not matches or (matches == data["matches"] and not new):
        return 0                                    # nothing to write: a commit for the time alone would deploy the site
    held = {club for rows in matches.values() for r in rows for club in r[1:3]}
    data = {"season": year, "checked": now.strftime("%Y-%m-%dT%H:%MZ"), "clubs": sorted((set(data["clubs"]) | set(map(str, ours))) & held),
            "names": {c: names[c] for c in sorted(held, key=int)}, "matches": {comp: matches[comp] for comp in LEAGUES if comp in matches}}
    temp = path.with_suffix(".tmp")
    temp.write_text(_text(data), encoding="utf-8", newline="\n")
    os.replace(temp, path)
    return sum(json.dumps(r) not in before for rows in matches.values() for r in rows) or 1


def _text(data: dict[str, Any]) -> str:
    """A match and a club on a line each."""
    short = lambda v: json.dumps(v, ensure_ascii=False)
    lists = ",\n".join(f'  "{comp}": [\n' + ",\n".join("   " + short(r) for r in rows) + "\n  ]" for comp, rows in data["matches"].items())
    return (f'{{\n "season": {data["season"]},\n "checked": {short(data["checked"])},\n "clubs": {short(data["clubs"])},\n "names": {{\n'
            + ",\n".join(f"  {short(c)}: {short(name)}" for c, name in data["names"].items()) + f'\n }},\n "matches": {{\n{lists}\n }}\n}}\n')


# ---------- crests ------------------------------------------------------------------------------------

def missing_crests(data: dict[str, Any], folder: Path = CREST_DIR) -> dict[str, Path]:
    """The foreign clubs without a crest file yet: club -> the file to write."""
    return {club: path for club, (_, key) in data["names"].items() if club not in data["clubs"] and not (path := folder / f"{key}.webp").exists()}


def _image(club: str) -> bytes:
    return fotmob.download_bytes(CREST_URL.format(club))


def save_crest(club: str, path: Path, fetch: Callable[[str], bytes] = _image) -> None:
    """One crest at PitchAPI's size and format (150 px, WebP)."""
    from PIL import Image

    image = Image.open(io.BytesIO(fetch(club))).convert("RGBA")
    image.thumbnail((150, 150))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "WEBP", quality=85, method=6)


def fetch_crests(data: dict[str, Any], folder: Path = CREST_DIR, *, limit: int | None = CRESTS_PER_RUN,
                 fetch: Callable[[str], bytes] = _image, wait: Callable[[], None] = lambda: time.sleep(random.uniform(4, 8))) -> int:
    """The crests missing, one image at a time, `limit` at most, in any
    order, so that one fotmob lacks does not hold up the rest. A refusal (403, 429) ends the round; never raises on a failed image."""
    written, missing = 0, list(missing_crests(data, folder).items())
    random.shuffle(missing)
    for index, (club, path) in enumerate(missing[:limit]):
        if index:
            wait()
        try:
            save_crest(club, path, fetch)
            written += 1
        except (FetchError, OSError) as exc:                    # Pillow's error for what is no image is an OSError
            print(f"Europe: no crest for {club}: {exc}", flush=True)
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                break
    return written
