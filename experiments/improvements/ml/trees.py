"""Tree models, walk-forward by season, alone / as a correction / blended. args: eu|no  model  [final]"""
import sys,os,warnings; warnings.filterwarnings("ignore"); import numpy as np, lightgbm as lgb
HERE=os.path.join('data','raw','ml'); which,kind=sys.argv[1:3]; final="final" in sys.argv
ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda d:d.mean()/(d.std(ddof=1)/len(d)**.5) if d.std()>1e-12 else 0.
norm=lambda p:p/p.sum(1,keepdims=True); pool=lambda a,b,w:norm(np.clip(a,1e-6,1)**(1-w)*np.clip(b,1e-6,1)**w)
def load():
    if which=="eu":
        d=dict(np.load(f"{HERE}/eu_dev.npz")); f=np.load(f"{HERE}/eu_final.npz")
        for k in ("p","pp"): d[k]=np.where(np.isnan(d[k]),f[k],d[k])
        return d
    d=dict(np.load(f"{HERE}/no.npz")); d["proper"]=~d["obos"]; d["priced"]=~np.isnan(d["book"][:,0]); return d
d=load(); X,y,s,p=d["X"],d["y"],d["season"],d["p"]; names=list(d["names"])
# differences beside the two sides' own numbers
pairs=[(names.index(n),names.index(n[:-2]+"_a")) for n in names if n.endswith("_h") and n[:-2]+"_a" in names]; X=np.column_stack([X]+[X[:,i]-X[:,j] for i,j in pairs])
have=~np.isnan(p[:,0]); logp=np.log(np.clip(np.where(have[:,None],p,1/3),1e-6,1))
base=dict(objective="multiclass",num_class=3,verbose=-1,num_threads=4,seed=1,deterministic=True,learning_rate=.02,num_leaves=8,min_data_in_leaf=60,feature_fraction=.4,bagging_fraction=.7,bagging_freq=1,lambda_l2=20.)
def fit(tr,te):
    if kind in("gbm","fix"):
        q=dict(base); n=300 if kind=="gbm" else 60
        if kind=="fix": tr=tr&have; q|=dict(num_leaves=4,min_data_in_leaf=150,lambda_l2=100.)
        D=lgb.Dataset(X[tr],y[tr],init_score=logp[tr].T.ravel() if kind=="fix" else None,params=dict(verbose=-1)); m=lgb.train(q,D,n); r=m.predict(X[te],raw_score=True)
        if kind=="fix": r=r+logp[te]
        r=np.exp(r-r.max(1,keepdims=True)); return norm(r)
    if kind.startswith("xgb"):
        import xgboost as xgb
        depth,rounds,child={"xgb2":(2,300,20),"xgb3":(3,200,40),"xgb5":(5,120,60),"xgbfix":(2,60,60)}[kind]
        if kind=="xgbfix": tr=tr&have
        D,E=xgb.DMatrix(X[tr],y[tr]),xgb.DMatrix(X[te])
        if kind=="xgbfix": D.set_base_margin(logp[tr]); E.set_base_margin(logp[te])
        return xgb.train(dict(objective="multi:softprob",num_class=3,eta=.03,max_depth=depth,min_child_weight=child,subsample=.7,colsample_bynode=.4,reg_lambda=20.,nthread=2,seed=1,verbosity=0),D,rounds).predict(E)
    if kind.startswith("rf"):
        from sklearn.impute import SimpleImputer; from sklearn.pipeline import make_pipeline; from sklearn.ensemble import RandomForestClassifier
        leaf=int(kind[2:]); m=make_pipeline(SimpleImputer(),RandomForestClassifier(500,min_samples_leaf=leaf,max_features=.2,max_samples=.6,n_jobs=2,random_state=1)); m.fit(X[tr],y[tr]); return m.predict_proba(X[te])
    from sklearn.impute import SimpleImputer; from sklearn.pipeline import make_pipeline; from sklearn.preprocessing import StandardScaler
    from sklearn.ensemble import ExtraTreesClassifier; from sklearn.linear_model import LogisticRegression; from sklearn.neural_network import MLPClassifier
    if kind=="trees": m=make_pipeline(SimpleImputer(),ExtraTreesClassifier(600,min_samples_leaf=25,max_features=.3,n_jobs=4,random_state=1))
    if kind=="logit": m=make_pipeline(SimpleImputer(),StandardScaler(),LogisticRegression(C=.003,max_iter=500))
    if kind=="mlp":
        from sklearn.ensemble import BaggingClassifier
        m=make_pipeline(SimpleImputer(),StandardScaler(),BaggingClassifier(MLPClassifier((32,),alpha=30.,learning_rate_init=.002,max_iter=60,early_stopping=True,validation_fraction=.15),12,n_jobs=4,random_state=1))
    m.fit(X[tr],y[tr]); return m.predict_proba(X[te])
q=np.full_like(p,np.nan); tests=range(2020 if kind in("fix","xgbfix") and which=="eu" else 2018,2027 if final else 2025)
for t in tests:
    te=s==t; tr=(s<t); q[te]=fit(tr,te)
np.savez(f"{HERE}/pred_{which}_{kind}{'_final' if final else ''}.npz",q=q)
def blendw():
    """each season with the weight that did best on the seasons before it"""
    out=np.full_like(p,np.nan); W=np.arange(0,1.01,.05); got={}
    for t in tests:
        k=(s<t)&~np.isnan(q[:,0])&have; w=0. if k.sum()<500 else W[np.argmin([ll(pool(p[k],q[k],w),y[k]).mean() for w in W])]; out[s==t]=pool(p[s==t],q[s==t],w); got[t]=round(float(w),2)
    return out,got
bl,ws=blendw(); done=~np.isnan(q[:,0])&have&(s>=2025 if final else s<2025)
print(f"== {which} {kind} weights {ws}")
for label,k in (("all",done),("Eliteserien" if which=="no" else "proper",done&d["proper"]),("OBOS" if which=="no" else "qualifying",done&~d["proper"])):
    a=ll(p[k],y[k]); f=lambda z:"%+.4f (t %+.1f)"%((ll(z[k],y[k])-a).mean(),T(ll(z[k],y[k])-a))
    print(f"  {label:11s} n {k.sum()} now {a.mean():.4f} | alone {f(q)} | 25 % {f(pool(p,q,.25))} | 50 % {f(pool(p,q,.5))} | weight from the past {f(bl)}")
