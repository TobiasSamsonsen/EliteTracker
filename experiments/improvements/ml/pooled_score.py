import sys; sys.path.insert(0,"experiments/improvements/ml")
import numpy as np, learn as L
D=L.load(); at={k:i for i,k in enumerate(D["id"].tolist())}; Y=(2020,2021,2022,2023,2024)
def get(name,tag="dev"):
    z=np.load(f"{L.H}pooled_{name}_{tag}.npz"); v=np.full((len(D["y"]),2),np.nan)
    for i,x in zip(z["id"].tolist(),z["v"]):
        if i in at: v[at[i]]=x
    return v
P={k:get(k) for k in("ridge_all","ridge_nor","lgbm_all","mlp_all")}; P["mean of three"]=(P["ridge_all"]+P["lgbm_all"]+P["mlp_all"])/3
k=np.isin(D["season"],Y); y=D["y"]
def line(n,q):
    v=L.ll(q[k],y[k])-L.ll(D["full"][k],y[k]); u=L.ll(q[k],y[k])-L.ll(D["average"][k],y[k]); o=D["obos"][k]
    return f"{n:34s} full {v.mean():+.4f} (t {L.tval(v):+.1f}) ES {v[~o].mean():+.4f} ({L.tval(v[~o]):+.1f}) OB {v[o].mean():+.4f} ({L.tval(v[o]):+.1f}) | average {u.mean():+.4f} (t {L.tval(u):+.1f}) | "+" ".join(f"{v[D['season'][k]==s].mean():+.4f}" for s in Y)
if __name__=="__main__":
    print("baseline",L.ll(D["full"][k],y[k]).mean().round(4),"average",L.ll(D["average"][k],y[k]).mean().round(4))
    for n,v in P.items():
        for c in(1.,1.1): print(line(n+f" alone x{c}",L.grid(((v[:,1]+c*v[:,0])/2).clip(.1),((v[:,1]-c*v[:,0])/2).clip(.1))))
        for w in(.3,.5,.7): print(line(n+f" {w}",L.moved(D["full"],D["full_diff"],D["full_total"],w*(1.05*v[:,0]-D["full_diff"]))))
