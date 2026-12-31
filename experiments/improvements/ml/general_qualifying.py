"""Qualifying matches: does the general model add to the trees already found (35 % of XGBoost + extra trees)? Same matches for every row."""
import os,numpy as np; H=os.path.join("data","raw","ml"); d=np.load(f"{H}/eu_dev.npz"); f=np.load(f"{H}/eu_final.npz"); y,s,pr=d["y"],d["season"],d["proper"]; p=np.where(np.isnan(d["p"]),f["p"],d["p"])
nm=lambda q:q/q.sum(1,keepdims=True); L=lambda q:np.log(np.clip(q,1e-6,1)); mix=lambda *zw:nm(np.exp(sum(w*L(z) for z,w in zw))); ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5)
def gen(k,part="tuned"):
    g=np.load(f"{H}/gen_{k}_full_eu_all_1.npz"); at={i:n for n,i in enumerate(g["id"].tolist())}; return g[part][[at[i] for i in d["id"].tolist()]]
a,b=(np.load(f"{H}/pred_eu_{n}_final.npz")["q"] for n in("trees","xgb3")); tr=mix((a,.5),(b,.5)); G={k:gen(k) for k in("poisson","mlp","few","fewgoals","lgbm","extra")}
al=mix(*[(v,1/len(G)) for v in G.values()]); pm=mix((G["poisson"],.5),(G["mlp"],.5)); ok=~np.isnan(p[:,0])&~np.isnan(tr[:,0])&~np.isnan(al[:,0])&~pr
R={"trees 35 % (found before)":mix((p,.65),(tr,.35)),"all six general, 35 %":mix((p,.65),(al,.35)),"all six general, 50 %":mix((p,.5),(al,.5)),"poisson+mlp, 35 %":mix((p,.65),(pm,.35)),"trees 20 + six general 20":mix((p,.6),(tr,.2),(al,.2)),"trees 35 + six general 20":mix((p,.45),(tr,.35),(al,.2)),"trees 25 + six general 35":mix((p,.4),(tr,.25),(al,.35))}
base=R["trees 35 % (found before)"]
for l,k in(("2022-24",(s>=2022)&(s<2025)),("2025-26",s>=2025)):
    k=k&ok; j=k&d["priced"]&~np.isnan(d["book"][:,0]); print(l,"n",k.sum(),"now %.4f"%ll(p[k],y[k]).mean(),"| Norsk Tipping n",j.sum(),"now %+.4f"%(ll(p[j],y[j])-ll(d["book"][j],y[j])).mean())
    for n,z in R.items(): v=ll(z[k],y[k])-ll(p[k],y[k]); u=ll(z[k],y[k])-ll(base[k],y[k]); w=ll(z[j],y[j])-ll(d["book"][j],y[j]); print(f"   {n:28s} {v.mean():+.4f} (t {T(v):+.1f}) | beside the trees {u.mean():+.4f} (t {T(u) if u.std()>1e-9 else 0:+.1f}) | to Norsk Tipping {w.mean():+.4f} (t {T(w):+.1f}) | seasons better {sum((ll(z[k&(s==t)],y[k&(s==t)])-ll(p[k&(s==t)],y[k&(s==t)])).mean()<0 for t in set(s[k].tolist()))}/{len(set(s[k].tolist()))}")
