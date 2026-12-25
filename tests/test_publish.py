"""The deploy step: one hashed script and stylesheet a page, over a copy of the site."""

import json
import re
from pathlib import Path

import pytest

from elitetracker import publish

ROOT = Path(__file__).resolve().parent.parent


def _site(tmp_path):
    for name, text in {"styles/a.css": "a{color:red}", "styles/b.css": "b{color:blue}", "app/one.js": "const one = 1; // last line",
                       "app.js": "const two = one + 1;", "app/lazy.js": "lazy()"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    page = ('<head><link rel="stylesheet" href="/styles/a.css">\n<link rel="stylesheet" href="/styles/b.css">\n<link rel="icon" href="/i.svg"></head>'
            '<body><script>inline()</script><script src="/app/one.js" defer></script>\n<script src="/app.js" defer></script>\n</body>')
    for name in ("index.html", "klubb/viking/index.html"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(page, encoding="utf-8")
    return tmp_path


def test_each_page_gets_one_script_and_one_stylesheet_with_the_contents_hash(tmp_path):
    site = _site(tmp_path)
    assert publish.bundle(site) == 2
    front = (site / "index.html").read_text(encoding="utf-8")
    assert front == (site / "klubb" / "viking" / "index.html").read_text(encoding="utf-8")
    css, js = re.findall(r'"(/assets/[0-9a-f]{12}\.(?:css|js))"', front)
    assert (site / css.strip("/")).read_text(encoding="utf-8") == "a{color:red}\nb{color:blue}"
    assert (site / js.strip("/")).read_text(encoding="utf-8") == "const one = 1; // last line\n;\nconst two = one + 1;"
    assert "/app/one.js" not in front and "/styles/" not in front and "<script>inline()</script>" in front
    assert (site / "app" / "lazy.js").exists()   # fetched by name when it is needed
    assert publish.bundle(site) == 0             # a second run finds nothing left to join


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
    assert pages["headers"][0]["value"] == "no-cache"
    assert all(re.search(pages["regex"], path) for path in ("/", "/tabell/", "/kamp/2026/2qb3ksxh/"))
    assert not any(re.search(pages["regex"], path) for path in ("/assets/ab12.js", "/logos/viking.webp", "/og/forside.jpg"))
    # The last rule that matches wins, so the bundles come after the general one for scripts.
    assert sources.index("/assets/**") > sources.index("**/*.@(html|js|css)")
    assert "immutable" in headers[sources.index("/assets/**")]["headers"][0]["value"]
    deploy = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert deploy.index("elitetracker.build_site") < deploy.index("elitetracker.publish public") < deploy.index("action-hosting-deploy")
