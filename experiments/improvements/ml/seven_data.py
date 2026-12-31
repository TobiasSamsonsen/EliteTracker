"""What `seven.py` reads (protocol: seven.md): who played where, how good every club was, and players' birth dates and heights. The project's Python, from the repo root. Research only.

    PYTHONPATH=src python experiments/improvements/ml/seven_data.py FOLDER DATASET

FOLDER holds data/raw/europe_*.json; DATASET the open `transfermarkt-datasets` files (CC0, github.com/dcaribou/transfermarkt-datasets): players, games, game_lineups .csv.gz. Nothing is asked of Transfermarkt.
"""
import csv
import datetime as dt
import gzip
import json
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

H = Path("experiments/improvements/out/ml"); G = H / "gaps"; DAY0 = dt.date(2014, 1, 1).toordinal()
fold = lambda s: " ".join("".join(c for c in unicodedata.normalize("NFKD", s.lower().replace("ø", "o").replace("æ", "ae").replace("ð", "d").replace("þ", "th").replace("ł", "l").replace("ı", "i").replace("đ", "d")) if c.isalnum() or c in " -").replace("-", " ").split())


def main():
    root, data = Path(sys.argv[1]), Path(sys.argv[2]); t0 = time.time(); z = dict(np.load(G / "squads.npz")); at = {i: k for k, i in enumerate(z["id"].tolist())}; people = z["people"].tolist(); no = {p: k for k, p in enumerate(people)}
    sys.path[:0] = ["experiments/improvements", "experiments/improvements/ml"]
    import europe_odds as e
    e.RAW, e.COEF = root / "data/raw", root / "data/raw/uefa_coefficients.json"
    import europe_level as lv
    import europe_state as st
    ids, _ = lv.our_ids(st.load()[0]); pos = np.full((len(at), 2, 11), -1, np.int16); name = dict(json.loads((e.RAW / "europe_player_names.json").read_text(encoding="utf-8"))["names"])
    for p, v in json.loads((e.RAW / "europe_lineups.json").read_text(encoding="utf-8")).items():
        k = at.get(ids.get(p))
        if v and k is not None and z["squad"][k, 0, 0] >= 0:
            pos[k] = [[q[1] or -1 for q in s] for s in v[:2]]
    for f in ("lineups", "lineups_archive"):
        for i, v in json.loads(Path(f"data/{f}.json").read_text(encoding="utf-8"))["matches"].items():
            if i in at and z["squad"][at[i], 0, 0] >= 0:
                pos[at[i]] = [[q[2] or -1 for q in v[s]["starters"]] for s in ("home", "away")]
            for s in ("home", "away"):
                name.update({q[0]: q[1] for q in v[s]["starters"] + v[s]["subs"]})
    print(f"{time.time() - t0:.0f} s; positions in {(pos[:, 0, 0] >= 0).sum()} matches, rows {sorted(Counter((pos[pos > 0] // 10).tolist()).items())}")

    def rows(f):
        with gzip.open(data / f"{f}.csv.gz", "rt", encoding="utf-8", errors="replace") as h:
            yield from csv.DictReader(h)
    # their clubs to ours: matches of the day or the day after with the same score; then their men to ours by the matches both list them in
    a = np.load(H / "general/all2.npz"); o = np.lexsort((np.arange(len(a["id"])), a["day"])); hg, ag, euro = a["hg"][o], a["ag"][o], a["euro"][o]; same = defaultdict(list); UEFA = {"CL", "EL", "UCOL", "CLQ", "ELQ", "ECLQ"}
    for k in range(len(o)):
        for off in (0, 1):
            same[int(z["day"][k]) + off, int(hg[k]), int(ag[k]), bool(euro[k])].append(k)
    games, votes = {}, defaultdict(Counter)
    for g in rows("games"):
        if g["date"] >= "2021-01" and g["home_club_goals"] and g["away_club_goals"]:
            g["d"] = dt.date.fromisoformat(g["date"][:10]).toordinal() - DAY0; games[g["game_id"]] = g; found = same.get((g["d"], int(float(g["home_club_goals"])), int(float(g["away_club_goals"])), g["competition_id"] in UEFA), [])
            for k in found:
                votes[g["home_club_id"]][int(z["h"][k])] += 1 / len(found); votes[g["away_club_id"]][int(z["a"][k])] += 1 / len(found)
    club = {t: v.most_common(1)[0][0] for t, v in votes.items() if v.most_common(1)[0][1] >= 2.5 and (len(v) == 1 or v.most_common(1)[0][1] > 1.6 * v.most_common(2)[1][1])}; day = defaultdict(dict)
    for k in np.nonzero(z["squad"][:, 0, 0] >= 0)[0]:
        for off in (0, 1):
            day[int(z["day"][k]) + off][int(z["h"][k]), int(z["a"][k])] = k
    match = {i: day[g["d"]][club[g["home_club_id"]], club[g["away_club_id"]]] for i, g in games.items() if g["home_club_id"] in club and g["away_club_id"] in club and (club[g["home_club_id"]], club[g["away_club_id"]]) in day[g["d"]]}
    nation = {i for i, g in games.items() if g["competition_type"] == "national_team_competition"}; together, times, called = defaultdict(Counter), Counter(), []; theirs = defaultdict(lambda: ([], []))
    for r in rows("game_lineups"):
        i = r["game_id"]
        if i in match:
            theirs[i][0 if club[games[i]["home_club_id"]] == club.get(r["club_id"]) else 1].append(r["player_id"])
        elif i in nation:
            called.append((r["player_id"], games[i]["d"], r["type"].startswith("start")))
    for i, k in match.items():
        for s in (0, 1):
            for p in z["squad"][k, s]:
                if p >= 0:
                    times[int(p)] += 1; together[int(p)].update(theirs[i][s])
    men = {r["player_id"]: r for r in rows("players")}; pair = {}
    for p, c in together.items():
        top = c.most_common(2)
        if top and top[0][1] >= max(2, .8 * times[p]) and (len(top) == 1 or top[0][1] > top[1][1]):
            pair[p] = top[0][0]
    by = defaultdict(list)
    for i, r in men.items():
        by[fold(r["name"])].append(i)
    hit = [(p, by[fold(name[people[p]])]) for p in pair if people[p] in name and len(by[fold(name[people[p]])]) == 1]; print(f"{time.time() - t0:.0f} s; clubs {len(club)}, matches both have {len(match)}, men paired by matches {len(pair)}; a unique name says the same man for {np.mean([v[0] == pair[p] for p, v in hit]):.3f} of {len(hit)}")
    new = {}
    for q, k in no.items():
        if k not in pair and q in name and len(by[fold(name[q])]) == 1:
            r = men[by[fold(name[q])][0]]
            if int(r["last_season"] or 0) >= 2021:
                new[k] = r["player_id"]
    pair |= new; born, tall = np.full(len(people), np.nan), np.full(len(people), np.nan)
    for p, i in pair.items():
        r = men.get(i)
        if r and r["date_of_birth"]:
            born[p] = dt.date.fromisoformat(r["date_of_birth"][:10]).toordinal() - DAY0
        if r and r["height_in_cm"] and 155 <= float(r["height_in_cm"]) <= 210:
            tall[p] = float(r["height_in_cm"])
    squads = json.loads(Path("data/squads.json").read_text(encoding="utf-8"))["teams"]; known = {}; clash = []
    for t in squads.values():
        for q in t["players"]:
            known.setdefault(fold(q[0]), []).append((q[6], t["checked"][:10]))
    for q, k in no.items():                                                          # Norway's men of today who are not in the dataset: fotmob's age, to half a year
        v = known.get(fold(name.get(q, "?")), [])
        if len(v) == 1 and v[0][0]:
            d = dt.date.fromisoformat(v[0][1]).toordinal() - DAY0 - (v[0][0] + .5) * 365.25
            if born[k] == born[k]:
                clash.append(abs(born[k] - d) / 365.25)
            else:
                born[k] = d
    back = {i: p for p, i in pair.items()}; called = {(d, back[i], s) for i, d, s in called if i in back}
    for d, first, bench in json.loads(Path("data/raw/world_cup_squads.json").read_text(encoding="utf-8")).values():      # the dataset has no line-ups before 2024
        called |= {(dt.date.fromisoformat(d).toordinal() - DAY0, no[p], j < len(first)) for j, p in enumerate(first + bench) if p in no}
    called = np.array([(p, d, s) for d, p, s in sorted(called)], np.int32)                                    # by day: `seven.walk` reads them in order
    S = z["squad"][:, :, :11]; ok = S[:, 0, 0] >= 0; share = ~np.isnan(born)[np.maximum(S[ok], 0)]; norwegian = np.isin(z["id"][ok], np.array(list(json.loads(Path("data/lineups.json").read_text(encoding="utf-8"))["matches"]) + list(json.loads(Path("data/lineups_archive.json").read_text(encoding="utf-8"))["matches"])))
    print(f"{time.time() - t0:.0f} s; by name {len(new)}; ages from fotmob agree with the dataset's within a year for {np.mean(np.array(clash) < 1):.3f} of {len(clash)}; starters with a birth date: abroad {share[~norwegian].mean():.2f}, Eliteserien {share[norwegian].mean():.2f}; heights {np.mean(~np.isnan(tall)[np.maximum(S[ok], 0)]):.2f}; national-team line-ups {len(called)}")
    # every club's level: the gaps the unified rating told before each match, solved for clubs, each half-year from the 400 days before
    u = np.load(H / "europe/unified.npz"); gap = dict(zip(u["id"].tolist(), u["gap"].tolist())); g = np.array([gap[i] for i in z["id"].tolist()]); T = int(max(z["h"].max(), z["a"].max())) + 1; marks = np.arange(1400, int(z["day"].max()) + 30, 30); level = np.full((len(marks), T), np.nan)
    for j, m in enumerate(marks):
        k = np.nonzero((z["day"] < m) & (z["day"] >= m - 400) & ~np.isnan(g))[0]; w = .5 ** ((m - z["day"][k]) / 120); A = np.zeros((T + 1, T + 1)); b = np.zeros(T + 1); h, v = z["h"][k], z["a"][k]
        for i, x, s, y, r in ((h, h, 1, 1, 1), (v, v, 1, 1, -1), (h, v, -1, 1, 0), (v, h, -1, 1, 0)):
            np.add.at(A, (i, x), w * s)
            if r:
                np.add.at(b, i, w * g[k] * r)
        np.add.at(A, (h, np.full(len(k), T)), w); np.add.at(A, (v, np.full(len(k), T)), -w); np.add.at(A, (np.full(len(k), T), h), w); np.add.at(A, (np.full(len(k), T), v), -w); A[T, T] += w.sum(); b[T] += (w * g[k]).sum()
        x = np.linalg.solve(A + np.eye(T + 1) * .02, b); seen = np.unique(np.concatenate([h, v])); level[j, seen] = x[seen]
    np.savez_compressed(G / "seven_data.npz", pos=pos, born=born, tall=tall, called=called, marks=marks, level=level, name=np.array([name.get(p, "") for p in people])); print(f"{time.time() - t0:.0f} s; levels at {len(marks)} dates, spread {np.nanstd(level[-1]):.2f}")


if __name__ == "__main__":
    main()
