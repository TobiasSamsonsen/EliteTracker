"""What a deploy does to `public/` after the build: `python -m elitetracker.publish public`.

Run on CI's checkout only (deploy.yml): it rewrites the committed files in place, so it asks for
`--yes` anywhere else. A local site and the dev server use the files as they are.

1. The front page gets its own HTML (`pages.front_block`), as the route pages got theirs in the build.
2. Every script and stylesheet is minified by esbuild. It is a deploy tool, not a dependency of the
   site: about 450 KB of compressed code on a first visit becomes 260 KB, which Python's standard
   library has no safe way to do (template literals and regexes). Without it on the PATH the step
   warns and goes on with the files as written.
3. A script or stylesheet that another names (a view's code, index.html's VIEW_CODE) gets a copy under
   `/assets/` with its content's hash in the name, and is asked for by it. The plain address stays, for
   a page read before the deploy (i18n.js `plainAddress`).
4. Each page's run of deferred scripts becomes one file under `/assets/`, named the same way.
5. Stylesheets do not hold up the first paint. A page has the rules its own HTML needs in it, and the
   app's pages name a sheet per view with the rules that view's scripts can ask for, and one with all
   of them for the views after it (css_split.py; i18n.js `needStyles`).

firebase.json caches `/assets/` for good, so a return visit asks for the page and its data alone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from functools import cache
from multiprocessing import Pool
from pathlib import Path
from typing import Any

from elitetracker.css_split import font_faces, page_words, script_words, usable
from elitetracker.pages import front_block, with_block

_STYLES = re.compile(r'(?:<link rel="stylesheet" href="/(?!assets/)[\w./-]+\.css">\s*)+')
_SCRIPTS = re.compile(r'(?:<script src="/(?!assets/)[\w./-]+\.js" defer></script>\s*)+')
_ADDRESS = re.compile(r'(?:href|src)="/([^"]+)"')
_QUOTED = re.compile(r"""(["'`])(/[\w./-]+\.(?:js|css))\1""")
_INLINE = re.compile(r"<script>.*?</script>", re.S)
# The view this address opens gets its own sheet (OPENING_VIEW and needStyles: index.html, i18n.js).
_SHEETS = """<script>
  var SHEETS = NAMES;
  SHEETS.landing = OPENING_VIEW;
  SHEETS.own = SHEETS.views[OPENING_VIEW] || SHEETS.views.core;
  document.head.appendChild(Object.assign(document.createElement('link'), { rel: 'preload', as: 'style', href: SHEETS.own }));
</script>
<noscript data-sheets></noscript>
"""
# A page read just before a deploy may ask for a bundle the deploy took away: read the page again, once a minute at most.
_AGAIN = "if(!(Date.now()-sessionStorage.assetRetry<6e4)){sessionStorage.assetRetry=Date.now();location.reload()}"


def code_files(site: Path) -> list[Path]:
    """The site's own scripts and stylesheets: nothing vendored, built or already bundled."""
    own = [*site.glob("*.js"), *site.glob("*.css")]
    for folder in ("app", "i18n", "styles"):
        own += [*(site / folder).glob("**/*.js"), *(site / folder).glob("**/*.css")]
    return sorted(own)


def minify(site: Path) -> bool:
    """Every file of `code_files` in place; False (and nothing touched) without esbuild. The scripts are
    classic ones that share their top-level names, which esbuild leaves alone when it is given no format."""
    esbuild = shutil.which("esbuild")
    if not esbuild:
        print("::warning::esbuild is not installed: the site goes out unminified")
        return False
    files = [str(path.relative_to(site)) for path in code_files(site)]
    subprocess.run([esbuild, *files, "--minify", "--charset=utf8", "--outdir=.", "--outbase=.", "--allow-overwrite", "--log-level=warning"],
                   cwd=site, check=True)
    return True


def _write_asset(site: Path, name: str, text: str) -> str:
    """`text` as `/assets/<name>.<hash>.<ext>`; returns that address."""
    data = text.encode("utf-8")
    stem, _, kind = name.rpartition(".")
    address = f"/assets/{stem}.{hashlib.sha256(data).hexdigest()[:8]}.{kind}"
    path = site / address.strip("/")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)
    return address


def name_by_content(site: Path) -> dict[str, str]:
    """Every code file that a script or a page's inline script names, as a file under `/assets/`, and the
    scripts that name them rewritten; returns the new address of each."""
    files = {f"/{path.relative_to(site).as_posix()}": path for path in code_files(site)}
    named: dict[str, str] = {}
    done: set[str] = set()

    def settle(address: str) -> None:
        # What a file names comes first: its own hash covers their names.
        if address in done:
            return
        done.add(address)
        text = files[address].read_text(encoding="utf-8")
        new = _QUOTED.sub(point, text) if address.endswith(".js") else text
        if new != text:
            files[address].write_text(new, encoding="utf-8")

    def point(match: re.Match[str]) -> str:
        address = match[2]
        if address not in files:
            return match[0]
        settle(address)
        if address not in named:
            named[address] = _write_asset(site, address.strip("/"), files[address].read_text(encoding="utf-8"))
        return f"{match[1]}{named[address]}{match[1]}"

    for address in files:
        settle(address)
    for page in _pages(site):
        text = page.read_text(encoding="utf-8")
        new = _INLINE.sub(lambda script: _QUOTED.sub(point, script[0]), text)
        if new != text:
            page.write_text(new, encoding="utf-8")
    return named


def _pages(site: Path) -> list[Path]:
    return [page for page in sorted(site.rglob("*.html")) if page.relative_to(site).parts[0] != "data"]


def view_files(page: str) -> dict[str, list[str]]:
    """index.html's VIEW_CODE: the scripts each view brings (none for the views the core draws)."""
    found = re.search(r"VIEW_CODE = \{(.*?)\n  \};", page, re.S)
    if not found:
        return {}
    return {key: re.findall(r"'/([^']+\.js)'", files) for key, files in re.findall(r"^ *'?([\w:]+)'?: \[(.*?)\]", found[1], re.M)}


def _of_view(page: str, key: str) -> str:
    """index.html without the sections of other views than `key`, which stay hidden until one of them opens
    (and the whole stylesheet with it). An overlay's key, or `core`, keeps them all."""
    view = key.partition(":")[0]
    sections = re.compile(r'<section data-section="([^"]*)".*?\n    </section>', re.S)
    if not any(view in found[1].split() for found in sections.finditer(page)):
        return page
    return sections.sub(lambda found: found[0] if view in found[1].split() else "", page)


class _Bundler:
    """Joins the pages' scripts and styles; what pages share is worked out once. All of it follows from the
    files alone, so several processes can each do a part of the pages and write the same assets."""

    def __init__(self, site: Path, known: dict[tuple, Any] | None = None):
        self.site = site
        self.made: set[str] = set()
        # What was worked out so far; a worker process starts with what the first page needed, which is
        # nearly all there is (the sheets of the views alone take seconds).
        self.known = dict(known or {})
        self.read = cache(lambda name: (site / name).read_text(encoding="utf-8"))

    def once(self, work: Callable[..., Any], *of: Any) -> Any:
        key = (work.__name__, *of)
        if key not in self.known:
            self.known[key] = work(*of)
        return self.known[key]

    def asset(self, name: str, text: str) -> str:
        self.made.add(address := _write_asset(self.site, name, text))
        return address

    def _script(self, names: tuple[str, ...]) -> str:
        # A script's last line may be a comment or lack its semicolon.
        text = "\n".join(f"{self.read(name)}\n;" for name in names)
        return f'<script src="{self.asset("page.js", text)}" defer onerror="{_AGAIN}"></script>\n'

    def _fonts_and_rules(self, names: tuple[str, ...]) -> tuple[str, str]:
        return font_faces("\n".join(map(self.read, names)))

    def _sheets(self, css: str, scripts: tuple[str, ...], front: str) -> str:
        """The inline script that names the app's sheets: every rule, and those of each view."""
        core = [*map(self.read, scripts)]
        views = {key: self.asset(f"styles/{key.replace(':', '-')}.css",
                                 usable(css, script_words(_of_view(front, key), *core, *map(self.read, files))))
                 for key, files in {"core": [], **view_files(front)}.items()}
        return _SHEETS.replace("NAMES", json.dumps({"all": self.asset("styles/all.css", css), "views": views}, separators=(",", ":")))

    def finish(self, page: Path, front: str) -> None:
        """Rewrite one page. `front`: index.html as it was before any page was rewritten."""
        text = page.read_text(encoding="utf-8")
        run, styles = _SCRIPTS.search(text), _STYLES.search(text)
        scripts = tuple(_ADDRESS.findall(run[0])) if run else ()
        if run:
            text = text.replace(run[0], self.once(self._script, scripts))
        if styles:
            fonts, css = self.once(self._fonts_and_rules, tuple(_ADDRESS.findall(styles[0])))
            if view_files(text):
                block = (f"<style>{fonts}</style>\n<style data-early>{usable(css, page_words(text))}</style>\n"
                         f"{self.once(self._sheets, css, scripts, front)}")
            else:
                block = f"<style>{fonts}{usable(css, script_words(text, *map(self.read, scripts)))}</style>\n"
            text = text.replace(styles[0], block)
        if run or styles:
            page.write_text(text, encoding="utf-8")


_BUNDLER: _Bundler | None = None    # a worker process's own
_FRONT = ""


def _start_worker(site: Path, front: str, known: dict[tuple, Any]) -> None:
    global _BUNDLER, _FRONT
    _BUNDLER, _FRONT = _Bundler(site, known), front


def _finish_some(pages: list[Path]) -> set[str]:
    for page in pages:
        _BUNDLER.finish(page, _FRONT)
    return _BUNDLER.made


def bundle(site: Path) -> int:
    """Join each page's scripts into one file, and put its styles in it or behind it; returns the number
    of files written. A whole site has some 2,000 pages, whose HTML takes a while to read, so they are
    shared out over the cores; a few are not worth starting processes for."""
    front = (site / "index.html").read_text(encoding="utf-8")
    # The page with every rule first, here, so that the assets all pages share are there before the workers start.
    first, pages = site / "index.html", [page for page in _pages(site) if page != site / "index.html"]
    own = _Bundler(site)
    styles = _STYLES.search(front)
    own.finish(first, front)
    if styles and view_files(front):
        # The plain copy is what a page read before the next deploy falls back on.
        (site / "styles" / "all.css").write_text(own.once(own._fonts_and_rules, tuple(_ADDRESS.findall(styles[0])))[1], encoding="utf-8")
    jobs = min(os.cpu_count() or 1, 8)
    if jobs == 1 or len(pages) < 200:
        for page in pages:
            own.finish(page, front)
        return len(own.made)
    made = set(own.made)
    with Pool(jobs, initializer=_start_worker, initargs=(site, front, own.known)) as pool:
        for some in pool.imap_unordered(_finish_some, [pages[at:at + 25] for at in range(0, len(pages), 25)]):
            made |= some
    return len(made)


def publish(site: Path) -> None:
    front = site / "index.html"
    if (site / "data" / "report.json").exists():
        front.write_text(with_block(front.read_text(encoding="utf-8"), front_block(site / "data")), encoding="utf-8")
    clock = [time.perf_counter()]

    def took(step: str) -> None:
        clock.append(time.perf_counter())
        print(f"  {step}: {clock[-1] - clock[-2]:.1f} s", flush=True)

    minified = minify(site)
    took("minify")
    name_by_content(site)
    took("name by content")
    made = bundle(site)
    took("bundle")
    print(f"{made} files for the pages, {'minified' if minified else 'as written'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("site", type=Path)
    parser.add_argument("--yes", action="store_true", help="rewrite the files in place outside CI too (on a copy)")
    args = parser.parse_args(argv)
    if not (args.yes or os.environ.get("CI")):
        parser.error("this rewrites the site's files in place; run it on a copy, with --yes")
    publish(args.site)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
