"""What a deploy does to `public/` after the build: `python -m elitetracker.publish public`.

Run on CI's checkout only (deploy.yml): it rewrites the committed files in place, so it asks for
`--yes` anywhere else. A local site and the dev server use the files as they are.

1. The front page gets its own HTML (`pages.front_block`), as the route pages got theirs in the build.
2. Every script and stylesheet is minified by esbuild. It is a deploy tool, not a dependency of the
   site: about 450 KB of compressed code on a first visit becomes 260 KB, which Python's standard
   library has no safe way to do (template literals and regexes). Without it on the PATH the step
   warns and goes on with the files as written.
3. Each page's run of stylesheets, and its run of deferred scripts, becomes one file under `/assets/`
   with its content's hash in the name. firebase.json caches those for good, so a return visit asks
   for the page and its data alone. Files the app fetches when it needs them keep their own address.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

from elitetracker.pages import front_block, with_block

_STYLES = re.compile(r'(?:<link rel="stylesheet" href="/(?!assets/)[\w./-]+\.css">\s*)+')
_SCRIPTS = re.compile(r'(?:<script src="/(?!assets/)[\w./-]+\.js" defer></script>\s*)+')
_ADDRESS = re.compile(r'(?:href|src)="/([^"]+)"')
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


def bundle(site: Path) -> int:
    """Point every page at one stylesheet and one script; returns the number of bundles written."""
    assets = site / "assets"
    made: dict[tuple[str, ...], str] = {}

    def address(names: tuple[str, ...], kind: str) -> str:
        if names not in made:
            # A script's last line may be a comment or lack its semicolon.
            joined = ("\n;\n" if kind == "js" else "\n").join((site / name).read_text(encoding="utf-8") for name in names)
            data = joined.encode("utf-8")
            made[names] = f"/assets/{hashlib.sha256(data).hexdigest()[:12]}.{kind}"
            assets.mkdir(exist_ok=True)
            (site / made[names].strip("/")).write_bytes(data)
        return made[names]

    def styles(match: re.Match[str]) -> str:
        return f'<link rel="stylesheet" href="{address(tuple(_ADDRESS.findall(match[0])), "css")}" onerror="{_AGAIN}">\n'

    def scripts(match: re.Match[str]) -> str:
        return f'<script src="{address(tuple(_ADDRESS.findall(match[0])), "js")}" defer onerror="{_AGAIN}"></script>\n'

    for page in site.rglob("*.html"):
        if "data" in page.relative_to(site).parts[:1]:
            continue
        text = page.read_text(encoding="utf-8")
        new = _SCRIPTS.sub(scripts, _STYLES.sub(styles, text))
        if new != text:
            page.write_text(new, encoding="utf-8")
    return len(made)


def publish(site: Path) -> None:
    front = site / "index.html"
    if (site / "data" / "report.json").exists():
        front.write_text(with_block(front.read_text(encoding="utf-8"), front_block(site / "data")), encoding="utf-8")
    minified = minify(site)
    print(f"{bundle(site)} bundles, {'minified' if minified else 'as written'}")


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
