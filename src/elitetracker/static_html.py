"""The words and figures in a route page's own HTML (pages.py writes the pages).

Two uses of the same pieces:

- **Under the app.** A club, table or match page arrives with its table, odds and links already
  in it, so a reader (and a crawler) has something before the scripts have run. The app hides the
  block on its first draw (`.static`, styles/static.css).
- **Pages of their own**: the fixture lists and the rounds. The app
  draws nothing there but its own header; the block is the page (the view `page` in app.js).

Every text is Norwegian with its English beside it in `data-en`; `applyTranslations` (i18n.js)
swaps them for a reader in English. Numbers take a decimal point in both.
"""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import date as Date
from typing import Any, Callable, Iterable

# The names people use; app.js applies the same table to every payload.
SHORT_NAMES = {
    "Hamarkameratene": "HamKam",
    "Odds Ballklubb": "Odd",
    "Arendal Fotball": "Arendal",
    "Stjørdals Blink": "Blink",
    "FK Haugesund": "Haugesund",
    "Øygarden FK": "Øygarden",
}
LEAGUE_NAMES = {"eliteserien": "Eliteserien", "obosligaen": "OBOS-ligaen"}
MONTHS = ("januar", "februar", "mars", "april", "mai", "juni", "juli", "august",
          "september", "oktober", "november", "desember")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December")
DAYS = ("mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag")
DAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def club_slug(name: str) -> str:
    """`Bodø/Glimt` -> `bodo-glimt`. The same steps as `clubSlug` in app.js."""
    text = name.lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if not unicodedata.category(char).startswith("M"))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def short_name(name: str) -> str:
    return SHORT_NAMES.get(name, name)


def day(iso: str) -> str:
    year, month, number = (int(part) for part in iso.split("-"))
    return f"{number}. {MONTHS[month - 1]} {year}"


def day_en(iso: str) -> str:
    year, month, number = (int(part) for part in iso.split("-"))
    return f"{number} {MONTHS_EN[month - 1]} {year}"


# ---------- addresses ---------------------------------------------------------

def match_path(season: int, match: dict[str, Any]) -> str:
    return f"/kamp/{season}/{match['match_id']}/"


def matches_path(slug: str, season: int, current: int) -> str:
    """The Matches view on a division and a season."""
    return _division_path("kamper", slug) + (f"?season={season}" if season != current else "")


def table_path(slug: str) -> str:
    return _division_path("tabell", slug)


def _division_path(view: str, slug: str) -> str:
    """A view's address: Eliteserien's is the view's own, another division's hangs under it (`routePath` in app.js)."""
    return f"/{view}/" if slug == "eliteserien" else f"/{view}/{club_slug(LEAGUE_NAMES[slug])}/"


def round_path(slug: str, season: int, number: int) -> str:
    return f"/{club_slug(LEAGUE_NAMES[slug])}/{season}/runde-{number}/"


def fixtures_path(slug: str = "eliteserien", team: str | None = None) -> str:
    if team:
        return f"/terminliste/{club_slug(short_name(team))}/"
    return "/terminliste/" if slug == "eliteserien" else f"/terminliste/{club_slug(LEAGUE_NAMES[slug])}/"


# ---------- pieces ------------------------------------------------------------

def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def bi(no: str, en: str) -> str:
    """A text in Norwegian that knows its English; plain when the two are the same."""
    return esc(no) if no == en else f'<span data-en="{esc(en)}">{esc(no)}</span>'


def link(href: str, no: str, en: str | None = None, cls: str = "") -> str:
    return f'<a{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} href="{esc(href)}">{bi(no, en or no)}</a>'


def crest(team_id: Any) -> str:
    return f'<img src="/logos/{esc(team_id)}.webp" alt="" width="20" height="20" loading="lazy">' if team_id else ""


def percent(value: float, digits: int = 0) -> str:
    return f"{100 * value:.{digits}f} %"


def odds_bar(odds: tuple[float, float, float], outcome: int | None = None) -> str:
    """The three chances as one bar; `outcome` (0 home, 1 draw, 2 away) dims the two that did not happen."""
    parts = "".join(
        f'<i class="static-odds__{kind}{"" if outcome in (None, i) else " is-out"}" style="flex-grow:{100 * p:.1f}">'
        f'{percent(p) if p >= 0.12 else ""}</i>'
        for i, (kind, p) in enumerate(zip(("home", "draw", "away"), odds)))
    h, d, a = (percent(p) for p in odds)
    return (f'<span class="static-odds"><span class="visually-hidden">'
            f'{bi(f"Hjemmeseier {h}, uavgjort {d}, borteseier {a}", f"Home win {h}, draw {d}, away win {a}")}</span>'
            f'<span class="static-odds__bar" aria-hidden="true">{parts}</span></span>')


def played(match: dict[str, Any]) -> bool:
    return match.get("home_goals") is not None


def odds_of(match: dict[str, Any], eve: dict[str, tuple] | None = None) -> tuple[float, float, float] | None:
    """The chances before kick-off: a fixture's own, or a played match's from the report of the day before."""
    if match.get("home_win") is not None:
        return match["home_win"], match["draw"], match["away_win"]
    return (eve or {}).get(str(match.get("match_id")))


def outcome_of(match: dict[str, Any]) -> int | None:
    if not played(match):
        return None
    return 0 if match["home_goals"] > match["away_goals"] else 1 if match["home_goals"] == match["away_goals"] else 2


def match_row(match: dict[str, Any], season: int, eve: dict[str, tuple] | None = None) -> str:
    """One match, a link to its page. The spaces between the parts are for a crawler and a copied text; the grid draws none."""
    done = played(match)
    middle = f"{match['home_goals']}–{match['away_goals']}" if done else esc(match.get("time") or "–")
    odds = odds_of(match, eve)
    side = lambda key: f'{crest(match.get(f"{key}_id"))}<b>{esc(short_name(match[key]))}</b>'  # noqa: E731
    return (f'<li><a class="static-match" href="{match_path(season, match)}">'
            f'<span class="static-match__side static-match__side--home">{side("home")}</span> '
            f'<span class="static-match__mid{"" if done else " static-match__mid--time"}">{middle}</span> '
            f'<span class="static-match__side">{side("away")}</span> '
            f'{odds_bar(odds, outcome_of(match)) if odds else ""}</a></li>')


def in_order(matches: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((m for m in matches if m.get("match_id") and m.get("date")),
                  key=lambda m: (m["date"], m.get("time") or "", str(m["match_id"])))


def match_list(matches: Iterable[dict[str, Any]], season: int, *, eve: dict[str, tuple] | None = None,
               newest_first: bool = False, rounds: str | None = None, row: Callable[[dict[str, Any]], str] | None = None) -> str:
    """Matches under their dates. `rounds` (a division) names each date's round, with a link to it; `row` draws a match its own way."""
    ordered = in_order(matches)
    if newest_first:
        ordered.reverse()
    out, last = [], None
    for match in ordered:
        if match["date"] != last:
            if last:
                out.append("</ul>")
            when = Date.fromisoformat(match["date"])
            name = bi(f"{DAYS[when.weekday()].capitalize()} {when.day}. {MONTHS[when.month - 1]}",
                      f"{DAYS_EN[when.weekday()]} {when.day} {MONTHS_EN[when.month - 1]}")
            number = match.get("round")
            tag = " " + link(round_path(rounds, season, number), f"Runde {number}", f"Round {number}") if rounds and number else ""
            out.append(f'<h3 class="static-date"><time datetime="{match["date"]}">{name}</time>{tag}</h3><ul class="static-matches">')
            last = match["date"]
        out.append(row(match) if row else match_row(match, season, eve))
    return "".join(out) + ("</ul>" if last else "")


def card(title_no: str, title_en: str, body: str, more: str = "") -> str:
    return (f'<section class="static-card"><div class="static-card__head"><h2>{bi(title_no, title_en)}</h2>{more}</div>'
            f"{body}</section>") if body else ""


def facts(rows: Iterable[tuple[str, str, str]]) -> str:
    """(Norwegian label, English label, figure as HTML) tiles."""
    items = "".join(f"<div><dt>{bi(no, en)}</dt><dd>{value}</dd></div>" for no, en, value in rows)
    return f'<dl class="static-facts">{items}</dl>' if items else ""


def _tone(position: int, bands: list[dict[str, Any]]) -> str:
    return next((band["tone"] for band in bands or [] if band["first"] <= position <= band["last"]), "")


def table(body: dict[str, Any], team_id: Any = None) -> str:
    """A division's table: points once matches are played, the expected points before. Every club is a link."""
    slug = body["league"]["slug"]
    remaining = (body.get("model") or {}).get("matches_remaining") or 0
    begun = any(row.get("played") for row in body["table"])
    rows = sorted(body["table"], key=(lambda r: r["position"]) if begun else (lambda r: -(r.get("expected_points") or 0)))
    top_no, top_en = ("Opprykk", "Promoted") if slug == "obosligaen" else ("Gull", "Title")
    heads = [("#", "#"), ("Lag", "Team")]
    heads += [("K", "P"), ("MF", "GD"), ("P", "Pts")] if begun else [("Rating", "Rating"), ("Ventet P", "Exp. pts")]
    heads += [(top_no, top_en), ("Nedrykk", "Down")] if remaining else ([("Rating", "Rating")] if begun else [])
    out = []
    for place, row in enumerate(rows, 1):
        name = short_name(row["team"])
        cells = []
        if begun:
            gd = row.get("goal_difference")
            cells += [row.get("played", ""), f"{gd:+d}".replace("-", "−") if gd is not None else "", f"<b>{row.get('points', '')}</b>"]
        else:
            cells += [f"{row['rating']:.0f}", f"<b>{row.get('expected_points') or 0:.0f}</b>"]
        if remaining:
            top = row.get("promotion_probability") if slug == "obosligaen" else row["position_probabilities"][0]
            cells += [percent(p) if p is not None and p >= 0.005 else "–" for p in (top, row.get("relegation_probability"))]
        elif begun:
            cells.append(f"{row['rating']:.0f}")
        here = " class=\"is-here\"" if team_id is not None and str(row.get("team_id")) == str(team_id) else ""
        out.append(f'<tr{here}><td class="static-tone--{_tone(place, body["league"].get("bands"))}">{place}</td>'
                   f'<th scope="row"><a href="/klubb/{club_slug(name)}/">{crest(row.get("team_id"))}{esc(name)}</a></th>'
                   + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
    head = "".join(f'<th scope="col">{bi(no, en)}</th>' for no, en in heads)
    return f'<table class="static-table"><thead><tr>{head}</tr></thead><tbody>{"".join(out)}</tbody></table>'


def ratings(rows: list[dict[str, Any]]) -> str:
    """Clubs by rating, whatever division they are in."""
    body = "".join(f'<tr><td>{place}</td><th scope="row"><a href="/klubb/{club_slug(short_name(row["team"]))}/">{crest(row.get("team_id"))}'
                   f'{esc(short_name(row["team"]))}</a></th><td><b>{row["rating"]:.0f}</b></td></tr>' for place, row in enumerate(rows, 1))
    return f'<table class="static-table"><thead><tr><th scope="col">#</th><th scope="col">{bi("Lag", "Team")}</th><th scope="col">Rating</th></tr></thead><tbody>{body}</tbody></table>'


def figures(heads: Iterable[tuple[str, str]], rows: Iterable[str], cls: str = "") -> str:
    head = "".join(f'<th scope="col">{bi(no, en)}</th>' for no, en in heads)
    return f'<table class="static-table{" " + cls if cls else ""}"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def referee_seasons(seasons: dict[int, list[int]]) -> str:
    """Season -> [matches, yellow cards, red cards], newest first."""
    return figures((("Sesong", "Season"), ("Kamper", "Matches"), ("Gule", "Yellow"), ("Røde", "Red"), ("Kort per kamp", "Cards a match")),
                    (f'<tr><th scope="row">{season}</th><td>{n}</td><td>{yellow}</td><td>{red}</td><td><b>{(yellow + red) / n:.1f}</b></td></tr>'
                     for season, (n, yellow, red) in sorted(seasons.items(), reverse=True)), "static-table--named")


def referee_matches(rows: Iterable[list[Any]], team: Callable[[Any], str]) -> str:
    """A referee's matches (rows of `referees.json`), each a link to its page."""
    return figures((("Kamp", "Match"), ("Dato", "Date"), ("Gule", "Yellow"), ("Røde", "Red")),
                    (f'<tr><th scope="row"><a href="/kamp/{row[2]}/{esc(row[0])}/">{esc(team(row[5]))} {row[7]}–{row[8]} {esc(team(row[6]))}</a></th>'
                     f'<td><time datetime="{row[1]}">{bi(day(row[1]), day_en(row[1]))}</time></td><td>{sum(row[11:13])}</td><td>{sum(row[13:15])}</td></tr>'
                     for row in rows))


def paragraphs(items: Iterable[str], links: dict[str, str | None] | None = None) -> str:
    """The plain lines a page has always had for a reader without scripts. `links` gives a name (a line's first
    or last words, by the colon) the page it leads to."""
    def line(item: str) -> str:
        first, colon, rest = item.partition(": ")
        for name in (first, rest):
            if colon and (links or {}).get(name):
                return esc(item).replace(esc(name), f'<a href="{esc(links[name])}">{esc(name)}</a>', 1)
        return esc(item)
    rows = "".join(f"<li>{line(item)}</li>" for item in items)
    return f'<ul class="static-lines">{rows}</ul>' if rows else ""


def article(heading: str, lead: str, *parts: str, heading_en: str | None = None, lead_en: str | None = None) -> str:
    """The block under the app: a heading, a line and the cards."""
    return (f'<h1>{bi(heading, heading_en or heading)}</h1><p class="static-lead">{bi(lead, lead_en or lead)}</p>'
            + "".join(parts))


def trail(steps: list[tuple[str | None, str, str]]) -> str:
    """Breadcrumbs a reader can use: (address, Norwegian, English), the last without an address."""
    items = "".join(f"<li>{link(href, no, en) if href else f'<span aria-current={chr(34)}page{chr(34)}>{bi(no, en)}</span>'}</li>"
                    for href, no, en in steps)
    return f'<nav class="static-trail" aria-label="Sti"><ol>{items}</ol></nav>'


def season_steps(body: dict[str, Any], listed: bool) -> list[tuple[str, str, str]]:
    """The way down to a season's rounds and matches. The fixture list is a step only for the season it
    holds (`listed`): an earlier season's rounds hang under that season's matches."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    current = body["league"].get("current_season", season)
    if not listed:
        return [(matches_path(slug, season, current), f"Kamper {season}", f"Matches {season}")]
    return [(matches_path(slug, current, current), "Kamper", "Matches"),
            (fixtures_path(slug), f"Terminliste {season}", f"Fixtures {season}")]


# ---------- a season's fixtures and rounds ------------------------------------

def all_matches(body: dict[str, Any]) -> list[dict[str, Any]]:
    return in_order([*(body.get("results") or []), *(body.get("fixtures") or [])])


def rounds_of(body: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    rounds: dict[int, list[dict[str, Any]]] = {}
    for match in all_matches(body):
        if match.get("round"):
            rounds.setdefault(int(match["round"]), []).append(match)
    return dict(sorted(rounds.items()))


def current_round(rounds: dict[int, list[dict[str, Any]]]) -> int | None:
    """The first round with a match to play, else the last one."""
    return next((n for n, ms in rounds.items() if not all(played(m) for m in ms)), max(rounds, default=None))


def round_strip(slug: str, season: int, rounds: dict[int, list[dict[str, Any]]], here: int | None = None, *, jump: bool = False) -> str:
    """Every round's number: its page, or (`jump`) its place further down the page."""
    items = "".join(
        f'<li><a href="{f"#runde-{n}" if jump else round_path(slug, season, n)}"{" aria-current=" + chr(34) + "page" + chr(34) if n == here else ""}'
        f'{" class=" + chr(34) + "is-played" + chr(34) if all(played(m) for m in ms) else ""}>{n}</a></li>'
        for n, ms in rounds.items())
    return f'<ol class="static-rounds">{items}</ol>' if items else ""


def _span(matches: list[dict[str, Any]]) -> tuple[str, str]:
    """`13.–14. mars 2027` for the dates of a round (the bulk of it: a match moved by weeks does not stretch it)."""
    days = sorted(m["date"] for m in matches)
    middle = Date.fromisoformat(days[len(days) // 2])
    days = [d for d in days if abs((Date.fromisoformat(d) - middle).days) <= 4]
    first, last = Date.fromisoformat(days[0]), Date.fromisoformat(days[-1])
    if first == last:
        return day(days[0]), day_en(days[0])
    if first.month == last.month:
        return f"{first.day}.–{day(days[-1])}", f"{first.day}–{day_en(days[-1])}"
    return (f"{first.day}. {MONTHS[first.month - 1]}–{day(days[-1])}",
            f"{first.day} {MONTHS_EN[first.month - 1]} – {day_en(days[-1])}")


def match_fact(match: dict[str, Any], season: int, note_no: str, note_en: str) -> str:
    names = f"{short_name(match['home'])}–{short_name(match['away'])}"
    if played(match):
        names = f"{short_name(match['home'])} {match['home_goals']}–{match['away_goals']} {short_name(match['away'])}"
    return f'<a href="{match_path(season, match)}">{esc(names)}</a><small>{bi(note_no, note_en)}</small>'


def round_facts(matches: list[dict[str, Any]], season: int, eve: dict[str, tuple]) -> str:
    """What stands out in a round: before it the closest match, the clearest favourite and the one that
    matters most; after it the goals, the biggest surprise and the widest gap to the chances created."""
    rows: list[tuple[str, str, str]] = []
    ahead = [m for m in matches if not played(m) and odds_of(m)]
    done = [m for m in matches if played(m)]
    if done:
        goals = sum(m["home_goals"] + m["away_goals"] for m in done)
        homes, draws, aways = (sum(outcome_of(m) == i for m in done) for i in range(3))
        rows.append(("Mål", "Goals", f"{goals}<small>{bi(f'{goals / len(done):.1f} per kamp', f'{goals / len(done):.1f} a match')}</small>"))
        rows.append(("Hjemme, uavgjort, borte", "Home, draw, away", f"{homes}–{draws}–{aways}"))
        known = [(odds_of(m, eve)[outcome_of(m)], m) for m in done if odds_of(m, eve)]
        if known:
            p, m = min(known, key=lambda pair: (pair[0], str(pair[1]["match_id"])))
            rows.append(("Største overraskelse", "Biggest surprise", match_fact(m, season, f"{percent(p)} sjanse før kampen", f"{percent(p)} chance before the match")))
        with_xg = [m for m in done if m.get("xg")]
        if with_xg:
            m = max(with_xg, key=lambda m: abs((m["home_goals"] - m["away_goals"]) - (m["xg"][0] - m["xg"][1])))
            xg = f"xG {m['xg'][0]:.1f}–{m['xg'][1]:.1f}"
            rows.append(("Lengst fra sjansene", "Furthest from the chances", match_fact(m, season, xg, xg)))
    if len(ahead) > 1 and not done:
        close = min(ahead, key=lambda m: abs(m["home_win"] - m["away_win"]))
        rows.append(("Jevneste kamp", "Closest match", match_fact(
            close, season, f"{percent(close['home_win'])} mot {percent(close['away_win'])}", f"{percent(close['home_win'])} to {percent(close['away_win'])}")))
        best = max(ahead, key=lambda m: max(m["home_win"], m["away_win"]))
        side = "home" if best["home_win"] >= best["away_win"] else "away"
        team, p = short_name(best[side]), percent(best[f"{side}_win"])
        rows.append(("Klareste favoritt", "Clearest favourite", match_fact(best, season, f"{team} {p}", f"{team} {p}")))
        if any(m.get("swing") for m in ahead):
            big = max(ahead, key=lambda m: m.get("swing") or 0)
            rows.append(("Mest å si for tabellen", "Most at stake", match_fact(big, season, day(big["date"]), day_en(big["date"]))))
    return facts(rows)


def round_page(body: dict[str, Any], number: int, rounds: dict[int, list[dict[str, Any]]],
               eve: dict[str, tuple], listed: bool = True) -> dict[str, Any]:
    """Title, description and block for one round: the odds before it, the recap after."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league, matches = LEAGUE_NAMES[slug], rounds[number]
    done = all(played(m) for m in matches)
    when_no, when_en = _span(matches)
    heading, heading_en = f"{league} runde {number}, {season}", f"{league} round {number}, {season}"
    if done:
        goals = sum(m["home_goals"] + m["away_goals"] for m in matches)
        title = f"{league} runde {number} {season}: alle resultatene"
        lead = f"{len(matches)} kamper, {goals} mål. Spilt {when_no}."
        lead_en = f"{len(matches)} matches, {goals} goals. Played {when_en}."
        description = f"Alle resultatene i runde {number} av {league} {season} ({when_no}): {goals} mål, xG og hvor overraskende hver kamp var."
    else:
        title = f"{league} runde {number} {season}: kamper og odds"
        lead = f"{len(matches)} kamper, {when_no}. Stolpen er modellens sjanse for hjemmeseier, uavgjort og borteseier."
        lead_en = f"{len(matches)} matches, {when_en}. The bar is the model's chance of a home win, a draw and an away win."
        top = in_order(matches)[0]
        description = (f"Kampene i runde {number} av {league} {season} ({when_no}) med modellens odds for hver kamp, "
                       f"fra {short_name(top['home'])}–{short_name(top['away'])} og ut.")
    around = "".join(
        f'<a class="static-step" href="{round_path(slug, season, n)}">{bi(no, en)}</a>'
        for n, no, en in ((number - 1, f"← Runde {number - 1}", f"← Round {number - 1}"),
                          (number + 1, f"Runde {number + 1} →", f"Round {number + 1} →")) if n in rounds)
    block = (trail([*season_steps(body, listed), (None, f"Runde {number}", f"Round {number}")])
             + article(heading, lead, f'<nav class="static-steps" aria-label="Runder">{around}</nav>' if around else "",
                       round_facts(matches, season, eve),
                       f'<div class="static-card">{match_list(matches, season, eve=eve)}</div>',
                       card("Alle rundene", "Every round", round_strip(slug, season, rounds, number)),
                       heading_en=heading_en, lead_en=lead_en))
    return {"title": f"{title} — EliteTracker", "description": description, "heading": heading, "block": block,
            "title_en": f"{heading_en} — EliteTracker", "when": when_no, "done": done}


def fixtures_page(body: dict[str, Any], team: dict[str, Any] | None = None) -> dict[str, Any]:
    """A division's fixture list, or one club's."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league, rounds = LEAGUE_NAMES[slug], rounds_of(body)
    matches = all_matches(body)
    if team:
        name, tid = short_name(team["team"]), str(team.get("team_id"))
        matches = [m for m in matches if tid in (str(m.get("home_id")), str(m.get("away_id")))]
        heading, heading_en = f"{name}: terminliste {season}", f"{name}: fixtures {season}"
        title, what = f"{name} terminliste {season}", f"Terminliste for {name} i {league} {season}: alle {len(matches)} seriekampene"
    else:
        heading, heading_en = f"Terminliste {league} {season}", f"{league} fixtures {season}"
        title, what = f"Terminliste {league} {season}", f"Terminliste for {league} {season}: alle {len(matches)} kampene"
    ahead = [m for m in matches if not played(m)]
    # A search result shows some 60 letters of the title and 155 of the description. "kamper" is what readers type beside "terminliste".
    title += ": kamper og odds" if ahead else ": alle resultatene"
    description = f"{what} med {'dato, klokkeslett og odds' if ahead else 'dato og resultat'}{'' if team else ', runde for runde'}."
    lead = bi(f"{len(matches)} kamper.", f"{len(matches)} matches.")
    if ahead:
        first = in_order(ahead)[0]
        at, at_en = (f" kl. {first['time']}", f" at {first['time']}") if first.get("time") else ("", "")
        # Before the first match the question is when it starts ("når begynner obos ligaen 2027").
        fresh = len(ahead) == len(matches)
        start, start_en = ("Første kamp", "First match") if team else ("Seriestart", "The season starts")
        description += (f" {start if fresh else 'Neste kamp'}: {short_name(first['home'])}–{short_name(first['away'])}"
                        f" {day(first['date']).rsplit(' ', 1)[0]}{at}.")
        lead = (bi(*((f"{len(ahead)} kamper. {start}:", f"{len(ahead)} matches. {start_en}:") if fresh
                     else (f"{len(ahead)} kamper igjen. Neste:", f"{len(ahead)} matches left. Next:"))) + " "
                + link(match_path(season, first), f"{short_name(first['home'])}–{short_name(first['away'])}")
                + bi(f", {day(first['date'])}{at}.", f", {day_en(first['date'])}{at_en}."))
    # The division on show is a link too on a club's list: there it leads up to the whole list.
    here = "true" if team else "page"
    divisions = "".join(f'<a href="{fixtures_path(s)}"{f" aria-current={chr(34)}{here}{chr(34)}" if s == slug else ""}>{esc(name)}</a>'
                        for s, name in LEAGUE_NAMES.items())
    clubs = "".join(f'<li><a href="{fixtures_path(team=row["team"])}"{" aria-current=" + chr(34) + "page" + chr(34) if team and row is team else ""}>'
                    f'{crest(row.get("team_id"))}{esc(short_name(row["team"]))}</a></li>'
                    for row in sorted(body["table"], key=lambda r: short_name(r["team"]).casefold().translate(str.maketrans({"æ": "{", "ø": "|", "å": "}"}))))
    steps = season_steps(body, True)
    parts = [trail([*steps, (None, name, name)] if team else [*steps[:-1], (None, *steps[-1][1:])]),
             f'<h1>{bi(heading, heading_en)}</h1><p class="static-lead">{lead}</p>',
             f'<div class="static-links"><nav class="static-switch" aria-label="Divisjon">{divisions}</nav>'
             + (link(f"/klubb/{club_slug(name)}/", f"Klubbsiden til {name}", f"{name}'s club page", "static-more") if team else "") + "</div>",
             card("Velg klubb", "Pick a club", f'<ul class="static-clubs">{clubs}</ul>')]
    # What is to come stands first, so a reader in August does not start in March; then what is played, latest first.
    done = [m for m in matches if played(m)]
    if team:
        for title_no, title_en, own, back in (("Kampene som gjenstår", "Matches left", ahead, False), ("Spilte kamper", "Played", done, True)):
            listed = match_list(own, season, rounds=slug, newest_first=back)
            parts.append(card(title_no, title_en, listed) if ahead and done else f'<div class="static-card">{listed}</div>' if own else "")
    else:
        # A round stands at the middle of its matches left: one brought forward does not pull the rest along, and
        # one postponed, alone in its round, waits for its own date.
        left = {n: sorted(m["date"] for m in ms if not played(m)) for n, ms in rounds.items()}
        coming = {n: days[len(days) // 2] for n, days in left.items() if days}
        order = sorted(coming, key=lambda n: (coming[n], n))
        over = [n for n in reversed(rounds) if n not in coming]
        cards = "".join(
            card(f"Runde {n}", f"Round {n}", match_list(rounds[n], season), link(round_path(slug, season, n), f"Se runde {n}", f"See round {n}"))
            .replace("<section ", f'<section id="runde-{n}" ', 1) for n in [*order, *over])
        strip = round_strip(slug, season, rounds, jump=True)
        parts.append(f'<div class="static-season"><nav class="static-jump" aria-label="Runder">{strip}</nav>{cards}</div>' if cards else "")
    return {"title": f"{title} — EliteTracker", "title_en": f"{heading_en} — EliteTracker", "description": description,
            "heading": heading, "block": "".join(parts)}


# ---------- the blocks under the app ------------------------------------------

def _involving(matches: Iterable[dict[str, Any]], team_id: Any) -> list[dict[str, Any]]:
    return [m for m in matches if str(team_id) in (str(m.get("home_id")), str(m.get("away_id")))]


def league_block(body: dict[str, Any], heading: str, lead: str, following: dict[str, Any] | None = None) -> str:
    """The front page of a division, its table page and Matches: the table and the next matches (from the
    next season's list once this one is played out)."""
    slug = body["league"]["slug"]
    source = body if body.get("fixtures") else following
    parts = [card("Tabell", "Table", table(body), link(table_path(slug), "Hele tabellen", "Full table"))]
    if source and source.get("fixtures"):
        season = source["league"]["season"]
        rounds = rounds_of(source)
        number = current_round(rounds)
        if number:
            parts.append(card(f"Runde {number}, {season}", f"Round {number}, {season}", match_list(rounds[number], season),
                              link(fixtures_path(slug), f"Terminliste {season}", f"Fixtures {season}")))
            parts.append(card(f"Rundene i {season}", f"The rounds of {season}", round_strip(slug, season, rounds)))
    return article(heading, lead, *parts)


def club_block(row: dict[str, Any], body: dict[str, Any], heading: str, lead: str, lines: list[str],
               following: dict[str, Any] | None = None) -> str:
    season, tid = body["league"]["season"], row.get("team_id")
    ahead = in_order(_involving(body.get("fixtures") or [], tid))[:5]
    ahead_season = season
    if not ahead and following:
        ahead, ahead_season = in_order(_involving(following.get("fixtures") or [], tid))[:5], following["league"]["season"]
    recent = in_order(_involving(body.get("results") or [], tid))[-5:]
    more = link(fixtures_path(team=row["team"]), f"Terminliste {ahead_season}", f"Fixtures {ahead_season}", "static-more") if following or body.get("fixtures") else ""
    return article(heading, lead, paragraphs(lines[:2]),
                   card("Neste kamper", "Next matches", match_list(ahead, ahead_season), more),
                   card("Siste kamper", "Latest matches", match_list(recent, season, newest_first=True)),
                   card("Tabell", "Table", table(body, tid)))


def match_block(match: dict[str, Any], body: dict[str, Any], heading: str, lead: str,
                earlier: list[tuple[int, dict[str, Any]]], recent: Any, listed: bool = True,
                referee: tuple[str, str | None] | None = None) -> str:
    """One match: its odds or score, how the two clubs stand, their latest matches and earlier meetings.
    `earlier` is (season, match); `recent(team_id)` gives a club's latest as the same pairs;
    `referee` is the referee's name and page."""
    season, slug = body["league"]["season"], body["league"]["slug"]
    rows = {str(r.get("team_id")): r for r in body["table"]}
    home, away = rows.get(str(match.get("home_id"))), rows.get(str(match.get("away_id")))
    parts = [f'<div class="static-card"><ul class="static-matches">{match_row(match, season)}</ul></div>']
    tiles: list[tuple[str, str, str]] = []
    for row in (home, away):
        if row:
            name = short_name(row["team"])
            note = (f"{row['position']}. plass, {row['points']} p", f"no. {row['position']}, {row['points']} pts") if row.get("played") else None
            tiles.append((name, name, f"{row['rating']:.0f}<small>{bi('Rating' + (', ' + note[0] if note else ''), 'Rating' + (', ' + note[1] if note else ''))}</small>"))
    likely = (match.get("scorelines") or [])[:1]
    if likely:
        s = likely[0]
        tiles.append(("Mest sannsynlige resultat", "Likeliest score", f"{s['home_goals']}–{s['away_goals']}<small>{percent(s['probability'])}</small>"))
    if match.get("xg"):
        tiles.append(("Forventede mål (xG)", "Expected goals (xG)", f"{match['xg'][0]:.1f}–{match['xg'][1]:.1f}"))
    if referee:
        name, page = referee
        tiles.append(("Dommer", "Referee", f'<a href="{esc(page)}">{esc(name)}</a>' if page else esc(name)))
    parts.append(facts(tiles))
    for row in (home, away):
        if row and recent:
            own = "".join(match_row(m, s) for s, m in recent(row.get("team_id")))
            name = short_name(row["team"])
            parts.append(card(f"{name}: siste kamper", f"{name}: latest matches", f'<ul class="static-matches">{own}</ul>' if own else "",
                              link(f"/klubb/{club_slug(name)}/", "Klubbsiden", "Club page")))
    if earlier:
        parts.append(card("Tidligere møter", "Earlier meetings", '<ul class="static-matches">' + "".join(match_row(m, s) for s, m in earlier) + "</ul>"))
    if match.get("round"):
        n = match["round"]
        parts.append(f'<p class="static-links">{link(round_path(slug, season, n), f"Hele runde {n}", f"All of round {n}")}'
                     f'{link(*season_steps(body, listed)[-1])}</p>')
    return article(heading, lead, *parts)


# ---------- Europe -------------------------------------------------------------

Words = Callable[..., tuple[str, str]]   # the app's own words for a key: (Norwegian, English)
EUROPE_ZONES = ((1, "direct"), (9, "playoff"), (25, "out"))   # a zone and the place it starts at


def _zone(place: int) -> str:
    return next(name for first, name in reversed(EUROPE_ZONES) if place >= first)


def europe_status(club: dict[str, Any], words: Words) -> tuple[str, str]:
    """What a Norwegian club waits for, in a few words: `europeStatus` in overview.js."""
    if club["now"] == "league":
        side = "over" if club["place"] <= 24 else "under"
        return words(f"europe.{side}" if club["by"] else f"europe.{side}Goals", n=club["by"])
    if club.get("meets"):
        return words("europe.meets", a=club["meets"][0], b=club["meets"][1])
    if club["now"] == "down":
        comp = words(f"europe.{club['from']}")
        both = words("europe.now.down", comp="{comp}")
        return both[0].replace("{comp}", comp[0]), both[1].replace("{comp}", comp[1])
    stage = words(f"europe.in.{club['stage']}") if club.get("stage") else ("", "")
    knocked = club["now"] == "out" and (club.get("stage") or "").startswith("q")
    both = words("europe.now.outIn" if knocked else f"europe.now.{club['now']}", stage="{stage}")
    return both[0].replace("{stage}", stage[0]), both[1].replace("{stage}", stage[1])


EUROPE_SLUGS = {"cl": "champions-league", "el": "europaligaen", "ecl": "conference-league"}   # EUROPE_SLUGS in shared.js


def europe_path(comp: str) -> str:
    return f"/europa/{EUROPE_SLUGS[comp.removesuffix('q')]}/"


def europe_match_path(match_id: str) -> str:
    return f"/europa/kamp/{match_id}/"


def _europe_row(match: dict[str, Any], words: Words) -> str:
    """A European match, a link where a Norwegian club plays it: those have a page each. Its odds (`p`) where it has them, else its competition."""
    side = lambda key: f'{crest(match.get(f"{key}_id") or match.get(f"{key}_crest") or match.get("crest"))}<b>{esc(short_name(match[key]))}</b>'  # noqa: E731
    middle = f"{match['home_goals']}–{match['away_goals']}" if played(match) else esc(match.get("time") or "–")
    comp = bi(*words(f"europe.{match['comp']}"))
    last = odds_bar(match["p"], outcome_of(match)) if match.get("p") else f'<span class="static-match__comp">{comp}</span>'
    ours = match.get("id") and (match.get("home_id") or match.get("away_id"))
    tag, href = ("a", f' href="{europe_match_path(match["id"])}"') if ours else ("div", "")
    return (f'<li><{tag} class="static-match"{href}><span class="static-match__side static-match__side--home">{side("home")}</span> '
            f'<span class="static-match__mid{"" if played(match) else " static-match__mid--time"}">{middle}</span> '
            f'<span class="static-match__side">{side("away")}</span> '
            f'{last}</{tag}></li>')


def _europe_head(*names: tuple[str, str]) -> str:
    return "<thead><tr>" + "".join(f'<th scope="col">{bi(no, en)}</th>' for no, en in names) + "</tr></thead>"


def _europe_clubs(clubs: list[dict[str, Any]], words: Words, named: bool = True) -> str:
    """The Norwegian clubs: place, competition (unless `named` is off: its own page), what they wait for and their points."""
    rows = ""
    for club in clubs:
        (comp_no, comp_en), (no, en) = words(f"europe.{club['comp']}"), europe_status(club, words)
        status = bi(f"{comp_no}: {no[:1].lower()}{no[1:]}", f"{comp_en}: {en[:1].lower()}{en[1:]}") if named else bi(f"{no[:1].upper()}{no[1:]}", f"{en[:1].upper()}{en[1:]}")
        place = f'<td class="static-zone--{_zone(club["place"])}">{club["place"]}</td>' if club.get("place") else "<td>–</td>"   # in the qualifying
        rows += (f'<tr data-comp="{esc(club["comp"])}">{place}'
                 f'<th scope="row"><a href="/klubb/{club_slug(short_name(club["name"]))}/">{crest(club["id"])}{esc(short_name(club["name"]))}</a>'
                 f'<small>{status}</small></th>'
                 f'<td>{club.get("played", "–")}</td><td><b>{club.get("points", "–")}</b></td></tr>')
    return f'<table class="static-table">{_europe_head(("#", "#"), ("Lag", "Team"), ("K", "P"), ("P", "Pts"))}<tbody>{rows}</tbody></table>' if rows else ""


def _europe_table(page: dict[str, Any], words: Words) -> str:
    """A competition's league phase, its three zones each under its name; the Norwegian clubs are links."""
    out = []
    for row, club in zip(page["table"], page["clubs"]):
        place, name = row["place"], short_name(club["name"])
        if zone := dict(EUROPE_ZONES).get(place):
            out.append(f'<tr class="static-table__zone"><th colspan="5" scope="colgroup">{bi(*words(f"europe.zone.{zone}"))}</th></tr>')
        label = f'{crest(club.get("id") or club.get("crest"))}{esc(name)}'
        label = f'<a href="/klubb/{club_slug(name)}/">{label}</a>' if club.get("id") else f"<span>{label}</span>"
        gd = f'{row["gf"] - row["ga"]:+d}'.replace("-", "−")
        out.append(f'<tr{" class=" + chr(34) + "is-here" + chr(34) if club.get("id") else ""}><td class="static-zone--{_zone(place)}">{place}</td>'
                   f'<th scope="row">{label}</th><td>{row["played"]}</td><td>{"0" if gd == "+0" else gd}</td><td><b>{row["points"]}</b></td></tr>')
    head = _europe_head(("#", "#"), ("Lag", "Team"), ("K", "P"), ("MF", "GD"), ("P", "Pts"))
    return f'<table class="static-table" data-comp="{esc(page["comp"])}">{head}<tbody>{"".join(out)}</tbody></table>'


def _listed(names: list[str], word: str) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}"


def europe_page(europe: dict[str, Any], comps: list[dict[str, Any]], words: Words) -> dict[str, Any]:
    """Description, block and date of /europa/: the Norwegian clubs, their matches and each competition's table."""
    season = f"{europe['season']}/{(europe['season'] + 1) % 100:02d}"
    clubs = europe["clubs"]
    in_it = [club for club in clubs if club.get("place") or club["now"] != "out"] or clubs
    who_no, who_en = [], []                            # "Viking og Bodø/Glimt i Champions League", one a competition
    for comp in dict.fromkeys(club["comp"] for club in in_it):
        names = [short_name(club["name"]) for club in in_it if club["comp"] == comp]
        no, en = words(f"europe.{comp}")
        who_no.append(f"{_listed(names, 'og')} i {no}")
        who_en.append(f"{_listed(names, 'and')} in the {en}")
    lead = f"{_listed(who_no, 'og')} {season}: tabellene, kampene og veien til finalen."
    lead_en = f"{_listed(who_en, 'and')} {season}: the tables, the matches and the road to the final."
    matches = [m | {"match_id": m.get("id") or f"{m['date']}-{m['home']}"} for m in europe["matches"]]
    own = lambda ms, **how: match_list(ms, europe["season"], row=lambda m: _europe_row(m, words), **how)  # noqa: E731
    done = in_order(m for m in matches if played(m))
    parts = [card("De norske klubbene", "The Norwegian clubs", _europe_clubs(clubs, words)),
             card("Neste kamper", "Next matches", own(m for m in matches if not played(m))),
             card("Siste kamper", "Latest matches", own(done[-8:], newest_first=True))]
    for page in comps:
        if not page["table"]:                          # the summer: only the qualifying is on
            continue
        no, en = words(f"europe.{page['comp']}")
        parts.append(card(f"{no} {season}: tabell", f"{en} {season}: table", _europe_table(page, words),
                          link(europe_path(page["comp"]), f"{no}: kamper og odds", f"{en}: matches and odds", "static-more")))
    dates = [m["date"] for m in done] + [m["date"] for page in comps for m in page["matches"] if m.get("score")]
    return {"description": lead, "lastmod": max(dates, default=None),
            "block": article(f"Norske klubber i Europa {season}", lead, *parts, heading_en=f"Norwegian clubs in Europe {season}", lead_en=lead_en)}


def _europe_shown(match: dict[str, Any], page: dict[str, Any]) -> dict[str, Any]:
    """A match of a competition's page as `_europe_row` reads one."""
    home, away = (page["clubs"][match[side]] for side in "ha")
    goals = match.get("score") or (None, None)
    return {"comp": page["comp"], "id": match.get("id"), "match_id": match.get("id") or f"{match['date']}-{home['name']}", "date": match["date"], "time": match.get("time"),
            "home": home["name"], "away": away["name"], "home_id": home.get("id"), "away_id": away.get("id"),
            "home_crest": home.get("crest"), "away_crest": away.get("crest"), "home_goals": goals[0], "away_goals": goals[1], "p": match.get("p")}


def europe_comp_page(comp: str, europe: dict[str, Any] | None, page: dict[str, Any] | None, words: Words) -> dict[str, Any]:
    """Title, description, block and date of one competition's page: the Norwegian clubs in it, the table, the coming round with its odds and the last one."""
    no, en = words(f"europe.{comp}")
    year = (page or europe or {}).get("season")
    name = f"{no} {year}/{(year + 1) % 100:02d}" if year else no
    name_en = name.replace(no, en)
    clubs = [club for club in (europe or {}).get("clubs", []) if club["comp"] == comp]
    table = page["table"] if page else []
    placed = [club for club in clubs if club.get("place")] if table else []
    first = ""
    if placed:
        places = [f"{short_name(c['name'])} er nr. {c['place']}" for c in placed]
        first = f"{_listed(places, 'og')} av {len(table)} i ligafasen. "
    elif clubs:
        first = f"{_listed([short_name(c['name']) for c in clubs], 'og')} er med fra Norge. "
    lead = f"{first}Tabellen i {no}, kampene runde for runde og modellens odds for hver kamp."
    rounds: dict[int, list[dict[str, Any]]] = {}
    for match in (page or {}).get("matches", []):
        if isinstance(match.get("r"), int):
            rounds.setdefault(match["r"], []).append(_europe_shown(match, page))
    coming = next((n for n in sorted(rounds) if any(not played(m) for m in rounds[n])), None)
    last = next((n for n in sorted(rounds, reverse=True) if all(played(m) for m in rounds[n])), None)
    listed = lambda ms, **how: match_list(ms, year, row=lambda m: _europe_row(m, words), **how)  # noqa: E731
    own = [m | {"match_id": m["id"]} for m in (europe or {}).get("matches", []) if m["comp"].removesuffix("q") == comp and m.get("id")]
    parts = [card("De norske klubbene", "The Norwegian clubs", _europe_clubs(clubs, words, named=False) if clubs else ""),
             card("Tabellen", "The table", _europe_table(page, words) if table else ""),
             card(f"Runde {coming}: kamper og odds", f"Round {coming}: matches and odds", listed(rounds[coming])) if coming else "",
             card(f"Runde {last}: resultatene", f"Round {last}: the results", listed(rounds[last])) if last else "",
             card("De norske klubbenes kamper", "The Norwegian clubs' matches", listed(own, newest_first=True))]
    others = "".join(link(europe_path(key), *words(f"europe.{key}")) for key in EUROPE_SLUGS if key != comp)
    parts.append(f'<p class="static-links">{link("/europa/", "Norske klubber i Europa", "Norwegian clubs in Europe")}{others}</p>')
    dates = [m["date"] for m in (page or {}).get("matches", []) if m.get("score")] + [m["date"] for m in own if played(m)]
    return {"title": f"{name}: tabell, kamper og odds — EliteTracker", "description": lead, "lastmod": max(dates, default=None),
            "block": article(name, lead, *parts, heading_en=name_en)}


def europe_match_page(match: dict[str, Any], words: Words) -> dict[str, Any]:
    """Title, description, block and picture of one Norwegian club's European match (`europe_view.match_payloads`)."""
    comp, year = match["comp"].removesuffix("q"), match["season"]
    sides = [match["home"], match["away"]]
    home, away = (short_name(side["name"]) for side in sides)
    no, en = words(f"europe.{comp}")
    when, number = day(match["date"]), match["r"]
    stage, stage_en = words("europe.round", n=number) if isinstance(number, int) else words(f"europe.long.{number}")
    where = f"{no}, {stage[:1].lower()}{stage[1:]}"
    done, p = match.get("score"), match.get("p")
    card_ = {"kind": "match", "home": (sides[0].get("id"), home), "away": (sides[1].get("id"), away)}
    chances = ""
    if p:
        h, d, a = (percent(x) for x in p)
        chances = f"{home} {h}, uavgjort {d}, {away} {a}"
    if done:
        score = f"{done[0]}–{done[1]}"
        xg = f"xG {match['xg'][0]:.1f}–{match['xg'][1]:.1f}" if match.get("xg") else ""
        title = f"{home}–{away} {score}, {when} — EliteTracker"
        lead = f"{home}–{away} endte {score} i {where} ({when}){f', med {xg}' if xg else ''}.{f' Oddsen før kampen: {chances}.' if chances else ''}"
        card_ |= {"middle": score, "line": f"{where} · {when}", "under": xg}
    else:
        title = f"{home}–{away}, {when}: odds og form — EliteTracker"
        clock = f" kl. {match['time']}" if match.get("time") else ""
        lead = f"{home}–{away} i {where}, {when}{clock}.{f' Modellens odds: {chances}.' if chances else ''}"
        card_ |= {"middle": match.get("time") or "–", "line": where, "under": when} | ({"odds": p} if p else {})
    row = {"comp": match["comp"], "date": match["date"], "time": match.get("time"), "home": sides[0]["name"], "away": sides[1]["name"],
           "home_id": sides[0].get("id"), "away_id": sides[1].get("id"), "home_crest": sides[0].get("crest"), "away_crest": sides[1].get("crest"),
           "home_goals": done and done[0], "away_goals": done and done[1], "p": p}
    tiles = []
    for side in sides:
        if side.get("rating"):
            change = side.get("change")
            if done and change is not None:
                moved = f"{change:+d}".replace("-", "−")
                note = (f"{moved} i kampen", f"{moved} from the match") if change else ("Uendret i kampen", "Unchanged by the match")
            else:
                note = words("europe.rank", n=side["rank"]) if side.get("rank") else ("Rating", "Rating")
            tiles.append((f"{short_name(side['name'])}: rating", f"{short_name(side['name'])}: rating", f"{side['rating']}<small>{bi(*note)}</small>"))
    if match.get("xg"):
        tiles.append(("Forventede mål (xG)", "Expected goals (xG)", f"{match['xg'][0]:.1f}–{match['xg'][1]:.1f}"))
    for key, label, label_en in (("stadium", "Stadion", "Ground"), ("referee", "Dommer", "Referee")):
        if match.get(key):
            tiles.append((label, label_en, esc(match[key])))
    parts = [f'<div class="static-card"><ul class="static-matches">{_europe_row(row, words)}</ul></div>', facts(tiles)]
    if leg := match.get("leg"):
        first, second = (sides if leg["home"] else sides[::-1])
        nth = ("Første kamp", "First leg") if leg["n"] == 1 else ("Returkampen", "Second leg")
        other = {"id": leg.get("id"), "comp": match["comp"], "date": leg["date"], "time": leg.get("time"), "home": first["name"], "away": second["name"], "home_id": first.get("id"), "away_id": second.get("id"),
                 "home_crest": first.get("crest"), "away_crest": second.get("crest"), "home_goals": (leg.get("score") or [None])[0], "away_goals": (leg.get("score") or [None, None])[1]}
        parts.append(card(*nth, f'<ul class="static-matches">{_europe_row(other, words)}</ul>'))
    for side in sides:
        rows = []
        for one in side.get("form") or []:
            pair = (side, one["other"]) if one["home"] else (one["other"], side)
            rows.append(_europe_row({"id": one.get("id"), "comp": match["comp"], "date": one["date"], "home": pair[0]["name"], "away": pair[1]["name"], "home_id": pair[0].get("id"), "away_id": pair[1].get("id"),
                                     "home_crest": pair[0].get("crest"), "away_crest": pair[1].get("crest"), "home_goals": one["score"][0], "away_goals": one["score"][1]}, words))
        name = short_name(side["name"])
        parts.append(card(f"{name}: siste kamper i Europa", f"{name}: latest matches in Europe", f'<ul class="static-matches">{"".join(rows)}</ul>' if rows else "",
                          link(f"/klubb/{club_slug(name)}/", "Klubbsiden", "Club page", "static-more") if side.get("id") else ""))
    parts.append(f'<p class="static-links">{link(europe_path(comp), f"{no}: tabell og kamper", f"{en}: table and matches")}{link("/europa/", "Norske klubber i Europa", "Norwegian clubs in Europe")}</p>')
    return {"title": title, "description": lead, "block": article(f"{home}–{away}", lead, *parts), "card": card_, "lastmod": match["date"] if done else None}


def former_block(team: dict[str, Any], heading: str, lead: str, matches: list[dict[str, Any]], season: int) -> str:
    """A club that has left the two divisions: its best and last rating, its seasons and, if it left last winter, its last matches."""
    seasons = sorted(team["seasons"], key=lambda one: -one["season"])
    best = min(seasons, key=lambda one: (one["league"] != "eliteserien", one["position"]))
    peak_day, peak = team["peak"]
    goals = lambda one: f"{one['goal_difference']:+d}".replace("-", "−")  # noqa: E731
    rows = (f'<tr><th scope="row">{one["season"]}</th><td>{esc(one["league_name"])}</td><td>{one["position"]}</td><td>{one["points"]}</td>'
            f'<td>{goals(one)}</td><td><b>{one["rating_end"]:.0f}</b></td></tr>' for one in seasons)
    table_ = figures((("Sesong", "Season"), ("Divisjon", "Division"), ("Plass", "Place"), ("P", "Pts"), ("MF", "GD"), ("Rating", "Rating")), rows)
    return article(heading, lead, facts([
        ("Siste rating", "Last rating", f"{team['current_rating']:.0f}<small>{seasons[0]['season']}</small>"),
        ("Høyeste rating", "Highest rating", f"{peak:.0f}<small>{bi(day(peak_day), day_en(peak_day))}</small>"),
        ("Beste plass", "Best finish", f"{best['position']}<small>{esc(best['league_name'])} {best['season']}</small>")]),
        card("Sesongene", "The seasons", table_), card("De siste kampene", "The last matches", match_list(matches, season, newest_first=True)))
