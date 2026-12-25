"""The part of a data file one page reads, as a file of its own.

The season's files are cut the way they are built (every lineup of the season, every scored match since
2015), and a page showing one match or one club used to fetch them whole: 740 KB compressed for a match,
of which it drew about 60. Each slice here has the shape of the file it is cut from, so the frontend
reads both alike, and the whole files stay for the tools that go through all of it.

    match/<season>/<id>.json    one match's lineups and extras (lineups-*, match-extras-*)
    styles-<season>.json        the clubs' play styles (match-extras-*)
    lineups-<season>-brief.json who played where and how long, without each player's match figures
    exciting-<season>.json      the season's match ratings, with their rank among all (exciting-matches)
    club/<club id>.json         a club's rows of exciting-matches and performance (its History tab)
    h2h/<club id>.json          a club's meetings with every other (h2h)
    careers-recent.json         every club's rating since the current season began (careers)

`split_report` is the same idea for the season report, done where the reports are written
(build_site._build_view): what only a few tools read goes to more/<report name>.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

# What-if's re-rating and the season so far by club: two thirds of a report, read by What if, the scenario
# popup and nothing else (and, for the history, by the page's backdrop: see `backdrop_rows`).
REPORT_MORE = ("rerate", "history")
# rewind-backdrop.js's BACKDROP.cut: a place counts as open to a club at this chance or more.
BACKDROP_CUT = 0.005

_SEASON = re.compile(r"-(\d{4})\.json$")


def backdrop_rows(history: dict[str, Any] | None) -> list[list[int]] | None:
    """The page backdrop's height field: per club, in finishing order, how many of the season's snapshots
    kept each place open (rewind-backdrop.js `backdropRows` does the same from a whole history)."""
    teams = (history or {}).get("teams") or []
    if not teams or not teams[0].get("positions"):
        return None
    ordered = sorted(teams, key=lambda team: sum(p * (place + 1) for place, p in enumerate(team["positions"][-1])))
    return [[sum(snapshot[place] >= BACKDROP_CUT for snapshot in team["positions"]) for place in range(len(team["positions"][0]))]
            for team in ordered]


def split_report(reports: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """A view's report without `REPORT_MORE` (the backdrop's few numbers in their place), and those parts."""
    lite, more = {}, {}
    for slug, report in reports.items():
        lite[slug] = {key: value for key, value in report.items() if key not in REPORT_MORE}
        rows = backdrop_rows(report.get("history"))
        if rows:
            lite[slug]["backdrop"] = rows
        more[slug] = {key: report[key] for key in REPORT_MORE if key in report}
    return lite, more


def _styles(extras: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in extras.items() if key != "matches"}


def _match(match_id: str, extras: dict[str, Any] | None, lineups: dict[str, Any] | None) -> dict[str, Any] | None:
    found = {"extras": ((extras or {}).get("matches") or {}).get(match_id), "lineups": ((lineups or {}).get("matches") or {}).get(match_id)}
    return found if any(found.values()) else None


def _brief_lineups(lineups: dict[str, Any]) -> dict[str, Any]:
    """Without `s`, a player's figures in the match: the club page counts minutes and places, not passes."""
    def row(player: list[Any]) -> list[Any]:
        return [{key: value for key, value in cell.items() if key != "s"} if isinstance(cell, dict) else cell for cell in player]

    def side(team: Any) -> Any:
        if not isinstance(team, dict):
            return team
        return {key: [row(player) if isinstance(player, list) else player for player in value] if isinstance(value, list) else value
                for key, value in team.items()}

    return {**lineups, "matches": {match_id: {key: side(team) for key, team in match.items()}
                                   for match_id, match in lineups["matches"].items()}}


def _exciting_rows(exciting: dict[str, Any], keep: Callable[[list[Any]], bool], columns: int | None = None) -> dict[str, Any]:
    """Some of exciting-matches' rows, with `n` (how many there are in all) and `ranks`, each row's place
    in the whole list (0 the best): the file is sorted by score, so its position says it."""
    kept = [(rank, row) for rank, row in enumerate(exciting["matches"]) if keep(row)]
    return {"leagues": exciting["leagues"], "teams": exciting["teams"], "n": len(exciting["matches"]),
            "ranks": [rank for rank, _ in kept], "matches": [row[:columns] if columns else row for _, row in kept]}


# What the match cards and a match page read of a row: ids, score and the goal order (matches.js, match.js).
_SEASON_COLUMNS = {0, 1, 5, 6, 9, 22}


def _season_exciting(exciting: dict[str, Any], season: int) -> dict[str, Any]:
    sliced = _exciting_rows(exciting, lambda row: row[2] == season)
    sliced["matches"] = [[value if at in _SEASON_COLUMNS else 0 for at, value in enumerate(row)] for row in sliced["matches"]]
    return {**sliced, "leagues": [], "teams": {}}


def _club(club: str, exciting: dict[str, Any], performance: dict[str, Any]) -> dict[str, Any]:
    return {"exciting": _exciting_rows(exciting, lambda row: club in (str(row[5]), str(row[6])), columns=22),
            "performance": {**performance, "matches": [row for row in performance["matches"] if club in (str(row[3]), str(row[4]))]}}


def _h2h(club: str, h2h: dict[str, Any]) -> dict[str, Any]:
    return {"names": h2h["names"], "matches": {key: rows for key, rows in h2h["matches"].items() if club in key.split("\t")}}


def _recent_careers(careers: dict[str, Any], since: str) -> dict[str, Any]:
    """The ratings since the current season began, and the one before it (what its first match moved)."""
    teams = []
    for team in careers["teams"]:
        points = team.get("points") or []
        first = next((i for i, point in enumerate(points) if point[0] >= since), len(points))
        teams.append({"team_id": team["team_id"], "team": team["team"], "current_rating": team.get("current_rating"),
                      "points": points[max(0, first - 1):]})
    return {**careers, "teams": teams, "recent": since}


def _season_start(report: dict[str, Any]) -> str:
    return min((row["matchdays"][0]["date"] for row in (part["league"] for part in report.values()) if row.get("matchdays")),
               default=f"{next(iter(report.values()))['league']['season']}-01-01")


def slice_payload(name: str, whole: Callable[[str], Any]) -> Any | None:
    """The slice called `name`, cut from the files `whole` reads by name; None when it is no slice's name
    or its file is not there."""
    if name == "careers-recent.json":
        careers, report = whole("careers.json"), whole("report.json")
        return _recent_careers(careers, _season_start(report)) if careers and report else None
    if found := re.fullmatch(r"styles-(\d{4})\.json", name):
        extras = whole(f"match-extras-{found[1]}.json")
        return _styles(extras) if extras else None
    if found := re.fullmatch(r"lineups-(\d{4})-brief\.json", name):
        lineups = whole(f"lineups-{found[1]}.json")
        return _brief_lineups(lineups) if lineups else None
    if found := re.fullmatch(r"exciting-(\d{4})\.json", name):
        exciting = whole("exciting-matches.json")
        return _season_exciting(exciting, int(found[1])) if exciting else None
    if found := re.fullmatch(r"club/([a-z0-9-]+)\.json", name):
        exciting, performance = whole("exciting-matches.json"), whole("performance.json")
        return _club(found[1], exciting, performance) if exciting and performance else None
    if found := re.fullmatch(r"h2h/([a-z0-9-]+)\.json", name):
        h2h = whole("h2h.json")
        return _h2h(found[1], h2h) if h2h else None
    if found := re.fullmatch(r"match/(\d{4})/([a-z0-9]+)\.json", name):
        return _match(found[2], whole(f"match-extras-{found[1]}.json"), whole(f"lineups-{found[1]}.json"))
    return None


def slice_names(data: Path, whole: Callable[[str], Any]) -> Iterator[str]:
    """Every slice the files in `data` have something for."""
    if (data / "careers.json").exists() and (data / "report.json").exists():
        yield "careers-recent.json"
    seasons = {int(found[1]) for prefix in ("match-extras", "lineups") for path in data.glob(f"{prefix}-????.json") if (found := _SEASON.search(path.name))}
    for season in sorted(seasons):
        extras, lineups = whole(f"match-extras-{season}.json"), whole(f"lineups-{season}.json")
        if extras:
            yield f"styles-{season}.json"
        if lineups:
            yield f"lineups-{season}-brief.json"
        for match_id in sorted({*((extras or {}).get("matches") or {}), *((lineups or {}).get("matches") or {})}):
            yield f"match/{season}/{match_id}.json"
    if exciting := whole("exciting-matches.json"):
        for season in sorted({row[2] for row in exciting["matches"]}):
            yield f"exciting-{season}.json"
        if whole("performance.json"):
            for club in sorted({str(row[at]) for row in exciting["matches"] for at in (5, 6)}):
                yield f"club/{club}.json"
    if h2h := whole("h2h.json"):
        for club in sorted({club for key in h2h["matches"] for club in key.split("\t")}):
            yield f"h2h/{club}.json"


def write_slices(data: Path) -> int:
    """Cut every slice from the whole files in `data` (which hold the site's own ids already); returns how many."""
    kept: dict[str, Any] = {}

    def whole(name: str) -> Any:
        if name not in kept:
            path = data / name
            kept[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        return kept[name]

    count = 0
    for name in slice_names(data, whole):
        payload = slice_payload(name, whole)
        if payload is None:
            continue
        path = data / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        count += 1
    return count
