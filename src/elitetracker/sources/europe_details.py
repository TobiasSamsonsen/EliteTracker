"""What the European matches' own pages show beyond the result, and every club's crest, both from PitchAPI. Display only.

``data/europe/<key>.json``, one file per played match (`match_key`): ``{referee, stadium, extras, lineups}``, the last two in
`match_extras.json`'s and `lineups.json`'s formats, so the match page draws them with the same code, and ``ninety``, the score after
90 minutes of one that went to extra time, which the ratings count. A file is written once and
never again, so a round adds eighteen small files to a commit where one long file would be stored anew each time.

``public/logos/europe/<key>.webp`` (`crest_key`): PitchAPI's crest as it is (150 px, 4-9 kB), fetched once per club. The Norwegian
clubs keep the site's own.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from elitetracker.public_ids import match_public_id
from elitetracker.sources import pitchapi
from elitetracker.sources.fotmob import FetchError

DETAILS_DIR = "europe"
CREST_DIR = Path("public/logos/europe")
CREST_HOST = "https://cdn.pitchapi.dev/images/teams/"
NO_DETAILS = {"referee": None, "stadium": None, "extras": None, "lineups": None}
GIVE_UP = timedelta(days=1)        # after this a match is kept with what there is
LET_GO = timedelta(days=7)         # and one whose pages still fail after this is left alone
FAILURES = 3                       # in a row, and the round ends: PitchAPI is down
PER_RUN = 40                       # matches in one refresh: a matchday's eighteen, twice over (nine requests each)


def match_key(pitch_id: str) -> str:
    """The id a match has on the site, in its address and as its file's name."""
    return match_public_id(f"europe/{pitch_id}")


def crest_key(pitch_id: str) -> str:
    return match_public_id(f"europe/club/{pitch_id}")


def load_details(data_dir: Path, pitch_id: str) -> dict[str, Any] | None:
    path = data_dir / DETAILS_DIR / f"{match_key(pitch_id)}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def parse_details(bundle: dict[str, Any], home: str) -> dict[str, Any]:
    match = bundle.get("match") or {}
    return {"referee": match.get("referee"), "stadium": match.get("stadium"),
            "extras": pitchapi.parse_match_extras(home, shots_data=bundle.get("shots"), stats_data=bundle.get("stats"),
                                                  momentum_data=bundle.get("momentum"), advanced_data=bundle.get("advanced")),
            "lineups": pitchapi.parse_lineups(bundle.get("lineups"), bundle.get("players"), bundle.get("advanced_players"),
                                              bundle.get("events")),
            **({"ninety": score} if (score := pitchapi.after_ninety(bundle.get("events"))) else {})}


def update_details(data: dict[str, Any], data_dir: Path, *, key: str | None, now: datetime, limit: int = PER_RUN,
                   fetch: Callable[[str], dict[str, Any]] | None = None, has_shots: Callable[[str], bool] | None = None) -> int:
    """Fetch what is missing for the matches with a result, the newest first. One without its lineups or shots yet is asked for
    again on the next run, until GIVE_UP; the shots come last, so until then they are asked for first and the other eight requests
    are made once they are there. Stops at the first refusal (403, 429); never raises. Returns the files written."""
    if not key and fetch is None:
        return 0
    get = fetch or (lambda pitch_id: pitchapi.fetch_match_bundle(pitch_id, key=key or ""))
    if has_shots is None:
        has_shots = (lambda _: True) if fetch else lambda pitch_id: bool(pitchapi._flatten_shots(pitchapi._get_optional(f"/v1/matches/{pitch_id}/shots", key=key or "")))
    folder = data_dir / DETAILS_DIR
    age = lambda utc: now - datetime.fromisoformat(utc.replace("Z", "+00:00"))
    todo = sorted((m for rows in data.get("all", {}).values() for m in rows
                   if len(m) > 5 and m[3] is not None and age(m[0]) < LET_GO and not (folder / f"{match_key(m[5])}.json").exists()), reverse=True)
    written = failed = 0
    for utc, home, _, _, _, pitch_id in todo[:limit]:
        try:
            if age(utc) < GIVE_UP and not has_shots(pitch_id):
                continue
            found = parse_details(get(pitch_id), home)
            failed = 0
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as exc:
            print(f"Europe: match {pitch_id} skipped: {exc}")
            failed += 1
            if getattr(exc, "status", None) in (401, 403, 429) or failed == FAILURES:
                break
            continue
        ready = found["lineups"] and (found["extras"] or {}).get("shots")
        if not ready and age(utc) < GIVE_UP:
            continue
        folder.mkdir(exist_ok=True)
        (folder / f"{match_key(pitch_id)}.json").write_text(json.dumps(found, ensure_ascii=False, separators=(",", ":")) + "\n",
                                                            encoding="utf-8", newline="\n")
        written += 1
    return written


def _image(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "elitetracker/1.0"}), timeout=20) as response:
        return response.read(200_000)


def update_crests(raw: list[dict[str, Any]], ours: set[str], folder: Path = CREST_DIR,
                  fetch: Callable[[str], bytes] = _image) -> int:
    """The crest of each club in one competition's match list that has none here yet. Only a WebP from PitchAPI's own image
    host is taken; a club without one is shown by its name."""
    seen, written = set(ours), 0
    for match in raw:
        for side in (match["home_team"], match["away_team"]):
            path, url = folder / f"{crest_key(side['id'])}.webp", side.get("image_url") or ""
            if side["id"] in seen or path.exists() or not url.startswith(CREST_HOST):
                continue
            seen.add(side["id"])
            try:
                blob = fetch(url)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                print(f"Europe: no crest for {side['name']}: {exc}")
                continue
            if blob[:4] != b"RIFF" or blob[8:12] != b"WEBP":
                continue
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
            written += 1
            time.sleep(0.05)
    return written
