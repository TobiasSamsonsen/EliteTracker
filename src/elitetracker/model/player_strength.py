"""Chronological, leak-free player usual-strength & starting-XI tracker.

Reads ``data/lineups.json`` strictly in chronological order: every match's
starting-XI strength and club-baseline delta are computed *before* that match's
stats are observed, so there is zero lookahead leakage.

Display & research only: nothing in the shipped rating model or season
simulation reads this module.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from elitetracker.normalize.matches import Match
from elitetracker.sources.pitchapi import LINEUPS_PATH, load_lineups


@dataclass(frozen=True)
class PlayerStrengthConfig:
    decay: float = 0.94          # per-appearance decay on a player's accumulated minutes/totals
    prior_mins: float = 540.0    # Empirical Bayes prior weight in minutes (6 full matches)
    club_decay: float = 0.85     # EWMA decay for a club's rolling baseline starting XI
    unseen_penalty: float = 0.0  # SDs below league starter mean for unseen/low-minute prior
    season_carry: float = 0.70   # offseason carry factor on accumulated effective minutes
    regularity_window: int = 8   # recent club matches for squad-continuity / rotation score


@dataclass(frozen=True)
class MatchXISnapshot:
    match_id: str
    date: str
    season: int
    home: str
    away: str
    home_rating: float
    away_rating: float
    home_vaep90: float
    away_vaep90: float
    home_xt90: float
    away_xt90: float
    home_composite: float
    away_composite: float
    home_regularity: float | None
    away_regularity: float | None
    home_delta_rating: float
    away_delta_rating: float
    home_delta_vaep90: float
    away_delta_vaep90: float
    home_delta_xt90: float
    away_delta_xt90: float
    home_delta_composite: float
    away_delta_composite: float
    home_known_mins: float
    away_known_mins: float


class _RunningStats:
    """Welford online mean & standard deviation with cold-start defaults."""

    def __init__(self, default_mean: float, default_sd: float, min_n: int = 30) -> None:
        self.default_mean = default_mean
        self.default_sd = default_sd
        self.min_n = min_n
        self.n = 0
        self.mean = 0.0
        self.m2 = 0.0

    def observe(self, x: float) -> None:
        self.n += 1
        d = x - self.mean
        self.mean += d / self.n
        self.m2 += d * (x - self.mean)

    def current(self) -> tuple[float, float]:
        if self.n < self.min_n:
            return self.default_mean, self.default_sd
        sd = math.sqrt(self.m2 / max(1, self.n - 1))
        return self.mean, max(sd, 1e-4)


@dataclass
class _PlayerState:
    player_id: str
    name: str
    is_gk: bool = False
    last_club: str = ""
    last_season: int = 0
    raw_mins: float = 0.0
    appearances: int = 0
    w_mins_rating: float = 0.0
    w_rating: float = 0.0
    w_mins_vaep: float = 0.0
    w_vaep90: float = 0.0
    w_mins_xt: float = 0.0
    w_xt90: float = 0.0


def _is_gk(pos_id: Any) -> bool:
    return pos_id in (0, 11)


def _season_of(match: Match) -> int:
    try:
        return int(match.date[:4])
    except (TypeError, ValueError):
        return 0


def _shrunk(weighted_sum: float, weighted_mins: float, prior_mean: float, prior_sd: float, cfg: PlayerStrengthConfig) -> float:
    prior_val = prior_mean - cfg.unseen_penalty * prior_sd
    return (cfg.prior_mins * prior_val + weighted_sum) / (cfg.prior_mins + weighted_mins)


def replay_player_strength(
    matches: Iterable[Match],
    lineups: dict[str, Any],
    config: PlayerStrengthConfig | None = None,
) -> tuple[dict[str, MatchXISnapshot], dict[str, dict[str, Any]]]:
    """Walk ``matches`` chronologically, returning pre-match XI snapshots and final player table."""
    cfg = config or PlayerStrengthConfig()
    players: dict[str, _PlayerState] = {}

    # Separate GK vs outfield running priors for VAEP/90 and xT/90; shared for rating.
    rs_rating = _RunningStats(6.85, 0.45)
    rs_vaep_out = _RunningStats(0.14, 0.25)
    rs_vaep_gk = _RunningStats(0.05, 0.20)
    rs_xt_out = _RunningStats(0.07, 0.12)
    rs_xt_gk = _RunningStats(0.01, 0.04)

    # Club rolling EWMA baselines: club -> {metric: value}
    club_base: dict[str, dict[str, float]] = {}
    # Club recent player minutes: club -> deque[dict[player_id, mins]]
    club_recent: dict[str, deque[dict[str, float]]] = {}

    snapshots: dict[str, MatchXISnapshot] = {}

    def player_usual(pid: str, pos_id: Any, season: int) -> tuple[float, float, float, float, float]:
        """Return (rating, vaep90, xt90, composite, prior_raw_mins) before kick-off."""
        st = players.get(pid)
        gk = st.is_gk if st is not None else _is_gk(pos_id)
        r_m, r_sd = rs_rating.current()
        v_m, v_sd = (rs_vaep_gk if gk else rs_vaep_out).current()
        x_m, x_sd = (rs_xt_gk if gk else rs_xt_out).current()

        if st is None:
            r_val = _shrunk(0.0, 0.0, r_m, r_sd, cfg)
            v_val = _shrunk(0.0, 0.0, v_m, v_sd, cfg)
            x_val = _shrunk(0.0, 0.0, x_m, x_sd, cfg)
            raw_m = 0.0
        else:
            carry = cfg.season_carry if (st.last_season and season > st.last_season) else 1.0
            r_val = _shrunk(st.w_rating * carry, st.w_mins_rating * carry, r_m, r_sd, cfg)
            v_val = _shrunk(st.w_vaep90 * carry, st.w_mins_vaep * carry, v_m, v_sd, cfg)
            x_val = _shrunk(st.w_xt90 * carry, st.w_mins_xt * carry, x_m, x_sd, cfg)
            raw_m = st.raw_mins

        comp = 0.50 * ((r_val - r_m) / r_sd) + 0.35 * ((v_val - v_m) / v_sd) + 0.15 * ((x_val - x_m) / x_sd)
        return r_val, v_val, x_val, comp, raw_m

    def side_regularity(club: str, starter_ids: list[str]) -> float | None:
        hist = club_recent.get(club)
        if not hist or len(hist) < 3 or not starter_ids:
            return None
        max_mins = len(hist) * 90.0
        totals: dict[str, float] = {}
        for match_mins in hist:
            for pid, mins in match_mins.items():
                totals[pid] = totals.get(pid, 0.0) + mins
        shares = [min(1.0, totals.get(pid, 0.0) / max_mins) for pid in starter_ids]
        return sum(shares) / len(shares)

    for match in sorted(matches, key=Match.sort_key):
        entry = lineups.get(match.match_id)
        if not entry:
            continue
        season = _season_of(match)
        home_side = entry.get("home") or {}
        away_side = entry.get("away") or {}
        h_starters = home_side.get("starters") or []
        a_starters = away_side.get("starters") or []
        if not h_starters or not a_starters:
            continue

        # 1. Pre-match snapshot (strictly before observing this match's stats)
        def eval_side(club: str, starters: list[list[Any]]) -> tuple[float, float, float, float, float | None, float]:
            rs, vs, xs, cs, kms = [], [], [], [], []
            pids = []
            for row in starters:
                pid, pos_id = row[0], row[2]
                pids.append(pid)
                r, v, x, c, km = player_usual(pid, pos_id, season)
                rs.append(r); vs.append(v); xs.append(x); cs.append(c); kms.append(km)
            n = len(starters)
            return (
                sum(rs) / n,
                sum(vs) / n,
                sum(xs) / n,
                sum(cs) / n,
                side_regularity(club, pids),
                sum(kms) / n,
            )

        hr, hv, hx, hc, hreg, hkm = eval_side(match.home, h_starters)
        ar, av, ax, ac, areg, akm = eval_side(match.away, a_starters)

        hb = club_base.get(match.home)
        ab = club_base.get(match.away)
        snapshots[match.match_id] = MatchXISnapshot(
            match_id=match.match_id,
            date=match.date,
            season=season,
            home=match.home,
            away=match.away,
            home_rating=round(hr, 4),
            away_rating=round(ar, 4),
            home_vaep90=round(hv, 4),
            away_vaep90=round(av, 4),
            home_xt90=round(hx, 4),
            away_xt90=round(ax, 4),
            home_composite=round(hc, 4),
            away_composite=round(ac, 4),
            home_regularity=round(hreg, 4) if hreg is not None else None,
            away_regularity=round(areg, 4) if areg is not None else None,
            home_delta_rating=round(hr - hb["rating"], 4) if hb else 0.0,
            away_delta_rating=round(ar - ab["rating"], 4) if ab else 0.0,
            home_delta_vaep90=round(hv - hb["vaep90"], 4) if hb else 0.0,
            away_delta_vaep90=round(av - ab["vaep90"], 4) if ab else 0.0,
            home_delta_xt90=round(hx - hb["xt90"], 4) if hb else 0.0,
            away_delta_xt90=round(ax - ab["xt90"], 4) if ab else 0.0,
            home_delta_composite=round(hc - hb["composite"], 4) if hb else 0.0,
            away_delta_composite=round(ac - ab["composite"], 4) if ab else 0.0,
            home_known_mins=round(hkm, 1),
            away_known_mins=round(akm, 1),
        )

        # 2. Update club rolling baselines with today's pre-match XI values
        for club, r, v, x, c in ((match.home, hr, hv, hx, hc), (match.away, ar, av, ax, ac)):
            prev = club_base.get(club)
            if prev is None:
                club_base[club] = {"rating": r, "vaep90": v, "xt90": x, "composite": c}
            else:
                d = cfg.club_decay
                club_base[club] = {
                    "rating": d * prev["rating"] + (1.0 - d) * r,
                    "vaep90": d * prev["vaep90"] + (1.0 - d) * v,
                    "xt90": d * prev["xt90"] + (1.0 - d) * x,
                    "composite": d * prev["composite"] + (1.0 - d) * c,
                }

        # 3. Post-match update of player states & running league priors
        if not match.played:
            continue

        for club, side_data in ((match.home, home_side), (match.away, away_side)):
            played_mins: dict[str, float] = {}
            all_rows = (side_data.get("starters") or []) + (side_data.get("subs") or [])
            for row in all_rows:
                pid, name, pos_id, _, rating, mins, _, _, _, _, vaep, xt = row[:12]
                if not pid or not mins or mins <= 0:
                    continue
                m_f = float(mins)
                played_mins[pid] = m_f
                st = players.get(pid)
                if st is None:
                    st = _PlayerState(player_id=pid, name=name or pid, is_gk=_is_gk(pos_id))
                    players[pid] = st
                elif name:
                    st.name = name
                if st.last_season and season > st.last_season:
                    st.w_mins_rating *= cfg.season_carry
                    st.w_rating *= cfg.season_carry
                    st.w_mins_vaep *= cfg.season_carry
                    st.w_vaep90 *= cfg.season_carry
                    st.w_mins_xt *= cfg.season_carry
                    st.w_xt90 *= cfg.season_carry

                st.w_mins_rating *= cfg.decay
                st.w_rating *= cfg.decay
                st.w_mins_vaep *= cfg.decay
                st.w_vaep90 *= cfg.decay
                st.w_mins_xt *= cfg.decay
                st.w_xt90 *= cfg.decay

                if rating is not None:
                    r_f = float(rating)
                    st.w_mins_rating += m_f
                    st.w_rating += r_f * m_f
                    if m_f >= 45.0:
                        rs_rating.observe(r_f)
                if vaep is not None:
                    v90 = float(vaep) * 90.0 / m_f
                    st.w_mins_vaep += m_f
                    st.w_vaep90 += v90 * m_f
                    if m_f >= 45.0:
                        (rs_vaep_gk if st.is_gk else rs_vaep_out).observe(v90)
                if xt is not None:
                    x90 = float(xt) * 90.0 / m_f
                    st.w_mins_xt += m_f
                    st.w_xt90 += x90 * m_f
                    if m_f >= 45.0:
                        (rs_xt_gk if st.is_gk else rs_xt_out).observe(x90)

                st.raw_mins += m_f
                st.appearances += 1
                st.last_club = club
                st.last_season = season

            q = club_recent.setdefault(club, deque(maxlen=cfg.regularity_window))
            q.append(played_mins)

    # Final player usual-strength table
    latest_season = max((st.last_season for st in players.values()), default=0)
    final_players: dict[str, dict[str, Any]] = {}
    for pid, st in players.items():
        r, v, x, c, _ = player_usual(pid, 11 if st.is_gk else 2, latest_season)
        final_players[pid] = {
            "name": st.name,
            "club": st.last_club,
            "is_gk": st.is_gk,
            "appearances": st.appearances,
            "minutes": int(round(st.raw_mins)),
            "rating": round(r, 3),
            "vaep90": round(v, 4),
            "xt90": round(x, 4),
            "composite": round(c, 4),
        }
    return snapshots, final_players


def load_player_strength(
    root: Path = Path("data/normalized"),
    *,
    lineups_path: Path | None = None,
    config: PlayerStrengthConfig | None = None,
) -> tuple[dict[str, MatchXISnapshot], dict[str, dict[str, Any]]]:
    """Load Eliteserien matches under ``root`` + ``lineups.json`` and replay player strength."""
    from elitetracker.pipeline import load_slices

    lpath = lineups_path or (root.parent / LINEUPS_PATH.name)
    lin = load_lineups(lpath)["matches"]
    matches = [m for s in load_slices(root) if s.league == "eliteserien" for m in s.matches]
    return replay_player_strength(matches, lin, config=config)
