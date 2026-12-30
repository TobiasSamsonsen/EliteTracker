"""The European odds against Norsk Tipping's (research only). After `europe_tuning.py joint` and `fetch_nt_odds.py fetch`:

    PYTHONPATH=src PYTHONUTF8=1 .venv/Scripts/python experiments/improvements/europe_market.py

Walk-forward odds of the page's model and of the tuned one on every match Norsk Tipping's odds are held for (margin taken out in
proportion): log loss, Brier and RPS, how the two would be mixed, and where they differ.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds2 as q  # noqa: E402

MAIN = ("cl", "el", "ecl")
TUNED = "steeper, ku 0.15, rho 0.08"


def losses(p, y):
    hit = np.eye(3)[y]
    return np.stack([-np.log(np.clip(p[np.arange(len(y)), y], 1e-9, 1)), ((p - hit) ** 2).sum(1), ((np.cumsum(p, 1)[:, :2] - np.cumsum(hit, 1)[:, :2]) ** 2).sum(1) / 2], 1)


def tstat(d):
    return float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))) if len(d) > 2 and d.std() else 0.0


def main():
    held = np.load("data/raw/europe_tuning_joint.npz")
    names, ids = list(held["names"]), {str(i): k for k, i in enumerate(held["ids"])}
    models = {"page": held["p0"], "tuned": held[f"p{names.index(TUNED)}"]}
    odds = json.loads(Path("data/raw/odds_nt.json").read_text(encoding="utf-8"))["odds"]
    rows, *_ = q.build()
    rows = [r for r in rows if r["id"] in odds and r["id"] in ids and not np.isnan(models["page"][ids[r["id"]]]).any()]
    y = np.array([r["y"] for r in rows])
    raw = np.array([[1 / v for v in odds[r["id"]]] for r in rows])
    print(f"{len(rows)} matches {min(r['utc'] for r in rows)[:10]} to {max(r['utc'] for r in rows)[:10]}, margin {100 * (raw.sum(1).mean() - 1):.1f} %")
    p = {"Norsk Tipping": raw / raw.sum(1, keepdims=True), **{n: m[[ids[r["id"]] for r in rows]] for n, m in models.items()}}
    loss = {n: losses(v, y) for n, v in p.items()}
    nor = np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    proper = np.array([r["comp"] in MAIN for r in rows])
    for label, k in (("all", nor | True), ("competitions proper", proper), ("qualifying", ~proper), ("Norwegian clubs", nor), ("without Norwegian clubs", ~nor)):
        if k.sum() < 20:
            continue
        print(f"{label} (n {k.sum()}): " + "; ".join(f"{n} LL {v[k, 0].mean():.4f} Brier {v[k, 1].mean():.4f} RPS {v[k, 2].mean():.4f}" for n, v in loss.items()))
        for a, b in (("tuned", "page"), ("tuned", "Norsk Tipping"), ("page", "Norsk Tipping")):
            d = (loss[a] - loss[b])[k]
            print(f"   {a} less {b}: " + "  ".join(f"{m} {d[:, i].mean():+.4f} (t {tstat(d[:, i]):+.2f})" for i, m in enumerate(("LL", "Brier", "RPS"))))
    for n in ("page", "tuned"):
        gap = p[n] - p["Norsk Tipping"]
        print(f"{n}: distance to Norsk Tipping's chances {100 * np.abs(gap).mean():.1f} points; home {100 * gap[:, 0].mean():+.1f}, draw {100 * gap[:, 1].mean():+.1f}, away {100 * gap[:, 2].mean():+.1f}")
        best = min(np.arange(0, 1.01, 0.05), key=lambda w: losses(norm(p["Norsk Tipping"] ** (1 - w) * p[n] ** w), y)[:, 0].mean())
        print(f"   the mix with the lowest log loss, on these matches: {best:.2f} of the model")
        said = np.where([r["ph"]["nat"] == "NOR" for r in rows], p[n][:, 0], p[n][:, 2]) + p[n][:, 1] / 2
        book = np.where([r["ph"]["nat"] == "NOR" for r in rows], p["Norsk Tipping"][:, 0], p["Norsk Tipping"][:, 2]) + p["Norsk Tipping"][:, 1] / 2
        was = np.where([r["ph"]["nat"] == "NOR" for r in rows], np.array((1, .5, 0))[y], np.array((0, .5, 1))[y])
        print(f"   Norwegian clubs' points: said {said[nor].mean():.3f}, Norsk Tipping {book[nor].mean():.3f}, were {was[nor].mean():.3f}")


def norm(p):
    return p / p.sum(1, keepdims=True)


if __name__ == "__main__":
    main()
