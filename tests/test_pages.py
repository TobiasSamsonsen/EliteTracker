"""The route pages: one entry page per club, tool and division, and the sitemap."""

import json
import re
from pathlib import Path

import pytest

from elitetracker import pages, tool_figures
from elitetracker.public_ids import team_public_id

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "public" / "app.js").read_text(encoding="utf-8")

TEMPLATE = """<!doctype html>
<html lang="nb">
<head>
<title>Generic</title>
<meta name="description" content="generic">
<meta property="og:title" content="generic">
<meta property="og:description" content="generic">
</head>
<body>
<noscript><p>Slå på JavaScript</p></noscript>
<!-- static --><article class="static" id="static"></article><!-- /static -->
</body>
</html>
"""


def test_slugs_match_the_browsers():
    # The same names are pinned in tests/frontend.test.js against clubSlug.
    assert pages.club_slug("Bodø/Glimt") == "bodo-glimt"
    assert pages.club_slug("Sarpsborg 08") == "sarpsborg-08"
    assert pages.club_slug("Ullensaker/Kisa") == "ullensaker-kisa"
    assert pages.club_slug("Strømsgodset") == "stromsgodset"
    assert pages.club_slug("Åsane") == "asane"
    assert pages.club_slug("Lillestrøm") == "lillestrom"
    assert pages.club_slug("Kvik Halden") == "kvik-halden"


def test_names_and_slugs_agree_with_app_js():
    short = re.search(r"const SHORT_NAMES = \{(.*?)\};", APP, re.DOTALL)[1]
    assert dict(re.findall(r"'([^']+)':\s*'([^']+)'", short)) == pages.SHORT_NAMES
    slugs = re.search(r"const EXPLORE_SLUGS = \{(.*?)\};", APP, re.DOTALL)[1]
    assert dict(re.findall(r"(\w+):\s*'([^']+)'", slugs)) == pages.EXPLORE
    view_slugs = re.search(r"const VIEW_SLUGS = \{(.*?)\};", APP, re.DOTALL)[1]
    assert dict(re.findall(r"(\w+):\s*'([^']+)'", view_slugs)) == pages.VIEWS


def test_every_tool_has_norwegian_copy_in_i18n():
    source = (ROOT / "public" / "i18n" / "no.js").read_text(encoding="utf-8")
    for item in pages.EXPLORE:
        assert pages.norwegian_copy(source, f"explore.{item}.title")
        assert pages.norwegian_copy(source, f"explore.{item}.desc")


def test_render_page_swaps_the_head_and_names_the_route():
    page = pages.render_page(
        TEMPLATE, path="/klubb/viking/", title='Viking "2026" — EliteTracker', description="Beskrivelse",
        route={"league": "eliteserien", "view": "team", "team": "Viking"}, block="<h1>Viking 2026</h1>")
    assert "<title>Viking &quot;2026&quot; — EliteTracker</title>" in page
    assert '<link rel="canonical" href="https://elitetracker.no/klubb/viking/">' in page
    assert 'name="description" content="Beskrivelse"' in page
    assert '<article class="static" id="static"><h1>Viking 2026</h1></article>' in page and "generic" not in page
    route = re.search(r"name=\"et-route\" content='([^']*)'", page)[1]
    assert json.loads(route.replace("&quot;", '"')) == {"league": "eliteserien", "view": "team", "team": "Viking"}


def test_render_page_fails_loudly_when_the_template_loses_an_anchor():
    broken = TEMPLATE.replace('<meta property="og:title" content="generic">\n', "")
    with pytest.raises(ValueError, match="og:title"):
        pages.render_page(broken, path="/x/", title="t", description="d", route={}, block="b")


def _table(rows, slug, name):
    return {"league": {"season": 2026, "slug": slug, "name": name}, "model": {"matches_remaining": 10},
            "table": rows}


def test_build_pages_writes_a_page_per_club_tool_and_division(tmp_path):
    site, data = tmp_path / "public", tmp_path / "public" / "data"
    data.mkdir(parents=True)
    (site / "index.html").write_text(TEMPLATE, encoding="utf-8")
    (site / "i18n").mkdir()
    shutil_i18n = (ROOT / "public" / "i18n" / "no.js").read_text(encoding="utf-8")
    (site / "i18n" / "no.js").write_text(shutil_i18n, encoding="utf-8")
    row = lambda team, position, rating, probs: {"team": team, "position": position, "rating": rating, "position_probabilities": probs}  # noqa: E731
    (data / "report.json").write_text(json.dumps({
        "eliteserien": _table([row("Bodø/Glimt", 1, 1890.4, [0.575, 0.425]), row("Hamarkameratene", 2, 1700.0, [0.1, 0.9])],
                              "eliteserien", "Eliteserien"),
        "obosligaen": _table([row("Aalesund", 1, 1500.0, [0.3, 0.7])], "obosligaen", "OBOS-ligaen"),
    }), encoding="utf-8")

    written = pages.build_pages(site, data)

    assert "/obos-ligaen/" in written
    # OBOS-ligaen has a table and matches of its own, and the two divisions' pages lead to each other.
    assert "/tabell/obos-ligaen/" in written and "/kamper/obos-ligaen/" in written
    second = (site / "tabell" / "obos-ligaen" / "index.html").read_text(encoding="utf-8")
    assert "<title>Tabell OBOS-ligaen 2026" in second and '<link rel="canonical" href="https://elitetracker.no/tabell/obos-ligaen/">' in second
    assert json.loads(re.search(r"name=\"et-route\" content='([^']*)'", second)[1].replace("&quot;", '"')) == {"view": "table", "league": "obosligaen"}
    assert 'href="/klubb/aalesund/"' in second and 'href="/klubb/bodo-glimt/"' not in second and 'href="/tabell/"' in second
    assert 'href="/tabell/obos-ligaen/"' in (site / "tabell" / "index.html").read_text(encoding="utf-8")
    assert "/tabell/" in written and "/kamper/" in written and "/sammenlign/" in written and "/europa/" in written
    assert "/klubb/bodo-glimt/" in written and "/klubb/hamkam/" in written and "/klubb/aalesund/" in written
    assert "/utforsk/hva-om/" in written
    glimt = (site / "klubb" / "bodo-glimt" / "index.html").read_text(encoding="utf-8")
    assert "57.5 % gullsjanse, rating 1890" in glimt
    assert "1. plass i Eliteserien 2026" in glimt
    assert '"team": "HamKam"' in (site / "klubb" / "hamkam" / "index.html").read_text(encoding="utf-8").replace("&quot;", '"')
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://elitetracker.no/klubb/hamkam/</loc>" in sitemap and "<loc>https://elitetracker.no/</loc>" in sitemap
    assert "<loc>https://elitetracker.no/tabell/</loc>" in sitemap and "<loc>https://elitetracker.no/sammenlign/</loc>" in sitemap
    assert "<loc>https://elitetracker.no/predict/</loc>" in sitemap


def test_build_pages_links_every_page_marks_it_up_and_dates_the_sitemap(tmp_path):
    site, data = tmp_path / "public", tmp_path / "public" / "data"
    data.mkdir(parents=True)
    template = TEMPLATE.replace("</body>", "<footer><nav><!-- route-links -->old<!-- /route-links --></nav></footer>\n</body>")
    (site / "index.html").write_text(template, encoding="utf-8")
    (site / "i18n").mkdir()
    (site / "i18n" / "no.js").write_text((ROOT / "public" / "i18n" / "no.js").read_text(encoding="utf-8"), encoding="utf-8")
    row = lambda name, pos: {"team": name, "position": pos, "rating": 1700.0, "position_probabilities": [0.6, 0.4]}  # noqa: E731
    body = _table([row("Viking", 1), row("Åsane", 2), row("Hamarkameratene", 3)], "eliteserien", "Eliteserien")
    body["league"]["matchdays"] = [{"date": "2026-11-01"}, {"date": "2026-11-22"}]
    (data / "report.json").write_text(json.dumps({"eliteserien": body}), encoding="utf-8")

    pages.build_pages(site, data)

    front = (site / "index.html").read_text(encoding="utf-8")
    assert 'class="footer__groups"' in front
    assert '<a href="/">Eliteserien 2026</a>' in front
    assert '<a href="/klubb/hamkam/">HamKam</a>' in front
    assert '<a href="/utforsk/hva-om/" data-i18n="explore.whatif.title">' in front
    assert front.index("HamKam") < front.index("Viking") < front.index("Åsane")
    assert "old" not in front
    club = (site / "klubb" / "hamkam" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/klubb/hamkam/">HamKam</a>' in club
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', club)[1])
    team = next(node for node in ld["@graph"] if node["@type"] == "SportsTeam")
    assert team["name"] == "HamKam" and team["alternateName"] == "Hamarkameratene"
    crumbs = next(node for node in ld["@graph"] if node["@type"] == "BreadcrumbList")
    assert [item["name"] for item in crumbs["itemListElement"]] == ["EliteTracker", "Eliteserien", "HamKam"]
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://elitetracker.no/klubb/hamkam/</loc><lastmod>2026-11-22</lastmod>" in sitemap

    pages.build_pages(site, data)  # a second build leaves the front page as it was
    assert (site / "index.html").read_text(encoding="utf-8") == front


def test_build_pages_does_nothing_without_a_template_or_a_report(tmp_path):
    assert pages.build_pages(tmp_path, tmp_path) == []


def test_referee_items_list_the_appointments_then_the_seasons_referees(tmp_path):
    def match(mid, season, league, ref, cards):
        return [mid, f"{season}-05-01", season, league, ref, "a", "b", 1, 0, 1.5, 1.1, *cards, 10, 12, 0.0, 0.0, None, None]
    (tmp_path / "referees.json").write_text(json.dumps({
        "referees": ["Ola Nordmann", "Kari Dommer", "Per Pensjonist"],
        "matches": [
            match("m1", 2025, 0, 0, [2, 1, 0, 0]),
            match("m2", 2026, 0, 0, [1, 1, 0, 1]),
            match("m3", 2026, 0, 1, [3, 3, 0, 0]),
            match("m4", 2024, 0, 2, [0, 0, 0, 0]),
            match("m5", 2026, 1, 2, [9, 9, 0, 0]),   # OBOS-ligaen: not counted
        ],
        "upcoming": {"f1": "Kari Dommer"},
    }), encoding="utf-8")
    body = {"league": {"season": 2026}, "fixtures": [
        {"match_id": "f1", "date": "2026-12-06", "home": "Hamarkameratene", "away": "Brann"}]}

    assert pages._referee_items(tmp_path, body) == [
        "Dommeroppsett HamKam–Brann (6. desember 2026): Kari Dommer",
        "Ola Nordmann: 2 kamper i Eliteserien siden 2025, 3.0 kort per kamp",
        "Kari Dommer: 1 kamp i Eliteserien siden 2026, 6.0 kort per kamp",
    ]
    assert pages._referee_items(tmp_path / "missing", body) == []
    # A new season without a refereed match yet keeps the last one's referees.
    assert pages._referee_items(tmp_path, {"league": {"season": 2027}})[0].startswith("Ola Nordmann: 2 kamper")


def test_referee_pages_for_ten_eliteserien_matches_with_their_seasons_and_matches(tmp_path):
    def match(mid, day, ref, league=0):
        return [mid, f"2025-05-{day:02d}", 2025, league, ref, "viking", "brann", 2, 1, 1.5, 1.1, 2, 1, 0, 1, 10, 12, 0.0, 0.0, None, None]
    rows = [match(f"m{i}", i + 1, 0) for i in range(pages.REF_PAGE_FROM)]
    rows += [match(f"k{i}", i + 1, 1) for i in range(pages.REF_PAGE_FROM - 1)] + [match("o1", 20, 1, league=1)]
    (tmp_path / "referees.json").write_text(json.dumps({
        "referees": ["Marius Hansen Grøtta", "Kari Dommer"], "teams": {"viking": "Viking", "brann": "Brann"},
        "matches": rows, "upcoming": {"f1": "Marius Hansen Grøtta"},
    }), encoding="utf-8")
    body = {"league": {"season": 2026}, "fixtures": [
        {"match_id": "f1", "date": "2026-04-06", "home": "Hamarkameratene", "away": "Brann"}]}
    found = pages._referee_pages(tmp_path, body)
    assert [p["path"] for p in found] == ["/dommer/marius-hansen-grotta/"]   # Kari: 9 in Eliteserien
    page = found[0]
    assert page["title"] == "Dommer Marius Hansen Grøtta: kort og statistikk i Eliteserien"
    assert 'href="/kamp/2025/m9/">Viking 2–1 Brann</a>' in page["block"] and 'href="/utforsk/dommere/"' in page["block"]
    assert '<th scope="row">2025</th><td>10</td><td>30</td><td>10</td><td><b>4.0</b></td>' in page["block"]
    assert page["description"] == ("Dømmer HamKam–Brann 6. april 2026. Marius Hansen Grøtta har dømt 10 kamper "
                                   "i Eliteserien siden 2025: 4.0 kort per kamp (snittet er 4.0).")
    assert 'href="/kamp/2026/f1/">HamKam–Brann 6. april 2026</a>' in page["block"]
    # Without an appointment the description ends with the latest match instead.
    assert pages._referee_pages(tmp_path, {"league": {"season": 2026}})[0]["description"].endswith("Siste kamp: Viking–Brann 2–1, 10. mai 2025.")
    # A match page names its referee, with a link to the page where there is one.
    assert pages._referees(tmp_path)["m1"] == ("Marius Hansen Grøtta", "/dommer/marius-hansen-grotta/")
    assert pages._referees(tmp_path)["k1"] == ("Kari Dommer", None) and pages._referees(tmp_path)["f1"][0] == "Marius Hansen Grøtta"
    assert pages._referee_pages(tmp_path / "missing", body) == []


def test_ref_page_rule_matches_the_browsers():
    source = (ROOT / "public" / "app" / "explore-referees-data.js").read_text(encoding="utf-8")
    assert int(re.search(r"const REF_PAGE_FROM = (\d+);", source)[1]) == pages.REF_PAGE_FROM


def _site(tmp_path):
    """A site directory with what the pictures are drawn from, and a template that names one."""
    site = tmp_path / "public"
    (site / "data").mkdir(parents=True)
    template = TEMPLATE.replace("</head>", '<meta property="og:image" content="https://elitetracker.no/og/forside.jpg">\n</head>')
    (site / "index.html").write_text(template, encoding="utf-8")
    for name in ("i18n/no.js", "icons/share-base.png", "fonts/archivo-latin.woff2", "logos/share/viking.png"):
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_bytes((ROOT / "public" / name).read_bytes())
    return site


def test_a_match_has_a_page_with_its_own_picture_in_the_sitemap(tmp_path):
    from PIL import Image
    site = _site(tmp_path)
    body = _table([{"team": "Viking", "team_id": "viking", "position": 1, "rating": 1700.0, "position_probabilities": [0.6, 0.4]},
                   {"team": "Hamarkameratene", "team_id": "hamkam", "position": 2, "rating": 1600.0, "position_probabilities": [0.4, 0.6]}],
                  "eliteserien", "Eliteserien")
    match = {"date": "2026-10-09", "time": "19:00", "round": 23, "home": "Viking", "away": "Hamarkameratene", "home_id": "viking", "away_id": "hamkam"}
    body["fixtures"] = [match | {"match_id": "abc", "home_win": 0.542, "draw": 0.224, "away_win": 0.234}]
    body["results"] = [match | {"match_id": "def", "date": "2026-05-09", "home_goals": 2, "away_goals": 1, "xg": [1.5, 0.8]}]
    (site / "data" / "report.json").write_text(json.dumps({"eliteserien": body}), encoding="utf-8")

    written = pages.build_pages(site, site / "data")

    ahead = (site / "kamp" / "2026" / "abc" / "index.html").read_text(encoding="utf-8")
    assert "<title>Viking–HamKam, 9. oktober 2026 — EliteTracker</title>" in ahead
    assert "Viking 54 %, uavgjort 22 %, HamKam 23 %" in ahead
    played = (site / "kamp" / "2026" / "def" / "index.html").read_text(encoding="utf-8")
    assert "Viking–HamKam 2–1" in played and "xG 1.5–0.8" in played
    route = json.loads(re.search(r"name=\"et-route\" content='([^']*)'", ahead)[1].replace("&quot;", '"'))
    assert route == {"view": "match", "match": "abc", "season": "2026", "league": "eliteserien"}
    image = re.search(r'property="og:image" content="https://elitetracker.no(/og/kamp/2026/abc\.jpg)\?v=[0-9a-f]{8}"', ahead)[1]
    with Image.open(site / image.strip("/")) as picture:
        assert picture.size == (1200, 630)
    assert (site / "og" / "forside.jpg").exists()   # index.html's own, by a fixed name
    assert "/kamp/2026/abc/" in written
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://elitetracker.no/kamp/2026/def/</loc><lastmod>2026-05-09</lastmod>" in sitemap   # played: its own date
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', ahead)[1])
    event = next(node for node in ld["@graph"] if node["@type"] == "SportsEvent")
    assert event["startDate"] == "2026-10-09T19:00:00+02:00" and event["awayTeam"]["name"] == "HamKam"
    assert event["location"]["name"] == "Lyse Arena" and event["location"]["address"]["addressLocality"] == "Stavanger"
    assert [team["name"] for team in event["performer"]] == ["Viking", "HamKam"] and event["organizer"]["name"] == "Viking"
    assert event["description"] and "superEvent" not in event      # Google wants a nested event complete too
    # Its odds are in the page, with the round, the clubs and the earlier meeting to go on to.
    block = re.search(r'<article class="static".*?</article>', ahead, re.DOTALL)[0]
    assert "Hjemmeseier 54 %, uavgjort 22 %, borteseier 23 %" in block
    for path in ("/klubb/viking/", "/klubb/hamkam/", "/kamp/2026/def/", "/eliteserien/2026/runde-23/", "/terminliste/"):
        assert f'href="{path}"' in block and (site / path.strip("/") / "index.html").exists()

    pages.build_pages(site, site / "data")          # the same numbers: the same address, so nothing is fetched again
    assert (site / "kamp" / "2026" / "abc" / "index.html").read_text(encoding="utf-8") == ahead


def test_every_club_has_a_home_ground_and_a_match_without_one_is_no_event():
    stadiums, clubs, _ = pages._venues()
    assert set(clubs.values()) <= set(stadiums) and all(s["name"] and s["town"] for s in stadiums.values())
    for league in ("eliteserien", "obosligaen"):
        newest = sorted((ROOT / "data" / "normalized").glob(f"{league}_*_matches.json"))[-1]
        data = json.loads(newest.read_text(encoding="utf-8"))
        ids = {str(m["home_id"]) for m in (data["matches"] if isinstance(data, dict) else data)}
        missing = {team_public_id(i) for i in ids} - set(clubs)
        assert not missing, f"add to data/venues.json: {sorted(missing)}"
    match = {"match_id": "x", "home_id": "nowhere", "home": "A", "away": "B", "date": "2026-10-09"}
    assert pages._event_ld(match, "/kamp/2026/x/", "A–B") is None


def test_a_played_match_is_at_the_ground_it_was_played_at(monkeypatch):
    stadiums, clubs, _ = pages._venues()
    monkeypatch.setattr(pages, "_venues", lambda: (stadiums, clubs, {"x": "10895"}))
    assert pages._place_ld({"match_id": "x", "home_id": "lyn"})["name"] == "KFUM Arena"
    assert pages._place_ld({"match_id": "y", "home_id": "lyn"})["name"] == "Bislett"


def test_the_front_page_names_the_picture_the_build_writes_and_hosting_answers_old_matches():
    index = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    assert '<meta property="og:image" content="https://elitetracker.no/og/forside.jpg">' in index
    hosting = json.loads((ROOT / "firebase.json").read_text(encoding="utf-8"))["hosting"]
    assert {"source": "/kamp/**", "destination": "/index.html"} in hosting["rewrites"]


def _season(season, results=(), fixtures=()):
    rows = [{"team": name, "team_id": tid, "position": i + 1, "rating": 1700.0 - i, "points": 3, "played": 1 if results else 0,
             "position_probabilities": [0.5, 0.5]} for i, (name, tid) in enumerate([("Viking", "viking"), ("Hamarkameratene", "hamkam")])]
    body = _table(rows, "eliteserien", "Eliteserien")
    body["league"]["season"] = season
    return {"eliteserien": body | {"results": list(results), "fixtures": list(fixtures)}}


def _match(mid, date, number, **more):
    return {"match_id": mid, "date": date, "time": "17:00", "round": number, "home": "Viking", "away": "Hamarkameratene",
            "home_id": "viking", "away_id": "hamkam"} | more


def test_rounds_show_the_odds_before_and_the_eve_odds_with_the_result(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    played = _match("a", "2026-05-09", 1, home_goals=0, away_goals=2, xg=[2.1, 0.4])
    ahead = _match("b", "2026-05-20", 2, home_win=0.5, draw=0.3, away_win=0.2)
    (data / "report.json").write_text(json.dumps(_season(2026, [played], [ahead])), encoding="utf-8")
    odds = {"home_win": 0.7, "draw": 0.2, "away_win": 0.1}
    (data / "report-2026-2026-05-01.json").write_text(json.dumps(_season(2026, [], [_match("a", "2026-05-09", 1, **odds)])), encoding="utf-8")
    # The matchday's own report knows the result: never read for the odds before it.
    (data / "report-2026-2026-05-09.json").write_text(json.dumps(_season(2026, [], [_match("a", "2026-05-09", 1, home_win=0.1, draw=0.1, away_win=0.8)])), encoding="utf-8")
    assert pages._eve_odds(data, _season(2026, [played])) == {"a": (0.7, 0.2, 0.1)}

    pages.build_pages(site, data)

    first = (site / "eliteserien" / "2026" / "runde-1" / "index.html").read_text(encoding="utf-8")
    assert "Eliteserien runde 1 2026: alle resultatene" in first
    assert "Viking 0–2 HamKam" in first and "10 % sjanse før kampen" in first
    second = (site / "eliteserien" / "2026" / "runde-2" / "index.html").read_text(encoding="utf-8")
    assert "kamper og odds" in second and "Hjemmeseier 50 %, uavgjort 30 %, borteseier 20 %" in second
    route = json.loads(re.search(r"name=\"et-route\" content='([^']*)'", second)[1].replace("&quot;", '"'))
    assert route == {"view": "page", "tab": "matches", "league": "eliteserien", "title_en": "Eliteserien round 2, 2026 — EliteTracker"}


def test_the_fixture_list_moves_on_to_the_next_season_and_links_only_to_pages_that_exist(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    odds = {"home_win": 0.5, "draw": 0.3, "away_win": 0.2}
    after = _season(2027, [], [_match("c", "2027-03-13", 1, **odds)])
    after["eliteserien"]["table"].append({"team": "Ny Klubb", "team_id": "ny", "position": 3, "rating": 1500.0, "position_probabilities": [0.1]})
    (data / "report.json").write_text(json.dumps(_season(2026, [_match("a", "2026-05-09", 1, home_goals=0, away_goals=2)])), encoding="utf-8")
    (data / "report-2027.json").write_text(json.dumps(after), encoding="utf-8")

    written = pages.build_pages(site, data)

    listed = (site / "terminliste" / "index.html").read_text(encoding="utf-8")
    assert "<h1>" in listed and "Terminliste Eliteserien 2027" in listed and 'href="/kamp/2027/c/"' in listed
    own = re.search(r'<article class="static".*?</article>', (site / "terminliste" / "ny-klubb" / "index.html").read_text(encoding="utf-8"), re.DOTALL)[0]
    assert "/klubb/ny-klubb/" not in own and "Klubbsiden" not in own   # no club page this season: no way on to it
    for path in written:
        block = re.search(r'<article class="static".*?</article>', (site / path.strip("/") / "index.html").read_text(encoding="utf-8"), re.DOTALL)[0]
        for href in re.findall(r'href="(/[^"?]*)', block):
            assert (site / href.strip("/") / "index.html").exists(), (path, href)


def test_an_earlier_seasons_round_leads_to_its_own_matches_not_to_the_list_of_the_next(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    odds = {"home_win": 0.5, "draw": 0.3, "away_win": 0.2}
    (data / "report.json").write_text(json.dumps(_season(2026, [_match("a", "2026-05-09", 1, home_goals=0, away_goals=2)])), encoding="utf-8")
    following = _season(2027, [], [_match("c", "2027-03-13", 1, **odds)])
    following["eliteserien"]["league"]["current_season"] = 2026
    (data / "report-2027.json").write_text(json.dumps(following), encoding="utf-8")

    pages.build_pages(site, data)

    block = lambda path: re.search(r'<article class="static".*?</article>', (site / path / "index.html").read_text(encoding="utf-8"), re.DOTALL)[0]  # noqa: E731
    for path in ("eliteserien/2026/runde-1", "kamp/2026/a"):
        assert 'href="/terminliste/"' not in block(path) and "Kamper 2026" in block(path)
    for path in ("eliteserien/2027/runde-1", "kamp/2027/c"):
        assert 'href="/terminliste/"' in block(path) and "Terminliste 2027" in block(path)
    listed = block("terminliste")
    assert 'href="/kamper/"' in listed and '<a href="/terminliste/obos-ligaen/"' not in listed   # not built here: a word, no link


def test_a_fixture_list_reads_well_in_a_search_result():
    from elitetracker import static_html as sh
    odds = {"home_win": 0.5, "draw": 0.3, "away_win": 0.2}
    body = _season(2027, [], [_match("a", "2027-03-13", 1, **odds)])["eliteserien"]
    body["table"].append({"team": "Sarpsborg 08", "team_id": "x", "position": 3})
    for team in (None, body["table"][0], body["table"][2]):
        page = sh.fixtures_page(body, team)
        assert len(page["title"]) <= 62 and len(page["description"]) <= 160 and page["title"].count("2027") == 1
    whole = sh.fixtures_page(body)
    assert whole["title"] == "Terminliste Eliteserien 2027: kamper og odds — EliteTracker"
    assert whole["description"].endswith("runde for runde. Seriestart: Viking–HamKam 13. mars kl. 17:00.")
    text = re.sub(r"<[^>]*>", "", sh.fixtures_page(body, body["table"][0])["block"])
    assert "Lørdag 13. mars Runde 1" in text and "Viking 17:00 HamKam" in text      # the words stand apart without a stylesheet
    assert '<time datetime="2027-03-13">' in whole["block"]
    over = sh.fixtures_page(_season(2026, [_match("a", "2026-05-01", 1, home_goals=1, away_goals=0)])["eliteserien"])
    assert "alle resultatene" in over["title"] and "odds" not in over["description"]


def test_the_fixture_list_starts_with_what_is_to_come(tmp_path):
    from elitetracker import static_html as sh
    odds = {"home_win": 0.5, "draw": 0.3, "away_win": 0.2}
    results = [_match("a", "2026-05-01", 1, home_goals=1, away_goals=0), _match("b", "2026-05-08", 2, home_goals=1, away_goals=0),
               _match("c", "2026-05-15", 3, home_goals=1, away_goals=0)]
    ahead = [_match("d", "2026-06-20", 2, **odds), _match("e", "2026-05-22", 4, **odds), _match("f", "2026-06-27", 5, **odds)]
    body = _season(2026, results, ahead)["eliteserien"]

    block = sh.fixtures_page(body)["block"]
    # A round with a postponed match stands at that match's date; the rounds played follow, latest first.
    assert re.findall(r'<section id="runde-(\d+)"', block) == ["4", "2", "5", "3", "1"]
    assert re.findall(r'href="#runde-(\d+)"', block) == ["1", "2", "3", "4", "5"]
    assert 'Neste:</span> <a href="/kamp/2026/e/">Viking–HamKam</a>' in block

    early = [_match("g", "2026-05-20", 6, **odds), _match("h", "2026-07-04", 6, **odds), _match("i", "2026-07-05", 6, **odds)]
    moved = sh.fixtures_page(_season(2026, results, [*ahead, *early])["eliteserien"])["block"]
    assert re.findall(r'<section id="runde-(\d+)"', moved)[:4] == ["4", "2", "5", "6"]   # one brought forward leaves its round

    club = sh.fixtures_page(body, body["table"][0])["block"]
    assert re.findall(r'<a class="static-match" href="/kamp/2026/(\w)/"', club) == ["e", "d", "f", "c", "b", "a"]
    assert club.index("Kampene som gjenstår") < club.index("Spilte kamper")


def test_the_europe_page_arrives_with_the_clubs_their_matches_and_the_tables(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    for name in ("no-tools.js", "en.js", "en-tools.js"):
        (site / "i18n" / name).write_text((ROOT / "public" / "i18n" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (data / "report.json").write_text(json.dumps(_season(2026, [_match("a", "2026-05-09", 1, home_goals=0, away_goals=2)])), encoding="utf-8")
    club = {"id": "viking", "name": "Viking", "comp": "cl", "place": 24, "points": 7, "played": 6, "of": 8, "by": 0, "now": "league", "stage": None}
    gone = club | {"id": "brann", "name": "Brann", "comp": "ecl", "place": 16, "points": 10, "now": "draw", "stage": "playoff", "meets": ["Ajax", "AGF"]}
    fell = {"id": "tromso", "name": "Tromsø", "comp": "ecl", "now": "out", "stage": "qpo"}      # never in a league phase
    match = {"comp": "cl", "time": "21:00", "home": "Viking", "home_id": "viking", "away_id": None, "crest": "europe/x"}
    (data / "europe.json").write_text(json.dumps({"season": 2026, "clubs": [club, gone, fell], "matches": [
        match | {"date": "2026-12-08", "away": "Feyenoord", "home_goals": 3, "away_goals": 2, "id": "f"},
        match | {"date": "2027-01-20", "away": "PSV Eindhoven", "home_goals": None, "away_goals": None, "id": "p"}]}), encoding="utf-8")
    clubs = [{"name": f"Klubb {n}", "id": None, "crest": "europe/x"} for n in range(1, 37)]
    clubs[23] = {"name": "Viking", "id": "viking"}
    table = [{"place": n, "played": 6, "won": 2, "drawn": 1, "lost": 3, "gf": 8, "ga": 10, "points": 7} for n in range(1, 37)]
    (data / "europe-cl.json").write_text(json.dumps({"comp": "cl", "clubs": clubs, "table": table, "matches": [{"date": "2026-12-09", "score": [1, 0]}]}), encoding="utf-8")

    pages.build_pages(site, data)

    page = (site / "europa" / "index.html").read_text(encoding="utf-8")
    block = re.search(r'<article class="static".*?</article>', page, re.DOTALL)[0]
    assert "Viking i Champions League og Brann i Conference League 2026/27" in page.split("</head>")[0]
    assert "Champions League: over terskelen på målforskjell" in block
    assert "Conference League: playoff mot Ajax eller AGF" in block
    assert "Conference League: slått ut i playoffen i kvaliken" in block
    assert "3–2" in block and "PSV Eindhoven" in block and "Onsdag 20. januar" in block
    assert block.count("static-table__zone") == 3 and "Klubb 36" in block and "−2" in block
    assert 'href="/klubb/viking/"' in block and 'href="/klubb/brann/"' not in block   # Brann has no page in this build
    assert "?comp=" not in block
    assert 'href="/europa/champions-league/"' in block
    assert 'href="/europa/kamp/f/"' not in block                                      # a match whose file is missing has no page
    assert "<loc>https://elitetracker.no/europa/</loc><lastmod>2026-12-09</lastmod>" in (site / "sitemap.xml").read_text(encoding="utf-8")


def test_the_own_pages_paths_are_ones_the_app_knows():
    pattern = re.search(r"if \(/(.+?)/\.test\(pathname\)\) return \{ view: 'page' \};", APP)[1].replace("\\/", "/")
    from elitetracker import static_html as sh
    for path in (sh.fixtures_path(), sh.fixtures_path("obosligaen"), sh.fixtures_path(team="Bodø/Glimt"),
                 sh.round_path("eliteserien", 2027, 1), sh.round_path("obosligaen", 2026, 30)):
        assert re.match(pattern, path), path

def _ended(up=("Strømsgodset", "FK Haugesund")):
    """A season that is over, its play-off included, and the next one's divisions."""
    row = lambda team, place, points, up=0.0, down=0.0: {"team": team, "team_id": team.lower(), "position": place, "points": points, "played": 30,  # noqa: E731
                                                         "rating": 1500.0, "position_probabilities": [1.0], "promotion_probability": up, "relegation_probability": down}
    es = _table([row("Bodø/Glimt", 1, 74), row("Viking", 2, 71), row("Hamarkameratene", 3, 32), row("Start", 4, 25, down=1.0)], "eliteserien", "Eliteserien")
    obos = _table([row("Strømsgodset", 1, 66, up=1.0), row("FK Haugesund", 2, 65, up=1.0), row("Kongsvinger", 3, 59), row("Raufoss", 4, 20, down=1.0)], "obosligaen", "OBOS-ligaen")
    tie = {"teams": {"hamkam": "Hamarkameratene", "kil": "Kongsvinger"}, "pairs": [{"top": "hamkam", "bottom": "kil", "p": 1.0, "stay": 1.0}],
           "matches": [{"home": "kil", "away": "hamkam", "date": "2026-12-17", "home_goals": 1, "away_goals": 1},
                       {"home": "hamkam", "away": "kil", "date": "2026-12-21", "home_goals": 1, "away_goals": 0}]}
    for body in (es, obos):
        body["model"], body["relegation_playoff"] = {"matches_remaining": 0}, tie
    club = lambda team: {"team": team, "team_id": team.lower()}  # noqa: E731
    after = {"eliteserien": _table([club(t) for t in ("Bodø/Glimt", "Viking", "Hamarkameratene", *up)], "eliteserien", "Eliteserien"),
             "obosligaen": _table([club(t) for t in ("Kongsvinger", "Start", "Jerv")], "obosligaen", "OBOS-ligaen")}
    return {"eliteserien": es, "obosligaen": obos}, after


def test_a_season_that_is_over_is_told_as_it_went():
    report, after = _ended()
    short, whole = pages._moves(report, after)
    assert short == ("Strømsgodset og Haugesund rykket opp fra OBOS-ligaen 2026. Raufoss rykket ned, og Jerv kommer opp fra 2. divisjon.")
    assert whole == short + " HamKam beholdt plassen i Eliteserien i kvaliken mot Kongsvinger (2–1 sammenlagt)."
    assert pages._playoff_result(report["obosligaen"]) == ("HamKam", "Kongsvinger", True, "2–1")
    assert pages._tool_search("playoff", report["eliteserien"], "x")[0].startswith("HamKam beholdt plassen i Eliteserien etter kvaliken mot Kongsvinger i 2026, 2–1 sammenlagt.")
    assert pages._playoff_items(report["eliteserien"]) == ["Kvalikkamp 17. desember 2026: Kongsvinger 1–1 HamKam", "Kvalikkamp 21. desember 2026: HamKam 1–0 Kongsvinger"]
    assert pages._podium(report["eliteserien"]) == "Bodø/Glimt vant Eliteserien 2026 med 74 poeng, foran Viking (71) og HamKam (32)."
    # A club that went up meets its next opponent in the other division.
    after["eliteserien"]["fixtures"] = [{"match_id": "a", "date": "2027-03-14", "time": "14:30", "home": "Strømsgodset", "away": "Hamarkameratene", "home_id": "strømsgodset", "away_id": "x"}]
    title, description = pages._club_copy(report["obosligaen"]["table"][0], report["obosligaen"], "OBOS-ligaen", after["eliteserien"])
    assert title == "Strømsgodset: neste kamp, tabell og rating — EliteTracker"
    assert description == "Strømsgodset vant OBOS-ligaen 2026 med 66 poeng. Neste kamp: Strømsgodset–HamKam 14. mars kl. 14:30. Rating 1500 og odds for hver kamp."


def test_nothing_is_told_as_over_before_it_is():
    report, after = _ended()
    report["obosligaen"]["relegation_playoff"]["pairs"][0]["stay"] = 0.62          # the play-off is still to come
    short, whole = pages._moves(report, after)
    assert short == whole and pages._playoff_result(report["obosligaen"]) is None
    for body in report.values():
        body["model"]["matches_remaining"] = 1
    assert pages._moves(report, after) is None and not pages._over(report["eliteserien"])


def test_the_browser_keeps_a_match_pages_own_title_and_description():
    # The route is written with this spacing (json.dumps); app.js looks for it to know a match page from hosting's fallback.
    page = pages.render_page(TEMPLATE, path="/kamp/2026/a/", title="T", description="D", route={"view": "match", "match": "a"}, block="")
    assert '"view": "match"' in re.search(r"name=\"et-route\" content='([^']*)'", page)[1].replace("&quot;", '"')
    assert """.includes('"view": "match"')""" in APP


def _tool_season(over):
    """Four clubs, two rounds and what the tools read, with the season played out or half-way."""
    clubs = [("Viking", 9, [1.0, 0, 0, 0]), ("Brann", 6, [0, 1.0, 0, 0]), ("Molde", 2, [0, 0, 1.0, 0]), ("Start", 1, [0, 0, 0, 1.0])]
    body = _table([{"team": name, "team_id": name.lower(), "position": i, "rating": 1500.0, "played": 6, "points": points, "goal_difference": 0,
                    "position_probabilities": chances, "attack": 2.0 - i / 10, "defence": 1.0} for i, (name, points, chances) in enumerate(clubs, 1)],
                  "eliteserien", "Eliteserien")
    body["model"]["matches_remaining"] = 0 if over else 6
    body["league"] |= {"matchdays": [{"date": "2026-05-01", "matches_played": 4}, {"date": "2026-08-01", "matches_played": 8 if over else 6}],
                       "bands": [{"label": "Champions", "first": 1, "last": 1, "tone": "champion"}, {"label": "Relegation", "first": 4, "last": 4, "tone": "relegation"}]}
    match = lambda mid, home, away, **more: {"match_id": mid, "date": "2026-05-01", "round": 1, "home": home, "away": away, "home_id": home.lower(), "away_id": away.lower()} | more  # noqa: E731
    body["results"] = [match("a", "Viking", "Start", home_goals=5, away_goals=0), match("b", "Brann", "Molde", home_goals=2, away_goals=2)]
    ahead = [match("c", "Viking", "Brann", home_win=0.5, draw=0.2, away_win=0.3, date="2026-09-01")]
    if not over:
        body["fixtures"] = ahead
    return body, ahead


def test_each_tools_page_gets_the_figures_its_tool_is_about(tmp_path):
    body, ahead = _tool_season(over=True)
    even = [["viking", 1, 1500, [0.4, 0.3, 0.2, 0.1]], ["brann", 2, 1500, [0.4, 0.3, 0.2, 0.1]], ["molde", 3, 1500, [0.2, 0.2, 0.3, 0.3]], ["start", 4, 1500, [0.0, 0.2, 0.3, 0.5]]]
    end = [[row["team_id"], row["position"], 1500, row["position_probabilities"]] for row in body["table"]]
    files = {
        "report": {"eliteserien": body},
        "report-2027": {"eliteserien": {"league": {"season": 2027}, "fixtures": ahead}},
        "timeline-2026": {"dates": {"2026-03-01": {"eliteserien": even}, "2026-05-01": {"eliteserien": even}, "2026-08-01": {"eliteserien": end}}},
        "review-2026": {"season": 2026, "leagues": {"eliteserien": {"luck": {"table": {"rows": [{"team": "Viking", "pts": 9, "xpts": 7.0, "usual": 7.5, "diff": 1.5}]}}}}},
        "careers": {"teams": [{"seasons": [{"season": year, "league": "eliteserien", "played": 6, "position": i, "points": 12 - 2 * i}]} for year in (2025, 2027) for i in range(1, 5 if year == 2025 else 4)]},
        "exciting-matches": {"leagues": ["eliteserien"], "teams": {"viking": "Viking", "start": "Start"}, "matches": [["old", "2015-05-01", 2015, 0, 1, "viking", "start", 4, 3], ["a", "2026-05-01", 2026, 0, 1, "viking", "start", 5, 0]]},
    }
    files["europe-ratings"] = {"asof": "2026-12-31", "clubs": [["Viking", "NOR", 1800, "viking", None], *([f"Klubb {n}", "ESP", 1700 - 10 * n, None, None] for n in range(6))],
                               "leagues": [["NOR", "Eliteserien", 1800, 1, 0], ["ESP", "LaLiga", 1675, 6, 1]]}
    site, data = tmp_path / "public", tmp_path / "public" / "data"
    data.mkdir(parents=True)
    (site / "i18n").mkdir()
    for name in ("no.js", "no-tools.js", "en.js", "en-tools.js"):
        (site / "i18n" / name).write_text((ROOT / "public" / "i18n" / name).read_text(encoding="utf-8"), encoding="utf-8")
    for name, payload in files.items():
        (data / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    for slug in ("flakstabellen", "beste-kamper"):
        (site / "utforsk" / slug).mkdir(parents=True)
        (site / "utforsk" / slug / "index.html").write_text(pages.with_block(TEMPLATE, "<h1>x</h1>"), encoding="utf-8")
    (site / "kamp" / "2026" / "a").mkdir(parents=True)
    (site / "kamp" / "2026" / "a" / "index.html").write_text("", encoding="utf-8")

    found = tool_figures.tool_figures(data)
    text = {item: re.sub(r"<[^>]+>", " ", block).replace("\u00a0", " ") for item, block in found.items()}
    assert all(found.values()) and set(found) == set(pages.EXPLORE) - {"referees", "playoff"}
    assert "Før start" in text["races"] and re.search(r"Viking\s+40 %\s+40 %\s+100 %", text["races"]) and re.search(r"Start\s+50 %\s+50 %\s+100 %", text["races"])
    assert re.search(r"Viking\s+2\.0\s+2\.0\s+1\.0", text["mountain"])
    assert "De fem første kampene i 2027" in text["runin"] and re.search(r"Brann\s+Viking \(b\)\s+1\s+1\.1", text["runin"])
    assert re.search(r"2025\s+10\s+6", text["points"]) and "2027" not in text["points"]   # first and the last safe place
    assert "Viking 9, Brann 6" in text["whatif"] and "Molde 2, Start 1" in text["whatif"]
    assert re.search(r"Viking\s+Norge\s+1800", text["ratings"]) and re.search(r"Spania\s+LaLiga\s+1675\s+1680", text["ratings"])   # all six, then the five best
    assert "Viking 5–0 Start" in text["review"] and "+1.5" in text["luck"]

    assert tool_figures.add_tool_figures(site, data) == 2
    best = (site / "utforsk" / "beste-kamper" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/kamp/2026/a/">' in best and "Viking 4–3 Start" in best and "/kamp/2015/old/" not in best   # no page, no link


def test_the_tools_say_what_is_left_while_the_season_runs_and_nothing_before_it(tmp_path):
    body, _ = _tool_season(over=False)
    assert "Kampene som gjenstår" in tool_figures.runin(body, None)
    assert tool_figures.points(body, {"teams": []}) == "" and tool_figures.luck(None, "eliteserien") == "" and tool_figures.races(body, None) == ""
    for row in body["table"]:
        row["played"] = 0
    body["results"] = []
    days = {"dates": {"2026-03-01": {"eliteserien": [["viking", 1, 1500, [1.0, 0, 0, 0]]]}}}
    assert tool_figures.whatif(body) == tool_figures.review(body) == tool_figures.races(body, days) == tool_figures.mountain(body, days) == ""


def test_a_new_season_says_its_own_year_and_keeps_the_last_ones_answers_until_it_starts(tmp_path):
    old, _ = _tool_season(over=True)
    new = json.loads(json.dumps(old))
    new["league"] |= {"season": 2027, "matchdays": []}
    new["model"]["matches_remaining"], new["results"] = 12, []
    for row in new["table"]:
        row["played"] = row["points"] = 0
    data = tmp_path
    (data / "report.json").write_text(json.dumps({"eliteserien": new}), encoding="utf-8")
    (data / "report-2026.json").write_text(json.dumps({"eliteserien": old}), encoding="utf-8")
    found = tool_figures.tool_figures(data)
    assert "Tabell 2026" in found["review"] and "Gull 2026" in found["whatif"] and "Viking 5–0 Start" in found["review"]

    head = TEMPLATE.replace("</head>", '<meta name="description" content="Hvem vinner Eliteserien 2026?">\n</head>') if 'name="description"' not in TEMPLATE else TEMPLATE
    head = re.sub(r"<title>.*?</title>", "<title>Eliteserien 2026: odds</title>", head)
    front = pages.front_page(head, data)
    assert "<title>Eliteserien 2027: odds</title>" in front and "2026" not in front.partition("</head>")[0]


def test_the_review_is_named_by_its_own_season():
    shared = (ROOT / "public" / "app" / "shared.js").read_text(encoding="utf-8")
    assert f"const REVIEW_SEASON = {pages.REVIEW_SEASON};" in shared


def test_a_club_has_no_place_before_its_first_match():
    row = {"team_id": "viking", "team": "Viking", "position": 15, "rating": 1839.2, "played": 0, "points": 0, "goal_difference": 0}
    body = {"league": {"slug": "eliteserien", "season": 2027}, "model": {"matches_remaining": 240}}
    assert pages._club_items(row, body, "Eliteserien")[0] == "Eliteserien 2027: ingen kamper spilt ennå, rating 1839"
    assert pages._club_items({**row, "played": 1, "points": 3}, body, "Eliteserien")[0].startswith("15. plass i Eliteserien 2027: 3 poeng")


def test_each_competition_and_each_norwegian_match_in_europe_has_a_page(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    for name in ("no-tools.js", "en.js", "en-tools.js"):
        (site / "i18n" / name).write_text((ROOT / "public" / "i18n" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (data / "report.json").write_text(json.dumps(_season(2026, [_match("a", "2026-05-09", 1, home_goals=0, away_goals=2)])), encoding="utf-8")
    club = {"id": "viking", "name": "Viking", "comp": "cl", "place": 2, "points": 7, "played": 6, "of": 8, "by": 0, "now": "league", "stage": None}
    row = {"comp": "cl", "time": "21:00", "home": "Viking", "home_id": "viking", "away_id": None, "crest": "europe/x"}
    (data / "europe.json").write_text(json.dumps({"season": 2026, "clubs": [club], "matches": [
        row | {"date": "2026-12-08", "away": "Feyenoord", "home_goals": 3, "away_goals": 2, "id": "f"},
        row | {"date": "2027-01-20", "away": "PSV Eindhoven", "home_goals": None, "away_goals": None, "id": "p"}]}), encoding="utf-8")
    clubs = [{"name": "Ajax", "id": None, "crest": "europe/a"}, {"name": "Viking", "id": "viking"}, {"name": "PSV Eindhoven", "id": None, "crest": "europe/x"}]
    table = [{"place": n, "played": 6, "won": 2, "drawn": 1, "lost": 3, "gf": 8, "ga": 10, "points": 7} for n in (1, 2, 3)]
    (data / "europe-cl.json").write_text(json.dumps({"comp": "cl", "season": 2026, "clubs": clubs, "table": table, "matches": [
        {"r": 6, "date": "2026-12-09", "score": [1, 0], "h": 0, "a": 2, "id": "x"},
        {"r": 7, "date": "2027-01-20", "time": "21:00", "h": 1, "a": 2, "id": "p", "p": [0.5, 0.25, 0.25]},
        {"r": 7, "date": "2027-01-20", "time": "21:00", "h": 0, "a": 2, "id": "y", "p": [0.5, 0.25, 0.25]}]}), encoding="utf-8")
    (data / "europe-match").mkdir()
    viking = {"name": "Viking", "id": "viking", "rating": 1822, "rank": 80, "change": 0,
              "form": [{"id": "f", "date": "2026-12-08", "home": True, "score": [3, 2], "other": {"name": "Feyenoord", "id": None, "crest": "europe/x"}}]}
    other = {"id": None, "crest": "europe/x", "rating": 1900, "rank": 40, "change": -4, "form": []}
    match = {"comp": "cl", "season": 2026, "rounds": 8, "time": "21:00", "home": viking, "p": [0.5, 0.25, 0.25]}
    (data / "europe-match" / "f.json").write_text(json.dumps(match | {"id": "f", "r": 6, "date": "2026-12-08", "score": [3, 2], "xg": [1.5, 1.2], "away": other | {"name": "Feyenoord"}}), encoding="utf-8")
    (data / "europe-match" / "p.json").write_text(json.dumps(match | {"id": "p", "r": 7, "date": "2027-01-20", "away": other | {"name": "PSV Eindhoven"}}), encoding="utf-8")

    pages.build_pages(site, data)

    read = lambda path: (site / path / "index.html").read_text(encoding="utf-8")  # noqa: E731
    comp, done, coming, sitemap = read("europa/champions-league"), read("europa/kamp/f"), read("europa/kamp/p"), (site / "sitemap.xml").read_text(encoding="utf-8")
    assert "<title>Champions League 2026/27: tabell, kamper og odds" in comp and "Viking er nr. 2 av 3 i ligafasen" in comp
    assert comp.count('href="/europa/kamp/p/"') == 2 and "/europa/kamp/y/" not in comp     # the other clubs' matches have no page
    assert '"view": "europe", "comp": "cl"' in comp.replace("&quot;", '"')
    assert "Viking–Feyenoord 3–2, 8. desember 2026" in done and "Uendret i kampen" in done and "−4 i kampen" in done
    assert "Modellens odds: Viking 50 %, uavgjort 25 %, PSV Eindhoven 25 %" in coming and 'href="/europa/kamp/f/"' in coming
    assert 'href="/europa/kamp/f/"' in read("europa")
    for path, day in (("champions-league", "2026-12-09"), ("kamp/f", "2026-12-08")):
        assert f"<loc>https://elitetracker.no/europa/{path}/</loc><lastmod>{day}</lastmod>" in sitemap
    assert "/europa/europaligaen/</loc>" in sitemap and "/europa/kamp/p/</loc>" in sitemap
    slugs = re.search(r"const EUROPE_SLUGS = \{(.*?)\};", (ROOT / "public" / "app" / "shared.js").read_text(encoding="utf-8"))[1]
    assert dict(re.findall(r"(\w+): '([a-z-]+)'", slugs)) == pages.sh.EUROPE_SLUGS


def test_a_club_that_has_left_the_divisions_keeps_its_page(tmp_path):
    site, data = _site(tmp_path), tmp_path / "public" / "data"
    (data / "report.json").write_text(json.dumps(_season(2026, [])), encoding="utf-8")
    gone = {"team": "Borte", "team_id": "borte", "current_rating": 1275.1, "peak": ["2022-08-04", 1445.7], "points": [["2025-11-08", 1274.8, -2.4]], "seasons": [
        {"season": year, "league": "obosligaen", "league_name": "OBOS-ligaen", "position": 16, "played": 30, "points": 20, "goal_difference": -49, "rating_end": 1272.6} for year in range(2021, 2026)]}
    brief = gone | {"team": "Snartur", "team_id": "snartur", "seasons": gone["seasons"][:1]}
    (data / "careers.json").write_text(json.dumps({"teams": [gone, brief]}), encoding="utf-8")

    pages.build_pages(site, data)

    page = (site / "klubb" / "borte" / "index.html").read_text(encoding="utf-8")
    assert "Borte ble nummer 16 i OBOS-ligaen 2025, med 20 poeng" in page and "−49" in page and "4. august 2022</span>" in page.replace("</small>", "</span>")
    assert "/klubb/borte/</loc><lastmod>2025-11-08</lastmod>" in (site / "sitemap.xml").read_text(encoding="utf-8")
    assert 'href="/klubb/borte/"' in (site / "stige" / "index.html").read_text(encoding="utf-8")
    assert not (site / "klubb" / "snartur").exists()                                       # one season here is not a page
