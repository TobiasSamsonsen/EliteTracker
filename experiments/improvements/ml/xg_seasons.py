"""Only the seasons with xG, and richer xG: does it help the trees? arg: eu|no"""
import sys,os,numpy as np,xgboost as xgb; from sklearn.ensemble import ExtraTreesClassifier,RandomForestClassifier; from sklearn.impute import SimpleImputer; from sklearn.pipeline import make_pipeline
H=os.path.join("data","raw","ml"); W=sys.argv[1]; ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5); pool=lambda a,b,w:(lambda q:q/q.sum(1,keepdims=True))(np.clip(a,1e-6,1)**(1-w)*np.clip(b,1e-6,1)**w)
if W=="eu": d=dict(np.load(f"{H}/eu_dev.npz")); f=np.load(f"{H}/eu_final.npz"); d["p"]=np.where(np.isnan(d["p"]),f["p"],d["p"]); G=[("proper",d["proper"]),("qualifying",~d["proper"])]
else: d=dict(np.load(f"{H}/no.npz")); G=[("Eliteserien",~d["obos"]),("OBOS",d["obos"])]
A=np.load(f"{H}/all2.npz"); o=np.argsort(A["day"],kind="stable"); st={}; feat={}; want=set(d["id"].tolist()); hx=~np.isnan(A["xg"][:,0]); hid={}
h,a,hg,ag,X_,ids=(A[k] for k in("h","a","hg","ag","xg","id"))
for i in o:
    hid[ids[i]]=hx[i]
    if ids[i] in want: feat[ids[i]]=[v for c in (h[i],a[i]) for v in st.get(c,[np.nan]*7+[0])]
    if hx[i]:
        for c,(xf,xa,gf,ga) in ((h[i],(X_[i,0],X_[i,1],hg[i],ag[i])),(a[i],(X_[i,1],X_[i,0],ag[i],hg[i]))):
            s=st.get(c); new=[xf,xa,xf,xa,xf/(xf+xa+.2),gf-xf,ga-xa]
            st[c]=new+[1] if s is None else [(1-r)*u+r*v for u,v,r in zip(s,new,(.2,.2,.05,.05,.1,.04,.04))]+[s[7]+1]
R=np.array([feat[i] for i in d["id"].tolist()],float); y,s,p=d["y"],d["season"],d["p"]; has=np.array([hid[i] for i in d["id"].tolist()]); known=np.minimum(R[:,7],R[:,15])>=5
print(W,"share of the matches with xG, and with both clubs' xG known before:",{int(t):(round(float(has[s==t].mean()),2),round(float(known[s==t].mean()),2)) for t in np.unique(s)})
n=list(d["names"]); B=np.column_stack([d["X"]]+[d["X"][:,n.index(c)]-d["X"][:,n.index(c[:-2]+"_a")] for c in n if c.endswith("_h")])
rich=np.column_stack([B,R,R[:,:7]-R[:,8:15],R[:,0]+R[:,9]-R[:,8]-R[:,1],R[:,2]+R[:,11]-R[:,10]-R[:,3]])
first=2021; tests=(2023,2024,2025,2026)
def fit(k,Z,tr,te):
    if k in("xgb","fix"):
        q=dict(objective="multi:softprob",num_class=3,eta=.03,max_depth=3 if k=="xgb" else 2,min_child_weight=40,subsample=.7,colsample_bynode=.4,reg_lambda=20.,nthread=4,seed=1,verbosity=0); D,E=xgb.DMatrix(Z[tr],y[tr]),xgb.DMatrix(Z[te])
        if k=="fix": L=np.log(np.clip(np.nan_to_num(p,nan=1/3),1e-6,1)); D.set_base_margin(L[tr]); E.set_base_margin(L[te])
        return xgb.train(q,D,(200 if k=="xgb" else 60) if tr.sum()>2500 else (120 if k=="xgb" else 40)).predict(E)
    M=ExtraTreesClassifier if k=="extra" else RandomForestClassifier; m=make_pipeline(SimpleImputer(),M(500,min_samples_leaf=25,max_features=.3,n_jobs=4,random_state=1)); m.fit(Z[tr],y[tr]); return m.predict_proba(Z[te])
ok=~np.isnan(p[:,0])
for k in("xgb","extra","forest","fix"):
    for name,Z,since in(("all seasons, as before",B,0),("all seasons, rich xG",rich,0),("xG seasons only",B,first),("xG seasons only, rich xG",rich,first)):
        q=np.full_like(p,np.nan)
        for t in tests:
            tr=(s<t)&(s>=since)&(ok|(k!="fix")); q[s==t]=fit(k,Z,tr,s==t)
        line=f"{k:7s}{name:26s}"
        for g,j in G:
            j=j&ok&~np.isnan(q[:,0]); b=ll(p[j],y[j]); line+=f"| {g} n {j.sum()} alone {(ll(q[j],y[j])-b).mean():+.4f}, 25 % {(v:=ll(pool(p[j],q[j],.25),y[j])-b).mean():+.4f} (t {T(v):+.1f}), 50 % {(v:=ll(pool(p[j],q[j],.5),y[j])-b).mean():+.4f} (t {T(v):+.1f}) "
        print(line,flush=True)
