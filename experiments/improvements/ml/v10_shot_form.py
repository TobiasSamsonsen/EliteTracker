"""Recent shot form as one plain term on OBOS-ligaen's odds, on top of v10.0. Protocol: v10.md, "Shot form". After v10_on_top.py base. No odds of a bookmaker.

    PYTHONPATH=src python experiments/improvements/ml/v10_shot_form.py [check | eliteserien | release]
"""
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import europe_signals as S  # noqa: E402
import learn as L  # noqa: E402
import plain_box  # noqa: E402
import plain_terms as pt  # noqa: E402
import recheck as R  # noqa: E402
import tuned as t  # noqa: E402

H = Path("experiments/improvements/out/ml")
HALF, YEARS = (2, 3, 5, 8), range(2023, 2027)


def share(rows, counts, half):
    """`plain_box.forms`, box share's own formula, on shots and with another memory."""
    plain_box.SHORT = .5 ** (1 / half)
    return plain_box.forms(rows, counts)


def load(what="shots", league="obosligaen", base="v10_base"):
    import json
    from elitetracker.pipeline import load_slices, touches_table
    N, z = t.norway(), np.load(H / f"{base}.npz")
    N |= {k: z[k] for k in z.files}
    D = R.newbase(t.E.baseline())
    a, s = dict(np.load(H / "general/all2.npz")), np.load(H / "europe/stats.npz")["S"][:, S.AT[what]]
    at = {k: i for i, k in enumerate(a["id"].tolist())}
    row = np.array([at[i] for i in D["id"].tolist()])
    abroad = {}
    for g in np.unique(D["group"]):
        k = np.nonzero((D["group"] == g) & (D["season"] >= 2021))[0]
        k = k[np.argsort(D["day"][k], kind="stable")]
        abroad[g] = ([(int(D["day"][i]), int(D["season"][i]), D["id"][i], int(a["h"][row[i]]), int(a["a"][row[i]])) for i in k],
                     {D["id"][i]: s[row[i]] for i in k if np.isfinite(s[row[i]]).all() and s[row[i]].sum() > 0})
    home = sorted((m.date, x.season, m.match_id, m.home_id, m.away_id) for x in load_slices() if x.league == league and x.season >= 2021 for m in x.matches if m.played)
    shots = json.loads(Path("data/raw/nifs_shots.json").read_text(encoding="utf-8"))
    counts = {i: (v[0][0], v[1][0]) for i, v in shots["matches"].items() if i not in set(shots["suspect"]) and v[0][0] + v[1][0] > 0} if what == "shots" else touches_table()
    return N, D, abroad, (home, counts)


def term(N, D, abroad, home, half):
    """-> what to add to each Norwegian match's goal difference at the whole coefficient, and the coefficients."""
    there = {}
    for rows, counts in abroad.values():
        there |= share(rows, counts, half)
    x, here = np.array([there.get(i, np.nan) for i in D["id"].tolist()]), share(*home, half)
    y = np.array([here.get(i, np.nan) for i in N["id"].tolist()])
    add, got = np.zeros(len(y)), {}
    for T in YEARS:
        k = N["season"] == T
        got[T] = c, a, b, tv, n = pt.coefficient(D, x, N["day"][k].min(), (D["season"] >= 2021) & D["has"].astype(bool))
        add[k] = np.nan_to_num(c * (y[k] - a - b * N["shipped_diff"][k]))
    return add, got


def main():
    N, D, abroad, home = load()
    o, s = N["obos"] & ~np.isnan(N["shipped_diff"]), N["season"]
    rows, fin = np.nonzero(o & (s >= 2024))[0], np.nonzero(o & (s >= 2025))[0]
    for half in HALF:
        add, got = term(N, D, abroad, home, half)
        for m in (.5, 1, 1.5):
            v = t.won(N, "shipped", m * add, rows)
            print(f"half-life {half}, {m} of it{'*' if (half, m) == (3, 1) else ' '} n {len(rows)} {R.line(v, N['day'][rows])} | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in (2024, 2025, 2026)) + f" | 2025-2026 {R.line(t.won(N, 'shipped', m * add, fin), N['day'][fin])}")
        print("   taught abroad, each winter: " + ", ".join(f"{T}: {g[0]:+.3f} (t {g[3]:+.1f}, n {g[4]})" for T, g in got.items()) + f"; a {got[2026][1]:+.4f} b {got[2026][2]:+.4f}; one sd of it {np.std(add[rows]):.3f} goals", flush=True)


def eliteserien():
    for lab, what, base, halves in (("shot form on v10.0", "shots", "v10_base", (3,)), ("box share on v10.0 without it", "box_touches", "v10_nobox", (3, 8))):
        N, D, abroad, home = load(what, "eliteserien", base)
        s = N["season"]
        o = ~N["obos"] & ~np.isnan(N["shipped_diff"])
        rows, fin = np.nonzero(o & (s >= 2023))[0], np.nonzero(o & (s >= 2025))[0]
        for half in halves:
            add, got = term(N, D, abroad, home, half)
            for m in (.5, 1):
                v = t.won(N, "shipped", m * add, rows)
                print(f"{lab}, half-life {half}, {m} of it n {len(rows)} {R.line(v, N['day'][rows])} | " + " ".join(f"{v[s[rows] == T].mean():+.4f}" for T in YEARS) + f" | 2025-2026 {R.line(t.won(N, 'shipped', m * add, fin), N['day'][fin])} | coefficient {got[2026][0]:+.3f} (t {got[2026][3]:+.1f})", flush=True)


def release():
    """The numbers of the live code (`model/box_share.py`): taught by everything abroad to the end of 2026."""
    for what, league in (("shots", "obosligaen"), ("box_touches", "eliteserien")):
        _, D, abroad, _ = load(what, league)
        there = {}
        for rows, counts in abroad.values():
            there |= share(rows, counts, 3)
        c, a, b, tv, n = pt.coefficient(D, np.array([there.get(i, np.nan) for i in D["id"].tolist()]), 10 ** 9, (D["season"] >= 2021) & D["has"].astype(bool))
        print(f"{league}: {what}, half-life 3: coefficient {c:.4f} (t {tv:+.1f}, n {n}, {len(abroad)} leagues), a {a:.4f}, b {b:.4f}")


def check():
    """Noise in every result and count from 2025's first day on must change nothing predicted for that day; a count of the match itself put in must."""
    N, D, abroad, home = load()
    rng, first = np.random.default_rng(3), N["day"][N["season"] == 2025].min()
    day = str(min(d for d, T, *_ in home[0] if T == 2025))
    late = D["day"] >= first
    goals = np.where(late[:, None], rng.integers(0, 9, D["goals"].shape), D["goals"]).astype(float)
    Q = D | {"goals": goals, "y": t.E.outcome(goals), "xg": np.where(late[:, None], rng.random(D["xg"].shape) * 5, D["xg"])}
    when = {i: d for rows, _ in abroad.values() for d, _, i, *_ in rows}
    there = {g: (rows, {i: (rng.integers(1, 30, 2) if when[i] >= first else v) for i, v in counts.items()}) for g, (rows, counts) in abroad.items()}
    at = {i: d for d, _, i, *_ in home[0]}
    here = (home[0], {i: (tuple(rng.integers(1, 30, 2)) if at.get(i, "") >= day else v) for i, v in home[1].items()})
    (a, _), (b, _) = term(N, D, abroad, home, 3), term(N, Q, there, here, 3)
    k = N["obos"] & (N["day"] <= first)
    print("changed to 2025's first day:", int((a[k] != b[k]).sum()), "of", int(k.sum()), "; after it:", int((a[~k & N["obos"]] != b[~k & N["obos"]]).sum()))


if __name__ == "__main__":
    {"check": check, "eliteserien": eliteserien, "release": release}.get("".join(sys.argv[1:]), main)()
