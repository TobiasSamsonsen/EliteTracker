"""Model research: the Elo model against the bookmaker closing line, and the data
pulls a candidate model would need (closing odds, fotmob xG).

    python -m elitetracker.research odds                     # closing odds -> data/odds_closing.json
    python -m elitetracker.research xg --seasons 2020-2026   # fotmob xG, xGoT, npxG, red cards -> data/xg.json (manual backfill)
    python -m elitetracker.research referees --seasons 2020-2026  # fotmob referees, cards, fouls -> data/referees.json (manual backfill)
    python -m elitetracker.research xg-obos                  # sofascore xG for OBOS-ligaen (2023+)
    python -m elitetracker.research run --score-from 2019    # Elo, the shipped blend and the market, paired
    python -m elitetracker.research bookmakers               # today's constants and staking against the bookmakers (flattered), as JSON
    python -m elitetracker.research norsk-tipping-odds --seasons 2023-2026  # past Norsk Tipping odds (manual backfill)
    python -m elitetracker.research norsk-tipping            # the model against Norsk Tipping's logged odds
    python -m elitetracker.research market-values --season 2027 [--dry-run]  # Transfermarkt squad values
    python -m elitetracker.research europe-crests            # crests of the clubs in Europe's qualifying, without waiting for the refresh

The 2026-09 candidates (Dixon-Coles, pi-ratings, an Elo/DC blend, xG-informed
Elo) and their numbers are in PROJECT_STATUS.md; the code lives in git history.
A new candidate needs two methods, predict(home_id, away_id, on) and
observe(match), and a ~12-line chronological loop over both divisions that
scores with Scorecard.observe(..., match_id) so `paired` can compare it.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

from elitetracker.model import benchmark
from elitetracker.model.backtest import Scorecard, paired, reliability, restrict, shipped_cards
from elitetracker.pipeline import (
    NORMALIZED_DIR, box_gap_table, europe_events, load_matches, load_slices, market_values, playoff_played, prediction_shifts, red_table,
    seed_ratings, shot_count_table, shot_table, threat_table, touches_table,
)
from elitetracker.normalize.matches import on_pitch
from elitetracker.sources import fotmob, pitchapi
from elitetracker.sources.fotmob import (
    REFEREES_PATH, SHOTS_PATH, FetchError, fetch_match_referee, fetch_match_shots, fetch_match_xg,
    load_referees, load_shots, load_xg, save_referees, save_shots, save_xg,
)
from elitetracker.sources.sofascore import DEFAULT_DELAY


# ---------- data pulls -------------------------------------------------

def cmd_odds(args: argparse.Namespace) -> int:
    if args.refresh or not benchmark.CSV_PATH.exists():
        benchmark.download_csv()
    matches = [m for s in load_slices() if s.league == "eliteserien" for m in s.matches]
    joined, unmatched = benchmark.build_odds(matches)
    played = sum(1 for m in matches if m.played)
    print(f"joined {joined} of {played} played Eliteserien matches; {len(unmatched)} unmatched")
    if unmatched:
        print("  unmatched ids:", unmatched[:20])
    return 0


def cmd_xg(args: argparse.Namespace) -> int:
    """The manual, opt-in fotmob backfill (refresh only ever asks for new
    matches). Polite by the scraping rules (docs/data.md): one request at a
    time, a jittered wait of `--delay` to twice that between them (4-8 s by
    default), the file saved after every match, and a stop at the first 403 or
    429 -- asking again would only make a refusal stick. Entries that already
    hold xG on target are skipped unless --refresh (which re-reads them, e.g.
    to add npxG and red cards to older seasons: ~1,600 requests, hours)."""
    import random

    first, last = (int(part) for part in args.seasons.split("-"))
    data = load_xg()
    done = {mid for mid, values in data["matches"].items() if len(values) >= 4 and not args.refresh} | set(data["none"])
    todo = [
        m for s in load_slices() if s.league == "eliteserien" and first <= s.season <= last
        for m in s.matches if m.played and m.match_id not in done
    ]
    print(f"{len(todo)} matches to fetch ({len(data['matches'])} done, {len(data['none'])} without xG)")
    # ponytail: raw match details are not archived (230 kB each); re-scrape if
    # shot-level data is ever needed.
    for index, match in enumerate(todo[: args.limit] if args.limit else todo, 1):
        if index > 1:
            time.sleep(random.uniform(args.delay, 2 * args.delay))
        try:
            xg = fetch_match_xg(match.match_id)
        except FetchError as exc:
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                print(f"  stopping at {match.match_id}: {exc}")
                return 1
            print(f"  skipped {match.match_id}: {exc}")
            continue
        if xg is None:
            if match.match_id not in data["none"]:
                data["none"].append(match.match_id)
        else:
            data["matches"][match.match_id] = list(xg)
        save_xg(data)
        if index % 25 == 0:
            print(f"  {index}/{len(todo)} ({match.date})", flush=True)
    save_xg(data)
    print(f"done: {len(data['matches'])} with xG, {len(data['none'])} without")
    return 0


def backfill_referees(
    seasons: str = "2020-2026",
    *,
    league: str = "eliteserien",
    delay: float = 4.0,
    limit: int | None = None,
    refresh: bool = False,
    details: bool = False,
    root: Path = NORMALIZED_DIR,
    path: Path = REFEREES_PATH,
    fetch=fetch_match_referee,
    sleep=time.sleep,
) -> int:
    """Manual, opt-in polite backfill of referee, cards and fouls from FotMob.

    Follows docs/data.md scraping rules: one request at a time, jittered wait
    of ``delay`` to ``2 * delay`` seconds between requests (4-8 s by default),
    saved after every match, and stops immediately on HTTP 403 or 429.
    With ``details``, only stored matches without card minutes or penalties
    (`cards_at`, `penalties`, for the referee pages) are fetched again.
    """
    import random

    parts = [int(part) for part in seasons.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    leagues = {"eliteserien", "obosligaen"} if league == "all" else {league}
    data = load_referees(path)
    if details:
        done = set(data["none"]) | {mid for mid, entry in data["matches"].items()
                                    if "cards_at" in entry and "penalties" in entry}
    else:
        done = set() if refresh else (set(data["matches"]) | set(data["none"]))
    todo = [
        m for s in load_slices(root) if s.league in leagues and first <= s.season <= last
        for m in s.matches if m.played and m.match_id not in done
    ]
    print(f"{len(todo)} matches to fetch ({len(data['matches'])} with referee, {len(data['none'])} without)")
    for index, match in enumerate(todo[:limit] if limit else todo, 1):
        if index > 1 and delay > 0:
            sleep(random.uniform(delay, 2 * delay))
        try:
            entry = fetch(match.match_id)
        except FetchError as exc:
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                print(f"  stopping at {match.match_id}: {exc}")
                return 1
            print(f"  skipped {match.match_id}: {exc}")
            continue
        if entry is None:
            if match.match_id not in data["none"]:
                data["none"].append(match.match_id)
        else:
            data["matches"][match.match_id] = entry
            if match.match_id in data["none"]:
                data["none"].remove(match.match_id)
        save_referees(data, path)
        if index % 25 == 0:
            print(f"  {index}/{len(todo)} ({match.date})", flush=True)
    with_fouls = sum(1 for v in data["matches"].values() if v.get("fouls") is not None)
    print(f"done: {len(data['matches'])} with referee ({with_fouls} with fouls), {len(data['none'])} without")
    return 0


def cmd_referees(args: argparse.Namespace) -> int:
    """CLI handler for ``research referees``."""
    return backfill_referees(
        args.seasons,
        league=args.league,
        delay=args.delay,
        limit=args.limit,
        refresh=args.refresh,
        details=args.details,
    )


def seed_shots_from_extras(
    root: Path = NORMALIZED_DIR,
    extras_path: Path = Path("data/raw/fotmob_match_extras.json"),
    path: Path = SHOTS_PATH,
) -> int:
    """Seed `data/shots.json` from the local `fotmob_match_extras.json` dump.

    Orients each match's `side` bit by matching normalized goal counts first,
    falling back to xG-sum comparison against `xg.json` on symmetric draws or
    awarded scores. Returns the number of matches added.
    """
    if not extras_path.exists():
        return 0
    extras = json.loads(extras_path.read_text(encoding="utf-8"))
    xg_matches = load_xg(root.parent / "xg.json")["matches"]
    data = load_shots(path)
    added = 0
    for s in load_slices(root):
        if s.league != "eliteserien" or s.season < 2020:
            continue
        for m in s.matches:
            if not m.played or m.home_goals is None or m.match_id in data["matches"]:
                continue
            entry = extras.get(m.match_id)
            raw_shots = (entry or {}).get("shots") or []
            if not raw_shots:
                continue
            # Prefer goal-count orientation over xG sums (extras xG can drift
            # slightly from post-match refined xg.json).
            matches_bit = []
            for home_bit in (0, 1):
                hg = sum(1 for sh in raw_shots if sh[5] == "Goal" and ((sh[1] == home_bit) != bool(sh[4])))
                ag = sum(1 for sh in raw_shots if sh[5] == "Goal" and ((sh[1] == home_bit) == bool(sh[4])))
                if (hg, ag) == (m.home_goals, m.away_goals):
                    matches_bit.append(home_bit)
            if len(matches_bit) == 1:
                home_bit = matches_bit[0]
            else:
                xg_vals = xg_matches.get(m.match_id)
                if xg_vals and len(xg_vals) >= 2:
                    s0 = sum(float(sh[2] or 0.0) for sh in raw_shots if sh[1] == 0)
                    s1 = sum(float(sh[2] or 0.0) for sh in raw_shots if sh[1] == 1)
                    home_bit = 1 if abs(s1 - xg_vals[0]) + abs(s0 - xg_vals[1]) <= abs(s0 - xg_vals[0]) + abs(s1 - xg_vals[1]) else 0
                else:
                    home_bit = 1
            converted = [
                [int(sh[0] or 0), 0 if sh[1] == home_bit else 1, round(float(sh[2] or 0.0), 4),
                 1 if sh[5] == "Goal" else 0, 1 if sh[4] else 0]
                for sh in raw_shots
            ]
            data["matches"][m.match_id] = sorted(converted, key=lambda x: x[0])
            if m.match_id in data["none"]:
                data["none"].remove(m.match_id)
            added += 1
    if added:
        save_shots(data, path)
    return added


def backfill_shots(
    seasons: str = "2020-2026",
    *,
    delay: float = 4.0,
    limit: int | None = None,
    refresh: bool = False,
    seed_extras: bool = False,
    root: Path = NORMALIZED_DIR,
    path: Path = SHOTS_PATH,
    fetch=fetch_match_shots,
    sleep=time.sleep,
) -> int:
    """Manual, opt-in polite backfill of per-shot lists for Eliteserien."""
    import random

    if seed_extras:
        seeded = seed_shots_from_extras(root=root, path=path)
        print(f"seeded {seeded} matches from fotmob_match_extras.json", flush=True)

    parts = [int(part) for part in seasons.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    data = load_shots(path)
    done = set() if refresh else (set(data["matches"]) | set(data["none"]))
    todo = [
        m for s in load_slices(root) if s.league == "eliteserien" and first <= s.season <= last
        for m in s.matches if m.played and m.match_id not in done
    ]
    print(f"{len(todo)} matches to fetch ({len(data['matches'])} with shots, {len(data['none'])} without)", flush=True)
    for index, match in enumerate(todo[:limit] if limit else todo, 1):
        if index > 1 and delay > 0:
            sleep(random.uniform(delay, 2 * delay))
        try:
            shots = fetch(match.match_id)
        except FetchError as exc:
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                print(f"  stopping at {match.match_id}: {exc}", flush=True)
                return 1
            print(f"  skipped {match.match_id}: {exc}", flush=True)
            continue
        if shots is None:
            if match.match_id not in data["none"]:
                data["none"].append(match.match_id)
        else:
            data["matches"][match.match_id] = shots
            if match.match_id in data["none"]:
                data["none"].remove(match.match_id)
        save_shots(data, path)
        if index % 15 == 0 or index == len(todo[:limit] if limit else todo):
            print(f"  {index}/{len(todo[:limit] if limit else todo)} ({match.date})", flush=True)
    print(f"done: {len(data['matches'])} with shots, {len(data['none'])} without", flush=True)
    return 0


def cmd_shots(args: argparse.Namespace) -> int:
    """CLI handler for ``research shots``."""
    return backfill_shots(
        args.seasons,
        delay=args.delay,
        limit=args.limit,
        refresh=args.refresh,
        seed_extras=args.seed_extras,
    )


def cmd_europe_crests(args: argparse.Namespace) -> int:
    """The crests of the clubs in Europe's qualifying that have none here, all at once; `refresh` gets them a few at a time."""
    import random

    from elitetracker.sources import europe_qualifying as quali

    held = quali.load_qualifying()
    missing = len(quali.missing_crests(held))
    written = quali.fetch_crests(held, limit=None, wait=lambda: time.sleep(random.uniform(args.delay, 2 * args.delay)))
    print(f"{written} of {missing} crests written")
    return 0 if written == missing else 1


def cmd_playoffs(args: argparse.Namespace) -> int:
    """The finished seasons' play-off matches (fotmob's "Eliteserien
    Qualification", league 60) into `playoff_fixtures.json`, which `refresh`
    keeps only for the running season. The manual, opt-in backfill of the
    scraping rules: one page a season, a jittered wait of `--delay` to twice
    that between them, the file saved after every season, and a stop at the
    first 403 or 429. Seasons already stored are skipped unless --refresh."""
    import random

    from elitetracker.normalize.fotmob import normalize_playoff_matches
    from elitetracker.pipeline import playoff_matches, save_playoff_matches
    from elitetracker.sources.fotmob import fetch_qualification

    parts = [int(part) for part in args.seasons.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    stored = {str(season): matches for season, matches in playoff_matches().items()}
    todo = [season for season in range(first, last + 1) if args.refresh or str(season) not in stored]
    for index, season in enumerate(todo):
        if index:
            time.sleep(random.uniform(args.delay, 2 * args.delay))
        try:
            matches = normalize_playoff_matches(fetch_qualification(season))
        except FetchError as exc:
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                print(f"  stopping at {season}: {exc}")
                return 1
            print(f"  skipped {season}: {exc}")
            continue
        stored[str(season)] = matches
        save_playoff_matches(stored)
        print(f"  {season}: {len(matches)} matches, {sum(match['played'] for match in matches)} played", flush=True)
    return 0


def cmd_xg_obos(args: argparse.Namespace) -> int:
    """OBOS-ligaen xG from Sofascore; fotmob has no shotmap for the second division."""
    from elitetracker.sources.sofascore import (
        DEFAULT_DELAY, FIRST_XG_SEASON, SEASON_IDS, SofascoreBlocked,
        pending_obos_xg, update_obos_xg,
    )

    # "--seasons 2026" is as natural as "2023-2026"; both mean one year or many.
    parts = [int(part) for part in args.seasons.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    total = 0
    for season in range(max(first, FIRST_XG_SEASON), last + 1):
        if season not in SEASON_IDS:
            print(f"OBOS {season}: no Sofascore season id, skipped")
            continue
        matches = load_matches(NORMALIZED_DIR / f"obosligaen_{season}_matches.json")
        # Same rule as refresh: never fetched, or fetched inside the settle
        # window and possibly revised since. Check before asking, because
        # season_events() costs a request per page.
        todo = pending_obos_xg(matches)
        if not todo:
            print(f"OBOS {season}: nothing outstanding, skipped")
            continue
        newest = max(m.date for m in todo)
        print(f"OBOS {season}: {len(todo)} to fetch (newest {newest})")
        try:
            added = update_obos_xg(matches, season, delay=args.delay,
                                   only=todo, verbose=True)
        except SofascoreBlocked as exc:
            print(f"OBOS {season}: {exc}")
            return 1
        print(f"OBOS {season}: {added} match(es) recorded")
        total += added
    if not total:
        print("nothing to fetch")
    data = load_xg()
    print(f"done: {len(data['matches'])} with xG, {len(data['none'])} without")
    return 0


def cmd_market_values(args: argparse.Namespace) -> int:
    """Transfermarkt squad values for one season or a range (two pages each,
    4-8 s apart, stop at a 403/429). --dry-run prints the join and the change
    against what is stored without writing."""
    import random

    from elitetracker.sources.transfermarkt import load_values, update_values

    parts = [int(part) for part in args.season.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    for season in range(first, last + 1):
        by_league = {slug: load_matches(NORMALIZED_DIR / f"{slug}_{season}_matches.json")
                     for slug in ("eliteserien", "obosligaen")}
        if not all(by_league.values()):
            print(f"{season}: no fixture list for both divisions, skipped")
            continue
        if season > first:
            time.sleep(random.uniform(4.0, 8.0))
        stored = load_values().get(str(season), {})
        try:
            entries, unmatched = update_values(season, by_league, write=not args.dry_run)
        except FetchError as exc:
            print(f"{season}: {exc}")
            return 1
        clubs = {team for matches in by_league.values() for m in matches for team in (m.home_id, m.away_id)}
        print(f"{season}: {len(entries)} of {len(clubs)} clubs joined"
              + (f"; Transfermarkt names left over: {', '.join(unmatched)}" if unmatched else ""))
        for team_id, entry in sorted(entries.items(), key=lambda item: -item[1]["total"]):
            before = stored.get(team_id, {}).get("total")
            change = f"  (stored {before / 1e6:.2f}m)" if before else "  (new)"
            print(f"  {entry['league'][:4]} {entry['name']:<18} {entry['total'] / 1e6:7.2f}m{change}")
        if args.dry_run:
            print("  dry run: nothing written")
    return 0


# ---------- the comparison ---------------------------------------------

def _halves(card: Scorecard, dates: dict[str, str]) -> tuple[Scorecard, Scorecard]:
    """Split a card's scored matches into the earlier and later half by date."""
    ids = sorted(card.losses, key=lambda i: dates[i])
    cut = len(ids) // 2
    early, late = Scorecard(name=card.name + " early"), Scorecard(name=card.name + " late")
    for part, chunk in ((early, ids[:cut]), (late, ids[cut:])):
        for match_id in chunk:
            part.losses[match_id] = card.losses[match_id]
            part.brier_losses[match_id] = card.brier_losses[match_id]
            part.rps_losses[match_id] = card.rps_losses[match_id]
    return early, late


def market_comparison(score_from: int) -> int:
    """Elo alone, the shipped Elo + attack/defence blend and the closing line
    (de-vigged three ways), match by match, then quarter-Kelly staking on the
    shipped odds at the closing prices. Eliteserien only: the CSV has no OBOS."""
    slices = load_slices()
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings().items()}
    dates = {m.match_id: m.date for s in slices for m in s.matches}
    elo, shipped = shipped_cards(slices, seeds, score_from_season=score_from, shots=shot_table(),
                                 values=market_values(), league="eliteserien", stakes=prediction_shifts(),
                                 playoffs=playoff_played(), reds=red_table(), threat=threat_table(),
                                 counts=shot_count_table(), box_gaps=box_gap_table(), europe=europe_events(), touches=touches_table())
    matches = [m for s in slices for m in s.matches
               if s.league == "eliteserien" and int(m.date[:4]) >= score_from]
    prices = benchmark.load_prices()
    markets = benchmark.market_cards(prices, matches) if prices else {
        "proportional": benchmark.benchmark_card(benchmark.load_odds(), matches)}
    print(f"Scored from season {score_from}\n\n{elo.summary()}\n{shipped.summary()}")
    for card in markets.values():
        print(card.summary())
    pinnacle = markets["proportional"]
    print("\npaired per-match loss (negative = first is better):")
    for metric in ("log_loss", "brier", "rps"):
        print(f" {metric}")
        pairs = [(shipped, elo), (elo, pinnacle)] + [(shipped, market) for market in markets.values()]
        for card, other in pairs:
            n, mean, t = paired(card, other, metric)
            early_a, late_a = _halves(card, dates)
            early_b, late_b = _halves(other, dates)
            _, mean_early, t_early = paired(early_a, early_b, metric)
            _, mean_late, t_late = paired(late_a, late_b, metric)
            print(f"  {card.name:<22} vs {other.name:<20} n={n} d={mean:+.5f} t={t:+.2f}"
                  f"   early d={mean_early:+.5f} t={t_early:+.2f}   late d={mean_late:+.5f} t={t_late:+.2f}")
    if prices:
        order = sorted(shipped.predictions, key=lambda mid: dates[mid])
        print("\nquarter Kelly at the closing price (cap 2.5 % a bet; closing-line value needs"
              " pre-closing prices the CSV does not have):")
        for min_edge in (0.02, 0.03, 0.05):
            for card in (shipped, elo):
                k = benchmark.kelly(card, prices, order, min_edge=min_edge)
                print(f"  {card.name:<22} edge >= {min_edge:.0%}: {k['bets']} bets, hit {k['hit_rate']:.1%}, "
                      f"ROI {k['roi']:+.1%}, bankroll x{k['bankroll']:.3f}, max drawdown {k['max_drawdown']:.1%}")
    return 0


ODDS_MISSES = 10  # answers in a row without odds: fotmob has none of the matches before them either


def backfill_match_odds(matches: list, path: Path, *, delay: float = 4.0, limit: int | None = None,
                        fetch=None) -> int:
    """Norsk Tipping's odds of past matches into `odds_norsktipping.json`, newest first. By the scraping
    rules (docs/data.md): one request at a time, `delay` to twice that between them, the file saved after
    every match, a stop at the first refusal or other bookmaker's odds. fotmob answers `{}` for matches it
    has no odds of (2021 and mid-2022, checked December 2026), so ODDS_MISSES misses in a row end it too.
    Safe to run again: stored matches are not asked for. Returns the matches added."""
    import random

    fetch = fetch or fotmob.fetch_match_odds
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = sorted((m for m in matches if m.played and m.match_id not in data),
                  key=lambda m: (m.date, m.match_id), reverse=True)[:limit]
    print(f"{len(todo)} matches to ask for, {len(data)} stored", flush=True)
    added = misses = 0
    for index, match in enumerate(todo, 1):
        if index > 1 and delay:
            time.sleep(random.uniform(delay, 2 * delay))
        prices, why = None, "no odds"
        try:
            answer = fetch(match.match_id)
            if answer:
                why = "not settled on our result"
                prices = fotmob.parse_match_odds(answer, match.home_goals, match.away_goals)
        except fotmob.OddsRefused as exc:
            print(f"stopped at {match.match_id} ({match.date}): {exc}", flush=True)
            break
        except FetchError as exc:
            why = str(exc)
        if prices is None:
            misses += 1
            print(f"  {match.match_id} ({match.date}) left out: {why}", flush=True)
            if misses == ODDS_MISSES:
                print(f"stopped: {misses} matches in a row without odds", flush=True)
                break
            continue
        misses = 0
        data[match.match_id] = prices
        fotmob.save_match_odds(data, path)
        added += 1
        if added % 25 == 0:
            print(f"  {index}/{len(todo)}: {added} added, at {match.date}", flush=True)
    print(f"done: {added} added, {len(data)} stored", flush=True)
    return added


def cmd_norsk_tipping_odds(args: argparse.Namespace) -> int:
    """The manual, opt-in backfill; the refresh logs new matches on its own. Never in CI."""
    first, last = (int(part) for part in args.seasons.split("-"))
    backfill_match_odds([m for s in load_slices() if s.league == args.league and first <= s.season <= last
                         for m in s.matches], benchmark.NORSK_TIPPING_PATH, delay=args.delay, limit=args.limit)
    return 0


def cmd_norsk_tipping(args: argparse.Namespace) -> int:
    """The model against Norsk Tipping's odds before kick-off (`odds_norsktipping.json`, logged by the
    refresh), per division, and the value test's bets at those prices. Twice: today's model replayed
    walk-forward, and the odds the site had published at kick-off (`predict/locked_odds.json`), the
    record no later refit can touch."""
    slices = load_slices()
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings().items()}
    prices = benchmark.load_norsk_tipping()
    _, replayed = shipped_cards(slices, seeds, score_from_season=args.score_from, shots=shot_table(),
                                values=market_values(), stakes=prediction_shifts(), playoffs=playoff_played(),
                                reds=red_table(), threat=threat_table(),
                                 counts=shot_count_table(), box_gaps=box_gap_table(), europe=europe_events(), touches=touches_table())
    locked = json.loads(LOCKED_ODDS_PATH.read_text(encoding="utf-8")) if LOCKED_ODDS_PATH.exists() else {}
    fair = {mid: benchmark.devig(price, "power") for mid, price in prices.items()}
    for league in ("eliteserien", "obosligaen"):
        matches = sorted((m for s in slices if s.league == league and s.season >= args.score_from for m in s.matches
                          if m.played and m.match_id in prices), key=lambda m: (m.date, m.match_id))
        order = [m.match_id for m in matches]
        published = benchmark.benchmark_card({mid: (o["h"], o["d"], o["a"]) for mid, o in locked.items()}, matches,
                                             name="published at kick-off")
        for card in (restrict(replayed, set(order), "today's model, replayed"), published):
            if not card.matches:
                print(f"{league}, {card.name}: no matches with Norsk Tipping's odds yet")
                continue
            book = restrict(benchmark.benchmark_card(fair, matches), set(card.losses), "Norsk Tipping")
            _, gap, t = paired(card, book)
            bets = benchmark.kelly(card, prices, order, min_edge=MIN_EDGE)
            print(f"{league}, {card.name}: {card.matches} matches, log loss {card.log_loss:.4f} against "
                  f"Norsk Tipping's {book.log_loss:.4f} ({gap:+.4f}, t {t:+.2f})")
            if bets["bets"]:
                print(f"  bets with an edge of {MIN_EDGE:.0%} or more: {bets['bets']}, {bets['hit_rate']:.0%} won, "
                      f"flat {bets['flat_roi']:+.1%}, quarter Kelly {bets['roi']:+.1%} on stakes, "
                      f"bankroll x{bets['bankroll']:.2f}")
    return 0


VERSIONS_PATH = Path("data/model_versions.json")
LOCKED_ODDS_PATH = Path("data/predict/locked_odds.json")
# Odds that never saw the results they are scored on (`track_record`), from `market_oos.py export`.
LEAK_FREE_PATH = Path("data/leak_free_odds.json")
# The betting comparison (`bookmaker_comparison`): from 2021, the first season with a year of
# xG behind the ratings, and edges split at 15 % (PROJECT_STATUS.md, 1.13).
BETTING_FROM = 2021
# The value test backs the best edge of at least MIN_EDGE; SMALL_EDGE splits small
# edges from large. 6 % from the Norsk Tipping rule sweep (December 2026,
# `experiments/improvements/nt_strategy.py`): the one cut that held out of sample.
MIN_EDGE = 0.06
SMALL_EDGE = 0.15


def _base_rate_log_loss(card: Scorecard) -> float | None:
    """Log loss of predicting the empirical outcome shares over `card`."""
    if not card.matches:
        return None
    from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN

    outcomes = [outcome for _, outcome in card.predictions.values()]
    n = len(outcomes)
    freqs = {key: outcomes.count(key) / n for key in (HOME_WIN, DRAW, AWAY_WIN)}
    return sum(-math.log(freqs[outcome]) for outcome in outcomes) / n


def _mean_range(values: list[float], dates: list[str], draws: int = 10_000) -> tuple[float, float]:
    """The 95 % range of a mean, match days drawn whole (as `market_oos_score.interval`)."""
    import numpy as np

    days = np.unique(dates, return_inverse=True)[1]
    total, count = np.bincount(days, values), np.bincount(days)
    draw = np.random.default_rng(1).integers(0, len(count), (draws, len(count)))
    low, high = np.percentile(total[draw].sum(1) / count[draw].sum(1), [2.5, 97.5])
    return float(low), float(high)


def _against(model: Scorecard, book: Scorecard, matches: dict) -> dict | None:
    """The model against one book on the matches both priced. `chance` is the typical (geometric mean) chance given to
    what happened, exp(-log loss), a percentage a reader can take in; `gap` is the log loss it is behind (+) or ahead (-)."""
    ids = sorted(model.losses.keys() & book.losses.keys(), key=lambda mid: (matches[mid].date, mid))
    if not ids:
        return None

    def row(keep: list[str]) -> dict:
        return {"n": len(keep), **{side: round(math.exp(-math.fsum(card.losses[mid] for mid in keep) / len(keep)), 5)
                                   for side, card in (("model", model), ("book", book))}}

    gaps = [model.losses[mid] - book.losses[mid] for mid in ids]
    low, high = _mean_range(gaps, [matches[mid].date for mid in ids])
    years = sorted({int(matches[mid].date[:4]) for mid in ids})
    return {"from": years[0], "to": years[-1], "gap": round(math.fsum(gaps) / len(gaps), 5), "low": round(low, 5), "high": round(high, 5),
            "all": row(ids), "seasons": [{"season": year, **row([mid for mid in ids if int(matches[mid].date[:4]) == year])} for year in years]}


def _flat_bets(model: Scorecard, prices: dict, matches: dict, min_edge: float = 0.03) -> dict | None:
    """One unit on the model's best edge of `min_edge` or more in each match, at the book's own prices."""
    from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN

    got, dates = [], []
    for mid in sorted(model.predictions.keys() & prices.keys(), key=lambda mid: (matches[mid].date, mid)):
        odds, outcome = model.predictions[mid]
        edge, key, price = max((odds.of(key) * price - 1.0, key, price) for key, price in zip((HOME_WIN, DRAW, AWAY_WIN), prices[mid]))
        if edge >= min_edge:
            got.append(price - 1.0 if key == outcome else -1.0)
            dates.append(matches[mid].date)
    if not got:
        return None
    low, high = _mean_range(got, dates)
    return {"bets": len(got), "min_edge": min_edge, "roi": round(math.fsum(got) / len(got), 6), "low": round(low, 6), "high": round(high, 6)}


def track_record(slices: list, extremes: int = 5) -> dict | None:
    """The model against the closing odds and Norsk Tipping, for the Model view. Only from odds that never saw the result:
    each season's constants refitted on the seasons before it (`experiments/improvements/market_oos.py export`), and the
    odds as they stood at kick-off. Never a replay of the shipped constants, which were fitted on these seasons."""
    if not LEAK_FREE_PATH.exists():
        return None
    data = json.loads(LEAK_FREE_PATH.read_text(encoding="utf-8"))
    # Odds are settled on the pitch, so an awarded match counts as it was played.
    games = {lg: [p for s in slices if s.league == lg for m in s.matches if m.played and (p := on_pitch(m))]
             for lg in ("eliteserien", "obosligaen")}
    matches = {m.match_id: m for played in games.values() for m in played}
    prices, tipping = benchmark.load_prices(), benchmark.load_norsk_tipping()
    fair = {"close": {mid: benchmark.devig(p, "power") for mid, p in prices.items()},
            "norsk_tipping": {mid: benchmark.devig(p, "power") for mid, p in tipping.items()}}
    model = {lg: benchmark.benchmark_card(data["odds"], played, "model") for lg, played in games.items()}
    close = benchmark.benchmark_card(fair["close"], games["eliteserien"])
    tables, bets = [], []
    for book, raw, lg in (("close", prices, "eliteserien"), ("norsk_tipping", tipping, "eliteserien"), ("norsk_tipping", tipping, "obosligaen")):
        if table := _against(model[lg], benchmark.benchmark_card(fair[book], games[lg]), matches):
            tables.append({"book": book, "league": lg, **table})
        if staked := _flat_bets(model[lg], raw, matches):
            bets.append({"book": book, "league": lg, **staked})
    ids = model["eliteserien"].losses.keys() & close.losses.keys()
    if not ids:
        return None

    def row(mid: str) -> dict:
        match, (odds, outcome) = matches[mid], model["eliteserien"].predictions[mid]
        return {"match_id": mid, "season": int(match.date[:4]), "date": match.date, "home": match.home, "away": match.away,
                "home_goals": match.home_goals, "away_goals": match.away_goals,
                "model": round(odds.of(outcome), 4), "close": round(close.predictions[mid][0].of(outcome), 4)}

    lost = model["eliteserien"].losses
    order = sorted(ids, key=lambda mid: (lost[mid] - close.losses[mid], mid))      # the model's best against the close first
    # As the site had it: priced from the commit before each kick-off, then the odds it logs itself.
    logged = json.loads(LOCKED_ODDS_PATH.read_text(encoding="utf-8")) if LOCKED_ODDS_PATH.exists() else {}
    stood = {**{mid: (o["h"], o["d"], o["a"]) for mid, o in logged.items()}, **data.get("published", {})}
    everything = list(matches.values())
    published = _against(benchmark.benchmark_card(stood, everything), benchmark.benchmark_card(fair["norsk_tipping"], everything), matches)
    if published:
        since = min(matches[mid].date for mid in stood if mid in matches and mid in tipping)
        published = {"since": since, "low": published["low"], "high": published["high"], **published["all"]}
    return {
        "version": data["version"], "tables": tables, "bets": bets, "published": published,
        "better": [row(mid) for mid in order[:extremes]], "worse": [row(mid) for mid in order[::-1][:extremes]],
        "misses": [row(mid) for mid in sorted(ids, key=lambda mid: (-lost[mid], mid))[:extremes]],
    }


def _priced_matches(shipped: Scorecard, slices: list, shots: dict, prices: dict) -> set[str]:
    """Eliteserien matches from BETTING_FROM with xG and closing odds, once ratings have a full prior season
    of xG behind them."""
    return {m.match_id for s in slices if s.league == "eliteserien" for m in s.matches
            if int(m.date[:4]) >= BETTING_FROM and m.match_id in shipped.losses and m.match_id in shots
            and m.match_id in prices}


def _public_versions(history: dict) -> dict:
    """The version history without its closing-odds figures, for the public file."""
    def keep(row: dict) -> dict:
        return {key: value for key, value in row.items() if "market" not in key and "priced" not in key}

    return {**keep(history), "versions": [keep(row) for row in history["versions"]]}


def bookmaker_comparison(root=NORMALIZED_DIR) -> dict | None:
    """Today's constants against the bookmakers, for research only (`research bookmakers`): scores against the closing
    line and quarter-Kelly staking at the closing odds and at Norsk Tipping's. The constants were fitted on these
    seasons, so every figure flatters the model; what holds without that is `track_record`, which the site shows."""
    slices = load_slices(root)
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings(root).items()}
    shots = shot_table(root)
    _, shipped = shipped_cards(slices, seeds, score_from_season=BETTING_FROM, shots=shots, values=market_values(root),
                               stakes=prediction_shifts(root), playoffs=playoff_played(root), reds=red_table(root),
                               threat=threat_table(root),
                                 counts=shot_count_table(root), box_gaps=box_gap_table(root), europe=europe_events(root), touches=touches_table(root))
    dates = {m.match_id: m.date for s in slices for m in s.matches}
    es = [m for s in slices for m in s.matches if s.league == "eliteserien" and int(m.date[:4]) >= BETTING_FROM]
    prices = benchmark.load_prices()
    with_xg = _priced_matches(shipped, slices, shots, prices)
    if not with_xg:
        return None
    markets = benchmark.market_cards(prices, es)
    model_es = restrict(shipped, with_xg, "model")

    def scores(card: Scorecard) -> dict:
        return {"n": card.matches, "log_loss": round(card.log_loss, 5), "brier": round(card.brier, 5),
                "rps": round(card.rps, 5), "calibration": round(card.calibration_error(), 4)}

    market = {"model": scores(model_es)}
    for method, card in markets.items():
        market[method] = {**scores(restrict(card, with_xg)), "paired_t": round(paired(model_es, card)[2], 2)}
    # Matches on one date in id order: a set iterates in hash order, which
    # differs run to run and moved the bankroll's drawdown with it.
    bet_order = sorted(with_xg, key=lambda mid: (dates[mid], mid))

    def staking(book_prices: dict) -> dict:
        def run(**edges) -> dict:
            return {key: (round(value, 4) if isinstance(value, float) else value)
                    for key, value in benchmark.kelly(model_es, book_prices, bet_order, **edges).items()}
        # Edges of 6-15 % against the rest.
        return {**run(min_edge=MIN_EDGE), "min_edge": MIN_EDGE,
                "bands": {"small": run(min_edge=MIN_EDGE, max_edge=SMALL_EDGE), "large": run(min_edge=SMALL_EDGE)}}

    kelly = {**staking(prices), "first_season": BETTING_FROM}
    books = benchmark.load_books()
    if books:
        # The market average is no single tradable price: say how much of the pool it is.
        kelly["pinnacle_share"] = round(sum(books.get(mid) == "PSC" for mid in bet_order) / len(bet_order), 4)
    # The same bets at Norsk Tipping's prices: the close recut to the shape
    # its own prices take against Pinnacle's on the matches both priced.
    shape = benchmark.norsk_tipping_shape(benchmark.load_norsk_tipping(), prices, books)
    norsk_tipping = {
        "n": shape["n"], "margin": round(shape["margin"], 4), "pinnacle_margin": round(shape["pinnacle_margin"], 4),
        **staking(benchmark.reprice({mid: prices[mid] for mid in bet_order}, shape["fit"])),
    } if shape else None
    return {"market": market, "kelly": kelly, "norsk_tipping": norsk_tipping}


def cmd_bookmakers(args: argparse.Namespace) -> int:
    print(json.dumps(bookmaker_comparison(), ensure_ascii=False, indent=1))
    return 0


def calibration_payload(score_from: int = 2016, root=NORMALIZED_DIR) -> dict:
    """The Model view's accuracy & calibration (`calibration.json`): ratings
    warm up from 2015 walk-forward, and reliability, scores, scorelines and
    the comparison with Elo alone are all evaluated on the xG seasons (matches with xG:
    Eliteserien from 2020, OBOS-ligaen from 2023)."""
    from elitetracker.model.elo import MODEL_VERSION

    slices = load_slices(root)
    seeds = {team_id: seed.rating for team_id, seed in seed_ratings(root).items()}
    scorelines: dict[tuple[int, int], list[float]] = {}
    shots = shot_table(root)
    scoreline_ids = set(shots) if shots else None
    elo, shipped = shipped_cards(slices, seeds, score_from_season=score_from, shots=shots, values=market_values(root),
                                 scorelines=scorelines, scoreline_ids=scoreline_ids, stakes=prediction_shifts(root),
                                 playoffs=playoff_played(root), reds=red_table(root),
                                 threat=threat_table(root),
                                 counts=shot_count_table(root), box_gaps=box_gap_table(root), europe=europe_events(root), touches=touches_table(root))
    dates = {m.match_id: m.date for s in slices for m in s.matches}
    league = {m.match_id: s.league for s in slices for m in s.matches}
    xg_ids = {mid for mid in shipped.losses if mid in shots}
    shipped_xg = restrict(shipped, xg_ids, "model") if xg_ids else shipped

    def scores(card: Scorecard) -> dict:
        base = _base_rate_log_loss(card)
        out = {"n": card.matches, "log_loss": round(card.log_loss, 5), "brier": round(card.brier, 5),
               "rps": round(card.rps, 5), "calibration": round(card.calibration_error(), 4)}
        if base is not None and not math.isnan(base):
            out["base_rate_log_loss"] = round(base, 5)
        return out

    # The blend beside Elo alone, on Eliteserien's xG matches from BETTING_FROM that also have
    # closing odds: the matches `bookmaker_comparison` scores. Its figures flatter the model,
    # so the public file has only `track_record` about the bookmakers.
    with_xg = _priced_matches(shipped, slices, shots, benchmark.load_prices())
    against_elo = {
        "model": scores(restrict(shipped, with_xg, "model")), "elo": scores(restrict(elo, with_xg, "elo")),
        "first_season": min(int(dates[mid][:4]) for mid in with_xg),
    } if with_xg else None
    first_seasons = {
        lg: min(int(dates[mid][:4]) for mid in shipped_xg.losses if league[mid] == lg)
        for lg in ("eliteserien", "obosligaen")
        if any(league[mid] == lg for mid in shipped_xg.losses)
    }
    return {
        "version": MODEL_VERSION,
        "xg_only": bool(xg_ids),
        "first_season": min((int(dates[mid][:4]) for mid in shipped_xg.losses), default=score_from),
        "first_seasons": first_seasons,
        "last_season": max((int(dates[mid][:4]) for mid in shipped_xg.losses), default=score_from),
        "scores": {
            "all": scores(shipped_xg),
            **{lg: scores(restrict(shipped_xg, {m for m in shipped_xg.losses if league[m] == lg}))
               for lg in ("eliteserien", "obosligaen")},
        },
        # 5 % bins: the view draws a 95 % interval on each, so narrow bins stay readable.
        "reliability": reliability(shipped_xg, bins=20),
        # Per scoreline (4 = 4 or more): the share of matches the model gave it
        # on average against the share that ended that way.
        "scorelines": [
            {"home": i, "away": j, "predicted": round(chance / shipped_xg.matches, 5),
             "observed": round(count / shipped_xg.matches, 5)}
            for (i, j), (chance, count) in sorted(scorelines.items())
        ] if shipped_xg.matches else [],
        "against_elo": against_elo,
        "track_record": track_record(slices),
        # Every model version's odds on the same matches, from each release's own
        # code (experiments/improvements/version_history.py, rerun per release).
        "versions": _public_versions(json.loads(VERSIONS_PATH.read_text(encoding="utf-8"))) if VERSIONS_PATH.exists() else None,
    }


def backfill_pitchapi(
    seasons: str = "2025-2026",
    *,
    delay: float = 0.05,
    limit: int | None = None,
    refresh: bool = False,
    root: Path = NORMALIZED_DIR,
    extras_path: Path = pitchapi.MATCH_EXTRAS_PATH,
    lineups_path: Path = pitchapi.LINEUPS_PATH,
    key: str | None = None,
    lineups_only: bool = False,
) -> int:
    """Manual backfill of Tier 1 (match_extras.json) and Tier 2 (lineups.json) from PitchAPI.

    Never overwrites existing xg.json, shots.json, red_cards.json, or referees.json.
    """
    resolved_key = key or pitchapi.api_key()
    if not resolved_key:
        print("PITCH_API_KEY is not set; nothing fetched.")
        return 1

    parts = [int(part) for part in seasons.split("-")]
    first, last = (parts[0], parts[0]) if len(parts) == 1 else parts
    extras_data = pitchapi.load_match_extras(extras_path)
    lineups_data = pitchapi.load_lineups(lineups_path)

    fetched = 0
    for s in load_slices(root):
        if s.league != "eliteserien" or not (first <= s.season <= last):
            continue
        try:
            p_matches = pitchapi.fetch_season_matches(s.season, key=resolved_key)
        except pitchapi.PitchAPIError as exc:
            print(f"  season {s.season} skipped: {exc}")
            if exc.status in (401, 429) and exc.code == "DAILY_QUOTA_EXCEEDED":
                break
            continue

        idx = pitchapi.match_index(p_matches)
        s_idx = {(pitchapi._stem(h), pitchapi._stem(a)): pm for (h, a), pm in idx.items()}
        todo = []
        for m in s.matches:
            if not m.played:
                continue
            pm = pitchapi.find_pitch_match(m, idx, s_idx)
            if pm is None or (pm.get("status") or "").lower() not in ("finished", "awarded"):
                continue
            has_both = m.match_id in extras_data["matches"] and m.match_id in lineups_data["matches"]
            if lineups_only:
                if not refresh and (lineups_data["matches"].get(m.match_id) or {}).get("v") == pitchapi.LINEUPS_FORMAT:
                    continue
            elif not refresh and has_both:
                continue
            todo.append((m, pm))

        print(f"Eliteserien {s.season}: {len(todo)} matches to fetch", flush=True)
        for m, pm in todo:
            if limit is not None and fetched >= limit:
                break
            try:
                bundle = pitchapi.fetch_match_bundle(
                    pm["id"],
                    key=resolved_key,
                    include_core=False,
                    include_extras=not lineups_only,
                    include_lineups=True,
                )
            except pitchapi.PitchAPIError as exc:
                print(f"  stopping/skipping {m.match_id}: {exc}")
                if exc.status == 401 or exc.code == "DAILY_QUOTA_EXCEEDED":
                    pitchapi.save_match_extras(extras_data, extras_path)
                    pitchapi.save_lineups(lineups_data, lineups_path)
                    return 1
                continue

            home_tid = str((pm.get("home_team") or {}).get("id") or "")
            ex_entry = None if lineups_only else pitchapi.parse_match_extras(
                home_tid,
                shots_data=bundle.get("shots"),
                stats_data=bundle.get("stats"),
                momentum_data=bundle.get("momentum"),
                advanced_data=bundle.get("advanced"),
            )
            if ex_entry is not None:
                extras_data["matches"][m.match_id] = ex_entry
                if m.match_id in extras_data["none"]:
                    extras_data["none"].remove(m.match_id)

            lin_entry = pitchapi.parse_lineups(
                bundle.get("lineups"),
                bundle.get("players"),
                bundle.get("advanced_players"),
                bundle.get("events"),
            )
            if lin_entry is not None:
                lineups_data["matches"][m.match_id] = lin_entry
                if m.match_id in lineups_data["none"]:
                    lineups_data["none"].remove(m.match_id)

            fetched += 1
            if fetched % 10 == 0:
                pitchapi.save_match_extras(extras_data, extras_path)
                pitchapi.save_lineups(lineups_data, lineups_path)
                print(f"  {fetched} fetched ({m.date})", flush=True)
            if delay > 0:
                time.sleep(delay)
        if limit is not None and fetched >= limit:
            break

    pitchapi.save_match_extras(extras_data, extras_path)
    pitchapi.save_lineups(lineups_data, lineups_path)
    print(
        f"done: {len(extras_data['matches'])} match_extras, "
        f"{len(lineups_data['matches'])} lineups ({fetched} fetched)"
    )
    return 0


def cmd_pitchapi(args: argparse.Namespace) -> int:
    return backfill_pitchapi(
        args.seasons,
        delay=args.delay,
        limit=args.limit,
        refresh=args.refresh,
        lineups_only=args.lineups_only,
    )


def cmd_pitchapi_players(args: argparse.Namespace) -> int:
    key = pitchapi.api_key()
    if not key:
        print("PITCH_API_KEY is not set; nothing fetched.")
        return 1
    added = pitchapi.update_player_info(key=key, delay=args.delay, limit=args.limit)
    print(f"done: {added} players added to {pitchapi.PLAYER_INFO_PATH}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    return market_comparison(args.score_from)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    odds = sub.add_parser("odds"); odds.add_argument("--refresh", action="store_true"); odds.set_defaults(func=cmd_odds)
    xg = sub.add_parser("xg"); xg.add_argument("--seasons", default="2020-2026"); xg.add_argument("--delay", type=float, default=4.0)
    xg.add_argument("--limit", type=int); xg.add_argument("--refresh", action="store_true", help="refetch matches already stored")
    xg.set_defaults(func=cmd_xg)
    refs = sub.add_parser("referees"); refs.add_argument("--seasons", default="2020-2026")
    refs.add_argument("--league", default="eliteserien", choices=["eliteserien", "obosligaen", "all"])
    refs.add_argument("--delay", type=float, default=4.0); refs.add_argument("--limit", type=int)
    refs.add_argument("--refresh", action="store_true", help="refetch matches already stored")
    refs.add_argument("--details", action="store_true",
                      help="refetch stored matches missing card minutes or penalties (the referee pages)")
    refs.set_defaults(func=cmd_referees)
    shots_cmd = sub.add_parser("shots"); shots_cmd.add_argument("--seasons", default="2020-2026")
    shots_cmd.add_argument("--delay", type=float, default=4.0); shots_cmd.add_argument("--limit", type=int)
    shots_cmd.add_argument("--refresh", action="store_true", help="refetch matches already stored")
    shots_cmd.add_argument("--seed-extras", action="store_true", help="seed from data/raw/fotmob_match_extras.json first")
    shots_cmd.set_defaults(func=cmd_shots)
    obos = sub.add_parser("xg-obos"); obos.add_argument("--seasons", default="2023-2026")
    obos.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    obos.set_defaults(func=cmd_xg_obos)
    crests = sub.add_parser("europe-crests", help="the crests of the clubs in Europe's qualifying (manual, once a summer)")
    crests.add_argument("--delay", type=float, default=4.0); crests.set_defaults(func=cmd_europe_crests)
    playoffs = sub.add_parser("playoffs"); playoffs.add_argument("--seasons", default="2015-2025")
    playoffs.add_argument("--delay", type=float, default=4.0); playoffs.add_argument("--refresh", action="store_true")
    playoffs.set_defaults(func=cmd_playoffs)
    run = sub.add_parser("run"); run.add_argument("--score-from", type=int, default=2022); run.set_defaults(func=cmd_run)
    sub.add_parser("bookmakers", help="today's constants and staking against the bookmakers (flattered), as JSON").set_defaults(func=cmd_bookmakers)
    nt = sub.add_parser("norsk-tipping", help="the model against Norsk Tipping's logged odds")
    nt.add_argument("--score-from", type=int, default=BETTING_FROM); nt.set_defaults(func=cmd_norsk_tipping)
    nto = sub.add_parser("norsk-tipping-odds", help="Norsk Tipping's odds of past matches (manual backfill)")
    nto.add_argument("--seasons", default="2023-2026")
    nto.add_argument("--league", default="eliteserien", choices=["eliteserien", "obosligaen"])
    nto.add_argument("--delay", type=float, default=4.0); nto.add_argument("--limit", type=int)
    nto.set_defaults(func=cmd_norsk_tipping_odds)
    values = sub.add_parser("market-values"); values.add_argument("--season", required=True, help="YYYY or YYYY-YYYY")
    values.add_argument("--dry-run", action="store_true"); values.set_defaults(func=cmd_market_values)
    pa = sub.add_parser("pitchapi"); pa.add_argument("--seasons", default="2025-2026")
    pa.add_argument("--delay", type=float, default=0.05); pa.add_argument("--limit", type=int)
    pa.add_argument("--refresh", action="store_true", help="refetch matches already stored")
    pa.add_argument("--lineups-only", action="store_true", help="refetch only lineups lacking the format-2 enrichment")
    pa.set_defaults(func=cmd_pitchapi)
    pp = sub.add_parser("pitchapi-players", help="nationality and short name of every lineup player")
    pp.add_argument("--delay", type=float, default=0.05); pp.add_argument("--limit", type=int)
    pp.set_defaults(func=cmd_pitchapi_players)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
