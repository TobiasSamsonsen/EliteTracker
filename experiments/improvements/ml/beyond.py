"""Does a family still say something once the xG ratings are taken out too? Seasons with xG in both divisions (2023-2026), and Eliteserien 2021-2026. Results only."""
import sys
sys.argv = ["x", "results", "side", "since=2021"]
sys.path.insert(0, "experiments/improvements/ml")
import numpy as np
import families as f

n = list(f.names)
def go(mask, control, title, fams):
    ix = [n.index(c) for c in control]
    r0, X0, o0 = f.side[mask], f.X[mask], f.obos[mask]
    Z = f.X[mask][:, ix].copy()
    for g in (False, True):
        k = o0 == g
        if k.any():
            Z[k] = np.nan_to_num((Z[k] - np.nanmean(Z[k], 0)) / np.nanstd(Z[k], 0))
    B = np.column_stack([np.ones(mask.sum()), o0 * 1., f.d[mask], f.d[mask] * o0, Z])
    r = r0 - B @ np.linalg.lstsq(B, r0, rcond=None)[0]
    gr = f.groups[mask]
    R = np.empty((len(r), 1001)); R[:, 0] = r
    for g in np.unique(gr):
        k = np.nonzero(gr == g)[0]; R[k, 1:] = f.rng.permuted(np.repeat(r[k][:, None], 1000, 1), axis=0)
    print(f"-- {title}, n {len(r)}, taken out: {control or 'the baseline alone'}")
    old = f.obos; f.obos = o0
    for fam in fams:
        use = (f.fam == fam) & np.isin(f.kind, ["tilt", "both"])
        M = f.clean(X0[:, use], B); live = M.std(0) > 1e-6; M = M[:, live]
        t = (M.T @ R) / np.sqrt((M ** 2).sum(0))[:, None] / r.std(); s = (t ** 2).mean(0)
        b = abs(t[:, 0]).argmax()
        print(f"   {fam:30s} t² {s[0]:5.2f} (null {s[1:].mean():.2f}) p {(1+(s[1:]>=s[0]).sum())/1001:.3f}; strongest {f.names[use][live][b]} {t[b,0]:+.1f}")
    f.obos = old
xg = ["ridge_xg_60", "ridge_xg_180", "ridge_xg_500", "elo_xg|d", "pois_xg|d"]
goals = ["ridge_goals_60", "ridge_goals_180", "ridge_goals_500", "elo_20|d", "elo_40|d", "elo_margin|d", "pois_goals_slow|d", "pois_goals_fast|d"]
F = ["shots", "xG", "team play", "the eleven's ability", "who is missing", "table and season", "squad value", "crowd and ground", "discipline", "momentum", "kinds of chance", "what the players did", "the eleven's legs and habits", "what comes next"]
both = (f.obos & (f.season >= 2023)) | (~f.obos & (f.season >= 2023))
go(both, [], "2023-2026", F[:2]); go(both, xg, "2023-2026", F); go(both, xg + goals, "2023-2026", F)
es = ~f.obos & (f.season >= 2021)
go(es, xg + goals, "Eliteserien 2021-2026", F)
go(f.obos & (f.season >= 2023), xg + goals, "OBOS-ligaen 2023-2026", ["shots", "table and season", "squad value", "crowd and ground", "discipline"])
