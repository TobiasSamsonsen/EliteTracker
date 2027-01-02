"""The figures the Explore tools' pages arrive with, in their own HTML (`/utforsk/<slug>/`).

The tools draw everything in the browser, so their pages used to hold a heading and a line. Each
gets the figures its tool is about, read from the files the tool reads, so the two agree. The luck,
the best matches and the chances through the season come from files built beside the route pages:
`add_tool_figures` is the build's last step, over pages `pages.build_pages` has written. (The
referees and the play-off have theirs from pages.py.) Before a season's first match, the tools built on
played matches show the last season's, with its year on them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from elitetracker import static_html as sh

TOP, BEST_SEASON, BEST_EVER = 0.03, 5, 15   # a chance worth a row; the best matches of the season and of all
RATED_CLUBS = 50
END = "</article><!-- /static -->"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _club(name: str) -> str:
    return f'<a href="/klubb/{sh.club_slug(sh.short_name(name))}/">{sh.esc(sh.short_name(name))}</a>'


def _rows(heads: list[tuple[str, str]], rows: Iterable[tuple[str, list[str]]], numbered: bool = True) -> str:
    """A table of (first cell as HTML, the figures); "" without rows."""
    body = [f'<tr>{f"<td>{place}</td>" if numbered else ""}<th scope="row">{name}</th>{"".join(f"<td>{cell}</td>" for cell in cells)}</tr>'
            for place, (name, cells) in enumerate(rows, 1)]
    if not body:
        return ""
    return sh.figures([("#", "#"), *heads], body) if numbered else sh.figures(heads, body, "static-table--named")


def _signed(value: float) -> str:
    return f"{value:+.1f}".replace("-", "−")


def _begun(body: dict[str, Any]) -> bool:
    return any(row.get("played") for row in body["table"])


def _bands(body: dict[str, Any]) -> tuple[list[int], int | None, int | None]:
    """The last place of each goal at the top, the last safe place, and the first that goes straight down."""
    half, bands = len(body["table"]) / 2, body["league"].get("bands") or []
    top = sorted({band["last"] for band in bands if band["first"] <= half and band["tone"] != "playoff"})
    low = [band["first"] for band in bands if band["first"] > half]
    down = [band["first"] for band in bands if band["first"] > half and band["tone"] == "relegation"]
    return top, min(low) - 1 if low else None, min(down) if down else None


def attack(body: dict[str, Any]) -> str:
    rows = sorted((r for r in body["table"] if r.get("attack") is not None and r.get("defence") is not None),
                  key=lambda r: r["defence"] - r["attack"])
    return sh.card("Forventede mål per kamp mot et snittlag", "Expected goals a match against an average side", _rows(
        [("Lag", "Team"), ("Scorer", "Scores"), ("Slipper inn", "Concedes")],
        ((_club(r["team"]), [f"{r['attack']:.2f}", f"{r['defence']:.2f}"]) for r in rows)))


def runin(body: dict[str, Any], following: dict[str, Any] | None) -> str:
    """What each club has left, the hardest first; between seasons, the first five matches of the next."""
    source, count = (body, None) if body.get("fixtures") else (following or {}, 5)
    games: dict[str, list[tuple[str, float]]] = {}
    for match in sh.in_order(source.get("fixtures") or []):
        if match.get("home_win") is None:
            continue
        for side, other, sign in (("home", "away", "h"), ("away", "home", "b")):
            games.setdefault(match[side], []).append((f"{sh.short_name(match[other])} ({sign})", 3 * match[f"{side}_win"] + match["draw"]))
    listed = []
    for team, own in games.items():
        own = own[:count]
        listed.append((sum(points for _, points in own) / len(own), team, own))
    rows = [(f'{_club(team)}<small>{sh.esc(", ".join(name for name, _ in own[:5]))}</small>', [str(len(own)), f"{mean:.1f}"])
            for mean, team, own in sorted(listed, key=lambda one: (one[0], one[1]))]
    if not rows:
        return ""
    season = source["league"]["season"]
    title = (f"De fem første kampene i {season}", f"The first five matches of {season}") if count else ("Kampene som gjenstår", "The matches left")
    return sh.card(*title, _rows([("Lag, tyngst program først", "Team, hardest run first"), ("Kamper", "Matches"), ("Ventet poeng per kamp", "Expected points a match")], rows))


def points(body: dict[str, Any], careers: dict[str, Any] | None) -> str:
    """The points each place has taken, season by season, for the places this season's table counts."""
    top, safe, _ = _bands(body)
    slug, season, over = body["league"]["slug"], body["league"]["season"], not (body["model"].get("matches_remaining") or 0)
    places = [*top, *([safe] if safe else [])]
    seasons: dict[int, dict[int, int]] = {}
    for team in (careers or {}).get("teams") or []:
        for one in team.get("seasons") or []:
            if one["league"] == slug and one["played"] and (one["season"] < season or over and one["season"] == season):
                seasons.setdefault(one["season"], {})[one["position"]] = one["points"]
    rows = [f'<tr><th scope="row">{year}</th>{"".join(f"<td>{took[place]}</td>" for place in places)}</tr>'
            for year, took in sorted(seasons.items(), reverse=True) if len(took) == len(body["table"])]
    heads = [("Sesong", "Season")] + [(f"{place}. plass", f"No. {place}") for place in places]
    return sh.card("Poengene hver plass har krevd", "The points each place has taken", sh.figures(heads, rows, "static-table--named")) if rows and places else ""


def whatif(body: dict[str, Any]) -> str:
    """How little decides the places that matter."""
    if not _begun(body):
        return ""
    rows = {row["position"]: row for row in body["table"]}
    _, safe, down = _bands(body)
    edges = [(1, "Gull", "Title"), (safe, "Trygg plass", "Safe place"), ((down or 0) - 1, "Unna direkte nedrykk", "Clear of the drop")]
    tiles = []
    for place, no, en in edges:
        over, under = rows.get(place), rows.get((place or 0) + 1)
        no, en = f"{no} {body['league']['season']}", f"{en} {body['league']['season']}"
        if over and under:
            gap = over["points"] - under["points"]
            note = sh.bi(f"{gap} poeng skiller", f"{gap} {'point' if gap == 1 else 'points'} between them") if gap else sh.bi("likt på poeng", "level on points")
            tiles.append((no, en, f"{sh.esc(sh.short_name(over['team']))} {over['points']}, {sh.esc(sh.short_name(under['team']))} {under['points']}<small>{note}</small>"))
    done = [m for m in body.get("results") or [] if sh.played(m)]
    if done:
        close = sum(abs(m["home_goals"] - m["away_goals"]) <= 1 for m in done)
        tiles.append(("Uavgjort eller avgjort med ett mål", "Drawn, or won by one goal", f"{close}<small>{sh.bi(f'av {len(done)} kamper', f'of {len(done)} matches')}</small>"))
    return sh.facts(tiles)


def _checkpoints(body: dict[str, Any], timeline: dict[str, Any] | None) -> list[tuple[str, dict[str, list[float]]]]:
    """(date, club -> its chance of each place) before the season, a third and two thirds of the way, and now."""
    days = {day: {str(row[0]): row[3] for row in leagues[body["league"]["slug"]]}
            for day, leagues in ((timeline or {}).get("dates") or {}).items() if leagues.get(body["league"]["slug"])}
    played = body["league"].get("matchdays") or []
    if not days or not played or not _begun(body):
        return []
    total = played[-1]["matches_played"] + (body["model"].get("matches_remaining") or 0)
    wanted = [next((day["date"] for day in played if day["matches_played"] >= share * total), None) for share in (1 / 3, 2 / 3)]
    found = [min(days), *(day for day in wanted if day in days), max(days)]
    return [(day, days[day]) for day in dict.fromkeys(found)]


def _date_heads(points_in_time: list[tuple[str, Any]]) -> list[tuple[str, str]]:
    heads = [("Før start", "Before")]
    for day, _ in points_in_time[1:]:
        number, month = int(day[8:]), int(day[5:7]) - 1
        heads.append((f"{number}.\u00a0{sh.MONTHS[month][:3]}", f"{number}\u00a0{sh.MONTHS_EN[month][:3]}"))
    return heads


def races(body: dict[str, Any], timeline: dict[str, Any] | None) -> str:
    """The title and the drop, as chances through the season."""
    at = _checkpoints(body, timeline)
    _, _, down = _bands(body)
    out = ""
    year = body["league"]["season"]
    for no, en, first, last in ((f"Sjansen for gull gjennom {year}-sesongen", f"The chance of the title through the {year} season", 1, 1),
                                (f"Sjansen for direkte nedrykk i {year}", f"The chance of going straight down in {year}", down, len(body["table"]))):
        if not at or not first:
            continue
        chances = [(row["team"], [sum(clubs.get(str(row["team_id"]), [])[first - 1:last]) for _, clubs in at]) for row in body["table"]]
        rows = sorted((one for one in chances if max(one[1]) >= TOP), key=lambda one: ([-p for p in reversed(one[1])], one[0]))
        out += sh.card(no, en, _rows([("Lag", "Team"), *_date_heads(at)], ((_club(team), [sh.percent(p).replace(" ", "\u00a0") for p in own]) for team, own in rows), numbered=False))
    return out


def mountain(body: dict[str, Any], timeline: dict[str, Any] | None) -> str:
    """The place each club could expect, through the season."""
    at = _checkpoints(body, timeline)
    mean = lambda chances: f"{sum(place * p for place, p in enumerate(chances, 1)):.1f}"  # noqa: E731
    rows = [(_club(row["team"]), [mean(clubs[str(row["team_id"])]) if str(row["team_id"]) in clubs else "–" for _, clubs in at])
            for row in sorted(body["table"], key=lambda row: row["position"])]
    year = body["league"]["season"]
    return sh.card(f"Ventet sluttplass gjennom {year}-sesongen", f"The expected finish through the {year} season", _rows([("Lag", "Team"), *_date_heads(at)], rows, numbered=False)) if at else ""


def luck(review: dict[str, Any] | None, slug: str) -> str:
    """review.py's copy of the Luck table's sums."""
    rows = ((((review or {}).get("leagues") or {}).get(slug) or {}).get("luck") or {}).get("table", {}).get("rows") or []
    if not any(row["xpts"] for row in rows):
        return ""
    year = review["season"]
    return sh.card(f"Poengene i {year} mot det sjansene pleier å gi", f"The points of {year} against what the chances usually give", _rows(
        [("Lag", "Team"), ("Poeng", "Points"), ("Ventet", "Expected"), ("Flaks", "Luck")],
        ((_club(row["team"]), [str(row["pts"]), f"{row['usual']:.1f}", f"<b>{_signed(row['diff'])}</b>"]) for row in rows)))


def best(data: dict[str, Any] | None, season: int) -> str:
    """The highest match values, of the season and since 2015. The file is in that order, best first."""
    matches, teams, leagues = (data or {}).get("matches") or [], (data or {}).get("teams") or {}, (data or {}).get("leagues") or []

    def listed(rows: list[list[Any]]) -> str:
        name = lambda tid: sh.short_name(teams.get(str(tid), str(tid)))  # noqa: E731
        where = lambda row: sh.LEAGUE_NAMES.get(leagues[row[3]], leagues[row[3]])  # noqa: E731
        return _rows([("Kamp", "Match")], (
            (f'<a href="/kamp/{row[2]}/{sh.esc(row[0])}/">{sh.esc(name(row[5]))} {row[7]}–{row[8]} {sh.esc(name(row[6]))}</a>'
             f'<small>{sh.bi(f"{where(row)}, {sh.day(row[1])}", f"{where(row)}, {sh.day_en(row[1])}")}</small>', []) for row in rows))

    return (sh.card(f"De beste kampene i {season}", f"The best matches of {season}", listed([row for row in matches if row[2] == season][:BEST_SEASON]))
            + sh.card("De beste kampene siden 2015", "The best matches since 2015", listed(matches[:BEST_EVER])))


def ratings(rated: dict[str, Any] | None, words: sh.Words) -> str:
    """Europe's best clubs, and its leagues by the average of all their clubs beside that of their five best (`ratedData`, explore-ratings.js)."""
    if not rated:
        return ""
    by_land: dict[str, list[int]] = {}
    for _, land, rating, _, _, *two in rated["clubs"]:
        by_land.setdefault((land, *two), []).append(rating)
    named = lambda first, second: f"{first} <small>{second}</small>"  # noqa: E731
    land = lambda key: sh.bi(*words(f"country.{key}"))  # noqa: E731
    clubs = _rows([words("ratings.club"), words("ratings.rating")], (
        (named(_club(name) if ours else sh.esc(name), land(key)), [f"<b>{rating}</b>"]) for name, key, rating, ours, *_ in rated["clubs"][:RATED_CLUBS]))
    leagues = _rows([words("ratings.league"), words("ratings.col.mean"), words("ratings.col.top")], (
        (named(land(key), sh.esc(name)), [f"<b>{mean}</b>", f"{sum(own[:5]) / len(own[:5]):.0f}"]) for key, name, mean, _, _, *two in rated["leagues"] for own in [by_land[key, *two]]))
    ours = [f'<tr><td>{place}</td><th scope="row">{_club(club[0])}</th><td><b>{club[2]}</b></td></tr>' for place, club in enumerate(rated["clubs"], 1) if club[3]]
    norway = sh.figures([("Nr. i Europa", "No. in Europe"), words("ratings.club"), words("ratings.rating")], ours) if ours else ""
    return sh.card("De beste klubbene", "The best clubs", clubs) + sh.card("De norske klubbene i Europa", "The Norwegian clubs in Europe", norway) + sh.card("Ligaene", "The leagues", leagues)


def review(body: dict[str, Any]) -> str:
    """The season in figures."""
    season, done = body["league"]["season"], [m for m in sh.in_order(body.get("results") or []) if sh.played(m)]
    if not done:
        return ""
    goals = sum(m["home_goals"] + m["away_goals"] for m in done)
    homes, draws, aways = (sum(sh.outcome_of(m) == i for m in done) for i in range(3))
    wide = max(done, key=lambda m: (abs(m["home_goals"] - m["away_goals"]), m["home_goals"] + m["away_goals"]))
    many = max(done, key=lambda m: m["home_goals"] + m["away_goals"])
    fact = lambda m: sh.match_fact(m, season, sh.day(m["date"]), sh.day_en(m["date"]))  # noqa: E731
    return sh.facts([
        (f"Mål i {season}", f"Goals in {season}", f"{goals}<small>{sh.bi(f'{goals / len(done):.1f} per kamp', f'{goals / len(done):.1f} a match')}</small>"),
        ("Hjemme, uavgjort, borte", "Home, draw, away", f"{homes}–{draws}–{aways}"),
        ("Største seier", "Biggest win", fact(wide)), ("Flest mål i en kamp", "Most goals in a match", fact(many)),
    ]) + sh.card(f"Tabell {season}", f"Table {season}", sh.table(body))


def tool_figures(data_dir: Path) -> dict[str, str]:
    """Explore item -> its figures as HTML, for Eliteserien's current season. The site's words stand beside its data."""
    from elitetracker.pages import site_words

    body = _load(data_dir / "report.json")["eliteserien"]
    season = body["league"]["season"]
    told = body if _begun(body) else (_load(data_dir / f"report-{season - 1}.json") or {}).get("eliteserien") or body
    year = told["league"]["season"]
    timeline = _load(data_dir / f"timeline-{year}.json")
    return {
        "mountain": mountain(told, timeline),
        "attack": attack(body),
        "luck": luck(_load(data_dir / f"review-{year}.json"), "eliteserien"),
        "races": races(told, timeline),
        "whatif": whatif(told),
        "runin": runin(body, (_load(data_dir / f"report-{season + 1}.json") or {}).get("eliteserien")),
        "points": points(body, _load(data_dir / "careers.json")),
        "best": best(_load(data_dir / "exciting-matches.json"), year),
        "ratings": ratings(_load(data_dir / "europe-ratings.json"), site_words(data_dir.parent)),
        "review": review(told),
    }


def add_tool_figures(site_dir: Path, data_dir: Path) -> int:
    """Put each tool's figures into its page, for the pages `build_pages` has just written; returns how many got some."""
    from elitetracker.pages import EXPLORE, live_links

    pages = {item: page for item, slug in EXPLORE.items() if (page := site_dir / "utforsk" / slug / "index.html").exists()}
    if not pages:
        return 0
    added = 0
    for item, block in tool_figures(data_dir).items():
        if not block or item not in pages:
            continue
        known = {href for href in set(re.findall(r'href="(/[^"]*)"', block)) if (site_dir / href.strip("/") / "index.html").exists()}
        page = pages[item].read_text(encoding="utf-8")
        if page.count(END) != 1:
            raise ValueError(f"{pages[item]}: expected one static block")
        pages[item].write_text(page.replace(END, live_links(block, known) + END), encoding="utf-8")
        added += 1
    return added
