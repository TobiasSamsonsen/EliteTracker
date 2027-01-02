"""Static entry pages for the site's routes, written next to `public/index.html`.

The app folds every view into one document, so a crawler or a link unfurler
used to meet one page with one title. Each route below gets its own copy of
`index.html` with its own title, description, canonical address and social
card, plus a `<meta name="et-route">` that tells `app.js` which club, tool or
division to open (the address's query still wins), and its own words and
figures in the HTML (static_html.py, between the `static` markers): the table,
the odds and the links are there before any script has run.

    /obos-ligaen/          the second division's front page
    /klubb/<slug>/         one club, for every club in the current season
    /tabell/, /kamper/     the table and the matches; OBOS-ligaen's under them, /tabell/obos-ligaen/
    /utforsk/<slug>/       one of the Explore tools (its figures: tool_figures.py)
    /dommer/<slug>/        one referee, for every referee with REF_PAGE_FROM Eliteserien matches
    /predict/              the prediction game
    /kamp/<season>/<id>/   one match, for every match of the last season, this one and the next
    /terminliste/          the fixture lists: Eliteserien, /obos-ligaen/, and /<club>/
    /<division>/<season>/runde-<n>/   one round, for the same seasons as the matches

The fixture lists and the rounds are pages of their own: the app adds its
header and draws nothing else there (the view `page` in app.js).

Each page has a picture of its own for a chat or a feed (share_cards.py, `og/`);
last season's matches and rounds use the front page's.

`sitemap.xml` lists all of them, a played match with its own date and the rest
with the newest matchday. Every page (`index.html` too) gets a grouped directory
of links between the `route-links` markers inside the footer's collapsed
`<details>` nav, without the matches and rounds, which the fixture lists link to.
Pages also carry JSON-LD (SportsTeam, SportsEvent, BreadcrumbList).
`SHORT_NAMES`, `club_slug` and `EXPLORE` mirror `app.js` (`SHORT_NAMES`,
`clubSlug`, `EXPLORE_SLUGS`), and `REF_PAGE_FROM` the rule in
`explore-referees-data.js` (`refereePageNames`); the tests compare them.
"""

from __future__ import annotations

import functools
import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from elitetracker import static_html as sh
from elitetracker.europe_view import COMPS
from elitetracker.model.excitement import CROWDS_PATH
from elitetracker.public_ids import match_public_id
from elitetracker.share_cards import ShareCards
from elitetracker.static_html import LEAGUE_NAMES, SHORT_NAMES, club_slug, day, short_name  # noqa: F401 - SHORT_NAMES for the tests

SITE = "https://elitetracker.no"
REVIEW_SEASON = 2026   # the season the review tool tells, whatever season is on show; REVIEW_SEASON in shared.js
VENUES_PATH = CROWDS_PATH.parent.parent / "venues.json"

# Explore item -> (path slug, i18n id): the Norwegian title and description come
# from i18n.js, so the page and the app say the same words.
EXPLORE = {
    "mountain": "sesongfjellet",
    "attack": "angrep-mot-forsvar",
    "luck": "flakstabellen",
    "referees": "dommere",
    "races": "kapplopene",
    "whatif": "hva-om",
    "runin": "restprogrammet",
    "points": "poengkrav",
    "playoff": "nedrykkskvalik",
    "best": "beste-kamper",
    "ratings": "europas-klubber",
    "review": "sesongoppsummering",
}

VIEWS = {
    "table": "tabell",
    "grid": "sluttabell",
    "ladder": "stige",
    "matches": "kamper",
    "compare": "sammenlign",
    "europe": "europa",
}


def norwegian_copy(i18n_source: str, key: str) -> str:
    """One Norwegian string out of `public/i18n/no.js` (the words every page has)."""
    table = i18n_source.split("\n  no: {", 1)[1] if "\n  no: {" in i18n_source else i18n_source
    found = re.search(rf"'{re.escape(key)}':\s*'((?:[^'\\]|\\.)*)'", table)
    if not found:
        raise KeyError(key)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), found[1])
    return text.replace("\\'", "'")


def site_words(site_dir: Path) -> sh.Words:
    """The app's own words by key, in both languages: the core set and the tools'."""
    lists = {lang: "\n".join(file.read_text(encoding="utf-8") for name in (f"{lang}.js", f"{lang}-tools.js") if (file := site_dir / "i18n" / name).exists())
             for lang in ("no", "en")}

    def words(key: str, **values: Any) -> tuple[str, str]:
        no, en = (norwegian_copy(lists[lang], key) for lang in ("no", "en"))
        for name, value in values.items():
            no, en = no.replace(f"{{{name}}}", str(value)), en.replace(f"{{{name}}}", str(value))
        return no, en

    return words


def _europe_page(site_dir: Path, data_dir: Path) -> dict[str, Any] | None:
    """/europa/'s own words and figures (`static_html.europe_page`), said with the app's words; None before the season's files exist."""
    path = data_dir / "europe.json"
    if not path.exists():
        return None
    europe = json.loads(path.read_text(encoding="utf-8"))
    if not europe["clubs"]:
        return None
    comps = [json.loads(file.read_text(encoding="utf-8")) for comp in COMPS if (file := data_dir / f"europe-{comp}.json").exists()]
    return sh.europe_page(europe, comps, site_words(site_dir))


def _europe_pages(site_dir: Path, data_dir: Path) -> list[tuple[str, dict[str, Any]]]:
    """A page per competition, and one per European match of a Norwegian club. The other clubs' matches have none: the app shows them."""
    load = lambda name: json.loads(file.read_text(encoding="utf-8")) if (file := data_dir / name).exists() else None  # noqa: E731
    europe = load("europe.json")
    if not europe:
        return []
    words, home, hub = site_words(site_dir), ("/", "EliteTracker"), (f"/{VIEWS['europe']}/", "Europa")
    pages = []
    for comp in COMPS:
        path, name = sh.europe_path(comp), words(f"europe.{comp}")[0]
        pages.append((path, sh.europe_comp_page(comp, europe, load(f"europe-{comp}.json"), words) | {
            "card": {"kind": "page", "title": name, "line": "Tabell, kamper og odds"}, "route": {"view": "europe", "comp": comp},
            "jsonld": [breadcrumbs([home, hub, (path, name)])]}))
    for row in europe["matches"]:
        match = load(f"europe-match/{row.get('id')}.json")
        if not match:
            continue
        path, comp = sh.europe_match_path(match["id"]), match["comp"].removesuffix("q")
        page = sh.europe_match_page(match, words)
        event = _event_ld({"match_id": match["id"], "date": match["date"], "time": match.get("time"), "home": match["home"]["name"], "away": match["away"]["name"],
                           "home_id": match["home"].get("id")}, path, page["description"])
        trail = breadcrumbs([home, hub, (sh.europe_path(comp), words(f"europe.{comp}")[0]), (path, page["card"]["home"][1] + "–" + page["card"]["away"][1])])
        pages.append((path, page | {"route": {"view": "europe", "match": match["id"], "comp": comp}, "jsonld": [node for node in (event, trail) if node]}))
    return pages


FORMER_SEASONS = 5   # seasons in the two divisions since 2015 that give a club which has left them a page


def _former_pages(data_dir: Path, report: dict[str, Any], earlier: dict[str, Any] | None) -> list[tuple[str, dict[str, Any]]]:
    """A page per club that is in neither division now: one that left last winter, whose address search engines know, or one with a history here."""
    path = data_dir / "careers.json"
    if not path.exists():
        return []
    here = {row["team"] for body in report.values() for row in body["table"]}
    left = {row["team"] for body in (earlier or {}).values() for row in body["table"]}
    pages = []
    for team in json.loads(path.read_text(encoding="utf-8")).get("teams", []):
        seasons = team.get("seasons") or []
        if team["team"] in here or not seasons or (team["team"] not in left and len(seasons) < FORMER_SEASONS):
            continue
        name, last = short_name(team["team"]), max(seasons, key=lambda one: one["season"])
        address = f"/klubb/{club_slug(name)}/"
        top = sum(one["league"] == "eliteserien" for one in seasons)
        description = (f"{name} ble nummer {last['position']} i {last['league_name']} {last['season']}, med {last['points']} poeng. "
                       f"{len(seasons)} {'sesong' if len(seasons) == 1 else 'sesonger'} i de to øverste divisjonene siden 2015{f', {top} av dem i Eliteserien' if top else ''}: plass, poeng og rating.")
        matches = [m for body in (earlier or {}).values() for m in body.get("results") or [] if team["team"] in (m["home"], m["away"])]
        season = next(iter(earlier.values()))["league"]["season"] if earlier else last["season"]
        pages.append((address, {
            "title": f"{name}: sesonger, plasseringer og rating — EliteTracker", "description": description,
            "card": {"kind": "page", "title": name, "line": f"{last['league_name']} {last['season']}: {last['position']}. plass"},
            "route": {"view": "team", "team": name}, "lastmod": (team.get("points") or [[None]])[-1][0],
            "block": sh.former_block(team, name, description, sh.in_order(matches)[-10:], season),
            "jsonld": [{"@type": "SportsTeam", "name": name, "sport": "Soccer", "url": f"{SITE}{address}"}, breadcrumbs([("/", "EliteTracker"), (address, name)])]}))
    return sorted(pages, key=lambda page: _nb_sort_key(page[1]["route"]["team"]))


def _number(value: float, digits: int = 0) -> str:
    return f"{value:.{digits}f}"


def _replace_once(template: str, pattern: str, replacement: str, what: str) -> str:
    """Substitute the one place `pattern` matches; fail loudly if the template
    changed so far that it matches none (or several)."""
    result, count = re.subn(pattern, lambda _m: replacement, template, flags=re.DOTALL)
    if count != 1:
        raise ValueError(f"index.html: expected one {what}, found {count}")
    return result


STATIC = r"<!-- static -->.*?<!-- /static -->"
LINKS = re.compile(r"<!-- route-links -->.*?<!-- /route-links -->", re.DOTALL)


def with_links(page: str, links_html: str) -> str:
    """`page` with its footer link block replaced; a template without the
    markers (the tests' minimal one) is left as it is."""
    block = f"<!-- route-links -->{links_html}<!-- /route-links -->"
    return LINKS.sub(lambda _: block, page, count=1)


_NB_ORDER = str.maketrans({"æ": "{", "ø": "|", "å": "}"})


def _nb_sort_key(name: str) -> str:
    """Sort clubs the Norwegian way (æ < ø < å after z)."""
    return name.casefold().translate(_NB_ORDER)


def links_block(groups: list[dict[str, Any]]) -> str:
    """Grouped directory columns for the footer `<details>` nav."""
    esc = html.escape
    parts: list[str] = []
    for group in groups:
        items = group.get("items") or []
        if not items:
            continue
        title_text = esc(group["title"])
        title_i18n = f' data-i18n="{esc(group["title_i18n"], quote=True)}"' if group.get("title_i18n") else ""
        if group.get("href"):
            heading = f'<h3 class="footer__group-title"><a href="{esc(group["href"], quote=True)}"{title_i18n}>{title_text}</a></h3>'
        else:
            heading = f'<h3 class="footer__group-title"{title_i18n}>{title_text}</h3>'
        list_cls = "footer__list footer__list--clubs" if group.get("clubs") else "footer__list"
        li_html = "".join(
            f'<li><a href="{esc(item[0], quote=True)}"'
            + (f' data-i18n="{esc(item[2], quote=True)}"' if len(item) > 2 and item[2] else "")
            + f'>{esc(item[1])}</a></li>'
            for item in items
        )
        parts.append(f'<section class="footer__group">{heading}<ul class="{list_cls}">{li_html}</ul></section>')
    return '<div class="footer__groups">' + "".join(parts) + "</div>" if parts else ""


def with_block(page: str, block: str) -> str:
    """`page` with `block` as the content it arrives with."""
    return _replace_once(page, STATIC, f'<!-- static --><article class="static" id="static">{block}</article><!-- /static -->', "static block")


def breadcrumbs(trail: list[tuple[str, str]]) -> dict[str, Any]:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": f"{SITE}{path}"}
        for i, (path, name) in enumerate(trail)]}


def render_page(template: str, *, path: str, title: str, description: str, route: dict[str, str],
                block: str, jsonld: list[dict[str, Any]] | None = None, image: str | None = None) -> str:
    """`template` (index.html) with one route's head and its own HTML (`block`, from static_html.py);
    `image` is its picture's address on the site."""
    esc = html.escape
    page = _replace_once(template, r"<title>.*?</title>", f"<title>{esc(title)}</title>", "<title>")
    page = _replace_once(
        page, r'<meta name="description" content="[^"]*">',
        f'<meta name="description" content="{esc(description, quote=True)}">', "meta description")
    page = _replace_once(
        page, r'<meta property="og:title" content="[^"]*">',
        f'<meta property="og:title" content="{esc(title, quote=True)}">', "og:title")
    page = _replace_once(
        page, r'<meta property="og:description" content="[^"]*">',
        f'<meta property="og:description" content="{esc(description, quote=True)}">', "og:description")
    if image:
        page = _replace_once(
            page, r'<meta property="og:image" content="[^"]*">',
            f'<meta property="og:image" content="{SITE}{esc(image, quote=True)}">', "og:image")
    page = with_block(page, block)
    head_extra = (
        f'<link rel="canonical" href="{SITE}{path}">\n'
        f'<meta property="og:url" content="{SITE}{path}">\n'
        f'<meta name="twitter:title" content="{esc(title, quote=True)}">\n'
        f'<meta name="twitter:description" content="{esc(description, quote=True)}">\n'
    )
    # Above the head's scripts: they read which view the page opens on (index.html).
    route_meta = f"<meta name=\"et-route\" content='{html.escape(json.dumps(route, ensure_ascii=False), quote=True)}'>\n"
    page = page.replace('<meta name="description"', route_meta + '<meta name="description"', 1)
    if jsonld:
        graph = json.dumps({"@context": "https://schema.org", "@graph": jsonld}, ensure_ascii=False)
        head_extra += '<script type="application/ld+json">' + graph.replace("</", "<\\/") + "</script>\n"
    return _replace_once(page, r"</head>", head_extra + "</head>", "</head>")


def _over(body: dict[str, Any]) -> bool:
    """Whether a season is played out: from then on its pages say how it went, not what the chances are."""
    left = (body.get("model") or {}).get("matches_remaining")
    return left == 0 and any(row.get("played") for row in body["table"])


def _named(names: list[str]) -> str:
    return names[0] if len(names) < 2 else f"{', '.join(names[:-1])} og {names[-1]}"


def _sure(body: dict[str, Any], key: str) -> list[str]:
    """The clubs with a chance of 1 at `key` in a season that is over, in the table's order (a play-off still to come is no 1)."""
    return [short_name(row["team"]) for row in sorted(body["table"], key=lambda row: row["position"]) if (row.get(key) or 0) >= 0.9999]


def _playoff_result(body: dict[str, Any]) -> tuple[str, str, bool, str] | None:
    """The tie for the last Eliteserien place once it is played: Eliteserien's club, OBOS-ligaen's, whether
    the first stayed up, and the score over the legs from its side ("" when level: penalties)."""
    po = body.get("relegation_playoff") or {}
    pairs = po.get("pairs") or []
    if not _over(body) or len(pairs) != 1 or pairs[0].get("p") != 1 or pairs[0].get("stay") not in (0, 1):
        return None
    top, bottom = pairs[0]["top"], pairs[0]["bottom"]
    legs = [m for m in po.get("matches") or [] if {m.get("home"), m.get("away")} == {top, bottom} and m.get("home_goals") is not None]
    own = sum(m["home_goals"] if m["home"] == top else m["away_goals"] for m in legs)
    other = sum(m["away_goals"] if m["home"] == top else m["home_goals"] for m in legs)
    teams = po.get("teams") or {}
    name = lambda tid: short_name(teams.get(tid, tid))  # noqa: E731
    return name(top), name(bottom), bool(pairs[0]["stay"]), f"{own}–{other}" if own != other else ""


def _moves(report: dict[str, Any], following: dict[str, Any] | None) -> tuple[str, str] | None:
    """Who went up from and down out of OBOS-ligaen, once it is over: a search description, and the same with the
    play-off for the page. "Hvem rykker opp fra OBOS-ligaen" is what most readers ask (docs/analytics.md)."""
    body = report.get("obosligaen")
    if not body or not _over(body):
        return None
    up, down = _sure(body, "promotion_probability"), _sure(body, "relegation_probability")
    if not up or not down:
        return None
    text = f"{_named(up)} rykket opp fra OBOS-ligaen {body['league']['season']}. {_named(down)} rykket ned"
    teams = lambda r: {row["team"] for one in r.values() for row in one["table"]}  # noqa: E731
    new = sorted((short_name(t) for t in teams({"o": following["obosligaen"]}) - teams(report)), key=_nb_sort_key) if following and following.get("obosligaen") else []
    text += f", og {_named(new)} kommer opp fra 2. divisjon." if new else "."
    tie = _playoff_result(body)
    if not tie:
        return text, text
    top, bottom, stayed, score = tie
    how = f" ({score} sammenlagt)" if score else ""
    return text, text + (f" {top} beholdt plassen i Eliteserien i kvaliken mot {bottom}{how}." if stayed
                         else f" {bottom} vant kvaliken mot {top}.")


def _podium(body: dict[str, Any]) -> str:
    """`Bodø/Glimt vant Eliteserien 2026 med 74 poeng, foran Viking (71) og Rosenborg (54).`"""
    first, *rest = sorted(body["table"], key=lambda row: row["position"])[:3]
    others = [f"{short_name(row['team'])} ({row['points']})" for row in rest]
    behind = f", foran {_named(others)}" if others else ""
    return f"{short_name(first['team'])} vant {body['league']['name']} {body['league']['season']} med {first['points']} poeng{behind}."


def _next_match(row: dict[str, Any], *bodies: dict[str, Any] | None) -> str:
    """`Tromsø–Viking 13. mars kl. 14:00`: the club's next fixture in the first of `bodies` with one, else ""."""
    tid = str(row.get("team_id"))
    for body in bodies:
        for match in sh.in_order((body or {}).get("fixtures") or []):
            if tid in (str(match.get("home_id")), str(match.get("away_id"))):
                at = f" kl. {match['time']}" if match.get("time") else ""
                return f"{short_name(match['home'])}–{short_name(match['away'])} {day(match['date']).rsplit(' ', 1)[0]}{at}"
    return ""


def _club_copy(row: dict[str, Any], body: dict[str, Any], league_name: str, after: dict[str, Any] | None = None) -> tuple[str, str]:
    """Title and description for one club's page, in Norwegian. `after`: the next season's division with the club in it."""
    season = body["league"]["season"]
    team = short_name(row["team"])
    elo = _number(row["rating"])
    played_out = not (body.get("model") or {}).get("matches_remaining")
    if _over(body) and row.get("points") is not None:
        coming = _next_match(row, after)
        title = f"{team}: {'neste kamp' if coming else 'kamper'}, tabell og rating — EliteTracker"
        ended = f"vant {league_name} {season}" if row["position"] == 1 else f"ble nummer {row['position']} i {league_name} {season}"
        description = (f"{team} {ended} med {row['points']} poeng." + (f" Neste kamp: {coming}." if coming else "")
                       + f" Rating {elo} og odds for hver kamp.")
        return title, description
    if played_out:
        title = f"{team} {season}: rating, kampodds og sesongen i tall"
        description = (f"Hvor god er {team} egentlig? Styrkerating, odds for hver kamp og hele "
                       f"sesongen i {league_name} {season}, sammenlignet med resten av ligaen.")
        return title, description
    top = row["position_probabilities"][0]
    chance = _number(100 * top, 1)
    expected = _number(sum((i + 1) * p for i, p in enumerate(row["position_probabilities"])), 1)
    what = "gullsjanse" if body["league"]["slug"] == "eliteserien" else "sjanse for førsteplass"
    title = f"{team} {season}: {chance} % {what}, rating {elo}"
    description = (f"{team} i {league_name} {season}: tabell, {chance} % {what}, forventet sluttplass {expected} "
                   f"og rating {elo}. Kampodds, kommende kamper og sesonghistorikk.")
    return title, description


def _club_items(row: dict[str, Any], body: dict[str, Any], league_name: str) -> list[str]:
    """A club's place, points and chances in plain words."""
    season = body["league"]["season"]
    slug = body["league"]["slug"]
    team = short_name(row["team"])
    elo = _number(row["rating"])
    items: list[str] = []
    if row.get("played") == 0:   # no place before the first match: the table's order is the alphabet's
        items.append(f"{league_name} {season}: ingen kamper spilt ennå, rating {elo}")
    elif row.get("points") is not None and row.get("played") is not None:
        gd = row.get("goal_difference")
        gd_str = f", målforskjell {'+' if gd > 0 else ''}{gd}" if gd is not None else ""
        items.append(f"{row['position']}. plass i {league_name} {season}: {row['points']} poeng ({row['played']} kamper{gd_str}), rating {elo}")
    else:
        items.append(f"{row['position']}. plass i {league_name} {season}, rating {elo}")

    remaining = (body.get("model") or {}).get("matches_remaining") or 0
    if remaining > 0 and row.get("position_probabilities"):
        parts: list[str] = []
        if slug == "eliteserien":
            parts.append(f"{_number(100 * row['position_probabilities'][0], 1)} % gullsjanse")
        elif row.get("promotion_probability") is not None:
            parts.append(f"{_number(100 * row['promotion_probability'], 1)} % opprykkssjanse")
        else:
            parts.append(f"{_number(100 * row['position_probabilities'][0], 1)} % sjanse for førsteplass")
        if row.get("relegation_probability") is not None:
            parts.append(f"{_number(100 * row['relegation_probability'], 1)} % nedrykkssjanse")
        items.append(f"{team}: " + ", ".join(parts))

    return items


def _playoff_items(body: dict[str, Any]) -> list[str]:
    """The lines on `/utforsk/nedrykkskvalik/`: play-off matches and top pairings."""
    po = body.get("relegation_playoff") or {}
    teams = po.get("teams") or {}
    name = lambda s: short_name(teams.get(s, s))  # noqa: E731
    items: list[str] = []
    for m in po.get("matches") or []:
        home, away = name(m.get("home", "")), name(m.get("away", ""))
        lead = f"{day(m['date'])}: " if m.get("date") else ""
        if m.get("home_goals") is not None and m.get("away_goals") is not None:
            items.append(f"Kvalikkamp {lead}{home} {m['home_goals']}–{m['away_goals']} {away}")
        else:
            items.append(f"Kommende kvalikkamp {lead}{home}–{away}")
    pairs = [] if _playoff_result(body) else sorted(po.get("pairs") or [], key=lambda p: p.get("p", 0), reverse=True)
    for pair in pairs[:6]:
        top, bottom = name(pair.get("top", "")), name(pair.get("bottom", ""))
        p = _number(100 * pair.get("p", 0), 1)
        stay = _number(100 * pair.get("stay", 0), 1)
        items.append(f"{top}–{bottom} ({p} % sjanse for oppgjør, {top} holder plassen i {stay} %)")
    return items


def _referee_items(data_dir: Path, body: dict[str, Any]) -> list[str]:
    """The Dommere page's text for a crawler: the appointments known now, then every referee of the
    season with matches and cards per match (plain counts, Eliteserien). `referees.json` rows are
    [match_id, date, season, league_idx, ref_idx, ..., home_yellow, away_yellow, home_red, away_red, ...]."""
    path = data_dir / "referees.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    names = data.get("referees") or []
    season = body["league"]["season"]
    items: list[str] = []
    fixtures = {str(f.get("match_id")): f for f in body.get("fixtures") or []}
    for match_id, referee in (data.get("upcoming") or {}).items():
        fixture = fixtures.get(str(match_id))
        if fixture:
            items.append(f"Dommeroppsett {short_name(fixture['home'])}–{short_name(fixture['away'])} "
                         f"({day(fixture['date'])}): {referee}")
    stats: dict[str, list[int]] = {}   # name -> [matches, cards, first season, last season]
    for row in data.get("matches") or []:
        if row[3] != 0:
            continue
        one = stats.setdefault(names[row[4]], [0, 0, row[2], row[2]])
        one[0] += 1
        one[1] += sum(row[11:15])
        one[2], one[3] = min(one[2], row[2]), max(one[3], row[2])
    # Before the season's first match it is the last one's referees, as in the app.
    season = min(season, max((one[3] for one in stats.values()), default=season))
    active = sorted((name for name, one in stats.items() if one[3] >= season), key=lambda name: (-stats[name][0], name))
    for name in active:
        matches, cards, first, _ = stats[name]
        items.append(f"{name}: {matches} {'kamp' if matches == 1 else 'kamper'} i Eliteserien siden {first}, {_number(cards / matches, 1)} kort per kamp")
    return items


def _referees(data_dir: Path) -> dict[str, tuple[str, str | None]]:
    """Match id -> its referee and that referee's page (None without one): played matches and appointments."""
    path = data_dir / "referees.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    names = data.get("referees") or []
    count: dict[str, int] = {}
    for row in data.get("matches") or []:
        if row[3] == 0:
            count[names[row[4]]] = count.get(names[row[4]], 0) + 1
    own = lambda name: (name, f"/dommer/{club_slug(name)}/" if count.get(name, 0) >= REF_PAGE_FROM else None)  # noqa: E731
    found = {str(row[0]): names[row[4]] for row in data.get("matches") or []} | {str(k): v for k, v in (data.get("upcoming") or {}).items()}
    return {mid: own(name) for mid, name in found.items() if name and name != "Unknown"}


REF_PAGE_FROM = 10  # Eliteserien matches before a referee gets a page; refereePageNames in explore-referees-data.js
REF_LATEST = 20     # matches on the page's own HTML, each a link; the app lists them all


def _referee_pages(data_dir: Path, body: dict[str, Any]) -> list[dict[str, Any]]:
    """One page per referee with REF_PAGE_FROM Eliteserien matches or more in `referees.json`, most
    matches first: path, name, title, description and block (the seasons, the latest matches). Rows: [match_id, date, season, league_idx, ref_idx, home_id, away_id, home_goals,
    away_goals, _, _, home_yellow, away_yellow, home_red, away_red, home_fouls, away_fouls, ...]."""
    path = data_dir / "referees.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    names = data.get("referees") or []
    teams = data.get("teams") or {}
    team = lambda tid: short_name(teams.get(str(tid), str(tid)))  # noqa: E731
    es = [row for row in data.get("matches") or [] if row[3] == 0]
    if not es:
        return []
    league_cards = sum(sum(row[11:15]) for row in es) / len(es)
    hub = sh.link(f"/utforsk/{EXPLORE['referees']}/", "Alle dommerne", "Every referee")
    by_ref: dict[str, list[list[Any]]] = {}
    for row in es:
        by_ref.setdefault(names[row[4]], []).append(row)
    fixtures = {str(f.get("match_id")): f for f in body.get("fixtures") or []}
    pages = []
    for name, rows in sorted(by_ref.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(rows) < REF_PAGE_FROM or name == "Unknown":
            continue
        rows.sort(key=lambda row: (row[1], str(row[0])))
        cards = sum(sum(row[11:15]) for row in rows) / len(rows)
        reds = sum(row[13] + row[14] for row in rows) / len(rows)
        first = rows[0][2]
        stats = (f"{name} har dømt {len(rows)} kamper i Eliteserien siden {first}: "
                 f"{_number(cards, 1)} kort per kamp (snittet er {_number(league_cards, 1)})")
        upcoming = sorted((f for mid, ref in (data.get("upcoming") or {}).items()
                           if ref == name and (f := fixtures.get(str(mid)))), key=lambda f: f["date"])
        last = rows[-1]
        latest = f"{team(last[5])}–{team(last[6])} {last[7]}–{last[8]}, {day(last[1])}"
        description = f"{stats}. Siste kamp: {latest}."
        coming = ""
        if upcoming:
            f = upcoming[0]
            next_text = f"{short_name(f['home'])}–{short_name(f['away'])} {day(f['date'])}"
            # The next match leads: Google cuts a description near 155 characters, and
            # "hvem dømmer X–Y" is the search that finds this page; the red cards give way.
            description = f"Dømmer {next_text}. {stats}."
            coming = f'<p class="static-links">{sh.bi("Neste kamp:", "Next match:")} {sh.link(sh.match_path(body["league"]["season"], f), next_text)}</p>'
        seasons: dict[int, list[int]] = {}
        for row in rows:
            one = seasons.setdefault(row[2], [0, 0, 0])
            for i, value in enumerate((1, sum(row[11:13]), sum(row[13:15]))):
                one[i] += value
        block = sh.article(f"Dommer {name}", description, coming,
                           sh.facts([("Kamper i Eliteserien", "Eliteserien matches", str(len(rows))), ("Kort per kamp", "Cards a match", _number(cards, 1)),
                                     ("Røde kort per kamp", "Red cards a match", _number(reds, 2))]),
                           sh.card("Sesongene", "Seasons", sh.referee_seasons(seasons)),
                           sh.card("Siste kamper", "Latest matches", sh.referee_matches(rows[::-1][:REF_LATEST], team), hub),
                           heading_en=f"Referee {name}")
        pages.append({"path": f"/dommer/{club_slug(name)}/", "name": name,
                      "title": f"Dommer {name}: kort og statistikk i Eliteserien", "description": description, "block": block,
                      "card": {"kind": "page", "title": name, "line": "Dommer i Eliteserien", "tiles": [
                          (str(len(rows)), f"kamper siden {first}"), (_number(cards, 1), "kort per kamp"),
                          (_number(league_cards, 1), "snittet i ligaen")]}})
    return pages


def _club_card(row: dict[str, Any], body: dict[str, Any], league_name: str) -> dict[str, Any]:
    season, slug = body["league"]["season"], body["league"]["slug"]
    remaining = (body.get("model") or {}).get("matches_remaining") or 0
    tiles = [(_number(row["rating"]), "Rating")]
    if remaining:
        up = row.get("promotion_probability") if slug == "obosligaen" else None
        chance = up if up is not None else row["position_probabilities"][0]
        tiles.append((f"{_number(100 * chance)} %", "sjanse for opprykk" if up is not None else "gullsjanse" if slug == "eliteserien" else "sjanse for førsteplass"))
        if row.get("relegation_probability") is not None:
            tiles.append((f"{_number(100 * row['relegation_probability'])} %", "sjanse for nedrykk"))
    elif row.get("points") is not None:
        tiles.append((str(row["points"]), "poeng"))
        if row.get("goal_difference") is not None:
            tiles.append((f"{row['goal_difference']:+d}".replace("-", "−"), "målforskjell"))
    line = f"{league_name} {season}"
    if row.get("played"):
        line = f"{row['position']}. plass i {line}" + (f" · {row['points']} poeng" if remaining else "")
    return {"kind": "club", "team": (row.get("team_id"), short_name(row["team"])), "line": line, "tiles": tiles}


def _league_card(body: dict[str, Any], league_name: str) -> dict[str, Any]:
    """The race at the top while matches remain, the final table's top once none do."""
    season, slug = body["league"]["season"], body["league"]["slug"]
    if (body.get("model") or {}).get("matches_remaining"):
        up = slug == "obosligaen" and all(row.get("promotion_probability") is not None for row in body["table"])
        chance = (lambda row: row["promotion_probability"]) if up else (lambda row: row["position_probabilities"][0])
        rows = [(row.get("team_id"), short_name(row["team"]), f"{_number(100 * chance(row))} %", chance(row), "accent" if up else "gold")
                for row in sorted(body["table"], key=chance, reverse=True)[:5]]
        return {"kind": "table", "title": f"Hvem {'rykker opp fra' if up else 'vinner'} {league_name} {season}?",
                "line": "Sjansen, regnet ut etter hver runde", "rows": rows}
    rows = sorted(body["table"], key=lambda row: row["position"])[:5]
    most = max(1, rows[0].get("points") or 0) if rows else 1
    return {"kind": "table", "title": f"{league_name} {season}", "line": "Sluttabellen", "rows": [
        (row.get("team_id"), short_name(row["team"]), f"{row.get('points') or 0} p", (row.get("points") or 0) / most, "gold" if i == 0 else "accent")
        for i, row in enumerate(rows)]}


_OSLO = ZoneInfo("Europe/Oslo")


@functools.cache
def _venues() -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
    """The grounds by NIFS id, each club's home ground, and the ground each played match was at (public match id)."""
    venues = json.loads(VENUES_PATH.read_text(encoding="utf-8"))
    crowds = json.loads(CROWDS_PATH.read_text(encoding="utf-8")) if CROWDS_PATH.exists() else {}
    played_at = {match_public_id(mid): row[1] for mid, row in (crowds.get("matches") or {}).items() if row[1]}
    return venues["stadiums"], venues["clubs"], played_at


def _place_ld(match: dict[str, Any]) -> dict[str, Any] | None:
    """Where a match is played, or None for a ground not in data/venues.json."""
    stadiums, clubs, played_at = _venues()
    ground = stadiums.get(played_at.get(str(match.get("match_id"))) or clubs.get(str(match.get("home_id"))))
    if not ground:
        return None
    address = {"@type": "PostalAddress", "streetAddress": ground.get("street"), "postalCode": ground.get("postal"),
               "addressLocality": ground["town"], "addressCountry": "NO"}
    return {"@type": "Place", "name": ground["name"], "address": {k: v for k, v in address.items() if v}}


def _event_ld(match: dict[str, Any], path: str, description: str) -> dict[str, Any] | None:
    """A match as a schema.org SportsEvent, or None without a ground: Google rejects an event with no
    `location` or `startDate`, a nested one (`superEvent`) too, so the league is only in the description."""
    place = _place_ld(match)
    if not place:
        return None
    start = match["date"]
    if match.get("time"):
        start = datetime.fromisoformat(f"{match['date']}T{match['time']}").replace(tzinfo=_OSLO).isoformat()
    teams = [{"@type": "SportsTeam", "name": short_name(match[side]), "sport": "Soccer"} for side in ("home", "away")]
    return {"@type": "SportsEvent", "name": f"{teams[0]['name']}–{teams[1]['name']}", "description": description, "startDate": start,
            "url": f"{SITE}{path}", "sport": "Soccer", "eventStatus": "https://schema.org/EventScheduled", "location": place,
            "organizer": teams[0] | {"url": f"{SITE}/klubb/{club_slug(teams[0]['name'])}/"},
            "performer": teams, "homeTeam": teams[0], "awayTeam": teams[1]}


class _Matches:
    """What a match page says of the matches around it: the clubs' latest and their earlier meetings, over the reports at hand."""

    def __init__(self, reports: list[dict[str, Any]]):
        self.by_team: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for report in reports:
            for body in report.values():
                for match in body.get("results") or []:
                    if match.get("match_id") and match.get("date"):
                        for side in ("home_id", "away_id"):
                            self.by_team.setdefault(str(match.get(side)), []).append((body["league"]["season"], match))
        for own in self.by_team.values():
            own.sort(key=lambda pair: (pair[1]["date"], str(pair[1]["match_id"])), reverse=True)

    def before(self, team_id: Any, date: str) -> list[tuple[int, dict[str, Any]]]:
        return [pair for pair in self.by_team.get(str(team_id), []) if pair[1]["date"] < date]

    def meetings(self, match: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
        away = str(match.get("away_id"))
        return [pair for pair in self.before(match.get("home_id"), match["date"])
                if away in (str(pair[1].get("home_id")), str(pair[1].get("away_id")))]


def _is_listed(listed: dict[str, int] | None, body: dict[str, Any]) -> bool:
    """Whether the division's fixture list holds this season (`listed`: division -> season; none given: it does)."""
    return listed is None or listed.get(body["league"]["slug"]) == body["league"]["season"]


def _season_crumbs(body: dict[str, Any], listed: dict[str, int] | None) -> list[tuple[str, str]]:
    # Without the query: a view has one address to a search engine, whatever division it is on.
    return [("/", "EliteTracker"), *((href.split("?")[0], name) for href, name, _ in sh.season_steps(body, _is_listed(listed, body)))]


def _match_pages(report: dict[str, Any], around: _Matches | None = None, listed: dict[str, int] | None = None,
                 referees: dict[str, tuple[str, str | None]] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """A page per match in a season's report: the odds before it, the score after."""
    around = around or _Matches([report])
    pages = []
    for slug, body in report.items():
        league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
        season = body["league"]["season"]
        for match in sh.all_matches(body):
            home, away = short_name(match["home"]), short_name(match["away"])
            when = day(match["date"])
            where = f"{league_name}, runde {match['round']}" if match.get("round") else league_name
            card = {"kind": "match", "home": (match.get("home_id"), home), "away": (match.get("away_id"), away), "line": where}
            if sh.played(match):
                score = f"{match['home_goals']}–{match['away_goals']}"
                xg = f"xG {_number(match['xg'][0], 1)}–{_number(match['xg'][1], 1)}" if match.get("xg") else ""
                title = f"{home}–{away} {score}, {when} — EliteTracker"
                description = f"{home}–{away} endte {score} i {where} ({when}){f', med {xg}' if xg else ''}."
                card |= {"middle": score, "line": f"{where} · {when}", "under": xg}
            else:
                title = f"{home}–{away}, {when} — EliteTracker"
                description = f"{home}–{away} i {where}, {when}."
                card |= {"middle": match.get("time") or "–", "under": when}
                if match.get("home_win") is not None:
                    odds = [match["home_win"], match["draw"], match["away_win"]]
                    h, d, a = (_number(100 * p) for p in odds)
                    description += f" Modellens odds: {home} {h} %, uavgjort {d} %, {away} {a} %."
                    card["odds"] = odds
            referee = (referees or {}).get(str(match["match_id"]))
            if referee:
                description += f" Dommer: {referee[0]}."
            path = sh.match_path(season, match)
            block = sh.match_block(match, body, f"{home}–{away}", description, around.meetings(match)[:5],
                                   lambda tid, date=match["date"]: around.before(tid, date)[:5], _is_listed(listed, body), referee)
            trail = _season_crumbs(body, listed)
            if match.get("round"):
                trail.append((sh.round_path(slug, season, match["round"]), f"Runde {match['round']}"))
            pages.append((path, {
                "title": title, "description": description, "block": block, "card": card,
                "jsonld": [node for node in (_event_ld(match, path, description),
                                             breadcrumbs([*trail, (path, f"{home}–{away}")])) if node],
                "lastmod": match["date"] if sh.played(match) else None,
                "route": {"view": "match", "match": str(match["match_id"]), "season": str(season), "league": slug}}))
    return pages


def _eve_odds(data_dir: Path, report: dict[str, Any]) -> dict[str, tuple[float, float, float]]:
    """Every played match's chances as they stood the evening before, from the season's rewound reports
    on disk (`report-<season>-<date>.json`). A match without one simply has no odds on its round's page."""
    season = next(iter(report.values()))["league"]["season"]
    days = sorted({m["date"] for body in report.values() for m in body.get("results") or [] if m.get("date")})
    views = sorted((path.stem[len(f"report-{season}-"):], path) for path in data_dir.glob(f"report-{season}-????-??-??.json"))
    wanted: dict[Path, set[str]] = {}
    for date in days:
        eve = [path for asof, path in views if asof < date][-1:]
        if eve:
            wanted.setdefault(eve[0], set()).add(date)
    odds: dict[str, tuple[float, float, float]] = {}
    for path, dates in wanted.items():
        for body in json.loads(path.read_text(encoding="utf-8")).values():
            for match in body.get("fixtures") or []:
                if match.get("date") in dates and match.get("home_win") is not None:
                    odds[str(match["match_id"])] = (match["home_win"], match["draw"], match["away_win"])
    return odds


def _round_pages(report: dict[str, Any], eve: dict[str, tuple[float, float, float]], listed: dict[str, int] | None = None) -> list[tuple[str, dict[str, Any]]]:
    pages = []
    for slug, body in report.items():
        season, rounds = body["league"]["season"], sh.rounds_of(body)
        for number in rounds:
            path = sh.round_path(slug, season, number)
            page = sh.round_page(body, number, rounds, eve, _is_listed(listed, body))
            heading = page["heading"]
            pages.append((path, {
                "title": page["title"], "description": page["description"], "block": page["block"],
                "card": {"kind": "page", "title": heading, "line": page["when"] if page["done"] else f"{page['when']}. Odds for hver kamp"},
                "jsonld": [breadcrumbs([*_season_crumbs(body, listed), (path, f"Runde {number}")])],
                "lastmod": max(m["date"] for m in rounds[number]) if page["done"] else None,
                "route": {"view": "page", "tab": "matches", "league": slug, "title_en": page["title_en"]}}))
    return pages


def _fixture_list_pages(report: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    pages = []
    for slug, body in report.items():
        season, league_name = body["league"]["season"], LEAGUE_NAMES.get(slug, body["league"]["name"])
        if not sh.all_matches(body):
            continue
        for team in [None, *body["table"]]:
            path = sh.fixtures_path(slug, team["team"] if team else None)
            page = sh.fixtures_page(body, team)
            crumbs = _season_crumbs(body, None) + ([(path, short_name(team["team"]))] if team else [])
            pages.append((path, {
                "title": page["title"], "description": page["description"], "block": page["block"],
                "card": {"kind": "page", "title": page["heading"], "line": f"Alle kampene i {league_name} {season}, med odds"},
                "jsonld": [breadcrumbs(crumbs)],
                "route": {"view": "page", "tab": "matches", "league": slug, "title_en": page["title_en"]}}))
    return pages


def _down_text(body: dict[str, Any]) -> str:
    down = _sure(body, "relegation_probability")
    return f"{_named(down)} rykket ned. " if down else ""


def _other_division(report: dict[str, Any], slug: str, path: Any, no: str, en: str) -> str:
    """The way from one division's table or matches to the other's."""
    links = "".join(sh.link(path(other), f"{no} {LEAGUE_NAMES[other]}", f"{LEAGUE_NAMES[other]} {en}") for other in report if other != slug and other in LEAGUE_NAMES)
    return f'<p class="static-links">{links}</p>' if links else ""


def _division_trail(view: str, name: str, slug: str, league_name: str) -> dict[str, Any]:
    trail = [("/", "EliteTracker"), (f"/{VIEWS[view]}/", name)]
    return breadcrumbs(trail if slug == "eliteserien" else [*trail, (f"/{VIEWS[view]}/{club_slug(league_name)}/", league_name)])


def _table_page(body: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """/tabell/ and /tabell/obos-ligaen/."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
    description = f"Live tabell, forventede poeng (xPts), styrkerating og plasseringssjanser for alle lag i {league_name} {season}."
    if _over(body):
        description = f"{_podium(body)} {_down_text(body)}Hele tabellen med xG og rating."
    return {
        "card": _league_card(body, league_name), "title": f"Tabell {league_name} {season}: poeng, rating og prognose — EliteTracker",
        "description": description, "route": {"view": "table"} | ({"league": slug} if slug != "eliteserien" else {}),
        "block": sh.article(f"Tabell {league_name} {season}", description, sh.card("Tabell", "Table", sh.table(body)),
                            _other_division(report, slug, sh.table_path, "Tabell", "table")),
        "jsonld": [_division_trail("table", "Tabell", slug, league_name)]}


def _matches_page(body: dict[str, Any], after: dict[str, Any] | None, report: dict[str, Any]) -> dict[str, Any]:
    """/kamper/ and /kamper/obos-ligaen/: the next matches (the next season's, `after`, once this one is played) and the latest."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
    description = f"Kommende kamper, modellens kampodds, forventede mål (xG) og spilte resultater i {league_name} {season}."
    ahead = body if body.get("fixtures") else after
    lists = []
    if ahead and ahead.get("fixtures"):
        coming = ahead["league"]["season"]
        lists.append(sh.card("Neste kamper", "Next matches", sh.match_list(sh.in_order(ahead["fixtures"])[:16], coming, rounds=slug),
                             sh.link(sh.fixtures_path(slug), f"Terminliste {coming}", f"Fixtures {coming}")))
    lists.append(sh.card("Siste kamper", "Latest matches", sh.match_list(
        [m for m in sh.all_matches(body) if sh.played(m)][-16:], season, newest_first=True, rounds=slug)))
    return {
        "card": {"kind": "page", "title": "Kamper og odds", "line": f"Modellens odds for hver kamp i {league_name} {season}, og alle resultatene"},
        "title": f"Kamper og odds i {league_name} {season} — EliteTracker", "description": description,
        "route": {"view": "matches"} | ({"league": slug} if slug != "eliteserien" else {}),
        "block": sh.article(f"Kamper i {league_name} {season}", description, *lists, _other_division(
            report, slug, lambda other: sh.matches_path(other, season, season), "Kamper", "matches")),
        "jsonld": [_division_trail("matches", "Kamper", slug, league_name)]}


def _tool_search(item: str, body: dict[str, Any], line: str) -> tuple[str, str]:
    """A tool's search description where its own line (`line`, what the app shows) says too little alone, and
    HTML to go with it."""
    season, over = body["league"]["season"], _over(body)
    if item == "points":
        rows = sorted(body["table"], key=lambda row: row["position"])
        bands = {band["tone"]: band for band in body["league"].get("bands") or []}
        safe = bands["playoff"]["first"] - 1 if "playoff" in bands else None
        if over and safe and len(rows) >= safe:
            return (f"{rows[0]['points']} poeng ga gull i Eliteserien {season}, og {rows[safe - 1]['points']} poeng holdt til trygg plass. "
                    "Se hva gull, Europa og trygg plass har krevd siden 2015."), ""
        return f"Hvor mange poeng som holder til gull, Europa og trygg plass i Eliteserien {season}, og hva plassene har krevd siden 2015.", ""
    if item == "luck":
        return f"{line} Poengene i Eliteserien {season} mot forventede poeng (xPts), regnet ut fra xG.", ""
    if item == "best":
        return "De beste kampene i Eliteserien og OBOS-ligaen siden 2015, rangert etter drama, mål, sjanser og hva som sto på spill.", ""
    if item == "playoff":
        ways = f'<p class="static-links">{sh.link("/obos-ligaen/", "Opprykk og nedrykk i OBOS-ligaen", "Promotion and relegation in OBOS-ligaen")}</p>'
        tie = _playoff_result(body)
        if not tie:
            return line, ways
        top, bottom, stayed, score = tie
        how = f", {score} sammenlagt" if score else ""
        return (f"{top} beholdt plassen i Eliteserien etter kvaliken mot {bottom} i {season}{how}. Alle kvalikkampene, runde for runde." if stayed
                else f"{bottom} rykket opp til Eliteserien etter kvaliken mot {top} i {season}. Alle kvalikkampene, runde for runde."), ways
    return line, ""


def _ratings_line(rated: dict[str, Any]) -> str:
    """What the page of Europe's clubs says in a search: who is on top, and where the best Norwegian club is."""
    clubs = rated["clubs"]
    ours = next(((n, club) for n, club in enumerate(clubs, 1) if club[1] == "NOR"), None)
    if len(clubs) < 3 or not ours:
        return ""
    return (f"{_named([club[0] for club in clubs[:3]])} er best i Europa etter rating, og {short_name(ours[1][0])} er nr. {ours[0]} av {len(clubs)} klubber. "
            "Alle klubbene og ligaene på samme skala som Eliteserien.")


_ANCHOR = re.compile(r'<a (?:class="[^"]*" )?href="(/(?:klubb|kamp|terminliste|tabell|eliteserien|obos-ligaen|europa)/[^"]*)"[^>]*>(.*?)</a>', re.DOTALL)


def live_links(block: str, known: set[str]) -> str:
    """`block` without the links to pages this build does not write (a club that has left the divisions).
    A name keeps its words; a link that is only a way on (`static-more`) goes with its page."""
    return _ANCHOR.sub(lambda m: m[0] if m[1] in known else "" if m[0].startswith('<a class="static-more"') else f"<span>{m[2]}</span>", block)


def front_page(page: str, data_dir: Path) -> str:
    """index.html with its own HTML and, once the season is over, a description that says how it went."""
    page = with_block(page, front_block(data_dir))
    body = json.loads((data_dir / "report.json").read_text(encoding="utf-8"))["eliteserien"]
    # The committed page names a season in its title and descriptions: this one's year, whichever it was written in.
    head, end, rest = page.partition("</head>")
    page = re.sub(r"((?:Eliteserien|OBOS-ligaen) )20\d\d", rf"\g<1>{body['league']['season']}", head) + end + rest
    if not _over(body):
        return page
    text = f"{_podium(body)} Se tabellen, rating for hver klubb og odds for neste runde."
    for name in ('name="description"', 'property="og:description"'):
        page = _replace_once(page, rf'<meta {name} content="[^"]*">', f'<meta {name} content="{html.escape(text, quote=True)}">', name)
    return page


def front_block(data_dir: Path) -> str:
    """The front page's own HTML. publish.py puts it in on deploy, so a local build leaves the
    committed index.html without a day's odds in it."""
    report = json.loads((data_dir / "report.json").read_text(encoding="utf-8"))
    body = report["eliteserien"]
    season = body["league"]["season"]
    following = _report(data_dir, season + 1)
    lead = f"Tabell, sjansen for gull, Europa og nedrykk for hvert lag i Eliteserien {season}, og odds for hver kamp."
    known = {f"/klubb/{club_slug(short_name(row['team']))}/" for b in report.values() for row in b["table"]}
    known |= {sh.table_path(slug) for slug in report}
    known |= {path for r in (report, following or {}) for path, _ in [*_match_pages(r), *_round_pages(r, {}), *_fixture_list_pages(r)]}
    return live_links(sh.league_block(body, f"Eliteserien {season}", lead, (following or {}).get("eliteserien")), known)


def _report(data_dir: Path, season: int) -> dict[str, Any] | None:
    path = data_dir / f"report-{season}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def build_pages(site_dir: Path, data_dir: Path) -> list[str]:
    """Write the route pages and `sitemap.xml` into `site_dir`; returns the
    paths written. Needs `site_dir/index.html` and `data_dir/report.json` (the
    current season); with either missing, nothing is written."""
    template_path, report_path = site_dir / "index.html", data_dir / "report.json"
    if not (template_path.exists() and report_path.exists()):
        return []
    template = template_path.read_text(encoding="utf-8")
    no_path = site_dir / "i18n" / "no.js"
    i18n_source = (no_path if no_path.exists() else site_dir / "i18n.js").read_text(encoding="utf-8")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    season = report["eliteserien"]["league"]["season"]
    earlier, following = _report(data_dir, season - 1), _report(data_dir, season + 1)
    pending: list[tuple[str, dict[str, Any]]] = []

    def put(path: str, **page: Any) -> None:
        pending.append((path, page))

    home = ("/", "EliteTracker")
    moves, moved = _moves(report, following), _moves(earlier, report) if earlier else None
    league_groups: list[dict[str, Any]] = []
    for slug, body in report.items():
        league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
        league_path = "/" if slug == "eliteserien" else f"/{club_slug(league_name)}/"
        after = (following or {}).get(slug)
        ordered = sorted(body["table"], key=lambda row: row["position"])
        if slug != "eliteserien":  # the first division is the front page, "/"
            try:  # a division's own search title, as app.js shows it
                title = norwegian_copy(i18n_source, f"meta.title.{slug}").replace("{season}", str(season))
            except KeyError:
                title = f"{league_name} {season}: rating, odds og tabellprognose — EliteTracker"
            description = (f"Tabell, odds for hver kamp og sjansen for opprykk, kvalik og nedrykk for hvert lag "
                           f"i {league_name} {season}. Beregnet med styrkerating og xG, oppdatert etter hver runde.")
            lead = description
            if moves and slug == "obosligaen":
                description, lead = moves
            elif moved and slug == "obosligaen" and not any(row.get("played") for row in body["table"]):
                lead = f"{description} {moved[1]}"   # until the first match: how the last season went
            put(league_path, card=_league_card(body, league_name), title=title, description=description,
                route={"league": slug}, block=sh.league_block(body, f"{league_name} {season}", lead, after),
                jsonld=[breadcrumbs([home, (league_path, league_name)])])
        division_clubs: list[tuple[str, str]] = []
        for row in ordered:
            team = short_name(row["team"])
            path = f"/klubb/{club_slug(team)}/"
            division_clubs.append((path, team))
            # A club that went up or down plays its next match in the other division.
            own = next((b for b in (following or {}).values() if any(r["team"] == row["team"] for r in b["table"])), None)
            title, description = _club_copy(row, body, league_name, own)
            team_ld = {"@type": "SportsTeam", "name": team, "sport": "Soccer", "url": f"{SITE}{path}",
                       "memberOf": {"@type": "SportsOrganization", "name": league_name}}
            if team != row["team"]:
                team_ld["alternateName"] = row["team"]
            put(path, card=_club_card(row, body, league_name), title=title, description=description,
                route={"league": slug, "view": "team", "team": team},
                block=sh.club_block(row, body, f"{team} {season}", description, _club_items(row, body, league_name), own),
                jsonld=[team_ld, breadcrumbs([home, (league_path, league_name), (path, team)])])
        league_groups.append({
            "title": f"{league_name} {season}",
            "href": league_path,
            "clubs": True,
            "items": sorted(division_clubs, key=lambda pair: _nb_sort_key(pair[1])),
        })
    first = report["eliteserien"]
    first_name = first["league"]["name"]
    tool_links: list[tuple[str, str, str]] = []
    for item, slug in EXPLORE.items():
        name = norwegian_copy(i18n_source, f"explore.{item}.title")
        description = norwegian_copy(i18n_source, f"explore.{item}.desc")
        tool_links.append((f"/utforsk/{slug}/", name, f"explore.{item}.title"))
        try:  # a tool's own search title, as app.js shows it
            tool_title = norwegian_copy(i18n_source, f"explore.{item}.seo").replace("{season}", str(REVIEW_SEASON if item == "review" else season))
        except KeyError:
            tool_title = f"{name} — {first_name} {season} — EliteTracker"
        if item == "ratings" and (rated := data_dir / "europe-ratings.json").exists():
            description = _ratings_line(json.loads(rated.read_text(encoding="utf-8"))) or description
        lines = _referee_items(data_dir, first) if item == "referees" else _playoff_items(first) if item == "playoff" else []
        search, more = _tool_search(item, first, description)
        put(f"/utforsk/{slug}/", card={"kind": "page", "title": name, "line": description}, title=tool_title,
            description=search, route={"view": "explore", "viz": item},
            block=sh.article(name, search, more, sh.paragraphs(lines, dict(_referees(data_dir).values()) if item == "referees" else None)),
            jsonld=[breadcrumbs([home, (f"/utforsk/{slug}/", name)])])

    # Main views with clean static paths for SEO and analytics.
    for slug, body in report.items():
        put(sh.table_path(slug), **_table_page(body, report))
        put(sh.matches_path(slug, season, season), **_matches_page(body, (following or {}).get(slug), report))

    description = (f"Hvor ender lagene i {first_name} {season}? Sjansen for hver plass på tabellen, fra gull til nedrykk, "
                   f"regnet ut fra 50 000 simulerte sesonger.")
    if _over(first):
        description = f"{_podium(first)} Sluttabellen, og hva modellen trodde om hver plass gjennom sesongen."
    put(f"/{VIEWS['grid']}/", card=_league_card(first, first_name),
        title=f"Sluttabell {first_name} {season}: {'slik endte sesongen' if _over(first) else 'sjansen for hver plass'} — EliteTracker", description=description,
        route={"view": "grid"}, block=sh.article(f"Sluttabell {first_name} {season}", description, sh.card("Tabell", "Table", sh.table(first))),
        jsonld=[breadcrumbs([home, (f"/{VIEWS['table']}/", "Tabell"), (f"/{VIEWS['grid']}/", "Sluttabell")])])
    former = _former_pages(data_dir, report, earlier)
    pending += former
    ranked = sorted((row for body in report.values() for row in body["table"]), key=lambda row: -row["rating"])
    top = _named([f"{short_name(row['team'])} {_number(row['rating'])}" for row in ranked[:3]])
    description = (f"Alle klubbene i Eliteserien og OBOS-ligaen {season} på én ratingskala, fra best til svakest. "
                   f"Øverst: {top}.")
    put(f"/{VIEWS['ladder']}/", card={"kind": "page", "title": "Stigen", "line": description},
        title="Rating for alle klubbene i Eliteserien og OBOS-ligaen", description=description,
        route={"view": "ladder"}, block=sh.article(f"Rating {season}: Eliteserien og OBOS-ligaen", description, sh.card("Stigen", "The ladder", sh.ratings(ranked)),
                                                   sh.card("Klubber som har vært her", "Clubs that have been here", f'<p class="static-links">{"".join(sh.link(path, page["route"]["team"]) for path, page in former)}</p>' if former else "")),
        jsonld=[breadcrumbs([home, (f"/{VIEWS['table']}/", "Tabell"), (f"/{VIEWS['ladder']}/", "Stige")])])

    description = (f"Sammenlign to klubber i Eliteserien og OBOS-ligaen {season}: kampodds, 6x6 resultatmatrise, "
                   f"forventede mål (xG), ratinghistorikk og innbyrdes oppgjør.")
    put(f"/{VIEWS['compare']}/", card={"kind": "page", "title": "Sammenlign klubber",
                                         "line": "To klubber side om side: odds, rating og innbyrdes oppgjør"},
        title="Sammenlign klubber i Eliteserien og OBOS-ligaen — EliteTracker", description=description,
        route={"view": "compare"}, block=sh.article("Sammenlign klubber", description),
        jsonld=[breadcrumbs([home, (f"/{VIEWS['compare']}/", "Sammenlign")])])

    description = ("Champions League, Europaligaen og Conference League med de norske klubbene: tabellen i ligafasen, "
                   "kampene og veien videre til finalen.")
    europe = {"description": description, "block": sh.article("Norske klubber i Europa", description)} | (_europe_page(site_dir, data_dir) or {})
    put(f"/{VIEWS['europe']}/", card={"kind": "page", "title": "Norske klubber i Europa",
                                        "line": "Ligafasen, sluttspillet og veien til finalen"},
        title=norwegian_copy(i18n_source, "meta.europe.title"), route={"view": "europe"}, **europe,
        jsonld=[breadcrumbs([home, (f"/{VIEWS['europe']}/", "Europa")])])
    pending += _europe_pages(site_dir, data_dir)

    # A page per referee, under the Dommere tool in the breadcrumbs.
    referee_links: list[tuple[str, str]] = []
    hub = (f"/utforsk/{EXPLORE['referees']}/", norwegian_copy(i18n_source, "explore.referees.title"))
    for page in _referee_pages(data_dir, first):
        referee_links.append((page["path"], page["name"]))
        person = {"@type": "Person", "name": page["name"], "jobTitle": "Fotballdommer", "url": f"{SITE}{page['path']}"}
        put(page["path"], card=page["card"], title=page["title"], description=page["description"],
            route={"view": "referee", "ref": page["name"]}, block=page["block"],
            jsonld=[person, breadcrumbs([home, hub, (page["path"], page["name"])])])

    # The prediction game is a view of the app like the rest (app.js loads its code when it opens).
    tagline = norwegian_copy(i18n_source, "predict.tagline")
    description = "Tipp tabellen og hver kamp i Eliteserien og OBOS-ligaen, med dine egne sjanser, og se om du slår modellen."
    put("/predict/", card={"kind": "page", "title": "Predict", "line": tagline}, title="Tabelltips og kamptips for Eliteserien: Predict — EliteTracker",
        description=description, route={"view": "predict"}, block=sh.article("Predict", description))

    # The fixture lists follow the season being played; once it is over, each division's next one.
    listed = {slug: body if body.get("fixtures") or not (following or {}).get(slug) else following[slug] for slug, body in report.items()}
    pending += _fixture_list_pages(listed)
    listed_seasons = {slug: body["league"]["season"] for slug, body in listed.items()}

    view_links = [
        (f"/{VIEWS['table']}/", "Tabell", "tab.table"),
        (f"/{VIEWS['grid']}/", "Sluttabell", "tab.grid"),
        (f"/{VIEWS['ladder']}/", "Stige", "tab.ladder"),
        (f"/{VIEWS['matches']}/", "Kamper", "tab.matches"),
        (sh.fixtures_path(), "Terminliste", "footer.fixtures"),
        (sh.table_path("obosligaen"), "Tabell OBOS-ligaen", "footer.tableObos"),
        (sh.matches_path("obosligaen", season, season), "Kamper OBOS-ligaen", "footer.matchesObos"),
        (sh.fixtures_path("obosligaen"), "Terminliste OBOS-ligaen", "footer.fixturesObos"),
        (f"/{VIEWS['compare']}/", "Sammenlign", "tab.compare"),
        (f"/{VIEWS['europe']}/", "Europa", "tab.europe"),
        *((sh.europe_path(comp), norwegian_copy(i18n_source, f"europe.{comp}"), f"europe.{comp}") for comp in COMPS),
        ("/predict/", "Predict", "tab.predict"),
    ]
    paths = {path for path, _ in pending}
    links_html = links_block(league_groups + [
        {"title": "Sider", "items": [item for item in view_links if item[0] in paths]},
        {"title": "Utforsk", "title_i18n": "tab.explore", "items": tool_links},
        {"title": "Dommere", "title_i18n": "footer.referees", "href": hub[0],
         "items": sorted(referee_links, key=lambda pair: _nb_sort_key(pair[1]))},
    ])
    template = with_links(template, links_html)
    if template != template_path.read_text(encoding="utf-8"):
        template_path.write_text(template, encoding="utf-8")  # the front page gets the same links

    # The rounds and matches of last season, this one and the next. Last season's keep their address
    # when the season turns over, with the front page's picture in place of one each.
    seasons = [r for r in (earlier, report, following) if r]
    around, referees = _Matches(seasons), _referees(data_dir)
    for one in seasons:
        own = _round_pages(one, _eve_odds(data_dir, one), listed_seasons) + _match_pages(one, around, listed_seasons, referees)
        if one is earlier:
            for _, page in own:
                page["card"] = None
        pending += own

    known = {path for path, _ in pending}
    cards = ShareCards(site_dir)
    if cards.ready:  # index.html names this one without a version, so the build leaves it as it is
        cards.write("forside", _league_card(first, first_name))
    # The newest matchday: it changes when the numbers do, not on every build.
    dates = [m.get("date") for body in report.values() for m in (body["league"].get("matchdays") or [])[-1:]]
    dates += [m.get("date") for body in report.values() for m in (body.get("relegation_playoff") or {}).get("matches") or [] if m.get("home_goals") is not None]
    newest = max((d for d in dates if d), default=None)
    urls: list[tuple[str, str | None]] = [("/", newest)]
    for path, page in pending:
        card, lastmod = page.pop("card"), page.pop("lastmod", None)
        urls.append((path, lastmod or newest))
        if card and cards.ready:
            page["image"] = cards.write(path.strip("/"), card)
            for node in page.get("jsonld") or []:
                if node["@type"] == "SportsEvent":
                    node["image"] = SITE + page["image"]
        page["block"] = live_links(page["block"], known)
        target = site_dir / path.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_page(template, path=path, **page), encoding="utf-8")
    urls.append(("/model.html", newest))
    urls += [(f"/{name}", None) for name in ("kontakt.html", "personvern.html") if (site_dir / name).exists()]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{html.escape(SITE + path)}</loc>{f'<lastmod>{stamp}</lastmod>' if stamp else ''}</url>\n" for path, stamp in urls)
        + "</urlset>\n"
    )
    (site_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    return [path for path, _ in pending]
