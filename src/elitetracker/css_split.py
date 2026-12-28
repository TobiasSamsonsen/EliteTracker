"""The part of a stylesheet a page can use, told from the words in its HTML and scripts.

`publish.py` puts the rules a page's own HTML needs in the page, and makes each view a sheet with the
rules its scripts can ask for, so the first paint waits for no stylesheet and the first view for a
third of it. A rule is left out only when one of its selectors' classes or ids is written nowhere in
the sources: in doubt it stays. A class put together from parts (`match-exc__tile--${tier}`) counts by
the parts that are written. The rules keep their order, so what is kept cascades as it did.
"""

from __future__ import annotations

import re
from collections.abc import Set
from dataclasses import dataclass
from functools import cache, lru_cache
from html.parser import HTMLParser

_WORD = re.compile(r"[A-Za-z_][\w-]*")
_NAME = re.compile(r"([.#])(-?[A-Za-z_][\w-]*)")
_TAG = re.compile(r"(?:^|[\s>+~])([a-z][a-z0-9]*)(?![\w-]*\()")
_TOKEN = re.compile(r"""/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[{};]""", re.S)
_GROUPS = ("@media", "@supports", "@container", "@layer")


@dataclass
class Words:
    """What the sources write: whole words, the written beginnings of put-together ones, and (for a page's
    HTML alone, where nothing else can appear) its element names."""
    whole: Set[str]
    starts: tuple[str, ...] = ()
    ends: tuple[str, ...] = ()
    tags: Set[str] | None = None

    def has(self, name: str) -> bool:
        return (name in self.whole or (bool(self.starts) and name.startswith(self.starts))
                or any(name.endswith(end) and name.removesuffix(end) in self.whole for end in self.ends))


@lru_cache(maxsize=128)
def _written(source: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """The whole words of one source, and the beginnings and the endings of put-together ones. Every view's
    sheet asks about the same shared scripts, so each is read once."""
    # `name--${...}` and 'name--' + ...: a beginning (`is-` too, not a bare letter).
    starts = re.findall(r"([A-Za-z_][\w-]*[-_]\w*)(?:\$\{|['\"`]\s*\+)", source)
    # `${...}-name`, ... + '-name' and any quoted '--name': an ending, put on some other word.
    ends = re.findall(r"(?:\}|\+\s*['\"`])([-_][\w-]*\w)|['\"`]((?:--|__)[\w-]*\w)", source)
    return (frozenset(_WORD.findall(source)), frozenset(start for start in starts if len(start) > 2),
            frozenset(a or b for a, b in ends))


def script_words(*sources: str) -> Words:
    whole, starts, ends = (frozenset().union(*sets) for sets in zip(*map(_written, sources)))
    return Words(whole, tuple(starts), tuple(ends))


class _Shown(HTMLParser):
    """The classes, ids and element names of a page's HTML outside its hidden parts and closed dialogs."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__()
        self.names: set[str] = set()
        self.tags: set[str] = {"html", "body"}
        self.hidden: list[str] = []      # the open elements from the outermost hidden one in

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        own = dict(attrs)
        if self.hidden or "hidden" in own or (tag == "dialog" and "open" not in own):
            if tag not in self.VOID:
                self.hidden.append(tag)
            return
        self.tags.add(tag)
        self.names.update((own.get("class") or "").split(), [own["id"]] if own.get("id") else [])

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if self.hidden and tag not in self.VOID:
            self.hidden.pop()

    def handle_endtag(self, tag: str) -> None:
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass


def page_words(html: str) -> Words:
    """What a page shows before any script of its own has run."""
    shown = _Shown()
    shown.feed(html)
    return Words(shown.names, tags=shown.tags)


@cache
def _blocks(css: str) -> list[tuple[str, str | None]]:
    """The top level of `css`: (prelude, body) per block, (statement, None) for one without."""
    out, depth, start, prelude, opened = [], 0, 0, "", 0
    for token in _TOKEN.finditer(css):
        text = token[0]
        if text == "{":
            if depth == 0:
                prelude, opened = css[start:token.start()], token.end()
            depth += 1
        elif text == "}":
            depth -= 1
            if depth == 0:
                out.append((_plain(prelude), css[opened:token.start()]))
                start = token.end()
        elif text == ";" and depth == 0:
            out.append((_plain(css[start:token.start()]), None))
            start = token.end()
    return out


def _plain(prelude: str) -> str:
    return re.sub(r"/\*.*?\*/", "", prelude, flags=re.S).strip()


def _split(selectors: str) -> list[str]:
    """A selector list at its own commas, not those inside :is(a, b)."""
    parts, depth, start = [], 0, 0
    for at, char in enumerate(selectors):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(selectors[start:at])
            start = at + 1
    return [*parts, selectors[start:]]


def _possible(selector: str, words: Words) -> bool:
    bare = re.sub(r"\[[^\]]*\]", "", selector)
    while "(" in bare:     # :not(), :is(), :has(): what is inside may or may not be there
        shorter = re.sub(r"\([^()]*\)", "", bare)
        if shorter == bare:
            break
        bare = shorter
    if words.tags is not None and "::view-transition" in bare:
        return False      # nothing moves between views before the scripts are in
    if not all(words.has(name) for _, name in _NAME.findall(bare)):
        return False
    return words.tags is None or all(tag in words.tags for tag in _TAG.findall(re.sub(r"::?[\w-]+", "", bare)))


def _filter(css: str, words: Words) -> list[str]:
    out = []
    for prelude, body in _blocks(css):
        if body is None:
            out.append(f"{prelude};")
        elif prelude.startswith(_GROUPS):
            inner = _filter(body, words)
            if inner:
                out.append(f"{prelude}{{{''.join(inner)}}}")
        elif prelude.startswith("@"):
            out.append(f"{prelude}{{{body}}}")
        else:
            kept = [part.strip() for part in _split(prelude) if _possible(part, words)]
            if kept:
                out.append(f"{','.join(kept)}{{{body}}}")
    return out


def font_faces(css: str) -> tuple[str, str]:
    """The @font-face rules, and `css` without them."""
    faces = [f"{prelude}{{{body}}}" for prelude, body in _blocks(css) if prelude == "@font-face"]
    return "".join(faces), re.sub(r"@font-face\s*\{[^}]*\}", "", css)


@cache
def _names(css: str) -> frozenset[str]:
    return frozenset(name for _, name in _NAME.findall(css))


def usable(css: str, words: Words) -> str:
    """The rules of `css` that `words` can match, with the animations they name."""
    # The names that matter to this sheet: most pages of a kind share them, and so the answer.
    return _usable(css, frozenset(name for name in _names(css) if words.has(name)), words.tags and frozenset(words.tags))


@cache
def _usable(css: str, names: frozenset[str], tags: frozenset[str] | None) -> str:
    kept = _filter(css, Words(names, tags=tags))
    text = "".join(rule for rule in kept if not rule.startswith("@keyframes"))
    return "".join(rule for rule in kept if not rule.startswith("@keyframes")
                   or re.search(rf"(?<![\w-]){re.escape(rule[10:rule.index('{')].strip())}(?![\w-])", text))
