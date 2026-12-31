"""The published arm of market_oos.md: each match since the first model commit (9 August 2026) priced by the code and data that
were on main at its kick-off, run as they were. No hindsight of any kind is possible: the files are older than the match.

    PYTHONPATH=src python experiments/improvements/market_oos_published.py FOLDER     # an empty folder for 69 small checkouts

A commit prices the match through its own `build_report`, the payload the site was built from. Where the live site logged its
odds before kick-off (`predict/locked_odds.json`, from 26 November) the two are compared and the logged ones are used.
"""
import bisect
import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

OUT = Path("experiments/improvements/out/market_oos/odds_free_published.pred")
CHILD = """
import inspect, json
from elitetracker import pipeline as P
from elitetracker.simulation.season import SimulationConfig
try:
    from elitetracker.simulation.history import HistoryConfig
except ImportError:
    HistoryConfig = None
out = {}
for slug in ("eliteserien", "obosligaen"):
    few = SimulationConfig(simulations=200)
    if "season" in inspect.signature(P.build_report).parameters:
        report = P.build_report(slug, 2026, simulation=few, history=HistoryConfig(simulations=50, max_snapshots=2))
    else:  # the first afternoon: 2026 only
        report = P.build_report(slug, simulation=few)
    for f in report["fixtures"]:
        out[f["match_id"]] = [f["home_win"], f["draw"], f["away_win"]]
print("ODDS" + json.dumps(out))
"""


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def price(commit: str, folder: Path) -> tuple[dict, str]:
    tree = folder / commit
    if not (tree / "src").exists():
        tree.mkdir(parents=True, exist_ok=True)
        names = git("ls-tree", "-r", "--name-only", commit, "data").decode().splitlines()
        # No odds, and nothing the reports do not read.
        data = [n for n in names if "odds" not in n and not n.startswith(("data/raw/", "data/europe/", "data/predict/"))]
        subprocess.run(["tar", "-x"], input=git("archive", commit, "src", *data), cwd=tree, check=True)
    run = subprocess.run([sys.executable, "-c", CHILD], cwd=tree, capture_output=True, text=True, encoding="utf-8", timeout=170,
                         env={**os.environ, "PYTHONPATH": str((tree / "src").resolve()), "PYTHONIOENCODING": "utf-8"})
    lines = [x for x in run.stdout.splitlines() if x.startswith("ODDS")]
    return (json.loads(lines[0][4:]) if lines else {}), run.stderr[-300:]


def main() -> None:
    from elitetracker.pipeline import load_slices
    folder = Path(sys.argv[1])
    log = [line.split() for line in git("log", "main", "--first-parent", "--reverse", "--format=%H %cI").decode().splitlines()]
    times = [datetime.fromisoformat(when) for _, when in log]
    todo = defaultdict(list)
    for s in load_slices():
        for m in s.matches:
            if s.season == 2026 and m.played and m.date >= "2026-08-09":
                at = bisect.bisect_left(times, datetime.fromisoformat(m.kickoff_utc.replace("Z", "+00:00")))
                if at:
                    todo[log[at - 1][0]].append(m.match_id)
    out, missing = {}, []
    with ThreadPoolExecutor(int(os.environ.get("WORKERS", 10))) as pool:
        for (commit, ids), (odds, error) in zip(todo.items(), pool.map(lambda c: price(c, folder), todo)):
            out |= {i: odds[i] for i in ids if i in odds}
            if any(i not in odds for i in ids):
                missing.append((commit[:8], [i for i in ids if i not in odds], error if not odds else "not among its fixtures"))
    logged = {i: [o["h"], o["d"], o["a"]] for i, o in json.loads(Path("data/predict/locked_odds.json").read_text()).items()}
    both = [i for i in logged if i in out]
    gaps = sorted(max(abs(a - b) for a, b in zip(logged[i], out[i])) for i in both)
    print(f"{len(out)} matches priced from {len(todo)} commits; {sum(len(m[1]) for m in missing)} missing: {missing}")
    if gaps:
        print(f"against the {len(both)} the live site logged: median gap {gaps[len(gaps) // 2]:.4f}, largest {gaps[-1]:.4f}")
    out |= {i: o for i, o in logged.items() if i in out or any(i in ids for ids in todo.values())}
    OUT.write_text(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
