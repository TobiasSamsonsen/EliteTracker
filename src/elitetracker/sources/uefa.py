"""UEFA's ranking of the associations: Norway's place on it, which decides which Eliteserien places lead into Europe
(see `pipeline._europe_by_rank`), and the whole list for the Europe page (``data/uefa.json``, `europe_coefficient.py`).

UEFA's coefficient API needs no key. `seasonYear` is the year a European
season ends in, and its ranking decides the access list two seasons on --
which is the one the Eliteserien season of that same year feeds.

``{"season": 2027, "updated": UEFA's own time, "associations": {"NOR": {name, rank, total, clubs, left, points, seasons}}, "history":
{"2015": [rank, points]}}``: ``clubs`` how many it has had in Europe this season and ``left`` how many are still in, ``points`` what they
have together this season, ``seasons`` the five that count, the oldest first. ``history`` is Norway's alone: its rank after each
season and what that season gave. ``clubs``: UEFA's ranking of the clubs, the first of it first, ``[name, association, rank, total,
seasons, other names]``, the last only for a club in this season's league phases, which our own matches are found by.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from elitetracker.sources.fotmob import FetchError, _download

UEFA_PATH = Path("data/uefa.json")
SEASONS = 5
_URL = (
    "https://comp.uefa.com/v2/coefficients?coefficientRange=OVERALL"
    "&coefficientType=MEN_ASSOCIATION&language=EN&page=1&pagesize=60&seasonYear={season}"
)
_CLUBS_URL = _URL.replace("MEN_ASSOCIATION", "MEN_CLUB").replace("pagesize=60", "pagesize=500")


def association_rank(payload: dict[str, Any], country: str = "NOR") -> int:
    """The association's position in one coefficients payload."""
    try:
        for entry in payload["data"]["members"]:
            if entry["member"]["countryCode"] == country:
                return int(entry["overallRanking"]["position"])
    except (KeyError, TypeError, ValueError) as exc:
        raise FetchError(f"unexpected UEFA coefficients payload: {exc!r}") from exc
    raise FetchError(f"{country} missing from the UEFA coefficients payload")


def _fetch(url: str) -> dict[str, Any]:
    try:
        return json.loads(_download(url))
    except json.JSONDecodeError as exc:
        raise FetchError(f"{url} did not return JSON") from exc


@functools.cache
def fetch_coefficients(season: int) -> dict[str, Any]:
    """One season's ranking, asked for once a run: the rank and the page's list are the same file most of the year."""
    return _fetch(_URL.format(season=season))


def fetch_clubs(season: int) -> dict[str, Any]:
    return _fetch(_CLUBS_URL.format(season=season))


def fetch_rank(season: int, country: str = "NOR") -> int:
    return association_rank(fetch_coefficients(season), country)


def associations(payload: dict[str, Any], season: int) -> dict[str, dict[str, Any]]:
    """Every association of one payload, the first of the ranking first."""
    out = {}
    try:
        for entry in sorted(payload["data"]["members"], key=lambda e: e["overallRanking"]["position"]):
            by_year = {row["seasonYear"]: row for row in entry["seasonRankings"]}
            now, overall = by_year.get(season, {}), entry["overallRanking"]
            out[entry["member"]["countryCode"]] = {
                "name": entry["member"]["displayName"], "rank": int(overall["position"]), "total": float(overall["totalPoints"]),
                "clubs": now.get("numberOfTeams", 0), "left": now.get("numberOfTeamsStillInPlaying", 0), "points": float(now.get("totalPointsWithBonus", 0)),
                "seasons": [float(by_year.get(year, {}).get("totalPoints", 0)) for year in range(season - SEASONS + 1, season + 1)]}
    except (KeyError, TypeError, ValueError) as exc:
        raise FetchError(f"unexpected UEFA coefficients payload: {exc!r}") from exc
    if len(out) < 50 or "NOR" not in out:
        raise FetchError(f"UEFA's ranking has {len(out)} associations")
    return out


def clubs(payload: dict[str, Any], season: int) -> list[list[Any]]:
    """Every club of one payload, the first of the ranking first."""
    out = []
    try:
        for entry in sorted(payload["data"]["members"], key=lambda e: e["overallRanking"]["position"]):
            by_year = {row["seasonYear"]: row for row in entry["seasonRankings"]}
            club, overall = entry["member"], entry["overallRanking"]
            others = [club[k] for k in ("internationalName", "displayOfficialName") if club.get(k)] if by_year.get(season, {}).get("numberOfMatches") else []
            out.append([club["displayName"], club["countryCode"], int(overall["position"]), float(overall["totalPoints"]),
                        [float(by_year.get(year, {}).get("totalPoints", 0)) for year in range(season - SEASONS + 1, season + 1)], others])
    except (KeyError, TypeError, ValueError) as exc:
        raise FetchError(f"unexpected UEFA club coefficients payload: {exc!r}") from exc
    if len(out) < 300 or not any(row[1] == "NOR" for row in out):
        raise FetchError(f"UEFA's ranking has {len(out)} clubs")
    return out


def load_coefficients(path: Path = UEFA_PATH) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def update_coefficients(path: Path, season: int, *, fetch: Callable[[int], dict[str, Any]] = fetch_coefficients,
                        fetch_clubs: Callable[[int], dict[str, Any]] = fetch_clubs) -> int:
    """Store the two rankings of the European season that ends in `season`; 1 when it has changed. UEFA's own time alone is no change."""
    held = load_coefficients(path) or {}
    payload = fetch(season)
    listed = associations(payload, season)
    ranked = clubs(fetch_clubs(season), season)
    norway = listed["NOR"]
    history = {**held.get("history", {}), str(season): [norway["rank"], norway["seasons"][-1]]}
    if held.get("season") == season and held["associations"] == listed and held["history"] == history and held.get("clubs") == ranked:
        return 0
    data = {"season": season, "updated": payload["data"].get("lastUpdateDate"), "associations": listed, "history": dict(sorted(history.items()))}
    short = lambda v: json.dumps(v, ensure_ascii=False)
    rows = ",\n".join(f"  {short(code)}: {short(row)}" for code, row in listed.items())
    each = ",\n".join(f"  {short(row)}" for row in ranked)
    path.write_text(f'{{\n "season": {season},\n "updated": {short(data["updated"])},\n "associations": {{\n{rows}\n }},\n "history": {short(data["history"])},\n "clubs": [\n{each}\n ]\n}}\n',
                    encoding="utf-8", newline="\n")
    return 1
