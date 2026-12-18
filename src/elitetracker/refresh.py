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

from elitetracker.normalize.fotmob import normalize_matches, normalize_playoff_matches
from elitetracker.normalize.matches import NormalizationError, dump
from elitetracker.pipeline import (
    NORMALIZED_DIR, UEFA_RANKS_FILE, _europe_by_rank, current_season, load_matches, obos_14th, playoff_matches,
    playoff_outcomes, playoff_tie, save_playoff_matches, save_survival_matches, survival_matches, survival_winner,
)
from elitetracker.sources import nifs, pitchapi
from elitetracker.sources.fotmob import (
    LEAGUES, MATCH_EVENTS_PATH, FetchError, fetch_matches, fetch_qualification, fetch_survival, update_match_events,
    SQUADS_PATH, update_squads, update_upcoming_referees, update_xg,
)
from elitetracker.sources.sofascore import (
    SofascoreBlocked, pending_obos_xg, update_obos_xg,
)
from elitetracker.sources.pitchapi import (
    CONFIRMED_LINEUPS_PATH, LINEUPS_PATH, MATCH_EXTRAS_PATH, update_confirmed_lineups, update_match_extras,
    update_played_lineups,
)
from elitetracker.sources.uefa import fetch_rank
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


def _result_due(kickoff: datetime, now: datetime) -> bool:
    """True when a match that has kicked off should have a result worth asking fotmob for."""
    since = now - kickoff
    if since < KICKOFF_GRACE:
        return False
    if since < STALE_AFTER:
        return True
    return now.hour in STALE_CHECK_HOURS and now.minute < 15


def _needs_refresh(slug: str, season: int, root: Path, now: datetime | None = None) -> bool:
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
    return any(not m.played and m.kickoff_utc is not None
               and _result_due(datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")), now)
               for m in matches)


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
) -> None:
    """Refetch and rewrite the match files for every requested league.

    Each league is fetched, normalized and validated in turn; a payload that
    fails validation raises :class:`SystemExit` and leaves that league's
    previous file untouched. `today` is passed through to the validator so a
    refreshed snapshot can be checked against the calendar.

    For Eliteserien, when a normalized schedule already exists and PitchAPI is
    configured (``PITCH_API_KEY``), PitchAPI is queried first and FotMob is
    only called if PitchAPI errors, misses an overdue result, or fails validation.
    """
    season = season or current_season(root)
    root = Path(root)
    now = datetime.now(timezone.utc)

    for slug in leagues or sorted(LEAGUES):
        lg = LEAGUES[slug]
        if refresh_guard and not _needs_refresh(slug, season, root):
            print(f"{lg.name} {season}: no finished matches to pick up, skipping")
            continue

        path = root / f"{slug}_{season}_matches.json"
        key = pitchapi.api_key() if (pitch_fetch is None and use_pitchapi is not False) else None
        try_pitch = (
            slug == "eliteserien"
            and path.exists()
            and (pitch_fetch is not None or (use_pitchapi is not False and fetch is fetch_matches and key is not None))
        )
        prev_played_ids: set[str] | None = None
        if try_pitch:
            try:
                existing = load_matches(path)
                prev_played_ids = {m.match_id for m in existing if m.played}
                raw_pitch = pitch_fetch(season) if pitch_fetch is not None else pitchapi.fetch_season_matches(season, key=key or "")
                overdue_fn = lambda m: (
                    m.kickoff_utc is not None
                    and _result_due(datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")), now)
                )
                updated, newly_finished, missing_overdue = pitchapi.apply_results(existing, raw_pitch, is_overdue=overdue_fn)
                missing_overdue = [m for m in missing_overdue
                                   if now - datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")) >= PITCH_FALLBACK_AFTER]
                if missing_overdue:
                    print(f"{lg.name} {season}: PitchAPI missing {len(missing_overdue)} overdue result(s), falling back to fotmob")
                else:
                    report = validate(updated, expected_teams=lg.team_count, today=today)
                    if report.ok:
                        dump(updated, path)
                        if newly_finished:
                            for m in updated:
                                if m.played and m.match_id not in prev_played_ids:
                                    print(
                                        f"  [latency] result {m.match_id} ({m.home} {m.home_goals}-{m.away_goals} {m.away}) "
                                        f"{pitchapi._elapsed_str(m, now)} via PitchAPI"
                                    )
                        played = [m for m in updated if m.played]
                        last = f", last result {max(m.date for m in played)}" if played else ""
                        print(
                            f"{lg.name} {season}: {len(updated)} matches "
                            f"({len(played)} played, {len(updated) - len(played)} upcoming){last} (via PitchAPI)"
                        )
                        continue
                    print(f"{lg.name} {season}: PitchAPI payload failed validation, falling back to fotmob")
            except (FetchError, ValueError, TypeError, json.JSONDecodeError) as exc:
                print(f"{lg.name} {season}: PitchAPI failed ({exc}), falling back to fotmob")

        matches = normalize_matches(fetch(slug, season))
        report = validate(matches, expected_teams=lg.team_count, today=today)
        if not report.ok:
            raise SystemExit(
                f"refresh failed: {lg.name} {season}: refusing to write, normalized data failed checks:\n"
                + "\n".join(f"  ERROR {error}" for error in report.errors)
            )

        dump(matches, path)
        if prev_played_ids is not None:
            for m in matches:
                if m.played and m.match_id not in prev_played_ids:
                    print(
                        f"  [latency] result {m.match_id} ({m.home} {m.home_goals}-{m.away_goals} {m.away}) "
                        f"{pitchapi._elapsed_str(m, now)} via FotMob fallback"
                    )
        played = [m for m in matches if m.played]
        last = f", last result {max(m.date for m in played)}" if played else ""
        print(
            f"{lg.name} {season}: {len(matches)} matches "
            f"({len(played)} played, {len(matches) - len(played)} upcoming){last}"
        )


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


def _in_ci() -> bool:
    return bool(os.environ.get("GITHUB_ACTIONS"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", type=int, help="default: the latest season with data")
    parser.add_argument("--root", type=Path, default=NORMALIZED_DIR)
    parser.add_argument("--force", action="store_true", help="fetch even if no matches appear to have finished")
    parser.add_argument("--obos-xg", action="store_true",
                        help="fetch OBOS xG even in CI (only useful where Sofascore serves this network)")
    args = parser.parse_args(argv)
    refresh_matches(args.root, season=args.season, refresh_guard=not args.force)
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
    except nifs.NifsBlocked as exc:
        print(f"NIFS attendance skipped: {exc}")
    except (OSError, ValueError, KeyError) as exc:
        print(f"NIFS attendance skipped: {exc}")
    # The referee appointed to each match of the coming week (display only; at most one page a match
    # every 12 hours until named, then once a day).
    # Beside the data root, where pipeline.py and build_site.py read it (data/ for the default
    # root); a refresh run on another root, a test's tmp folder, never touches the real file.
    update_upcoming_referees(eliteserien_matches,
                             args.root.parent / "referees_upcoming.json",
                             fetch=upcoming_fetch)
    # Each Eliteserien club's squad and injuries from its fotmob team page, at most once a day a club
    # (display only: the squad tab). Asked for in December 2026; see docs/data.md, scraping rules.
    update_squads(eliteserien_matches, args.root.parent / SQUADS_PATH.name)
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


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FetchError as exc:
        raise SystemExit(f"refresh failed: {exc}")
