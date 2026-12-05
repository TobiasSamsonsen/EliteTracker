"""The site publishes ids of its own, never the sources' (public_ids.py)."""

import re
from pathlib import Path

from elitetracker.pipeline import NORMALIZED_DIR
from elitetracker.public_ids import TEAM_SLUGS, id_map, legacy_payload, match_public_id, publish

REPO = Path(__file__).resolve().parents[1]


def test_every_club_and_match_in_the_data_has_a_public_id_and_none_collide():
    mapping = id_map(NORMALIZED_DIR)  # raises on a club with no slug or a collision
    assert mapping
    assert set(TEAM_SLUGS.values()) >= {v for k, v in mapping.items() if k in TEAM_SLUGS}


def test_match_ids_are_short_stable_and_opaque():
    first = match_public_id("4812345")
    assert first == match_public_id("4812345")
    assert re.fullmatch(r"[a-z2-7]{8}", first)
    assert first != match_public_id("4812346")
    assert "4812345" not in first


def test_publish_swaps_values_keys_and_tab_pairs_but_not_numbers():
    root = NORMALIZED_DIR
    mapping = id_map(root)
    match = next(k for k in mapping if k not in TEAM_SLUGS)
    payload = {"8402": {"team_id": "8402", "match_id": match, "pair": "8402\t8478", "rating": 1706, "note": "8402x"}}
    out = publish(payload, root)
    assert out == {"bodo-glimt": {"team_id": "bodo-glimt", "match_id": mapping[match], "pair": "bodo-glimt\tviking",
                                  "rating": 1706, "note": "8402x"}}


def test_legacy_map_points_old_ids_at_new_ones():
    legacy = legacy_payload(NORMALIZED_DIR)
    assert legacy["teams"]["8402"] == "bodo-glimt"
    old, new = next(iter(legacy["matches"].items()))
    assert new == match_public_id(old)


def _digit_strings(node, path=""):
    """Every all-digit string of four or more digits (key or value) that is not a year."""
    found = []
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str) and re.fullmatch(r"\d{4,}", k) and not re.fullmatch(r"20\d\d", k):
                found.append(f"{path}.{k}")
            found += _digit_strings(v, f"{path}.{k}")
    elif isinstance(node, list):
        for v in node:
            found += _digit_strings(v, f"{path}[]")
    elif isinstance(node, str) and re.search(r"(^|\t)\d{4,}($|\t)", node) and not re.fullmatch(r"20\d\d", node):
        found.append(f"{path}={node}")
    return found


def test_published_payloads_carry_no_numeric_source_ids():
    from elitetracker.pipeline import h2h_payload, referees_payload
    for build in (h2h_payload, referees_payload):
        leaks = _digit_strings(publish(build(NORMALIZED_DIR), NORMALIZED_DIR))
        assert not leaks, (build.__name__, leaks[:5])


def test_crests_are_named_by_club_id_not_fotmob_number():
    for folder in (REPO / "public/logos", REPO / "public/logos/share"):
        names = [p.name for p in folder.iterdir() if p.is_file()]
        assert not [n for n in names if re.match(r"\d+\.", n)], folder
    assert all((REPO / f"public/logos/{slug}.webp").exists() for slug in TEAM_SLUGS.values() if
               any((REPO / "public/logos").glob(f"{slug}.*")))


def test_frontend_keys_no_club_by_fotmob_number():
    numbers = "|".join(TEAM_SLUGS)
    for name in ("public/app/helpers.js", "public/app/explore-referees-data.js"):
        text = (REPO / name).read_text(encoding="utf-8")
        assert not re.search(rf"(?<![\w.])({numbers})(?![\w.])", text), name
