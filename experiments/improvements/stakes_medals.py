"""Silver and bronze as lines of the table-stakes term (December 2026, owner's
request): the lines 1|2, 2|3 and 3|4 added to the band edges, against the
shipped term (v8.1). Eliteserien only, and both divisions.

    PYTHONPATH=src python experiments/improvements/stakes_medals.py
"""
from __future__ import annotations

from elitetracker.model import stakes as S
from elitetracker.model.backtest import paired, restrict, shipped_cards
from elitetracker.pipeline import (load_slices, market_values, playoff_played, red_table, seed_ratings, shot_table,
                                   stakes_lines, threat_table)

MEDALS = (1, 2, 3)


def gaps(slices, leagues: tuple[str, ...]) -> dict[str, float]:
    out: dict[str, float] = {}
    for s in slices:
        cuts = stakes_lines(s.league, s.season, s.matches)
        if s.league in leagues:
            cuts = tuple(sorted(set(cuts) | set(MEDALS)))
        out.update(S.season_gaps(s.matches, cuts))
    return out


def main() -> None:
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    league = {m.match_id: s.league for s in slices for m in s.matches}
    base_g = gaps(slices, ())
    _, base = shipped_cards(slices, seeds, stakes=base_g, **kw)
    for label, leagues in (("Eliteserien", ("eliteserien",)), ("both divisions", ("eliteserien", "obosligaen"))):
        g = gaps(slices, leagues)
        changed = {m for m in set(g) | set(base_g) if abs(g.get(m, 0) - base_g.get(m, 0)) > 1e-9} & set(base.losses)
        _, card = shipped_cards(slices, seeds, stakes=g, **kw)
        al, br, rp = paired(card, base), paired(card, base, "brier"), paired(card, base, "rps")
        ch = paired(restrict(card, changed), restrict(base, changed))
        es = {m for m in base.losses if league[m] == "eliteserien"}
        e = paired(restrict(card, es), restrict(base, es))
        print(f"{label}: all {al[1]:+.5f} (t {al[2]:+.2f}; Brier t {br[2]:+.2f}, RPS t {rp[2]:+.2f})  "
              f"changed {len(changed)} {ch[1]:+.5f} (t {ch[2]:+.2f})  Eliteserien {e[1]:+.5f} (t {e[2]:+.2f})",
              flush=True)




def weighted_gaps(slices, leagues: tuple[str, ...], w: float) -> dict[str, float]:
    """Each side's pressure is max(P to the band edges, w x P to a medal line
    that is not a band edge): a medal race counts w of a European place."""
    from elitetracker.model.career import team_ids
    from elitetracker.model.table import table_from_matches
    from elitetracker.normalize.matches import Match
    out: dict[str, float] = {}
    for s in slices:
        cuts = stakes_lines(s.league, s.season, s.matches)
        medals = tuple(b for b in MEDALS if b not in cuts) if s.league in leagues else ()
        matches = s.matches
        rounds = 2 * (len({t for m in matches for t in team_ids(m)}) - 1)
        played = sorted((m for m in matches if m.played), key=Match.sort_key)
        for day in sorted({m.date for m in played}):
            table = table_from_matches([m for m in played if m.date < day])
            points = {r.team_id: r.points for r in table}
            done = {r.team_id: r.played for r in table}
            ranked = sorted(points.values(), reverse=True)
            if not cuts or len(ranked) <= max(cuts):
                continue

            def side(t):
                p = lambda bs: max((S.pressure(S.distance(points[t], ranked[b - 1], ranked[b]), rounds - done[t])
                                    for b in bs), default=0.0)
                return max(p(cuts), w * p(medals))
            for m in played:
                if m.date != day:
                    continue
                h, a = team_ids(m)
                if h in points and a in points and min(done[h], done[a]) >= S.STAKES_FROM:
                    out[m.match_id] = (side(h) - side(a)) * S.boost(rounds - max(done[h], done[a]))
    return out


def blends() -> None:
    slices = load_slices()
    seeds = {t: s.rating for t, s in seed_ratings().items()}
    kw = dict(score_from_season=2016, shots=shot_table(), values=market_values(), playoffs=playoff_played(),
              reds=red_table(), threat=threat_table())
    base_g = gaps(slices, ())
    chk = weighted_gaps(slices, (), 0.0)
    assert max(abs(chk.get(m, 0) - v) for m, v in base_g.items()) < 1e-12 and set(chk) == set(base_g)
    _, base = shipped_cards(slices, seeds, stakes=base_g, **kw)
    for leagues in (("eliteserien",), ("eliteserien", "obosligaen")):
        for w in (0.25, 0.5, 0.75, 1.0):
            g = weighted_gaps(slices, leagues, w)
            _, card = shipped_cards(slices, seeds, stakes=g, **kw)
            al, br = paired(card, base), paired(card, base, "brier")
            print(f"{'+'.join(leagues)} w {w}: {al[1]:+.5f} (t {al[2]:+.2f}; Brier t {br[2]:+.2f})", flush=True)


def market() -> None:
    """On the close (`stakes_market.py`'s target: de-vigged P(home) - P(away)
    minus the model's with the stakes term off, in Elo points): does the market
    price a medal race beyond the band lines? Per side, P to the band edges
    and M to a medal line that is not one, v8.1's curve (tau 0.8, ^ 1)."""
    import numpy as np
    from stakes_market import all_prices, cards, elo_slope, ols
    from elitetracker.model import benchmark
    from elitetracker.model.career import team_ids
    from elitetracker.model.table import table_from_matches
    from elitetracker.normalize.matches import Match
    slices = load_slices()
    off, *_ = cards(slices)
    prices, slope = all_prices(), elo_slope()
    rows = []
    for s in slices:
        cuts = stakes_lines(s.league, s.season, s.matches)
        medals = tuple(b for b in MEDALS if b not in cuts)
        rounds = 2 * (len({t for m in s.matches for t in team_ids(m)}) - 1)
        played = sorted((m for m in s.matches if m.played), key=Match.sort_key)
        for day in sorted({m.date for m in played}):
            table = table_from_matches([m for m in played if m.date < day])
            points = {r.team_id: r.points for r in table}
            done = {r.team_id: r.played for r in table}
            ranked = sorted(points.values(), reverse=True)
            if not cuts or len(ranked) <= max(cuts):
                continue

            def p(t, bs):
                return max((S.pressure(S.distance(points[t], ranked[b - 1], ranked[b]), rounds - done[t])
                            for b in bs), default=0.0)
            for m in played:
                h, a = team_ids(m)
                if m.date != day or m.match_id not in prices or m.match_id not in off.predictions:
                    continue
                if h not in points or a not in points or min(done[h], done[a]) < S.STAKES_FROM:
                    continue
                mk = benchmark.devig(prices[m.match_id], "power")
                pr = off.predictions[m.match_id][0]
                y = ((mk[0] - mk[2]) - (pr.home_win - pr.away_win)) / slope
                last2 = float(rounds - max(done[h], done[a]) <= 2)
                rows.append((s.league, y, p(h, cuts) - p(a, cuts), p(h, medals) - p(a, medals),
                             max(p(h, medals), p(a, medals)) > 0.5, last2))
    for label, keep in (("Eliteserien", ("eliteserien",)), ("OBOS-ligaen", ("obosligaen",)),
                        ("both (division intercept)", ("eliteserien", "obosligaen"))):
        r = [x for x in rows if x[0] in keep]
        y = np.array([x[1] for x in r]); P = np.array([x[2] for x in r]); M = np.array([x[3] for x in r])
        l2 = np.array([x[5] for x in r]); lg = np.array([x[0] == "obosligaen" for x in r], dtype=float)
        one = np.ones(len(r))
        print(f"\n{label}: {len(r)} run-in matches with a close, {sum(x[4] for x in r)} with a side within reach"
              " of a medal line (M > 0.5)")
        base = [one, P, P * l2] + ([lg] if len(keep) > 1 else [])
        names = ["intercept", "P", "P x last2"] + (["OBOS"] if len(keep) > 1 else [])
        print("  band lines only:")
        ols(np.column_stack(base), y, names)
        print("  + medal lines:")
        ols(np.column_stack(base + [M, M * l2]), y, names + ["M", "M x last2"])


def _extra_pressure(slices, extra, only=None):
    """match_id -> (league, season, P_h - P_a to the band edges, {name: Q_h - Q_a}),
    Q a side's pressure to `extra[name](league, season)` lines that are not band edges."""
    from elitetracker.model.career import team_ids
    from elitetracker.model.table import table_from_matches
    from elitetracker.normalize.matches import Match
    out = {}
    for s in slices:
        if only and s.league not in only:
            continue
        cuts = stakes_lines(s.league, s.season, s.matches)
        sets = {k: tuple(b for b in fn(s.league, s.season) if b not in cuts) for k, fn in extra.items()}
        rounds = 2 * (len({t for m in s.matches for t in team_ids(m)}) - 1)
        played = sorted((m for m in s.matches if m.played), key=Match.sort_key)
        for day in sorted({m.date for m in played}):
            table = table_from_matches([m for m in played if m.date < day])
            points = {r.team_id: r.points for r in table}
            done = {r.team_id: r.played for r in table}
            ranked = sorted(points.values(), reverse=True)
            if not cuts or len(ranked) <= max(cuts):
                continue

            def p(t, bs):
                return max((S.pressure(S.distance(points[t], ranked[b - 1], ranked[b]), rounds - done[t])
                            for b in bs if b < len(ranked)), default=0.0)
            for m in played:
                if m.date != day:
                    continue
                h, a = team_ids(m)
                if h not in points or a not in points or min(done[h], done[a]) < S.STAKES_FROM:
                    continue
                left = rounds - max(done[h], done[a])
                out[m.match_id] = (s.league, s.season, left, p(h, cuts) - p(a, cuts),
                                   {k: p(h, v) - p(a, v) for k, v in sets.items()},
                                   {k: (p(h, cuts), p(h, v), p(a, cuts), p(a, v)) for k, v in sets.items()})
    return out


PLACEBO = lambda lg, season: (9,)
SEEDING = lambda lg, season: (3, 4, 5) if lg == "obosligaen" else ()
THIRD = lambda lg, season: (3,) if lg == "obosligaen" else ()


def checks() -> None:
    import numpy as np
    from stakes_market import all_prices, cards, elo_slope, ols
    from elitetracker.model import benchmark
    slices = load_slices()
    off, seeds, kw = cards(slices)
    prices, slope = all_prices(), elo_slope()
    feats = _extra_pressure(slices, {"M": lambda lg, s: MEDALS, "placebo": PLACEBO, "seed": SEEDING, "third": THIRD})
    ids = [m for m in feats if m in prices and m in off.predictions]

    def y_of(m):
        mk = benchmark.devig(prices[m], "power")
        pr = off.predictions[m][0]
        return ((mk[0] - mk[2]) - (pr.home_win - pr.away_win)) / slope

    def fit(label, keep, cols):
        r = [m for m in ids if keep(feats[m])]
        y = np.array([y_of(m) for m in r])
        P = np.array([feats[m][3] for m in r]); l2 = np.array([feats[m][2] <= 2 for m in r], dtype=float)
        lg = np.array([feats[m][0] == "obosligaen" for m in r], dtype=float)
        X = [np.ones(len(r)), P, P * l2] + ([lg] if lg.min() != lg.max() else [])
        names = ["intercept", "P", "P x last2"] + (["OBOS"] if lg.min() != lg.max() else [])
        for c in cols:
            X.append(np.array([feats[m][4][c] for m in r])); names.append(c)
        print(f"\n  {label} (n {len(r)}):")
        ols(np.column_stack(X), y, names)

    print("== placebo line 9|10 on the close")
    fit("both, placebo in place of M", lambda f: True, ["placebo"])
    fit("both, placebo and M", lambda f: True, ["placebo", "M"])
    fit("Eliteserien, placebo and M", lambda f: f[0] == "eliteserien", ["placebo", "M"])
    fit("OBOS-ligaen, placebo and M", lambda f: f[0] == "obosligaen", ["placebo", "M"])
    print("\n== OBOS-ligaen play-off seeding on the close")
    fit("OBOS 2019+ (ladder), 3|4 only", lambda f: f[0] == "obosligaen" and f[1] >= 2019, ["third"])
    fit("OBOS 2019+ (ladder), 3|4, 4|5", lambda f: f[0] == "obosligaen" and f[1] >= 2019, ["seed"])
    fit("OBOS 2015-18 (3v6, 4v5), 3|4, 4|5", lambda f: f[0] == "obosligaen" and f[1] < 2019, ["seed"])
    fit("OBOS all, 3|4, 4|5", lambda f: f[0] == "obosligaen", ["seed"])

    print("\n== results, OBOS-ligaen alone (both divisions 2016+ scored; only OBOS gaps change)")
    allf = _extra_pressure(slices, {"third": THIRD, "seed": SEEDING, "placebo": PLACEBO})
    base_g = {m: v[3] * S.boost(v[2]) for m, v in allf.items()}
    shipped = gaps(slices, ())
    assert max(abs(shipped[m] - base_g[m]) for m in shipped) < 1e-12
    _, base = shipped_cards(slices, seeds, stakes=base_g, **kw)
    obos = {m for m in base.losses if m in allf and allf[m][0] == "obosligaen"}
    for name, ws in (("third", (0.5, 0.9)), ("seed", (0.5, 0.9))):
        for w in ws:
            g = {}
            for m, v in allf.items():
                ph, qh, pa, qa = v[5][name]
                g[m] = (max(ph, w * qh) - max(pa, w * qa)) * S.boost(v[2]) if v[0] == "obosligaen" else base_g[m]
            _, card = shipped_cards(slices, seeds, stakes=g, **kw)
            al = paired(card, base); ob = paired(restrict(card, obos), restrict(base, obos))
            print(f"  {name} w {w}: all {al[1]:+.5f} (t {al[2]:+.2f})  OBOS run-in ({len(obos)}) {ob[1]:+.5f} (t {ob[2]:+.2f})",
                  flush=True)


if __name__ == "__main__":
    import sys
    (checks() if "--checks" in sys.argv else market() if "--market" in sys.argv
     else blends() if "--blend" in sys.argv else main())
