"""Which shape of the European odds holds beside Norsk Tipping's (research only): every joint setting of `europe_tuning.py joint` on the
matches Norsk Tipping priced, by period, and draws said and seen. Reads what `europe_market.py` reads.

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/europe_market_shape.py
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds2 as q  # noqa: E402
from europe_market import MAIN, losses, tstat  # noqa: E402


def main():
    held = np.load("data/raw/europe_tuning_joint.npz")
    names, ids = [str(n) for n in held["names"]], {str(i): k for k, i in enumerate(held["ids"])}
    odds = json.loads(Path("data/raw/odds_nt.json").read_text(encoding="utf-8"))["odds"]
    rows, *_ = q.build()
    rows = [r for r in rows if r["id"] in odds and r["id"] in ids and r["comp"] in MAIN and not np.isnan(held["p0"][ids[r["id"]]]).any()]
    at, y, day = [ids[r["id"]] for r in rows], np.array([r["y"] for r in rows]), np.array([r["utc"][:10] for r in rows])
    raw = np.array([[1 / v for v in odds[r["id"]]] for r in rows])
    book = raw / raw.sum(1, keepdims=True)
    periods = {"all": day > "", "2022/23-2023/24": day < "2024-08", "2024/25": (day >= "2024-08") & (day < "2025-08"),
               "2025/26": (day >= "2025-08") & (day < "2026-08"), "2026/27": day >= "2026-08"}
    print("competitions proper; log loss against the page's model (t), then draws said less seen, in points")
    print(" " * 44 + "  ".join(f"{p} (n {k.sum()})" for p, k in periods.items()))
    base = losses(held["p0"][at], y)[:, 0]
    for name, p in [("Norsk Tipping", book)] + [(n, held[f"p{i}"][at]) for i, n in enumerate(names)]:
        d = losses(p, y)[:, 0] - base
        print(f"{name:44s}" + "  ".join(f"{d[k].mean():+.4f} ({tstat(d[k]):+.1f}) {100 * (p[k, 1].mean() - (y[k] == 1).mean()):+.1f}" for k in periods.values()))


if __name__ == "__main__":
    main()
