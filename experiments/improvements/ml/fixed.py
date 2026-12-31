"""The choice fixed on seasons to 2024/25 (35 % trees, extra trees and XGBoost averaged, in qualifying only), scored season by season."""
import numpy as np,os; H=os.path.join('data','raw','ml'); d=np.load(f"{H}/eu_dev.npz"); f=np.load(f"{H}/eu_final.npz"); y,s,pr=d["y"],d["season"],d["proper"]; p=np.where(np.isnan(d["p"]),f["p"],d["p"])
a,b=(np.load(f"{H}/pred_eu_{n}_final.npz")["q"] for n in("trees","xgb3")); nm=lambda q:q/q.sum(1,keepdims=True); q=nm(np.sqrt(a*b)); z=nm(np.clip(p,1e-6,1)**.65*q**.35); ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5)
ok=~np.isnan(p[:,0])&~np.isnan(q[:,0])
for l,k in [("quali 18-24",(s<2025)&~pr),("quali 25-26",(s>=2025)&~pr),*[(f"quali {t}",(s==t)&~pr) for t in range(2018,2027)],("Norwegian quali 18-26",~pr&d["nor"])]:
    k=k&ok; v=ll(z[k],y[k])-ll(p[k],y[k]); j=k&d["priced"]; o="" 
    if j.sum()>30: n0=ll(p[j],y[j])-ll(d["book"][j],y[j]); n1=ll(z[j],y[j])-ll(d["book"][j],y[j]); o=f"| Norsk Tipping n {j.sum()} {n0.mean():+.4f} (t {T(n0):+.1f}) -> {n1.mean():+.4f} (t {T(n1):+.1f})"
    print(f"{l:22s} n {k.sum()} {ll(p[k],y[k]).mean():.4f} -> {ll(z[k],y[k]).mean():.4f} {v.mean():+.4f} (t {T(v):+.1f}) {o}")
