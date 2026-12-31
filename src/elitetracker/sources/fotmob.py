"""Fetch match schedules from fotmob.

fotmob is a Next.js app: the page HTML embeds the fully-rendered page data in a
``<script id="__NEXT_DATA__">`` tag, so no browser or API key is needed. We
extract only the slice we care about and keep a copy in ``data/raw/``, which
keeps the stored artifacts small and readable.

This replaces the parse.bot scraper used for the first Eliteserien fetch; that
scraper was deleted upstream and now 404s for every tournament.

Driven by `refresh`, which fetches both divisions in one command.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

RAW_DIR = Path("data/raw")
XG_PATH = Path("data/xg.json")
REFEREES_PATH = Path("data/referees.json")
RED_CARDS_PATH = Path("data/red_cards.json")
SHOTS_PATH = Path("data/shots.json")
BOX_TOUCHES_PATH = Path("data/box_touches.json")

# fotmob serves the SPA shell to unknown clients; a browser UA gets the real page.
_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

_NEXT_DATA = re.compile(
    r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL
)

_TIMEOUT_SECONDS = 30


class FetchError(RuntimeError):
    """A remote fetch failed or returned something we cannot use."""


@dataclass(frozen=True)
class League:
    slug: str  # our identifier, used in filenames
    name: str  # human-readable
    fotmob_id: int
    fotmob_path: str  # the slug fotmob uses in its own URLs
    team_count: int


LEAGUES: dict[str, League] = {
    "eliteserien": League("eliteserien", "Eliteserien", 59, "eliteserien", 16),
    "obosligaen": League("obosligaen", "OBOS-ligaen", 203, "1-divisjon", 16),
}


# The play-offs after the season (fotmob's "Eliteserien Qualification"):
# OBOS-ligaen's ladder and its winner's tie with Eliteserien's 14th. Not in
# LEAGUES: it has no round robin, and `refresh` asks for it only while it is on.
QUALIFICATION = League("qualification", "Eliteserien qualification", 60, "eliteserien-qualification", 0)


def fetch_qualification(season: int) -> list[dict[str, Any]]:
    """The season's play-off matches as fotmob lists them (none yet: empty)."""
    url = _url(QUALIFICATION, "matches", season)
    props = _page_props(_download(url), url)
    _assert_season(props, season, url)
    matches = props.get("fixtures", {}).get("allMatches") or []
    if not isinstance(matches, list):
        raise FetchError(f"{url}: play-off matches are not a list")
    return matches


# OBOS-ligaen's 14th plays a two-legged tie against the tier below (fotmob's
# "OBOS-ligaen Qualification"): a semi-final and a final between third-tier clubs,
# and the final against the 14th. It lists the fixtures only on the fixtures tab,
# by date, and asks for it only while the tie is on (`refresh_survival`).
SURVIVAL = League("survival", "OBOS-ligaen qualification", 9754, "obos-ligaen-qualification", 0)


def fetch_survival(season: int) -> list[dict[str, Any]]:
    """The season's survival-tie matches as fotmob lists them (none yet: empty)."""
    url = f"{_url(SURVIVAL, 'fixtures', season)}&group=by-date"
    props = _page_props(_download(url), url)
    _assert_season(props, season, url)
    matches = props.get("fixtures", {}).get("allMatches") or []
    if not isinstance(matches, list):
        raise FetchError(f"{url}: survival-tie matches are not a list")
    return matches


def league(slug: str) -> League:
    try:
        return LEAGUES[slug]
    except KeyError:
        raise FetchError(f"unknown league {slug!r}; known: {sorted(LEAGUES)}") from None


def _url(lg: League, tab: str, season: int) -> str:
    return f"https://www.fotmob.com/leagues/{lg.fotmob_id}/{tab}/{lg.fotmob_path}?season={season}"


def _download(url: str) -> str:
    return download_bytes(url).decode("utf-8")


def download_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise FetchError(f"{url} returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"{url} unreachable: {exc.reason}") from exc


def _page_props(html: str, url: str) -> dict[str, Any]:
    match = _NEXT_DATA.search(html)
    if match is None:
        raise FetchError(f"{url}: no __NEXT_DATA__ block -- fotmob's page layout may have changed")
    try:
        return json.loads(match.group(1))["props"]["pageProps"]
    except (json.JSONDecodeError, KeyError) as exc:
        raise FetchError(f"{url}: unexpected __NEXT_DATA__ shape ({exc})") from exc


def _assert_season(props: dict[str, Any], season: int, url: str) -> None:
    """fotmob silently falls back to the current season for bad season params."""
    served = props.get("details", {}).get("selectedSeason")
    if served is not None and str(served) != str(season):
        raise FetchError(f"{url}: asked for season {season} but fotmob served {served!r}")


def fetch_matches_payload(lg: League, season: int) -> list[dict[str, Any]]:
    url = _url(lg, "matches", season)
    props = _page_props(_download(url), url)
    _assert_season(props, season, url)
    matches = props.get("fixtures", {}).get("allMatches")
    if not matches:
        raise FetchError(f"{url}: no matches in payload")
    return matches


def _validate_matches(payload: Any, lg: League) -> None:
    expected = lg.team_count * (lg.team_count - 1)
    if not isinstance(payload, list):
        raise FetchError("match payload is not a list")
    # Abandoned fixtures are listed alongside their replay, so count only the
    # ones that are actually part of the schedule.
    live = [m for m in payload if not (m.get("status") or {}).get("cancelled")]
    if len(live) != expected:
        raise FetchError(
            f"expected {expected} matches for {lg.name}, got {len(live)}"
            + (f" ({len(payload) - len(live)} cancelled)" if len(payload) != len(live) else "")
        )


def fetch_matches(slug: str, season: int, *, cache_dir: Path = RAW_DIR) -> list[dict[str, Any]]:
    """Download, validate and archive one league season's fixture list."""
    lg = league(slug)
    payload = fetch_matches_payload(lg, season)
    _validate_matches(payload, lg)
    path = cache_dir / f"fotmob_{lg.slug}_{season}_matches.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def parse_match_details(data: dict[str, Any]) -> tuple[float, ...] | None:
    """(home_xg, away_xg, home_xgot, away_xgot, home_npxg, away_npxg,
    red_minute) from one match-details payload, or None without shot data.

    The last three ride on the same response (IMPROVEMENTS 2.1): xG without
    penalties (a penalty is ~0.79 xG) and the minute of the first red card in
    the match, 90 when there was none. The model reads npxG to weight penalty
    xG (`elo.model_xg`, elo-v19.0); the red cards it reads are
    `parse_match_reds`'s, with their side.
    """
    content = data.get("content") or {}
    shots = (content.get("shotmap") or {}).get("shots") or []
    if not shots:
        return None
    home_team = str((data.get("general") or {}).get("homeTeam", {}).get("id"))

    def is_home(shot: dict[str, Any]) -> bool:
        return bool(shot["isHome"]) if shot.get("isHome") is not None else str(shot.get("teamId")) == home_team

    def total(key: str, home: bool, penalties: bool = True) -> float:
        return round(sum(shot.get(key) or 0.0 for shot in shots
                         if is_home(shot) == home and (penalties or shot.get("situation") != "Penalty")), 3)

    events = ((content.get("matchFacts") or {}).get("events") or {}).get("events") or []
    reds = [event["time"] for event in events
            if event.get("type") == "Card" and event.get("card") in ("Red", "YellowRed")
            and isinstance(event.get("time"), (int, float))]
    return (
        total("expectedGoals", True), total("expectedGoals", False),
        total("expectedGoalsOnTarget", True), total("expectedGoalsOnTarget", False),
        total("expectedGoals", True, penalties=False), total("expectedGoals", False, penalties=False),
        min(reds) if reds else 90,
    )


def parse_match_reds(data: dict[str, Any]) -> list[list[int]] | None:
    """Every red card (a second yellow too) in one match-details payload as
    `[minute, side]`, side 0 the home side's, in match order: [] without one,
    None when the payload has no match events to tell (the model's man
    advantage in the goals model, `attack_defence.man_advantage`, elo-v19.0)."""
    content = data.get("content") or {}
    events = ((content.get("matchFacts") or {}).get("events") or {}).get("events")
    if not events:
        return None
    home_team = str((data.get("general") or {}).get("homeTeam", {}).get("id"))
    reds = []
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "Card" or event.get("card") not in ("Red", "YellowRed"):
            continue
        if not isinstance(event.get("time"), (int, float)):
            continue
        home = bool(event["isHome"]) if event.get("isHome") is not None else str(event.get("teamId")) == home_team
        reds.append([int(event["time"]), 0 if home else 1])
    return reds


def load_red_cards(path: Path = RED_CARDS_PATH) -> dict[str, list[list[int]]]:
    """match_id -> its red cards `[minute, side]` (side 0 home), for the
    matches with one; a match not listed had none or is not known."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_red_cards(data: dict[str, list[list[int]]], path: Path = RED_CARDS_PATH) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(temp, path)


def parse_match_shots(data: dict[str, Any]) -> list[list[Any]] | None:
    """Every shot in one match-details payload as `[minute, side, xg, goal, own_goal]`
    (side 0 home, 1 away), stably sorted by minute so within-minute stoppage order is
    preserved; None when the payload has no shotmap."""
    content = data.get("content") or {}
    shots = (content.get("shotmap") or {}).get("shots") or []
    if not shots:
        return None
    home_team = str((data.get("general") or {}).get("homeTeam", {}).get("id"))
    out: list[list[Any]] = []
    for shot in shots:
        if not isinstance(shot, dict):
            continue
        home = bool(shot["isHome"]) if shot.get("isHome") is not None else str(shot.get("teamId")) == home_team
        out.append([
            int(shot.get("min") or 0),
            0 if home else 1,
            round(float(shot.get("expectedGoals") or 0.0), 4),
            1 if shot.get("eventType") == "Goal" else 0,
            1 if shot.get("isOwnGoal") else 0,
        ])
    return sorted(out, key=lambda s: s[0]) if out else None


def fetch_match_shots(match_id: str) -> list[list[Any]] | None:
    """Per-shot list for one match, parsed by `parse_match_shots`."""
    return parse_match_shots(fetch_match_payload(match_id))


def load_shots(path: Path = SHOTS_PATH) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_shots(data: dict[str, Any], path: Path = SHOTS_PATH) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(temp, path)


def fetch_match_payload(match_id: str) -> dict[str, Any]:
    """One match's details: the public match page's embedded data (`__NEXT_DATA__` pageProps), which
    carries the same `general`, `header` and `content` the parsers read (shotmap, events, infoBox,
    stats). The `api/data/matchDetails` endpoint this used to call answers HTTP 401 to every client
    since early December 2026 (checked from a laptop, a phone on mobile data and a GitHub runner),
    while the page is served as before. One request per match, as before."""
    url = f"https://www.fotmob.com/match/{match_id}"
    return _page_props(_download(url), url)


def fetch_match_xg(match_id: str) -> tuple[float, ...] | None:
    """The match-details endpoint, parsed by `parse_match_details`: one
    request per match, as `refresh` has always made.

    fotmob carries per-shot xG and xG-on-target for Eliteserien from 2020;
    OBOS-ligaen and earlier seasons have no shotmap and return None.
    """
    return parse_match_details(fetch_match_payload(match_id))


def _stat_pair(value: Any) -> list[int] | None:
    """Parse a [home, away] stat pair into ints, or None when unusable."""
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    out = []
    for item in value[:2]:
        if isinstance(item, bool):
            return None
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            return None
    return out


def parse_box_touches(data: dict[str, Any]) -> list[int] | None:
    """Each side's touches in the opponents' box from a match page's statistics, or None."""
    content = data.get("content") or {}
    for group in (((content.get("stats") or {}).get("Periods") or {}).get("All") or {}).get("stats") or []:
        for item in group.get("stats") or []:
            if item.get("key") == "touches_opp_box" and (pair := _stat_pair(item.get("stats"))):
                return pair
    return None


def _parse_attendance(info: dict[str, Any]) -> int | None:
    """Parse match attendance (sold tickets / announced crowd) from FotMob's infoBox."""
    raw = info.get("Attendance")
    if isinstance(raw, dict):
        raw = raw.get("value") if raw.get("value") is not None else raw.get("text")
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = int(raw)
        return val if val > 0 else None
    digits = str(raw).replace(",", "").replace(" ", "").replace("\u00a0", "").strip()
    if digits.isdigit():
        val = int(digits)
        return val if val > 0 else None
    return None


def parse_match_referee(data: dict[str, Any]) -> dict[str, Any] | None:
    """Extract referee, card counts and fouls from one matchDetails payload.

    Returns ``{"referee": name, "yellow": [h, a], "red": [h, a], "fouls": [h, a] | None}``
    or ``None`` when no referee is named. Cards prefer the match stats table
    where present and fall back to card events (for OBOS-ligaen and older
    Eliteserien seasons where ``stats`` is empty).
    """
    content = data.get("content") or {}
    facts = content.get("matchFacts") or {}
    info = facts.get("infoBox") or {}
    raw_ref = info.get("Referee")
    name = raw_ref.get("text") if isinstance(raw_ref, dict) else raw_ref
    name = str(name).strip() if name is not None else ""
    if not name:
        return None

    stats_groups = (((content.get("stats") or {}).get("Periods") or {}).get("All") or {}).get("stats") or []
    found_stats: dict[str, list[int]] = {}
    for group in stats_groups:
        if not isinstance(group, dict):
            continue
        for item in group.get("stats") or []:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if key in ("fouls", "yellow_cards", "red_cards") and key not in found_stats:
                pair = _stat_pair(item.get("stats"))
                if pair is not None:
                    found_stats[key] = pair

    home_team = str((data.get("general") or {}).get("homeTeam", {}).get("id"))
    events = ((facts.get("events") or {}).get("events")) or []
    ev_yellow = [0, 0]
    ev_red = [0, 0]
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "Card":
            continue
        is_home = bool(event["isHome"]) if event.get("isHome") is not None else str(event.get("teamId")) == home_team
        side = 0 if is_home else 1
        card = event.get("card")
        if card == "Yellow":
            ev_yellow[side] += 1
        elif card in ("Red", "YellowRed"):
            ev_red[side] += 1

    entry: dict[str, Any] = {
        "referee": name,
        "yellow": found_stats.get("yellow_cards", ev_yellow),
        "red": found_stats.get("red_cards", ev_red),
        "fouls": found_stats.get("fouls"),
    }
    attendance = _parse_attendance(info)
    if attendance is not None:
        entry["attendance"] = attendance
    # For the referee pages (display only): penalties taken, from the shot map (a penalty is a shot
    # with situation "Penalty"; one awarded and not taken is not there), and every card's minute as
    # [minute, side, "Y" or "R"] -- kept only when the events give every card a minute.
    shots = (content.get("shotmap") or {}).get("shots") or []
    if shots:
        pens = [0, 0]
        for shot in shots:
            if isinstance(shot, dict) and shot.get("situation") == "Penalty":
                home = bool(shot["isHome"]) if shot.get("isHome") is not None else str(shot.get("teamId")) == home_team
                pens[0 if home else 1] += 1
        entry["penalties"] = pens
    cards = [event for event in events if isinstance(event, dict) and event.get("type") == "Card"]
    if events and all(isinstance(event.get("time"), (int, float)) for event in cards):
        entry["cards_at"] = [
            [int(event["time"]),
             0 if (bool(event["isHome"]) if event.get("isHome") is not None else str(event.get("teamId")) == home_team) else 1,
             "Y" if event.get("card") == "Yellow" else "R"]
            for event in cards
        ]
    return entry


def fetch_match_referee(match_id: str) -> dict[str, Any] | None:
    """Fetch and parse referee, card counts and fouls for one match."""
    return parse_match_referee(fetch_match_payload(match_id))


UPCOMING_REFEREES_PATH = Path("data/referees_upcoming.json")
UPCOMING_AHEAD = timedelta(days=7)      # fotmob names the referee within the week before (round 29 on 2 Dec 2026:
                                        # all eight named two to four days out, round 30 eleven days out none)
UPCOMING_RECHECK_NONE = timedelta(hours=12)   # not named yet: look again twice a day
UPCOMING_RECHECK_NAMED = timedelta(hours=24)  # named: once a day, for a late change
UPCOMING_SOON = timedelta(hours=12)           # in the last 12 hours before kick-off a named one is asked
UPCOMING_RECHECK_SOON = timedelta(hours=3)    # every 3 hours (Molde-Viking, 4 Dec 2026: swapped on match day)
UPCOMING_LIVE = timedelta(hours=6)            # kicked off, result not in yet: asked once more after kick-off


def referee_name(data: dict[str, Any]) -> str | None:
    """The referee named in a match payload's infoBox, or None."""
    raw = (((data.get("content") or {}).get("matchFacts") or {}).get("infoBox") or {}).get("Referee")
    name = raw.get("text") if isinstance(raw, dict) else raw
    name = str(name).strip() if name is not None else ""
    return name or None


def update_upcoming_referees(matches, path: Path = UPCOMING_REFEREES_PATH, *, now: datetime | None = None,
                             fetch=None, delay: float = 4.0) -> int:
    """The referee appointed to each match kicking off in the next week (`referees_upcoming.json`:
    match id -> {referee, checked}), for the match view before kick-off. Display only: the model never
    reads it. A match not named yet is asked about again after 12 hours, a named one after 24 (3 in the
    last 12 hours before kick-off), and every match once more after kick-off, when the page names the
    referee on the pitch; played matches, and any six hours past kick-off, leave the file. Returns how
    many pages were fetched. Never raises."""
    now = now or datetime.now(timezone.utc)
    fetch = fetch or fetch_match_payload
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        data = {}
    keep: dict[str, Any] = {}
    fetched = 0
    for match in matches:
        kickoff = _kickoff(match)
        if match.played or kickoff is None or not (now - UPCOMING_LIVE < kickoff <= now + UPCOMING_AHEAD):
            continue
        entry = data.get(match.match_id) or {}
        checked = entry.get("checked")
        last = datetime.fromisoformat(checked.replace("Z", "+00:00")) if checked else None
        if kickoff <= now:
            due = last is None or last < kickoff
        else:
            wait = (UPCOMING_RECHECK_NONE if not entry.get("referee")
                    else UPCOMING_RECHECK_SOON if kickoff - now <= UPCOMING_SOON else UPCOMING_RECHECK_NAMED)
            due = last is None or now - last >= wait
        if due:
            if fetched:
                time.sleep(delay)
            try:
                name = referee_name(fetch(match.match_id))
            except FetchError as exc:
                print(f"  referee for {match.match_id} skipped: {exc}")
                if entry:
                    keep[match.match_id] = entry
                continue
            fetched += 1
            entry = {"referee": name or entry.get("referee"), "checked": _stamp(now)}
        keep[match.match_id] = entry
    if keep != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(keep, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return fetched


SQUADS_PATH = Path("data/squads.json")
SQUAD_RECHECK = timedelta(hours=20)
_SQUAD_LINES = {"keepers": "gk", "defenders": "def", "midfielders": "mid", "attackers": "fwd"}


def parse_match_xi(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """The two XIs on a fotmob match page before kick-off, as ``{home, away}`` with ``formation`` and
    ``starters`` (``[fotmob id, name, position id, shirt]``; fotmob numbers positions as PitchAPI does), or
    None unless fotmob calls the lineup ``standard`` (a played match's page does; any other label, a predicted
    one included, stores nothing) and each side has eleven placed starters."""
    lineup = ((payload or {}).get("content") or {}).get("lineup") or {}
    if str(lineup.get("lineupType") or "").lower() != "standard":
        return None
    out: dict[str, Any] = {}
    for side, key in (("home", "homeTeam"), ("away", "awayTeam")):
        team = lineup.get(key) or {}
        starters = [[p.get("id"), p.get("name"), p.get("positionId"), str(p.get("shirtNumber") or "")]
                    for p in team.get("starters") or [] if isinstance(p, dict)]
        if len(starters) != 11 or not all(r[0] and isinstance(r[2], int) for r in starters):
            return None
        out[side] = {"formation": team.get("formation"), "starters": starters}
    return out


def parse_team_squad(props: dict[str, Any]) -> list[list[Any]] | None:
    """The squad on a fotmob team page as ``[name, shirt, line, injury, positions, value, age]`` rows:
    line ``gk``, ``def``, ``mid`` or ``fwd`` from fotmob's groups (the coach left out), injury ``None``
    when fit, else fotmob's expected return ("Mid December 2026", "Doubtful"; "" when it gives none),
    positions fotmob's position ids for him, most played first ("32,34,38"; the lineups' numbering),
    value its transfer value estimate in EUR and age in years (``None`` where it has none). Players out
    on loan are not in fotmob's squad. Fotmob's player ids are left behind: the site does not publish
    them, and the published squad (``pipeline.squads_payload``) keeps only the first four fields."""
    fallback = props.get("fallback") or {}
    team = next((v for k, v in fallback.items() if str(k).startswith("team-") and isinstance(v, dict)), None)
    groups = ((team or {}).get("overview") or {}).get("squad")
    if not isinstance(groups, list):
        return None
    rows: list[list[Any]] = []
    for group in groups:
        line = _SQUAD_LINES.get(group.get("title")) if isinstance(group, dict) else None
        if not line:
            continue
        for member in group.get("members") or []:
            name = member.get("name") if isinstance(member, dict) else None
            if not name:
                continue
            injury = None
            if member.get("injured") or member.get("injury"):
                injury = str((member.get("injury") or {}).get("expectedReturn") or "")
            shirt = member.get("shirtNumber")
            if isinstance(shirt, str) and shirt.isdigit():
                shirt = int(shirt)
            positions = member.get("positionIds")
            value = member.get("transferValue")
            age = member.get("age")
            rows.append([
                name, shirt if isinstance(shirt, int) else None, line, injury,
                str(positions) if positions else None,
                int(value) if isinstance(value, (int, float)) else None,
                int(age) if isinstance(age, (int, float)) else None,
            ])
    return rows or None


def fetch_team_squad(team_id: str, name: str = "") -> list[list[Any]] | None:
    """One fotmob team page's squad (see ``parse_team_squad``)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "team"
    url = f"https://www.fotmob.com/teams/{team_id}/squad/{slug}"
    return parse_team_squad(_page_props(_download(url), url))


def update_squads(matches, path: Path = SQUADS_PATH, *, now: datetime | None = None, fetch=None,
                  delay: tuple[float, float] = (4.0, 8.0)) -> int:
    """Each club's squad and injuries in ``matches`` (the running Eliteserien season) from its fotmob team
    page, at most once every 20 hours a club (``squads.json``: fotmob team id -> {checked, players}).
    Display only: the squad tab, never the model. A jittered 4-8 s between pages; a 403 or 429 stops the
    round, any other failure skips the club and keeps its last squad. Clubs no longer in the season leave
    the file. Returns how many pages were fetched. Never raises."""
    import random

    now = now or datetime.now(timezone.utc)
    fetch = fetch or fetch_team_squad
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        data = {}
    stored = data.get("teams") if isinstance(data.get("teams"), dict) else {}
    clubs: dict[str, str] = {}
    for match in matches:
        for tid, name in ((match.home_id, match.home), (match.away_id, match.away)):
            if tid:
                clubs[str(tid)] = name
    teams = {tid: stored[tid] for tid in clubs if tid in stored}
    fetched = 0
    for tid, name in sorted(clubs.items()):
        entry = teams.get(tid) or {}
        checked = entry.get("checked")
        last = datetime.fromisoformat(checked.replace("Z", "+00:00")) if checked else None
        if last is not None and now - last < SQUAD_RECHECK:
            continue
        if fetched:
            time.sleep(random.uniform(*delay))
        try:
            rows = fetch(tid, name)
        except FetchError as exc:
            print(f"  squad for {name} skipped: {exc}")
            if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                break
            continue
        fetched += 1
        if rows:
            teams[tid] = {"checked": _stamp(now), "players": rows}
    if teams != stored:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"teams": teams}, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                        encoding="utf-8", newline="\n")
    return fetched


def load_referees(path: Path = REFEREES_PATH) -> dict[str, Any]:
    """Load ``{"matches": {match_id: {...}}, "none": [...]}`` from disk."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_referees(data: dict[str, Any], path: Path = REFEREES_PATH) -> None:
    """Atomically write ``data/referees.json``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, indent=0, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def load_xg(path: Path = XG_PATH) -> dict[str, Any]:
    """{"matches": {match_id: values}, "none": [ids without shot data],
    "pending": {match_id: when fetched}} -- `pending` holds the matches
    still to be asked for again (`update_xg`'s re-fetches, and Sofascore's
    settle window in `update_obos_xg`).

    `values` is [home_xg, away_xg] from Sofascore (OBOS-ligaen); from fotmob
    [home_xg, away_xg, home_xgot, away_xgot], and from October 2026 on also
    [..., home_npxg, away_npxg, red_minute] (`parse_match_details`). Readers
    take the first two, xGOT the next two where there are four or more."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_xg(data: dict[str, Any], path: Path = XG_PATH) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


# When FotMob's xG is asked for again. FotMob refines a match's xG after the
# first post-match pull (Bodø/Glimt-Vålerenga 2026-10-24: 2.22-1.36 at the
# whistle, 2.8-1.35 a day later). The first rule re-fetched every match of the
# last two days on every run (the hourly job: up to ~48 requests a match), the
# next only once, 48 hours on, so a revision showed two days late. Now a match
# is fetched when first seen, again 3 hours after the final whistle and a last
# time 24 hours after it, then never again.
MATCH_HOURS = 2.0  # kickoff to final whistle: 90 minutes, the break and stoppage time
REFETCH_HOURS = (3.0, 24.0)  # after the final whistle


def _kickoff(match) -> datetime | None:
    """Kickoff in UTC: the feed's `kickoff_utc`, else the date and local time
    read as UTC (two hours out at most, which a 48-hour window absorbs)."""
    stamp = match.kickoff_utc or (f"{match.date}T{match.time or '00:00'}:00Z" if match.date else None)
    if not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def update_xg(
    matches: list,
    *,
    path: Path = XG_PATH,
    fetch=None,
    delay: float = 1.0,
    refetch_hours: tuple[float, ...] = REFETCH_HOURS,
    now: datetime | None = None,
    referee_path: Path | None = None,
) -> int:
    """Add or refresh shot data for played matches; returns how many were fetched.

    A match is asked for when it was never fetched, and again at each of
    `refetch_hours` after its final whistle that its last fetch (recorded
    under xg.json's `pending`) came before: one request when it is first
    seen, then one per re-fetch time; a run that missed several asks once.
    With none left the entry leaves `pending` and is final. A recorded match
    with no `pending` entry is final too, except one whose last re-fetch time
    is still ahead, which is marked pending without a request (fetched before
    this rule existed).

    When `fetch` is None (the live refresh path), the single `matchDetails`
    response also populates `referees.json` and `red_cards.json` at zero
    extra HTTP requests.

    Never raises: the model falls back to goals for a match without xG, so a
    failed fetch is printed and skipped rather than allowed to block a refresh.
    """
    now = now or datetime.now(timezone.utc)
    data = load_xg(path)
    pending = data.setdefault("pending", {})
    ref_target = referee_path or (path.parent / REFEREES_PATH.name)
    ref_data = load_referees(ref_target) if fetch is None else None
    ref_changed = False
    red_target = path.parent / RED_CARDS_PATH.name
    red_data = load_red_cards(red_target) if fetch is None else None
    red_changed = False
    shots_target = path.parent / SHOTS_PATH.name
    shots_data = load_shots(shots_target) if fetch is None else None
    shots_changed = False
    box_target = path.parent / BOX_TOUCHES_PATH.name
    box_data = (json.loads(box_target.read_text(encoding="utf-8")) if box_target.exists() else {"matches": {}}) if fetch is None else None
    box_changed = False
    added = 0
    marked = False
    for match in matches:
        if not match.played:
            continue
        is_known = match.match_id in data["matches"] or match.match_id in data["none"]
        kickoff = _kickoff(match)
        refetches = [kickoff + timedelta(hours=MATCH_HOURS + hours) for hours in refetch_hours] if kickoff else []
        if is_known:
            if match.match_id not in pending:
                if refetches and now < refetches[-1]:
                    pending[match.match_id] = _stamp(now)
                    marked = True
                continue
            last = datetime.fromisoformat(pending[match.match_id].replace("Z", "+00:00"))
            due = next((moment for moment in refetches if moment > last), None)
            if due is None:
                del pending[match.match_id]
                marked = True
                continue
            if now < due:
                continue
        try:
            if fetch is None:
                raw = fetch_match_payload(match.match_id)
                shots = parse_match_details(raw)
                ref_entry = parse_match_referee(raw)
                reds = parse_match_reds(raw)
                match_shots = parse_match_shots(raw)
                box = parse_box_touches(raw)  # read where PitchAPI lacks the match (model.box_share, v10.0)
                if box and box_data["matches"].get(match.match_id) != box:
                    box_data["matches"][match.match_id] = box
                    box_changed = True
            else:
                shots = fetch(match.match_id)
                ref_entry = reds = match_shots = None
        except FetchError as exc:
            print(f"  xG for {match.match_id} skipped: {exc}")
            continue
        if shots is None:
            if not is_known:
                data["none"].append(match.match_id)
        else:
            data["matches"][match.match_id] = list(shots)
            # Remove from "none" if it was previously recorded there
            if match.match_id in data["none"]:
                data["none"].remove(match.match_id)
        if ref_data is not None:
            if ref_entry is not None:
                ref_data["matches"][match.match_id] = ref_entry
                if match.match_id in ref_data["none"]:
                    ref_data["none"].remove(match.match_id)
                ref_changed = True
            elif match.match_id not in ref_data["matches"] and match.match_id not in ref_data["none"]:
                ref_data["none"].append(match.match_id)
                ref_changed = True
        if red_data is not None and reds is not None and red_data.get(match.match_id, []) != reds:
            if reds:
                red_data[match.match_id] = reds
            else:
                del red_data[match.match_id]
            red_changed = True
        if shots_data is not None:
            if match_shots is not None:
                if shots_data["matches"].get(match.match_id) != match_shots:
                    shots_data["matches"][match.match_id] = match_shots
                    shots_changed = True
                if match.match_id in shots_data["none"]:
                    shots_data["none"].remove(match.match_id)
                    shots_changed = True
            elif match.match_id not in shots_data["matches"] and match.match_id not in shots_data["none"]:
                shots_data["none"].append(match.match_id)
                shots_changed = True
        if any(moment > now for moment in refetches):
            pending[match.match_id] = _stamp(now)
        else:
            pending.pop(match.match_id, None)
        added += 1
        time.sleep(delay)
    if added or marked:
        save_xg(data, path)
    if ref_data is not None and ref_changed:
        save_referees(ref_data, ref_target)
    if red_data is not None and red_changed:
        save_red_cards(red_data, red_target)
    if shots_data is not None and shots_changed:
        save_shots(shots_data, shots_target)
    if box_changed:
        temp = box_target.with_suffix(".json.tmp")
        temp.write_text(json.dumps(box_data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        os.replace(temp, box_target)
    return added


# -- match events (excitement scoring of matches without shot data) ------------
# Goal order and cards for the matches xg.json / shots.json do not cover:
# Eliteserien 2015-2019 and OBOS-ligaen (backfilled once from NIFS and FotMob,
# December 2026), and from then on every newly played OBOS-ligaen match, one
# match page each. Display only: the excitement scoring reads it, the model not.
MATCH_EVENTS_PATH = Path("data/match_events.json")
EVENTS_GIVE_UP_DAYS = 3  # a played match whose events never add up is put in `none`


def parse_match_events(data: dict[str, Any]) -> dict[str, Any] | None:
    """`{"goals": [[minute, side], ...], "cards": [[minute, side, type], ...]}`
    from one match page, side 0 the home side's, in match order; a goal's side
    is read from the running score, so an own goal counts for the side it
    helped. Minute is FotMob's, stoppage time as a fraction (45+2 is 45.02).
    None when the page has no events to tell (or a jump in the score)."""
    header = data.get("header") or {}
    if (header.get("status") or {}).get("awarded"):
        return {"goals": [], "cards": [], "awarded": True}
    content = data.get("content") or {}
    events = ((content.get("matchFacts") or {}).get("events") or {}).get("events")
    if not events:
        return None
    home_team = str((data.get("general") or {}).get("homeTeam", {}).get("id"))
    goals: list[list[float]] = []
    cards: list[list[Any]] = []
    prev = (0, 0)
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("time"), (int, float)):
            continue
        minute = round(float(event["time"]) + float(event.get("overloadTime") or 0) / 100.0, 2)
        if event.get("type") == "Goal" and event.get("newScore"):
            score = tuple(int(x) for x in event["newScore"])
            if score == (prev[0] + 1, prev[1]):
                goals.append([minute, 0])
            elif score == (prev[0], prev[1] + 1):
                goals.append([minute, 1])
            else:
                return None
            prev = score
        elif event.get("type") == "Card" and event.get("card") in ("Yellow", "Red", "YellowRed"):
            home = bool(event["isHome"]) if event.get("isHome") is not None else str(event.get("teamId")) == home_team
            cards.append([minute, 0 if home else 1, event["card"]])
    return {"goals": goals, "cards": cards}


def load_match_events(path: Path = MATCH_EVENTS_PATH) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_match_events(data: dict[str, Any], path: Path = MATCH_EVENTS_PATH) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    os.replace(temp, path)


def update_match_events(matches: list, path: Path = MATCH_EVENTS_PATH, *, now: datetime | None = None,
                        fetch=None, delay: float = 1.0) -> int:
    """Goal order and cards for every played match of `matches` not stored yet
    (the refresh passes OBOS-ligaen's current season): one match page each. A
    page whose goals do not add up to the result is asked again on the next
    run, until EVENTS_GIVE_UP_DAYS after kick-off, then the match goes in
    `none`. Never raises on a fetch error; returns the matches added."""
    fetch = fetch or fetch_match_payload
    now = now or datetime.now(timezone.utc)
    data = load_match_events(path)
    todo = [m for m in matches if m.played and m.match_id not in data["matches"] and m.match_id not in data["none"]]
    added = 0
    changed = False
    for n, match in enumerate(todo):
        if n and delay:
            time.sleep(delay)
        try:
            entry = parse_match_events(fetch(match.match_id))
        except FetchError as exc:
            print(f"  match events for {match.match_id} skipped: {exc}")
            continue
        goals = (entry or {}).get("goals")
        fits = entry is not None and (entry.get("awarded") or [sum(1 for _, s in goals if s == 0),
                                                              sum(1 for _, s in goals if s == 1)]
                                      == [match.home_goals, match.away_goals])
        if fits:
            data["matches"][match.match_id] = entry
            added += 1
            changed = True
            continue
        kickoff = _kickoff(match)
        if kickoff is not None and now - kickoff > timedelta(days=EVENTS_GIVE_UP_DAYS):
            data["none"].append(match.match_id)
            changed = True
    if changed:
        save_match_events(data, path)
    return added


# -- Norsk Tipping's odds before kick-off (measurement only) -------------------
# The 1X2 prices under the score on fotmob's match page stay there after full
# time as they stood before kick-off. The page loads them on its own (they are
# not in __NEXT_DATA__), with the country in the address: one small request a match.
NORSK_TIPPING_KEY = "Norsk Tipping_norway"
ODDS_GIVE_UP = timedelta(days=3)  # after kick-off: a match still without settled odds is left out


class OddsRefused(FetchError):
    """Not Norsk Tipping's odds, or no access: asking for the next match would go the same way."""


def fetch_match_odds(match_id: str) -> dict[str, Any]:
    """One match's Norsk Tipping odds as the match page loads them (3.5 kB of JSON)."""
    url = (f"https://www.fotmob.com/api/data/matchOdds?matchId={match_id}&ccode3=NOR"
           f"&bettingProvider={NORSK_TIPPING_KEY.replace(' ', '%20')}")
    try:
        data = json.loads(_download(url))
    except json.JSONDecodeError as exc:
        raise FetchError(f"{url}: not JSON ({exc})") from exc
    except FetchError as exc:
        if any(f"HTTP {code}" in str(exc) for code in (401, 403, 429)):
            raise OddsRefused(str(exc)) from exc
        raise
    return data if isinstance(data, dict) else {}


def parse_match_odds(data: dict[str, Any], home_goals: int, away_goals: int) -> list[float] | None:
    """Norsk Tipping's decimal prices `[home, draw, away]` of a finished match, or None while fotmob
    has not settled them on this result: until then the prices may be the live ones. Raises
    OddsRefused on another bookmaker's odds."""
    if data.get("persistentKey") != NORSK_TIPPING_KEY:
        raise OddsRefused(f"odds from {data.get('persistentKey')!r}, not Norsk Tipping")
    market = (data.get("odds") or {}).get("resolvedOddsMarket") or {}
    winner = 0 if home_goals > away_goals else 1 if home_goals == away_goals else 2
    if data.get("ongoing") or market.get("resolvedWinnerIndex") != winner:
        return None
    try:
        prices = {pick["team"]: float(str(pick["oddsDecimal"]).replace(",", ".")) for pick in market["selections"]}
        out = [prices[side] for side in "HDA"]
    except (KeyError, TypeError, ValueError):
        return None
    return out if all(price > 1.0 for price in out) else None


def save_match_odds(data: dict[str, list[float]], path: Path) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    os.replace(temp, path)


def update_match_odds(matches: list, path: Path, *, now: datetime | None = None, fetch=None,
                      delay: float = 1.0) -> int:
    """Norsk Tipping's odds before kick-off for each newly played match (`odds_norsktipping.json`:
    match id -> [home, draw, away]), to measure the model against; the model never reads them. One
    request a match once it is played; one fotmob has not settled yet is asked again on the next run,
    until ODDS_GIVE_UP after kick-off. A refusal, or another bookmaker's odds, ends the round. Never
    raises on a fetch error; returns the matches added."""
    now = now or datetime.now(timezone.utc)
    fetch = fetch or fetch_match_odds
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [m for m in matches if m.played and m.match_id not in data
            and (kickoff := _kickoff(m)) is not None and now - kickoff <= ODDS_GIVE_UP]
    added = 0
    for n, match in enumerate(todo):
        if n and delay:
            time.sleep(delay)
        try:
            answer = fetch(match.match_id)
            if not answer:  # `{}`: fotmob has no odds for this match, which says nothing about the next
                print(f"  Norsk Tipping odds for {match.match_id}: none on fotmob")
                continue
            prices = parse_match_odds(answer, match.home_goals, match.away_goals)
        except OddsRefused as exc:
            print(f"  Norsk Tipping odds stopped at {match.match_id}: {exc}")
            break
        except FetchError as exc:
            print(f"  Norsk Tipping odds for {match.match_id} skipped: {exc}")
            continue
        if prices is None:
            print(f"  Norsk Tipping odds for {match.match_id}: not settled on fotmob yet")
            continue
        data[match.match_id] = prices
        added += 1
    if added:
        save_match_odds(data, path)
    return added
