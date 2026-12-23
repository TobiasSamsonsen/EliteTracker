"""The picture a chat or a feed shows for a link to one of the route pages (pages.py), 1200 x 630.

Drawn with Pillow in the site's dark colours and its own typeface over `icons/share-base.png`
(backdrop and wordmark, from tools/brand/render.mjs). `SHARE_DARK` in share.js holds the same
colours for the pictures the reader makes. A card is a plain dict, `kind` and its words and
figures; `ShareCards.write` draws it and returns its address with the content's hash on it, so
a chat that keeps a picture by its address fetches a changed one.
"""

from __future__ import annotations

import hashlib
import io
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

SIZE = (1200, 630)
PAD = 72
INK, MUTED, RULE, PANEL = "#e8edf5", "#98a3b7", "#222e43", "#111929"
HOME, DRAW, AWAY, GOLD, BAD = "#1f5eff", "#b5b5ac", "#d92b36", "#facc15", "#d92b36"
TONES = {"accent": HOME, "gold": GOLD, "bad": BAD}


class ShareCards:
    """Draws the cards of one build into `site_dir/og/`."""

    def __init__(self, site_dir: Path):
        self.site = site_dir
        self.base_path = site_dir / "icons" / "share-base.png"
        self.font_path = site_dir / "fonts" / "archivo-latin.woff2"

    @property
    def ready(self) -> bool:
        """False in a site directory without the backdrop or the font (a build into a scratch folder)."""
        return self.base_path.exists() and self.font_path.exists()

    def write(self, name: str, card: dict[str, Any]) -> str:
        """Draw `card` to `og/<name>.jpg`; returns its path on the site, with its version."""
        image = self._base().copy()
        getattr(self, f"_{card['kind']}")(image, ImageDraw.Draw(image), card)
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=80, optimize=True)
        data = buffer.getvalue()
        target = self.site / "og" / f"{name}.jpg"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"/og/{name}.jpg?v={hashlib.sha1(data).hexdigest()[:8]}"

    # Loaded once a build: the backdrop, a font per size and cut, a crest per club and size.

    @lru_cache(maxsize=None)  # noqa: B019 - one instance a build
    def _base(self) -> Image.Image:
        return Image.open(self.base_path).convert("RGB")

    @lru_cache(maxsize=None)  # noqa: B019
    def _font(self, size: int, weight: int = 600, width: int = 100) -> ImageFont.FreeTypeFont:
        font = ImageFont.truetype(io.BytesIO(self.font_path.read_bytes()), size)
        font.set_variation_by_axes([weight, width])
        return font

    @lru_cache(maxsize=None)  # noqa: B019
    def _crest(self, team_id: str, size: int) -> Image.Image | None:
        for path in (self.site / "logos" / "share" / f"{team_id}.png", self.site / "logos" / f"{team_id}.png"):
            if path.exists():
                crest = Image.open(path).convert("RGBA")
                scale = size / max(crest.size)
                return crest.resize((max(1, round(crest.width * scale)), max(1, round(crest.height * scale))), Image.LANCZOS)
        return None

    # Pieces.

    def _fit(self, text: str, size: int, room: float, weight: int = 800, width: int = 118) -> ImageFont.FreeTypeFont:
        """The largest cut of `size` or under in which `text` fits `room`."""
        while size > 22 and self._font(size, weight, width).getlength(text) > room:
            size -= 2
        return self._font(size, weight, width)

    def _paste_crest(self, image: Image.Image, team_id: str, centre: tuple[int, int], size: int) -> None:
        crest = self._crest(str(team_id), size)
        if crest:
            image.paste(crest, (centre[0] - crest.width // 2, centre[1] - crest.height // 2), crest)

    def _lines(self, draw: ImageDraw.ImageDraw, text: str, xy: tuple[int, int], font: ImageFont.FreeTypeFont,
               fill: str, room: float, leading: float, most: int = 3) -> None:
        lines = [""]
        for word in text.split():
            longer = f"{lines[-1]} {word}".strip()
            if font.getlength(longer) <= room or not lines[-1]:
                lines[-1] = longer
            else:
                lines.append(word)
        if len(lines) > most:
            lines = lines[:most]
            lines[-1] = lines[-1].rstrip(",.;:") + " …"
        for i, line in enumerate(lines):
            draw.text((xy[0], xy[1] + round(i * leading)), line, font=font, fill=fill, anchor="ls")

    def _tiles(self, draw: ImageDraw.ImageDraw, tiles: list[tuple[str, str]], top: int) -> None:
        gap = 20
        width = (SIZE[0] - 2 * PAD - gap * (len(tiles) - 1)) / len(tiles)
        for i, (value, label) in enumerate(tiles):
            left = PAD + i * (width + gap)
            draw.rounded_rectangle((left, top, left + width, top + 150), 16, fill=PANEL, outline=RULE, width=2)
            draw.text((left + 28, top + 84), value, font=self._fit(value, 60, width - 56), fill=INK, anchor="ls")
            draw.text((left + 28, top + 122), label, font=self._fit(label, 25, width - 56, 500, 100), fill=MUTED, anchor="ls")

    # The kinds.

    def _match(self, image: Image.Image, draw: ImageDraw.ImageDraw, card: dict[str, Any]) -> None:
        """`home`/`away` (id, name), `middle` (score or kick-off), `line` above, `under` it, `odds` (three shares) or None."""
        middle = SIZE[0] // 2
        down = 0 if card.get("odds") else 48   # without the bar under it, nearer the middle
        draw.text((middle, 172 + down), card["line"], font=self._font(28, 500), fill=MUTED, anchor="ms")
        for (team_id, name), x in ((card["home"], 260), (card["away"], SIZE[0] - 260)):
            self._paste_crest(image, team_id, (x, 290 + down), 170)
            draw.text((x, 430 + down), name, font=self._fit(name, 42, 360), fill=INK, anchor="ms")
        draw.text((middle, 320 + down), card["middle"], font=self._fit(card["middle"], 96, 330), fill=INK, anchor="ms")
        if card.get("under"):
            draw.text((middle, 366 + down), card["under"], font=self._font(26, 500), fill=MUTED, anchor="ms")
        if not card.get("odds"):
            return
        left, room, gap = PAD, SIZE[0] - 2 * PAD, 6
        shares = card["odds"]
        total = sum(shares)
        for share, colour, ink in zip(shares, (HOME, DRAW, AWAY), ("#ffffff", "#0f1828", "#ffffff"), strict=True):
            width = (room - 2 * gap) * share / total
            draw.rounded_rectangle((left, 478, left + width, 554), 12, fill=colour)
            text = f"{100 * share:.0f} %"
            font = self._font(36, 700)
            if width > font.getlength(text) + 12:
                draw.text((left + width / 2, 516), text, font=font, fill=ink, anchor="mm")
            left += width + gap

    def _club(self, image: Image.Image, draw: ImageDraw.ImageDraw, card: dict[str, Any]) -> None:
        """`team` (id, name), `line` under the name, up to three `tiles` (value, label)."""
        team_id, name = card["team"]
        self._paste_crest(image, team_id, (PAD + 90, 268), 180)
        draw.text((PAD + 220, 276), name, font=self._fit(name, 84, SIZE[0] - 2 * PAD - 220), fill=INK, anchor="ls")
        draw.text((PAD + 222, 328), card["line"], font=self._fit(card["line"], 32, SIZE[0] - 2 * PAD - 222, 500, 100), fill=MUTED, anchor="ls")
        self._tiles(draw, card["tiles"], 410)

    def _table(self, image: Image.Image, draw: ImageDraw.ImageDraw, card: dict[str, Any]) -> None:
        """`title`, `line`, and up to five `rows` (team id, name, figure, share of the bar, tone)."""
        draw.text((PAD, 200), card["title"], font=self._fit(card["title"], 56, SIZE[0] - 2 * PAD), fill=INK, anchor="ls")
        draw.text((PAD, 240), card["line"], font=self._font(27, 500), fill=MUTED, anchor="ls")
        for i, (team_id, name, figure, share, tone) in enumerate(card["rows"][:5]):
            y = 298 + i * 62
            self._paste_crest(image, team_id, (PAD + 22, y), 44)
            draw.text((PAD + 62, y), name, font=self._fit(name, 32, 270, 700, 105), fill=INK, anchor="lm")
            left, right = 420, SIZE[0] - PAD - 150
            draw.rounded_rectangle((left, y - 8, right, y + 8), 8, fill=RULE)
            if share > 0.01:
                draw.rounded_rectangle((left, y - 8, left + max(16, (right - left) * min(1, share)), y + 8), 8, fill=TONES[tone])
            draw.text((SIZE[0] - PAD, y), figure, font=self._font(34, 800, 112), fill=INK, anchor="rm")

    def _page(self, image: Image.Image, draw: ImageDraw.ImageDraw, card: dict[str, Any]) -> None:
        """`title` and `line`, and up to three `tiles`: a tool, a referee, a view."""
        tiles = card.get("tiles")
        top = 268 if tiles else 320
        draw.text((PAD, top), card["title"], font=self._fit(card["title"], 84, SIZE[0] - 2 * PAD), fill=INK, anchor="ls")
        self._lines(draw, card["line"], (PAD, top + 64), self._font(34, 500), MUTED, SIZE[0] - 2 * PAD - 60, 46, 1 if tiles else 3)
        if tiles:
            self._tiles(draw, tiles, 410)
