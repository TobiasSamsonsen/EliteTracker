"""Refetch the latest results and rebuild the normalized match files.

This is the one command to run when a round has finished. It pulls the current
fixture feed from fotmob (which also carries results for played matches),
normalizes it, runs the same consistency checks a hand-written file would get,
and replaces ``data/normalized/<league>_<season>_matches.json``.

It also stores Norway's UEFA association rank for the season
(``uefa_ranks.json``), which decides the league places that lead into Europe,
and, while the play-off after the season is on, its matches
(``playoff_fixtures.json``, `refresh_playoffs`) and OBOS-ligaen's 14th survival
tie (``survival_fixtures.json``, `refresh_survival`).

Nothing here touches the model; the rating replay, table and simulations read
the normalized files on every run, so once the files are current the
predictions are current too. A network failure or a file that fails validation
leaves the previous normalized files untouched.

By default a guard skips leagues whose normalized file already exists and has
no unplayed match whose result is due -- 100 minutes after kick-off, and, for a
match still without one 12 hours later (put off, most likely), only at 06 and 18
UTC -- since fotmob cannot have new results for them. ``--force`` disables this check.

Usage::

    python -m elitetracker.refresh                      # both divisions, latest season
    python -m elitetracker.refresh --season 2026        # pick a season
    python -m elitetracker.refresh --force              # skip the refresh guard
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from elitetracker import europe_coefficient, europe_view
from elitetracker.model.benchmark import NORSK_TIPPING_PATH
from elitetracker.model.career import TIERS, SeasonSlice, home_forms
from elitetracker.normalize.fotmob import normalize_matches, normalize_playoff_matches
from elitetracker.normalize.matches import Match, NormalizationError, dump
from elitetracker.pipeline import (
    NORMALIZED_DIR, UEFA_RANKS_FILE, _europe_by_rank, current_season, load_matches, obos_14th, playoff_matches, playoff_played,
    playoff_outcomes, playoff_tie, save_playoff_matches, save_survival_matches, seed_ratings, survival_matches, survival_winner, touches_table,
)
from elitetracker.sources import europe_results, nifs, pitchapi
from elitetracker.sources.fotmob import (
    LEAGUES, MATCH_EVENTS_PATH, FetchError, fetch_matches, fetch_qualification, fetch_survival, update_match_events,
    SQUADS_PATH, XG_PATH, fetch_match_payload, load_xg, parse_match_xi, update_match_odds, update_squads, update_upcoming_referees, update_xg,
)
from elitetracker.sources.sofascore import (
    SofascoreBlocked, pending_obos_xg, update_obos_xg,
)
from elitetracker.sources.pitchapi import (
    CONFIRMED_LINEUPS_PATH, LINEUPS_PATH, MATCH_EXTRAS_PATH, update_confirmed_lineups, update_match_extras,
    update_played_lineups,
)
from elitetracker.sources.europe import EUROPE_PATH, club_ids, european_season, load_europe, open_kickoffs, update_europe, update_shootouts
from elitetracker.sources.europe_details import CREST_DIR, DETAILS_DIR, NO_DETAILS, update_details
from elitetracker.sources.europe_qualifying import QUALIFYING_PATH, fetch_crests, in_season, load_qualifying, open_kickoffs as qualifying_kickoffs, update_qualifying
from elitetracker.sources.uefa import UEFA_PATH, fetch_rank, update_coefficients
from elitetracker.validation.matches import validate


# The refresh is started every 15 minutes from outside (docs/operations.md), so it must not ask fotmob every
# time: a match cannot be over before KICKOFF_GRACE (90 minutes and the interval, with stoppage time), and one
# still without a result STALE_AFTER later was most likely put off, which is asked about twice a day.
KICKOFF_GRACE = timedelta(minutes=100)
STALE_AFTER = timedelta(hours=12)
STALE_CHECK_HOURS = (6, 18)          # UTC, in the first quarter of the hour
# A result PitchAPI has not marked finished this soon after kick-off is most likely still being played: the
# run polls PitchAPI about once a minute then (refresh_schedule.py), and must not ask fotmob every time.
PITCH_FALLBACK_AFTER = timedelta(minutes=130)
# The run booked just before kick-off asks fotmob for an XI PitchAPI has not confirmed (refresh_schedule.py).
FOTMOB_XI_BEFORE = timedelta(minutes=12)


# OBOS-ligaen's results come from fotmob alone, so a match in its full-time window is not asked about on every
# poll: one league page at each of these minutes after kick-off, then once an hour until STALE_AFTER. Round 30
# of 2026 ended at +111 to +117, so +114, +117 and +120 catch nearly every match within about three minutes of
# the whistle, and +130 a long stoppage. A match never costs more than these four pages in its window, however
# many matches share the kick-off (one page covers the league).
OBOS_PROBES = (114, 117, 120, 130)
OBOS_LATE_EVERY = 60                 # minutes, after the last probe
PROBE_WINDOW = timedelta(minutes=2)  # a probe is due from its minute for this long, and is taken once
FOTMOB_ONLY = ("obosligaen",)


SQUADS_ROOM = timedelta(minutes=5)      # the squad pages take two to three minutes, the leagues of Europe after them one and a half (`_squads_only`)
RATED_CRESTS = 5                        # crests asked for at a time for clubs new on the rating page


def _probe_minutes(stale_after: timedelta = STALE_AFTER) -> list[int]:
    late = range(OBOS_PROBES[-1] + OBOS_LATE_EVERY, int(stale_after.total_seconds() // 60), OBOS_LATE_EVERY)
    return [*OBOS_PROBES, *late]


def _due_probes(matches: Iterable[Match], now: datetime) -> set[str]:
    """The probes due now ("<match id>@<minute>") of the unplayed matches."""
    due = set()
    for m in matches:
        if m.played or not m.kickoff_utc:
            continue
        kickoff = datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00"))
        for minute in _probe_minutes():
            at = kickoff + timedelta(minutes=minute)
            if at <= now < at + PROBE_WINDOW:
                due.add(f"{m.match_id}@{minute}")
    return due


def _probe_state() -> tuple[Path | None, set[str]]:
    """The probes already taken in this run (refresh.yml points OBOS_PROBE_STATE at a file in the runner's
    temp folder, so the polls of one run share it); without it each call stands alone."""
    name = os.environ.get("OBOS_PROBE_STATE")
    if not name:
        return None, set()
    path = Path(name)
    try:
        return path, set(json.loads(path.read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError):
        return path, set()


def _fixture_check_due(now: datetime) -> bool:
    """Twice a day every league's file is fetched whatever the guard says, so a fixture moved or added
    without a result due reaches the data (the schedule books a run at these times)."""
    return now.hour in STALE_CHECK_HOURS and now.minute < 15


def _result_due(kickoff: datetime, now: datetime) -> bool:
    """True when a match that has kicked off should have a result worth asking fotmob for."""
    since = now - kickoff
    if since < KICKOFF_GRACE:
        return False
    if since < STALE_AFTER:
        return True
    return now.hour in STALE_CHECK_HOURS and now.minute < 15


def _needs_refresh(slug: str, season: int, root: Path, now: datetime | None = None, fixture_check: bool = True) -> bool:
    """True if the league file is missing or has an unplayed match whose result is due
    (see ``_result_due``) -- meaning it should be available on fotmob."""
    path = root / f"{slug}_{season}_matches.json"
    if not path.exists():
        return True
    try:
        matches = load_matches(path)
    except (json.JSONDecodeError, ValueError, TypeError):
        return True  # corrupted or unreadable -- refetch
    now = now or datetime.now(timezone.utc)
    if fixture_check and _fixture_check_due(now):
        return True
    if slug in FOTMOB_ONLY:
        # fotmob alone: only at a probe not yet taken, and a match long overdue at the 06/18 UTC checks
        _, taken = _probe_state()
        if _due_probes(matches, now) - taken:
            return True
        return any(not m.played and m.kickoff_utc is not None
                   and now - datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")) >= STALE_AFTER
                   and _result_due(datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")), now)
                   for m in matches)
    return any(
        not m.played and m.kickoff_utc is not None
        and _result_due(datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")), now)
        for m in matches)


def _played_count(path: Path) -> int:
    try:
        return sum(1 for m in load_matches(path) if m.played)
    except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError):
        return 0


def _kickoffs(path: Path) -> dict[str, str | None]:
    try:
        return {m.match_id: m.kickoff_utc for m in load_matches(path) if not m.played}
    except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError):
        return {}


def drop_moved_xis(path: Path, moved: Iterable[str]) -> int:
    """A confirmed XI belongs to the kick-off it was named for: when the match moves, it goes."""
    moved = set(moved)
    if not moved or not path.exists():
        return 0
    data = pitchapi.load_lineups(path)
    gone = [mid for mid in moved if mid in data["matches"]]
    for mid in gone:
        del data["matches"][mid]
    if gone:
        pitchapi.save_lineups(data, path)
        print(f"confirmed XIs dropped for moved match(es): {', '.join(sorted(gone))}")
    return len(gone)


def refresh_matches(
    root: Path = NORMALIZED_DIR,
    *,
    season: int | None = None,
    refresh_guard: bool = True,
    fetch: Callable[[str, int], list[dict[str, Any]]] = fetch_matches,
    leagues: Iterable[str] | None = None,
    today: date | None = None,
    pitch_fetch: Callable[[int], list[dict[str, Any]]] | None = None,
    use_pitchapi: bool | None = None,
    fotmob_fallback: bool = True,
    off_out: set[str] | None = None,
    fixture_check: bool = True,
) -> int:
    """Refetch and rewrite the match files for every requested league.

    Each league is fetched, normalized and validated in turn; a payload that
    fails validation raises :class:`SystemExit` and leaves that league's
    previous file untouched. `today` is passed through to the validator so a
    refreshed snapshot can be checked against the calendar.

    For Eliteserien, when a normalized schedule already exists and PitchAPI is
    configured (``PITCH_API_KEY``), PitchAPI is queried first and FotMob is
    only called if PitchAPI errors, misses an overdue result, or fails validation.

    Eliteserien is read from PitchAPI on every run (one request), so a moved kick-off is seen at once; fotmob
    is still asked only when a result is due. ``fotmob_fallback`` False (the polling runs) never asks fotmob
    for Eliteserien. A confirmed XI of a match whose kick-off moved is dropped. Returns the results added.
    """
    season = season or current_season(root)
    root = Path(root)
    now = datetime.now(timezone.utc)
    new_results = 0
    moved: set[str] = set()

    for slug in leagues or sorted(LEAGUES):
        lg = LEAGUES[slug]
        path = root / f"{slug}_{season}_matches.json"
        key = pitchapi.api_key() if (pitch_fetch is None and use_pitchapi is not False) else None
        try_pitch = (
            slug == "eliteserien"
            and path.exists()
            and (pitch_fetch is not None or (use_pitchapi is not False and fetch is fetch_matches and key is not None))
        )
        due = not refresh_guard or _needs_refresh(slug, season, root, fixture_check=fixture_check)
        pitch_answered = False
        if not due and (not try_pitch or not fixture_check):     # a results-only poll asks no one needlessly
            print(f"{lg.name} {season}: no finished matches to pick up, skipping")
            continue
        before = _kickoffs(path)
        played_before = _played_count(path)
        if try_pitch:
            try:
                existing = load_matches(path)
                raw_pitch = pitch_fetch(season) if pitch_fetch is not None else pitchapi.fetch_season_matches(season, key=key or "")
                pitch_answered = True
                overdue_fn = lambda m: (
                    m.kickoff_utc is not None
                    and _result_due(datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")), now)
                )
                updated, _, missing_overdue = pitchapi.apply_results(existing, raw_pitch, is_overdue=overdue_fn)
                off = _off_ids(existing, raw_pitch)
                if off_out is not None:
                    off_out |= off
                missing_overdue = [m for m in missing_overdue if m.match_id not in off
                                   and now - datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")) >= PITCH_FALLBACK_AFTER]
                if missing_overdue and not (due and fotmob_fallback):
                    missing_overdue = []            # nothing due, or a polling run: wait for PitchAPI
                if missing_overdue:
                    print(f"{lg.name} {season}: PitchAPI missing {len(missing_overdue)} overdue result(s), falling back to fotmob")
                else:
                    report = validate(updated, expected_teams=lg.team_count, today=today)
                    if report.ok:
                        dump(updated, path)
                        played = [m for m in updated if m.played]
                        last = f", last result {max(m.date for m in played)}" if played else ""
                        print(
                            f"{lg.name} {season}: {len(updated)} matches "
                            f"({len(played)} played, {len(updated) - len(played)} upcoming){last} (via PitchAPI)"
                        )
                        new_results += len(played) - played_before
                        moved |= _moved(before, updated)
                        continue
                    pitch_answered = False
                    print(f"{lg.name} {season}: PitchAPI payload failed validation, falling back to fotmob")
            except (FetchError, ValueError, TypeError, json.JSONDecodeError) as exc:
                print(f"{lg.name} {season}: PitchAPI failed ({exc}), falling back to fotmob")
        # Fotmob is asked when a result is due and PitchAPI failed, or (outside the polling runs) missed it;
        # a polling run whose PitchAPI answered waits for PitchAPI.
        if try_pitch and (not due or (pitch_answered and not fotmob_fallback)):
            print(f"{lg.name} {season}: fotmob not asked (no result due, or waiting for PitchAPI)")
            continue

        before_fetch = load_matches(path) if slug in FOTMOB_ONLY and path.exists() else []
        matches = normalize_matches(fetch(slug, season))
        if slug in FOTMOB_ONLY:
            state, taken = _probe_state()
            if state is not None:
                state.write_text(json.dumps(sorted(taken | _due_probes(before_fetch, now))), encoding="utf-8")
        report = validate(matches, expected_teams=lg.team_count, today=today)
        if not report.ok:
            raise SystemExit(
                f"refresh failed: {lg.name} {season}: refusing to write, normalized data failed checks:\n"
                + "\n".join(f"  ERROR {error}" for error in report.errors)
            )

        dump(matches, path)
        played = [m for m in matches if m.played]
        last = f", last result {max(m.date for m in played)}" if played else ""
        print(
            f"{lg.name} {season}: {len(matches)} matches "
            f"({len(played)} played, {len(matches) - len(played)} upcoming){last}"
        )
        new_results += len(played) - played_before
        moved |= _moved(before, matches)
    drop_moved_xis(root.parent / CONFIRMED_LINEUPS_PATH.name, moved)
    return max(new_results, 0)


def _moved(before: dict[str, str | None], matches: Iterable[Match]) -> set[str]:
    return {m.match_id for m in matches
            if not m.played and before.get(m.match_id) and m.kickoff_utc and before[m.match_id] != m.kickoff_utc}


def _off_ids(existing: Iterable[Match], raw_pitch: list[dict[str, Any]]) -> set[str]:
    """The matches PitchAPI says will not finish today (postponed, abandoned, ...)."""
    idx = pitchapi.match_index(raw_pitch)
    s_idx = {(pitchapi._stem(h), pitchapi._stem(a)): pm for (h, a), pm in idx.items()}
    off = set()
    for m in existing:
        pm = pitchapi.find_pitch_match(m, idx, s_idx)
        if pm is not None and str(pm.get("status") or "").lower() in pitchapi.OFF_STATUSES:
            off.add(m.match_id)
    return off


def map_xi(xi: dict[str, Any], match: Match, played: dict[str, Any], played_matches: Iterable[Match]) -> dict[str, Any]:
    """A fotmob XI with each player under PitchAPI's id, as the model knows him from the club's played
    lineups (starters and substitutes): by folded name, else a unique surname; a player PitchAPI has never
    listed keeps fotmob's id. Measured on 2026 round 30 against PitchAPI's own XIs: 176 of 176 right."""
    from elitetracker.model.squad_depth import fold_name

    sides = {}
    for m in played_matches:
        if m.match_id in played:
            for side, team in (("home", m.home_id), ("away", m.away_id)):
                lineup_side = played[m.match_id].get(side) or {}
                for row in (lineup_side.get("starters") or []) + (lineup_side.get("subs") or []):
                    if row and row[0] and len(row) > 1:
                        sides.setdefault(team, {})[fold_name(row[1])] = row[0]
    out = {}
    for side, team in (("home", match.home_id), ("away", match.away_id)):
        known = sides.get(team, {})
        surnames: dict[str, list[str]] = {}
        for name, pid in known.items():
            surnames.setdefault(name.split(" ")[-1], []).append(pid)
        rows = []
        for fid, name, pos, shirt in xi[side]["starters"]:
            folded = fold_name(name)
            pid = known.get(folded)
            if pid is None and len(surnames.get(folded.split(" ")[-1], [])) == 1:
                pid = surnames[folded.split(" ")[-1]][0]
            rows.append([pid or f"fotmob:{fid}", name, pos, shirt])
        out[side] = {"formation": xi[side].get("formation"), "starters": rows}
    return out


def update_fotmob_xis(matches: list[Match], path: Path, played_path: Path, *, now: datetime | None = None,
                      fetch: Callable[[str], dict[str, Any]] = fetch_match_payload) -> int:
    """The last run before kick-off: an XI PitchAPI has not confirmed, from the match page on fotmob (one
    request a match, only inside FOTMOB_XI_BEFORE). Returns how many were recorded."""
    now = now or datetime.now(timezone.utc)
    data = pitchapi.load_lineups(path)
    due = [m for m in matches if not m.played and m.kickoff_utc and m.match_id not in data["matches"]
           and timedelta(0) <= datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")) - now <= FOTMOB_XI_BEFORE]
    if not due:
        return 0
    played = pitchapi.load_lineups(played_path).get("matches", {})
    added = 0
    for m in due:
        try:
            xi = parse_match_xi(fetch(m.match_id))
        except (FetchError, OSError, ValueError) as exc:
            print(f"  fotmob XI for {m.match_id} skipped: {exc}")
            continue
        if xi is None:
            print(f"  fotmob XI for {m.match_id}: not confirmed yet")
            continue
        data["matches"][m.match_id] = {**map_xi(xi, m, played, matches), "source": "fotmob",
                                       "checked": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        added += 1
    if added:
        pitchapi.save_lineups(data, path)
    return added


def refresh_uefa_rank(
    root: Path = NORMALIZED_DIR,
    season: int | None = None,
    *,
    fetch: Callable[[int], int] = fetch_rank,
    today: date | None = None,
) -> None:
    """Store Norway's UEFA rank for `season` in uefa_ranks.json.

    The rank that decides a season's European places is provisional until
    the European season ends in June, so it is refetched until a stored
    rank has reached August. Non-fatal by design: on a failed fetch or a
    rank the access-list rule does not cover, the stored ranks stand and
    the season takes the newest one known.
    """
    root = Path(root)
    season = season or current_season(root)
    path = root / UEFA_RANKS_FILE
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if str(season) in stored and (today or date.today()) >= date(season, 8, 1):
        return  # final; no request needed
    try:
        rank = fetch(season)
        _europe_by_rank(rank)
    except (FetchError, ValueError) as exc:
        print(f"UEFA rank skipped: {exc}")
        return
    if stored.get(str(season)) != rank:
        stored[str(season)] = rank
        path.write_text(json.dumps(dict(sorted(stored.items())), indent=2) + "\n", encoding="utf-8")
        print(f"UEFA rank {season}: Norway {rank}")


# While the play-off waits for its next fixture to be listed, ask at these
# UTC hours only (the scheduled refresh runs hourly): two requests a day.
PLAYOFF_CHECK_HOURS = (6, 18)


def refresh_playoffs(
    root: Path = NORMALIZED_DIR,
    season: int | None = None,
    *,
    fetch: Callable[[int], list[dict[str, Any]]] = fetch_qualification,
    now: datetime | None = None,
) -> None:
    """Store the season's play-off matches (`playoff_fixtures.json`) from fotmob.

    One request, and only while the play-off is on: from OBOS-ligaen's last
    round until the tie with Eliteserien's 14th is decided or the season's
    outcome is on file. Inside that window it asks the first time, after any
    kickoff still without a result, and otherwise at `PLAYOFF_CHECK_HOURS` for
    newly listed fixtures. Non-fatal: on a failed fetch the stored matches stand.
    """
    _refresh_tie(root, season, fetch, now, "Play-offs", playoff_matches, save_playoff_matches,
                 lambda entry, root, season: playoff_tie(entry)[1] is not None)


def refresh_survival(
    root: Path = NORMALIZED_DIR,
    season: int | None = None,
    *,
    fetch: Callable[[int], list[dict[str, Any]]] = fetch_survival,
    now: datetime | None = None,
) -> None:
    """Store the survival tie of OBOS-ligaen's 14th (`survival_fixtures.json`) from
    fotmob: the same single request and the same window as `refresh_playoffs`,
    until the 14th's tie is decided."""
    _refresh_tie(root, season, fetch, now, "Survival tie", survival_matches, save_survival_matches,
                 lambda entry, root, season: (team := obos_14th(root, season)) is not None
                 and survival_winner(entry, team) is not None)


def _refresh_tie(
    root: Path, season: int | None, fetch: Callable[[int], list[dict[str, Any]]], now: datetime | None,
    label: str, load: Callable[[Path], dict[int, list[dict[str, Any]]]],
    save: Callable[[dict[str, list[dict[str, Any]]], Path], None],
    decided: Callable[[list[dict[str, Any]], Path, int], bool],
) -> None:
    root = Path(root)
    season = season or current_season(root)
    now = now or datetime.now(timezone.utc)
    obos = root / f"obosligaen_{season}_matches.json"
    if not obos.exists() or not all(match.played for match in load_matches(obos)):
        return
    if season in playoff_outcomes(root):
        return
    stored = {str(year): matches for year, matches in load(root).items()}
    entry = stored.get(str(season))
    if entry is not None:
        if decided(entry, root, season):
            return  # decided: nothing left to learn
        overdue = any(not match["played"] and match["kickoff_utc"]
                      and datetime.fromisoformat(match["kickoff_utc"].replace("Z", "+00:00")) < now
                      for match in entry)
        if not overdue and now.hour not in PLAYOFF_CHECK_HOURS:
            return
    try:
        matches = normalize_playoff_matches(fetch(season))
    except (FetchError, NormalizationError) as exc:
        print(f"{label} skipped: {exc}")
        return
    if matches != entry:
        stored[str(season)] = matches
        save(stored, root)
        played = sum(match["played"] for match in matches)
        print(f"{label} {season}: {len(matches)} matches ({played} played)")


def _europe_step(data_dir: Path, step: Callable[[], int]) -> int:
    """One European step on its own: whatever goes wrong in it is said and left, so it never stops the Norwegian leagues' refresh,
    and what it stored is put back if the site's pages cannot be made of it (one such file would stop every deploy)."""
    kept = {path: path.read_bytes() if path.exists() else None for path in (data_dir / EUROPE_PATH.name, data_dir / QUALIFYING_PATH.name, data_dir / europe_results.STRENGTH_PATH.name, data_dir / UEFA_PATH.name)}
    pages = data_dir / DETAILS_DIR
    before = set(pages.glob("*.json"))
    try:
        if not (changed := step()):
            return 0
    except Exception as exc:                            # noqa: BLE001 - the next run asks again
        print(f"::warning::Europe: step failed: {exc!r}")
        changed = 0
    try:
        europe_view.check(data_dir)
        europe_coefficient.coefficient_payload(data_dir, runs=20)
        return changed
    except Exception as exc:                            # noqa: BLE001
        print(f"::warning::Europe: put back, no pages can be made of it: {exc!r}")
    for path, content in kept.items():
        path.unlink(missing_ok=True) if content is None else path.write_bytes(content)
    # Of the matches' own files only the bad ones go, each for an empty one that is not asked for again.
    new = {path: path.read_bytes() for path in set(pages.glob("*.json")) - before}
    for path in new:
        path.unlink()
    for path, content in new.items():
        path.write_bytes(content)
        try:
            europe_view.check(data_dir)
        except Exception:                               # noqa: BLE001
            path.write_text(json.dumps(NO_DETAILS) + "\n", encoding="utf-8", newline="\n")
    return 0


def refresh_europe(root: Path, season: int, eliteserien: list[Match], pitch_season: list[dict[str, Any]] | None, key: str | None,
                   now: datetime | None = None, fotmob: bool = True) -> None:
    """The European matches (display only), each source only when it can have something new; never raises. `fotmob` False leaves it out.

    PitchAPI: a list a competition when a result of its own is due and at the twice-daily check, then the matches with a result and
    no page of their own yet. fotmob: who went on after a shoot-out, and the qualifying, which PitchAPI does not have. UEFA: its
    ranking of the associations, at the twice-daily check and for a day after a match."""
    now, data_dir = now or datetime.now(timezone.utc), root.parent
    check = _fixture_check_due(now)
    path, qualifying = data_dir / EUROPE_PATH.name, data_dir / QUALIFYING_PATH.name

    def names() -> dict[str, str]:                      # our clubs in the qualifying, by name
        held = load_qualifying(qualifying)
        return {held["names"][club][0]: club for club in held["clubs"]} if held["season"] == european_season(now) else {}

    def rounds() -> int:                                # the cup's winner can come from OBOS-ligaen
        obos = root / f"obosligaen_{season}_matches.json"
        ours = {str(club) for m in [*eliteserien, *(load_matches(obos) if obos.exists() else [])] for club in (m.home_id, m.away_id) if club}
        known = {name: club for club, (name, _) in load_europe(path).get("names", {}).items()}
        return update_qualifying(qualifying, now=now, fixture_check=check, ours=ours, known=known)

    def ranking() -> int:
        begun = [datetime.fromisoformat(m[0].replace("Z", "+00:00")) for rows in load_europe(path).get("all", {}).values() for m in rows]
        if not check and not any(timedelta(0) < now - at < timedelta(days=1) for at in begun):
            return 0
        return update_coefficients(data_dir / UEFA_PATH.name, european_season(now) + 1)

    for what, step in (
        ("match(es) new or changed", lambda: update_europe(path, key=key, now=now, fixture_check=check, ours=names(), crests=CREST_DIR,
                                                           clubs=club_ids(pitch_season or [], eliteserien))),
        ("shoot-out(s) settled", lambda: update_shootouts(path, now=now, fixture_check=check) if fotmob else 0),
        ("match(es) with their details recorded", lambda: update_details(load_europe(path), data_dir, key=key, now=now)),
        ("qualifying match(es) new or changed", lambda: rounds() if fotmob else 0),
        ("change of UEFA's ranking", ranking),
    ):
        if count := _europe_step(data_dir, step):
            print(f"Europe: {count} {what}")
    refresh_ratings(root, now, only=tuple(europe_results.UEFA), fotmob=fotmob)


def refresh_ratings(root: Path, now: datetime, *, only: tuple[str, ...] | None = None, fotmob: bool = True, key: str | None = None) -> None:
    """The results behind the ratings of Europe's clubs, and those ratings where there is something new (`sources/europe_results.py`);
    never raises. UEFA's competitions with the results, since the Norwegian clubs' matches there move their ratings; the leagues
    (`only` None) last in a run, from PitchAPI with its `key`."""
    data_dir = root.parent
    try:
        gained = europe_results.update_results(data_dir / europe_results.RESULTS_PATH.name, now=now, only=only, ask=europe_results.asker(key)) if fotmob else 0
        if gained:
            print(f"Europe's results: {gained} new")
        if filled := europe_results.update_proper(data_dir, now):
            print(f"Europe's results: {filled} UEFA match(es) new or changed")
        if gained or filled or europe_results.ratings_due(data_dir, now) or europe_results.strengths_due(data_dir, now):
            divisions = {league: [(int(path.name.split("_")[1]), load_matches(path)) for path in sorted(root.glob(f"{league}_*_matches.json"))]
                         for league in TIERS}
            xg, touches = load_xg(data_dir / XG_PATH.name)["matches"], touches_table(root)
            home = home_forms([SeasonSlice(league, league, season, matches) for league, seasons in divisions.items() for season, matches in seasons],
                              {team: seed.rating for team, seed in seed_ratings(root).items()}, shots=xg, touches=touches, playoffs=playoff_played(root))
            known = europe_results.world(data_dir, divisions["eliteserien"], xg, touches, home)
            if known is None:
                return
            added = europe_results.update_ratings(data_dir, known, now=now)
            print(f"Europe's ratings worked out again, {added} match(es) of ours added")
            if _europe_step(data_dir, lambda: europe_results.update_strengths(data_dir, known, now=now)):
                print("Europe's odds: the clubs' strengths are new")
    except Exception as exc:                            # noqa: BLE001 - the next run asks again
        print(f"::warning::Europe's ratings: skipped: {exc!r}")


def _in_ci() -> bool:
    return bool(os.environ.get("GITHUB_ACTIONS"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", type=int, help="default: the latest season with data")
    parser.add_argument("--root", type=Path, default=NORMALIZED_DIR)
    parser.add_argument("--force", action="store_true", help="fetch even if no matches appear to have finished")
    parser.add_argument("--obos-xg", action="store_true",
                        help="fetch OBOS xG even in CI (only useful where Sofascore serves this network)")
    parser.add_argument("--results-only", action="store_true",
                        help="the polling runs: results only, Eliteserien from PitchAPI alone; exit 0 when one "
                             "landed, 1 when none, 2 when no match in its full-time window is still being played")
    squads = parser.add_mutually_exclusive_group()
    squads.add_argument("--no-squads", action="store_true",
                        help="leave the clubs' squad pages for a --squads-only run: they take about two minutes once "
                             "a day, which a new result should not wait for")
    squads.add_argument("--squads-only", action="store_true",
                        help="only the squad pages, and not even those when the next refresh is about to be due")
    args = parser.parse_args(argv)
    if args.results_only:
        return _results_only(args.root, args.season)
    if args.squads_only:
        return _squads_only(args.root, args.season)
    # fotmob down or a file that fails its checks still ends the run, but after the European matches, which need neither.
    failed: BaseException | None = None
    try:
        refresh_matches(args.root, season=args.season, refresh_guard=not args.force)
    except (FetchError, SystemExit) as exc:
        failed = exc
    if failed is None:                                  # else fotmob is left in peace for this run
        refresh_uefa_rank(args.root, args.season)
        refresh_playoffs(args.root, args.season)
        refresh_survival(args.root, args.season)
    # The attack/defence ratings and the Elo update both run on xG where there
    # is any: fotmob for Eliteserien, Sofascore for OBOS (fotmob has no shotmap
    # for the second division). Top up both for anything newly played.
    # Non-fatal by design -- the model falls back to goals.
    season = args.season or current_season(args.root)
    eliteserien_matches = load_matches(args.root / f"eliteserien_{season}_matches.json")
    pitch_key = pitchapi.api_key()
    pitch_added = 0
    upcoming_fetch = None
    pitch_season = None
    if pitch_key:
        try:
            pitch_season = pitchapi.fetch_season_matches(season, key=pitch_key)
        except FetchError as exc:
            print(f"PitchAPI season {season} skipped: {exc}")
            pitch_season = None
        if pitch_season is not None:
            pitch_added = pitchapi.update_eliteserien_details(
                eliteserien_matches,
                season,
                data_dir=args.root.parent,
                key=pitch_key,
                season_matches=pitch_season,
            )
            upcoming_fetch = pitchapi.upcoming_referee_fetcher(
                eliteserien_matches,
                season,
                key=pitch_key,
                season_matches=pitch_season,
            )
    refresh_europe(args.root, season, eliteserien_matches, pitch_season, pitch_key, fotmob=failed is None)
    if failed is not None:
        raise failed
    added = pitch_added + update_xg(eliteserien_matches)
    # PitchAPI's xT for the goals model (elo-v20.0): its team extras for each newly
    # played Eliteserien match. Needs PITCH_API_KEY; without it, or on an API error,
    # the model reads plain xG for those matches.
    extras = update_match_extras(eliteserien_matches, season, args.root.parent / MATCH_EXTRAS_PATH.name,
                                 key=pitch_key, season_matches=pitch_season)
    if extras:
        print(f"PitchAPI extras: {extras} new match(es) recorded")
    # The starting XIs on the odds (v9.0, model.lineup): each played match's lineup with its players' ratings
    # (the usual XIs and career ratings the term reads), then the XIs of the matches kicking off within 90
    # minutes once PitchAPI marks both confirmed, which reprice those fixtures. Without PITCH_API_KEY, or on an
    # API error, the fixtures keep their odds without lineups.
    eliteserien = load_matches(args.root / f"eliteserien_{season}_matches.json")
    played_lineups = update_played_lineups(eliteserien, season, args.root.parent / LINEUPS_PATH.name)
    if played_lineups:
        print(f"PitchAPI lineups: {played_lineups} new match(es) recorded")
    confirmed = update_confirmed_lineups(eliteserien, season, args.root.parent / CONFIRMED_LINEUPS_PATH.name)
    if confirmed:
        print(f"PitchAPI confirmed lineups: {confirmed} match(es)")
    fotmob_xis = update_fotmob_xis(eliteserien, args.root.parent / CONFIRMED_LINEUPS_PATH.name,
                                   args.root.parent / LINEUPS_PATH.name)
    if fotmob_xis:
        print(f"fotmob confirmed lineups: {fotmob_xis} match(es) PitchAPI had not confirmed")
    # Goal order and cards for OBOS-ligaen's newly played matches (display only:
    # the excitement scoring of matches without shot data), one match page each.
    try:
        events = update_match_events(load_matches(args.root / f"obosligaen_{season}_matches.json"),
                                     args.root.parent / MATCH_EVENTS_PATH.name)
        if events:
            print(f"OBOS match events: {events} new match(es) recorded")
    except FileNotFoundError:
        pass
    # Attendance and stadium capacity for the crowd part of the excitement scoring (display only):
    # a season match list per league from NIFS, only while a played match lacks its attendance.
    try:
        crowd_leagues = {}
        for league in nifs.TOURNAMENTS:
            try:
                crowd_leagues[league] = load_matches(args.root / f"{league}_{season}_matches.json")
            except FileNotFoundError:
                continue
        crowds = nifs.update_crowds(crowd_leagues, season, args.root.parent / "raw" / nifs.CROWDS_FILE)
        if crowds:
            print(f"NIFS attendance: {crowds} new match(es) recorded")
        # OBOS-ligaen's shots for the goals model (v10.0): one match page for each newly played match.
        shots = nifs.update_shots(crowd_leagues.get("obosligaen", []), season, args.root.parent / "raw" / nifs.SHOTS_FILE)
        if shots:
            print(f"NIFS shots: {shots} new OBOS-ligaen match(es) recorded")
    except (nifs.NifsBlocked, OSError, ValueError, KeyError) as exc:
        print(f"NIFS attendance and shots skipped: {exc}")
    # The referee appointed to each match of the coming week (display only; at most one page a match
    # every 12 hours until named, then once a day).
    # Beside the data root, where pipeline.py and build_site.py read it (data/ for the default
    # root); a refresh run on another root, a test's tmp folder, never touches the real file.
    update_upcoming_referees(eliteserien_matches,
                             args.root.parent / "referees_upcoming.json",
                             fetch=upcoming_fetch)
    # Each Eliteserien club's squad and injuries from its fotmob team page, at most once a day a club
    # (display only: the squad tab). Asked for in December 2026; see docs/data.md, scraping rules.
    if not args.no_squads:
        update_squads(eliteserien_matches, args.root.parent / SQUADS_PATH.name)
    # Norsk Tipping's odds before kick-off for every newly played match of both divisions, from fotmob: one
    # request a match (measurement only, the model never reads them). Asked for in December 2026.
    played_now = [m for slug in LEAGUES if (args.root / f"{slug}_{season}_matches.json").exists()
                  for m in load_matches(args.root / f"{slug}_{season}_matches.json")]
    nt_odds = update_match_odds(played_now, args.root.parent / NORSK_TIPPING_PATH.name)
    if nt_odds:
        print(f"Norsk Tipping odds: {nt_odds} new match(es) recorded")
    if _in_ci() and not args.obos_xg:
        # Sofascore refuses GitHub's runner ranges outright, so a scheduled run
        # would ask, be told no, and ask again in half an hour -- 48 pointless
        # requests a day against a site we want to stay welcome to. Skip it and
        # let the local pull own OBOS xG; `--obos-xg` overrides when a runner
        # range does get served.
        print("OBOS xG: skipped in CI (Sofascore refuses runner IPs). "
              "Run `python -m elitetracker.refresh --obos-xg` locally.")
    else:
        try:
            obos = load_matches(args.root / f"obosligaen_{season}_matches.json")
            # Ask only about matches that were never fetched, or were fetched
            # inside the settle window and may have been revised since. A fully
            # settled season costs no request at all.
            todo = pending_obos_xg(obos)
            if todo:
                obos_added = update_obos_xg(obos, season, only=todo)
                added += obos_added
                print(f"OBOS xG: {obos_added} recorded")
            else:
                print("OBOS xG: nothing outstanding")
        except SofascoreBlocked as exc:
            # Sofascore refuses this network outright; no request shape changes
            # that. The model falls back to goals for OBOS, so not fatal.
            print(f"OBOS xG unavailable: {exc}")
        except FetchError as exc:
            print(f"OBOS xG skipped: {exc}")
    if added:
        print(f"xG: {added} new match(es) recorded")
    return 0


def _results_only(root: Path, season: int | None) -> int:
    from elitetracker import refresh_schedule

    off: set[str] = set()
    added = refresh_matches(root, season=season, fotmob_fallback=False, off_out=off, fixture_check=False)
    if added:
        return 0
    season = season or current_season(root)
    path = root / f"eliteserien_{season}_matches.json"
    matches = load_matches(path) if path.exists() else []
    return 1 if refresh_schedule.polling_due(matches, datetime.now(timezone.utc), off=off) else 2


def _squads_only(root: Path, season: int | None, now: datetime | None = None) -> int:
    """The squad pages, and in the summer the crests of the clubs new in Europe's qualifying (in the 06 and 18 UTC hours, a few at
    a time), unless another refresh (a result, an XI) is due within SQUADS_ROOM: the scheduled
    runs queue one behind the other, and these pages can wait for a later one."""
    from elitetracker import refresh_schedule

    now = now or datetime.now(timezone.utc)
    season = season or current_season(root)
    by_league = {slug: load_matches(path) if (path := root / f"{slug}_{season}_matches.json").exists() else []
                 for slug in ("eliteserien", "obosligaen")}
    qualifying = load_qualifying(root.parent / QUALIFYING_PATH.name)
    europe = [*open_kickoffs(load_europe(root.parent / EUROPE_PATH.name)), *qualifying_kickoffs(qualifying)]
    due = refresh_schedule.next_run(by_league["eliteserien"], now, obos=by_league["obosligaen"], europe=europe)
    if due - now < SQUADS_ROOM:
        print(f"squads: left for later, the next refresh is due at {due:%H:%M} UTC")
        return 0
    update_squads(by_league["eliteserien"], root.parent / SQUADS_PATH.name)
    if in_season(now) and now.hour in STALE_CHECK_HOURS:
        try:
            if crests := fetch_crests(qualifying):
                print(f"Europe: {crests} crest(s) recorded")
        except Exception as exc:                        # noqa: BLE001 - a crest never fails the run
            print(f"::warning::Europe: crests skipped: {exc!r}")
    refresh_ratings(root, now, key=pitchapi.api_key())
    if now.hour in STALE_CHECK_HOURS:
        try:                                            # the crests of clubs new in Europe's top divisions
            fetch_crests({"names": europe_view.rated_crests(root.parent), "clubs": []}, limit=RATED_CRESTS)
        except Exception as exc:                        # noqa: BLE001 - as above
            print(f"::warning::Europe: crests skipped: {exc!r}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FetchError as exc:
        raise SystemExit(f"refresh failed: {exc}")
