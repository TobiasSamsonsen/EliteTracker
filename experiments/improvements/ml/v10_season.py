"""Do v10.0's three additions leave the season's chances as good, and is the strength shock still right? season_check.py's score on 2021-2026.

    PYTHONPATH=src python experiments/improvements/ml/v10_season.py      # about 3 minutes on 12 processes
"""
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ARMS = {"v10": {}, "none": {"off": True}, "cut": {"cut": 60}, "old": {"old": True}}
CUTS = ("pre", "q1", "q2", "q3")


def job(task):
    arm, season, slug = task
    import elitetracker.pipeline as pl
    from elitetracker.model import attack_defence, box_share
    from elitetracker.model.table import table_from_matches
    from elitetracker.simulation.history import HistoryConfig
    from elitetracker.simulation.season import SimulationConfig

    how = ARMS[arm]
    if how.get("off"):
        pl.europe_events = lambda *a, **k: []
        pl.fixture_box_gaps = lambda *a, **k: {}
        defaults = attack_defence.ADConfig.__init__.__defaults__
        names = [f.name for f in attack_defence.ADConfig.__dataclass_fields__.values()]
        attack_defence.ADConfig.__init__.__defaults__ = tuple(0.0 if n == "shots_weight" else d for n, d in zip(names[-len(defaults):], defaults))
        assert attack_defence.ADConfig().shots_weight == 0
    if how.get("old"):
        box_share.SIGNALS = {"eliteserien": box_share.Signal(2021, 8, .5 * 2.8578, -.0349, .1048), "obosligaen": box_share.Signal(9999, 8, 0, 0, 0)}
    if how.get("cut"):
        whole = pl.fixture_box_gaps

        def near(slug, season, matches, root=pl.NORMALIZED_DIR):
            day = max((m.date for m in matches if m.played), default=min(m.date for m in matches))
            last = str(date.fromisoformat(day) + timedelta(days=how["cut"]))
            coming = {m.match_id for m in matches if m.date <= last}
            return {i: g for i, g in whole(slug, season, matches, root).items() if i in coming}
        pl.fixture_box_gaps = near
    careers = pl.build_all_careers()
    matches = pl.load_matches(pl.NORMALIZED_DIR / f"{slug}_{season}_matches.json")
    final = {r.team_id: i for i, r in enumerate(table_from_matches(matches))}
    dates = sorted(m.date for m in matches if m.played)
    days = [str(date.fromisoformat(dates[0]) - timedelta(days=1)), *(dates[len(dates) * i // 4] for i in (1, 2, 3))]
    rows = []
    for cut, asof in zip(CUTS, days):
        report = pl.build_report(slug, season, careers=careers, asof=asof, simulation=SimulationConfig(simulations=10_000, strength_sd=how.get("sd", .20)),
                                 history=HistoryConfig(simulations=200, max_snapshots=2))
        for row in report["table"]:
            p, place = np.array(row["position_probabilities"]), final[row["team_id"]]
            cdf = np.cumsum(p)
            rows.append([arm, season, slug, cut, row["team_id"], float(((cdf - (np.arange(len(p)) >= place)) ** 2)[:-1].mean()), -math.log(max(p[place], 1e-6)),
                         float(cdf[place] - p[place] / 2)])
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    tasks = [(arm, season, slug) for arm in ARMS for season in range(2021, 2027) for slug in ("eliteserien", "obosligaen")]
    with ProcessPoolExecutor(12, max_tasks_per_child=1) as pool:
        rows = [row for part in pool.map(job, tasks) for row in part]
    Path("experiments/improvements/out/ml/v10_season.json").write_text(json.dumps(rows))
    held = {tuple(r[:5]): r[5:] for r in rows}
    keys = [k[1:] for k in held if k[0] == "v10"]
    print("spread of the final place in the forecast, 1/12 = 0.0833 when right (more: too sure):",
          {arm: round(float(np.mean([(held[(arm, *k)][2] - .5) ** 2 for k in keys])), 4) for arm in ARMS})
    for a, b in (("v10", "none"), ("cut", "v10"), ("v10", "old")):
        for name, of in (("all", lambda k: True), *((s, lambda k, s=s: s in k[1:3]) for s in ("eliteserien", "obosligaen", *CUTS))):
            out = []
            for i in (0, 1):
                groups = {}
                for k in filter(of, keys):
                    groups.setdefault(k[:2], []).append(held[(a, *k)][i] - held[(b, *k)][i])
                m = np.array([np.mean(v) for v in groups.values()])
                out.append(f"{m.mean():+.5f} (t {m.mean() / (m.std(ddof=1) / math.sqrt(len(m))):+.1f})")
            print(f"{a} against {b}, {name:<12} RPS {out[0]}  log loss {out[1]}")
