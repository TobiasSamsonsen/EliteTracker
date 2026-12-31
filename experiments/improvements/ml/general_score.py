"""The general model and the fine-tuned ones beside the current models. args: tag target src"""
import warnings; warnings.filterwarnings("ignore")
import sys,os,glob,numpy as np; H=os.path.join("data","raw","ml"); tag,W,src=sys.argv[1:4]; fs=[np.load(f) for f in glob.glob(f"{H}/gen_{tag}_{W}_{src}_*.npz")]; at={i:k for k,i in enumerate(fs[0]["id"].tolist())}
ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5); nm=lambda q:q/q.sum(1,keepdims=True); pool=lambda a,b,w:nm(np.clip(a,1e-6,1)**(1-w)*np.clip(b,1e-6,1)**w)
if W=="eu": d=dict(np.load(f"{H}/eu_dev.npz")); f=np.load(f"{H}/eu_final.npz"); d["p"]=np.where(np.isnan(d["p"]),f["p"],d["p"]); G=[("proper",d["proper"]),("qualifying",~d["proper"])]
else: d=dict(np.load(f"{H}/no.npz")); G=[("Eliteserien",~d["obos"]),("OBOS",d["obos"])]
r=np.array([at[i] for i in d["id"].tolist()]); y,s,p=d["y"],d["season"],d["p"]; print(len(fs),"starts, trained on",src)
for g,j in G:
    for l,k in((("2022-24",(s>=2022)&(s<2025)),("2025-26",s>=2025)) if "final" in sys.argv else (("2022-24",(s>=2022)&(s<2025)),)):
        k=k&j&~np.isnan(p[:,0])&~np.isnan(fs[0]["general"][r][:,0]); b=ll(p[k],y[k]); print(f"{g} {l} n {k.sum()} now {b.mean():.4f}")
        for name in fs[0].files[1:]:
            q=nm(np.exp(np.mean([np.log(np.clip(f[name][r][k],1e-6,1)) for f in fs],0))); e=[ll(q,y[k])-b]+[ll(pool(p[k],q,w),y[k])-b for w in(.15,.3,.5)]; print(f"   {name:26s} alone {e[0].mean():+.4f} (t {T(e[0]):+.1f}) | 15 % {e[1].mean():+.4f} (t {T(e[1]):+.1f}) | 30 % {e[2].mean():+.4f} (t {T(e[2]):+.1f}) | 50 % {e[3].mean():+.4f} (t {T(e[3]):+.1f})")
