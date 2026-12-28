"""The deploy step: one hashed script and stylesheet a page, over a copy of the site."""

import json
import re
from pathlib import Path

import pytest

from elitetracker import css_split, publish

ROOT = Path(__file__).resolve().parent.parent


def _site(tmp_path):
    for name, text in {"styles/a.css": "@font-face{font-family:F;src:url(/f.woff2)}\n.om{color:red}.one-3{top:0}.lazy .x{left:0}", "styles/b.css": ".b{color:blue}",
                       "app/one.js": "const one = 1; load('/app/lazy.js') // last line", "app.js": "const two = one + `one-${one}`;", "app/lazy.js": "add('lazy x')"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    page = ('<head><script>var VIEW_CODE = {\n    late: [\'/app/lazy.js\'],\n  };</script>'
            '<link rel="stylesheet" href="/styles/a.css">\n<link rel="stylesheet" href="/styles/b.css">\n<link rel="icon" href="/i.svg"></head>'
            '<body><p class="b">Hei</p><script>inline()</script><script src="/app/one.js" defer></script>\n<script src="/app.js" defer></script>\n</body>')
    for name in ("index.html", "klubb/viking/index.html"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(page, encoding="utf-8")
    (tmp_path / "about.html").write_text('<link rel="stylesheet" href="/styles/a.css"><p class="om">Om</p>', encoding="utf-8")
    return tmp_path


def _at(site, address):
    return (site / address.strip("/")).read_text(encoding="utf-8")


def test_each_page_gets_one_script_and_its_own_rules_with_the_contents_hash(tmp_path):
    site = _site(tmp_path)
    publish.name_by_content(site)
    publish.bundle(site)
    front = (site / "index.html").read_text(encoding="utf-8")
    assert front == (site / "klubb" / "viking" / "index.html").read_text(encoding="utf-8")
    [lazy] = re.findall(r"late: \['(/assets/app/lazy\.[0-9a-f]{8}\.js)'\]", front)
    assert _at(site, lazy) == _at(site, "app/lazy.js") == "add('lazy x')"    # and at its plain address, for a page from before
    [script] = re.findall(r'<script src="(/assets/page\.[0-9a-f]{8}\.js)" defer', front)
    assert _at(site, script) == f"const one = 1; load('{lazy}') // last line\n;\nconst two = one + `one-${{one}}`;\n;"
    # The first paint has the fonts and what the page's own HTML needs in it; no stylesheet holds it up.
    assert "<style>@font-face{font-family:F;src:url(/f.woff2)}</style>" in front and "<style data-early>.b{color:blue}</style>" in front
    assert 'rel="stylesheet"' not in front and "<script>inline()</script>" in front
    sheets = json.loads(re.search(r"var SHEETS = (.*?);\n", front)[1])
    # `.one-3` may come of the scripts' `one-${one}`; `.lazy .x` only of the late view's.
    assert _at(site, sheets["views"]["core"]) == ".one-3{top:0}.b{color:blue}"
    assert _at(site, sheets["views"]["late"]) == ".one-3{top:0}.lazy .x{left:0}.b{color:blue}"
    assert re.sub(r"\s", "", _at(site, sheets["all"])) == ".om{color:red}.one-3{top:0}.lazy.x{left:0}.b{color:blue}"
    # A page without the app holds all it needs.
    assert (site / "about.html").read_text(encoding="utf-8") == '<style>@font-face{font-family:F;src:url(/f.woff2)}.om{color:red}</style>\n<p class="om">Om</p>'


def test_a_rule_is_left_out_only_when_nothing_writes_its_class():
    css = ("a{top:0}.open:not(.shut),.gone{top:1px}@media (width<9px){.gone{top:2px}.open .x-9{top:3px}}@media print{.gone{top:4px}}"
           "@keyframes spin{to{top:0}}@keyframes stop{to{top:0}}.open{animation:spin 1s}")
    assert css_split.usable(css, css_split.script_words("el('open', `x-long-${n}`, 'x-' + n)")) == (
        "a{top:0}.open:not(.shut){top:1px}@keyframes spin{to{top:0}}.open{animation:spin 1s}")
    assert ".open .item-9{top:3px}" in css_split.usable(css.replace("x-9", "item-9"), css_split.script_words("open item-${n}"))
    assert css_split.usable(".row-name{a:b}.row--t2{a:b}.far-name{a:b}", css_split.script_words("team('row'); `${cls}-name row--t${tier}`")) == ".row-name{a:b}.row--t2{a:b}"
    # A page's HTML has only the elements in it, and what is hidden shows nothing.
    words = css_split.page_words('<main class="shell"><p id="lead">x</p><div hidden><b class="later">y</b></div><dialog><i class="box"></i></dialog></main>')
    assert css_split.usable(".shell>p{a:b}.later{a:b}.box{a:b}table{a:b}#lead,.shell b{a:b}", words) == ".shell>p{a:b}#lead{a:b}"


def test_the_real_pages_scripts_and_styles_are_runs_the_step_can_join():
    page = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    assert len(publish._STYLES.findall(page)) == 1 and len(publish._SCRIPTS.findall(page)) == 1
    assert not re.search(r'<link rel="stylesheet"|<script src=', publish._SCRIPTS.sub("", publish._STYLES.sub("", page)))


def test_it_will_not_rewrite_a_working_copy(tmp_path, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(SystemExit):
        publish.main([str(_site(tmp_path))])
    assert not (tmp_path / "assets").exists()


def test_hosting_keeps_the_bundles_for_good_and_the_deploy_makes_them():
    headers = json.loads((ROOT / "firebase.json").read_text(encoding="utf-8"))["hosting"]["headers"]
    sources = [rule.get("source") for rule in headers]
    # A route page holds odds and names its bundles: a browser must ask for it again, as for the front page.
    pages = next(rule for rule in headers if "regex" in rule)
    # Firebase's own servers keep it until the next deploy, which clears them.
    asked_again = "public, max-age=0, s-maxage=31536000, must-revalidate"
    assert pages["headers"][0]["value"] == asked_again
    data = next(rule for rule in headers if rule.get("source") == "/data/**")
    assert {"key": "Cache-Control", "value": asked_again} in data["headers"]
    assert all(re.search(pages["regex"], path) for path in ("/", "/tabell/", "/kamp/2026/2qb3ksxh/"))
    assert not any(re.search(pages["regex"], path) for path in ("/assets/ab12.js", "/logos/viking.webp", "/og/forside.jpg"))
    # The last rule that matches wins, so the bundles come after the general one for scripts.
    assert sources.index("/assets/**") > sources.index("**/*.@(html|js|css)")
    assert "immutable" in headers[sources.index("/assets/**")]["headers"][0]["value"]
    deploy = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert deploy.index("elitetracker.build_site") < deploy.index("elitetracker.publish public") < deploy.index("action-hosting-deploy")


def test_a_whole_sites_pages_are_finished_side_by_side_with_the_same_result(tmp_path):
    sites = [tmp_path / "few", tmp_path / "many"]
    for site, pages in zip(sites, (3, 230)):
        site.mkdir()
        _site(site)
        page = (site / "index.html").read_text(encoding="utf-8")
        for n in range(pages):
            (site / "kamp").mkdir(exist_ok=True)
            (site / "kamp" / f"{n}.html").write_text(page.replace('class="b"', 'class="om"') if n % 2 else page, encoding="utf-8")
        publish.name_by_content(site)
    few, many = (publish.bundle(site) for site in sites)
    assert few == many
    for name in ("index.html", "about.html", "styles/all.css"):
        assert _at(sites[0], name) == _at(sites[1], name)
    for n in range(230):
        assert _at(sites[1], f"kamp/{n}.html") == _at(sites[0], f"kamp/{n % 2}.html")
    assert {p.name for p in sites[0].rglob("assets/**/*")} == {p.name for p in sites[1].rglob("assets/**/*")}
