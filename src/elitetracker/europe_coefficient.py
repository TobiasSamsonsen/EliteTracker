"""UEFA's ranking of the associations, and where Norway can end on it (``/data/uefa.json``).

The ranking is UEFA's own (``data/uefa.json``, `sources/uefa.py`): five seasons added together, each the points of the association's
clubs over how many clubs it had. What this season can still give is worked out from the matches, by UEFA's regulations for 2026/27
(annex D): 2 points for a win and 1 for a draw, half of it in the qualifying, extra time counted and a shoot-out not; points for the
place in the league phase; and some for every round from the last 16 on. The ranking in June decides the European places of the
Eliteserien season of the same year (`pipeline._europe_by_rank`).

The clubs have a ranking of their own, which seeds them: each club's points over the same five seasons, without the qualifying and
with a smallest sum for a league phase (`LEAST`), and never less than a fifth of its association's.
"""

from __future__ import annotations

import difflib
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from elitetracker.europe_view import COMPS, _load, _odds
from elitetracker.simulation import europe as sim
from elitetracker.sources import europe_results
from elitetracker.sources.europe import matches_of
from elitetracker.sources.uefa import UEFA_PATH, load_coefficients

OURS = "NOR"
AROUND = 4                                                     # associations shown on each side of Norway
ROUND = {"cl": 1.5, "el": 1.0, "ecl": 0.5}                     # for each of the last 16, the quarter-finals, the semi-finals and the final
LEAST = {"cl": 6.0, "el": 3.0, "ecl": 2.5}                     # the fewest points a club can leave a league phase with, in the clubs' ranking
# What the ranking decides for Norway: the last rank of each step, as `pipeline._europe_by_rank` has them, and 10th, the last whose
# champions go straight into the Champions League's league phase.
STEPS = (10, 12, 15, 50)
# Clubs of the qualifying that play for another association than their league's, or that the ratings do not have.
PLAYS_FOR = {"9824": "LIE", "750462": "ISL"}                   # Vaduz, Vestri


def place_points(comp: str) -> np.ndarray:
    """What each place in the league phase gives, 1st to 36th. The Champions League's 6 are for being in it."""
    place = np.arange(1, sim.CLUBS + 1)
    if comp == "ecl":
        return np.where(place <= 8, 4.25 - place / 4, np.maximum(0, 25 - place) / 8)
    return np.maximum(0, 25 - place) / 4 + (6 if comp == "cl" else 0)


def _won(mine: int | None, other: int | None, worth: float) -> float:
    """A match's points for one side: `worth` for a win, half of it for a draw."""
    return 0.0 if mine is None else worth * ((mine > other) + (mine == other) / 2)


def _country(data: dict[str, Any], club: str) -> str | None:
    """A league phase's club's association: a new club's is entered by hand, and missing until then."""
    return OURS if club in data["clubs"] else data["names"][club][1]


def _rounds(state: dict[str, Any], club: str) -> int:
    """How many rounds the club has reached for sure, from the last 16 on."""
    place = next(r["place"] for r in state["table"] if r["club"] == club)
    seen = {stage for stage in sim.STAGES[1:] for tie in state["ties"][stage] if club in tie["clubs"]}
    won = {after for stage, after in zip(sim.STAGES, sim.STAGES[1:]) for tie in state["ties"][stage] if tie["winner"] == club}
    return len(seen | won | ({"r16"} if state["done"] and place <= 8 else set()))


def _clubs(data: dict[str, Any], held: dict[str, Any], states: dict[str, dict[str, Any]], data_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Every club of the season, by association and name -> what its matches and its places have given. A club has one name in both
    files where it is ours or a league phase's (`europe_qualifying` takes it from there)."""
    rated = europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name).get("clubs", {})
    out: dict[tuple[str, str], dict[str, Any]] = {}
    row = lambda country, name: out.setdefault((country, name), {"qualifying": 0.0, "matches": 0.0, "bonus": 0.0, "comp": None})
    for rows in held["matches"].values():
        for _, home, away, hg, ag, *_ in rows:
            for club, mine, other in ((home, hg, ag), (away, ag, hg)):
                country = OURS if club in held["clubs"] else PLAYS_FOR.get(club) or (rated.get(club) or [None, None])[1]
                row(country, held["names"][club][0])["qualifying"] += _won(mine, other, 1)
    for comp, state in states.items():
        for m in matches_of(data, comp):
            for club, mine, other in ((m["home"], m["hg"], m["ag"]), (m["away"], m["ag"], m["hg"])):
                row(_country(data, club), data["names"][club][0])["matches"] += _won(mine, other, 2)
        for r in state["table"]:
            club = row(_country(data, r["club"]), data["names"][r["club"]][0])
            sure = place_points(comp)[r["place"] - 1] if state["done"] else 6 if comp == "cl" else 0
            club |= {"comp": comp, "bonus": float(sure + ROUND[comp] * _rounds(state, r["club"])), "pitch": r["club"]}
    return out


def _ranks(totals: np.ndarray, last: np.ndarray) -> np.ndarray:
    """Every association's rank in every run: level on points, the newest season decides."""
    order = np.argsort(-(np.round(totals * 1000) * 1e6 + np.round(last * 1000)), axis=1)
    ranks = np.empty_like(order)
    ranks[np.arange(len(order))[:, None], order] = np.arange(1, order.shape[1] + 1)
    return ranks


def _plain(name: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if ch.isalnum() or ch == " ")


def _ranked(data: dict[str, Any], states: dict[str, dict[str, Any]], ranking: list[list[Any]]) -> dict[str, int] | None:
    """Each league phase's club -> its place in UEFA's list of clubs, by the name most like its own among its association's clubs
    in a league phase, which are the same few in both; None where they are not."""
    mine: dict[str | None, list[str]] = {}
    for state in states.values():
        for r in state["table"]:
            mine.setdefault(_country(data, r["club"]), []).append(r["club"])
    out = {}
    for country, clubs in mine.items():
        listed = [i for i, row in enumerate(ranking) if row[1] == country and row[5]]
        if len(listed) != len(clubs):
            return None
        alike = lambda club, i: max(difflib.SequenceMatcher(None, _plain(data["names"][club][0]), _plain(name)).ratio() for name in (ranking[i][0], *ranking[i][5]))
        for _, club, i in sorted(((alike(club, i), club, i) for club in clubs for i in listed), reverse=True):
            if club not in out and i not in out.values():
                out[club] = i
    return out


def _club_order(total: np.ndarray, floor: np.ndarray, season: np.ndarray, before: list[list[float]]) -> tuple[np.ndarray, np.ndarray]:
    """Every club's points and rank in UEFA's ranking of the clubs, in every run: its own or a fifth of its association's (`floor`),
    whichever is more; level, the newest season decides, then the one before it (`before`, the oldest first)."""
    points = np.maximum(total, np.floor(floor * 1000 + 1e-6) / 1000)
    older = np.empty(len(before), int)
    older[sorted(range(len(before)), key=lambda i: (before[i][::-1], -i))] = np.arange(len(before))
    whole = lambda values: np.round(values * 1000).astype(np.int64)
    order = np.argsort(-((whole(points) * 100_000 + whole(season)) * 1000 + older), axis=1, kind="stable")
    ranks = np.empty_like(order)
    ranks[np.arange(len(order))[:, None], order] = np.arange(1, order.shape[1] + 1)
    return points, ranks


def _club_ranks(states: dict[str, dict[str, Any]], data: dict[str, Any], ranking: list[list[Any]], gives: dict[str, np.ndarray],
                matches: dict[str, float], fifth: dict[str, np.ndarray], runs: int) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """The Norwegian clubs' totals and places in the clubs' ranking when the season is over, in every run: their place in
    `ranking` -> (totals, ranks). `gives`: what each run adds to what a club's `matches` have given; `fifth`:
    a fifth of each association's total."""
    if not (at := _ranked(data, states, ranking)):
        return {}
    season = np.tile([row[4][-1] for row in ranking], (runs, 1))
    for comp, state in states.items():
        for r in state["table"]:
            season[:, at[r["club"]]] = np.maximum(LEAST[comp], matches[r["club"]] + gives[r["club"]])
    total = season + [sum(row[4][:-1]) for row in ranking]
    points, ranks = _club_order(total, np.stack([fifth[row[1]] for row in ranking], 1), season, [row[4][:-1] for row in ranking])
    return {i: (points[:, i], ranks[:, i]) for i, row in enumerate(ranking) if row[1] == OURS}


def _middle(values: np.ndarray) -> list[float]:
    """Where eight runs of ten are."""
    return [float(v) for v in np.percentile(values, (10, 90), method="nearest")]


def _ahead(data: dict[str, Any], states: dict[str, dict[str, Any]], data_dir: Path, codes: list[str], listed: dict[str, Any],
           points: Counter, runs: int) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]] | None:
    """Every association's total and rank when the season is over, in every run, and what each club adds to what its matches have
    given; None without a strength and an
    association for every club."""
    season = np.tile([float(points[c]) for c in codes], (runs, 1))
    at = {c: i for i, c in enumerate(codes)}
    rng, added = np.random.default_rng(11), {}
    for comp, state in states.items():
        odds = _odds(data_dir / europe_results.STRENGTH_PATH.name, [r["club"] for r in state["table"]])
        if not odds or odds["show"] == "places" or any(_country(data, r["club"]) not in at for r in state["table"]):
            return None
        each = sim.project(state, odds["strength"], odds["model"], draw=(data.get("draw") or {}).get(comp), edge=odds["edge"], pace=odds["pace"], runs=runs)["each"]
        gives = each["earned"] + place_points(comp)[each["place"] - 1] + ROUND[comp] * each["rounds"]
        gives = gives[rng.permutation(runs)]                   # every competition draws the same numbers: one's runs are not the next one's
        for i, club in enumerate(each["clubs"]):
            added[club] = gives[:, i]
            season[:, at[_country(data, club)]] += gives[:, i]
    clubs = np.array([max(1, listed[c]["clubs"]) for c in codes])
    season = np.floor(season / clubs * 1000 + 1e-6) / 1000     # to the thousandth, never rounded up
    total = season + [sum(listed[c]["seasons"][:-1]) for c in codes]
    return total, _ranks(total, season), added


def coefficient_payload(data_dir: Path, runs: int = sim.RUNS) -> dict[str, Any] | None:
    """The associations round Norway, what each Norwegian club has given and its place in the clubs' ranking, Norway's ranks since 2015
    and, where every competition can be priced, how all of it ends in June."""
    ranking = load_coefficients(data_dir / UEFA_PATH.name)
    if ranking is None:
        return None
    listed, season = ranking["associations"], ranking["season"]
    codes, mine = list(listed), listed[OURS]
    out: dict[str, Any] = {"season": season, "updated": ranking["updated"], "rank": mine["rank"], "total": mine["total"], "clubs": mine["clubs"],
                           "left": mine["left"], "seasons": mine["seasons"], "points": mine["points"], "history": ranking["history"]}
    data, held = _load(data_dir)
    states = {comp: sim.bracket(comp, matches_of(data, comp), (data.get("champion") or {}).get(comp)) for comp in COMPS if data.get("all", {}).get(comp)}
    ahead, clubs = None, {}
    if data["season"] == season - 1:
        clubs = _clubs(data, held, states, data_dir)
        names = {name: club for club, (name, _) in held["names"].items() if club in held["clubs"]}
        out["ours"] = sorted(({"id": data["clubs"].get(club.get("pitch")) or names.get(name), "name": name, **{k: club[k] for k in ("comp", "qualifying", "matches", "bonus")}}
                              for (country, name), club in clubs.items() if country == OURS), key=lambda c: -(c["qualifying"] + c["matches"] + c["bonus"]))
        if len(states) == len(COMPS) and any(not s["ties"]["final"] or s["ties"]["final"][0]["winner"] is None for s in states.values()):
            points: Counter = Counter()
            for (country, _), club in clubs.items():
                points[country] += club["qualifying"] + club["matches"]
            ahead = _ahead(data, states, data_dir, codes, listed, points, runs)
    # Next season the oldest of the five no longer counts: where Norway stands then, as it is now.
    after = sorted(codes, key=lambda c: (-sum(listed[c]["seasons"][1:]), -listed[c]["seasons"][-1]))
    place = after.index(OURS)
    out["next"] = {"rank": place + 1, **({"behind": after[place - 1], "by": round(sum(listed[after[place - 1]]["seasons"][1:]) - sum(mine["seasons"][1:]), 3)} if place else {})}
    first = max(0, min(mine["rank"] - 1 - AROUND, len(codes) - 2 * AROUND - 1))
    out["table"] = [{"code": c, **{k: listed[c][k] for k in ("name", "rank", "total", "clubs", "left", "seasons")}} for c in codes[first:first + 2 * AROUND + 1]]
    ranking_of = ranking.get("clubs", [])
    norwegian = {_plain(name): club for club, (name, country, _) in europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name).get("clubs", {}).items()
                 if country == OURS}
    out["ranking"] = [{"id": norwegian.get(_plain(row[0])), "name": row[0], "rank": row[2], "total": max(row[3], round(mine["total"] / 5, 3))} for row in ranking_of if row[1] == OURS]
    if ahead:
        total, rank, added = ahead
        by_pitch = {club["pitch"]: club for club in clubs.values() if "pitch" in club}
        for club in out["ours"]:
            held_club = clubs[OURS, club["name"]]
            club["more"] = round(max(0.0, float(added[held_club["pitch"]].mean()) - club["bonus"]), 2) if "pitch" in held_club else 0
        ends = _club_ranks(states, data, ranking_of, added, {c: club["matches"] for c, club in by_pitch.items()},
                           {c: total[:, i] / 5 for i, c in enumerate(codes)}, runs)
        for row, i in zip(out["ranking"], [i for i, row in enumerate(ranking_of) if row[1] == OURS]):
            if i in ends:
                row |= {"ends": round(float(ends[i][0].mean()), 1), "places": [int(v) for v in _middle(ends[i][1])]}
        order = np.argsort(rank.mean(0), kind="stable").tolist()      # where each association ends on average, each its own place
        places = rank[:, codes.index(OURS)]
        out["finish"] = {"place": int(np.bincount(places).argmax()), "total": round(float(total[:, codes.index(OURS)].mean()), 1),
                         "range": [round(v, 1) for v in _middle(total[:, codes.index(OURS)])],
                         "places": [[row["rank"], round(float((places == row["rank"]).mean()), 4)] for row in out["table"]]}
        for row in out["table"]:
            row["place"] = order.index(codes.index(row["code"])) + 1
            row["ends"] = round(float(total[:, codes.index(row["code"])].mean()), 1)
        ends = rank[:, codes.index(OURS)]
        out["steps"] = [[last, round(float(((ends > above) & (ends <= last)).mean()), 4)] for above, last in zip((0, *STEPS), STEPS)]
        out["runs"] = runs
    else:
        out["steps"] = [[last, None] for last in STEPS]
    return out
