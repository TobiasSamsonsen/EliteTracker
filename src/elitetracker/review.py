"""Compact per-season "Wrapped" review bundles built from existing static JSONs.

Reads the already-published reports and auxiliary payloads in `out_dir` and
writes `review-<season>.json` (~25-55 KB) containing both League Wrapped and
per-club ("Mitt lag") stats for Eliteserien and OBOS-ligaen. Older seasons
without PitchAPI players/styles or referee logs omit those optional sections
cleanly so the frontend degrades gracefully.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from elitetracker.pages import short_name

_LEAGUE_IDX = {"eliteserien": 0, "obosligaen": 1}
_MAX_SERIES_POINTS = 36
REVIEW_MIN_SEASON = 2026


def review_name(season: int) -> str:
    return f"review-{season}.json"


def _load_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _xg_points_exact(home_xg: float, away_xg: float) -> tuple[float, float]:
    """Expected points (home, away) from independent Poisson goals (0..12, normalised), matching explore-luck.js."""
    h_lam = max(0.0, float(home_xg))
    a_lam = max(0.0, float(away_xg))
    ph = math.exp(-h_lam)
    pa = math.exp(-a_lam)
    below = home = draw = home_mass = 0.0
    for k in range(13):
        if k:
            ph *= h_lam / k
            pa *= a_lam / k
        home += ph * below
        draw += ph * pa
        below += pa
        home_mass += ph
    mass = max(1e-12, home_mass * below)
    home /= mass
    draw /= mass
    return 3.0 * home + draw, 3.0 * (1.0 - home - draw) + draw


def _downsample_momentum(raw: Any, buckets: int = 30) -> list[int]:
    """Convert raw [[minute, val], ...] momentum points into `buckets` compact -100..100 integers."""
    if not isinstance(raw, list) or not raw:
        return []
    vals: list[list[float]] = [[] for _ in range(buckets)]
    for pt in raw:
        if isinstance(pt, list) and len(pt) >= 2 and pt[0] is not None and pt[1] is not None:
            minute = max(0, min(95, int(pt[0])))
            idx = min(buckets - 1, int((minute / 96.0) * buckets))
            vals[idx].append(float(pt[1]))
    out: list[int] = []
    for bucket in vals:
        if not bucket:
            out.append(0)
        else:
            # Preserve peak momentum direction while smoothing noise
            avg = sum(bucket) / len(bucket)
            out.append(max(-100, min(100, round(avg))))
    return out if any(v != 0 for v in out) else []


def _build_luck_model(
    out_dir: Path | None,
    slug: str,
    season: int,
    body: dict[str, Any],
    summary: dict[str, Any] | None,
    luck_shot_matches: dict[str, Any],
) -> tuple[dict[str, tuple[float, float]], tuple[float, float] | None]:
    """Replicate public/app/explore-luck.js (luckChances + luckTrend) for exact site luck numbers."""
    seasons_list = list((body.get("league") or {}).get("seasons") or [season])
    if season not in seasons_list:
        seasons_list.append(season)
    reports: list[dict[str, Any]] = []
    summary_seasons = (summary or {}).get("seasons") or {}
    for s in sorted(set(int(x) for x in seasons_list)):
        if s == season:
            reports.append(body)
            continue
        s_rep = (summary_seasons.get(str(s)) or {}).get(slug)
        if (not isinstance(s_rep, dict) or not s_rep.get("results")) and out_dir is not None:
            loaded = _load_json(out_dir / f"report-{s}.json")
            if isinstance(loaded, dict):
                s_rep = loaded.get(slug)
        if isinstance(s_rep, dict) and s_rep.get("results"):
            reports.append(s_rep)

    finishing: dict[int, dict[str, float]] = {}
    for rep in reports:
        s_num = int((rep.get("league") or {}).get("season") or 0)
        clubs: dict[str, list[float]] = {}
        goals = xg = 0.0
        for m in rep.get("results") or []:
            m_xg = m.get("xg")
            if m.get("home_goals") is None or not isinstance(m_xg, list) or len(m_xg) < 2 or m_xg[0] is None or m_xg[1] is None:
                continue
            for tid, sc, ch in (
                (str(m.get("home_id")), float(m["home_goals"]), float(m_xg[0])),
                (str(m.get("away_id")), float(m["away_goals"]), float(m_xg[1])),
            ):
                acc = clubs.setdefault(tid, [0.0, 0.0])
                acc[0] += sc
                acc[1] += ch
                goals += sc
                xg += ch
        if goals > 0 and xg > 0:
            div = math.log(goals / xg)
            finishing[s_num] = {tid: math.log(g / x) - div for tid, (g, x) in clubs.items() if g > 0 and x > 0}

    chances: dict[str, tuple[float, float]] = {}
    for rep in reports:
        s_num = int((rep.get("league") or {}).get("season") or 0)
        last = finishing.get(s_num - 1) or {}
        for m in rep.get("results") or []:
            m_xg = m.get("xg")
            if m.get("home_goals") is None or not isinstance(m_xg, list) or len(m_xg) < 2 or m_xg[0] is None or m_xg[1] is None:
                continue
            mid = str(m.get("match_id") or "")
            sh = math.exp(0.5 * last.get(str(m.get("home_id")), 0.0))
            sa = math.exp(0.5 * last.get(str(m.get("away_id")), 0.0))
            chances[mid] = _xg_points_exact(float(m_xg[0]) * sh, float(m_xg[1]) * sa)

    hist_rows: list[tuple[int, float, float]] = []  # (matches, xpts, gap)
    for rep in reports:
        rem = int((rep.get("model") or {}).get("matches_remaining") or 0)
        res = [m for m in (rep.get("results") or []) if m.get("home_goals") is not None]
        wxg = [m for m in res if isinstance(m.get("xg"), list) and len(m["xg"]) >= 2 and m["xg"][0] is not None and m["xg"][1] is not None]
        if rem != 0 or not res or len(wxg) / len(res) < 0.9:
            continue
        by_club: dict[str, list[float]] = {}  # [matches, pts, xpts, chances]
        for m in wxg:
            mid = str(m.get("match_id") or "")
            shot = luck_shot_matches.get(mid)
            plain = (float(shot[0]), float(shot[1])) if isinstance(shot, list) and len(shot) >= 2 else _xg_points_exact(float(m["xg"][0]), float(m["xg"][1]))
            scaled = (float(shot[2]), float(shot[3])) if isinstance(shot, list) and len(shot) >= 4 else chances.get(mid, plain)
            hg, ag = int(m["home_goals"]), int(m["away_goals"])
            for tid, sc, co, xp, ch in (
                (str(m.get("home_id")), hg, ag, plain[0], scaled[0]),
                (str(m.get("away_id")), ag, hg, plain[1], scaled[1]),
            ):
                acc = by_club.setdefault(tid, [0.0, 0.0, 0.0, 0.0])
                acc[0] += 1.0
                acc[1] += 3.0 if sc > co else (1.0 if sc == co else 0.0)
                acc[2] += xp
                acc[3] += ch
        for acc in by_club.values():
            if acc[0] > 0:
                hist_rows.append((int(acc[0]), acc[2], acc[1] - acc[3]))

    trend: tuple[float, float] | None = None
    if len(hist_rows) >= 3:
        xs = [xp / n for n, xp, _gap in hist_rows]
        ys = [gap / n for n, _xp, gap in hist_rows]
        mx = sum(xs) / len(xs)
        my = sum(ys) / len(ys)
        sxx = sum((v - mx) ** 2 for v in xs)
        b = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs))) / sxx if sxx else 0.0
        trend = (my - b * mx, b)
    return chances, trend


def _downsample_indices(n: int, limit: int, keep: set[int] | None = None) -> list[int]:
    if n <= limit:
        return list(range(n))
    chosen = {0, n - 1}
    if keep:
        chosen.update(i for i in keep if 0 <= i < n)
    step = (n - 1) / max(1, limit - 1)
    for k in range(limit):
        chosen.add(min(n - 1, round(k * step)))
    return sorted(chosen)


def _deterministic_shuffle(items: list[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: hashlib.sha256(f"{seed}:{item.get('team_id') or item.get('match_id')}".encode("utf-8")).hexdigest(),
    )


def _expected_pos(probs: list[float] | None) -> float | None:
    if not probs:
        return None
    total = sum(probs)
    if total <= 0:
        return None
    return sum((i + 1) * p for i, p in enumerate(probs)) / total


def _all_time_elo_rank(careers: dict[str, Any] | None, team_id: str, rating: float) -> tuple[int | None, int | None]:
    teams = (careers or {}).get("teams") or []
    if not teams:
        return None, None
    peaks = []
    for t in teams:
        peak = t.get("peak")
        val = peak.get("rating") if isinstance(peak, dict) else (peak if isinstance(peak, (int, float)) else t.get("current_rating"))
        if isinstance(val, (int, float)):
            peaks.append((str(t.get("team_id")), float(val)))
    if not peaks:
        return None, None
    higher = sum(1 for tid, val in peaks if tid != team_id and val > rating)
    return higher + 1, len(peaks)


def _club_archetype(
    team_id: str,
    style_entry: dict[str, Any] | None,
    luck_diff: float,
    home_pts_share: float,
    pos_range: int,
    total_goals_rank: int,
    ga_rank: int,
) -> str:
    if style_entry and isinstance(style_entry.get("ranks"), dict):
        ranks = style_entry["ranks"]
        if (ranks.get("ppda") or 99) <= 2:
            return "pressing"
        if (ranks.get("possession_pct") or 99) <= 2 and (ranks.get("field_tilt") or 99) <= 3:
            return "possession"
        if (ranks.get("direct_speed") or 99) <= 2:
            return "direct"
        if (ranks.get("xt") or 99) <= 2:
            return "threat"
    if luck_diff >= 5.0:
        return "xg_thief"
    if luck_diff <= -5.0:
        return "unlucky"
    if home_pts_share >= 0.72:
        return "fortress"
    if pos_range >= 8:
        return "rollercoaster"
    if total_goals_rank <= 3:
        return "entertainers"
    if ga_rank <= 3:
        return "wall"
    return "steady"


def _build_league_review(
    slug: str,
    season: int,
    body: dict[str, Any],
    *,
    timeline: dict[str, Any] | None,
    summary_league: dict[str, Any] | None,
    exciting: dict[str, Any] | None,
    luck_shots: dict[str, Any] | None,
    referees: dict[str, Any] | None,
    performance: dict[str, Any] | None,
    careers: dict[str, Any] | None,
    players_data: dict[str, Any] | None,
    extras_data: dict[str, Any] | None,
    lineups_data: dict[str, Any] | None = None,
    summary_all: dict[str, Any] | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    table = body.get("table") or []
    results = body.get("results") or []
    model = body.get("model") or {}
    league_info = body.get("league") or {}
    league_idx = _LEAGUE_IDX.get(slug, 0)

    names: dict[str, str] = {}
    for row in table:
        tid = str(row["team_id"])
        names[tid] = short_name(str(row.get("team") or tid))

    teams_count = len(table)
    total_rounds = (teams_count - 1) * 2 if teams_count > 1 else 30
    remaining = int(model.get("matches_remaining") or 0)

    # --- Totals ---
    total_goals = 0
    total_xg = 0.0
    home_wins = 0
    draws = 0
    away_wins = 0
    total_yellows = 0
    total_reds = 0
    round_goals: dict[int, list[int]] = {}  # round -> [goals, matches]
    for m in results:
        hg = int(m.get("home_goals") or 0)
        ag = int(m.get("away_goals") or 0)
        total_goals += hg + ag
        if hg > ag:
            home_wins += 1
        elif hg == ag:
            draws += 1
        else:
            away_wins += 1
        xg = m.get("xg")
        if isinstance(xg, list) and len(xg) >= 2 and xg[0] is not None and xg[1] is not None:
            total_xg += float(xg[0]) + float(xg[1])
        cards = m.get("cards")
        if isinstance(cards, list) and len(cards) >= 4:
            total_yellows += int(cards[0] or 0) + int(cards[1] or 0)
            total_reds += int(cards[2] or 0) + int(cards[3] or 0)
        rnd = int(m.get("round") or 0)
        if rnd > 0:
            rg = round_goals.setdefault(rnd, [0, 0])
            rg[0] += hg + ag
            rg[1] += 1

    biggest_round = None
    if round_goals:
        best_rnd, (g_sum, m_cnt) = max(round_goals.items(), key=lambda kv: (kv[1][0], -kv[0]))
        biggest_round = {"round": best_rnd, "goals": g_sum, "matches": m_cnt}

    totals = {
        "matches": len(results),
        "goals": total_goals,
        "goals_per_match": round(total_goals / len(results), 2) if results else 0.0,
        "total_xg": round(total_xg, 1),
        "home_wins": home_wins,
        "draws": draws,
        "away_wins": away_wins,
        "yellows": total_yellows,
        "reds": total_reds,
        "biggest_round": biggest_round,
    }

    # --- Pre-season probabilities ---
    pre_probs_by_team: dict[str, list[float]] = {}
    if summary_league and isinstance(summary_league.get("pre"), list):
        for entry in summary_league["pre"]:
            tid = str(entry.get("team_id"))
            if entry.get("position_probabilities"):
                pre_probs_by_team[tid] = [float(p) for p in entry["position_probabilities"]]

    # --- Timeline parsing ---
    tl_dates_raw = sorted((timeline or {}).get("dates", {}).keys())
    tl_by_team: dict[str, list[tuple[str, int, float, list[float]]]] = {str(r["team_id"]): [] for r in table}
    for d in tl_dates_raw:
        rows = (timeline["dates"][d] or {}).get(slug) or []
        for entry in rows:
            if len(entry) >= 4:
                tid = str(entry[0])
                if tid in tl_by_team:
                    tl_by_team[tid].append((d, int(entry[1]), float(entry[2]), [float(p) for p in entry[3]]))
                if tid not in pre_probs_by_team and entry[3]:
                    pre_probs_by_team[tid] = [float(p) for p in entry[3]]

    # --- Champion ---
    champion = None
    if table:
        champ = table[0]
        cid = str(champ["team_id"])
        runner = table[1] if len(table) > 1 else None
        elo_rank, elo_total = _all_time_elo_rank(careers, cid, float(champ.get("rating") or 0))
        pre_p = pre_probs_by_team.get(cid)
        champion = {
            "team_id": cid,
            "team": names[cid],
            "points": int(champ.get("points") or 0),
            "gd": int(champ.get("goal_difference") or 0),
            "goals_for": int(champ.get("goals_for") or 0),
            "goals_against": int(champ.get("goals_against") or 0),
            "rating": round(float(champ.get("rating") or 0), 1),
            "rating_change": round(float(champ.get("rating_change") or 0), 1),
            "preseason_prob": round(pre_p[0], 4) if pre_p else None,
            "all_time_elo_rank": elo_rank,
            "all_time_teams": elo_total,
            "runner_up": {
                "team_id": str(runner["team_id"]),
                "team": names[str(runner["team_id"])],
                "points": int(runner.get("points") or 0),
                "margin": int(champ.get("points") or 0) - int(runner.get("points") or 0),
            } if runner else None,
        }

    # --- Overachievers & Quiz #1 ---
    overachievers = None
    exp_rows = []
    for row in table:
        tid = str(row["team_id"])
        exp_p = _expected_pos(pre_probs_by_team.get(tid))
        if exp_p is not None:
            actual = int(row["position"])
            exp_rows.append({
                "team_id": tid,
                "team": names[tid],
                "pre_exp_pos": round(exp_p, 1),
                "actual_pos": actual,
                "delta_pos": round(exp_p - actual, 1),
                "pre_title_prob": round(pre_probs_by_team[tid][0], 4) if pre_probs_by_team.get(tid) else 0.0,
                "points": int(row.get("points") or 0),
            })
    if len(exp_rows) >= 3:
        by_delta = sorted(exp_rows, key=lambda x: (-x["delta_pos"], x["actual_pos"]))
        winner = by_delta[0]
        # Pick 2 plausible distractors (2nd and 3rd biggest overachievers)
        quiz_raw = [
            {**by_delta[0], "is_winner": True},
            {**by_delta[1], "is_winner": False},
            {**by_delta[2], "is_winner": False},
        ]
        overachievers = {
            "top": by_delta[:3],
            "underachiever": by_delta[-1],
            "quiz_choices": _deterministic_shuffle(quiz_raw, f"odds:{season}:{slug}"),
        }

    # --- Title Race Timeline & Turning Point ---
    title_race = None
    if tl_dates_raw:
        contenders = []
        for tid, pts in tl_by_team.items():
            if not pts:
                continue
            max_p = max((p[3][0] if p[3] else 0.0) for p in pts)
            if max_p >= 0.05:
                contenders.append((tid, max_p))
        contenders.sort(key=lambda x: -x[1])
        contender_ids = [c[0] for c in contenders[:5]]
        if len(contender_ids) < 2 and len(table) >= 2:
            contender_ids = [str(table[0]["team_id"]), str(table[1]["team_id"])]

        date_maps = {tid: {d: (probs[0] if probs else 0.0) for d, _pos, _rat, probs in tl_by_team[tid]} for tid in contender_ids}
        pos_maps = {tid: {d: pos for d, pos, _rat, _probs in tl_by_team[tid]} for tid in contender_ids}
        best_swing = None
        best_swing_idx = None
        for i in range(1, len(tl_dates_raw)):
            d_prev, d_curr = tl_dates_raw[i - 1], tl_dates_raw[i]
            for tid in contender_ids:
                p0 = date_maps[tid].get(d_prev)
                p1 = date_maps[tid].get(d_curr)
                if p0 is not None and p1 is not None:
                    delta = p1 - p0
                    if best_swing is None or abs(delta) > abs(best_swing["delta_prob"]):
                        best_swing = {
                            "date": d_curr,
                            "team_id": tid,
                            "team": names[tid],
                            "delta_prob": round(delta, 4),
                            "prob_before": round(p0, 4),
                            "prob_after": round(p1, 4),
                        }
                        best_swing_idx = i

        # Lead changes & matchdays at #1
        leader_seq: list[str] = []
        days_at_top: dict[str, int] = {}
        league_days = {str(m.get("date") or "") for m in results}
        for d in tl_dates_raw:
            if d not in league_days:
                continue
            rows = (timeline["dates"][d] or {}).get(slug) or []
            if rows:
                top_entry = min(rows, key=lambda x: int(x[1]))
                top_tid = str(top_entry[0])
                days_at_top[top_tid] = days_at_top.get(top_tid, 0) + 1
                if not leader_seq or leader_seq[-1] != top_tid:
                    leader_seq.append(top_tid)

        keep = {best_swing_idx} if best_swing_idx is not None else set()
        idxs = _downsample_indices(len(tl_dates_raw), _MAX_SERIES_POINTS, keep)
        sampled_dates = [tl_dates_raw[i] for i in idxs]
        series = [
            {
                "team_id": tid,
                "team": names[tid],
                "probs": [round(date_maps[tid].get(d, 0.0), 4) for d in sampled_dates],
                "positions": [pos_maps[tid].get(d) for d in sampled_dates],
            }
            for tid in contender_ids
        ]
        w_tid = str(table[0]["team_id"]) if table else None
        r_tid = str(table[1]["team_id"]) if len(table) >= 2 else None
        w_info = None
        r_info = None
        if w_tid and w_tid in tl_by_team and tl_by_team[w_tid]:
            w_pts = [(d, (probs[0] if probs else 0.0)) for d, _pos, _rat, probs in tl_by_team[w_tid]]
            w_min_d, w_min_p = min(w_pts, key=lambda x: x[1])
            w_info = {
                "team_id": w_tid,
                "team": names.get(w_tid, w_tid),
                "points": int(table[0]["points"]),
                "gd": int(table[0].get("goal_difference") or 0),
                "min_prob": round(float(w_min_p), 4),
                "min_prob_date": w_min_d,
            }
        if r_tid and r_tid in tl_by_team and tl_by_team[r_tid]:
            r_pts = [(d, (probs[0] if probs else 0.0)) for d, _pos, _rat, probs in tl_by_team[r_tid]]
            r_max_d, r_max_p = max(r_pts, key=lambda x: x[1])
            r_info = {
                "team_id": r_tid,
                "team": names.get(r_tid, r_tid),
                "points": int(table[1]["points"]),
                "gd": int(table[1].get("goal_difference") or 0),
                "peak_prob": round(float(r_max_p), 4),
                "peak_prob_date": r_max_d,
            }
        h2h = []
        if w_tid and r_tid:
            pair = {w_tid, r_tid}
            for m in sorted(results, key=lambda x: str(x.get("date") or "")):
                if m.get("home_goals") is None or m.get("away_goals") is None:
                    continue
                hid = str(m.get("home_id") or "")
                aid = str(m.get("away_id") or "")
                if {hid, aid} == pair:
                    h2h.append({
                        "date": m["date"],
                        "home_team_id": hid,
                        "home_team": names.get(hid, m.get("home_team", hid)),
                        "away_team_id": aid,
                        "away_team": names.get(aid, m.get("away_team", aid)),
                        "home_goals": int(m["home_goals"]),
                        "away_goals": int(m["away_goals"]),
                    })

        title_race = {
            "dates": sampled_dates,
            "series": series,
            "turning_point": best_swing,
            "lead_changes": max(0, len(leader_seq) - 1),
            "matchdays": sum(1 for d in tl_dates_raw if d in league_days),
            "days_at_top": [
                {"team_id": tid, "team": names.get(tid, tid), "days": cnt}
                for tid, cnt in sorted(days_at_top.items(), key=lambda x: -x[1])[:3]
            ],
            "winner": w_info,
            "runner_up": r_info,
            "margin_pts": (int(table[0]["points"]) - int(table[1]["points"])) if len(table) >= 2 else None,
            "gap_to_third": (int(table[1]["points"]) - int(table[2]["points"])) if len(table) >= 3 else None,
            "h2h": h2h,
        }

    # --- Real Season Mountain (3D stacked position probabilities, quantized permille) ---
    mountain_out = None
    if table:
        mtn_teams = [str(r["team_id"]) for r in table]
        per_round = max(1, len(table) // 2)
        days = league_info.get("matchdays") or []
        last_date = str(days[-1]["date"]) if days else None
        matches_played = int(model.get("matches_played") or 0)
        tl_dates_map = (timeline or {}).get("dates") or {}

        def _probs_for_date(d_str: str) -> dict[str, list[float]]:
            out: dict[str, list[float]] = {}
            for entry in ((tl_dates_map.get(d_str) or {}).get(slug) or []):
                if len(entry) >= 4 and isinstance(entry[3], list):
                    out[str(entry[0])] = [float(p) for p in entry[3]]
            if not out and last_date and d_str == last_date:
                for r in table:
                    probs = r.get("position_probabilities") or []
                    if probs:
                        out[str(r["team_id"])] = [float(p) for p in probs]
            return out

        mtn_dates: list[str] = []
        mtn_layers: list[list[list[int]]] = []

        preseason = league_info.get("preseason")
        if preseason:
            p_pre = _probs_for_date(str(preseason))
            if p_pre:
                mtn_dates.append(str(preseason))
                mtn_layers.append([[int(round(p * 1000)) for p in (p_pre.get(tid) or [])] for tid in mtn_teams])

        for k in range(1, matches_played // per_round + 1):
            day = next((d for d in days if int(d.get("matches_played") or 0) >= k * per_round), None)
            if not day:
                continue
            d_str = str(day["date"])
            p_day = _probs_for_date(d_str)
            if p_day:
                mtn_dates.append(d_str)
                mtn_layers.append([[int(round(p * 1000)) for p in (p_day.get(tid) or [])] for tid in mtn_teams])

        if last_date and (not mtn_dates or mtn_dates[-1] != last_date):
            p_last = _probs_for_date(last_date)
            if p_last:
                mtn_dates.append(last_date)
                mtn_layers.append([[int(round(p * 1000)) for p in (p_last.get(tid) or [])] for tid in mtn_teams])

        if mtn_dates:
            mountain_out = {
                "teams": mtn_teams,
                "dates": mtn_dates,
                "layers": mtn_layers,
            }

    # --- Elo Movers ---
    movers = None
    if len(table) >= 2:
        by_change = sorted(table, key=lambda r: float(r.get("rating_change") or 0.0), reverse=True)
        riser_row = by_change[0]
        faller_row = by_change[-1]

        def _mover_obj(row: dict[str, Any]) -> dict[str, Any]:
            tid = str(row["team_id"])
            pts = tl_by_team.get(tid) or []
            idxs = _downsample_indices(len(pts), 24)
            return {
                "team_id": tid,
                "team": names[tid],
                "rating_start": round(float(row.get("rating_start") or row.get("rating") or 0), 1),
                "rating_end": round(float(row.get("rating") or 0), 1),
                "rating_change": round(float(row.get("rating_change") or 0), 1),
                "sparkline": [round(pts[i][2], 1) for i in idxs] if pts else [],
            }

        movers = {"riser": _mover_obj(riser_row), "faller": _mover_obj(faller_row)}

    # --- Luck Table (exact site formula) & Biggest xG Heist ---
    xpts_by_team: dict[str, float] = {tid: 0.0 for tid in names}
    chances_by_team: dict[str, float] = {tid: 0.0 for tid in names}
    xg_matches_by_team: dict[str, int] = {tid: 0 for tid in names}
    xgf_by_team: dict[str, float] = {tid: 0.0 for tid in names}
    xga_by_team: dict[str, float] = {tid: 0.0 for tid in names}
    pts_by_team: dict[str, int] = {tid: 0 for tid in names}
    home_pts_by_team: dict[str, int] = {tid: 0 for tid in names}
    gf_by_team: dict[str, int] = {tid: 0 for tid in names}
    luck_shot_matches = (luck_shots or {}).get("matches") or {}
    luck_chances_map, luck_trend = _build_luck_model(out_dir, slug, season, body, summary_all, luck_shot_matches)

    heist = None
    heist_gap = -1.0
    club_robbery: dict[str, tuple[float, dict[str, Any]]] = {}

    for m in results:
        mid = str(m.get("match_id") or "")
        hid = str(m.get("home_id") or "")
        aid = str(m.get("away_id") or "")
        hg = int(m.get("home_goals") or 0)
        ag = int(m.get("away_goals") or 0)

        h_pts = 3 if hg > ag else (1 if hg == ag else 0)
        a_pts = 3 if ag > hg else (1 if hg == ag else 0)
        if hid in pts_by_team:
            pts_by_team[hid] += h_pts
            home_pts_by_team[hid] += h_pts
            gf_by_team[hid] += hg
        if aid in pts_by_team:
            pts_by_team[aid] += a_pts
            gf_by_team[aid] += ag

        xg = m.get("xg")
        h_xg = a_xg = None
        if isinstance(xg, list) and len(xg) >= 2 and xg[0] is not None and xg[1] is not None:
            h_xg, a_xg = float(xg[0]), float(xg[1])

        if h_xg is not None and a_xg is not None:
            shot = luck_shot_matches.get(mid)
            if isinstance(shot, list) and len(shot) >= 2:
                hx, ax = float(shot[0]), float(shot[1])
            else:
                hx, ax = _xg_points_exact(h_xg, a_xg)
            if isinstance(shot, list) and len(shot) >= 4:
                h_ch, a_ch = float(shot[2]), float(shot[3])
            else:
                h_ch, a_ch = luck_chances_map.get(mid, (hx, ax))

            if hid in xpts_by_team:
                xpts_by_team[hid] += hx
                chances_by_team[hid] += h_ch
                xg_matches_by_team[hid] += 1
                xgf_by_team[hid] += h_xg
                xga_by_team[hid] += a_xg
            if aid in xpts_by_team:
                xpts_by_team[aid] += ax
                chances_by_team[aid] += a_ch
                xg_matches_by_team[aid] += 1
                xgf_by_team[aid] += a_xg
                xga_by_team[aid] += h_xg

            # Heist: winner had lower true xG than loser
            if hg != ag:
                win_is_home = hg > ag
                win_xg = h_xg if win_is_home else a_xg
                lose_xg = a_xg if win_is_home else h_xg
                gap = lose_xg - win_xg
                if gap > heist_gap:
                    heist_gap = gap
                    heist = {
                        "match_id": mid,
                        "date": str(m.get("date") or ""),
                        "round": int(m.get("round") or 0),
                        "home_id": hid,
                        "home": names.get(hid, short_name(str(m.get("home") or hid))),
                        "away_id": aid,
                        "away": names.get(aid, short_name(str(m.get("away") or aid))),
                        "home_goals": hg,
                        "away_goals": ag,
                        "home_xg": round(h_xg, 2),
                        "away_xg": round(a_xg, 2),
                        "xg_gap": round(gap, 2),
                        "winner_id": hid if win_is_home else aid,
                        "winner": names.get(hid if win_is_home else aid, ""),
                    }
                # Track per-club worst robbery (club lost despite higher true xG)
                loser_id = aid if win_is_home else hid
                if loser_id in names and gap > 0:
                    prev = club_robbery.get(loser_id)
                    if prev is None or gap > prev[0]:
                        opp_id = hid if win_is_home else aid
                        club_robbery[loser_id] = (gap, {
                            "match_id": mid,
                            "date": str(m.get("date") or ""),
                            "opponent_id": opp_id,
                            "opponent": names.get(opp_id, ""),
                            "home": not win_is_home,
                            "score": f"{hg}–{ag}" if not win_is_home else f"{ag}–{hg}",
                            "team_xg": round(lose_xg, 2),
                            "opp_xg": round(win_xg, 2),
                        })

    luck_rows = []
    for tid in names:
        n_m = xg_matches_by_team[tid]
        tp = (n_m * luck_trend[0] + luck_trend[1] * xpts_by_team[tid]) if (luck_trend and n_m > 0) else 0.0
        usual = chances_by_team[tid] + tp
        diff = round(pts_by_team[tid] - usual, 1)
        luck_rows.append({
            "team_id": tid,
            "team": names[tid],
            "pts": pts_by_team[tid],
            "xpts": round(xpts_by_team[tid], 1),
            "usual": round(usual, 1),
            "diff": diff,
            "gf": gf_by_team[tid],
            "xgf": round(xgf_by_team[tid], 1),
            "gf_diff": round(gf_by_team[tid] - xgf_by_team[tid], 1),
        })
    luck_rows.sort(key=lambda x: (-x["diff"], x["team"]))
    luck = {
        "luckiest": luck_rows[0] if luck_rows else None,
        "unluckiest": luck_rows[-1] if luck_rows else None,
        "heist": heist,
        "table": {
            "rows": luck_rows,
            "top": luck_rows[:4],
            "bottom": luck_rows[-4:] if len(luck_rows) >= 4 else [],
        },
    } if luck_rows else None

    # --- Drama: Wildest Match, Comeback (highest!), Upset & Screamer ---
    exciting_by_id: dict[str, list[Any]] = {}
    season_exciting: list[list[Any]] = []
    goal_bins = [0, 0, 0, 0, 0, 0]
    late_goals = 0
    stoppage_goals = 0
    for row in (exciting or {}).get("matches") or []:
        if len(row) >= 10 and int(row[2]) == season and int(row[3]) == league_idx:
            exciting_by_id[str(row[0])] = row
            season_exciting.append(row)
            if len(row) > 22 and isinstance(row[22], list):
                for g in row[22]:
                    minute = abs(int(g))
                    bidx = min(5, max(0, (minute - 1) // 15))
                    goal_bins[bidx] += 1
                    if minute >= 85:
                        late_goals += 1
                    if minute >= 90:
                        stoppage_goals += 1

    totals["goal_bins"] = goal_bins if sum(goal_bins) > 0 else []
    totals["late_goals"] = late_goals
    totals["stoppage_goals"] = stoppage_goals

    # --- Streaks & Records ---
    by_team_seq: dict[str, list[str]] = {tid: [] for tid in names}
    clean_sheets: dict[str, int] = {tid: 0 for tid in names}
    away_pts_by_team: dict[str, int] = {tid: 0 for tid in names}
    biggest_win = None
    best_margin = (-1, -1)
    for m in sorted(results, key=lambda x: (str(x.get("date") or ""), int(x.get("round") or 0))):
        hid, aid = str(m.get("home_id") or ""), str(m.get("away_id") or "")
        hg, ag = int(m.get("home_goals") or 0), int(m.get("away_goals") or 0)
        if hid in by_team_seq:
            by_team_seq[hid].append("W" if hg > ag else ("D" if hg == ag else "L"))
            if ag == 0:
                clean_sheets[hid] += 1
        if aid in by_team_seq:
            by_team_seq[aid].append("W" if ag > hg else ("D" if hg == ag else "L"))
            away_pts_by_team[aid] += 3 if ag > hg else (1 if hg == ag else 0)
            if hg == 0:
                clean_sheets[aid] += 1
        margin_key = (abs(hg - ag), hg + ag)
        if margin_key > best_margin:
            best_margin = margin_key
            biggest_win = {
                "home_id": hid, "home": names.get(hid, short_name(str(m.get("home") or hid))),
                "away_id": aid, "away": names.get(aid, short_name(str(m.get("away") or aid))),
                "home_goals": hg, "away_goals": ag, "date": str(m.get("date") or ""), "margin": abs(hg - ag),
            }

    def _max_run(seq: list[str], ok: set[str]) -> int:
        best = cur = 0
        for ch in seq:
            cur = cur + 1 if ch in ok else 0
            if cur > best:
                best = cur
        return best

    streaks_out = None
    if names and results:
        win_runs = [(tid, _max_run(seq, {"W"})) for tid, seq in by_team_seq.items()]
        max_w = max(v for _, v in win_runs)
        unb_runs = sorted([(tid, _max_run(seq, {"W", "D"})) for tid, seq in by_team_seq.items()], key=lambda x: -x[1])
        cs_top = sorted(clean_sheets.items(), key=lambda x: -x[1])[0]
        h_top = sorted(home_pts_by_team.items(), key=lambda x: -x[1])[0]
        a_top = sorted(away_pts_by_team.items(), key=lambda x: -x[1])[0]
        streaks_out = {
            "win_streak": {"length": max_w, "teams": [{"team_id": tid, "team": names[tid]} for tid, v in win_runs if v == max_w][:2]},
            "unbeaten": {"length": unb_runs[0][1], "team_id": unb_runs[0][0], "team": names[unb_runs[0][0]]},
            "clean_sheets": {"count": cs_top[1], "team_id": cs_top[0], "team": names[cs_top[0]]},
            "biggest_win": biggest_win,
            "home_king": {"team_id": h_top[0], "team": names[h_top[0]], "points": h_top[1]},
            "away_king": {"team_id": a_top[0], "team": names[a_top[0]], "points": a_top[1]},
        }

    # Enrich champion with full season stats
    if champion:
        cid = champion["team_id"]
        champ_row = table[0]
        champ_tl = tl_by_team.get(cid) or []
        champ_days = next((x["days"] for x in (title_race or {}).get("days_at_top") or [] if x["team_id"] == cid), 0)
        champion.update({
            "played": int(champ_row.get("played") or 0),
            "wins": int(champ_row.get("wins") or 0),
            "draws": int(champ_row.get("draws") or 0),
            "losses": int(champ_row.get("losses") or 0),
            "clean_sheets": int(clean_sheets.get(cid, 0)),
            "win_streak": _max_run(by_team_seq.get(cid) or [], {"W"}),
            "unbeaten_streak": _max_run(by_team_seq.get(cid) or [], {"W", "D"}),
            "xg_for": round(xgf_by_team.get(cid, 0.0), 1),
            "xg_against": round(xga_by_team.get(cid, 0.0), 1),
            "xg_diff": round(xgf_by_team.get(cid, 0.0) - xga_by_team.get(cid, 0.0), 1),
            "peak_rating": round(max((p[2] for p in champ_tl), default=champion["rating"]), 1),
            "days_at_top": champ_days,
        })

    wildest = None
    if season_exciting:
        top_ex = max(season_exciting, key=lambda r: float(r[9] or 0.0))
        wildest = {
            "match_id": str(top_ex[0]),
            "date": str(top_ex[1]),
            "round": int(top_ex[4] or 0),
            "home_id": str(top_ex[5]),
            "home": names.get(str(top_ex[5]), str(top_ex[5])),
            "away_id": str(top_ex[6]),
            "away": names.get(str(top_ex[6]), str(top_ex[6])),
            "home_goals": int(top_ex[7] or 0),
            "away_goals": int(top_ex[8] or 0),
            "home_xg": round(float(top_ex[12] or 0.0), 2) if len(top_ex) > 12 and top_ex[12] is not None else None,
            "away_xg": round(float(top_ex[13] or 0.0), 2) if len(top_ex) > 13 and top_ex[13] is not None else None,
            "score": round(float(top_ex[9] or 0.0), 3),
            "goals_timeline": list(top_ex[22]) if len(top_ex) > 22 and isinstance(top_ex[22], list) else [],
        }

    wildest_id = wildest["match_id"] if wildest else ""
    comeback_match = None
    screamer_match = None
    best_comeback = -1.0
    best_screamer = -1.0
    for m in results:
        mid = str(m.get("match_id") or "")
        cb = m.get("comeback")
        if isinstance(cb, (int, float)) and float(cb) > best_comeback and mid != wildest_id:
            best_comeback = float(cb)
            ex = exciting_by_id.get(mid)
            comeback_match = {
                "match_id": mid,
                "date": str(m.get("date") or ""),
                "round": int(m.get("round") or 0),
                "home_id": str(m.get("home_id") or ""),
                "home": names.get(str(m.get("home_id") or ""), short_name(str(m.get("home") or ""))),
                "away_id": str(m.get("away_id") or ""),
                "away": names.get(str(m.get("away_id") or ""), short_name(str(m.get("away") or ""))),
                "home_goals": int(m.get("home_goals") or 0),
                "away_goals": int(m.get("away_goals") or 0),
                "comeback_prob": round(float(cb), 3),
                "goals_timeline": list(ex[22]) if ex and len(ex) > 22 and isinstance(ex[22], list) else [],
            }
        fill = m.get("fill") or {}
        sc = fill.get("screamer")
        if isinstance(sc, (int, float)) and float(sc) > best_screamer and mid != wildest_id:
            best_screamer = float(sc)
            ex = exciting_by_id.get(mid)
            screamer_match = {
                "match_id": mid,
                "date": str(m.get("date") or ""),
                "round": int(m.get("round") or 0),
                "home_id": str(m.get("home_id") or ""),
                "home": names.get(str(m.get("home_id") or ""), short_name(str(m.get("home") or ""))),
                "away_id": str(m.get("away_id") or ""),
                "away": names.get(str(m.get("away_id") or ""), short_name(str(m.get("away") or ""))),
                "home_goals": int(m.get("home_goals") or 0),
                "away_goals": int(m.get("away_goals") or 0),
                "screamer_score": round(float(sc), 3),
                "goals_timeline": list(ex[22]) if ex and len(ex) > 22 and isinstance(ex[22], list) else [],
            }

    # --- Biggest Single-Match Upset (from performance.json) ---
    res_by_id = {str(m.get("match_id") or ""): m for m in results}
    res_by_key = {(str(m.get("date") or ""), str(m.get("home_id") or ""), str(m.get("away_id") or "")): m for m in results}
    extras_matches = (extras_data or {}).get("matches") if (extras_data or {}).get("league") == slug else {}
    if not isinstance(extras_matches, dict):
        extras_matches = {}

    biggest_upset = None
    best_upset_gain = -1.0
    for row in (performance or {}).get("matches") or []:
        if len(row) >= 8 and int(row[1]) == season and int(row[2]) == league_idx:
            d, hid, aid, hg, ag, h_rc = str(row[0]), str(row[3]), str(row[4]), int(row[5]), int(row[6]), float(row[7] or 0.0)
            if hg != ag:
                gain = h_rc if hg > ag else -h_rc
                win_id = hid if hg > ag else aid
                if gain > best_upset_gain:
                    best_upset_gain = gain
                    m_ref = res_by_key.get((d, hid, aid))
                    mid_u = str(m_ref.get("match_id") or "") if m_ref else ""
                    ex_u = exciting_by_id.get(mid_u) if mid_u else None
                    biggest_upset = {
                        "match_id": mid_u,
                        "date": d,
                        "round": int(m_ref.get("round") or 0) if m_ref else 0,
                        "home_id": hid,
                        "home": names.get(hid, hid),
                        "away_id": aid,
                        "away": names.get(aid, aid),
                        "home_goals": hg,
                        "away_goals": ag,
                        "winner_id": win_id,
                        "winner": names.get(win_id, win_id),
                        "rating_gain": round(gain, 1),
                        "goals_timeline": list(ex_u[22]) if ex_u and len(ex_u) > 22 and isinstance(ex_u[22], list) else [],
                    }

    def _attach_drama_details(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if not item:
            return None
        mid = str(item.get("match_id") or "")
        m_ref = res_by_id.get(mid)
        if m_ref:
            c_raw = m_ref.get("cards")
            if isinstance(c_raw, list) and len(c_raw) >= 4:
                item["cards"] = [int(c_raw[0] or 0), int(c_raw[1] or 0), int(c_raw[2] or 0), int(c_raw[3] or 0)]
            xg_raw = m_ref.get("xg")
            if item.get("home_xg") is None and isinstance(xg_raw, list) and len(xg_raw) >= 2 and xg_raw[0] is not None and xg_raw[1] is not None:
                item["home_xg"] = round(float(xg_raw[0]), 2)
                item["away_xg"] = round(float(xg_raw[1]), 2)
        me = extras_matches.get(mid)
        if isinstance(me, dict):
            mom = _downsample_momentum(me.get("momentum"))
            if mom:
                item["momentum"] = mom
        if item.get("score") is None:
            ex = exciting_by_id.get(mid)
            if ex and len(ex) > 9 and ex[9] is not None:
                item["score"] = round(float(ex[9]), 3)
        return item

    drama = {
        "wildest": _attach_drama_details(wildest),
        "comeback": _attach_drama_details(comeback_match),
        "screamer": _attach_drama_details(screamer_match),
        "upset": _attach_drama_details(biggest_upset),
    } if (wildest or comeback_match or screamer_match or biggest_upset) else None

    # --- Three Seasons / Eras (Spring, Summer, Autumn) ---
    era_defs = (("spring", (1, 2, 3, 4, 5)), ("summer", (6, 7, 8)), ("autumn", (9, 10, 11, 12)))
    era_club_stats: dict[str, dict[str, list[int]]] = {k: {tid: [0, 0, 0, 0, 0] for tid in names} for k, _ in era_defs}
    era_totals: dict[str, list[int]] = {k: [0, 0] for k, _ in era_defs}  # [matches, goals]
    for m in results:
        d_str = str(m.get("date") or "")
        month = int(d_str[5:7]) if len(d_str) >= 7 and d_str[5:7].isdigit() else 0
        ekey = next((k for k, ms in era_defs if month in ms), None)
        if not ekey:
            continue
        hg, ag = int(m.get("home_goals") or 0), int(m.get("away_goals") or 0)
        era_totals[ekey][0] += 1
        era_totals[ekey][1] += hg + ag
        hid, aid = str(m.get("home_id") or ""), str(m.get("away_id") or "")
        for tid, gf, ga in ((hid, hg, ag), (aid, ag, hg)):
            if tid in era_club_stats[ekey]:
                st = era_club_stats[ekey][tid]
                st[0] += 1
                st[1] += 3 if gf > ga else (1 if gf == ga else 0)
                if gf > ga:
                    st[2] += 1
                elif gf == ga:
                    st[3] += 1
                else:
                    st[4] += 1

    eras_out = []
    for ekey, _ in era_defs:
        m_cnt, g_cnt = era_totals[ekey]
        if m_cnt == 0:
            continue
        min_gp = 3 if any(v[0] >= 3 for v in era_club_stats[ekey].values()) else 1
        cands = [
            {
                "team_id": tid,
                "team": names[tid],
                "played": st[0],
                "points": st[1],
                "ppg": round(st[1] / st[0], 2),
                "wins": st[2],
                "draws": st[3],
                "losses": st[4],
            }
            for tid, st in era_club_stats[ekey].items()
            if st[0] >= min_gp
        ]
        cands.sort(key=lambda x: (-x["ppg"], -x["points"]))
        eras_out.append({
            "key": ekey,
            "matches": m_cnt,
            "goals": g_cnt,
            "goals_per_match": round(g_cnt / m_cnt, 2),
            "leader": cands[0] if cands else None,
        })

    # --- Tactical DNA / Styles (optional, Eliteserien 2025+) ---
    styles_out = None
    styles_raw = (extras_data or {}).get("styles") if (extras_data or {}).get("league") == slug else None
    if isinstance(styles_raw, dict) and styles_raw:
        valid_styles = {tid: s for tid, s in styles_raw.items() if tid in names and isinstance(s, dict)}
        if valid_styles:
            awards = []
            specs = [
                ("pressing", "ppda", False),
                ("possession", "possession_pct", True),
                ("direct", "direct_speed", True),
                ("threat", "xt", True),
            ]
            for key, metric, high in specs:
                cands = [(tid, float(s[metric])) for tid, s in valid_styles.items() if s.get(metric) is not None]
                if cands:
                    cands.sort(key=lambda x: x[1], reverse=high)
                    tid, val = cands[0]
                    awards.append({"key": key, "team_id": tid, "team": names[tid], "value": round(val, 2), "metric": metric})
            def _norm_radar(metric: str, invert: bool = False) -> dict[str, float]:
                vals = {tid: float(s[metric]) for tid, s in valid_styles.items() if s.get(metric) is not None}
                if not vals:
                    return {}
                lo, hi = min(vals.values()), max(vals.values())
                span = max(1e-6, hi - lo)
                return {
                    tid: round(1.0 - ((v - lo) / span) if invert else (v - lo) / span, 3)
                    for tid, v in vals.items()
                }

            r_press = _norm_radar("ppda", invert=True)
            r_poss = _norm_radar("possession_pct")
            r_tilt = _norm_radar("field_tilt")
            r_dir = _norm_radar("direct_speed")
            r_xt = _norm_radar("xt")

            styles_out = {
                "awards": awards,
                "by_team": {
                    tid: {
                        "ppda": round(float(s["ppda"]), 2) if s.get("ppda") is not None else None,
                        "field_tilt": round(float(s["field_tilt"]), 1) if s.get("field_tilt") is not None else None,
                        "direct_speed": round(float(s["direct_speed"]), 2) if s.get("direct_speed") is not None else None,
                        "possession_pct": round(float(s["possession_pct"]), 1) if s.get("possession_pct") is not None else None,
                        "xt": round(float(s["xt"]), 2) if s.get("xt") is not None else None,
                        "ranks": s.get("ranks") or {},
                        "radar": [r_press.get(tid, 0.5), r_poss.get(tid, 0.5), r_tilt.get(tid, 0.5), r_dir.get(tid, 0.5), r_xt.get(tid, 0.5)],
                    }
                    for tid, s in valid_styles.items()
                },
            }

    # --- Players Awards (optional, Eliteserien 2025+) ---
    players_out = None
    players_by_team: dict[str, list[dict[str, Any]]] = {}
    if players_data and players_data.get("league") == slug and players_data.get("players"):
        plist = [p for p in players_data["players"] if str(p.get("team_id")) in names]
        if plist:
            min_mins = 450 if any((p.get("mins") or 0) >= 450 for p in plist) else 0
            qual = [p for p in plist if (p.get("mins") or 0) >= min_mins]

            match_by_id: dict[str, dict[str, Any]] = {}
            team_opp_matches: dict[tuple[str, str], list[dict[str, Any]]] = {}
            for m in sorted(results, key=lambda x: str(x.get("date") or "")):
                if m.get("home_goals") is None or m.get("away_goals") is None:
                    continue
                hid = str(m.get("home_id") or "")
                aid = str(m.get("away_id") or "")
                mid = str(m.get("match_id") or "")
                info = {
                    "match_id": mid,
                    "date": str(m.get("date") or ""),
                    "home_id": hid,
                    "home": names.get(hid, str(m.get("home") or hid)),
                    "away_id": aid,
                    "away": names.get(aid, str(m.get("away") or aid)),
                    "home_goals": int(m["home_goals"]),
                    "away_goals": int(m["away_goals"]),
                }
                if mid:
                    match_by_id[mid] = info
                team_opp_matches.setdefault((hid, aid), []).append(info)
                team_opp_matches.setdefault((aid, hid), []).append(info)

            player_matches: dict[str, list[dict[str, Any]]] = {}
            if lineups_data and lineups_data.get("league") == slug and isinstance(lineups_data.get("matches"), dict):
                for mid, ld in lineups_data["matches"].items():
                    m_info = match_by_id.get(str(mid))
                    if not m_info or not isinstance(ld, dict):
                        continue
                    for side in ("home", "away"):
                        sd = ld.get(side) or {}
                        opp_id = m_info["away_id"] if side == "home" else m_info["home_id"]
                        for row in (sd.get("starters") or []) + (sd.get("subs") or []):
                            if not isinstance(row, list) or len(row) < 6:
                                continue
                            pid, rating, mins = str(row[0] or ""), row[4], row[5]
                            if not pid or rating is None or not mins or int(mins) <= 0:
                                continue
                            player_matches.setdefault(pid, []).append({
                                **m_info,
                                "rating": round(float(rating), 2),
                                "opp_id": opp_id,
                                "opp": names.get(opp_id, opp_id),
                            })

            def _player_card(key: str, p: dict[str, Any]) -> dict[str, Any]:
                pid = str(p.get("id") or "")
                tid = str(p["team_id"])
                form_raw = p.get("form") or []
                form_vals = [round(float(f[0]), 2) for f in form_raw if isinstance(f, list) and f and f[0] is not None]
                if player_matches.get(pid):
                    best_matches = sorted(player_matches[pid], key=lambda x: (-x["rating"], str(x.get("date") or "")))[:3]
                else:
                    opp_seen: dict[str, int] = {}
                    enriched_matches: list[dict[str, Any]] = []
                    for f in form_raw:
                        if not (isinstance(f, list) and f and f[0] is not None):
                            continue
                        opp_id = str(f[1]) if len(f) > 1 and f[1] else ""
                        occ = opp_seen.get(opp_id, 0)
                        opp_seen[opp_id] = occ + 1
                        candidates = team_opp_matches.get((tid, opp_id)) or []
                        m_info = candidates[occ] if occ < len(candidates) else (candidates[-1] if candidates else None)
                        entry: dict[str, Any] = {
                            "rating": round(float(f[0]), 2),
                            "opp_id": opp_id,
                            "opp": names.get(opp_id, opp_id) if opp_id else "",
                        }
                        if m_info:
                            entry.update(m_info)
                        enriched_matches.append(entry)
                    enriched_matches.sort(key=lambda x: x["rating"], reverse=True)
                    best_matches = enriched_matches[:3]
                ext = p.get("ext") or {}
                drb = ext.get("drb") if isinstance(ext.get("drb"), list) else [0, 0]
                return {
                    "key": key,
                    "id": str(p.get("id") or ""),
                    "name": str(p.get("name") or ""),
                    "team_id": tid,
                    "team": names[tid],
                    "is_gk": bool(p.get("is_gk")),
                    "apps": int(p.get("apps") or 0),
                    "mins": int(p.get("mins") or 0),
                    "goals": int(p.get("goals") or 0),
                    "assists": int(p.get("assists") or 0),
                    "xg": round(float(p.get("xg") or 0.0), 2),
                    "xa": round(float(p.get("xa") or 0.0), 2),
                    "vaep": round(float(p.get("vaep") or 0.0), 2),
                    "xt": round(float(p.get("xt") or 0.0), 2),
                    "rating": round(float(p.get("rating") or 0.0), 2),
                    "composite": round(float(p.get("composite") or 0.0), 3),
                    "gpr": round(float(ext.get("gpr") or 0.0), 2),
                    "drb_won": int(drb[0] or 0) if len(drb) >= 1 else 0,
                    "drb_att": int(drb[1] or 0) if len(drb) >= 2 else 0,
                    "tkl": int(ext.get("tkl") or 0),
                    "intr": int(ext.get("int") or 0),
                    "rec": int(ext.get("rec") or 0),
                    "clr": int(ext.get("clr") or 0),
                    "dw": int(ext.get("dw") or 0),
                    "kp": int(ext.get("kp") or 0),
                    "bcc": int(ext.get("bcc") or 0),
                    "form": form_vals[-10:],
                    "best_matches": best_matches,
                }

            p_awards = []
            used_ids: set[str] = set()
            if qual:
                mvp_p = max(qual, key=lambda p: float(p.get("composite") or 0.0))
                p_awards.append(_player_card("mvp", mvp_p))
                used_ids.add(str(mvp_p.get("id") or ""))
            scorer_p = max(plist, key=lambda p: (int(p.get("goals") or 0), -float(p.get("xg") or 0.0)))
            p_awards.append(_player_card("scorer", scorer_p))
            used_ids.add(str(scorer_p.get("id") or ""))
            if qual:
                outfield_fresh = [p for p in qual if not p.get("is_gk") and str(p.get("id") or "") not in used_ids] or [p for p in qual if not p.get("is_gk")]
                if outfield_fresh:
                    drb_p = max(outfield_fresh, key=lambda p: (int(((p.get("ext") or {}).get("drb") or [0])[0] or 0), float(p.get("rating") or 0.0)))
                    p_awards.append(_player_card("dribbler", drb_p))
                    used_ids.add(str(drb_p.get("id") or ""))
                outfield_fresh2 = [p for p in qual if not p.get("is_gk") and str(p.get("id") or "") not in used_ids] or [p for p in qual if not p.get("is_gk")]
                if outfield_fresh2:
                    bw_p = max(outfield_fresh2, key=lambda p: (int((p.get("ext") or {}).get("tkl") or 0) + int((p.get("ext") or {}).get("int") or 0) + int((p.get("ext") or {}).get("rec") or 0), float(p.get("rating") or 0.0)))
                    p_awards.append(_player_card("ballwinner", bw_p))
                    used_ids.add(str(bw_p.get("id") or ""))
                gks = [p for p in qual if p.get("is_gk")]
                if gks:
                    gk_p = max(gks, key=lambda p: float((p.get("ext") or {}).get("gpr") or -99.0))
                    p_awards.append(_player_card("keeper", gk_p))

            # Attach league percentiles (0..100) for highlighted award stats
            qual_out = [p for p in qual if not p.get("is_gk")]
            qual_gk = [p for p in qual if p.get("is_gk")]

            def _pct(pool: list[float], val: float) -> int:
                if not pool:
                    return 50
                return min(99, max(1, round(100 * sum(1 for x in pool if x <= val) / len(pool))))

            out_pools = {
                "goals": [float(p.get("goals") or 0) for p in qual_out],
                "assists": [float(p.get("assists") or 0) for p in qual_out],
                "vaep": [float(p.get("vaep") or 0.0) for p in qual_out],
                "xg": [float(p.get("xg") or 0.0) for p in qual_out],
                "xg_diff": [float(p.get("goals") or 0) - float(p.get("xg") or 0.0) for p in qual_out],
                "drb_won": [float(((p.get("ext") or {}).get("drb") or [0])[0] or 0) for p in qual_out],
                "dw": [float((p.get("ext") or {}).get("dw") or 0) for p in qual_out],
                "rec": [float((p.get("ext") or {}).get("rec") or 0) for p in qual_out],
                "tkl": [float((p.get("ext") or {}).get("tkl") or 0) for p in qual_out],
                "intr": [float((p.get("ext") or {}).get("int") or 0) for p in qual_out],
            }
            gk_pools = {
                "apps": [float(p.get("apps") or 0) for p in qual_gk],
                "gpr": [float((p.get("ext") or {}).get("gpr") or 0.0) for p in qual_gk],
                "mins": [float(p.get("mins") or 0) for p in qual_gk],
            }
            for card in p_awards:
                if card["is_gk"]:
                    card["pcts"] = {
                        "apps": _pct(gk_pools["apps"], float(card["apps"])),
                        "gpr": _pct(gk_pools["gpr"], float(card["gpr"])),
                        "mins": _pct(gk_pools["mins"], float(card["mins"])),
                    }
                else:
                    card["pcts"] = {
                        "goals": _pct(out_pools["goals"], float(card["goals"])),
                        "assists": _pct(out_pools["assists"], float(card["assists"])),
                        "vaep": _pct(out_pools["vaep"], float(card["vaep"])),
                        "xg": _pct(out_pools["xg"], float(card["xg"])),
                        "xg_diff": _pct(out_pools["xg_diff"], float(card["goals"]) - float(card["xg"])),
                        "drb_won": _pct(out_pools["drb_won"], float(card["drb_won"])),
                        "dw": _pct(out_pools["dw"], float(card["dw"])),
                        "rec": _pct(out_pools["rec"], float(card["rec"])),
                        "tkl": _pct(out_pools["tkl"], float(card["tkl"])),
                        "intr": _pct(out_pools["intr"], float(card["intr"])),
                    }
            mvp_quiz = []
            if len(qual) >= 3:
                top3 = sorted(qual, key=lambda p: float(p.get("composite") or 0.0), reverse=True)[:3]
                mvp_quiz = _deterministic_shuffle(
                    [{**_player_card("mvp", p), "is_winner": i == 0} for i, p in enumerate(top3)],
                    f"mvpquiz:{season}:{slug}",
                )
            players_out = {"awards": p_awards, "mvp_quiz": mvp_quiz}

            for tid in names:
                tp = sorted([p for p in plist if str(p.get("team_id")) == tid], key=lambda p: float(p.get("composite") or 0.0), reverse=True)
                players_by_team[tid] = [_player_card("club", p) for p in tp[:3]]

    # --- Referees & Cards (optional) ---
    referees_out = None
    ref_names = (referees or {}).get("referees") or []
    ref_stats: dict[int, list[int]] = {}  # ref_idx -> [matches, yellows, reds]
    club_cards: dict[str, list[int]] = {tid: [0, 0, 0] for tid in names}  # tid -> [matches, yellows, reds]
    ref_y = ref_r = 0
    for row in (referees or {}).get("matches") or []:
        if len(row) >= 15 and int(row[2]) == season and int(row[3]) == league_idx:
            ridx = int(row[4])
            hid, aid = str(row[5]), str(row[6])
            hy, ay, hr, ar = int(row[11] or 0), int(row[12] or 0), int(row[13] or 0), int(row[14] or 0)
            rs = ref_stats.setdefault(ridx, [0, 0, 0])
            rs[0] += 1
            rs[1] += hy + ay
            rs[2] += hr + ar
            ref_y += hy + ay
            ref_r += hr + ar
            if hid in club_cards:
                club_cards[hid][0] += 1
                club_cards[hid][1] += hy
                club_cards[hid][2] += hr
            if aid in club_cards:
                club_cards[aid][0] += 1
                club_cards[aid][1] += ay
                club_cards[aid][2] += ar

    if ref_stats:
        min_m = 4 if any(v[0] >= 4 for v in ref_stats.values()) else 1
        qual_refs = [
            {
                "name": ref_names[idx] if idx < len(ref_names) else f"Ref {idx}",
                "matches": m_cnt,
                "yellows": y_cnt,
                "reds": r_cnt,
                "cards_per_match": round((y_cnt + r_cnt) / m_cnt, 2),
            }
            for idx, (m_cnt, y_cnt, r_cnt) in ref_stats.items()
            if m_cnt >= min_m
        ]
        qual_refs.sort(key=lambda x: (-x["cards_per_match"], -x["matches"]))
        qual_clubs = [
            {
                "team_id": tid,
                "team": names[tid],
                "matches": m_cnt,
                "yellows": y_cnt,
                "reds": r_cnt,
                "cards_per_match": round((y_cnt + r_cnt) / m_cnt, 2),
            }
            for tid, (m_cnt, y_cnt, r_cnt) in club_cards.items()
            if m_cnt > 0
        ]
        qual_clubs.sort(key=lambda x: (-x["cards_per_match"], -x["reds"]))
        referees_out = {
            "total_yellows": ref_y,
            "total_reds": ref_r,
            "strictest": qual_refs[0] if qual_refs else None,
            "mildest": qual_refs[-1] if qual_refs else None,
            "dirtiest_club": qual_clubs[0] if qual_clubs else None,
            "cleanest_club": qual_clubs[-1] if qual_clubs else None,
        }

    # --- Bottom Drama & Great Escape ---
    relegated = [
        {"team_id": str(r["team_id"]), "team": names[str(r["team_id"])], "position": int(r["position"]), "points": int(r.get("points") or 0)}
        for r in table[-2:]
    ] if len(table) >= 2 else []
    playoff_spot = (
        {"team_id": str(table[-3]["team_id"]), "team": names[str(table[-3]["team_id"])], "position": int(table[-3]["position"]), "points": int(table[-3].get("points") or 0)}
        if len(table) >= 3 else None
    )
    # Promoted straight up: OBOS-ligaen's top two.
    promoted = [
        {"team_id": str(r["team_id"]), "team": names[str(r["team_id"])], "position": int(r["position"]), "points": int(r.get("points") or 0)}
        for r in table[:2]
    ] if slug == "obosligaen" and len(table) >= 2 else []
    great_escape = None
    if tl_dates_raw and len(table) >= 4:
        # The 14th still has a play-off to survive, so it has not escaped.
        best_rel = 0.0
        for row in table[:-3]:
            tid = str(row["team_id"])
            pts = tl_by_team.get(tid) or []
            if not pts:
                continue
            max_rel = max((sum(p[3][-2:]) if len(p[3]) >= 2 else 0.0) for p in pts)
            if max_rel > best_rel:
                best_rel = max_rel
                great_escape = {
                    "team_id": tid,
                    "team": names[tid],
                    "max_rel_prob": round(max_rel, 4),
                    "final_pos": int(row["position"]),
                    "points": int(row.get("points") or 0),
                }
        if great_escape and great_escape["max_rel_prob"] < 0.05:
            great_escape = None

    playoff_raw = body.get("relegation_playoff") or {}
    bottom = {
        "relegated": relegated,
        "promoted": promoted,
        "playoff_spot": playoff_spot,
        "playoff_settled": bool(playoff_raw.get("settled")),
        "great_escape": great_escape,
    }

    # --- Per-club Performance (Elo gains) & Wildest Match ---
    club_best_win: dict[str, tuple[float, dict[str, Any]]] = {}
    for row in (performance or {}).get("matches") or []:
        if len(row) >= 8 and int(row[1]) == season and int(row[2]) == league_idx:
            d, hid, aid, hg, ag, h_rc = str(row[0]), str(row[3]), str(row[4]), int(row[5]), int(row[6]), float(row[7] or 0.0)
            if hg > ag and hid in names:
                prev = club_best_win.get(hid)
                if prev is None or h_rc > prev[0]:
                    club_best_win[hid] = (h_rc, {
                        "date": d, "opponent_id": aid, "opponent": names.get(aid, aid),
                        "home": True, "score": f"{hg}–{ag}", "rating_gain": round(h_rc, 1),
                    })
            elif ag > hg and aid in names:
                gain = -h_rc
                prev = club_best_win.get(aid)
                if prev is None or gain > prev[0]:
                    club_best_win[aid] = (gain, {
                        "date": d, "opponent_id": hid, "opponent": names.get(hid, hid),
                        "home": False, "score": f"{ag}–{hg}", "rating_gain": round(gain, 1),
                    })

    club_wildest: dict[str, tuple[float, dict[str, Any]]] = {}
    for row in season_exciting:
        mid, d, hid, aid, hg, ag, sc = str(row[0]), str(row[1]), str(row[5]), str(row[6]), int(row[7]), int(row[8]), float(row[9] or 0.0)
        for tid, opp, is_home, score_str in ((hid, aid, True, f"{hg}–{ag}"), (aid, hid, False, f"{ag}–{hg}")):
            if tid in names:
                prev = club_wildest.get(tid)
                if prev is None or sc > prev[0]:
                    club_wildest[tid] = (sc, {
                        "match_id": mid, "date": d, "opponent_id": opp, "opponent": names.get(opp, opp),
                        "home": is_home, "score": score_str, "excitement": round(sc, 2),
                    })

    # Ranks for archetype fallback
    luck_map = {r["team_id"]: r for r in luck_rows}
    gf_ga_order = [str(r["team_id"]) for r in sorted(table, key=lambda r: -(int(r.get("goals_for") or 0) + int(r.get("goals_against") or 0)))]
    ga_order = [str(r["team_id"]) for r in sorted(table, key=lambda r: int(r.get("goals_against") or 0))]

    clubs_out: dict[str, dict[str, Any]] = {}
    for row in table:
        tid = str(row["team_id"])
        pts_tl = tl_by_team.get(tid) or []
        peak_pt = max(pts_tl, key=lambda p: p[2]) if pts_tl else None
        trough_pt = min(pts_tl, key=lambda p: p[2]) if pts_tl else None
        keep_idx = set()
        if peak_pt:
            keep_idx.add(pts_tl.index(peak_pt))
        if trough_pt:
            keep_idx.add(pts_tl.index(trough_pt))
        idxs = _downsample_indices(len(pts_tl), _MAX_SERIES_POINTS, keep_idx)
        trajectory = [{"date": pts_tl[i][0], "pos": pts_tl[i][1], "rating": round(pts_tl[i][2], 1)} for i in idxs]
        pos_range = (max(p[1] for p in pts_tl) - min(p[1] for p in pts_tl)) if pts_tl else 0
        tot_pts = max(1, pts_by_team.get(tid, 1))
        home_share = home_pts_by_team.get(tid, 0) / tot_pts
        lk = luck_map.get(tid) or {"pts": int(row.get("points") or 0), "xpts": 0.0, "diff": 0.0, "gf": 0, "xgf": 0.0, "gf_diff": 0.0}
        st_entry = (styles_out or {}).get("by_team", {}).get(tid)
        archetype = _club_archetype(
            tid,
            st_entry,
            lk["diff"],
            home_share,
            pos_range,
            gf_ga_order.index(tid) + 1 if tid in gf_ga_order else 99,
            ga_order.index(tid) + 1 if tid in ga_order else 99,
        )

        # Club quiz choices: pick best_win + 2 other wins by this club
        club_wins = [
            m for m in results
            if (str(m.get("home_id")) == tid and int(m.get("home_goals") or 0) > int(m.get("away_goals") or 0))
            or (str(m.get("away_id")) == tid and int(m.get("away_goals") or 0) > int(m.get("home_goals") or 0))
        ]
        bw = club_best_win.get(tid, (None, None))[1]
        quiz_choices = []
        if bw and len(club_wins) >= 3:
            quiz_choices.append({
                "match_id": f"{bw['date']}:{bw['opponent_id']}",
                "label": f"{bw['score']} vs {bw['opponent']}",
                "date": bw["date"],
                "is_winner": True,
            })
            for m in club_wins:
                if len(quiz_choices) >= 3:
                    break
                is_h = str(m.get("home_id")) == tid
                opp_id = str(m.get("away_id") if is_h else m.get("home_id"))
                d = str(m.get("date") or "")
                if d == bw["date"] and opp_id == bw["opponent_id"]:
                    continue
                hg, ag = int(m.get("home_goals") or 0), int(m.get("away_goals") or 0)
                sc = f"{hg}–{ag}" if is_h else f"{ag}–{hg}"
                quiz_choices.append({
                    "match_id": f"{d}:{opp_id}",
                    "label": f"{sc} vs {names.get(opp_id, opp_id)}",
                    "date": d,
                    "is_winner": False,
                })
            quiz_choices = _deterministic_shuffle(quiz_choices, f"clubquiz:{season}:{tid}")

        pre_p = pre_probs_by_team.get(tid)
        clubs_out[tid] = {
            "team_id": tid,
            "team": names[tid],
            "position": int(row["position"]),
            "points": int(row.get("points") or 0),
            "played": int(row.get("played") or 0),
            "wins": int(row.get("wins") or 0),
            "draws": int(row.get("draws") or 0),
            "losses": int(row.get("losses") or 0),
            "goals_for": int(row.get("goals_for") or 0),
            "goals_against": int(row.get("goals_against") or 0),
            "gd": int(row.get("goal_difference") or 0),
            "rating": round(float(row.get("rating") or 0), 1),
            "rating_start": round(float(row.get("rating_start") or row.get("rating") or 0), 1),
            "rating_change": round(float(row.get("rating_change") or 0), 1),
            "pre_exp_pos": round(_expected_pos(pre_p), 1) if _expected_pos(pre_p) is not None else None,
            "pre_title_prob": round(pre_p[0], 4) if pre_p else None,
            "pre_rel_prob": round(sum(pre_p[-2:]), 4) if pre_p and len(pre_p) >= 2 else None,
            "archetype": archetype,
            "style": st_entry,
            "radar": st_entry.get("radar") if st_entry else None,
            "eras": [
                {
                    "key": ekey,
                    "played": era_club_stats[ekey][tid][0],
                    "points": era_club_stats[ekey][tid][1],
                    "ppg": round(era_club_stats[ekey][tid][1] / era_club_stats[ekey][tid][0], 2),
                    "wins": era_club_stats[ekey][tid][2],
                    "draws": era_club_stats[ekey][tid][3],
                    "losses": era_club_stats[ekey][tid][4],
                }
                for ekey, _ in era_defs
                if era_club_stats[ekey][tid][0] > 0
            ],
            "trajectory": trajectory,
            "peak": {"date": peak_pt[0], "pos": peak_pt[1], "rating": round(peak_pt[2], 1)} if peak_pt else None,
            "trough": {"date": trough_pt[0], "pos": trough_pt[1], "rating": round(trough_pt[2], 1)} if trough_pt else None,
            "best_win": bw,
            "worst_robbery": club_robbery.get(tid, (None, None))[1],
            "wildest_match": club_wildest.get(tid, (None, None))[1],
            "quiz_choices": quiz_choices if len(quiz_choices) >= 2 else [],
            "luck": lk,
            "top_players": players_by_team.get(tid, []),
        }

    return {
        "meta": {
            "slug": slug,
            "name": str(league_info.get("name") or slug),
            "season": season,
            "played": len(results),
            "remaining": remaining,
            "finished": remaining == 0 and len(results) > 0,
            "total_rounds": total_rounds,
            "teams_count": teams_count,
        },
        "totals": totals,
        "eras": eras_out,
        "champion": champion,
        "streaks": streaks_out,
        "overachievers": overachievers,
        "title_race": title_race,
        "mountain": mountain_out,
        "movers": movers,
        "luck": luck,
        "drama": drama,
        "styles": styles_out,
        "players": players_out,
        "referees": referees_out,
        "bottom": bottom,
        "clubs": clubs_out,
    }


def _decided(stay: Any) -> bool:
    return stay is not None and float(stay) in (0.0, 1.0)


def _next_season_fields(report: dict[str, Any], leagues: dict[str, Any]) -> None:
    """Attach `next_season` to each finished league: next season's favourites
    by rating among the clubs sure to play in that division, after promotion
    and relegation. Clubs whose play-off is still running are listed as
    `pending` instead of guessed."""
    es, obos = leagues.get("eliteserien"), leagues.get("obosligaen")
    if not es or not obos or not (es["meta"]["finished"] and obos["meta"]["finished"]):
        return
    by_pos = {
        slug: sorted(leagues[slug]["clubs"].values(), key=lambda c: c["position"])
        for slug in ("eliteserien", "obosligaen")
    }
    tie = (report.get("eliteserien") or {}).get("relegation_playoff") or (report.get("obosligaen") or {}).get("relegation_playoff") or {}
    pairs = tie.get("pairs") or []
    survival = (report.get("obosligaen") or {}).get("relegation_playoff", {}).get("survival") or []
    pending: set[str] = set()
    up: set[str] = set()    # OBOS-ligaen clubs promoted through the play-off
    down: set[str] = set()  # Eliteserien clubs relegated through it, OBOS-ligaen's through the survival tie
    stays: set[str] = set()
    if tie.get("settled") or (len(pairs) == 1 and _decided(pairs[0].get("stay"))):
        for pair in pairs:
            if float(pair["stay"]) == 1.0:
                stays.add(str(pair["top"]))
            else:
                down.add(str(pair["top"]))
                up.add(str(pair["bottom"]))
    else:
        pending |= {str(pair[k]) for pair in pairs for k in ("top", "bottom")}
    for entry in survival:
        tid = str(entry["team_id"])
        if not _decided(entry.get("stay")):
            pending.add(tid)
        elif float(entry["stay"]) == 1.0:
            stays.add(tid)
        else:
            down.add(tid)

    es_rows, obos_rows = by_pos["eliteserien"], by_pos["obosligaen"]
    es_ids = {c["team_id"] for c in es_rows}
    obos_14 = obos_rows[13]["team_id"] if len(obos_rows) >= 14 else None
    fields = {
        "eliteserien": es_rows[:13]
        + [c for c in es_rows[13:14] if c["team_id"] in stays]
        + obos_rows[:2]
        + [c for c in obos_rows[2:] if c["team_id"] in up],
        "obosligaen": es_rows[14:]
        + [c for c in es_rows[13:14] if c["team_id"] in down]
        + [c for c in obos_rows[2:13] if c["team_id"] not in pending and c["team_id"] not in up]
        + [c for c in obos_rows[13:14] if c["team_id"] in stays],
    }
    in_play = {c["team_id"]: c["team"] for rows in by_pos.values() for c in rows}
    for slug, field in fields.items():
        favourites = sorted(field, key=lambda c: -float(c.get("rating") or 0.0))[:3]
        leagues[slug]["next_season"] = {
            "season": int(leagues[slug]["meta"]["season"]) + 1,
            "favourites": [
                {"team_id": c["team_id"], "team": c["team"], "rating": c["rating"],
                 "from": "eliteserien" if c["team_id"] in es_ids else "obosligaen"}
                for c in favourites
            ],
            # Still playing for a place: only the ties that touch this division.
            "pending": [
                {"team_id": tid, "team": in_play[tid]}
                for tid in sorted(pending, key=lambda t: in_play.get(t, t))
                if tid in in_play and (slug == "obosligaen" or tid != obos_14)
            ],
        }


def review_payload(out_dir: Path, season: int) -> dict[str, Any] | None:
    """Build the Season Review bundle for `season` from built files in `out_dir`."""
    report = _load_json(out_dir / f"report-{season}.json")
    if report is None:
        live = _load_json(out_dir / "report.json")
        if isinstance(live, dict):
            first_lg = next((v for v in live.values() if isinstance(v, dict) and "league" in v), None)
            if first_lg and (first_lg.get("league") or {}).get("season") == season:
                report = live
    if not isinstance(report, dict):
        return None

    timeline = _load_json(out_dir / f"timeline-{season}.json")
    summary = _load_json(out_dir / "seasons-summary.json")
    summary_season = ((summary or {}).get("seasons") or {}).get(str(season)) or {}
    exciting = _load_json(out_dir / "exciting-matches.json")
    luck_shots = _load_json(out_dir / "luck-shots.json")
    referees = _load_json(out_dir / "referees.json")
    performance = _load_json(out_dir / "performance.json")
    careers = _load_json(out_dir / "careers.json")
    players_data = _load_json(out_dir / f"players-{season}.json")
    extras_data = _load_json(out_dir / f"match-extras-{season}.json")
    lineups_data = _load_json(out_dir / f"lineups-{season}.json")

    leagues: dict[str, Any] = {}
    for slug in ("eliteserien", "obosligaen"):
        body = report.get(slug)
        if isinstance(body, dict) and body.get("table"):
            leagues[slug] = _build_league_review(
                slug,
                season,
                body,
                timeline=timeline,
                summary_league=summary_season.get(slug),
                exciting=exciting,
                luck_shots=luck_shots,
                referees=referees,
                performance=performance,
                careers=careers,
                players_data=players_data,
                extras_data=extras_data,
                lineups_data=lineups_data,
                summary_all=summary,
                out_dir=out_dir,
            )
    if not leagues:
        return None
    _next_season_fields(report, leagues)
    return {"season": season, "leagues": leagues}


def write_reviews(out_dir: Path, rebuilt: set[int], root: Path | None = None) -> list[str]:
    """Write `review-<season>.json` for every season on disk that lacks one or was rebuilt."""
    from elitetracker.bundles import seasons_on_disk

    written: list[str] = []
    for season in seasons_on_disk(out_dir):
        if season < REVIEW_MIN_SEASON:
            continue
        path = out_dir / review_name(season)
        if season not in rebuilt and path.exists():
            continue
        payload = review_payload(out_dir, season)
        if payload is None:
            continue
        path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written.append(path.name)
    return written
