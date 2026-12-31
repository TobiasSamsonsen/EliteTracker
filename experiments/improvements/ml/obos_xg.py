"""Exploratory (after part A): is it v9.1's use of xG in OBOS-ligaen that leaves room for shots? Ridge corrections on v9.1 and the leak-free model learnt on earlier seasons. ML environment."""
import sys; sys.path.insert(0, "experiments/improvements/ml")
import numpy as np, learn as L
from final import ridge
N = L.load(); z = np.load("experiments/improvements/out/ml/shipped_base.npz"); N |= {a: z[a] for a in z.files}
s, y, o, n, f = N["season"], N["y"], N["obos"], N["names"].astype(str), N["family"]; tilt = np.isin(N["kind"], ("tilt", "both"))
sets = {"50 shot features": tilt & (f == "shots"), "xG features": tilt & (f == "xG"), "3 xG ratings": np.char.startswith(n, "ridge_xg"), "3 shot ratings": np.char.startswith(n, "ridge_shots"), "3 goal ratings": np.char.startswith(n, "ridge_goals")}
sets["xG and shot features"] = sets["50 shot features"] | sets["xG features"]
x = N["xg"][:, 0]; print("xG held, OBOS-ligaen:", {int(T): round(float((~np.isnan(x[o & (s == T)])).mean()), 2) for T in range(2021, 2027)})
for arm, first in (("shipped", 2016), ("full", 2017)):
    for name, c in sets.items():
        add = np.zeros(len(y))
        for T in range(2020, 2027):
            te, a = ridge(N, np.nonzero(c)[0], arm, first, T); add[te] = a
        ok = ~np.isnan(N[arm][:, 0]); v = np.full(len(y), np.nan); v[ok] = L.ll(L.moved(N[arm][ok], N[arm + "_diff"][ok], N[arm + "_total"][ok], add[ok]), y[ok]) - L.ll(N[arm][ok], y[ok])
        print(f"{arm:8s}+ {name:22s}" + " | ".join(f"{lab} {v[g & ok].mean():+.4f} (t {L.tval(v[g & ok]):+.1f})" for lab, g in (("OBOS 2020-23", o & (s >= 2020) & (s <= 2023)), ("OBOS 2024-26", o & (s >= 2024)), ("Eliteserien 2020-26", ~o & (s >= 2020)))))
