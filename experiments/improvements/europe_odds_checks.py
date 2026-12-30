"""Follow-ups to `europe_odds.py`: Norway's clubs, extra time, the smallest countries, home-Elo speed, and this winter's odds."""
import collections
import datetime as dt
import json
import sys

import numpy as np

sys.path.insert(0, "experiments/improvements")
import europe_odds as e  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
PARTS = ["coef", "dom"]
SAME = {"KVX": "KOS"}


def run(rows, label, parts=PARTS, use_xg=0.5, first=2023):
    e.FIRST_TEST = first
    p, picks, w = e.walk(rows, parts, True, use_xg)
    y = np.array([r["y"] for r in rows])
    t = np.array([r["season"] >= first for r in rows])
    nor = t & np.array([(r["ph"]["nat"] == "NOR") != (r["pa"]["nat"] == "NOR") for r in rows])
    freq = np.array([np.mean(y[~t] == k) for k in range(3)])
    base = -np.log(freq[y])
    ll = e.score(p, y)
    print(f"{label:46s} all {ll[t].mean():.4f} (n {t.sum()})   Norway {ll[nor].mean():.4f}, less base {(ll - base)[nor].mean():+.4f} (t {e.tstat((ll - base)[nor]):+.2f}, n {nor.sum()})")
    return p, nor, y, t, ll, picks, w


def nations(rows):
    clubs = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))["clubs"]
    coef = json.loads(e.COEF.read_text(encoding="utf-8"))
    for r in rows:
        for s, c in (("ph", "h"), ("pa", "a")):
            info = clubs.get(r[c])
            if r[s]["nat"] is None and info and info[1]:
                r[s]["nat"] = SAME.get(info[1], info[1])
                r[s]["coef"] = next((float(np.log(v[3])) for v in coef[str(r["season"])] if v[0] == r[s]["nat"]), None)
    return [r for r in rows if r["ph"]["coef"] is not None and r["pa"]["coef"] is not None]


matches, coef, _ = e.load()
keep = [r for r in e.features(matches, coef) if r["ph"]["coef"] is not None and r["pa"]["coef"] is not None]
run(keep, "as tested (50 % xG)")
rows = nations(e.features(matches, coef))
p, nor, y, t, ll, picks, w = run(rows, "+ the smallest countries, coefficient alone")
run(rows, "  the same, seasons from 2022", first=2022)
for k in (10.0, 30.0, 40.0):
    e.K_DOM = k
    run(nations(e.features(matches, coef)), f"  home Elo K {k:.0f}")
e.K_DOM = 20.0
e.FIRST_TEST = 2023

side = np.array([1 if r["ph"]["nat"] == "NOR" else -1 for r in rows])
got = np.where(y == 1, 0.5, np.where((y == 0) == (side == 1), 1.0, 0.0))
said = np.where(side == 1, p[:, 0], p[:, 2]) + p[:, 1] / 2
d = (got - said)[nor]
print(f"\nNorway's clubs, share of the points (win 1, draw 0.5): said {said[nor].mean():.3f}, was {got[nor].mean():.3f}, diff {d.mean():+.3f} (t {e.tstat(d):+.2f})")
by = collections.defaultdict(list)
for i in np.where(nor)[0]:
    r = rows[i]
    by[r["hn"] if side[i] == 1 else r["an"]].append((said[i], got[i]))
    by[r["season"]].append((said[i], got[i]))
for k, v in sorted(by.items(), key=lambda q: str(q[0])):
    print(f"  {k}: n {len(v)}, said {np.mean([a for a, _ in v]):.2f}, was {np.mean([b for _, b in v]):.2f}")

rng = np.random.default_rng(1)
nat = np.array([[r["ph"]["nat"], r["pa"]["nat"]] for r in rows])
print("\nother countries, log loss less base (n >= 120):")
freq = np.array([np.mean(y[~t] == k) for k in range(3)])
gain = ll + np.log(freq[y])
print("  " + ", ".join(f"{c} {gain[m].mean():+.3f} (n {m.sum()})" for c in sorted(set(nat.ravel())) for m in [t & (nat == c).any(1)] if m.sum() >= 120))

seen, few = collections.Counter(), []
for r in rows:
    few.append(min(seen[r["h"]], seen[r["a"]]))
    seen[r["h"]] += 1
    seen[r["a"]] += 1
few = np.array(few)
print("\nby the less seen club's earlier European matches: log loss, less base")
for lo, hi in ((0, 1), (1, 3), (3, 6), (6, 10), (10, 20), (20, 99)):
    m = t & (few >= lo) & (few < hi)
    print(f"  {lo}-{hi - 1}: {ll[m].mean():.4f}, {gain[m].mean():+.4f} (t {e.tstat(gain[m]):+.2f}, n {m.sum()})")
m = t & (np.array([min(r['ph']['n'], r['pa']['n']) for r in rows]) == 0)
print(f"  no league matches for a club: {ll[m].mean():.4f}, {gain[m].mean():+.4f} (n {m.sum()})")

# Extra time: at worst every one of those matches was a draw after 90 minutes.
raw = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))["pages"]
extra = {str(r[0]) for k, v in raw.items() if k.split(":")[0] in e.UEFA for r in v if r[7] in ("AET", "Pen")}
old = e.load.__globals__["json"].loads
def loads(text):
    data = old(text)
    if isinstance(data, dict) and "pages" in data and "clubs" in data:
        for rows_ in data["pages"].values():
            for r in rows_:
                if str(r[0]) in extra and r[6]:
                    r[6], r[7] = "0 - 0", "FT"
    return data
e.json.loads = loads
matches2, _, _ = e.load()
e.json.loads = old
rows2 = nations(e.features(matches2, coef))
p2, *_ = run(rows2, "\nextra-time matches in, all as draws")
y2 = np.array([r["y"] for r in rows2])
t2 = np.array([r["season"] >= 2023 for r in rows2])
print(f"  draws said {p2[t2, 1].mean():.3f}, were {np.mean(y2[t2] == 1):.3f}; without them said {p[t, 1].mean():.3f}, were {np.mean(y[t] == 1):.3f}")

# The coming matches of the Norwegian clubs.
nxt = {}
pages = json.loads((e.RAW / "europe_matches.json").read_text(encoding="utf-8"))["pages"]
ours = {r["h"] for r in rows if r["ph"]["nat"] == "NOR"} | {r["a"] for r in rows if r["pa"]["nat"] == "NOR"}
todo = [r for k, v in pages.items() if k.split(":")[0] in ("42", "73", "10216") and k.endswith("2026/2027") for r in v
        if not r[6] and (str(r[2]) in ours or str(r[3]) in ours)]
fake = [dict(id=str(r[0]), utc=r[1], h=str(r[2]), a=str(r[3]), hn=r[4], an=r[5], hg=0, ag=0, comp="cl", season=2026, country=None, neutral=False, xg=None) for r in todo]
full = nations(e.features(sorted(matches + fake, key=lambda m: m["utc"]), coef))
known = [r for r in full if r["id"] not in {f["id"] for f in fake}]
x, yy = e.design(known, PARTS), np.array([r["y"] for r in known])
w = e.fit(x, yy)
xf = e.design(full, PARTS) @ w[1:]
q = e.probs(np.array([w[0], 1.0]), (xf + e.with_euro(full, xf, w[0], 0.2, 0.05, 0.5))[:, None])
print("\nnext matches (illustration):")
for i, r in enumerate(full):
    if r["id"] in {f["id"] for f in fake}:
        print(f"  {r['utc'][:10]} {r['hn']} - {r['an']}: {q[i][0]:.0%} / {q[i][1]:.0%} / {q[i][2]:.0%}")

print("\nNorway's clubs by ground:")
for name, m in (("home", nor & (side == 1)), ("away", nor & (side == -1))):
    d = (got - said)[m]
    print(f"  {name}: n {m.sum()}, said {said[m].mean():.3f}, was {got[m].mean():.3f}, diff {d.mean():+.3f} (t {e.tstat(d):+.2f}), log loss less base {gain[m].mean():+.3f}")
res = np.where(y == 1, 0.5, np.where(y == 0, 1.0, 0.0)) - (p[:, 0] + p[:, 1] / 2)
print("  home side's extra by country (n >= 60):", ", ".join(f"{c} {res[m].mean():+.3f} (t {e.tstat(res[m]):+.1f})" for c in sorted(set(nat[:, 0])) for m in [t & (nat[:, 0] == c)] if m.sum() >= 60))
