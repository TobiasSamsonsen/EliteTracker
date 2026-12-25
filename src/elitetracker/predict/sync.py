"""The hourly Predict job (docs/predict-plan.md, section 4), as one function.

``run`` reads the normalized fixtures and the published report, talks to
Firestore through a store (sources.firestore.Firestore, or a fake in the
tests), and writes:

  Firestore  fixtures/*, tablegames/*   what the browser may pick and when it locks
             stats/{uid}, boards/*      scores and leaderboards
             meta/sync                  what has been done, so a run is idempotent
  git        data/predict/locked_odds.json   the model's odds as published at kick-off
             data/predict/crowd.json         anonymous per-match aggregates, n >= 5
             data/predict/engagement.json    players per round, new and returning (counts only)

The job keys everything by fotmob's ids, like the rest of the code; what it writes for the
browser (fixtures, reveal, tablegames, meta/standings, in Firestore and as static files) carries
the site's own (public_ids.py), and a table pick read back is turned into fotmob's again.

Reads are the scarce resource on the free plan (50,000 a day), so a round's
entries are fetched only when something new needs them: a match has kicked off
(crowd aggregate) or another has settled (scores). Scores are recomputed for a
whole round and *set*, never incremented, so a run that dies half way is simply
repeated.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from elitetracker.model import crowd as crowd_model
from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match
from elitetracker.predict import boards as boards_mod
from elitetracker.predict import nicknames, tables
from elitetracker.predict.curve import CURVE_VERSION
from elitetracker.predict.scoring import MIN_CROWD, outcome, score_round
from elitetracker.public_ids import TEAM_SLUGS, match_public_id, team_public_id
from elitetracker.sources.firestore import FirestoreError, Write, decode_document

LEAGUES = ("eliteserien", "obosligaen")
MAX_SLOTS = 8                       # the rules know slots s1..s8
OPENS_BEFORE = timedelta(days=7)    # a round opens a week before its first kick-off
SNAPSHOT_AHEAD = timedelta(hours=96)  # (scheduled runs are hours apart, and an outage can make it a day or two) keep the model's odds fresh until kick-off: the last run before it is the one kept
SHADOW_AHEAD = timedelta(hours=1)    # the crowd as it stood in the last run before kick-off (the shadow test's input)
LEAGUE_CODE = re.compile(r"^[A-Z2-9]{8}$")
INACTIVE_AFTER = timedelta(days=730)  # 24 months
FEEDBACK_AFTER = timedelta(days=365)  # the contact form's messages (personvern.html says 12 months)
SWEEP_EVERY_DAYS = 7                  # how often the sweep for them runs
HOUR = 3600.0
INDEX_VERSION = 2                   # 2: the index carries each round's kick-offs and scored count


def round_key(season: int, slug: str, rnd: int) -> str:
    return f"{season}_{slug}_{rnd}"


def kickoff_of(match: Match) -> datetime | None:
    if not match.kickoff_utc:
        return None
    return datetime.fromisoformat(match.kickoff_utc.replace("Z", "+00:00"))


def _digest(doc: Mapping) -> str:
    return hashlib.sha1(json.dumps(doc, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def public_team(team_id: str) -> str:
    """A club's id as the site publishes it. A fotmob number with no slug fails, as in build_site;
    an id that is not a number (the tests' made-up ones) passes through."""
    team_id = str(team_id)
    return team_public_id(team_id) if team_id.isdigit() else team_id


def published_fixture(doc: Mapping) -> dict:
    """fixtures/{key} as written: the slots' match and club ids swapped for the site's own."""
    return {**doc, "slots": {slot: {**info, "id": match_public_id(info["id"]), "home_id": public_team(info["home_id"]),
                                    "away_id": public_team(info["away_id"])}
                             for slot, info in doc["slots"].items()}}


def _match_order(match: Match) -> tuple:
    return (0, int(match.match_id)) if match.match_id.isdigit() else (1, match.match_id)


# ---- fixtures and the table game -------------------------------------------

def build_fixtures(matches_by_slug: Mapping[str, Sequence[Match]], season: int) -> dict[str, dict]:
    """fixtures/{season}_{league}_{round}: the round's matches in stable slots.

    Slot s1..s8 follow the match id, not the kick-off, so a postponed match
    keeps its slot and a pick made for it still points at the same game."""
    docs: dict[str, dict] = {}
    for slug, matches in matches_by_slug.items():
        by_round: dict[int, list[Match]] = {}
        for match in matches:
            if match.round is not None and kickoff_of(match) is not None:
                by_round.setdefault(match.round, []).append(match)
        for rnd, group in by_round.items():
            group = sorted(group, key=_match_order)[:MAX_SLOTS]
            first = min(kickoff_of(m) for m in group)
            docs[round_key(season, slug, rnd)] = {
                "season": season, "league": slug, "round": rnd,
                "opens": first - OPENS_BEFORE, "closes": first,
                "slots": {f"s{i + 1}": {"id": m.match_id, "home": m.home, "away": m.away, "home_id": m.home_id,
                                         "away_id": m.away_id, "kickoff": kickoff_of(m)}
                          for i, m in enumerate(group)}}
    return docs


def build_tablegames(matches_by_slug: Mapping[str, Sequence[Match]], season: int, now: datetime,
                     opened: Mapping[str, Any]) -> dict[str, dict]:
    """tablegames/{season}_{league}: open from the day the season's fixtures
    exist until its first kick-off, while nothing has been played."""
    docs: dict[str, dict] = {}
    for slug, matches in matches_by_slug.items():
        kicks = [kickoff_of(m) for m in matches if kickoff_of(m)]
        if not kicks or any(m.played for m in matches) or min(kicks) <= now:
            continue
        key = f"{season}_{slug}"
        names: dict[str, str] = {}
        for m in matches:
            names[public_team(m.home_id)], names[public_team(m.away_id)] = m.home, m.away
        started = opened.get(key)
        docs[key] = {"season": season, "league": slug, "opens": started if isinstance(started, datetime) else now,
                     "closes": min(kicks), "clubs": sorted(names), "names": dict(sorted(names.items()))}
    return docs


def rounds_index(docs: Mapping[str, dict], season: int, settled: Mapping[str, int] | None = None) -> dict:
    """meta/rounds: one small public document that lists the season's rounds, so a
    page load needs one read instead of the whole fixtures collection.

    ``ks`` is every distinct kick-off of the round (a match played early or put off shows as a
    gap, so the page can tell a round in progress from one being played now); ``settled`` is how
    many of its matches the job has scored."""
    rounds = []
    for key, d in sorted(docs.items(), key=lambda kv: (kv[1]["round"], kv[1]["league"])):
        kicks = sorted({v["kickoff"] for v in d["slots"].values()})
        row = {"key": key, "league": d["league"], "round": d["round"], "opens": d["opens"], "closes": d["closes"],
               "last": kicks[-1], "n": len(d["slots"]), "ks": kicks}
        if settled is not None:
            row["settled"] = int(settled.get(key, 0))
        rounds.append(row)
    return {"season": season, "rounds": rounds}


def standings_doc(matches_by_slug: Mapping[str, Sequence[Match]], season: int) -> dict:
    """meta/standings: the current table of each division as club ids, best first, so the table game can
    show "your table against the table now" from one small read (no report, no odds), and, while the
    next season's table game is not open yet, the table as it stands with the clubs' names."""
    leagues = {}
    for slug, matches in matches_by_slug.items():
        if matches:
            rows = table_from_matches(list(matches))
            leagues[slug] = {"order": [public_team(row.team_id) for row in rows],
                             "names": {public_team(row.team_id): row.team for row in rows},
                             "played": sum(1 for m in matches if m.played)}
    return {"season": season, "leagues": leagues}


def reveal_doc(doc: Mapping, by_id: Mapping[str, Match], snaps: Mapping, crowd_file: Mapping, now: datetime) -> dict:
    """reveal/{key}: what a player may see once a match has kicked off: the model's
    odds as published at kick-off, the crowd's aggregate (n >= 5) and the result."""
    matches = {}
    for slot, info in doc["slots"].items():
        if info["kickoff"] > now:
            continue
        match = by_id[info["id"]]
        entry: dict[str, Any] = {"id": match_public_id(info["id"])}
        if info["id"] in snaps:
            entry["model"] = {k: snaps[info["id"]][k] for k in ("h", "d", "a", "v")}
        published = crowd_file.get(info["id"], {})
        if published.get("n"):
            entry["crowd"] = {k: published[k] for k in ("n", "h", "d", "a", "med") if k in published}
        if match.played and match.home_goals is not None:
            entry["result"] = {"hg": match.home_goals, "ag": match.away_goals}
        matches[slot] = entry
    return {"season": doc["season"], "league": doc["league"], "round": doc["round"], "matches": matches}


# ---- files in git ------------------------------------------------------------

def engagement_summary(engaged: Mapping[str, Sequence[str]]) -> dict[str, dict]:
    """Players per round from the tippers' hashed ids (meta/sync, which nobody reads): how many tipped
    the round, how many tipped for the first time, and how many had tipped the division's previous
    round. Counts only, so the file in git names no one; it is the game's retention measure."""
    def order(key: str) -> tuple:
        season, league, rnd = key.rsplit("_", 2)[0], key.split("_")[1], key.rsplit("_", 1)[1]
        return (league, int(season), int(rnd))
    out: dict[str, dict] = {}
    seen: dict[str, set] = {}
    previous: dict[str, set] = {}
    for key in sorted(engaged, key=order):
        league = order(key)[0]
        players = set(engaged[key])
        before = seen.setdefault(league, set())
        out[key] = {"players": len(players), "new": len(players - before),
                    "returning": len(players & previous.get(league, set()))}
        before |= players
        previous[league] = players
    return out


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(path: Path, data: Mapping) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _is_static_path(path: str) -> bool:
    if path in ("meta/rounds", "meta/standings"):
        return True
    if path.startswith(("fixtures/", "reveal/", "tablegames/")):
        return True
    return path.startswith("boards/") and not path.startswith("boards/league_")


def _static_json(value: Any) -> Any:
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, Mapping):
        return {str(k): _static_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_static_json(v) for v in value]
    return value


def _write_static(static_dir: Path, doc_path: str, data: Mapping) -> bool:
    target = static_dir / f"{doc_path}.json"
    text = json.dumps(_static_json(data), separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n"
    if target.exists() and target.read_text(encoding="utf-8") == text:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return True


def _merge_stats_update(stats_updates: dict[str, dict[str, Any]], uid: str, patch: Mapping[str, Any]) -> None:
    dest = stats_updates.setdefault(uid, {})
    for key, value in patch.items():
        if isinstance(value, Mapping):
            existing = dest.get(key)
            if isinstance(existing, dict):
                existing.update(value)
            else:
                dest[key] = dict(value)
        elif key == "last" and key in dest and isinstance(dest[key], datetime) and isinstance(value, datetime):
            if value > dest[key]:
                dest[key] = value
        else:
            dest[key] = value


def source_ids(matches: Iterable[Match]) -> dict[str, str]:
    """Public id -> source id, for reading the published report and the players' table picks: both
    carry the site's ids (public_ids.py), while the job keys by fotmob's."""
    back = {slug: team_id for team_id, slug in TEAM_SLUGS.items()}
    back.update({match_public_id(m.match_id): m.match_id for m in matches})
    return back


def report_odds(report: Mapping, back: Mapping[str, str] | None = None) -> dict[str, dict]:
    """match id -> the model's published odds for every fixture in the report (public ids
    read back to source ids through `back`, from `source_ids`)."""
    back = back or {}
    found: dict[str, dict] = {}
    for slug in LEAGUES:
        block = report.get(slug) or {}
        version = (block.get("model") or {}).get("version")
        for fixture in block.get("fixtures", []):
            found[back.get(str(fixture["match_id"]), str(fixture["match_id"]))] = {"h": fixture["home_win"], "d": fixture["draw"], "a": fixture["away_win"],
                                               "v": version}
    return found


# ---- the run ------------------------------------------------------------------

def tenths(h: float, d: float, a: float) -> tuple[float, float, float]:
    """Three means of whole-percent picks (so they add to 100) rounded to a tenth by the
    largest-remainder rule, so the rounded three still add to exactly 100.0."""
    scaled = [h * 10, d * 10, a * 10]
    floors = [int(x) for x in scaled]
    order = sorted(range(3), key=lambda i: (-(scaled[i] - floors[i]), i))
    for i in order[: max(0, 1000 - sum(floors))]:
        floors[i] += 1
    return floors[0] / 10, floors[1] / 10, floors[2] / 10


def crowd_entry(picks: Sequence[Mapping], model: Mapping | None, kick: datetime) -> dict:
    """The anonymous aggregate of a match's picks, with the shadow signal against the model's odds."""
    n = len(picks)
    h, d, a = tenths(sum(p["h"] for p in picks) / n, sum(p["d"] for p in picks) / n, sum(p["a"] for p in picks) / n)
    entry = {"n": n, "v": CURVE_VERSION, "h": h, "d": d, "a": a}
    if model:
        rows = [(p["g"], max(0.0, (kick - (_utc(p["t"]) or kick)).total_seconds() / 86400.0)) for p in picks]
        entry["delta"] = round(crowd_model.signal(model["h"], model["d"], rows), 2)
        entry["model"] = model.get("v")
    return entry


def _entries(store: Any, key: str) -> dict[str, dict]:
    """uid -> the entry's slot map, for one round."""
    found = {}
    for path, data in store.query_group("rounds", "r", key):
        found[path.split("/")[1]] = data.get("p", {})
    return found


def _utc(value: Any) -> datetime | None:
    return value.astimezone(timezone.utc) if isinstance(value, datetime) else None


def run(store: Any, *, now: datetime, matches_by_slug: Mapping[str, Sequence[Match]], season: int,
        report: Mapping, data_dir: Path, purge: bool = True,
        dry_run: bool = False, publish: bool = True, open_tables: bool | None = None,
        meta: Mapping[str, Any] | None = None, static_dir: Path | None = None) -> dict:
    """One pass. ``publish`` False is for a season that has just ended while the next one's fixtures are
    already in: it finishes scoring that season (rounds, boards, the table game) and leaves what belongs
    to the current one (the round index, the table game's opening, the calendar, deletions) alone."""
    reads_before = getattr(store, "reads", 0)
    summary: dict[str, Any] = {"fixtures": 0, "snapshots": 0, "shadow": 0, "rounds": [], "scored_players": 0,
                               "boards": [], "purged": [], "unscorable": [], "warnings": [], "static": 0, "reads": 0}
    writes: list[Write] = []
    meta = dict(meta) if meta is not None else (store.get("meta/sync") or {})
    known = dict(meta.get("fixtures", {}))
    scored = dict(meta.get("scored", {}))
    engaged = {k: list(v) for k, v in (meta.get("engaged") or {}).items()}
    revealed = dict(meta.get("revealed", {}))
    # Everything this run records in meta/sync goes into this one dict and one write at the end: a commit
    # that names the same document twice is the kind of thing only the real service is strict about.
    meta_updates: dict[str, Any] = {}
    stats_updates: dict[str, dict[str, Any]] = {}

    # 1. what the browser may pick: fixtures and the table game
    docs = build_fixtures(matches_by_slug, season)
    for key, doc in docs.items():
        shown = published_fixture(doc)
        digest = _digest(shown)
        if known.get(key) != digest:
            writes.append(Write.set(f"fixtures/{key}", shown))
            meta_updates.setdefault("fixtures", {})[key] = digest
            summary["fixtures"] += 1
    allow_tables = publish if open_tables is None else open_tables
    tablegames = build_tablegames(matches_by_slug, season, now, meta.get("tablegames", {})) if allow_tables else {}
    for key, doc in tablegames.items():
        digest = _digest(doc)
        if known.get(f"table_{key}") != digest:
            writes.append(Write.set(f"tablegames/{key}", doc))
            meta_updates.setdefault("fixtures", {})[f"table_{key}"] = digest
            meta_updates.setdefault("tablegames", {})[key] = doc["opens"]

    # 2. the model's odds as published, kept until each match kicks off
    snaps = _load(data_dir / "locked_odds.json")
    back = source_ids(m for ms in matches_by_slug.values() for m in ms)
    published = report_odds(report, back)
    for doc in docs.values():
        for slot in doc["slots"].values():
            # Until kick-off the latest published odds are kept, so the last run before it holds the final
            # ones. A run that finds them unchanged leaves the file alone (one commit an hour is noise).
            if now < slot["kickoff"] <= now + SNAPSHOT_AHEAD and slot["id"] in published:
                kept = snaps.get(slot["id"], {})
                if any(kept.get(k) != published[slot["id"]][k] for k in ("h", "d", "a", "v")):
                    snaps[slot["id"]] = {**published[slot["id"]], "at": now.isoformat(timespec="seconds")}
                    summary["snapshots"] += 1
    crowd_file = _load(data_dir / "crowd.json")
    locked_tables = _load(data_dir / "locked_tables.json")
    for key in tablegames:                      # the model's expected table, kept fresh until the game closes
        order = report_table_order(report, key.split("_", 1)[1], back)
        if order:
            locked_tables[key] = order

    entries_read: dict[str, dict[str, dict]] = {}     # a round's entries are read once a run, not once per step

    def read_entries(key: str) -> dict[str, dict]:
        if key not in entries_read:
            entries_read[key] = _read_entries(key)
        return entries_read[key]

    def _read_entries(key: str) -> dict[str, dict]:
        try:
            return _entries(store, key)
        except FirestoreError as error:
            # The collection-group index (firestore.indexes.json) is not deployed yet. A dry run
            # carries on with no entries; a live run must not mistake "no players" for "none picked".
            if not (dry_run and error.status == 400 and "index" in str(error).lower()):
                raise
            warning = "the collection-group index on rounds.r is not deployed (firestore.indexes.json)"
            if warning not in summary["warnings"]:
                summary["warnings"].append(warning)
            return {}

    # 2b. the crowd as it stood in the last run before each kick-off, kept apart from the final aggregate
    # (which counts every pick up to kick-off, including ones made after this run): the shadow test of
    # a crowd term has to use what could have been published in time (docs/predict-plan.md).
    shadow_file = _load(data_dir / "shadow.json")
    for key, doc in sorted(docs.items(), key=lambda kv: (kv[1]["league"], kv[1]["round"])):
        due = [(s, v) for s, v in doc["slots"].items()
               if now < v["kickoff"] <= now + SHADOW_AHEAD and v["id"] not in shadow_file and v["id"] in snaps]
        if not due:
            continue
        entries = read_entries(key)
        for slot, info in due:
            picks = [p[slot] for p in entries.values() if slot in p]
            shadow_file[info["id"]] = ({"hidden": True} if len(picks) < MIN_CROWD
                                       else {**crowd_entry(picks, snaps[info["id"]], info["kickoff"]),
                                             "at": now.isoformat(timespec="seconds")})
            summary["shadow"] += 1

    # 3. deletion requests first: a request removes the account before anything is scored
    stripped: set[str] = set()
    if purge and publish:
        for uid, _ in store.list("deleteRequests"):
            writes += purge_user(store, uid)
            stripped.add(boards_mod.uid_hash(uid))
            summary["purged"].append(uid)

    # 4. rounds with something new: crowd aggregates for matches that kicked off, scores for those settled
    by_id = {m.match_id: m for ms in matches_by_slug.values() for m in ms}
    rounds_info: dict[str, list[dict]] = {slug: [] for slug in matches_by_slug}
    model_rounds = dict(meta.get("model_rounds", {}))
    crowd_rounds = dict(meta.get("crowd_rounds", {}))
    changed_scores = bool(stripped)
    fresh: dict[str, dict] = {}     # uid -> {round key: totals} written in this run, not yet in the store
    fresh_tipped: dict[str, dict] = {}     # uid -> {round key: True}: tipped a round that has kicked off, in this run
    for key, doc in sorted(docs.items(), key=lambda kv: (kv[1]["league"], kv[1]["round"])):
        slots = doc["slots"]
        kicked = {s: v for s, v in slots.items() if v["kickoff"] <= now}
        settled = {s: v for s, v in kicked.items() if by_id[v["id"]].played and v["id"] in snaps
                   and by_id[v["id"]].home_goals is not None}
        summary["unscorable"] += [v["id"] for s, v in kicked.items() if by_id[v["id"]].played and v["id"] not in snaps]
        if settled or scored.get(key):
            rounds_info[doc["league"]].append({"key": key, "round": doc["round"], "matches": len(slots),
                                               "settled": max(len(settled), scored.get(key, 0))})
        new_crowd = [s for s, v in kicked.items() if v["id"] not in crowd_file]
        played = [s for s, v in kicked.items() if by_id[v["id"]].played]
        if not new_crowd and len(settled) <= scored.get(key, 0) and len(played) <= revealed.get(key, 0):
            continue
        entries = read_entries(key)
        summary["rounds"].append(key)

        # The round's first kick-off locks the picks, and the entries are in hand: a player who tipped it
        # stands on the boards (0 matches) until a match of theirs settles. No extra reads, one write each.
        if new_crowd and len(new_crowd) == len(kicked) and not settled and not scored.get(key):
            for uid, picks in entries.items():
                if any(s in kicked for s in picks):
                    _merge_stats_update(stats_updates, uid, {"tipped": {key: True}})
                    fresh_tipped.setdefault(uid, {})[key] = True
            # Who tipped the round, as short hashes kept in meta/sync, for the retention counts.
            hashes = sorted(boards_mod.uid_hash(uid) for uid, picks in entries.items() if any(s in kicked for s in picks))
            if hashes and engaged.get(key) != hashes:
                engaged[key] = hashes
                meta_updates["engaged"] = engaged
            changed_scores = changed_scores or bool(fresh_tipped)

        for slot in new_crowd:
            match_id = slots[slot]["id"]
            picks = [p[slot] for p in entries.values() if slot in p]
            if len(picks) < MIN_CROWD:
                crowd_file[match_id] = {"hidden": True}
                continue
            crowd_file[match_id] = crowd_entry(picks, snaps.get(match_id), slots[slot]["kickoff"])

        if len(settled) > scored.get(key, 0):
            matches = [{"slot": s, "result": outcome(by_id[v["id"]].home_goals, by_id[v["id"]].away_goals),
                        "model": (snaps[v["id"]]["h"], snaps[v["id"]]["d"], snaps[v["id"]]["a"])}
                       for s, v in sorted(settled.items())]
            picks = {uid: {s: (p[s]["h"], p[s]["d"], p[s]["a"]) for s in p if s in slots} for uid, p in entries.items()}
            result = score_round(picks, matches)
            for slot, detail in result["per_match"].items():        # the field's median, published once n >= 5
                entry = crowd_file.get(slots[slot]["id"])
                if entry and entry.get("n", 0) >= MIN_CROWD:
                    entry["med"] = {"b": round(detail["median_brier"], 5), "r": round(detail["median_rps"], 5)}
            for uid, totals in result["players"].items():
                latest = max((_utc(p[s]["t"]) for p in [entries[uid]] for s in p if _utc(p[s].get("t"))), default=None)
                data = {"rounds": {key: {**{k: (round(v, 5) if isinstance(v, float) else v) for k, v in totals.items()},
                                         "m": len(slots)}}}
                if latest:
                    data["last"] = latest
                _merge_stats_update(stats_updates, uid, data)
                fresh.setdefault(uid, {})[key] = data["rounds"][key]
            summary["scored_players"] += len(result["players"])
            meta_updates.setdefault("scored", {})[key] = len(settled)
            meta_updates.setdefault("model_rounds", {})[key] = _rounded(result["model"])
            meta_updates.setdefault("crowd_rounds", {})[key] = _rounded(result["crowd"])
            model_rounds[key], crowd_rounds[key] = _rounded(result["model"]), _rounded(result["crowd"])
            scored[key] = len(settled)
            changed_scores = True
        writes.append(Write.set(f"reveal/{key}", reveal_doc(doc, by_id, snaps, crowd_file, now)))
        meta_updates.setdefault("revealed", {})[key] = len(played)
    for info_list in rounds_info.values():
        info_list.sort(key=lambda r: r["round"])

    # 4.1 once per season: the reveal documents written before the site's own ids, rewritten with them
    # (fixtures, tablegames and meta/standings follow by themselves: their digests changed with the ids).
    if not (meta.get("public_ids") or {}).get(str(season)):
        done = {w.path for w in writes}
        for key, doc in docs.items():
            if f"reveal/{key}" not in done and any(v["kickoff"] <= now for v in doc["slots"].values()):
                writes.append(Write.set(f"reveal/{key}", reveal_doc(doc, by_id, snaps, crowd_file, now)))
        meta_updates["public_ids"] = {str(season): True}

    # 4a. the round index: kick-offs, and how much of each round is scored.
    # Rewritten when a fixture changes or another match settles.
    if publish:
        settled_now = {k: scored[k] for k in docs if scored.get(k)}
        if summary["fixtures"] or meta.get("indexed") != INDEX_VERSION or settled_now != dict(meta.get("indexed_settled") or {}):
            writes.append(Write.set("meta/rounds", rounds_index(docs, season, settled_now)))
            meta_updates["indexed"] = INDEX_VERSION
            meta_updates["indexed_settled"] = settled_now

    # 4a2. the current standings, rewritten when a match has been played since
    if publish:
        standings = standings_doc(matches_by_slug, season)
        digest = _digest(standings)
        if known.get("standings") != digest:
            writes.append(Write.set("meta/standings", standings))
            meta_updates.setdefault("fixtures", {})["standings"] = digest

    # 4b. the pre-season table game, once a division's season is complete
    tabled = dict(meta.get("tabled", {}))
    for slug, league_matches in matches_by_slug.items():
        key = f"{season}_{slug}"
        truth = final_order(league_matches)
        if truth is None or tabled.get(key):
            continue
        if sorted(locked_tables.get(key, [])) != sorted(truth):
            summary["unscorable"].append(f"table:{key}")      # no locked model table for this season
            continue
        # a pick names the clubs by the site's ids (one made before them, by fotmob's): read back to fotmob's
        picks = {path.split("/")[1]: order for path, data in store.query_group("picks", "r", key)
                 if sorted(order := [back.get(str(c), str(c)) for c in data.get("order", [])]) == sorted(truth)}
        plan = tables.bonus_plan(slug, ((report.get(slug) or {}).get("league") or {}).get("bands", []))
        result = tables.score_tables(picks, truth, locked_tables[key], plan)
        writes += _table_results(store, key, result, now, set(summary["purged"]), stats_updates)
        meta_updates.setdefault("tabled", {})[key] = True
        summary["tables"] = summary.get("tables", []) + [key]

    # 5. leaderboards (only this season's: an earlier season's board is frozen as it was last built)
    gone = set(summary["purged"])
    if changed_scores:
        writes += _boards(store, season, matches_by_slug, rounds_info, model_rounds, crowd_rounds, now, summary,
                          fresh, gone, {key for rounds in fresh.values() for key in rounds}, current=publish,
                          fresh_tipped=fresh_tipped, meta=meta, meta_updates=meta_updates,
                          stats_updates=stats_updates)
    if publish:
        # a league made or joined since the last run gets its board now, not at the next settled match
        joined, newest = _new_league_members(store, _utc(meta.get("joins")), summary)
        if newest and newest != _utc(meta.get("joins")):
            meta_updates["joins"] = newest
        if joined and not changed_scores:
            cache: dict[str, dict] = {}
            reports_shown = _shown_by(_reports(store))
            writes += _league_boards(store, season, joined, now, summary, gone,
                                     lambda uid: cache.setdefault(f"u{uid}", store.get(f"users/{uid}") or {}),
                                     lambda uid: cache.setdefault(f"s{uid}", store.get(f"stats/{uid}") or {}), reports_shown)
    if stripped:
        rebuilt = {w.path[len("boards/"):] for w in writes if w.path.startswith("boards/")}
        writes += _strip_boards(store, stripped, skip=rebuilt)

    # 6. the oldest accounts, once a week
    today = now.date().isoformat()
    if purge and publish and _sweep_due(meta.get("swept"), now):
        meta_updates["swept"] = today
        for uid in _inactive(store, now):
            writes += purge_user(store, uid, keep_board_rows=True)
            summary["purged"].append(uid)
        writes += [Write.delete(f"feedback/{key}") for key, message in store.list("feedback")
                   if (at := _utc(message.get("at"))) and now - at > FEEDBACK_AFTER]

    purged_all = set(summary["purged"])
    for uid, data in stats_updates.items():
        if uid not in purged_all:
            writes.append(Write.merge(f"stats/{uid}", data))

    if meta_updates:
        writes.append(Write.merge("meta/sync", meta_updates))

    if not dry_run:
        # The model's odds as published are the one thing that cannot be had again, so they are saved
        # before anything that can fail; the rest is repeated by the next run if the commit dies.
        _save(data_dir / "locked_odds.json", snaps)
        _save(data_dir / "shadow.json", shadow_file)
        store.commit(writes)
        _save(data_dir / "crowd.json", crowd_file)
        if engaged:
            counts = engagement_summary(engaged)
            if _load(data_dir / "engagement.json") != counts:
                _save(data_dir / "engagement.json", counts)
        if locked_tables:
            _save(data_dir / "locked_tables.json", locked_tables)
        if static_dir is not None:
            bootstrapping = publish and not (static_dir / "meta" / "rounds.json").exists()
            static_written = 0
            written_static_paths: set[str] = set()
            for w in writes:
                if "update" in w.body and _is_static_path(w.path):
                    written_static_paths.add(w.path)
                    if _write_static(static_dir, w.path, decode_document(w.body["update"])):
                        static_written += 1
            for key, doc in tablegames.items():
                p = f"tablegames/{key}"
                if p not in written_static_paths and not (static_dir / f"{p}.json").exists():
                    if _write_static(static_dir, p, doc):
                        static_written += 1
            if publish:
                for key, doc in docs.items():
                    p = f"fixtures/{key}"
                    if p not in written_static_paths and not (static_dir / f"{p}.json").exists():
                        if _write_static(static_dir, p, published_fixture(doc)):
                            static_written += 1
                if "meta/rounds" not in written_static_paths and not (static_dir / "meta" / "rounds.json").exists():
                    settled_now = {k: scored[k] for k in docs if scored.get(k)}
                    if _write_static(static_dir, "meta/rounds", rounds_index(docs, season, settled_now)):
                        static_written += 1
                if "meta/standings" not in written_static_paths and not (static_dir / "meta" / "standings.json").exists():
                    if _write_static(static_dir, "meta/standings", standings):
                        static_written += 1
                for key, doc in docs.items():
                    p = f"reveal/{key}"
                    if (p not in written_static_paths
                            and any(v["kickoff"] <= now for v in doc["slots"].values())
                            and not (static_dir / f"{p}.json").exists()):
                        if _write_static(static_dir, p, reveal_doc(doc, by_id, snaps, crowd_file, now)):
                            static_written += 1
            if bootstrapping:
                for board_id, board in store.list("boards"):
                    p = f"boards/{board_id}"
                    if not board_id.startswith("league_") and p not in written_static_paths:
                        if _write_static(static_dir, p, board):
                            static_written += 1
            summary["static"] = static_written
    summary["writes"] = len(writes)
    summary["reads"] = getattr(store, "reads", 0) - reads_before
    return summary


def report_table_order(report: Mapping, slug: str, back: Mapping[str, str] | None = None) -> list[str]:
    """The model's expected final table from the report: club ids by mean points, best first."""
    back = back or {}
    rows = (report.get(slug) or {}).get("table", [])
    return [back.get(str(r["team_id"]), str(r["team_id"])) for r in sorted(rows, key=lambda r: -r.get("mean_points", r.get("expected_points", 0)))]


def final_order(matches: Sequence[Match]) -> list[str] | None:
    """The final table's club ids, or None until every match of the season is played
    (the play-offs do not move places)."""
    if not matches or any(not m.played for m in matches):
        return None
    return [row.team_id for row in table_from_matches(list(matches))]


def _rounded(totals: Mapping) -> dict:
    return {k: (round(v, 5) if isinstance(v, float) else v) for k, v in totals.items()}


# ---- boards, mini-leagues, retention ----------------------------------------------

def _reports(store: Any) -> dict[str, set]:
    """nickLower -> the players who reported that name (one report per reporter and name)."""
    reports: dict[str, set] = {}
    for _, report in store.list("reports"):
        reports.setdefault(report.get("nickLower", ""), set()).add(report.get("by"))
    return reports


def _shown_by(reports: Mapping[str, set]):
    """A function from a profile to (the nickname to show, hidden): a blocked or reported name is hidden."""
    def shown(user: Mapping) -> tuple[str, bool]:
        nick = user.get("nick", "")
        flagged = nicknames.blocked(nick) or len(reports.get(nicknames.lower(nick), ())) >= nicknames.REPORTS_TO_HIDE
        return ("" if flagged else nick), bool(user.get("hidden")) or flagged or not nick
    return shown


def _boards(store: Any, season: int, matches_by_slug: Mapping, rounds_info: Mapping[str, list],
            model_rounds: Mapping, crowd_rounds: Mapping, now: datetime, summary: dict,
            fresh: Mapping[str, Mapping], gone: set[str], changed_rounds: Iterable[str] = (),
            current: bool = True, fresh_tipped: Mapping[str, Mapping] = {},
            meta: Mapping[str, Any] | None = None, meta_updates: dict[str, Any] | None = None,
            stats_updates: dict[str, dict[str, Any]] | None = None) -> list[Write]:
    """The writes for this season's boards. ``fresh`` holds the totals scored in
    this run and ``gone`` the players purged in it: neither is in the store yet (nor ``fresh_tipped``, the
    rounds tipped in it: a player who tipped a round that has kicked off, with nothing scored, is *pending*).
    ``changed_rounds`` are the rounds scored in this run: each gets (or keeps) its own board, so
    a past round can be looked at; only those are written, not every round every time.

    Reads scale with the players (every stats document, once per scoring run; ``nick`` and ``hidden`` are
    mirrored onto ``stats`` so ``users`` is not listed), which is what keeps a few thousand active players
    inside the free plan's day (docs/predict.md, Quotas)."""
    if stats_updates is None:
        stats_updates = {}
    stats = {uid: s for uid, s in store.list("stats") if uid not in gone}
    for uid, rounds in fresh.items():
        if uid not in gone:
            stats.setdefault(uid, {}).setdefault("rounds", {}).update(rounds)
    for uid, keys in fresh_tipped.items():
        if uid not in gone:
            stats.setdefault(uid, {}).setdefault("tipped", {}).update(keys)
    profiles_at = _utc((meta or {}).get("profiles_at"))
    newest_profile = profiles_at
    for uid, user in store.query_after("users", "updatedAt", profiles_at):
        updated_at = _utc(user.get("updatedAt"))
        if updated_at and (newest_profile is None or updated_at > newest_profile):
            newest_profile = updated_at
        if uid in gone or uid not in stats:
            continue
        nick = user.get("nick", "")
        hidden = bool(user.get("hidden"))
        if stats[uid].get("nick") != nick or bool(stats[uid].get("hidden")) != hidden:
            stats[uid]["nick"] = nick
            stats[uid]["hidden"] = hidden
            _merge_stats_update(stats_updates, uid, {"nick": nick, "hidden": hidden})
    if meta_updates is not None and newest_profile and newest_profile != profiles_at:
        meta_updates["profiles_at"] = newest_profile
    for uid, s in stats.items():
        if "nick" not in s:
            user = store.get(f"users/{uid}") or {}
            nick = user.get("nick", "")
            hidden = bool(user.get("hidden"))
            s["nick"] = nick
            s["hidden"] = hidden
            _merge_stats_update(stats_updates, uid, {"nick": nick, "hidden": hidden})
    shown = _shown_by(_reports(store))
    updated = now.isoformat(timespec="seconds")
    writes: list[Write] = []

    divisions = {}
    for slug in matches_by_slug:
        prefix = f"{season}_{slug}_"
        players = {}
        for uid, s in stats.items():
            mine = {k: v for k, v in s.get("rounds", {}).items() if k.startswith(prefix)}
            pending = not mine and any(k.startswith(prefix) for k in s.get("tipped", {}))
            if mine or pending:
                nick, hidden = shown(s)
                players[uid] = {"nick": nick, "hidden": hidden, "rounds": mine, "pending": pending}
        league_rounds = rounds_info.get(slug, [])
        divisions[slug] = (players, league_rounds)
        made = boards_mod.build_season_boards(
            season, slug, players, rounds=league_rounds,
            model_rounds={k: v for k, v in model_rounds.items() if k.startswith(prefix)},
            crowd_rounds={k: v for k, v in crowd_rounds.items() if k.startswith(prefix)}, updated=updated,
            changed_rounds=[k for k in changed_rounds if k.startswith(prefix)])
        for board_id, board in made.items():
            writes.append(Write.set(f"boards/{board_id}", board))
            summary["boards"].append(board_id)
    if len(divisions) > 1:
        this_season = f"{season}_"
        overall = boards_mod.build_overall_board(
            season, divisions, updated=updated,
            model_rounds={k: v for k, v in model_rounds.items() if k.startswith(this_season)},
            crowd_rounds={k: v for k, v in crowd_rounds.items() if k.startswith(this_season)})
        writes.append(Write.set(f"boards/season_{season}_all", overall))
        summary["boards"].append(f"season_{season}_all")

    user_cache: dict[str, dict] = {}
    writes += _league_boards(store, season, None, now, summary, gone,
                             lambda uid: stats[uid] if uid in stats else user_cache.setdefault(uid, store.get(f"users/{uid}") or {}),
                             lambda uid: stats.get(uid), shown, current=current)
    return writes


def _league_boards(store: Any, season: int, codes: Iterable[str] | None, now: datetime, summary: dict,
                   gone: set[str], user_of, stats_of, shown, current: bool = True) -> list[Write]:
    """Mini-leagues: one board per league over both divisions this season. Every season keeps its own
    (``league_{season}_{code}``, frozen once the season is over); ``league_{code}`` is the page's, the
    current season's, and only the run that publishes the current season writes it (the run for the season
    before must not put last season's table back over it). ``codes`` None is every
    league; otherwise only those (a league that was just made or joined: its board should exist before
    the next match settles). ``user_of`` and ``stats_of`` fetch one player's documents."""
    this_season = f"{season}_"
    updated = now.isoformat(timespec="seconds")
    leagues = list(store.list("leagues")) if codes is None else [(c, store.get(f"leagues/{c}")) for c in sorted(codes)]
    writes: list[Write] = []
    for code, league in leagues:
        if not league:
            continue
        rows = []
        for uid, _ in store.list(f"leagues/{code}/members"):
            if uid in gone:
                continue
            theirs = stats_of(uid) or {}
            mine = [v for k, v in theirs.get("rounds", {}).items() if k.startswith(this_season)]
            nick, _hidden = shown(user_of(uid) or {})
            rows.append({"uid": uid, "nick": nick, "hidden": not nick, "totals": boards_mod.combine(mine),
                         "pending": not mine and any(k.startswith(this_season) for k in theirs.get("tipped", {}))})
        board = boards_mod.make_board("league", rows, model=None, crowd=None, updated=updated,
                                      extra={"season": season, "name": league.get("name", "")})
        writes.append(Write.set(f"boards/league_{season}_{code}", board))
        if current:
            writes.append(Write.set(f"boards/league_{code}", board))
            summary["boards"].append(f"league_{code}")
    return writes


def _new_league_members(store: Any, since: datetime | None, summary: dict) -> tuple[set[str], datetime | None]:
    """The leagues that gained a member after ``since``, and the newest join seen: one small query a run
    (a collection-group query on members.joined, firestore.indexes.json), not a scan of every league."""
    codes: set[str] = set()
    newest = since
    try:
        for path, data in store.query_group_after("members", "joined", since):
            parts = path.split("/")
            if len(parts) == 4 and parts[0] == "leagues" and LEAGUE_CODE.match(parts[1]):
                codes.add(parts[1])
                joined = _utc(data.get("joined"))
                if joined and (newest is None or joined > newest):
                    newest = joined
    except FirestoreError as error:
        if error.status != 400 or "index" not in str(error).lower():
            raise
        warning = "the collection-group index on members.joined is not deployed (firestore.indexes.json)"
        if warning not in summary["warnings"]:
            summary["warnings"].append(warning)
        return set(), since
    return codes, newest


def _table_results(store: Any, key: str, result: Mapping, now: datetime, gone: set[str],
                   stats_updates: dict[str, dict[str, Any]] | None = None) -> list[Write]:
    """stats/{uid}.tables.{key} for every player and one board: tables_{key}."""
    if stats_updates is None:
        stats_updates = {}
    stats = {uid: s for uid, s in store.list("stats") if uid not in gone}
    writes, rows = [], []
    for uid, score in result["players"].items():
        if uid in gone:
            continue
        _merge_stats_update(stats_updates, uid, {"tables": {key: {"error": score["error"],
                                                                  "accuracy": round(score["accuracy"], 4)}}})
        s = stats.get(uid)
        if s is not None and "nick" in s:
            nick, hidden = s.get("nick", ""), bool(s.get("hidden"))
        else:
            user = store.get(f"users/{uid}") or {}
            nick, hidden = user.get("nick", ""), bool(user.get("hidden"))
            _merge_stats_update(stats_updates, uid, {"nick": nick, "hidden": hidden})
        if nick and not hidden and not nicknames.blocked(nick):
            rows.append({"u": boards_mod.uid_hash(uid), "nick": nick, "kind": "player", "error": score["error"],
                         "accuracy": round(score["accuracy"], 4)})
    rows.append({"u": "model", "nick": boards_mod.MODEL_NAME, "kind": "model", "error": result["model"]["error"],
                 "accuracy": round(result["model"]["accuracy"], 4)})
    rows.sort(key=lambda r: (-r["accuracy"], r["error"], r["u"]))
    for rank, row in enumerate(rows[:boards_mod.ROW_LIMIT], 1):
        row["rank"] = rank
    writes.append(Write.set(f"boards/tables_{key}", {"scope": "tables", "key": key,
                                                      "updated": now.isoformat(timespec="seconds"),
                                                      "players": len(result["players"]), "median": result["median"],
                                                      "rows": rows[:boards_mod.ROW_LIMIT]}))
    return writes


def _strip_boards(store: Any, hashes: set[str], skip: Iterable[str] = ()) -> list[Write]:
    """Remove a deleted player's rows from every board, past seasons included. A board this run has
    already rebuilt (without the player) is left alone: the copy in the store is the older one, and
    writing it back would undo the new scores."""
    writes = []
    skip = set(skip)
    for board_id, board in store.list("boards"):
        if board_id in skip:
            continue
        rows = [r for r in board.get("rows", []) if r.get("u") not in hashes]
        if len(rows) != len(board.get("rows", [])):
            for rank, row in enumerate(rows, 1):
                row["rank"] = rank
            writes.append(Write.set(f"boards/{board_id}", {**board, "rows": rows}))
    return writes


def purge_user(store: Any, uid: str, keep_board_rows: bool = False) -> list[Write]:
    """Every document of one player: entries, table picks, profile, nickname claim,
    stats, mini-league memberships. (The Firebase Auth account is deleted by the
    browser for a request, and by an admin step for an inactive account.) Rows on
    the boards are left for ``keep_board_rows`` (the final season scores stay)."""
    writes = []
    user = store.get(f"users/{uid}")
    for doc_id, _ in store.list(f"entries/{uid}/rounds"):
        writes.append(Write.delete(f"entries/{uid}/rounds/{doc_id}"))
    for doc_id, _ in store.list(f"tables/{uid}/picks"):
        writes.append(Write.delete(f"tables/{uid}/picks/{doc_id}"))
    leagues = (user or {}).get("leagues")
    for code in (leagues if isinstance(leagues, list) else []):          # the profile's own list: no blind delete in every league
        if isinstance(code, str) and LEAGUE_CODE.match(code):
            writes.append(Write.delete(f"leagues/{code}/members/{uid}"))
    if user and user.get("nick"):
        writes.append(Write.delete(f"nicknames/{nicknames.key(user['nick'])}"))
    writes += [Write.delete(f"users/{uid}"), Write.delete(f"stats/{uid}"), Write.delete(f"deleteRequests/{uid}")]
    return writes


def _sweep_due(last: Any, now: datetime) -> bool:
    """The 24-month sweep lists every profile and stats document, so it runs once a week, not every day."""
    try:
        return (now.date() - datetime.fromisoformat(str(last)).date()).days >= SWEEP_EVERY_DAYS
    except ValueError:
        return True


def _inactive(store: Any, now: datetime) -> list[str]:
    """Accounts unused for 24 months: the later of the last pick and the sign-up."""
    stats = dict(store.list("stats"))
    old = []
    for uid, user in store.list("users"):
        last = max([t for t in (_utc(user.get("created")), _utc(stats.get(uid, {}).get("last"))) if t], default=None)
        if last and now - last > INACTIVE_AFTER:
            old.append(uid)
    return old
