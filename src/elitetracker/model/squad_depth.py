"""Squad depth for the club view: which player each row of fotmob's current squad is, how good he is, and
which places he can fill. The club view's coverage card (``public/app/team.js``) builds the depth chart from
it. Display only: nothing in the rating model or the season simulation reads this module.

The research behind every choice is ``experiments/improvements/squad_coverage.py`` (December 2026, logged in
``PROJECT_STATUS.md`` under "Squad coverage"). In short, a fotmob match rating is a poor measure of a backup:

- it is mostly noise over few minutes: one 90-minute rating scatters 0.75 around the player's level against a
  0.27 spread between players, so a season's rating is half signal only at ~700 minutes (``PRIOR_MINUTES``);
- it depends on the role (league means 2026: keepers 6.71, centre-backs 6.83 ... wingers 7.17), so a
  striker's 7.1 says nothing about him at centre-back;
- it rises with the club: a player at a strong club rates higher for the same play (0.75 of the club's
  offset carries to its players).

So a player's quality here is his rating against his role's league mean, weighed with ``PRIOR_MINUTES`` of a
prior built from his club, market value, age and share of his club's starts (the coach's choice: the one
signal that moved a club's results within its season), blended half and half with his market value for his
age, each standardised within his role across the league's squads. Both halves agree with what coaches do:
within a club, each correlates 0.59 with how often a player starts when he is in the matchday squad. A player
fotmob puts no value on is taken to be worth little (the league's 5th percentile).
"""

from __future__ import annotations

import math
import unicodedata
from collections import defaultdict
from typing import Any, Iterable

import numpy as np

from elitetracker.normalize.matches import Match

PRIOR_MINUTES = 696.0
ROLES = ("gk", "cb", "fb", "cm", "w", "st")
_LINE_ROLE = {"gk": "gk", "def": "cb", "mid": "cm", "fwd": "st"}


def role_of(pos: Any) -> str | None:
    """A role group from fotmob's position id (row * 10 + column, columns 1-9 right to left): keeper,
    centre-back, full-back or wing-back, central midfield, wide (wide midfield or winger), striker."""
    try:
        n = int(pos)
    except (TypeError, ValueError):
        return None
    if n == 11:
        return "gk"
    if n < 21:
        return None
    row, col = n // 10, n % 10
    wide = col in (1, 2, 8, 9)
    if row <= 4:
        return "fb" if wide else "cb"
    if row == 5:
        return "cb" if col == 5 else "fb"
    if row == 6:
        return "cm"
    if row == 7:
        return "w" if wide else "cm"
    if row in (8, 9, 10):  # 83 and 87 are a 4-2-3-1's wide attacking midfielders, 103 and 107 wingers
        return ("w" if col in (1, 2, 3, 7, 8, 9) else "cm" if row == 8 else "st")
    return "st"


def fold_name(name: str) -> str:
    """A name folded for matching fotmob's squad to PitchAPI's players (``foldName`` in team.js did this
    before): no accents, the Nordic letters as their spelled-out forms ("Oeystein" is Øystein)."""
    s = str(name or "").lower()
    for a, b in (("ø", "o"), ("æ", "a"), ("å", "a"), ("ð", "d"), ("þ", "th"), ("ł", "l"), ("ß", "ss")):
        s = s.replace(a, b)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = s.replace("oe", "o").replace("aa", "a").replace("ae", "a")
    return " ".join("".join(c for c in s if "a" <= c <= "z" or c == " ").split())


def _short(folded: str) -> str:
    parts = folded.split(" ")
    return f"{folded[:1]} {parts[-1]}"


def _appearances(matches: Iterable[Match], lineups: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for m in sorted(matches, key=lambda m: (m.date, m.match_id)):
        lineup = lineups.get(m.match_id)
        if not m.played or not lineup:
            continue
        for side, club in (("home", m.home_id), ("away", m.away_id)):
            data = lineup.get(side) or {}
            for start, rows in ((True, data.get("starters") or []), (False, data.get("subs") or [])):
                for row in rows:
                    if not row or not row[0]:
                        continue
                    mins = row[5] if len(row) > 5 and isinstance(row[5], (int, float)) else 0
                    rating = row[4] if len(row) > 4 and isinstance(row[4], (int, float)) else None
                    out.append({"match": m.match_id, "club": str(club), "pid": row[0], "name": row[1], "pos": row[2], "start": start,
                                "mins": float(mins), "rating": float(rating) if rating is not None and mins > 0 else None})
    return out


def match_squads(squads: dict[str, list[list[Any]]], apps: list[dict[str, Any]]) -> dict[str, list[str | None]]:
    """Each squad row's PitchAPI player id, or None for one yet to play: by full name among the players whose
    last club this season is that club, then by first initial and surname there, then by full name anywhere
    in the league (a player who moved between two Eliteserien clubs)."""
    name, last_club = {}, {}
    for a in apps:  # chronological, so the last club wins
        name[a["pid"]] = a["name"]
        last_club[a["pid"]] = a["club"]
    folded = {pid: fold_name(n) for pid, n in name.items()}
    out = {}
    for club, rows in squads.items():
        keys = [fold_name(r[0]) for r in rows]
        found: list[str | None] = [None] * len(rows)
        used: set[str] = set()
        mine = [pid for pid in folded if last_club[pid] == str(club)]
        passes = (
            (mine, lambda k, g: g == k),
            (mine, lambda k, g: _short(g) == _short(k)),
            (list(folded), lambda k, g: g == k),
        )
        for pool, same in passes:
            for i, k in enumerate(keys):
                if found[i] or not k:
                    continue
                hit = next((pid for pid in pool if pid not in used and same(k, folded[pid])), None)
                if hit:
                    found[i] = hit
                    used.add(hit)
        out[str(club)] = found
    return out


def _ols(X: list[list[float]], y: list[float], w: list[float]) -> np.ndarray:
    sw = np.sqrt(np.asarray(w, float))
    beta, *_ = np.linalg.lstsq(np.asarray(X, float) * sw[:, None], np.asarray(y, float) * sw, rcond=None)
    return beta


def squad_depth(squads: dict[str, list[list[Any]]], matches: Iterable[Match], lineups: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Per club, per squad row (same order): ``{pid, q, roles}``. ``q`` is the player's quality in standard
    deviations of his role across the league's squads (0 is a typical squad player there); ``roles`` the
    role groups he can fill, his main one first: fotmob's positions for him, roles he has started in twice
    this season, and the one he has started in most. Rows are fotmob's ``[name, shirt, line, injury,
    positions, value, age]`` (``fotmob.parse_team_squad``)."""
    apps = _appearances(matches, lineups)
    ids = match_squads(squads, apps)

    role_sum, role_min = defaultdict(float), defaultdict(float)
    for a in apps:
        r = role_of(a["pos"])
        if r and a["rating"] is not None:
            role_sum[r] += a["rating"] * a["mins"]
            role_min[r] += a["mins"]
    role_mean = {r: role_sum[r] / role_min[r] for r in role_sum if role_min[r]}

    adj = defaultdict(lambda: [0.0, 0.0])  # pid -> rating above the role mean x minutes, minutes
    club_adj = defaultdict(lambda: [0.0, 0.0])
    starts = defaultdict(lambda: defaultdict(int))
    club_games = defaultdict(set)
    for a in apps:
        club_games[a["club"]].add(a["match"])
        r = role_of(a["pos"])
        if a["start"] and r:
            starts[a["pid"]][r] += 1
        if r and a["rating"] is not None and r in role_mean:
            d = (a["rating"] - role_mean[r]) * a["mins"]
            adj[a["pid"]][0] += d
            adj[a["pid"]][1] += a["mins"]
            club_adj[a["club"]][0] += d
            club_adj[a["club"]][1] += a["mins"]
    club_off = {c: s / m if m else 0.0 for c, (s, m) in club_adj.items()}

    people = []
    for club, rows in squads.items():
        for i, row in enumerate(rows):
            line = row[2] if len(row) > 2 else "mid"
            positions = row[4] if len(row) > 4 else None
            value = row[5] if len(row) > 5 else None
            age = row[6] if len(row) > 6 else None
            pid = ids[str(club)][i]
            listed = [role_of(x) for x in str(positions or "").split(",") if x.strip().isdigit()]
            listed = [r for r in listed if r]
            started = starts.get(pid, {}) if pid else {}
            main = max(started, key=started.get) if started else (listed[0] if listed else _LINE_ROLE.get(line, "cm"))
            roles = [main] + sorted({*listed, *(r for r, n in started.items() if n >= 2)} - {main}, key=ROLES.index)
            s, m = adj.get(pid, (0.0, 0.0)) if pid else (0.0, 0.0)
            share = sum(started.values()) / max(1, len(club_games.get(str(club), ())))
            people.append({"club": str(club), "i": i, "pid": pid, "main": main, "roles": roles, "s": s, "m": m, "share": min(1.0, share),
                           "value": value if isinstance(value, (int, float)) and value > 0 else None,
                           "age": age if isinstance(age, (int, float)) else None})

    logs = sorted(math.log10(p["value"]) for p in people if p["value"])
    low_value = logs[len(logs) // 20] if logs else 5.0
    ages = sorted(p["age"] for p in people if p["age"])
    mid_age = ages[len(ages) // 2] if ages else 25.0
    for p in people:
        p["lv"] = math.log10(p["value"]) if p["value"] else low_value
        p["a"] = p["age"] or mid_age

    # The rating prior: a player's rating above his role, from his club's, his value, his age and his share
    # of the club's starts.
    def x(p: dict[str, Any]) -> list[float]:
        return [1.0, club_off.get(p["club"], 0.0), p["lv"], p["a"], p["a"] ** 2 / 100, p["share"]]

    fit = [p for p in people if p["m"] >= 450 and p["value"] and p["age"]]
    if len(fit) >= 30:
        beta = _ols([x(p) for p in fit], [p["s"] / p["m"] for p in fit], [p["m"] / (p["m"] + PRIOR_MINUTES) for p in fit])
    else:
        beta = np.array([0.0, 0.75, 0.0, 0.0, 0.0, 0.0])
    for p in people:
        prior = float(beta @ x(p))
        p["rate"] = (p["s"] + PRIOR_MINUTES * prior) / (p["m"] + PRIOR_MINUTES)

    def standardise(key: str, out: str) -> None:
        for role in {p["main"] for p in people}:
            group = [p for p in people if p["main"] == role]
            xs = np.array([p[key] for p in group])
            sd = float(xs.std()) or 1.0
            for p in group:
                p[out] = (p[key] - float(xs.mean())) / sd

    standardise("rate", "z_rate")
    standardise("lv", "z_lv")
    # Market value for the age: young players are priced for what they may become.
    vb = _ols([[1.0, p["a"], p["a"] ** 2 / 100] for p in people], [p["z_lv"] for p in people], [1.0] * len(people))
    resid = [p["z_lv"] - float(vb @ [1.0, p["a"], p["a"] ** 2 / 100]) for p in people]
    sd = float(np.std(resid)) or 1.0
    for p, r in zip(people, resid):
        p["q"] = 0.5 * (p["z_rate"] + r / sd)

    out: dict[str, list[dict[str, Any]]] = {str(c): [{} for _ in rows] for c, rows in squads.items()}
    for p in people:
        out[p["club"]][p["i"]] = {"pid": p["pid"], "q": round(p["q"], 2), "roles": p["roles"]}
    return out
