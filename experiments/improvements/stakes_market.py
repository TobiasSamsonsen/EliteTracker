"""What the closing line prices in the run-in that the model does not
(December 2026, after v8.1's mixed value-bet result; the advisor's plan).

Results are too noisy to tell term shapes apart (about 1,000 run-in matches,
every t 1.1-1.6), so the target here is the market: for each run-in match
with closing odds (Eliteserien 2016+), the de-vigged close's P(home) -
P(away) minus the model's with the table-stakes term off, put in Elo points
by the slope at an even match. Regressed on per-side features from the table
before the match's date:

    P_v80   pressure, v8.0's curve (tau 0.8, matches left ^ 1)
    P_v81   pressure, v8.1's curve (tau 0.2, ^ 0.25)
    dead    can no longer cross any line either way (points only, every club
            ahead or behind counted, max 3 a match)
    spoil   rivalry(side, opponent) x the opponent's pressure: denying a
            rival who needs the result (owner's idea, the "other way")
    soft    max rivalry(side, R) x the opponent's pressure, R the club the
            opponent is racing (first across its nearest line): going easy
            so the rival loses the race (owner's idea)

Also: `--diagnose` splits v8.1's last-two-round value bets by the bet side's
distance to its line and the other side's state; `--draw` the draw: market
minus model P(draw) on "a draw is enough for both" and both under pressure.

    PYTHONPATH="src;experiments/improvements" python experiments/improvements/stakes_market.py [--diagnose|--draw]
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict

import numpy as np

from elitetracker.model import benchmark
from elitetracker.model import stakes as S
from elitetracker.model.backtest import shipped_cards
from elitetracker.model.career import team_ids
from elitetracker.model.elo import EloConfig
from elitetracker.model.excitement import rivalry
from elitetracker.model.probabilities import AWAY_WIN, DRAW, HOME_WIN, match_probabilities
from elitetracker.model.table import table_from_matches
from elitetracker.normalize.matches import Match
from elitetracker.pipeline import (load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table,
                                   stakes_lines, stakes_table, threat_table)


def pressure(d: int, left: int, tau: float, a: float) -> float:
    return math.exp(-max(0, d - 1) / (tau * max(left, 1) ** a))


def side_state(table, cuts, rounds) -> dict[str, dict]:
    """Per club: distance to the nearest line, the club across it, matches
    left, and whether any line can still be crossed (points only)."""
    rows = list(table)
    pts = [r.points for r in rows]
    left = [rounds - r.played for r in rows]
    best = [p + 3 * l for p, l in zip(pts, left)]
    out = {}
    for k, row in enumerate(rows):  # position k + 1
        d_best, across = None, None
        movable = False
        for b in cuts:
            if b >= len(rows):
                continue
            d = S.distance(pts[k], pts[b - 1], pts[b])
            if d_best is None or d < d_best:
                d_best, across = d, rows[b].team_id if k < b else rows[b - 1].team_id
            if k < b:   # above the line: can enough clubs below catch it?
                need = b - k
                catch = sum(1 for j in range(b, len(rows)) if best[j] >= pts[k])
                movable |= catch >= need
            else:       # below: can it pass enough clubs above?
                need = k - b + 1
                passable = sum(1 for j in range(0, k) if best[k] >= pts[j])
                movable |= passable >= need
        out[row.team_id] = {"d": d_best, "across": across, "left": left[k], "dead": not movable}
    return out


def run_in_features(slices) -> dict[str, dict]:
    """match_id -> features of both sides, for every run-in match (both sides
    STAKES_FROM played), from the table before its date."""
    feats = {}
    for s in slices:
        cuts = stakes_lines(s.league, s.season, s.matches)
        if not cuts:
            continue
        rounds = 2 * (len({t for m in s.matches for t in team_ids(m)}) - 1)
        played = sorted((m for m in s.matches if m.played), key=Match.sort_key)
        for day in sorted({m.date for m in played}):
            today = [m for m in played if m.date == day]
            table = table_from_matches([m for m in played if m.date < day])
            if len(table) <= max(cuts):
                continue
            done = {r.team_id: r.played for r in table}
            today = [m for m in today if all(t in done for t in team_ids(m))
                     and min(done[t] for t in team_ids(m)) >= S.STAKES_FROM]
            if not today:
                continue
            st = side_state(table, cuts, rounds)
            for m in today:
                h, a = team_ids(m)
                f = {"league": s.league, "season": s.season, "left": min(st[h]["left"], st[a]["left"])}
                for tag, me, opp in (("h", h, a), ("a", a, h)):
                    p80 = pressure(st[me]["d"], st[me]["left"], 0.8, 1.0)
                    p81 = pressure(st[me]["d"], st[me]["left"], 0.2, 0.25)
                    o80 = pressure(st[opp]["d"], st[opp]["left"], 0.8, 1.0)
                    racing = st[opp]["across"]
                    f[f"P80_{tag}"] = p80
                    f[f"P81_{tag}"] = p81
                    f[f"dead_{tag}"] = float(st[me]["dead"])
                    f[f"d_{tag}"] = st[me]["d"]
                    f[f"spoil_{tag}"] = rivalry(me, opp) * o80
                    f[f"soft_{tag}"] = (rivalry(me, racing) if racing and racing != me else 0.0) * o80
                feats[m.match_id] = f
    return feats


def elo_slope() -> float:
    """d(P(home) - P(away)) / d(Elo points) at an even match with home advantage."""
    c = EloConfig()
    lo, hi = match_probabilities(1495.0, 1500.0, c), match_probabilities(1505.0, 1500.0, c)
    return ((hi.home_win - hi.away_win) - (lo.home_win - lo.away_win)) / 10.0


def ols(X: np.ndarray, y: np.ndarray, names: list[str]) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    # Heteroskedasticity-robust (HC1) errors.
    n, k = X.shape
    xtx = np.linalg.inv(X.T @ X)
    cov = xtx @ (X.T * res ** 2) @ X @ xtx * n / (n - k)
    se = np.sqrt(np.diag(cov))
    for nm, b, e in zip(names, beta, se):
        print(f"    {nm:12} {b:+8.2f}  (se {e:5.2f}, t {b / e:+.2f})")
    print(f"    residual sd {res.std():.2f}, R2 {1 - res.var() / y.var():.3f}, n {n}")
    return beta


def cards(slices):
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    _, off = shipped_cards(slices, seeds, stakes={}, **kw)
    return off, seeds, kw


def market_fit() -> None:
    slices = load_slices()
    feats = run_in_features(slices)
    off, *_ = cards(slices)
    prices = benchmark.load_prices()
    slope = elo_slope()
    ids = [m for m in feats if m in prices and m in off.predictions]
    y = []
    for m in ids:
        mk = benchmark.devig(prices[m], "power")
        p = off.predictions[m][0]
        y.append(((mk[0] - mk[2]) - (p.home_win - p.away_win)) / slope)
    y = np.array(y)
    # The same gap outside the run-in, for the market's general lean against the model.
    print(f"Elo slope at an even match: {slope:.5f} per point; {len(ids)} run-in matches with closing odds")
    F = {k: np.array([feats[m][k] for m in ids]) for k in feats[ids[0]] if k not in ("league", "season", "left")}
    last2 = np.array([feats[m]["left"] <= 2 for m in ids], dtype=float)
    one = np.ones(len(ids))

    def run(label, cols):
        print(f"\n  {label}: market minus model (term off), Elo points for the home side")
        ols(np.column_stack([one] + [c for _, c in cols]), y, ["intercept"] + [n for n, _ in cols])

    run("v8.0's gap, one coefficient", [("P80_h-P80_a", F["P80_h"] - F["P80_a"])])
    run("v8.1's gap, one coefficient", [("P81_h-P81_a", F["P81_h"] - F["P81_a"])])
    run("home and away apart (v8.0 curve)", [("P80_h", F["P80_h"]), ("P80_a", F["P80_a"])])
    run("both curves, home and away apart",
        [("P80_h", F["P80_h"]), ("P80_a", F["P80_a"]), ("P81_h", F["P81_h"]), ("P81_a", F["P81_a"])])
    run("pressure x last two rounds", [("P80_h-a", F["P80_h"] - F["P80_a"]),
                                       ("x last2", (F["P80_h"] - F["P80_a"]) * last2)])
    run("dead sides", [("P80_h", F["P80_h"]), ("P80_a", F["P80_a"]), ("dead_h", F["dead_h"]), ("dead_a", F["dead_a"])])
    run("rivals: spoil and soft", [("P80_h", F["P80_h"]), ("P80_a", F["P80_a"]),
                                   ("spoil_h", F["spoil_h"]), ("spoil_a", F["spoil_a"]),
                                   ("soft_h", F["soft_h"]), ("soft_a", F["soft_a"])])
    run("rivals, side with nothing to play for (x (1 - own P))",
        [("P80_h", F["P80_h"]), ("P80_a", F["P80_a"]),
         ("spoil_h", F["spoil_h"] * (1 - F["P80_h"])), ("spoil_a", F["spoil_a"] * (1 - F["P80_a"])),
         ("soft_h", F["soft_h"] * (1 - F["P80_h"])), ("soft_a", F["soft_a"] * (1 - F["P80_a"]))])
    print("\n  how many matches carry each feature (> 0):",
          {k: int((F[k] > 0.05).sum()) for k in ("spoil_h", "spoil_a", "soft_h", "soft_a", "dead_h", "dead_a")})
    # Residual check, by distance, after v8.0's term: where does the market price motivation the term does not?
    print("\n  market minus model (term off) by the home side's and away side's distance to a line, last two rounds:")
    table = defaultdict(list)
    for i, m in enumerate(ids):
        f = feats[m]
        if f["left"] <= 2:
            bucket = lambda d: "0-1" if d <= 1 else "2-3" if d <= 3 else "4+"
            table[bucket(f["d_h"]), bucket(f["d_a"])].append(y[i])
    for key in sorted(table):
        v = np.array(table[key])
        print(f"    home {key[0]:3} away {key[1]:3}: n {len(v):3}  mean {v.mean():+6.1f} Elo  (se {v.std(ddof=1) / math.sqrt(len(v)) if len(v) > 1 else 0:4.1f})")


def diagnose() -> None:
    """v8.1's last-two-round value bets (edge >= 6 % at NT-shaped prices), by
    the bet side's distance to its line and whether the other side is dead."""
    slices = load_slices()
    feats = run_in_features(slices)
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    _, new = shipped_cards(slices, seeds, stakes=stakes_table(), **kw)
    prices = benchmark.load_prices()
    shape = benchmark.norsk_tipping_shape(benchmark.load_norsk_tipping(), prices, benchmark.load_books())
    nt = benchmark.reprice(prices, shape["fit"])
    groups = defaultdict(list)
    for m, f in feats.items():
        if f["left"] > 2 or m not in nt or m not in new.predictions:
            continue
        p, out = new.predictions[m]
        for i, k in enumerate((HOME_WIN, DRAW, AWAY_WIN)):
            if p.of(k) * nt[m][i] - 1 < 0.06:
                continue
            ret = nt[m][i] - 1 if out == k else -1.0
            if k == DRAW:
                groups["draw"].append(ret)
                continue
            me, other = ("h", "a") if k == HOME_WIN else ("a", "h")
            b = lambda d: "d 0-1" if d <= 1 else "d 2-3" if d <= 3 else "d 4+"
            groups[f"backed {b(f['d_' + me])}, other {b(f['d_' + other])}"].append(ret)
            groups[f"backed side {'dead' if f['dead_' + me] else 'alive'}, other {'dead' if f['dead_' + other] else 'alive'}"].append(ret)
    for key in sorted(groups):
        v = np.array(groups[key])
        print(f"  {key:40} {len(v):3} bets  {100 * v.mean():+6.1f} %  ({v.sum():+6.1f} u)")


def draw_check() -> None:
    """Market minus model P(draw) in the last round: a draw enough for both
    (each side, given a draw and the worst of every other result, ends on the
    side of its lines it stands on now), both under pressure, both dead."""
    slices = load_slices()
    feats = run_in_features(slices)
    off, *_ = cards(slices)
    prices = benchmark.load_prices()
    ids = [m for m, f in feats.items() if m in prices and m in off.predictions]
    meta = {m.match_id: (s, m) for s in slices for m in s.matches if m.played}
    y, enough, both = [], [], []
    for m in ids:
        mk = benchmark.devig(prices[m], "power")
        y.append(mk[1] - off.predictions[m][0].draw)
        f = feats[m]
        both.append(min(f["P80_h"], f["P80_a"]))
        enough.append(float(f["left"] == 1 and draw_secures(meta[m][0], meta[m][1], "h")
                            and draw_secures(meta[m][0], meta[m][1], "a")
                            and min(f["d_h"], f["d_a"]) <= 3))
    y, enough, both = map(np.array, (y, enough, both))
    print(f"{len(ids)} run-in matches with closing odds; market minus model P(draw), mean {y.mean():+.4f}")
    for label, mask in (("a draw is enough for both (last round)", enough > 0),
                        ("both under pressure >= 0.5", both >= 0.5), ("the rest", (enough == 0) & (both < 0.5))):
        v = y[mask]
        if len(v) > 1:
            print(f"  {label:42} n {len(v):3}  {v.mean():+.4f} (se {v.std(ddof=1) / math.sqrt(len(v)):.4f})")


def draw_secures(slice_, match, tag) -> bool:
    """With a draw for this match's sides and every other club winning its
    last match, is this side still on the side of every line it stands on now?"""
    cuts = stakes_lines(slice_.league, slice_.season, slice_.matches)
    before = [m for m in slice_.matches if m.played and m.date < match.date]
    table = table_from_matches(before)
    pts = {r.team_id: r.points for r in table}
    order = [r.team_id for r in table]
    h, a = team_ids(match)
    me = h if tag == "h" else a
    other = a if tag == "h" else h
    now = order.index(me)
    ranked = [pts[t] for t in order]
    cuts = [b for b in cuts if b < len(order)]
    if not cuts:
        return False
    # Only the side's nearest line: it must stay above it, or a draw must lift it over.
    cuts = [min(cuts, key=lambda b: S.distance(pts[me], ranked[b - 1], ranked[b]))]
    for b in cuts:
        if now < b:   # above: clubs below the line win, me +1
            mine = pts[me] + 1
            threats = sum(1 for t in order[b:] if t not in (me, other) and pts[t] + 3 >= mine)
            threats += (1 if other in order[b:] and pts[other] + 1 >= mine else 0)
            if threats >= b - now:
                return False
        else:         # below: a draw must lift me over the line even if the clubs above win
            mine = pts[me] + 1
            passed = sum(1 for t in order[:now] if t not in (me, other) and mine > pts[t] + 3)
            passed += (1 if other in order[:now] and mine > pts[other] + 1 else 0)
            if passed < now - b + 1:
                return False
    return True



def candidates() -> None:
    """Terms fitted to the close (Elo points for the home side), tested on
    results (log loss against v8.0's and v8.1's terms) and on the value bets."""
    import stakes_value_bets as vb  # noqa: F401  (same bet rule below)
    from elitetracker.model.backtest import paired
    slices = load_slices()
    feats = run_in_features(slices)
    off, seeds, kw = cards(slices)
    prices = benchmark.load_prices()
    slope = elo_slope()
    ids = [m for m in feats if m in prices and m in off.predictions]
    y = np.array([((benchmark.devig(prices[m], "power")[0] - benchmark.devig(prices[m], "power")[2])
                   - (off.predictions[m][0].home_win - off.predictions[m][0].away_win)) / slope for m in ids])
    one = np.ones(len(ids))

    def col(name, mids):
        f = [feats[m] for m in mids]
        last2 = np.array([x["left"] <= 2 for x in f], dtype=float)
        p = np.array([x["P80_h"] - x["P80_a"] for x in f])
        return {"P": p, "P x last2": p * last2,
                "dead": np.array([x["dead_h"] - x["dead_a"] for x in f]),
                "spoil": np.array([x["spoil_h"] - x["spoil_a"] for x in f])}[name]

    forms = {"A  pressure": ["P"], "B  + last two": ["P", "P x last2"], "C  + dead": ["P", "dead"],
             "D  + last two + dead": ["P", "P x last2", "dead"],
             "E  + last two + dead + spoil": ["P", "P x last2", "dead", "spoil"]}
    fitted = {}
    for name, cols in forms.items():
        print(f"\n  {name} (fitted on the close; the intercept is the market's general home lean, left out)")
        beta = ols(np.column_stack([one] + [col(c, ids) for c in cols]), y, ["intercept"] + cols)
        fitted[name] = dict(zip(cols, beta[1:]))
    # Results: every run-in match of both divisions, Elo shift -> stakes units (pricing's STAKES_ELO).
    allids = list(feats)
    _, v80 = shipped_cards(slices, seeds, stakes={m: 0.5 * g for m, g in vb.gaps(slices, 0.8, 1.0).items()}, **kw)
    _, v81 = shipped_cards(slices, seeds, stakes=stakes_table(), **kw)
    nt = benchmark.reprice(prices, benchmark.norsk_tipping_shape(benchmark.load_norsk_tipping(), prices,
                                                                 benchmark.load_books())["fit"])
    late = {m for m in allids if feats[m]["left"] <= 2}

    def bets(card, pick):
        out = []
        for m in pick:
            if m not in nt or m not in card.predictions:
                continue
            p, o = card.predictions[m]
            for i, k in enumerate((HOME_WIN, DRAW, AWAY_WIN)):
                if p.of(k) * nt[m][i] - 1 >= 0.06:
                    out.append(nt[m][i] - 1 if o == k else -1.0)
        return np.array(out)

    def report(label, card):
        a8, a81 = paired(card, v80), paired(card, v81)
        lb, rb = bets(card, late), bets(card, set(allids))
        print(f"  {label:30} vs v8.0 {a8[1]:+.5f} (t {a8[2]:+.2f})  vs v8.1 {a81[1]:+.5f} (t {a81[2]:+.2f})  "
              f"bets last two {len(lb)} {lb.sum():+6.1f} u, run-in {len(rb)} {rb.sum():+6.1f} u")

    print("\nresults, both divisions 2016+ (log loss, negative = better), and value bets (edge >= 6 %, NT prices):")
    report("v8.0", v80)
    report("v8.1", v81)
    for name, beta in fitted.items():
        st = {}
        for m in allids:
            elo = sum(b * col(c, [m])[0] for c, b in beta.items())
            if abs(elo) > 1e-9:
                st[m] = elo / S.STAKES_ELO
        _, card = shipped_cards(slices, seeds, stakes=st, **kw)
        report(name, card)


def all_prices() -> dict[str, tuple[float, float, float]]:
    """football-data's Eliteserien close, plus Sofascore's OBOS-ligaen run-in
    close (`fetch_obos_odds.py`)."""
    out = dict(benchmark.load_prices())
    path = __import__("pathlib").Path("data/raw/sofascore_obos_odds.json")
    if path.exists():
        for mid, row in json.loads(path.read_text(encoding="utf-8")).items():
            out.setdefault(mid, tuple(row["close"]))
    return out


def refit() -> None:
    """B's two knobs (pressure, and its extra in the last two rounds) and the
    other candidates on the close of both divisions: each division alone and
    pooled (with a division intercept)."""
    slices = load_slices()
    feats = run_in_features(slices)
    off, *_ = cards(slices)
    prices = all_prices()
    slope = elo_slope()
    ids = [m for m in feats if m in prices and m in off.predictions]
    y = np.array([((benchmark.devig(prices[m], "power")[0] - benchmark.devig(prices[m], "power")[2])
                   - (off.predictions[m][0].home_win - off.predictions[m][0].away_win)) / slope for m in ids])
    lg = np.array([feats[m]["league"] == "obosligaen" for m in ids], dtype=float)
    last2 = np.array([feats[m]["left"] <= 2 for m in ids], dtype=float)
    F = {k: np.array([feats[m][k] for m in ids]) for k in ("P80_h", "P80_a", "dead_h", "dead_a",
                                                          "spoil_h", "spoil_a", "soft_h", "soft_a")}
    p = F["P80_h"] - F["P80_a"]
    one = np.ones(len(ids))
    print(f"{len(ids)} run-in matches with closing odds: Eliteserien {int((lg == 0).sum())}, OBOS-ligaen {int(lg.sum())}")
    for label, mask in (("Eliteserien", lg == 0), ("OBOS-ligaen", lg == 1)):
        print(f"\n  {label}, B's knobs:")
        ols(np.column_stack([one[mask], p[mask], (p * last2)[mask]]), y[mask], ["intercept", "P", "P x last2"])
    print("\n  pooled, B's knobs (a division intercept):")
    ols(np.column_stack([one, lg, p, p * last2]), y, ["intercept", "OBOS", "P", "P x last2"])
    print("\n  pooled, + OBOS x P (does OBOS want its own strength?):")
    ols(np.column_stack([one, lg, p, p * last2, p * lg]), y, ["intercept", "OBOS", "P", "P x last2", "P x OBOS"])
    print("\n  pooled, + dead, spoil, soft (home and away apart):")
    ols(np.column_stack([one, lg, p, p * last2, F["dead_h"], F["dead_a"], F["spoil_h"], F["spoil_a"],
                         F["soft_h"], F["soft_a"]]), y,
        ["intercept", "OBOS", "P", "P x last2", "dead_h", "dead_a", "spoil_h", "spoil_a", "soft_h", "soft_a"])
    print("\n  matches carrying spoil / soft (> 0.05):",
          {k: int((F[k] > 0.05).sum()) for k in ("spoil_h", "spoil_a", "soft_h", "soft_a")})

if __name__ == "__main__":
    if "--diagnose" in sys.argv:
        diagnose()
    elif "--refit" in sys.argv:
        refit()
    elif "--candidates" in sys.argv:
        candidates()
    elif "--draw" in sys.argv:
        draw_check()
    else:
        market_fit()
