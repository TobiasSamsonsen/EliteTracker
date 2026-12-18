"""PitchAPI v1 client and parsers for Eliteserien match data.

PitchAPI serves the same shot-level Opta/FotMob feed for Eliteserien (2021+)
plus event-derived advanced team/player analytics, minute-by-minute momentum,
and lineups. OBOS-ligaen and the post-season play-offs/survival ties are not
in PitchAPI's catalogue and stay on FotMob (+ Sofascore for OBOS xG).

When ``PITCH_API_KEY`` is configured, ``refresh`` uses PitchAPI as the primary
endpoint for Eliteserien results, match details (xG/xGOT/npxG, shots, red
cards, referees, stats, Tier 1 extras, Tier 2 lineups) and upcoming referees,
falling back automatically to FotMob whenever PitchAPI errors out or misses a
fixture.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from elitetracker.normalize.matches import Match, finalize
from elitetracker.sources.fotmob import (
    MATCH_HOURS,
    RED_CARDS_PATH,
    REFEREES_PATH,
    REFETCH_HOURS,
    SHOTS_PATH,
    XG_PATH,
    FetchError,
    _kickoff,
    _stamp,
    fetch_match_payload,
    load_red_cards,
    load_referees,
    load_shots,
    load_xg,
    save_red_cards,
    save_referees,
    save_shots,
    save_xg,
)

BASE_URL = "https://api.pitchapi.dev"
ELITESERIEN_ID = "l_0uqFK8"
MATCH_EXTRAS_PATH = Path("data/match_extras.json")
PLAYER_INFO_PATH = Path("data/player_info.json")
LINEUPS_PATH = Path("data/lineups.json")
# 2021-2024 lineups, backfilled on the one-month Pro plan (December 2026) for the lineup term's history
# (v9.0, `model.lineup`); lineups.json takes 2025 on, one match at a time as they are played.
LINEUPS_ARCHIVE_PATH = Path("data/lineups_archive.json")
# Each upcoming Eliteserien match's XIs once both are confirmed, about an hour before kick-off (v9.0).
CONFIRMED_LINEUPS_PATH = Path("data/lineups_confirmed.json")

_USER_AGENT = "elitetracker/1.0"
_TIMEOUT_SECONDS = 25
_LEAGUE_TZ = ZoneInfo("Europe/Oslo")
_NOISE = {"fk", "if", "il", "ik", "bk", "sk", "fotball", "ballklubb", "oslo", "fotballklubb"}
_RED_EVENT_TYPES = {"redcard", "red_card", "second_yellow", "yellowred"}
_YELLOW_EVENT_TYPES = {"yellowcard", "yellow_card"}


class PitchAPIError(FetchError):
    """A PitchAPI request failed or returned an error envelope."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def api_key(env_path: Path | None = Path(".env")) -> str | None:
    """Return the configured PitchAPI key from environment or local ``.env``.

    Explicitly setting ``PITCH_API_KEY=""`` disables PitchAPI. Under pytest,
    ``.env`` is never read so unit tests cannot leak live API calls.
    """
    for name in ("PITCH_API_KEY", "PITCHAPI_API_KEY"):
        if name in os.environ:
            return os.environ[name].strip() or None
    if env_path is None or "PYTEST_CURRENT_TEST" in os.environ or not env_path.exists():
        return None
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    found: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        found[k.strip()] = v.strip().strip('"').strip("'")
    for name in ("PITCH_API_KEY", "PITCHAPI_API_KEY"):
        if found.get(name):
            return found[name]
    return None


def _get(path: str, *, key: str, timeout: int = _TIMEOUT_SECONDS) -> Any:
    """Perform one authenticated GET against PitchAPI and unwrap ``data``."""
    url = f"{BASE_URL}{path}"
    for attempt in range(2):
        req = urllib.request.Request(
            url,
            headers={"X-API-KEY": key, "User-Agent": _USER_AGENT},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "ignore")
            err_code: str | None = None
            err_msg = raw[:200]
            try:
                parsed = json.loads(raw)
                err_obj = parsed.get("error") or {}
                err_code = err_obj.get("code")
                err_msg = err_obj.get("message") or err_msg
            except json.JSONDecodeError:
                pass
            if exc.code == 429 and err_code != "DAILY_QUOTA_EXCEEDED" and attempt == 0:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    wait = int(retry_after) if retry_after is not None else 2
                except ValueError:
                    wait = 2
                if 0 < wait <= 5:
                    time.sleep(wait)
                    continue
            raise PitchAPIError(
                f"{path} returned HTTP {exc.code}: {err_code or err_msg}",
                status=exc.code,
                code=err_code,
            ) from exc
        except urllib.error.URLError as exc:
            raise PitchAPIError(f"{path} unreachable: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise PitchAPIError(f"{path} returned invalid JSON: {exc}") from exc

        if isinstance(body, dict) and "error" in body:
            err_obj = body["error"] or {}
            raise PitchAPIError(
                f"{path} error: {err_obj.get('code') or err_obj.get('message')}",
                code=err_obj.get("code"),
            )
        if not isinstance(body, dict) or "data" not in body:
            raise PitchAPIError(f"{path} missing data envelope")
        return body["data"]
    raise PitchAPIError(f"{path} failed after retry")


def _stem(name: str) -> str:
    tokens = [t for t in re.split(r"[\s\-/]+", name.lower().strip()) if t and t not in _NOISE]
    return " ".join(tokens) or name.lower().strip()


def fetch_season_matches(
    season: int,
    *,
    key: str,
    league_id: str = ELITESERIEN_ID,
) -> list[dict[str, Any]]:
    """Return all PitchAPI fixtures and results for one Eliteserien season."""
    data = _get(f"/v1/leagues/{league_id}/matches?season={season}&status=all", key=key)
    matches = data.get("matches")
    if not isinstance(matches, list):
        raise PitchAPIError(f"season {season}: matches payload is not a list")
    return matches


def match_index(pitch_matches: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Index PitchAPI matches by exact ``(home_name, away_name)``."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for pm in pitch_matches:
        h = (pm.get("home_team") or {}).get("name")
        a = (pm.get("away_team") or {}).get("name")
        if h and a:
            out[(h, a)] = pm
    return out


def find_pitch_match(
    match: Match,
    index: dict[tuple[str, str], dict[str, Any]],
    stem_index: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Find the PitchAPI match corresponding to a canonical ``Match``."""
    found = index.get((match.home, match.away))
    if found is not None:
        return found
    if stem_index is None:
        stem_index = {(_stem(h), _stem(a)): pm for (h, a), pm in index.items()}
    return stem_index.get((_stem(match.home), _stem(match.away)))


def _parse_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def apply_results(
    local_matches: list[Match],
    pitch_matches: list[dict[str, Any]],
    *,
    is_overdue: Callable[[Match], bool] | None = None,
) -> tuple[list[Match], int, list[Match]]:
    """Merge PitchAPI results and kickoff updates onto canonical ``Match`` rows.

    Returns ``(updated_matches, newly_finished_count, missing_overdue_matches)``.
    Canonical ``match_id``, ``home_id``, ``away_id``, ``round``, ``home`` and
    ``away`` are always preserved from ``local_matches``.
    """
    idx = match_index(pitch_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    updated: list[Match] = []
    newly_finished = 0

    for m in local_matches:
        pm = find_pitch_match(m, idx, s_idx)
        if pm is None:
            updated.append(m)
            continue

        kickoff = _parse_utc(pm.get("time_utc"))
        if kickoff is not None:
            local_dt = kickoff.astimezone(_LEAGUE_TZ)
            new_date = local_dt.date().isoformat()
            new_time = local_dt.strftime("%H:%M")
            new_utc = kickoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            new_date, new_time, new_utc = m.date, m.time, m.kickoff_utc

        status = (pm.get("status") or "").lower()
        sh, sa = pm.get("score_home"), pm.get("score_away")
        if status in ("finished", "awarded") and sh is not None and sa is not None:
            if not m.played:
                newly_finished += 1
            updated.append(
                Match(
                    match_id=m.match_id,
                    date=new_date,
                    time=new_time,
                    home=m.home,
                    away=m.away,
                    home_goals=int(sh),
                    away_goals=int(sa),
                    played=True,
                    kickoff_utc=new_utc,
                    round=m.round,
                    home_id=m.home_id,
                    away_id=m.away_id,
                )
            )
        elif not m.played and (status == "not_started" or status in OFF_STATUSES) and kickoff is not None:
            updated.append(
                Match(
                    match_id=m.match_id,
                    date=new_date,
                    time=new_time,
                    home=m.home,
                    away=m.away,
                    home_goals=m.home_goals,
                    away_goals=m.away_goals,
                    played=False,
                    kickoff_utc=new_utc,
                    round=m.round,
                    home_id=m.home_id,
                    away_id=m.away_id,
                )
            )
        else:
            updated.append(m)

    finalized = finalize(updated)
    missing_overdue = [
        m for m in finalized if not m.played and (is_overdue(m) if is_overdue is not None else False)
    ]
    return finalized, newly_finished, missing_overdue


def _flatten_shots(shots_data: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(shots_data, dict):
        return []
    out: list[dict[str, Any]] = []
    for period in shots_data.get("periods") or []:
        if isinstance(period, dict):
            for shot in period.get("shots") or []:
                if isinstance(shot, dict):
                    out.append(shot)
    return out


def parse_xg_details(
    home_team_id: str,
    shots_data: dict[str, Any] | None,
    events_data: dict[str, Any] | None,
) -> tuple[float, ...] | None:
    """Return ``(h_xg, a_xg, h_xgot, a_xgot, h_npxg, a_npxg, red_minute)``."""
    shots = _flatten_shots(shots_data)
    if not shots:
        return None

    def total(key: str, home: bool, penalties: bool = True) -> float:
        return round(
            sum(
                float(s.get(key) or 0.0)
                for s in shots
                if (s.get("team_id") == home_team_id) == home
                and (penalties or s.get("situation") != "Penalty")
            ),
            3,
        )

    events = (events_data or {}).get("events") or []
    reds = [
        int(e["minute"])
        for e in events
        if isinstance(e, dict)
        and (e.get("event_type") or "").lower() in _RED_EVENT_TYPES
        and isinstance(e.get("minute"), (int, float))
    ]
    return (
        total("expected_goals", True),
        total("expected_goals", False),
        total("expected_goals_on_target", True),
        total("expected_goals_on_target", False),
        total("expected_goals", True, penalties=False),
        total("expected_goals", False, penalties=False),
        min(reds) if reds else 90,
    )


def parse_reds(
    home_team_id: str,
    events_data: dict[str, Any] | None,
) -> list[list[int]] | None:
    """Return ``[[minute, side], ...]`` (side 0 home, 1 away), or None if no events."""
    events = (events_data or {}).get("events")
    if not events:
        return None
    reds: list[list[int]] = []
    for e in events:
        if not isinstance(e, dict):
            continue
        if (e.get("event_type") or "").lower() not in _RED_EVENT_TYPES:
            continue
        if not isinstance(e.get("minute"), (int, float)):
            continue
        side = 0 if e.get("team_id") == home_team_id else 1
        reds.append([int(e["minute"]), side])
    reds.sort(key=lambda r: r[0])
    return reds


def parse_shots(
    home_team_id: str,
    shots_data: dict[str, Any] | None,
) -> list[list[Any]] | None:
    """Return ``[[minute, side, xg, goal, own_goal], ...]`` matching FotMob's schema."""
    shots = _flatten_shots(shots_data)
    if not shots:
        return None
    out: list[list[Any]] = []
    for s in shots:
        side = 0 if s.get("team_id") == home_team_id else 1
        out.append([
            int(s.get("minute") or 0),
            side,
            round(float(s.get("expected_goals") or 0.0), 4),
            1 if s.get("event_type") == "Goal" else 0,
            1 if s.get("is_own_goal") else 0,
        ])
    return sorted(out, key=lambda row: row[0])


def _parse_stat_int(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    text = str(raw).strip()
    if not text:
        return None
    first = text.split()[0].rstrip("%")
    try:
        return int(first)
    except ValueError:
        try:
            return int(round(float(first)))
        except ValueError:
            return None


def _all_stats_map(stats_data: dict[str, Any] | None) -> dict[str, list[int]]:
    """Extract ``key -> [home_int, away_int]`` from the ``All`` period of ``/stats``."""
    out: dict[str, list[int]] = {}
    if not isinstance(stats_data, dict):
        return out
    for period in stats_data.get("periods") or []:
        if not isinstance(period, dict) or period.get("period") != "All":
            continue
        for group in period.get("groups") or []:
            if not isinstance(group, dict):
                continue
            for item in group.get("items") or []:
                if not isinstance(item, dict):
                    continue
                key = item.get("key")
                if not key or key in out:
                    continue
                hv = _parse_stat_int(item.get("home"))
                av = _parse_stat_int(item.get("away"))
                if hv is not None and av is not None:
                    out[key] = [hv, av]
    return out


def parse_referee(
    match_info: dict[str, Any] | None,
    shots_data: dict[str, Any] | None,
    events_data: dict[str, Any] | None,
    stats_data: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Return referee, cards, fouls, penalties and card minutes matching FotMob's schema."""
    if not isinstance(match_info, dict):
        return None
    name = str(match_info.get("referee") or "").strip()
    if not name:
        return None
    home_team_id = str((match_info.get("home_team") or {}).get("id") or "")
    stats_map = _all_stats_map(stats_data)

    events = (events_data or {}).get("events") or []
    # PitchAPI emits a second yellow as both yellowcard and redcard at the same
    # (minute, team_id, player_id). Track redcard keys so we emit only "R".
    red_keys_with_player: set[tuple[int, str, str]] = set()
    red_keys_no_player: set[tuple[int, str]] = set()
    card_events: list[dict[str, Any]] = []
    for e in events:
        if not isinstance(e, dict):
            continue
        et = (e.get("event_type") or "").lower()
        if et in _RED_EVENT_TYPES or et in _YELLOW_EVENT_TYPES:
            card_events.append(e)
            if et in _RED_EVENT_TYPES and isinstance(e.get("minute"), (int, float)):
                m_int = int(e["minute"])
                tid = str(e.get("team_id") or "")
                pid = str((e.get("player") or {}).get("id") or "")
                if pid:
                    red_keys_with_player.add((m_int, tid, pid))
                else:
                    red_keys_no_player.add((m_int, tid))

    ev_yellow = [0, 0]
    ev_red = [0, 0]
    cards_at: list[list[Any]] = []
    all_have_minutes = True
    for e in card_events:
        et = (e.get("event_type") or "").lower()
        minute = e.get("minute")
        if not isinstance(minute, (int, float)):
            all_have_minutes = False
            continue
        m_int = int(minute)
        tid = str(e.get("team_id") or "")
        pid = str((e.get("player") or {}).get("id") or "")
        side = 0 if tid == home_team_id else 1
        if et in _YELLOW_EVENT_TYPES:
            if (pid and (m_int, tid, pid) in red_keys_with_player) or (
                not pid and (m_int, tid) in red_keys_no_player
            ):
                continue
            ev_yellow[side] += 1
            cards_at.append([m_int, side, "Y"])
        elif et in _RED_EVENT_TYPES:
            ev_red[side] += 1
            cards_at.append([m_int, side, "R"])

    entry: dict[str, Any] = {
        "referee": name,
        "yellow": stats_map.get("yellow_cards", ev_yellow),
        "red": stats_map.get("red_cards", ev_red),
        "fouls": stats_map.get("fouls"),
    }
    shots = _flatten_shots(shots_data)
    if shots:
        pens = [0, 0]
        for s in shots:
            if s.get("situation") == "Penalty":
                pens[0 if s.get("team_id") == home_team_id else 1] += 1
        entry["penalties"] = pens
    if events and all_have_minutes:
        entry["cards_at"] = sorted(cards_at, key=lambda c: c[0])
    return entry


# ---------- Tier 1: match_extras.json ----------------------------------------

_CURATED_STATS: tuple[tuple[str, str], ...] = (
    ("possession", "BallPossesion"),
    ("shots_on_target", "ShotsOnTarget"),
    ("shots_inside_box", "shots_inside_box"),
    ("big_chances", "big_chance"),
    ("big_chances_missed", "big_chance_missed_title"),
    ("corners", "corners"),
    ("saves", "keeper_saves"),
    ("accurate_passes", "accurate_passes"),
    ("touches_opp_box", "touches_opp_box"),
)


def _round_opt(val: Any, ndigits: int = 3) -> int | float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return round(f, ndigits)


def _minute_num(val: Any) -> int | float:
    f = float(val)
    return int(f) if f.is_integer() else round(f, 2)


def parse_match_extras(
    home_team_id: str,
    *,
    shots_data: dict[str, Any] | None = None,
    stats_data: dict[str, Any] | None = None,
    momentum_data: dict[str, Any] | None = None,
    advanced_data: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Extract compact Tier 1 extras (momentum, shot coords, team stats, advanced)."""
    entry: dict[str, Any] = {}

    pts = (momentum_data or {}).get("points") or []
    if pts:
        entry["momentum"] = [
            [_minute_num(p["minute"]), int(round(float(p["value"])))]
            for p in pts
            if isinstance(p, dict) and p.get("minute") is not None and p.get("value") is not None
        ]

    shots = _flatten_shots(shots_data)
    if shots:
        rows = []
        for s in shots:
            side = 0 if s.get("team_id") == home_team_id else 1
            xgot = s.get("expected_goals_on_target")
            player_name = (s.get("player") or {}).get("name")
            rows.append([
                int(s.get("minute") or 0),
                side,
                _round_opt(s.get("x"), 1),
                _round_opt(s.get("y"), 1),
                _round_opt(s.get("expected_goals") or 0.0, 3),
                _round_opt(xgot, 3) if xgot is not None else None,
                1 if s.get("event_type") == "Goal" else 0,
                1 if s.get("is_own_goal") else 0,
                1 if s.get("is_on_target") else 0,
                s.get("situation"),
                s.get("shot_type"),
                player_name,
            ])
        entry["shots"] = sorted(rows, key=lambda r: r[0])

    stats_map = _all_stats_map(stats_data)
    curated_stats = {dst: stats_map[src] for dst, src in _CURATED_STATS if src in stats_map}
    if curated_stats:
        entry["stats"] = curated_stats

    teams = (advanced_data or {}).get("teams") or []
    if len(teams) == 2 and all(isinstance(t, dict) for t in teams):
        if (teams[0].get("team") or {}).get("id") == home_team_id:
            th, ta = teams[0], teams[1]
        elif (teams[1].get("team") or {}).get("id") == home_team_id:
            th, ta = teams[1], teams[0]
        else:
            th, ta = teams[0], teams[1]

        def pair(section: str | None, key: str, ndigits: int = 3) -> list[int | float | None]:
            if section is None:
                return [_round_opt(th.get(key), ndigits), _round_opt(ta.get(key), ndigits)]
            sh = (th.get(section) or {}).get(key)
            sa = (ta.get(section) or {}).get(key)
            return [_round_opt(sh, ndigits), _round_opt(sa, ndigits)]

        entry["advanced"] = {
            "actions": pair(None, "actions", 0),
            "xt": pair("possession_value", "xt_total", 4),
            "vaep": pair("possession_value", "vaep_total", 4),
            "vaep_off": pair("possession_value", "vaep_offensive", 4),
            "vaep_def": pair("possession_value", "vaep_defensive", 4),
            "pv": pair("possession_value", "pv_total", 4),
            "ppda": pair("defending", "ppda", 2),
            "field_tilt": pair("territory", "field_tilt", 1),
            "possession_pct": pair("territory", "possession_pct", 1),
            "high_turnovers": pair("defending", "high_turnovers", 0),
            "counterpress_5s": pair("defending", "counterpress_regains_5s", 0),
            "final_third_entries": pair("territory", "final_third_entries", 0),
            "box_entries": pair("territory", "box_entries", 0),
            "progressive_passes": pair("passing", "progressive_passes", 0),
            "progressive_carries": pair("carrying", "progressive_carries", 0),
            "passes_into_box": pair("passing", "passes_into_box", 0),
            "sca": pair("creation", "sca", 0),
            "gca": pair("creation", "gca", 0),
            "xag": pair("creation", "xag", 3),
            "passes_per_sequence": pair("tempo", "passes_per_sequence", 2),
            "direct_speed": pair("tempo", "direct_speed", 2),
            "buildup_attacks": pair("tempo", "buildup_attacks", 0),
            "direct_attacks": pair("tempo", "direct_attacks", 0),
        }

    return entry or None


def load_match_extras(path: Path = MATCH_EXTRAS_PATH) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_match_extras(data: dict[str, Any], path: Path = MATCH_EXTRAS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(temp, path)


# ---------- Tier 2: lineups.json ---------------------------------------------

LINEUPS_FORMAT = 2
"""Entries carrying ``"v": 2`` hold the per-player enrichment (row element 12)."""

# Per-player match stats kept from ``/players`` (short key -> PitchAPI key).
# Pairs keep ``[value, total]`` (accurate of attempted, won of contested).
_PLAYER_STAT_KEYS: dict[str, str] = {
    "tch": "touches",
    "box": "touches_opp_box",
    "pas": "accurate_passes",
    "lb": "long_balls_accurate",
    "kp": "chances_created",
    "bcc": "big_chance_created_team_title",
    "ft": "passes_into_final_third",
    "drb": "dribbles_succeeded",
    "dsp": "dispossessed",
    "sh": "total_shots",
    "sot": "ShotsOnTarget",
    "tkl": "matchstats.headers.tackles",
    "int": "interceptions",
    "rec": "recoveries",
    "clr": "clearances",
    "blk": "shot_blocks",
    "dpast": "dribbled_past",
    "dw": "duel_won",
    "dl": "duel_lost",
    "aer": "aerials_won",
    "gdw": "ground_duels_won",
    "fls": "fouls",
    "fld": "was_fouled",
    "sav": "saves",
    "gpr": "goals_prevented",
    "gc": "goals_conceded",
    "err": "errors_led_to_shot",
}
_STAT_BY_PITCH_KEY = {v: k for k, v in _PLAYER_STAT_KEYS.items()}


def _player_match_stats(groups: list[Any]) -> dict[str, Any]:
    """Compact ``{short: value | [value, total]}`` from every ``/players`` stat group."""
    out: dict[str, Any] = {}
    for g in groups or []:
        if not isinstance(g, dict) or not isinstance(g.get("stats"), dict):
            continue
        for item in g["stats"].values():
            if not isinstance(item, dict):
                continue
            short = _STAT_BY_PITCH_KEY.get(item.get("key"))
            stat = item.get("stat")
            if short is None or short in out or not isinstance(stat, dict):
                continue
            val = stat.get("value")
            if val is None:
                continue
            val = _round_opt(val, 2) if isinstance(val, float) else val
            total = stat.get("total")
            out[short] = [val, total] if isinstance(total, (int, float)) else val
    return out


def _minute_label(e: dict[str, Any]) -> str | None:
    minute = e.get("minute")
    if not isinstance(minute, (int, float)):
        return None
    added = e.get("minute_added")
    base = str(int(minute))
    return f"{base}+{int(added)}" if isinstance(added, (int, float)) and added > 0 else base


def _player_events(events_data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """player_id -> goals, cards and substitution from ``/events``.

    ``g`` goal minutes (``pen`` the penalty ones), ``og`` own goals, ``y``/``r``
    card minutes (a second yellow appears in both), ``on``/``off`` the minute a
    player came on or went off, ``for`` the player they swapped with.
    """
    out: dict[str, dict[str, Any]] = {}
    # Each goal carries the score just before it, so every real goal has its own. /events
    # sometimes repeats a goal a minute later with the same score (Brann - Kristiansund
    # 2026, Laegreid 90+3 and 90+4 for one goal); the repeat is dropped.
    goal_scores: set[tuple[Any, Any]] = set()
    for e in (events_data or {}).get("events") or []:
        if not isinstance(e, dict):
            continue
        kind = e.get("event_type")
        pid = (e.get("player") or {}).get("id")
        label = _minute_label(e)
        if not pid or label is None:
            continue
        if kind == "goal" and e.get("score_home") is not None and e.get("score_away") is not None:
            before = (e["score_home"], e["score_away"])
            if before in goal_scores:
                continue
            goal_scores.add(before)
        rec = out.setdefault(pid, {})
        if kind == "goal":
            if e.get("is_own_goal"):
                rec.setdefault("og", []).append(label)
            else:
                rec.setdefault("g", []).append(label)
                if e.get("is_penalty"):
                    rec.setdefault("pen", []).append(label)
        elif kind == "yellowcard":
            rec.setdefault("y", []).append(label)
        elif kind == "redcard":
            rec.setdefault("r", []).append(label)
        elif kind == "substitution":
            in_pid = (e.get("sub_in_player") or {}).get("id")
            rec["off"] = label
            if in_pid:
                rec["for"] = in_pid
                inc = out.setdefault(in_pid, {})
                inc["on"] = label
                inc["for"] = pid
    return {pid: rec for pid, rec in out.items() if rec}


def _extract_top_stat(top_stats: dict[str, Any], key: str) -> Any:
    for item in top_stats.values():
        if isinstance(item, dict) and item.get("key") == key:
            stat = item.get("stat")
            if isinstance(stat, dict):
                return stat.get("value")
    return None


def parse_lineups(
    lineups_data: dict[str, Any] | None,
    players_data: list[dict[str, Any]] | None = None,
    adv_players_data: dict[str, Any] | None = None,
    events_data: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Merge ``/lineups``, ``/players``, ``/advanced/players`` and ``/events`` into compact tuples.

    Each player row is:
    ``[player_id, name, pos_id, shirt, rating, mins, goals, assists, xg, xa, vaep, xt, ext]``

    ``ext`` (format 2, only when ``/events`` was read) holds ``c`` 1 for the
    captain, ``xy`` the lineup's pitch position, the ``_player_events`` keys
    and ``s``, the ``_PLAYER_STAT_KEYS`` match stats.
    """
    if not isinstance(lineups_data, dict):
        return None
    if not lineups_data.get("home") and not lineups_data.get("away"):
        return None

    pl_map: dict[str, dict[str, Any]] = {}
    for p in players_data or []:
        if not isinstance(p, dict):
            continue
        pid = (p.get("player") or {}).get("id")
        if not pid:
            continue
        top: dict[str, Any] = {}
        for g in p.get("stats") or []:
            if isinstance(g, dict) and g.get("key") == "top_stats" and isinstance(g.get("stats"), dict):
                top = g["stats"]
                break
        pl_map[pid] = {
            "rating": _round_opt(_extract_top_stat(top, "rating_title"), 2),
            "mins": _parse_stat_int(_extract_top_stat(top, "minutes_played")),
            "goals": _parse_stat_int(_extract_top_stat(top, "goals")),
            "assists": _parse_stat_int(_extract_top_stat(top, "assists")),
            "xg": _round_opt(_extract_top_stat(top, "expected_goals"), 3),
            "xa": _round_opt(_extract_top_stat(top, "expected_assists"), 3),
            "s": _player_match_stats(p.get("stats") or []),
        }

    adv_map: dict[str, dict[str, Any]] = {}
    for p in (adv_players_data or {}).get("players") or []:
        if not isinstance(p, dict):
            continue
        pid = (p.get("player") or {}).get("id")
        if not pid:
            continue
        pv = p.get("possession_value") or {}
        adv_map[pid] = {
            "mins": _parse_stat_int(p.get("minutes_played")),
            "vaep": _round_opt(pv.get("vaep_total"), 4),
            "xt": _round_opt(pv.get("xt_total"), 4),
        }

    enriched = isinstance(events_data, dict) and isinstance(events_data.get("events"), list)
    ev_map = _player_events(events_data) if enriched else {}

    def build_side(side_data: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(side_data, dict):
            return None

        def pack(rows: list[dict[str, Any]]) -> list[list[Any]]:
            out: list[list[Any]] = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                pid = r.get("player_id")
                pm = pl_map.get(pid, {})
                am = adv_map.get(pid, {})
                mins = pm.get("mins") if pm.get("mins") is not None else am.get("mins")
                out.append([
                    pid,
                    r.get("name"),
                    r.get("position_id"),
                    r.get("shirt_number"),
                    pm.get("rating"),
                    mins,
                    pm.get("goals"),
                    pm.get("assists"),
                    pm.get("xg"),
                    pm.get("xa"),
                    am.get("vaep"),
                    am.get("xt"),
                ])
                if enriched:
                    ext: dict[str, Any] = dict(ev_map.get(pid, {}))
                    if r.get("is_captain"):
                        ext["c"] = 1
                    px, py = r.get("pitch_x"), r.get("pitch_y")
                    if isinstance(px, (int, float)) and isinstance(py, (int, float)) and (px or py):
                        ext["xy"] = [round(px, 3), round(py, 3)]
                    if pm.get("s"):
                        ext["s"] = pm["s"]
                    out[-1].append(ext)
            return out

        return {
            "formation": side_data.get("formation"),
            "coach": (side_data.get("coach") or {}).get("name"),
            "confirmed": bool(side_data.get("confirmed")),
            "starters": pack(side_data.get("starters") or []),
            "subs": pack(side_data.get("subs") or []),
        }

    out = {
        "home": build_side(lineups_data.get("home")),
        "away": build_side(lineups_data.get("away")),
    }
    if not (out["home"] or out["away"]):
        return None
    if enriched:
        out["v"] = LINEUPS_FORMAT
    return out


def load_lineups(path: Path = LINEUPS_PATH) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"matches": {}, "none": []}


def save_lineups(data: dict[str, Any], path: Path = LINEUPS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(temp, path)


# ---------- Player info: player_info.json ---------------------------------------

def parse_player_info(data: dict[str, Any] | None) -> list[Any] | None:
    """``/v1/players/{id}`` -> ``[short_name, country_code]`` (ISO 3166 alpha-3 as PitchAPI gives it)."""
    if not isinstance(data, dict) or not data.get("id"):
        return None
    return [data.get("short_name") or data.get("name"), data.get("country_code")]


def lineup_player_ids(lineups: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for entry in (lineups.get("matches") or {}).values():
        for side in ("home", "away"):
            sd = entry.get(side) or {}
            for row in sd.get("starters", []) + sd.get("subs", []):
                if row and row[0]:
                    ids.add(row[0])
    return ids


def update_player_info(
    *,
    key: str,
    lineups_path: Path = LINEUPS_PATH,
    info_path: Path = PLAYER_INFO_PATH,
    delay: float = 0.05,
    limit: int | None = None,
    fetch: Callable[[str], Any] | None = None,
) -> int:
    """Fetch nationality and short name for every lineup player not yet in ``player_info.json``."""
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    todo = sorted(lineup_player_ids(load_lineups(lineups_path)) - set(info))
    if limit is not None:
        todo = todo[:limit]
    get = fetch or (lambda pid: _get(f"/v1/players/{pid}", key=key))
    added = 0
    for pid in todo:
        try:
            row = parse_player_info(get(pid))
        except PitchAPIError as exc:
            print(f"  {pid}: {exc}")
            if exc.status == 401 or exc.code == "DAILY_QUOTA_EXCEEDED":
                break
            continue
        if row is not None:
            info[pid] = row
            added += 1
        if delay > 0:
            time.sleep(delay)
    if added:
        info_path.parent.mkdir(parents=True, exist_ok=True)
        temp = info_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(info, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        os.replace(temp, info_path)
    return added


# ---------- Live bundle fetch & incremental refresh --------------------------

def _elapsed_str(match: Match, now: datetime) -> str:
    """Minutes elapsed since kickoff as '+118m', or '?' when kickoff is unknown."""
    ko = _kickoff(match)
    if ko is None:
        return "?"
    return f"+{int((now - ko).total_seconds() // 60)}m"


def _ahead_str(match: Match, now: datetime) -> str:
    """Minutes left to kickoff as '-62m', or '?' when kickoff is unknown."""
    ko = _kickoff(match)
    if ko is None:
        return "?"
    return f"-{int((ko - now).total_seconds() // 60)}m"


def _get_optional(path: str, *, key: str) -> Any:
    """GET an optional endpoint, returning None on HTTP 404."""
    try:
        return _get(path, key=key)
    except PitchAPIError as exc:
        if exc.status == 404:
            return None
        raise


def fetch_match_bundle(
    pitch_match_id: str,
    *,
    key: str,
    include_core: bool = True,
    include_extras: bool = True,
    include_lineups: bool = True,
) -> dict[str, Any]:
    """Fetch all requested PitchAPI resources for one finished match."""
    bundle: dict[str, Any] = {}
    if include_core:
        bundle["match"] = _get(f"/v1/matches/{pitch_match_id}", key=key)
        bundle["events"] = _get_optional(f"/v1/matches/{pitch_match_id}/events", key=key)
    if include_core or include_extras:
        bundle["shots"] = _get_optional(f"/v1/matches/{pitch_match_id}/shots", key=key)
        bundle["stats"] = _get_optional(f"/v1/matches/{pitch_match_id}/stats", key=key)
    if include_extras:
        bundle["momentum"] = _get_optional(f"/v1/matches/{pitch_match_id}/momentum", key=key)
        bundle["advanced"] = _get_optional(f"/v1/matches/{pitch_match_id}/advanced", key=key)
    if include_lineups:
        if "events" not in bundle:
            bundle["events"] = _get_optional(f"/v1/matches/{pitch_match_id}/events", key=key)
        bundle["lineups"] = _get_optional(f"/v1/matches/{pitch_match_id}/lineups", key=key)
        bundle["players"] = _get_optional(f"/v1/matches/{pitch_match_id}/players", key=key)
        bundle["advanced_players"] = _get_optional(f"/v1/matches/{pitch_match_id}/advanced/players", key=key)
    return bundle


# A played match PitchAPI has not finished or rated yet is asked again on every
# refresh; after this long it is recorded in `none` and left alone.
EXTRAS_GIVE_UP_DAYS = 3


def update_match_extras(
    matches: list[Match],
    season: int,
    extras_path: Path = MATCH_EXTRAS_PATH,
    *,
    key: str | None = None,
    now: datetime | None = None,
    season_matches: list[dict[str, Any]] | None = None,
    fetch_bundle: Callable[[str], dict[str, Any]] | None = None,
) -> int:
    """PitchAPI's team extras (shots, stats, momentum, advanced) for every played
    Eliteserien match of `matches` without them: the xT the goals model reads
    (elo-v20.0, `pipeline.threat_table`). Touches nothing else: xG, cards and
    referees stay fotmob's. A match without xT yet is asked again on the next
    run, until EXTRAS_GIVE_UP_DAYS after kickoff. Never raises on API errors;
    returns the number of matches added."""
    resolved_key = key or api_key()
    if not resolved_key and fetch_bundle is None:
        return 0
    now = now or datetime.now(timezone.utc)
    data = load_match_extras(extras_path)
    todo = [m for m in matches if m.played and m.match_id not in data["matches"] and m.match_id not in data["none"]]
    if not todo:
        return 0
    try:
        p_matches = season_matches if season_matches is not None else fetch_season_matches(season, key=resolved_key or "")
    except FetchError as exc:
        print(f"  PitchAPI extras skipped: {exc}")
        return 0
    idx = match_index(p_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    bundle_fn = fetch_bundle or (lambda pid: fetch_match_bundle(pid, key=resolved_key or "", include_core=False,
                                                                include_lineups=False))
    added = 0
    changed = False
    for match in todo:
        pm = find_pitch_match(match, idx, s_idx)
        entry = None
        if pm is not None and (pm.get("status") or "").lower() in ("finished", "awarded"):
            try:
                bundle = bundle_fn(pm["id"])
            except FetchError as exc:
                print(f"  PitchAPI extras for {match.match_id} skipped: {exc}")
                continue
            home_tid = str((pm.get("home_team") or {}).get("id") or "")
            entry = parse_match_extras(home_tid, shots_data=bundle.get("shots"), stats_data=bundle.get("stats"),
                                       momentum_data=bundle.get("momentum"), advanced_data=bundle.get("advanced"))
        has_xt = bool(entry and (entry.get("advanced") or {}).get("xt"))
        kickoff = _kickoff(match)
        gave_up = kickoff is not None and now - kickoff > timedelta(days=EXTRAS_GIVE_UP_DAYS)
        if has_xt or (entry and gave_up):
            data["matches"][match.match_id] = entry
            added += 1
            changed = True
        elif gave_up:
            data["none"].append(match.match_id)
            changed = True
    if changed:
        save_match_extras(data, extras_path)
    return added


def update_played_lineups(
    matches: list[Match],
    season: int,
    path: Path = LINEUPS_PATH,
    *,
    key: str | None = None,
    now: datetime | None = None,
    season_matches: list[dict[str, Any]] | None = None,
    fetch: Callable[[str], tuple[Any, Any]] | None = None,
) -> int:
    """The lineup, with each player's FotMob rating and minutes, of every played Eliteserien match of `matches`
    not in ``lineups.json`` yet: the usual XIs and career ratings the lineup term reads (v9.0, `model.lineup`).
    Two calls a match (``/lineups``, ``/players``). A match whose ratings are not in yet is asked again on the
    next run, until EXTRAS_GIVE_UP_DAYS after kick-off, then kept as it is (or listed in ``none`` without a
    lineup). Entries already there are never rewritten. Never raises on API errors; returns the number added."""
    resolved_key = key or api_key()
    if not resolved_key and fetch is None:
        return 0
    now = now or datetime.now(timezone.utc)
    data = load_lineups(path)
    data.setdefault("none", [])
    todo = [m for m in matches if m.played and m.match_id not in data["matches"] and m.match_id not in data["none"]]
    if not todo:
        return 0
    try:
        p_matches = season_matches if season_matches is not None else fetch_season_matches(season, key=resolved_key or "")
    except FetchError as exc:
        print(f"  PitchAPI lineups skipped: {exc}")
        return 0
    idx = match_index(p_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    get = fetch or (lambda pid: (_get_optional(f"/v1/matches/{pid}/lineups", key=resolved_key or ""),
                                 _get_optional(f"/v1/matches/{pid}/players", key=resolved_key or "")))
    added, changed = 0, False
    for match in todo:
        pm = find_pitch_match(match, idx, s_idx)
        entry = None
        if pm is not None and (pm.get("status") or "").lower() in ("finished", "awarded"):
            try:
                lineups_data, players = get(pm["id"])
            except FetchError as exc:
                print(f"  PitchAPI lineup for {match.match_id} skipped: {exc}")
                continue
            entry = parse_lineups(lineups_data, players.get("players") if isinstance(players, dict) else players)
        elif pm is not None:
            print(f"  [latency] lineup {match.match_id} ({match.home}-{match.away}) {_elapsed_str(match, now)}: "
                  f"PitchAPI not ready (status={pm.get('status')})")
        rated = bool(entry) and all(
            any(isinstance(row[4], (int, float)) for row in (entry.get(side) or {}).get("starters") or [])
            for side in ("home", "away"))
        kickoff = _kickoff(match)
        gave_up = kickoff is not None and now - kickoff > timedelta(days=EXTRAS_GIVE_UP_DAYS)
        if entry and not rated and not gave_up:
            print(f"  [latency] lineup {match.match_id} ({match.home}-{match.away}) {_elapsed_str(match, now)}: "
                  "PitchAPI has no player ratings yet")
        if rated or (entry and gave_up):
            if rated:
                print(f"  [latency] lineup {match.match_id} ({match.home}-{match.away}) {_elapsed_str(match, now)} "
                      "via PitchAPI")
            data["matches"][match.match_id] = entry
            added, changed = added + 1, True
        elif gave_up:
            data["none"].append(match.match_id)
            changed = True
    if changed:
        save_lineups(data, path)
    return added


# How long before kick-off to start asking for the confirmed XIs: PitchAPI serves a predicted XI until the
# clubs name theirs, about an hour before. The refresh runs every 15 minutes and asks again until kick-off,
# so a late change replaces the first.
CONFIRMED_AHEAD = timedelta(minutes=90)

# Statuses of a match that will not finish today. Not seen in PitchAPI's data yet (2026 had no postponement
# after the switch), so the set names the usual spellings; any of them stops the polling and the FotMob fallback.
# A match paused or delayed (pyro, a protest) still finishes today, so "interrupted", "suspended" and "delayed"
# are not in it: it is polled on.
OFF_STATUSES = frozenset({"postponed", "cancelled", "canceled", "abandoned"})


def parse_confirmed_lineup(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """``/v1/matches/{id}/lineups`` before kick-off -> ``{home, away}`` with ``formation`` and ``starters``
    (``[player_id, name, position_id, shirt]``, the played lineups' first four fields), or None until both
    sides are confirmed with eleven placed starters (before that PitchAPI serves ``lineup_type: predicted``)."""
    out: dict[str, Any] = {}
    for side in ("home", "away"):
        data_side = (data or {}).get(side) or {}
        if not data_side.get("confirmed"):
            return None
        starters = [[p.get("player_id"), p.get("name"), p.get("position_id"), p.get("shirt_number")]
                    for p in data_side.get("starters") or [] if isinstance(p, dict)]
        if len(starters) != 11 or not all(r[0] and isinstance(r[2], int) for r in starters):
            return None
        out[side] = {"formation": data_side.get("formation"), "starters": starters}
    return out


def update_confirmed_lineups(
    matches: list[Match],
    season: int,
    path: Path = CONFIRMED_LINEUPS_PATH,
    *,
    key: str | None = None,
    now: datetime | None = None,
    season_matches: list[dict[str, Any]] | None = None,
    fetch: Callable[[str], dict[str, Any]] | None = None,
) -> int:
    """Record the confirmed XIs of the Eliteserien matches kicking off within CONFIRMED_AHEAD: one ``/lineups``
    call a match a run, until kick-off. Returns how many changed (a first confirmation, or a late change). The
    model prices a fixture with them once both are in (`pipeline.fixture_lineups`). Never raises on API errors."""
    resolved_key = key or api_key()
    if not resolved_key and fetch is None:
        return 0
    now = now or datetime.now(timezone.utc)
    due = []
    for m in matches:
        kickoff = None if m.played else _kickoff(m)
        if kickoff is not None and timedelta(0) <= kickoff - now <= CONFIRMED_AHEAD:
            due.append(m)
    if not due:
        return 0
    try:
        p_matches = season_matches if season_matches is not None else fetch_season_matches(season, key=resolved_key or "")
    except FetchError as exc:
        print(f"  PitchAPI confirmed lineups skipped: {exc}")
        return 0
    idx = match_index(p_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    get = fetch or (lambda pid: _get(f"/v1/matches/{pid}/lineups", key=resolved_key or ""))
    data = load_lineups(path)
    changed = 0
    for m in due:
        pm = find_pitch_match(m, idx, s_idx)
        if pm is None:
            print(f"  confirmed lineup {m.match_id}: not found at PitchAPI")
            continue
        try:
            raw = get(pm["id"])
        except FetchError as exc:
            print(f"  confirmed lineup {m.match_id}: {exc}")
            continue
        entry = parse_confirmed_lineup(raw)
        if entry is None:
            kinds = "/".join(str(((raw or {}).get(side) or {}).get("lineup_type")) for side in ("home", "away"))
            print(f"  [latency] confirmed lineup {m.match_id} ({m.home}-{m.away}) {_ahead_str(m, now)}: not yet ({kinds})")
            continue
        old = data["matches"].get(m.match_id) or {}
        if {k: old.get(k) for k in ("home", "away")} == entry:
            continue
        data["matches"][m.match_id] = {**entry, "checked": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        changed += 1
        print(f"  [latency] confirmed lineup {m.match_id} ({m.home}-{m.away}) {_ahead_str(m, now)} via PitchAPI"
              f"{' (changed)' if old else ''}")
    if changed:
        save_lineups(data, path)
    return changed


def update_eliteserien_details(
    matches: list[Match],
    season: int,
    *,
    data_dir: Path = Path("data"),
    key: str | None = None,
    now: datetime | None = None,
    delay: float = 0.05,
    refetch_hours: tuple[float, ...] = REFETCH_HOURS,
    season_matches: list[dict[str, Any]] | None = None,
    fetch_bundle: Callable[[str], dict[str, Any]] | None = None,
) -> int:
    """Add or refresh PitchAPI details for newly played or pending Eliteserien matches.

    Honours the same ``pending`` / ``REFETCH_HOURS`` schedule in ``xg.json`` as
    ``fotmob.update_xg``. Any match missing from PitchAPI or failing to fetch is
    left untouched so ``fotmob.update_xg`` picks it up immediately afterward.
    Never raises on API/network errors.
    """
    resolved_key = key or api_key()
    if not resolved_key and fetch_bundle is None and season_matches is None:
        return 0

    now = now or datetime.now(timezone.utc)
    xg_path = data_dir / XG_PATH.name
    ref_path = data_dir / REFEREES_PATH.name
    red_path = data_dir / RED_CARDS_PATH.name
    shots_path = data_dir / SHOTS_PATH.name
    extras_path = data_dir / MATCH_EXTRAS_PATH.name
    lineups_path = data_dir / LINEUPS_PATH.name

    xg_data = load_xg(xg_path)
    pending = xg_data.setdefault("pending", {})

    # Determine which played matches are actually due before making any network calls.
    due_matches: list[tuple[Match, list[datetime], bool]] = []
    marked = False
    for match in matches:
        if not match.played:
            continue
        is_known = match.match_id in xg_data["matches"] or match.match_id in xg_data["none"]
        kickoff = _kickoff(match)
        refetches = [kickoff + timedelta(hours=MATCH_HOURS + h) for h in refetch_hours] if kickoff else []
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
        due_matches.append((match, refetches, is_known))

    if not due_matches:
        if marked:
            save_xg(xg_data, xg_path)
        return 0

    try:
        p_matches = season_matches if season_matches is not None else fetch_season_matches(season, key=resolved_key or "")
    except FetchError as exc:
        print(f"  PitchAPI details skipped: {exc}")
        if marked:
            save_xg(xg_data, xg_path)
        return 0

    idx = match_index(p_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    ref_data = load_referees(ref_path)
    red_data = load_red_cards(red_path)
    shots_data = load_shots(shots_path)
    extras_data = load_match_extras(extras_path)
    lineups_data = load_lineups(lineups_path)

    added = 0
    ref_changed = red_changed = shots_changed = extras_changed = lineups_changed = False
    bundle_fn = fetch_bundle or (lambda pid: fetch_match_bundle(pid, key=resolved_key or ""))

    for match, refetches, is_known in due_matches:
        pm = find_pitch_match(match, idx, s_idx)
        elapsed = _elapsed_str(match, now)
        if pm is None or (pm.get("status") or "").lower() not in ("finished", "awarded"):
            status_lbl = pm.get("status") if pm is not None else "missing"
            print(
                f"  [latency] {match.match_id} ({match.home}-{match.away}) {elapsed}: "
                f"PitchAPI not ready (status={status_lbl}), leaving for FotMob"
            )
            continue
        try:
            bundle = bundle_fn(pm["id"])
        except FetchError as exc:
            print(f"  PitchAPI details for {match.match_id} skipped: {exc}")
            continue

        match_info = bundle.get("match") or pm
        home_tid = str((match_info.get("home_team") or pm.get("home_team") or {}).get("id") or "")
        xg_vals = parse_xg_details(home_tid, bundle.get("shots"), bundle.get("events"))
        if xg_vals is None:
            print(
                f"  [latency] {match.match_id} ({match.home}-{match.away}) {elapsed}: "
                "PitchAPI has no shots yet, leaving for FotMob"
            )
            continue

        prev_xg = xg_data["matches"].get(match.match_id)
        xg_data["matches"][match.match_id] = list(xg_vals)
        if match.match_id in xg_data["none"]:
            xg_data["none"].remove(match.match_id)

        ref_entry = parse_referee(match_info, bundle.get("shots"), bundle.get("events"), bundle.get("stats"))
        if ref_entry is not None:
            ref_data["matches"][match.match_id] = ref_entry
            if match.match_id in ref_data["none"]:
                ref_data["none"].remove(match.match_id)
            ref_changed = True

        reds = parse_reds(home_tid, bundle.get("events"))
        if reds is not None and red_data.get(match.match_id, []) != reds:
            if reds:
                red_data[match.match_id] = reds
            elif match.match_id in red_data:
                del red_data[match.match_id]
            red_changed = True

        m_shots = parse_shots(home_tid, bundle.get("shots"))
        if m_shots is not None and shots_data["matches"].get(match.match_id) != m_shots:
            shots_data["matches"][match.match_id] = m_shots
            if match.match_id in shots_data["none"]:
                shots_data["none"].remove(match.match_id)
            shots_changed = True

        extras_entry = parse_match_extras(
            home_tid,
            shots_data=bundle.get("shots"),
            stats_data=bundle.get("stats"),
            momentum_data=bundle.get("momentum"),
            advanced_data=bundle.get("advanced"),
        )
        if extras_entry is not None and extras_data["matches"].get(match.match_id) != extras_entry:
            extras_data["matches"][match.match_id] = extras_entry
            if match.match_id in extras_data["none"]:
                extras_data["none"].remove(match.match_id)
            extras_changed = True

        lin_entry = parse_lineups(
            bundle.get("lineups"),
            bundle.get("players"),
            bundle.get("advanced_players"),
            bundle.get("events"),
        )
        if lin_entry is not None and lineups_data["matches"].get(match.match_id) != lin_entry:
            lineups_data["matches"][match.match_id] = lin_entry
            if match.match_id in lineups_data["none"]:
                lineups_data["none"].remove(match.match_id)
            lineups_changed = True

        ready = ["shots"]
        missing_ep: list[str] = []
        for label, ok in (
            ("momentum", bool(extras_entry and extras_entry.get("momentum"))),
            ("advanced", bool(extras_entry and extras_entry.get("advanced"))),
            ("lineups", lin_entry is not None),
        ):
            (ready if ok else missing_ep).append(label)
        new_xg_str = f"{xg_vals[0]:.2f}-{xg_vals[1]:.2f}"
        if prev_xg is not None and len(prev_xg) >= 2:
            xg_str = f"{prev_xg[0]:.2f}-{prev_xg[1]:.2f} -> {new_xg_str}"
        else:
            xg_str = new_xg_str
        miss_part = f" missing=[{','.join(missing_ep)}]" if missing_ep else ""
        print(
            f"  [latency] {match.match_id} ({match.home}-{match.away}) {elapsed} "
            f"via PitchAPI: xg={xg_str} ready=[{','.join(ready)}]{miss_part}"
        )

        if any(moment > now for moment in refetches):
            pending[match.match_id] = _stamp(now)
        else:
            pending.pop(match.match_id, None)
        added += 1
        if delay > 0:
            time.sleep(delay)

    if added or marked:
        save_xg(xg_data, xg_path)
    if ref_changed:
        save_referees(ref_data, ref_path)
    if red_changed:
        save_red_cards(red_data, red_path)
    if shots_changed:
        save_shots(shots_data, shots_path)
    if extras_changed:
        save_match_extras(extras_data, extras_path)
    if lineups_changed:
        save_lineups(lineups_data, lineups_path)
        if resolved_key and fetch_bundle is None:
            try:
                update_player_info(key=resolved_key, lineups_path=lineups_path,
                                   info_path=data_dir / PLAYER_INFO_PATH.name, delay=delay)
            except Exception as exc:  # never fail the refresh on player info
                print(f"  PitchAPI player info skipped: {exc}")
    return added


def upcoming_referee_fetcher(
    matches: list[Match],
    season: int,
    *,
    key: str,
    season_matches: list[dict[str, Any]] | None = None,
    fotmob_fallback: Callable[[str], dict[str, Any]] | None = None,
    fetch_match: Callable[[str], dict[str, Any]] | None = None,
) -> Callable[[str], dict[str, Any]]:
    """Return a ``fetch(match_id)`` adapter for ``fotmob.update_upcoming_referees``.

    Reads ``referee`` from PitchAPI ``GET /v1/matches/{pid}`` and falls back to
    FotMob if the match is absent from PitchAPI or PitchAPI raises ``FetchError``.
    """
    fallback = fotmob_fallback or fetch_match_payload
    p_matches = season_matches if season_matches is not None else fetch_season_matches(season, key=key)
    idx = match_index(p_matches)
    s_idx = {(_stem(h), _stem(a)): pm for (h, a), pm in idx.items()}
    mid_to_pid: dict[str, str] = {}
    for m in matches:
        pm = find_pitch_match(m, idx, s_idx)
        if pm is not None:
            mid_to_pid[m.match_id] = pm["id"]
    get_match = fetch_match or (lambda pid: _get(f"/v1/matches/{pid}", key=key))

    def _fetch(match_id: str) -> dict[str, Any]:
        pid = mid_to_pid.get(match_id)
        if pid is None:
            print(f"  [latency] upcoming referee {match_id}: PitchAPI fallback -> FotMob (missing)")
            return fallback(match_id)
        try:
            info = get_match(pid)
        except FetchError as exc:
            print(f"  [latency] upcoming referee {match_id}: PitchAPI fallback -> FotMob ({exc})")
            return fallback(match_id)
        ref = str((info or {}).get("referee") or "").strip()
        print(f"  [latency] upcoming referee {match_id}: PitchAPI -> {ref or None!r}")
        return {"content": {"matchFacts": {"infoBox": {"Referee": {"text": ref} if ref else {}}}}}

    return _fetch
