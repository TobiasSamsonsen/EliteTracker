"""Static entry pages for the site's routes, written next to `public/index.html`.

The app folds every view into one document, so a crawler or a link unfurler
used to meet one page with one title. Each route below gets its own copy of
`index.html` with its own title, description, canonical address and social
card, plus a `<meta name="et-route">` that tells `app.js` which club, tool or
division to open (the address's query still wins). The page is the same app:
only the head and the `<noscript>` text differ.

    /obos-ligaen/          the second division's front page
    /klubb/<slug>/         one club, for every club in the current season
    /utforsk/<slug>/       one of the Explore tools
    /dommer/<slug>/        one referee, for every referee with REF_PAGE_FROM Eliteserien matches
    /predict/              the prediction game
    /kamp/<season>/<id>/   one match, for every match of the current season and the next

Each page has a picture of its own for a chat or a feed (share_cards.py, `og/`).

`sitemap.xml` is written from the same list without the matches (hundreds of
pages that say what the club pages do), with each page's `lastmod` the
newest matchday, and every page (`index.html` too) gets a grouped directory
of links to all of them between the `route-links` markers inside the footer's
collapsed `<details>` nav: the app's own controls are buttons, which a crawler
does not follow. Club, division and tool pages also carry JSON-LD (SportsTeam,
BreadcrumbList). `SHORT_NAMES`, `club_slug` and `EXPLORE` mirror `app.js`
(`SHORT_NAMES`, `clubSlug`, `EXPLORE_SLUGS`), and `REF_PAGE_FROM` the rule in
`explore-referees-data.js` (`refereePageNames`); the tests compare them.
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from elitetracker.share_cards import ShareCards

SITE = "https://elitetracker.no"

# The names people use; app.js applies the same table to every payload.
SHORT_NAMES = {
    "Hamarkameratene": "HamKam",
    "Odds Ballklubb": "Odd",
    "Arendal Fotball": "Arendal",
    "Stjørdals Blink": "Blink",
    "FK Haugesund": "Haugesund",
    "Øygarden FK": "Øygarden",
}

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
    "review": "sesongoppsummering",
}

VIEWS = {
    "table": "tabell",
    "matches": "kamper",
    "compare": "sammenlign",
}

LEAGUE_NAMES = {"eliteserien": "Eliteserien", "obosligaen": "OBOS-ligaen"}


def club_slug(name: str) -> str:
    """`Bodø/Glimt` -> `bodo-glimt`. The same steps as `clubSlug` in app.js."""
    text = name.lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if not unicodedata.category(char).startswith("M"))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def short_name(name: str) -> str:
    return SHORT_NAMES.get(name, name)


def norwegian_copy(i18n_source: str, key: str) -> str:
    """One Norwegian string out of `public/i18n/no.js` (or combined `i18n.js`)."""
    table = i18n_source.split("\n  no: {", 1)[1] if "\n  no: {" in i18n_source else i18n_source
    found = re.search(rf"'{re.escape(key)}':\s*'((?:[^'\\]|\\.)*)'", table)
    if not found:
        raise KeyError(key)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), found[1])
    return text.replace("\\'", "'")


def _number(value: float, digits: int = 0) -> str:
    return f"{value:.{digits}f}"


def _replace_once(template: str, pattern: str, replacement: str, what: str) -> str:
    """Substitute the one place `pattern` matches; fail loudly if the template
    changed so far that it matches none (or several)."""
    result, count = re.subn(pattern, lambda _m: replacement, template, flags=re.DOTALL)
    if count != 1:
        raise ValueError(f"index.html: expected one {what}, found {count}")
    return result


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


def breadcrumbs(trail: list[tuple[str, str]]) -> dict[str, Any]:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": f"{SITE}{path}"}
        for i, (path, name) in enumerate(trail)]}


def render_page(template: str, *, path: str, title: str, description: str, route: dict[str, str],
                heading: str, items: list[str] | None = None, jsonld: list[dict[str, Any]] | None = None,
                image: str | None = None) -> str:
    """`template` (index.html) with one route's head and noscript text; `image` is its picture's address on the site."""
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
    list_html = "<ol>" + "".join(f"<li>{esc(item)}</li>" for item in items) + "</ol>" if items else ""
    page = _replace_once(
        page, r"<noscript>.*?</noscript>",
        f'<noscript><div class="shell"><h1>{esc(heading)}</h1><p>{esc(description)}</p>{list_html}'
        "<p>Slå på JavaScript for å se rating, tabeller og kampodds.</p></div></noscript>", "<noscript>")
    head_extra = (
        f'<link rel="canonical" href="{SITE}{path}">\n'
        f'<meta property="og:url" content="{SITE}{path}">\n'
        f'<meta name="twitter:title" content="{esc(title, quote=True)}">\n'
        f'<meta name="twitter:description" content="{esc(description, quote=True)}">\n'
        f"<meta name=\"et-route\" content='{html.escape(json.dumps(route, ensure_ascii=False), quote=True)}'>\n"
    )
    if jsonld:
        graph = json.dumps({"@context": "https://schema.org", "@graph": jsonld}, ensure_ascii=False)
        head_extra += '<script type="application/ld+json">' + graph.replace("</", "<\\/") + "</script>\n"
    return _replace_once(page, r"</head>", head_extra + "</head>", "</head>")


def _club_copy(row: dict[str, Any], body: dict[str, Any], league_name: str) -> tuple[str, str]:
    """Title and description for one club's page, in Norwegian."""
    season = body["league"]["season"]
    team = short_name(row["team"])
    elo = _number(row["rating"])
    played_out = not (body.get("model") or {}).get("matches_remaining")
    if played_out:
        title = f"{team} {season}: rating, kampodds og sesongen i tall"
        description = (f"Hvor god er {team} egentlig? Elo-rating, odds for hver kamp og hele "
                       f"sesongen i {league_name} {season}, sammenlignet med resten av ligaen.")
        return title, description
    top = row["position_probabilities"][0]
    chance = _number(100 * top, 1)
    expected = _number(sum((i + 1) * p for i, p in enumerate(row["position_probabilities"])), 1)
    what = "gullsjanse" if body["league"]["slug"] == "eliteserien" else "sjanse for førsteplass"
    title = f"{team} {season}: {chance} % {what}, Elo {elo}"
    description = (f"{team} i {league_name} {season}: tabell, {chance} % {what}, forventet sluttplass {expected} "
                   f"og Elo-rating {elo}. Kampodds, kommende kamper og sesonghistorikk.")
    return title, description


def _fixture_line(f: dict[str, Any], prefix: str = "") -> str:
    home, away = short_name(f["home"]), short_name(f["away"])
    date = f.get("date", "")
    lead = f"{prefix}{date}: " if date else prefix
    if f.get("home_win") is not None and f.get("draw") is not None and f.get("away_win") is not None:
        h = _number(100 * f["home_win"], 0)
        d = _number(100 * f["draw"], 0)
        a = _number(100 * f["away_win"], 0)
        return f"{lead}{home}–{away} (odds {h} % / {d} % / {a} %)"
    return f"{lead}{home}–{away}"


def _result_line(m: dict[str, Any]) -> str:
    home, away = short_name(m["home"]), short_name(m["away"])
    date = m.get("date", "")
    lead = f"{date}: " if date else ""
    return f"{lead}{home} {m['home_goals']}–{m['away_goals']} {away}"


def _club_items(row: dict[str, Any], body: dict[str, Any], league_name: str) -> list[str]:
    """Static `<noscript>` summary for one club page: standings, chances, and next/recent matches."""
    season = body["league"]["season"]
    slug = body["league"]["slug"]
    team = short_name(row["team"])
    elo = _number(row["rating"])
    items: list[str] = []
    if row.get("points") is not None and row.get("played") is not None:
        gd = row.get("goal_difference")
        gd_str = f", målforskjell {'+' if gd > 0 else ''}{gd}" if gd is not None else ""
        items.append(f"{row['position']}. plass i {league_name} {season}: {row['points']} poeng ({row['played']} kamper{gd_str}), Elo {elo}")
    else:
        items.append(f"{row['position']}. plass i {league_name} {season}, Elo {elo}")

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

    tid = row.get("team_id")
    def _involves(m: dict[str, Any]) -> bool:
        if tid is not None and (m.get("home_id") is not None or m.get("away_id") is not None):
            return str(m.get("home_id")) == str(tid) or str(m.get("away_id")) == str(tid)
        return short_name(m.get("home", "")) == team or short_name(m.get("away", "")) == team

    fixtures = sorted((f for f in (body.get("fixtures") or []) if _involves(f)), key=lambda f: f.get("date", ""))
    if fixtures:
        for f in fixtures[:3]:
            items.append(_fixture_line(f, "Neste kamp "))
    else:
        results = sorted(
            (m for m in (body.get("results") or []) if _involves(m) and m.get("home_goals") is not None),
            key=lambda m: m.get("date", ""), reverse=True,
        )
        for m in results[:3]:
            items.append(_result_line(m))
    return items


def _playoff_items(body: dict[str, Any]) -> list[str]:
    """Static `<noscript>` summary for `/utforsk/nedrykkskvalik/`: play-off matches and top pairings."""
    po = body.get("relegation_playoff") or {}
    teams = po.get("teams") or {}
    name = lambda s: short_name(teams.get(s, s))  # noqa: E731
    items: list[str] = []
    for m in po.get("matches") or []:
        home, away = name(m.get("home", "")), name(m.get("away", ""))
        date = m.get("date", "")
        lead = f"{date}: " if date else ""
        if m.get("home_goals") is not None and m.get("away_goals") is not None:
            items.append(f"Kvalikkamp {lead}{home} {m['home_goals']}–{m['away_goals']} {away}")
        else:
            items.append(f"Kommende kvalikkamp {lead}{home}–{away}")
    pairs = sorted(po.get("pairs") or [], key=lambda p: p.get("p", 0), reverse=True)
    for pair in pairs[:6]:
        top, bottom = name(pair.get("top", "")), name(pair.get("bottom", ""))
        p = _number(100 * pair.get("p", 0), 1)
        stay = _number(100 * pair.get("stay", 0), 1)
        items.append(f"{top}–{bottom} ({p} % sjanse for oppgjør, {top} holder plassen i {stay} %)")
    return items


def _table_row_line(row: dict[str, Any], slug: str, remaining: int) -> str:
    team = short_name(row["team"])
    elo = _number(row["rating"])
    if row.get("points") is None:
        return f"{team} (Elo {elo})"
    parts = [f"{row['position']}. {team}: {row['points']} p", f"Elo {elo}"]
    if remaining > 0:
        if slug == "obosligaen" and row.get("promotion_probability") is not None:
            parts.append(f"{_number(100 * row['promotion_probability'], 1)} % opprykk")
        elif slug == "eliteserien" and row.get("position_probabilities"):
            top = row["position_probabilities"][0]
            if top >= 0.01:
                parts.append(f"{_number(100 * top, 1)} % gull")
        if row.get("relegation_probability") is not None and row["relegation_probability"] >= 0.01:
            parts.append(f"{_number(100 * row['relegation_probability'], 1)} % nedrykk")
    return ", ".join(parts)


_MONTHS = ("januar", "februar", "mars", "april", "mai", "juni", "juli", "august",
           "september", "oktober", "november", "desember")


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
            year, month, day = (int(part) for part in fixture["date"].split("-"))
            items.append(f"Dommeroppsett {short_name(fixture['home'])}–{short_name(fixture['away'])} "
                         f"({day}. {_MONTHS[month - 1]} {year}): {referee}")
    stats: dict[str, list[int]] = {}   # name -> [matches, cards, first season, last season]
    for row in data.get("matches") or []:
        if row[3] != 0:
            continue
        one = stats.setdefault(names[row[4]], [0, 0, row[2], row[2]])
        one[0] += 1
        one[1] += sum(row[11:15])
        one[2], one[3] = min(one[2], row[2]), max(one[3], row[2])
    active = sorted((name for name, one in stats.items() if one[3] >= season), key=lambda name: (-stats[name][0], name))
    for name in active:
        matches, cards, first, _ = stats[name]
        items.append(f"{name}: {matches} {'kamp' if matches == 1 else 'kamper'} i Eliteserien siden {first}, {_number(cards / matches, 1)} kort per kamp")
    return items


REF_PAGE_FROM = 10  # Eliteserien matches before a referee gets a page; refereePageNames in explore-referees-data.js


def _referee_pages(data_dir: Path, body: dict[str, Any]) -> list[dict[str, Any]]:
    """One page per referee with REF_PAGE_FROM Eliteserien matches or more in `referees.json`, most
    matches first: path, name, title, description and the noscript lines (the seasons, the latest
    matches). Rows: [match_id, date, season, league_idx, ref_idx, home_id, away_id, home_goals,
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
        description = f"{stats} og {_number(reds, 2)} røde kort per kamp."
        upcoming = sorted((f for mid, ref in (data.get("upcoming") or {}).items()
                           if ref == name and (f := fixtures.get(str(mid)))), key=lambda f: f["date"])
        items = []
        if upcoming:
            f = upcoming[0]
            year, month, day = (int(part) for part in f["date"].split("-"))
            next_text = f"{short_name(f['home'])}–{short_name(f['away'])} {day}. {_MONTHS[month - 1]} {year}"
            # The next match leads: Google cuts a description near 155 characters, and
            # "hvem dømmer X–Y" is the search that finds this page; the red cards give way.
            description = f"Dømmer {next_text}. {stats}."
            items.append(f"Neste kamp: {next_text}")
        seasons: dict[int, list[int]] = {}
        for row in rows:
            one = seasons.setdefault(row[2], [0, 0])
            one[0] += 1
            one[1] += sum(row[11:15])
        for season, (n, c) in sorted(seasons.items(), reverse=True):
            items.append(f"{season}: {n} {'kamp' if n == 1 else 'kamper'}, {_number(c / n, 1)} kort per kamp")
        for row in rows[::-1][:10]:
            year, month, day = (int(part) for part in row[1].split("-"))
            items.append(f"{day}. {_MONTHS[month - 1]} {year}: {team(row[5])} {row[7]}–{row[8]} {team(row[6])}, "
                         f"{sum(row[11:13])} gule og {sum(row[13:15])} røde kort")
        pages.append({"path": f"/dommer/{club_slug(name)}/", "name": name,
                      "title": f"Dommer {name}: kort og statistikk i Eliteserien", "description": description, "items": items,
                      "card": {"kind": "page", "title": name, "line": "Dommer i Eliteserien", "tiles": [
                          (str(len(rows)), f"kamper siden {first}"), (_number(cards, 1), "kort per kamp"),
                          (_number(league_cards, 1), "snittet i ligaen")]}})
    return pages


def _day(date: str) -> str:
    year, month, day = (int(part) for part in date.split("-"))
    return f"{day}. {_MONTHS[month - 1]} {year}"


def _club_card(row: dict[str, Any], body: dict[str, Any], league_name: str) -> dict[str, Any]:
    season, slug = body["league"]["season"], body["league"]["slug"]
    remaining = (body.get("model") or {}).get("matches_remaining") or 0
    tiles = [(_number(row["rating"]), "Elo-rating")]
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


def _match_pages(report: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """A page per match in a season's report: the odds before it, the score after."""
    pages = []
    for slug, body in report.items():
        league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
        season = body["league"]["season"]
        for match in [*(body.get("fixtures") or []), *(body.get("results") or [])]:
            if not match.get("match_id") or not match.get("date"):
                continue
            home, away = short_name(match["home"]), short_name(match["away"])
            day = _day(match["date"])
            where = f"{league_name}, runde {match['round']}" if match.get("round") else league_name
            card = {"kind": "match", "home": (match.get("home_id"), home), "away": (match.get("away_id"), away), "line": where}
            if match.get("home_goals") is not None:
                score = f"{match['home_goals']}–{match['away_goals']}"
                xg = f"xG {_number(match['xg'][0], 1)}–{_number(match['xg'][1], 1)}" if match.get("xg") else ""
                title = f"{home}–{away} {score}, {day} — EliteTracker"
                description = f"{home}–{away} endte {score} i {where} ({day}){f', med {xg}' if xg else ''}. Kampen i tall."
                card |= {"middle": score, "line": f"{where} · {day}", "under": xg}
                items = [_result_line(match)]
            else:
                title = f"{home}–{away}, {day} — EliteTracker"
                items = [_fixture_line(match)]
                description = f"{home}–{away} i {where}, {day}."
                card |= {"middle": match.get("time") or "–", "under": day}
                if match.get("home_win") is not None:
                    odds = [match["home_win"], match["draw"], match["away_win"]]
                    h, d, a = (_number(100 * p) for p in odds)
                    description += f" Modellens odds: {home} {h} %, uavgjort {d} %, {away} {a} %."
                    card["odds"] = odds
            path = f"/kamp/{season}/{match['match_id']}/"
            pages.append((path, {
                "title": title, "description": description, "heading": f"{home}–{away}", "items": items, "card": card,
                "route": {"view": "match", "match": str(match["match_id"]), "season": str(season), "league": slug}}))
    return pages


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
    written: list[str] = []
    pending: list[tuple[str, dict[str, Any]]] = []

    def put(path: str, **page: Any) -> None:
        pending.append((path, page))
        written.append(path)

    season = report["eliteserien"]["league"]["season"]
    home = ("/", "EliteTracker")
    league_groups: list[dict[str, Any]] = []
    for slug, body in report.items():
        league_name = LEAGUE_NAMES.get(slug, body["league"]["name"])
        league_path = "/" if slug == "eliteserien" else f"/{club_slug(league_name)}/"
        ordered = sorted(body["table"], key=lambda row: row["position"])
        if slug != "eliteserien":  # the first division is the front page, "/"
            try:  # a division's own search title, as app.js shows it
                title = norwegian_copy(i18n_source, f"meta.title.{slug}").replace("{season}", str(season))
            except KeyError:
                title = f"{league_name} {season}: rating, odds og tabellprognose — EliteTracker"
            description = (f"Tabell, odds for hver kamp og sjansen for opprykk, kvalik og nedrykk for hvert lag "
                           f"i {league_name} {season}. Beregnet med Elo og xG, oppdatert etter hver runde.")
            remaining = (body.get("model") or {}).get("matches_remaining") or 0
            items = [_table_row_line(row, slug, remaining) for row in ordered]
            for f in sorted(body.get("fixtures") or [], key=lambda x: x.get("date", ""))[:5]:
                items.append(_fixture_line(f, "Kommende kamp "))
            put(league_path, card=_league_card(body, league_name), title=title, description=description,
                route={"league": slug}, heading=f"{league_name} {season}", items=items,
                jsonld=[breadcrumbs([home, (league_path, league_name)])])
        division_clubs: list[tuple[str, str]] = []
        for row in ordered:
            team = short_name(row["team"])
            path = f"/klubb/{club_slug(team)}/"
            division_clubs.append((path, team))
            title, description = _club_copy(row, body, league_name)
            team_ld = {"@type": "SportsTeam", "name": team, "sport": "Soccer", "url": f"{SITE}{path}",
                       "memberOf": {"@type": "SportsOrganization", "name": league_name}}
            if team != row["team"]:
                team_ld["alternateName"] = row["team"]
            put(path, card=_club_card(row, body, league_name), title=title, description=description,
                route={"league": slug, "view": "team", "team": team}, heading=f"{team} {season}",
                items=_club_items(row, body, league_name),
                jsonld=[team_ld, breadcrumbs([home, (league_path, league_name), (path, team)])])
        league_groups.append({
            "title": f"{league_name} {season}",
            "href": league_path,
            "clubs": True,
            "items": sorted(division_clubs, key=lambda pair: _nb_sort_key(pair[1])),
        })
    first = report["eliteserien"]
    tool_links: list[tuple[str, str, str]] = []
    for item, slug in EXPLORE.items():
        name = norwegian_copy(i18n_source, f"explore.{item}.title")
        description = norwegian_copy(i18n_source, f"explore.{item}.desc")
        tool_links.append((f"/utforsk/{slug}/", name, f"explore.{item}.title"))
        try:  # a tool's own search title, as app.js shows it
            tool_title = norwegian_copy(i18n_source, f"explore.{item}.seo").replace("{season}", str(season))
        except KeyError:
            tool_title = f"{name} — {first['league']['name']} {season} — EliteTracker"
        put(f"/utforsk/{slug}/", card={"kind": "page", "title": name, "line": description}, title=tool_title,
            description=description, route={"view": "explore", "viz": item}, heading=name,
            items=_referee_items(data_dir, first) if item == "referees"
            else _playoff_items(first) if item == "playoff" else None,
            jsonld=[breadcrumbs([home, (f"/utforsk/{slug}/", name)])])

    # Main views with clean static paths for SEO and analytics.
    first_remaining = (first.get("model") or {}).get("matches_remaining") or 0
    first_ordered = sorted(first["table"], key=lambda r: r["position"])
    table_items = [_table_row_line(r, "eliteserien", first_remaining) for r in first_ordered]
    put(f"/{VIEWS['table']}/", card=_league_card(first, first["league"]["name"]),
        title=f"Tabell {first['league']['name']} {season}: poeng, rating og prognose — EliteTracker",
        description=(f"Live tabell, forventede poeng (xPts), Elo-rating og plasseringssjanser for alle lag i "
                     f"{first['league']['name']} {season}."),
        route={"view": "table"}, heading=f"Tabell {first['league']['name']} {season}",
        items=table_items, jsonld=[breadcrumbs([home, (f"/{VIEWS['table']}/", "Tabell")])])

    first_fixtures = sorted(first.get("fixtures") or [], key=lambda x: x.get("date", ""))
    if first_fixtures:
        match_items = [_fixture_line(f) for f in first_fixtures[:10]]
    else:
        first_results = sorted(
            (m for m in (first.get("results") or []) if m.get("home_goals") is not None),
            key=lambda x: x.get("date", ""), reverse=True,
        )
        match_items = [_result_line(m) for m in first_results[:10]]
    put(f"/{VIEWS['matches']}/", card={"kind": "page", "title": "Kamper og odds",
                                         "line": f"Modellens odds for hver kamp i {first['league']['name']} {season}, og alle resultatene"},
        title=f"Kamper og odds i {first['league']['name']} {season} — EliteTracker",
        description=(f"Kommende kamper, modellens kampodds, forventede mål (xG) og spilte resultater i "
                     f"{first['league']['name']} {season}."),
        route={"view": "matches"}, heading=f"Kamper i {first['league']['name']} {season}",
        items=match_items or None, jsonld=[breadcrumbs([home, (f"/{VIEWS['matches']}/", "Kamper")])])

    put(f"/{VIEWS['compare']}/", card={"kind": "page", "title": "Sammenlign klubber",
                                         "line": "To klubber side om side: odds, rating og innbyrdes oppgjør"},
        title=f"Sammenlign klubber i Eliteserien og OBOS-ligaen {season} — EliteTracker",
        description=(f"Sammenlign to klubber i Eliteserien og OBOS-ligaen {season}: kampodds, 6x6 resultatmatrise, "
                     f"forventede mål (xG), Elo-historikk og innbyrdes oppgjør."),
        route={"view": "compare"}, heading=f"Sammenlign klubber {season}",
        jsonld=[breadcrumbs([home, (f"/{VIEWS['compare']}/", "Sammenlign")])])

    # A page per referee, under the Dommere tool in the breadcrumbs.
    referee_links: list[tuple[str, str]] = []
    hub = (f"/utforsk/{EXPLORE['referees']}/", norwegian_copy(i18n_source, "explore.referees.title"))
    for page in _referee_pages(data_dir, first):
        referee_links.append((page["path"], page["name"]))
        person = {"@type": "Person", "name": page["name"], "jobTitle": "Fotballdommer", "url": f"{SITE}{page['path']}"}
        put(page["path"], card=page["card"], title=page["title"], description=page["description"],
            route={"view": "referee", "ref": page["name"]}, heading=page["name"], items=page["items"],
            jsonld=[person, breadcrumbs([home, hub, (page["path"], page["name"])])])

    # The prediction game is a view of the app like the rest (app.js loads its code when it opens).
    put("/predict/", card={"kind": "page", "title": "Predict", "line": norwegian_copy(i18n_source, "predict.tagline")}, title=f"Predict: tipp kampene i Eliteserien og OBOS-ligaen {season} — EliteTracker",
        description=norwegian_copy(i18n_source, "predict.tagline"), route={"view": "predict"}, heading="Predict")

    view_links = [
        (f"/{VIEWS['table']}/", "Tabell", "tab.table"),
        (f"/{VIEWS['matches']}/", "Kamper", "tab.matches"),
        (f"/{VIEWS['compare']}/", "Sammenlign", "tab.compare"),
        ("/predict/", "Predict", "tab.predict"),
    ]
    links_html = links_block(league_groups + [
        {"title": "Sider", "items": view_links},
        {"title": "Utforsk", "title_i18n": "tab.explore", "items": tool_links},
        {"title": "Dommere", "title_i18n": "footer.referees", "href": hub[0],
         "items": sorted(referee_links, key=lambda pair: _nb_sort_key(pair[1]))},
    ])
    template = with_links(template, links_html)
    if template != template_path.read_text(encoding="utf-8"):
        template_path.write_text(template, encoding="utf-8")  # the front page gets the same links
    # The matches of this season and the next, for a link to one: not in the sitemap or the link block.
    for path, page in _match_pages(report):
        pending.append((path, page))
    following = data_dir / f"report-{season + 1}.json"
    if following.exists():
        pending += _match_pages(json.loads(following.read_text(encoding="utf-8")))
    cards = ShareCards(site_dir)
    if cards.ready:  # index.html names this one without a version, so the build leaves it as it is
        cards.write("forside", _league_card(first, first["league"]["name"]))
    for path, page in pending:
        card = page.pop("card")
        if cards.ready:
            page["image"] = cards.write(path.strip("/"), card)
        target = site_dir / path.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_page(template, path=path, **page), encoding="utf-8")

    # The newest matchday: it changes when the numbers do, not on every build.
    dates = [m.get("date") for body in report.values() for m in (body["league"].get("matchdays") or [])[-1:]]
    lastmod = max((d for d in dates if d), default=None)
    stamp = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
    urls = [f"{SITE}/"] + [f"{SITE}{path}" for path in written] + [f"{SITE}/model.html"]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{html.escape(url)}</loc>{stamp}</url>\n" for url in urls)
        + "</urlset>\n"
    )
    (site_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    return written
