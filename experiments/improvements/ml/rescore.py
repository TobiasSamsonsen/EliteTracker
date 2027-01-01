"""The earlier rounds' predictions (trees.py, network.py, general.py) scored again, from 2022 (or `since=2025`), against the leak-free model instead of v9.1's replay.

    rescore.py FOLDER      # the folder with pred_no_*.npz, gen_*_no_*_1.npz and no.npz those scripts wrote"""
import glob
import json
import os
import sys

import numpy as np

M = sys.argv[1].rstrip("/") + "/"
SINCE = next((int(a[6:]) for a in sys.argv if a.startswith("since=")), 2022)
W = "experiments/improvements/out/market_oos/"
d=dict(np.load(M+"no.npz")); ids=d["id"].astype(str); y=d["y"]; s=d["season"]; ob=d["obos"]
def tab(n):
    t=json.load(open(W+f"odds_free_{n}.pred")); return np.array([t.get(i,[np.nan]*3) for i in ids])
H={n:tab(n) for n in("full","average","shipped","full-early") if os.path.exists(W+f"odds_free_{n}.pred")}
ll=lambda p:-np.log(np.clip(p[np.arange(len(y)),y],1e-9,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5)
def pool(a,b,w):
    q=np.clip(a,1e-9,1)**(1-w)*np.clip(b,1e-9,1)**w; return q/q.sum(1,keepdims=True)
print({k:np.isfinite(v[:,0]).sum() for k,v in H.items()}, "ids",len(ids))
for f in sorted(glob.glob(M+"pred_no_*.npz"))+sorted(glob.glob(M+"gen_*_no_*_1.npz")):
    z=np.load(f); nm=os.path.basename(f)[:-4]
    for key in [k for k in z.files if k in("q","general","tuned")]:
        q=z[key]
        if "id" in z.files and key!="q":
            at={i:k for k,i in enumerate(z["id"].astype(str))}; q=np.array([q[at[i]] if i in at else [np.nan]*3 for i in ids])
        if len(q)!=len(ids): print(nm,"len",len(q)); continue
        line=f"{nm[:34]:34s}{key:8s}"
        for lab,g in(("ES",~ob),("OB",ob)):
            k=g&np.isfinite(q[:,0])&np.isfinite(H["full"][:,0])&np.isfinite(H["average"][:,0])&(s>=SINCE)
            if k.sum()<100: continue
            for b in("full","average"):
                base=ll(H[b])[k]; line+=f"| {lab} {b[:4]} n{k.sum()} alone {(ll(q)[k]-base).mean():+.4f}"
                for w in(.3,.5): v=ll(pool(H[b],q,w))[k]-base; line+=f" {w}:{v.mean():+.4f}(t{T(v):+.1f})"
        print(line)
