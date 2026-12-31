"""The network and the trees beside the current models, blended with weights from earlier seasons. arg: final"""
import sys,os,glob; import numpy as np
HERE=os.path.join('data','raw','ml'); final="final" in sys.argv; tag=next((a for a in sys.argv[1:] if a!="final"),"w")
ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda d:d.mean()/(d.std(ddof=1)/len(d)**.5) if d.std()>1e-12 else 0.
norm=lambda p:p/p.sum(1,keepdims=True)
def pool(ps,w):
    q=sum(np.log(np.clip(p,1e-6,1))*v for p,v in zip(ps,w)); return norm(np.exp(q-q.max(1,keepdims=True)))
files=glob.glob(f"{HERE}/net2_{tag}_*.npz"); nets=[np.load(f) for f in files]; at={i:k for k,i in enumerate(nets[0]["id"])}; N=norm(np.exp(np.nanmean([np.log(n["q"]) for n in nets],0))); print(len(files),"networks")
import itertools; grid=np.arange(0,.81,.1)
for which in("eu","no"):
    d=dict(np.load(f"{HERE}/{'eu_dev' if which=='eu' else 'no'}.npz")); y,s,p=d["y"],d["season"],d["p"]
    if which=="eu": f=np.load(f"{HERE}/eu_final.npz"); p=np.where(np.isnan(p),f["p"],p); a=d["proper"]; groups=(("proper",a),("qualifying",~a))
    else: a=~d["obos"]; groups=(("Eliteserien",a),("OBOS",~a))
    q=np.array([N[at[i]] if i in at else [np.nan]*3 for i in d["id"]]); parts={"net":q}
    tr=f"{HERE}/pred_{which}_trees{'_final' if final else ''}.npz"; parts["trees"]=np.load(tr)["q"]
    dn=(s>=2025) if final else (s<2025)
    for label,g in groups:
        ok=g&~np.isnan(p[:,0])&~np.isnan(q[:,0])&~np.isnan(parts["trees"][:,0]); k=ok&dn; base=ll(p[k],y[k]); say=lambda z:"%+.4f (t %+.1f)"%((ll(z,y[k])-base).mean(),T(ll(z,y[k])-base))
        print(f"{which} {label} n {k.sum()} now {base.mean():.4f}")
        for n,z in parts.items(): print(f"   {n:6s} alone {say(z[k])} | "+" | ".join(f"{int(w*100)} % {say(pool([p[k],z[k]],[1-w,w]))}" for w in(.15,.3,.5)))
        for names in(["net"],["trees"],["net","trees"]):
            zs=[p]+[parts[n] for n in names]; out=np.full_like(p,np.nan); got={}
            combos=[c for c in itertools.product(grid,repeat=len(names)) if sum(c)<=.9]
            for t in sorted(set(s[k].tolist())):
                past=ok&(s<t); w=(0,)*len(names) if past.sum()<200 else min(combos,key=lambda c:ll(pool([z[past] for z in zs],[1-sum(c),*c]),y[past]).mean()); out[ok&(s==t)]=pool([z[ok&(s==t)] for z in zs],[1-sum(w),*w]); got[t]=tuple(round(float(v),1) for v in w)
            print(f"   weights from the past, {'+'.join(names):9s} {say(out[k])} {got}")
        if d.get("book") is not None:
            b=k&~np.isnan(d["book"][:,0])&(d["priced"] if "priced" in d else True)
            if b.sum()>50: print(f"   against Norsk Tipping n {b.sum()}: now {(ll(p[b],y[b])-ll(d['book'][b],y[b])).mean():+.4f}, 30 % net {(ll(pool([p[b],q[b]],[.7,.3]),y[b])-ll(d['book'][b],y[b])).mean():+.4f}")
