"""The words and figures in a route page's own HTML (pages.py writes the pages).

Two uses of the same pieces:

- **Under the app.** A club, table or match page arrives with its table, odds and links already
  in it, so a reader (and a crawler) has something before the scripts have run. The app hides the
  block on its first draw (`.static`, styles/static.css).
- **Pages of their own** (`page()`): the fixture lists, the rounds and the track record. The app
  draws nothing there but its own header; the block is the page (the view `page` in app.js).

Every text is Norwegian with its English beside it in `data-en`; `localiseStatic` (helpers.js)
swaps them for a reader in English. Numbers take a decimal point in both.
"""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import date as Date
from typing import Any, Iterable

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
    done = played(match)
    middle = f"{match['home_goals']}–{match['away_goals']}" if done else esc(match.get("time") or "–")
    odds = odds_of(match, eve)
    side = lambda key: f'{crest(match.get(f"{key}_id"))}<b>{esc(short_name(match[key]))}</b>'  # noqa: E731
    return (f'<li><a class="static-match" href="{match_path(season, match)}">'
            f'<span class="static-match__side static-match__side--home">{side("home")}</span>'
            f'<span class="static-match__mid{"" if done else " static-match__mid--time"}">{middle}</span>'
            f'<span class="static-match__side">{side("away")}</span>'
            f'{odds_bar(odds, outcome_of(match)) if odds else ""}</a></li>')


def in_order(matches: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((m for m in matches if m.get("match_id") and m.get("date")),
                  key=lambda m: (m["date"], m.get("time") or "", str(m["match_id"])))


def match_list(matches: Iterable[dict[str, Any]], season: int, *, eve: dict[str, tuple] | None = None,
               newest_first: bool = False, rounds: str | None = None) -> str:
    """Matches under their dates. `rounds` (a division) names each date's round, with a link to it."""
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
            tag = link(round_path(rounds, season, number), f"Runde {number}", f"Round {number}") if rounds and number else ""
            out.append(f'<h3 class="static-date">{name}{tag}</h3><ul class="static-matches">')
            last = match["date"]
        out.append(match_row(match, season, eve))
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
    heads += [("K", "P"), ("MF", "GD"), ("P", "Pts")] if begun else [("Elo", "Elo"), ("Ventet P", "Exp. pts")]
    heads += [(top_no, top_en), ("Nedrykk", "Down")] if remaining else ([("Elo", "Elo")] if begun else [])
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
    return f'<table class="static-table"><thead><tr><th scope="col">#</th><th scope="col">{bi("Lag", "Team")}</th><th scope="col">Elo</th></tr></thead><tbody>{body}</tbody></table>'


def paragraphs(items: Iterable[str]) -> str:
    """The plain lines a page has always had for a reader without scripts."""
    rows = "".join(f"<li>{esc(item)}</li>" for item in items)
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


def round_strip(slug: str, season: int, rounds: dict[int, list[dict[str, Any]]], here: int | None = None) -> str:
    items = "".join(
        f'<li><a href="{round_path(slug, season, n)}"{" aria-current=" + chr(34) + "page" + chr(34) if n == here else ""}'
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


def _match_fact(match: dict[str, Any], season: int, note_no: str, note_en: str) -> str:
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
            rows.append(("Største overraskelse", "Biggest surprise", _match_fact(m, season, f"{percent(p)} sjanse før kampen", f"{percent(p)} chance before the match")))
        with_xg = [m for m in done if m.get("xg")]
        if with_xg:
            m = max(with_xg, key=lambda m: abs((m["home_goals"] - m["away_goals"]) - (m["xg"][0] - m["xg"][1])))
            xg = f"xG {m['xg'][0]:.1f}–{m['xg'][1]:.1f}"
            rows.append(("Lengst fra sjansene", "Furthest from the chances", _match_fact(m, season, xg, xg)))
    if len(ahead) > 1 and not done:
        close = min(ahead, key=lambda m: abs(m["home_win"] - m["away_win"]))
        rows.append(("Jevneste kamp", "Closest match", _match_fact(
            close, season, f"{percent(close['home_win'])} mot {percent(close['away_win'])}", f"{percent(close['home_win'])} to {percent(close['away_win'])}")))
        best = max(ahead, key=lambda m: max(m["home_win"], m["away_win"]))
        side = "home" if best["home_win"] >= best["away_win"] else "away"
        team, p = short_name(best[side]), percent(best[f"{side}_win"])
        rows.append(("Klareste favoritt", "Clearest favourite", _match_fact(best, season, f"{team} {p}", f"{team} {p}")))
        if any(m.get("swing") for m in ahead):
            big = max(ahead, key=lambda m: m.get("swing") or 0)
            rows.append(("Mest å si for tabellen", "Most at stake", _match_fact(big, season, day(big["date"]), day_en(big["date"]))))
    return facts(rows)


def round_page(body: dict[str, Any], number: int, rounds: dict[int, list[dict[str, Any]]],
               eve: dict[str, tuple]) -> dict[str, Any]:
    """Title, description and block for one round: the odds before it, the recap after."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league, matches = LEAGUE_NAMES[slug], rounds[number]
    done = all(played(m) for m in matches)
    when_no, when_en = _span(matches)
    heading, heading_en = f"{league} runde {number}, {season}", f"{league} round {number}, {season}"
    if done:
        goals = sum(m["home_goals"] + m["away_goals"] for m in matches)
        title = f"{league} runde {number} {season}: resultater og oppsummering"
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
    block = (trail([(fixtures_path(slug), f"Terminliste {season}", f"Fixtures {season}"), (None, f"Runde {number}", f"Round {number}")])
             + article(heading, lead, round_facts(matches, season, eve),
                       f'<div class="static-card">{match_list(matches, season, eve=eve)}</div>',
                       f'<nav class="static-steps" aria-label="Runder">{around}</nav>',
                       card("Alle rundene", "Every round", round_strip(slug, season, rounds, number)),
                       heading_en=heading_en, lead_en=lead_en))
    return {"title": f"{title} — EliteTracker", "description": description, "heading": heading, "block": block,
            "title_en": f"{heading_en} — EliteTracker", "when": when_no, "done": done}


def track_record_page(record: dict[str, Any]) -> dict[str, Any]:
    """The model against the bookmakers (`research.track_record`): the seasons it lost and its worst misses too."""
    span = f"{record['from']}–{record['to']}"
    whole = record["all"]
    # Counted as the table shows them, to one decimal: a season level there is nobody's.
    gaps = [round(100 * row["model"]["chance"], 1) - round(100 * row["close"]["chance"], 1) for row in record["seasons"]]
    won, lost = sum(gap > 0 for gap in gaps), sum(gap < 0 for gap in gaps)
    level = len(gaps) - won - lost
    tally = f"Modellen var best i {won} av {len(gaps)} sesonger, bookmakerne i {lost}" + (f", og {level} endte likt" if level else "")
    tally_en = f"The model was better in {won} of {len(gaps)} seasons, the bookmakers in {lost}" + (f", and {level} was level" if level == 1 else f", and {level} were level" if level else "")
    close_call = abs(record["t"]) < 2
    heading, heading_en = "Hvor god er modellen?", "How good is the model?"
    lead = (f"{whole['n']} kamper i Eliteserien {span}, mot bookmakernes sluttodds. {tally}."
            + (" Samlet er forskjellen så liten at den kan være tilfeldig." if close_call else "")
            + " Prosenten er sjansen hver av dem typisk ga resultatet som kom: høyere er bedre.")
    lead_en = (f"{whole['n']:,} Eliteserien matches {span}, against the bookmakers' closing odds. {tally_en}."
               + (" Overall the difference is small enough to be chance." if close_call else "")
               + " The percentage is the chance each typically gave the result that came: higher is better.")

    def pair(ours: dict[str, Any], theirs: dict[str, Any] | None) -> str:
        if not theirs:
            return "<td>–</td><td>–</td>"
        ahead = round(100 * ours["chance"], 1) - round(100 * theirs["chance"], 1)
        mark = lambda figure, best: f"<b>{percent(figure, 1)}</b>" if best else percent(figure, 1)  # noqa: E731
        return f"<td>{mark(ours['chance'], ahead > 0)}</td><td>{mark(theirs['chance'], ahead < 0)}</td>"

    def seasons_table(ours: str, theirs: str, name_no: str, name_en: str) -> str:
        rows = [(str(row["season"]), row) for row in record["seasons"]] + [("", whole)]
        body = "".join(
            f'<tr{"" if label else f" class={chr(34)}is-total{chr(34)}"}><th scope="row">{label or bi("Alle", "All")}</th>'
            f'<td>{row[theirs]["n"]}</td>{pair(row[ours], row[theirs])}</tr>'
            for label, row in rows if row.get(theirs))
        return (f'<table class="static-table static-table--plain"><thead><tr><th scope="col">{bi("Sesong", "Season")}</th>'
                f'<th scope="col">{bi("Kamper", "Matches")}</th><th scope="col">{bi("Modellen", "Model")}</th>'
                f'<th scope="col">{bi(name_no, name_en)}</th></tr></thead><tbody>{body}</tbody></table>') if body else ""

    def rows(matches: list[dict[str, Any]]) -> str:
        said = {"home_win": ("hjemmeseier", "home win"), "draw": ("uavgjort", "draw"), "away_win": ("borteseier", "away win")}
        items = "".join(
            f'<li><div class="static-call"><span class="static-call__match">{crest(m["home_id"])}<b>{esc(short_name(m["home"]))} '
            f'{m["home_goals"]}–{m["away_goals"]} {esc(short_name(m["away"]))}</b>{crest(m["away_id"])}</span>'
            f'<small>{bi(day(m["date"]), day_en(m["date"]))} · {bi(*said[m["outcome"]])}</small>'
            f'<span class="static-call__odds">{bi("Modellen", "Model")} <b>{percent(m["model"])}</b> · '
            f'{bi("sluttodds", "closing odds")} <b>{percent(m["close"])}</b></span></div></li>' for m in matches)
        return f'<ul class="static-matches">{items}</ul>'

    tiles = facts([
        ("Modellen", "Model", percent(whole["model"]["chance"], 1)),
        ("Sluttoddsen", "Closing odds", percent(whole["close"]["chance"], 1)),
        ("Modellens favoritt vant", "The model's favourite won", percent(whole["model"]["hits"] / whole["n"], 1)),
        ("Sluttoddsens favoritt vant", "The closing favourite won", percent(whole["close"]["hits"] / whole["n"], 1)),
    ])
    live = record.get("published")
    live_card = ""
    if live:
        since, since_en, n = day(live["since"]), day_en(live["since"]), live["model"]["n"]
        behind = live["model"]["chance"] < live["book"]["chance"]
        so_far = ("Så langt er Norsk Tipping foran." if behind else "Så langt er modellen foran.",
                  "So far Norsk Tipping is ahead." if behind else "So far the model is ahead.")
        live_card = card("Oddsen slik den ble publisert", "The odds as published",
                         f'<p>{bi(f"Siden {since} lagres oddsen siden viste ved avspark, så ingen senere endring kan pynte på den. {so_far[0]} Det er {n} kamper.", f"Since {since_en} the odds the site showed at kick-off are kept, so no later change can flatter them. {so_far[1]} That is {n} matches.")}</p>'
                         + facts([("Modellen", "Model", percent(live["model"]["chance"], 1)), ("Norsk Tipping", "Norsk Tipping", percent(live["book"]["chance"], 1))]))
    how = "".join(f"<p>{bi(no, en)}</p>" for no, en in (
        ("Hver kamp er regnet ut med dagens modell, bare med det som var kjent før avspark. Men innstillingene i modellen er valgt på de samme sesongene, så tallene bakover er trolig litt penere enn de ville vært den gangen.",
         "Every match is worked out with today's model, from only what was known before kick-off. But the model's settings were chosen on the same seasons, so the past figures are probably a little better than they would have been at the time."),
        ("Bookmakernes margin er tatt ut av oddsen før den sammenlignes. Sluttoddsen er Pinnacles i de fleste kampene, ellers et snitt av markedet, og er satt rett før avspark. Norsk Tippings odds er de siste før avspark.",
         "The bookmakers' margin is taken out of the odds before they are compared. The closing odds are Pinnacle's in most matches, otherwise a market average, and are set just before kick-off. Norsk Tipping's odds are the last before kick-off."),
        ("Å være like god som sluttoddsen er ikke det samme som å tjene penger på å spille. Dette er ikke spilleråd.",
         "Being as good as the closing odds is not the same as making money by betting. This is not betting advice."),
    ))
    last = record["seasons"][-1]
    newest = last["season"]
    late = (last.get("book") or {}).get("n", 0) - last["n"]
    if late > 5:
        how += f'<p>{bi(f"Sluttoddsen for {late} av kampene i {newest} er ikke hentet ennå, så de er bare med mot Norsk Tipping.", f"The closing odds of {late} matches in {newest} are not in yet, so those are only in the Norsk Tipping comparison.")}</p>'
    more = link("/model.html", "Slik virker modellen", "How the model works")
    block = article(
        heading, lead, tiles,
        card("Sesong for sesong", "Season by season", seasons_table("model", "close", "Sluttodds", "Closing odds")),
        card("Mot Norsk Tipping", "Against Norsk Tipping", seasons_table("model_book", "book", "Norsk Tipping", "Norsk Tipping")),
        live_card,
        card("Her så modellen det bedre", "Where the model saw it better", rows(record["better"])),
        card("Her så markedet det bedre", "Where the market saw it better", rows(record["worse"])),
        card("Modellens største bommer", "The model's worst misses", rows(record["misses"])),
        card("Slik er det målt", "How it is measured", f'<div class="static-prose">{how}</div>', more),
        heading_en=heading_en, lead_en=lead_en)
    return {"title": f"Hvor god er modellen? EliteTracker mot bookmakerne {span}", "title_en": f"{heading_en} — EliteTracker",
            "description": f"Modellens odds mot bookmakernes sluttodds i {whole['n']} kamper i Eliteserien {span}, sesong for sesong, med de største bommene.",
            "heading": heading, "block": block}


def fixtures_page(body: dict[str, Any], team: dict[str, Any] | None = None) -> dict[str, Any]:
    """A division's fixture list, or one club's."""
    slug, season = body["league"]["slug"], body["league"]["season"]
    league, rounds = LEAGUE_NAMES[slug], rounds_of(body)
    matches = all_matches(body)
    if team:
        name, tid = short_name(team["team"]), str(team.get("team_id"))
        matches = [m for m in matches if tid in (str(m.get("home_id")), str(m.get("away_id")))]
        heading, heading_en = f"{name}: terminliste {season}", f"{name}: fixtures {season}"
        title = f"{name} terminliste {season}: alle kampene i {league}"
        description = f"Alle seriekampene til {name} i {league} {season}, med dato, klokkeslett og modellens odds for hver kamp."
    else:
        heading, heading_en = f"Terminliste {league} {season}", f"{league} fixtures {season}"
        title = f"Terminliste {league} {season}: alle kampene runde for runde"
        description = f"Hele terminlisten for {league} {season}: dato, klokkeslett og modellens odds for hver kamp, runde for runde."
    ahead = [m for m in matches if not played(m)]
    lead, lead_en = f"{len(matches)} kamper.", f"{len(matches)} matches."
    if ahead:
        first = in_order(ahead)[0]
        names = f"{short_name(first['home'])}–{short_name(first['away'])}"
        lead = f"{len(ahead)} kamper igjen. Neste: {names}, {day(first['date'])}{' kl. ' + first['time'] if first.get('time') else ''}."
        lead_en = f"{len(ahead)} matches left. Next: {names}, {day_en(first['date'])}{' at ' + first['time'] if first.get('time') else ''}."
    division = lambda s: link(fixtures_path(s), LEAGUE_NAMES[s])  # noqa: E731
    other = "obosligaen" if slug == "eliteserien" else "eliteserien"
    clubs = "".join(f'<li><a href="{fixtures_path(team=row["team"])}"{" aria-current=" + chr(34) + "page" + chr(34) if team and row is team else ""}>'
                    f'{crest(row.get("team_id"))}{esc(short_name(row["team"]))}</a></li>'
                    for row in sorted(body["table"], key=lambda r: short_name(r["team"]).casefold().translate(str.maketrans({"æ": "{", "ø": "|", "å": "}"}))))
    parts = [f'<p class="static-links">{division(slug) if team else division(other)}'
             + (link(f"/klubb/{club_slug(short_name(team['team']))}/", f"{short_name(team['team'])}: klubbsiden", f"{short_name(team['team'])}: club page") if team else "") + "</p>",
             card("Velg klubb", "Pick a club", f'<ul class="static-clubs">{clubs}</ul>')]
    if team:
        parts.append(f'<div class="static-card">{match_list(matches, season, rounds=slug)}</div>')
    else:
        parts.append(card("Rundene", "Rounds", round_strip(slug, season, rounds)))
        for number, own in rounds.items():
            more = link(round_path(slug, season, number), "Se runden", "See the round")
            parts.append(card(f"Runde {number}", f"Round {number}", match_list(own, season), more))
    return {"title": f"{title} — EliteTracker", "title_en": f"{heading_en} — EliteTracker", "description": description,
            "heading": heading, "block": article(heading, lead, *parts, heading_en=heading_en, lead_en=lead_en)}


# ---------- the blocks under the app ------------------------------------------

def _involving(matches: Iterable[dict[str, Any]], team_id: Any) -> list[dict[str, Any]]:
    return [m for m in matches if str(team_id) in (str(m.get("home_id")), str(m.get("away_id")))]


def league_block(body: dict[str, Any], heading: str, lead: str, following: dict[str, Any] | None = None) -> str:
    """The front page of a division, its table page and Matches: the table and the next matches (from the
    next season's list once this one is played out)."""
    slug = body["league"]["slug"]
    source = body if body.get("fixtures") else following
    parts = [card("Tabell", "Table", table(body), link("/tabell/", "Hele tabellen", "Full table") if slug == "eliteserien" else "")]
    if source and source.get("fixtures"):
        season = source["league"]["season"]
        rounds = rounds_of(source)
        number = current_round(rounds)
        if number:
            parts.append(card(f"Runde {number}, {season}", f"Round {number}, {season}", match_list(rounds[number], season),
                              link(fixtures_path(slug), "Terminliste", "Fixtures")))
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
    more = link(fixtures_path(team=row["team"]), "Terminliste", "Fixtures") if following or body.get("fixtures") else ""
    return article(heading, lead, paragraphs(lines[:2]),
                   card("Neste kamper", "Next matches", match_list(ahead, ahead_season), more),
                   card("Siste kamper", "Latest matches", match_list(recent, season, newest_first=True)),
                   card("Tabell", "Table", table(body, tid)))


def match_block(match: dict[str, Any], body: dict[str, Any], heading: str, lead: str,
                earlier: list[tuple[int, dict[str, Any]]], recent: Any) -> str:
    """One match: its odds or score, how the two clubs stand, their latest matches and earlier meetings.
    `earlier` is (season, match); `recent(team_id)` gives a club's latest as the same pairs."""
    season, slug = body["league"]["season"], body["league"]["slug"]
    rows = {str(r.get("team_id")): r for r in body["table"]}
    home, away = rows.get(str(match.get("home_id"))), rows.get(str(match.get("away_id")))
    parts = [f'<div class="static-card"><ul class="static-matches">{match_row(match, season)}</ul></div>']
    tiles: list[tuple[str, str, str]] = []
    for row in (home, away):
        if row:
            name = short_name(row["team"])
            note = (f"{row['position']}. plass, {row['points']} p", f"{row['position']}. place, {row['points']} pts") if row.get("played") else None
            tiles.append((name, name, f"{row['rating']:.0f}<small>{bi('Elo' + (', ' + note[0] if note else ''), 'Elo' + (', ' + note[1] if note else ''))}</small>"))
    likely = (match.get("scorelines") or [])[:1]
    if likely:
        s = likely[0]
        tiles.append(("Mest sannsynlige resultat", "Likeliest score", f"{s['home_goals']}–{s['away_goals']}<small>{percent(s['probability'])}</small>"))
    if match.get("xg"):
        tiles.append(("Forventede mål (xG)", "Expected goals (xG)", f"{match['xg'][0]:.1f}–{match['xg'][1]:.1f}"))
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
                     f'{link(fixtures_path(slug), "Terminliste", "Fixtures")}</p>')
    return article(heading, lead, *parts)
