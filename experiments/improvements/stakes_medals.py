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


if __name__ == "__main__":
    main()
