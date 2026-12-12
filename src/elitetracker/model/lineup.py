"""The starting XI on the odds (v9.0): a side that sends out a weaker eleven than it usually does is priced
down once its lineup is confirmed, about an hour before kick-off.

Each side's XI is set against its usual eleven before the match (recent matches counting most,
`XI_HALF_LIFE`), from its sixth match of the season, in two measures:

- usual starters missing;
- the rating gap between the missing regulars and the newcomers who came in for them (paired by role):
  each player's FotMob rating against his role's league mean over his whole career so far, shrunk with
  `PRIOR_MINUTES` toward the mean.

Both are counted against the club's own recent load of them (`LOAD_HALF_LIFE`), since its Elo already
carries the rotation it usually makes. The home side's less the away side's moves the prediction by
`ELO_PER_REGULAR` and `ELO_PER_GAP` Elo, through the same term as the table stakes (`pricing.elo_odds`,
the goals grid too), never the ratings.

The settings are the ones that best explain how the closing market (set after the lineups) moved away from
the model's odds on 2021-2026 Eliteserien, and the weights are the market's own for them, scaled by
`MARKET_SCALE` as results asked for: the regression on noisy features understates the market's reaction
(`experiments/improvements/lineup_signal.py`, `lineup_search.py`; PROJECT_STATUS.md, "v9.0: the starting XIs
on the odds").
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable

XI_HALF_LIFE = 8.0
LOAD_HALF_LIFE = 16.0
PRIOR_MINUTES = 696.0
MIN_MATCHES = 5
MARKET_SCALE = 1.5
ELO_PER_REGULAR = 5.2 * MARKET_SCALE
ELO_PER_GAP = 8.6 * MARKET_SCALE

# League mean FotMob rating per role (Eliteserien 2026, `lineups.json`), the zero of a player's career rating.
ROLE_MEAN = {"gk": 6.71, "cb": 6.83, "fb": 6.95, "st": 7.11, "cm": 7.15, "w": 7.17}
_LINE = {"gk": "gk", "cb": "def", "fb": "def", "cm": "mid", "w": "mid", "st": "fwd"}
_RELATED = {frozenset(p) for p in (("cb", "fb"), ("cm", "w"), ("st", "w"))}


def role_of(pos: Any) -> str | None:
    """A role group from FotMob's position id (row * 10 + column, columns 1-9 right to left), as PitchAPI's
    lineups give it: keeper, centre-back, full-back or wing-back, central midfield, wide (wide midfield or
    winger), striker."""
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


def _weights(n: int, half: float) -> list[float]:
    return [0.5 ** ((n - 1 - i) / half) for i in range(n)]


def usual_xi(past: list[dict[str, int]], half: float = XI_HALF_LIFE) -> dict[str, int]:
    """pid -> usual position, from earlier XIs (pid -> position id), oldest first: the latest XI's line
    counts, filled per line by recency-weighted starts."""
    if not past:
        return {}
    starts: dict[str, float] = defaultdict(float)
    at: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for w, xi in zip(_weights(len(past), half), past):
        for pid, pos in xi.items():
            starts[pid] += w
            at[pid][pos] += w
    main = {pid: max(p, key=p.get) for pid, p in at.items()}
    line_of = {pid: _LINE.get(role_of(pos) or "cm", "mid") for pid, pos in main.items()}
    need: dict[str, int] = defaultdict(int)
    for pos in past[-1].values():
        need[_LINE.get(role_of(pos) or "cm", "mid")] += 1
    out = {}
    for line, k in need.items():
        for pid in sorted((p for p in starts if line_of[p] == line), key=lambda p: -starts[p])[:k]:
            out[pid] = main[pid]
    return out


def _hungarian(cost: list[list[float]]) -> list[int]:
    """Row -> column minimising the sum (rows <= columns)."""
    n, m = len(cost), len(cost[0]) if cost else 0
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [math.inf] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], math.inf, 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j], way[j] = cur, j0
                if minv[j] < delta:
                    delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    out = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


def stand_ins(usual: dict[str, int], xi: dict[str, int]) -> list[tuple[str, str]]:
    """(missing regular, newcomer) pairs: by role, then by side of the pitch."""
    missing = [p for p in usual if p not in xi]
    new = [p for p in xi if p not in usual]
    if not missing or not new:
        return []

    def cost(a: int, b: int) -> float:
        ra, rb = role_of(a), role_of(b)
        fit = 0.0 if ra == rb else 1.0 if ra and rb and frozenset((ra, rb)) in _RELATED else 3.0
        return fit + 0.05 * abs(a % 10 - b % 10)

    if len(missing) <= len(new):
        pick = _hungarian([[cost(usual[r], xi[c]) for c in new] for r in missing])
        return [(missing[i], new[j]) for i, j in enumerate(pick)]
    pick = _hungarian([[cost(usual[r], xi[c]) for r in missing] for c in new])
    return [(missing[i], new[j]) for j, i in enumerate(pick)]


class LineupModel:
    """Walks Eliteserien's played lineups in order (`observe`) and measures an XI against its club's usual
    one (`features`) and a match's two XIs against each other (`shift`, Elo for the home side)."""

    def __init__(self, *, xi_half: float = XI_HALF_LIFE, load_half: float = LOAD_HALF_LIFE,
                 prior: float = PRIOR_MINUTES) -> None:
        self.xi_half, self.load_half, self.prior = xi_half, load_half, prior
        self.xis: dict[tuple[str, int], list[dict[str, int]]] = defaultdict(list)
        self.load: dict[tuple[str, int], dict[str, list[float]]] = defaultdict(lambda: {"k": [], "gap": []})
        self.career: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])

    def rating(self, pid: str) -> float:
        total, mins = self.career.get(pid, (0.0, 0.0))
        return total / (mins + self.prior)

    def _raw(self, club: str, season: int, xi: dict[str, int]) -> dict[str, float] | None:
        past = self.xis.get((club, season)) or []
        if len(past) < MIN_MATCHES or len(xi) != 11:
            return None
        usual = usual_xi(past, self.xi_half)
        return {"k": float(sum(p not in xi for p in usual)),
                "gap": sum(self.rating(r) - self.rating(c) for r, c in stand_ins(usual, xi))}

    def features(self, club: str, season: int, xi: dict[str, int]) -> dict[str, float] | None:
        """How much stronger this XI is than the club's usual send-out (positive: stronger): its own load of
        missing regulars and rating gap less this XI's. None before its sixth match of the season."""
        raw = self._raw(club, season, xi)
        if raw is None:
            return None
        out = {}
        for key, value in raw.items():
            past = self.load[(club, season)][key]
            w = _weights(len(past), self.load_half)
            base = sum(a * x for a, x in zip(w, past)) / sum(w) if past else value
            out[key] = base - value
        return out

    def shift(self, season: int, home: str, away: str, home_xi: dict[str, int], away_xi: dict[str, int]) -> float | None:
        """Elo for the home side from the two XIs; None when either side cannot be measured yet."""
        fh = self.features(home, season, home_xi)
        fa = self.features(away, season, away_xi)
        if fh is None or fa is None:
            return None
        return ELO_PER_REGULAR * (fh["k"] - fa["k"]) + ELO_PER_GAP * (fh["gap"] - fa["gap"])

    def observe(self, season: int, home: str, away: str, lineup: dict[str, Any]) -> None:
        """Learn from a played match's lineup (`data/lineups.json` format): its XIs join the clubs' records
        and loads, then its players' ratings their careers."""
        sides = []
        for side, club in (("home", home), ("away", away)):
            data = lineup.get(side) or {}
            starters = [r for r in data.get("starters") or [] if r and r[0]]
            rows = starters + [r for r in data.get("subs") or [] if r and r[0]]
            sides.append(rows)
            if len(starters) != 11:
                continue
            xi = {r[0]: r[2] for r in starters}
            raw = self._raw(club, season, xi)
            if raw is not None:
                for key, value in raw.items():
                    self.load[(club, season)][key].append(value)
            self.xis[(club, season)].append(xi)
        for rows in sides:
            for r in rows:
                if len(r) > 5 and isinstance(r[4], (int, float)) and isinstance(r[5], (int, float)) and r[5] > 0:
                    career = self.career[r[0]]
                    career[0] += (r[4] - ROLE_MEAN[role_of(r[2]) or "cm"]) * r[5]
                    career[1] += r[5]


def walk(matches: Iterable[tuple[int, Any]], lineups: dict[str, Any], *, on_match=None,
         model: LineupModel | None = None) -> LineupModel:
    """A LineupModel over played (season, Match) pairs in date order. `on_match(season, match, model)` is
    called before each is learnt from, for a walk-forward table."""
    model = model or LineupModel()
    for season, match in sorted(matches, key=lambda sm: (sm[1].date, sm[1].match_id)):
        lineup = lineups.get(match.match_id)
        if not match.played or not lineup:
            continue
        if on_match is not None:
            on_match(season, match, model)
        model.observe(season, match.home_id, match.away_id, lineup)
    return model


def xi_of(lineup_side: dict[str, Any] | None) -> dict[str, int] | None:
    """A lineup side's XI (pid -> position id), or None unless it has eleven starters."""
    starters = [r for r in (lineup_side or {}).get("starters") or [] if r and r[0]]
    return {r[0]: r[2] for r in starters} if len(starters) == 11 else None
