"""The pages of the Champions League, the Europa League and the Conference League (``/data/europe-cl.json`` and so on).

From ``data/europe.json`` (every match, `sources/europe.py`) and, when it is there, ``data/europe_strength.json``: a
strength per club and the goals model, which the refresh works out after every round (`sources/europe_results.py`). With ``"show": "places"`` in it the page has each club's chance of every place in the
league phase and no other odds. Without the strengths, or with a club missing from them, the page has its table, its
matches and its bracket, and no odds: nothing is guessed. Clubs are numbered by their place in ``clubs``. `match_payloads`
makes each match's own file (``/data/europe-match/<id>.json``) from the same page and what was read of the match itself.

The qualifying (`sources/europe_qualifying.py`) comes with them: the page's ``qualifying`` has every tie of the competition's
rounds before the league phase, its clubs numbered on their own, and ``road`` each Norwegian club's way through them. From July
until the new season's league phases are listed, that is all a page has. Its matches have the odds the strengths' file holds for each.
`europe_payload` is the Norwegian clubs' own file (``/data/europe.json``).
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from elitetracker import europe_excitement as fun
from elitetracker.model.europe_rating import points
from elitetracker.simulation import europe as sim
from elitetracker.sources import europe_qualifying as quali
from elitetracker.sources import europe_results
from elitetracker.sources.europe import EUROPE_PATH, SHORT_NAMES, load_europe, matches_of, standings
from elitetracker.sources.europe_details import CREST_DIR, crest_key, load_details, match_key

COMPS = tuple(sim.ROUNDS)
_OSLO = ZoneInfo("Europe/Oslo")
TOP = 5             # likely clubs named for one side of a tie


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _when(utc: str) -> dict[str, str]:
    """The Norwegian date and time of a kick-off."""
    at = datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(_OSLO)
    return {"date": f"{at:%Y-%m-%d}", "time": f"{at:%H:%M}"}


# ---------- the qualifying ----------------------------------------------------------------------------

def _load(data_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """The league phases and the qualifying of one season, the newest there is: the other one empty where it is of another."""
    data, held = load_europe(data_dir / EUROPE_PATH.name), quali.load_qualifying(data_dir / quali.QUALIFYING_PATH.name)
    if held["season"] is not None and held["season"] != data["season"]:
        if data["season"] is None or held["season"] > data["season"]:
            data = {"season": held["season"], "clubs": {}, "matches": [], "all": {}, "names": {}}
        else:
            held = {"season": None, "clubs": [], "names": {}, "matches": {}}
    return data, held


def _quali_club(held: dict[str, Any], club: str) -> dict[str, Any]:
    name, crest = held["names"][club]
    ours = club in held["clubs"]
    return {"name": name, "id": club if ours else None, **({"short": SHORT_NAMES[name]} if name in SHORT_NAMES else {}),
            **({"crest": f"europe/{crest}"} if not ours and (CREST_DIR / f"{crest}.webp").exists() else {})}


def _quali_key(leg: dict[str, Any]) -> str:
    return match_key(f"fotmob/{leg['id']}")


def _leg(leg: dict[str, Any]) -> dict[str, Any]:
    return {"id": _quali_key(leg), "r": leg["round"], **_when(leg["utc"]), **({"score": [leg["hg"], leg["ag"]]} if leg["hg"] is not None else {}),
            **({"end": leg["end"]} if leg["end"] else {})}


def _quali_odds(data_dir: Path) -> dict[str, dict[str, Any]]:
    """A qualifying match's id at fotmob -> its odds and expected goals, as it stands or stood before its day."""
    path = data_dir / europe_results.STRENGTH_PATH.name
    held = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {} if held.get("show") == "places" else {match: {"goals": v[:2], "p": v[2:]} for match, v in held.get("qualifying", {}).items()}


def _quali_page(comp: str, held: dict[str, Any], listed: list[dict[str, Any]], odds: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Every tie of one competition's qualifying, ``c`` the club at home in the second leg first."""
    mine = [tie for tie in listed if tie["comp"] == comp]
    if not mine:
        return None
    clubs = list(dict.fromkeys(club for tie in mine for club in tie["clubs"]))
    at = {club: i for i, club in enumerate(clubs)}
    rows = [{"r": tie["round"], "c": [at[c] for c in tie["clubs"]], "goals": tie["goals"] if any(leg["hg"] is not None for leg in tie["legs"]) else None,
             "legs": [_leg(leg) | {"h": at[leg["home"]], "a": at[leg["away"]]} | odds.get(str(leg["id"]), {}) for leg in tie["legs"]],
             **({"won": at[tie["winner"]]} if tie["winner"] else {}), **({"end": tie["end"]} if tie["end"] else {})}
            for tie in sorted(mine, key=lambda t: quali.ORDER.index(t["round"]))]
    return {"clubs": [_quali_club(held, c) for c in clubs], "ties": rows}


def _road(club: str, held: dict[str, Any], listed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One Norwegian club's qualifying matches, in whichever competitions they were, its own goals first."""
    out = []
    for tie in listed:
        for leg in tie["legs"] if club in tie["clubs"] else []:
            home, row = leg["home"] == club, _leg(leg)
            if "score" in row and not home:
                row["score"] = row["score"][::-1]
            out.append(row | {"comp": tie["comp"], "home": home, "other": _quali_club(held, leg["away" if home else "home"])})
    return sorted(out, key=lambda r: (r["date"], r["time"]))


def _roads(comp: str, held: dict[str, Any], listed: list[dict[str, Any]], league: dict[str, str]) -> list[dict[str, Any]]:
    """The Norwegian clubs that came through qualifying to this competition, are on their way or went out here. `league`: our
    clubs in a league phase -> its competition; the others have what they wait for (``now``, ``stage``) beside their matches."""
    out = []
    for club in held["clubs"]:
        where = {"comp": league[club]} if club in league else quali.standing(club, listed)
        if where and where["comp"] == comp:
            out.append({"id": club, "name": held["names"][club][0], **{k: v for k, v in where.items() if k != "comp"}, "matches": _road(club, held, listed)})
    return out


def _quali_matches(page: dict[str, Any], held: dict[str, Any], listed: list[dict[str, Any]], odds: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The own files of one competition's qualifying matches: the clubs with the season's matches before this one, and the other leg."""
    out = {}
    for tie in listed:
        for n, leg in enumerate(tie["legs"]) if tie["comp"] == page["comp"] else []:
            def club(key: str) -> dict[str, Any]:
                past = [o for t in listed for o in t["legs"] if leg[key] in t["clubs"] and o["hg"] is not None and o["utc"] < leg["utc"]]
                form = [{**{k: v for k, v in _leg(o).items() if k in ("id", "date", "score")}, "home": o["home"] == leg[key],
                         "other": _quali_club(held, o["away"] if o["home"] == leg[key] else o["home"])} for o in sorted(past, key=lambda o: o["utc"], reverse=True)[:5]]
                return {**_quali_club(held, leg[key]), "form": form}
            row = {**_leg(leg), **odds.get(str(leg["id"]), {}), "comp": page["comp"], "season": page["season"], "rounds": page["rounds"], "home": club("home"), "away": club("away")}
            if n and tie["winner"]:                             # the tie is settled in its second leg
                row["won"] = "home" if tie["winner"] == leg["home"] else "away"
            if len(tie["legs"]) == 2:
                other = tie["legs"][1 - n]
                row["leg"] = {"n": n + 1, **{k: v for k, v in _leg(other).items() if k in ("id", "date", "time", "score")}, "home": other["home"] == leg["home"]}
            out[row["id"]] = row
    return out


def europe_payload(path: Path = EUROPE_PATH) -> dict[str, Any] | None:
    """What the Overview and the club pages show: each match of a Norwegian club with its date and time, the id of its page and the
    other club's crest and short name, and where each of our clubs stands. A qualifying match's ``comp`` ends in q."""
    data, held = _load(path.parent)
    listed = {(comp, r[0], data["names"].get(r[1], [None])[0]): r for comp, all_rows in data.get("all", {}).items() for r in all_rows}
    rows = []
    for m in data["matches"]:
        rows.append({"comp": m["comp"], **_when(m["utc"]), **{k: m[k] for k in ("home", "away", "home_id", "away_id", "home_goals", "away_goals")}})
        if (row := listed.get((m["comp"], m["utc"], m["home"]))) and len(row) > 5:
            rows[-1] |= {"id": match_key(row[5]), "crest": f"europe/{crest_key(row[2] if m['home_id'] else row[1])}"}
        if short := SHORT_NAMES.get(m["away"] if m["home_id"] else m["home"]):
            rows[-1]["short"] = short
    clubs, waiting, listed = standings(data), [], quali.ties(held)
    seen = {club["id"] for club in clubs}
    for club in held["clubs"]:
        name = held["names"][club][0]
        for m in _road(club, held, listed):
            if m["other"]["id"] and not m["home"]:
                continue                                        # two of ours: the home side's row stands for both
            sides = [(name, club), (m["other"]["name"], m["other"]["id"])][:: 1 if m["home"] else -1]
            score = m.get("score", [None, None])[:: 1 if m["home"] else -1]
            rows.append({"comp": f"{m['comp']}q", "date": m["date"], "time": m["time"], "home": sides[0][0], "away": sides[1][0], "home_id": sides[0][1],
                         "away_id": sides[1][1], "home_goals": score[0], "away_goals": score[1], "id": m["id"],
                         **{k: m["other"][k] for k in ("crest", "short") if k in m["other"]}})
        if club not in seen and (where := quali.standing(club, listed)):
            waiting.append({"id": club, "name": name, **where})
    clubs += sorted(waiting, key=lambda c: (c["now"] == "out", COMPS.index(c["comp"])))
    return {"season": data["season"], "matches": sorted(rows, key=lambda r: (r["date"], r["time"], r["home"])), "clubs": clubs} if rows else None


# ---------- the competitions --------------------------------------------------------------------------

def rated_crests(data_dir: Path) -> dict[str, list[str]]:
    """Each rated club from abroad -> [name, its crest's file]: the one held for Europe's matches, or its own by its fotmob id."""
    held = europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name)
    listed = {name: crest_key(club) for club, (name, _) in load_europe(data_dir / EUROPE_PATH.name).get("names", {}).items()}
    seen = quali.load_qualifying(data_dir / quali.QUALIFYING_PATH.name)["names"]
    return {club: [name, seen[club][1] if club in seen else listed.get(name) or crest_key(f"fotmob/{club}")]
            for club, (name, country, _) in {**held.get("second", {}).get("clubs", {}), **held.get("clubs", {})}.items() if country != "NOR"}


def ratings_payload(data_dir: Path, ours: dict[str, tuple[str, float]], obos: dict[str, tuple[str, float]] | None = None) -> dict[str, Any] | None:
    """Every club in Europe and every league by one rating (``/data/europe-ratings.json``), from `europe_results`' strengths.

    ``ours``: Eliteserien's clubs, id -> (name, the rating the site shows), and ``obos`` OBOS-ligaen's: the same number, on the same scale.
    ``clubs``: [name, country, rating, our id or null, crest or null], the best first; ``leagues``: [country, league, rating, clubs,
    the best one's place in ``clubs``], a league's rating its clubs' mean. A country without a league here has clubs and no league. A second
    division, and a club in one, has a 2 at the end."""
    held = europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name)
    if not held or not ours:
        return None
    crests = {club: key for club, (_, key) in rated_crests(data_dir).items()}
    obos, second = obos or {}, held.get("second", {"countries": {}, "clubs": {}})
    site = ours | obos
    abroad = {club: v for club, v in (second["clubs"] | held["clubs"]).items() if v[1] != "NOR"}
    names = {club: (name, country) for club, (name, country, _) in abroad.items()} | {club: (name, "NOR") for club, (name, _) in site.items()}
    rated = {club: points(strength) for club, (_, _, strength) in abroad.items()} | {club: rating for club, (_, rating) in site.items()}
    below = (obos.keys() | (second["clubs"].keys() - held["clubs"].keys())) - ours.keys()
    clubs, members = [], defaultdict(list)              # (country, whether it is the second division) -> its clubs' places in the list
    for club, rating in sorted(rated.items(), key=lambda item: (-item[1], names[item[0]][0])):
        name, country = names[club]
        crest = crests.get(club) if club not in site else None
        members[country, club in below].append((len(clubs), rating))
        clubs.append([name, country, round(rating), club if club in site else None, f"europe/{crest}" if crest and (CREST_DIR / f"{crest}.webp").exists() else None,
                      *([2] if club in below else [])])
    leagues = []
    for two, named in ((False, held["countries"]), (True, second["countries"] | ({"NOR": "OBOS-ligaen"} if obos else {}))):
        for country, league in named.items():
            if league and (own := members[country, two]):
                leagues.append([country, league, round(sum(r for _, r in own) / len(own)), len(own), own[0][0], *([2] if two else [])])
    return {"asof": held["asof"], "clubs": clubs, "leagues": sorted(leagues, key=lambda row: -row[2])}


def with_places(europe: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """``europe.json`` with each of our clubs' chance of every place (``places``), while its league phase is on."""
    known = {(page["comp"], club["id"]): row["places"] for page in pages if not page["done"]
             for club, row in zip(page["clubs"], page["table"]) if club["id"] and "places" in row}
    return europe | {"clubs": [club | ({"places": p} if (p := known.get((club["comp"], club["id"]))) else {}) for club in europe["clubs"]]}


def with_ratings(page: dict[str, Any], rated: dict[str, Any] | None) -> dict[str, Any]:
    """A competition's page with each club's rating as it is now (``rating``), from the `ratings_payload`, which a match to come is shown with.
    A club the list lacks, such as a cup winner from a second division, has the one after its last match here."""
    now = {club: known["rating"] for club, known in _rated_clubs(rated).items()}
    key = lambda club: club.get("id") or club["name"]
    last = {key(page["clubs"][m[side]]): round(m["rated"][i]) for m in sorted((m for m in page["matches"] if "rated" in m), key=lambda m: m["date"])
            for side, i in (("h", 0), ("a", 2))} if rated else {}
    now = last | now
    give = lambda part: part | {"clubs": [club | ({"rating": now[key(club)]} if key(club) in now else {}) for club in part["clubs"]]}
    return give(page) | ({"qualifying": give(page["qualifying"])} if "qualifying" in page else {})


def _rated_clubs(rated: dict[str, Any] | None) -> dict[str, dict[str, int]]:
    """Each club's rating and place in Europe: our own clubs by their id, the others by name, which both files take from the same clubs."""
    return {club[3] or club[0]: {"rating": club[2], "rank": n} for n, club in enumerate((rated or {"clubs": []})["clubs"], 1)}


def competition_payload(comp: str, data_dir: Path, times: int = sim.RUNS) -> dict[str, Any] | None:
    """One competition's page. A played match has ``rated`` where it is known: the home side's rating after it and its change, the away side's."""
    page = _competition(comp, data_dir, times)
    moved = europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name).get("rated", {})
    if page and moved:
        ties = [*(tie for stage in page["ties"].values() for tie in stage), *page.get("qualifying", {}).get("ties", ())]
        for m in [*page["matches"], *(leg for tie in ties for leg in tie["legs"])]:
            if "score" in m and m.get("id") in moved:
                m["rated"] = moved[m["id"]]
    return page


def _competition(comp: str, data_dir: Path, times: int) -> dict[str, Any] | None:
    data, held = _load(data_dir)
    listed, drawn_ties = data.get("all", {}).get(comp), quali.ties(held)
    before = {k: v for k, v in (("qualifying", _quali_page(comp, held, drawn_ties, _quali_odds(data_dir))),
                                ("road", _roads(comp, held, drawn_ties, {c["id"]: c["comp"] for c in standings(data)}))) if v}
    if not listed:
        return {"comp": comp, "season": data["season"], "rounds": sim.ROUNDS[comp], "done": False, "clubs": [], "table": [], "matches": [],
                "ties": {stage: [] for stage in sim.STAGES}, **before} if before else None
    matches = matches_of(data, comp)
    state = sim.bracket(comp, matches, (data.get("champion") or {}).get(comp))
    clubs = [r["club"] for r in state["table"]]
    at = {c: i for i, c in enumerate(clubs)}
    ours = [c for c in clubs if c in data["clubs"]]
    odds = _odds(data_dir / europe_results.STRENGTH_PATH.name, clubs)
    places = None
    if odds and odds["show"] == "places":       # where the league phase can end, and nothing else
        places, odds = (None if state["done"] else sim.project(state, odds["strength"], odds["model"], edge=odds["edge"], pace=odds["pace"], runs=times)), None
    runs = sim.project(state, odds["strength"], odds["model"], draw=(data.get("draw") or {}).get(comp), follow=tuple(ours), edge=odds["edge"],
                       pace=odds["pace"], runs=times) if odds else None

    def match(m: dict[str, Any], stage: str | int, neutral: bool = False, lead: int = 0) -> dict[str, Any]:
        row = {"r": stage, **_when(m["utc"]), "h": at[m["home"]], "a": at[m["away"]]}
        if m.get("id"):
            row["id"] = match_key(m["id"])
        if m["hg"] is not None:
            row["score"] = [m["hg"], m["ag"]]
            if m.get("id") and (xg := _xg(load_details(data_dir, m["id"]))):
                row["xg"] = xg
        if goals := _goals(odds, m, neutral, lead):
            row["goals"] = [_round(v, 3) for v in goals]
            row["p"] = [_round(v, 3) for v in sim.score_odds(*goals, odds["model"])]
        return row

    table = []
    for r in state["table"]:
        row = {k: r[k] for k in ("place", "played", "won", "drawn", "lost", "gf", "ga", "points")}
        if runs:
            row["reach"] = {k: _round(v) for k, v in runs["reach"][r["club"]].items()}
        if known := runs or places:
            row["places"] = [_round(v) for v in known["places"][r["club"]]]
            row["xpts"] = _round(known["points"][r["club"]], 1)
        table.append(row)

    league = [match(m, m["round"]) for m in state["league"]]
    ties = {}
    # The bracket's two halves, once the last 16 is drawn: its seeded clubs from the top to the bottom, four in each.
    drawn = {c: i // 4 for i, c in enumerate((data.get("draw") or {}).get(comp) or [])}
    half = {c: drawn[one] for tie in state["ties"]["r16"] for one in tie["clubs"] if one in drawn for c in tie["clubs"]}
    for stage in sim.STAGES:
        ties[stage] = []
        for tie in state["ties"][stage]:
            a, b = tie["clubs"]
            row = {"c": [at[a], at[b]], "goals": tie["goals"] if any(m["hg"] is not None for m in tie["legs"]) else None,
                   "legs": [match(m, stage, stage == "final", tie["legs"][0]["ag"] - tie["legs"][0]["hg"] if n and tie["legs"][0]["hg"] is not None else 0) for n, m in enumerate(tie["legs"])], "path": _path(state, stage, a)}
            if (side := next((half[c] for c in (a, b) if c in half), None)) is not None and stage != "final":
                row["half"] = side
            if tie["winner"] is not None:
                row["won"] = at[tie["winner"]]
            elif runs:                                         # the chance of the first club, out of the two still in it
                after = {"playoff": "r16", "r16": "qf", "qf": "sf", "sf": "final", "final": "win"}[stage]
                row["p"] = _round(runs["reach"][a][after])
            ties[stage].append(row)

    if odds:
        _entertainment(comp, state, odds, league, ties, data_dir, times)
    out = {"comp": comp, "season": data["season"], "rounds": sim.ROUNDS[comp], "done": state["done"],
           "clubs": [{"name": data["names"][c][0], "id": data["clubs"].get(c),
                      **({"short": short} if (short := SHORT_NAMES.get(data["names"][c][0])) else {}),
                      **({} if c in data["clubs"] else {"crest": f"europe/{crest_key(c)}"})} for c in clubs],
           "table": table, "matches": league, "ties": ties, **before}
    if places:
        out["runs"] = places["runs"]
    if runs:
        # Once the halves are drawn the page parts the clubs between them, so all are listed (eight at most).
        likely = lambda side: [[at[c], _round(p, 3)] for c, p in sorted(side.items(), key=lambda q: -q[1])[:None if half else TOP] if p >= 0.005]

        def both(pair: list) -> list:                          # the two ties of one part of the bracket are alike until the draw
            sides = []
            for k in (0, 1):
                total: dict[str, float] = {}
                for spot in pair:
                    for c, p in spot[k].items():
                        total[c] = total.get(c, 0) + p
                sides.append(likely(total))
            return sides
        spots = runs["spots"]
        out["spots"] = {st: [both(spots[st][i:i + 2]) for i in range(0, len(spots[st]), 2)] for st in ("playoff", "r16", "qf", "sf")}
        total = {}
        for side in spots["final"][0]:
            for c, p in side.items():
                total[c] = total.get(c, 0) + p
        out["spots"]["final"] = [[likely(total)]]
        out["met"] = {st: {str(at[c]): [[at[o], _round(p, 3), _round(won, 3)] for o, p, won in rows[:TOP]] for c, rows in by.items() if rows}
                      for st, by in runs["met"].items()}
        out["swing"] = {str(at[c]): {k: v if k == "match" or v is None else [_round(p, 3) for p in v] for k, v in row.items()} for c, row in runs["swing"].items()}
        out["enough"] = {str(cut): [[p, _round(v, 3)] for p, v in curve] for cut, curve in runs["enough"].items()}
        out["runs"] = runs["runs"]
    return out


def _goals(odds: dict[str, Any] | None, m: dict[str, Any], neutral: bool, lead: int = 0) -> tuple[float, float] | None:
    """The two sides' expected goals before kick-off, `lead` the home side's from the first leg. A match that has begun has them as they stood before its day (`played`); without
    those, one played by the day the strengths are from has none: they have seen its result."""
    if not odds:
        return None
    if held := odds["played"].get(m.get("id")):
        return held[0], held[1]
    if m["hg"] is not None and m["utc"][:10] <= odds["asof"]:
        return None
    gap = odds["strength"][m["home"]] - odds["strength"][m["away"]] + (0 if neutral else odds["edge"].get(m["home"], 0)) + sim.held_back(lead, odds["model"])
    home, away = sim.rates(gap, 0 if neutral else 1, odds["model"], odds["pace"][m["home"]] + odds["pace"][m["away"]])
    return float(home), float(away)


def _entertainment(comp: str, state: dict[str, Any], odds: dict[str, Any], league: list[dict[str, Any]],
                   ties: dict[str, list[dict[str, Any]]], data_dir: Path, times: int) -> None:
    """`fun` on every match with odds: its raw entertainment score before kick-off, and after once played (`europe_excitement`).
    A league match is judged on its round's eve, with the strengths the clubs had then."""
    names = [r["club"] for r in state["table"]]
    floor = odds["floor"]

    def sides(m: dict[str, Any]) -> tuple[float, float]:
        held = odds["played"].get(m.get("id"))
        return (held[2], held[3]) if held else (odds["strength"][m["home"]], odds["strength"][m["away"]])

    def rate(row: dict[str, Any], m: dict[str, Any], races: list, pair: tuple[float, float], field: list[float], left: float, weight: float) -> None:
        score = row.get("score")
        outcome = None if score is None else 0 if score[0] > score[1] else 1 if score[0] == score[1] else 2
        swing, did = fun.moves(races, row["p"], outcome)
        strength = fun.quality(comp, pair, field, floor)
        row["fun"] = [fun.before(row["p"], row["goals"], strength, swing, left, weight)]
        if score is not None:
            row["fun"].append(fun.after(score, row["p"], row["goals"], load_details(data_dir, m["id"]) if m.get("id") else None,
                                        strength, swing, did, left, weight))

    weight = fun.STAKES_WEIGHT[comp]
    ahead = None                                                               # one run of the rounds not yet started
    for n in range(1, sim.ROUNDS[comp] + 1):
        mine = [i for i, m in enumerate(state["league"]) if m["round"] == n]
        strength = {c: v for i in mine for c, v in zip((state["league"][i]["home"], state["league"][i]["away"]), sides(state["league"][i]))}
        if len(strength) < len(names) or not all("p" in league[i] for i in mine):
            continue
        played = any(state["league"][i]["hg"] is not None for i in mine)
        if played or ahead is None:
            eve = {**state, "done": False, "league": [{**m, "hg": None, "ag": None} if m["round"] >= n else m for m in state["league"]]}
            stakes = sim.league_stakes(eve, strength, odds["model"], edge=odds["edge"], pace=odds["pace"], runs=times)
            ahead = None if played else stakes
        else:
            stakes = ahead
        for i in mine:
            m = state["league"][i]
            rate(league[i], m, fun.league_races(stakes[i]), (strength[m["home"]], strength[m["away"]]), list(strength.values()),
                 (sim.ROUNDS[comp] - n + 1) * fun.SEASON / sim.ROUNDS[comp], weight)
    for stage, rows in ties.items():
        for tie, listed in zip(rows, state["ties"][stage]):
            legs = [(row, m) for row, m in zip(tie["legs"], listed["legs"]) if "p" in row]
            for k, (row, m) in enumerate(legs):
                first = stage != "final" and m is listed["legs"][0]
                back = next((r["goals"] for r, o in legs if o is not m), row["goals"][::-1])
                lead = 0
                if not first and stage != "final":
                    if listed["legs"][0]["hg"] is None:
                        continue                                                # not known before the first leg is played
                    lead = listed["legs"][0]["ag"] - listed["legs"][0]["hg"]
                races = fun.tie_races(row["goals"], lead, back[::-1] if first else None)
                rate(row, m, races, sides(m), list(odds["strength"].values()), 2 if first else 1, weight * fun.STAGE_WEIGHT[stage])


def _xg(details: dict[str, Any] | None) -> list[float] | None:
    """Each side's expected goals, from its shots."""
    shots = ((details or {}).get("extras") or {}).get("shots")
    return [_round(sum(s[4] or 0 for s in shots if s[1] == side and not s[7]), 1) for side in (0, 1)] if shots else None


def match_payloads(page: dict[str, Any], data_dir: Path, rated: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Each match of one competition's page with a page of its own: id -> the two clubs with their places and their form
    before it, the odds or the result, the other leg, and the match itself (`sources/europe_details.py`). ``rated``, the `ratings_payload`:
    each club gets its rating and its place among all of Europe's (``rating``, ``rank``), as they are now; a club it lacks gets neither. Once
    played, a side's rating is the one after the match, and ``change`` what the match gave it."""
    data, held = _load(data_dir)
    known = _rated_clubs(rated)
    listed = data.get("all", {}).get(page["comp"], [])
    pitch = {match_key(row[5]): row[5] for row in listed if len(row) > 5}
    every = page["matches"] + [leg for ties in page["ties"].values() for tie in ties for leg in tie["legs"]]
    name = lambda i: {k: page["clubs"][i].get(k) for k in ("name", "id", "crest")}
    when = lambda m: (m["date"], m["time"])
    out = {}
    for n, m in enumerate(every):
        if "id" not in m:
            continue

        def club(i: int) -> dict[str, Any]:
            past = sorted((o for o in every if "score" in o and i in (o["h"], o["a"]) and when(o) < when(m)), key=when)[-5:]
            form = [{"id": o.get("id"), "date": o["date"], "home": o["h"] == i, "score": o["score"], "other": name(o["a"] if o["h"] == i else o["h"])}
                    for o in reversed(past)]
            return {**name(i), **{k: page["table"][i][k] for k in ("place", "played", "won", "drawn", "lost", "gf", "ga", "points")}, "form": form}
        row = {k: m[k] for k in ("id", "r", "date", "time", "score", "p", "goals", "xg", "fun") if k in m}
        row |= {"comp": page["comp"], "season": page["season"], "rounds": page["rounds"], "home": club(m["h"]), "away": club(m["a"])}
        other = next((o for o in every if o is not m and o["r"] == m["r"] and isinstance(m["r"], str) and {o["h"], o["a"]} == {m["h"], m["a"]}), None)
        if other:
            row["leg"] = {"n": 2 if when(other) < when(m) else 1, **{k: other[k] for k in ("id", "date", "time", "score") if k in other},
                          "home": other["h"] == m["h"]}
        swing = {side: page["swing"][str(m[k])] for side, k in (("home", "h"), ("away", "a")) if page.get("swing", {}).get(str(m[k]), {}).get("match") == n}
        if swing:
            row["swing"] = swing
        row |= {k: v for k, v in (load_details(data_dir, pitch[m["id"]]) or {}).items() if v} if "score" in m else {}
        out[m["id"]] = row
    out |= _quali_matches(page, held, quali.ties(held), _quali_odds(data_dir))
    moved = europe_results.load_ratings(data_dir / europe_results.RATINGS_PATH.name).get("rated", {})
    for row in out.values():
        for side, i in ((row["home"], 0), (row["away"], 2)):
            side |= known.get(side["id"] or side["name"], {})
            if "score" in row and row["id"] in moved:
                side |= {"rating": round(moved[row["id"]][i]), "change": round(moved[row["id"]][i + 1])}
    return out


def _path(state: dict[str, Any], stage: str, club: str) -> int:
    """Which part of the bracket a tie belongs to: one of four paths, two halves, or the one."""
    place = next(r["place"] for r in state["table"] if r["club"] == club)
    path = next(i for i, groups in enumerate(sim.PATHS) if any(place in g for g in groups))
    return {"playoff": path, "r16": path, "qf": path // 2}.get(stage, 0)


def _odds(path: Path, clubs: list[str]) -> dict[str, Any] | None:
    if not path.exists():
        return None
    held = json.loads(path.read_text(encoding="utf-8"))
    if any(c not in held["clubs"] for c in clubs):
        print(f"Europe: no odds, no strength for {[c for c in clubs if c not in held['clubs']]}")
        return None
    return {"model": held["model"], "show": held.get("show"), "asof": held.get("asof", "9999"), "played": held.get("played", {}),
            "floor": float(np.percentile([v["s"] for v in held["clubs"].values()], 5)), "strength": {c: held["clubs"][c]["s"] for c in clubs},
            "edge": {c: held["clubs"][c].get("turf", 0.0) for c in clubs}, "pace": {c: held["clubs"][c].get("pace", 0.0) for c in clubs}}


def check(data_dir: Path) -> None:
    """Make every European page of what is stored, with a handful of simulated seasons; raises what the site's build would."""
    pages = [page for comp in COMPS if (page := competition_payload(comp, data_dir, times=20))]
    europe = europe_payload(data_dir / EUROPE_PATH.name)
    if europe is not None:
        with_places(europe, pages)
    for page in pages:
        match_payloads(page, data_dir)
