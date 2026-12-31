"""Question 3 of features.md, the only step here that opens odds: the predictions written and hashed by `final.py predict` (and `shots_model.py predict`)
against the closing line and Norsk Tipping, with market_oos_score.py's own scoring. Project environment.

    PYTHONPATH=src python experiments/improvements/ml/close.py     # also writes out/ml/odds_fair.npz for bookmaker.py
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
import market_oos_score as S  # noqa: E402

H = Path("experiments/improvements/out/ml")
read = lambda p: json.loads(p.read_text())
arms = {"full (the leak-free model)": S.arm("full"), "average of eight fits": S.arm("average"), "THE CHOICE": read(H / "final_choice.pred"),
        "anchor": read(H / "final_anchor.pred"), "full + shots, no other leagues": read(H / "final_no_leagues.pred"),
        "anchor + six families": read(H / "final_six.pred"), "anchor + every family": read(H / "final_everything.pred"),
        "shots inside the engine": read(H / "shots" / "odds_free_full.pred")}
close, nt = S.fair(S.CLOSE), S.fair(S.NT)
np.savez(H / "odds_fair.npz", **{f"{n}_{k}": np.array(v) for n, t in (("close", close), ("nt", nt)) for k, v in (("id", list(t)), ("p", list(t.values())))})
for title, book, which in (("closing line, Eliteserien 2021-2026", close, dict(league="eliteserien", first=2021)),
                           ("closing line, Eliteserien 2025-2026", close, dict(league="eliteserien", first=2025)),
                           ("Norsk Tipping, Eliteserien 2023-2026", nt, dict(league="eliteserien", first=2023)),
                           ("Norsk Tipping, OBOS-ligaen 2023-2026", nt, dict(league="obosligaen", first=2023)),
                           ("Norsk Tipping, OBOS-ligaen 2025-2026", nt, dict(league="obosligaen", first=2025))):
    print("==", title)
    for name, table in arms.items():
        S.line(name, table, book, **which)
print("== does it add to the bookmaker? (weight learnt on earlier seasons)")
S.mixes("close + the choice, 2022-26", arms["THE CHOICE"], close, "eliteserien", 2021, 2022)
S.mixes("Norsk Tipping + the choice, OBOS 2024-26", arms["THE CHOICE"], nt, "obosligaen", 2023, 2024)
