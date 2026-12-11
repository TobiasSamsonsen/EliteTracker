"""The ids the site publishes in place of the sources' own.

Inside the code a club and a match keep the id fotmob gives them: the model is keyed
by it and the scrapers fetch by it. What leaves for the browser (the JSON payloads,
the crest files, the addresses) carries ids of our own instead, so the site does not
publish fotmob's numbering:

    club   a readable slug from `TEAM_SLUGS` ("8402" -> "bodo-glimt"), the club's
           own page address too; a checked-in table, not derived from the name, so a
           renamed club keeps its id
    match  eight base32 characters of a SHA-256 over the fotmob id ("4812345" ->
           "k3f9q2xa"): short, stable through a rescheduled date, needing no table

`publish` swaps them in a payload at the point it is written (build_site, the local
server). Only strings are swapped, and only one that is a known club or match id
whole, or a tab-joined pair of them (the h2h keys), so a goal count or a rating
never is. A club with no slug fails the build rather than leaking its number.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
from pathlib import Path
from typing import Any

# fotmob team id -> public club id. A club new to either division needs a line here
# (tests/test_public_ids.py names the missing ones). Never change a published slug.
TEAM_SLUGS: dict[str, str] = {
    "1706": "oygarden",
    "2292": "elverum",
    "2303": "jerv",
    "2305": "kfum",
    "4201": "grorud",
    "4249": "strommen",
    "4319": "floro",
    "4393": "blink",
    "4722": "egersund",
    "6541": "mjondalen",
    "6561": "levanger",
    "6563": "ranheim",
    "7937": "hodd",
    "7963": "follo",
    "7988": "odd",
    "8007": "valerenga",
    "8067": "honefoss",
    "8133": "sandnes-ulf",
    "8137": "baerum",
    "8179": "kongsvinger",
    "8180": "stromsgodset",
    "8402": "bodo-glimt",
    "8404": "aalesund",
    "8405": "moss",
    "8417": "fredrikstad",
    "8421": "skeid",
    "8422": "rosenborg",
    "8448": "hamkam",
    "8468": "brann",
    "8476": "lillestrom",
    "8478": "viking",
    "8509": "sarpsborg-08",
    "8512": "haugesund",
    "8531": "bryne",
    "8605": "kristiansund",
    "8608": "tromso",
    "8609": "sandefjord",
    "8616": "sogndal",
    "8617": "tromsdalen",
    "9812": "raufoss",
    "9917": "molde",
    "9918": "stabaek",
    "9919": "start",
    "9929": "notodden",
    "10021": "asane",
    "10224": "lyn",
    "10232": "ull-kisa",
    "257932": "arendal",
}

# Not a secret: the repository is the key's home. It only keeps the match ids from
# being a bare hash of fotmob's that anyone could recompute without reading this.
_MATCH_SALT = b"elitetracker/match/"

# Old (fotmob) ids keep resolving through /data/legacy-ids.json: links shared before
# the switch, and the Predict rounds Firestore still holds with them. Planned end:
# this date (two weeks after the 2026 season's last match), but by hand, and only
# once Predict writes and holds the new ids -- the file is what its crests and the
# match view's crowd line read until then. Removing it: build_site's LEGACY_IDS_NAME
# block, the server's route, app.js migrateLegacyParams and teamLogo's branch,
# share.js legacyIds/publicTeamId, match.js, predict.js.
LEGACY_IDS_UNTIL = "2026-12-27"


def team_public_id(team_id: str) -> str:
    try:
        return TEAM_SLUGS[str(team_id)]
    except KeyError:
        raise KeyError(f"club {team_id} has no public id: add it to public_ids.TEAM_SLUGS") from None


def match_public_id(match_id: str) -> str:
    digest = hashlib.sha256(_MATCH_SALT + str(match_id).encode("utf-8")).digest()
    return base64.b32encode(digest[:5]).decode("ascii").lower()


@functools.lru_cache(maxsize=4)
def id_map(root: Path) -> dict[str, str]:
    """Every source id in the normalized data under `root` -> its public id."""
    mapping: dict[str, str] = {}
    for path in sorted(Path(root).glob("*_matches.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for match in data.get("matches", data) if isinstance(data, dict) else data:
            mapping[str(match["match_id"])] = match_public_id(match["match_id"])
            for key in ("home_id", "away_id"):
                if match.get(key):
                    mapping[str(match[key])] = team_public_id(match[key])
    public = list(mapping.values())
    if len(set(public)) != len(public):
        seen: set[str] = set()
        clash = sorted({p for p in public if p in seen or seen.add(p)})
        raise ValueError(f"public ids collide: {clash}")
    return mapping


def _swap(text: str, mapping: dict[str, str]) -> str:
    found = mapping.get(text)
    if found is not None:
        return found
    if "\t" in text:
        parts = text.split("\t")
        if all(part in mapping for part in parts):
            return "\t".join(sorted(mapping[part] for part in parts))
    return text


def publish(payload: Any, root: Path) -> Any:
    """`payload` with every source id (value or key) swapped for its public id."""
    mapping = id_map(Path(root))

    def walk(node: Any) -> Any:
        if isinstance(node, str):
            return _swap(node, mapping)
        if isinstance(node, dict):
            return {(_swap(k, mapping) if isinstance(k, str) else k): walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(payload)


def legacy_payload(root: Path) -> dict[str, dict[str, str]]:
    """Old id -> new id, for the links and the game's records written before the switch."""
    mapping = id_map(Path(root))
    return {
        "matches": {old: new for old, new in mapping.items() if old not in TEAM_SLUGS},
        "teams": {old: new for old, new in mapping.items() if old in TEAM_SLUGS},
    }
