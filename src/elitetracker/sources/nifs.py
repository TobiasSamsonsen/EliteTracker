"""Attendance and stadium capacity from NIFS (api.nifs.no), for the crowd part of
the excitement scoring (display only).

`data/raw/nifs_crowds.json` was backfilled once for 2015-2026
(`experiments/improvements/fetch_nifs_crowds.py`); `update_crowds` keeps the
current season up to date from `refresh`. It asks only when a played match has
no attendance stored (or a blank one from the last week, which NIFS may still
fill), and then one season match list per league, which carries every match's
attendance and stadium; a stadium new to the file costs one match detail for
its capacity. NIFS is an API: about a second between requests, a stop at the
first 403 or 429.
"""
from __future__ import annotations

import json
import random
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from elitetracker.normalize.matches import Match

BASE = "https://api.nifs.no/"
TOURNAMENTS = {"eliteserien": 5, "obosligaen": 6}
CROWDS_FILE = "nifs_crowds.json"
RETRY_BLANK_DAYS = 7


class NifsBlocked(Exception):
    pass


def get(path: str) -> Any:
    time.sleep(random.uniform(0.8, 1.2))
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise NifsBlocked(f"HTTP {e.code} on {path}") from e
        raise


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    return "".join(c for c in s if c.isalnum())


def enet(team: dict) -> set[str]:
    return {str(x) for x in ((team.get("externalIds") or {}).get("enetpulse") or [])}


def pair_listing(listing: list[dict], matches: list[Match]) -> dict[str, dict]:
    """Our match id -> NIFS match, by kickoff date and both clubs' enetpulse ids (our club ids),
    falling back to the date and the clubs' names."""
    by_ids: dict[tuple[str, str, str], dict] = {}
    by_names: dict[tuple[str, str, str], dict] = {}
    for nm in listing:
        day = (nm.get("timestamp") or "")[:10]
        for h in enet(nm["homeTeam"]) or {""}:
            for a in enet(nm["awayTeam"]) or {""}:
                by_ids[(day, h, a)] = nm
        by_names[(day, norm(nm["homeTeam"]["name"]), norm(nm["awayTeam"]["name"]))] = nm
    out = {}
    for m in matches:
        home_id = str(m.home_id or "")
        away_id = str(m.away_id or "")
        nm = by_ids.get((m.date, home_id, away_id)) or by_names.get((m.date, norm(m.home), norm(m.away)))
        if nm is not None:
            out[m.match_id] = nm
    return out


def _pending(data: dict, matches: list[Match], today: date) -> list[Match]:
    stored = data.get("matches") or {}
    recent = (today - timedelta(days=RETRY_BLANK_DAYS)).isoformat()
    return [m for m in matches if m.played and (m.match_id not in stored
                                                or (stored[m.match_id][0] is None and m.date >= recent))]


def update_crowds(by_league: dict[str, list[Match]], season: int, path: Path, *,
                  fetch: Callable[[str], Any] = get, today: date | None = None) -> int:
    """Store attendance for the season's played matches that lack it; returns how many gained one."""
    data = (json.loads(path.read_text(encoding="utf-8")) if path.exists()
            else {"matches": {}, "stadiums": {}, "unmatched": [], "seasons": []})
    today = today or date.today()
    stage_ids = data.setdefault("stage_ids", {})
    gained = 0
    changed = False
    for league, matches in by_league.items():
        tid = TOURNAMENTS.get(league)
        todo = _pending(data, matches, today) if tid else []
        if not todo:
            continue
        key = f"{league}-{season}"
        if key not in stage_ids:
            stages = [s for s in fetch(f"tournaments/{tid}/stages/")
                      if s.get("yearStart") == season and "kval" not in (s.get("fullName") or "").lower()]
            if not stages:
                continue
            stage_ids[key] = stages[0]["id"]
            changed = True
        listing = fetch(f"stages/{stage_ids[key]}/matches/")
        paired = pair_listing(listing, todo)
        for m in todo:
            nm = paired.get(m.match_id)
            if nm is None:
                continue
            stadium = nm.get("stadium") or {}
            sid = str(stadium["id"]) if stadium.get("id") is not None else None
            att = nm.get("attendance") if isinstance(nm.get("attendance"), int) and nm["attendance"] > 0 else None
            before = (data["matches"].get(m.match_id) or [None])[0]
            data["matches"][m.match_id] = [att, sid]
            changed = True
            gained += int(att is not None and before is None)
            if sid:
                entry = data["stadiums"].setdefault(sid, {"name": stadium.get("name"), "seasons": {}})
                if str(season) not in entry["seasons"]:
                    st = fetch(f"matches/{nm['id']}/").get("stadium") or {}
                    entry["seasons"][str(season)] = [st.get("capacity"), st.get("sittingCapacity"),
                                                     st.get("attendanceRecord")]
        if key not in data.setdefault("seasons", []):
            data["seasons"].append(key)
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
                       encoding="utf-8", newline="\n")
        tmp.replace(path)
    return gained
