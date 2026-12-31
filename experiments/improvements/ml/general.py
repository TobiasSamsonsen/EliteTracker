"""Other kinds of general models on every league, plain and with the matches of the target weighing 6 times as much. args: kind seed target from"""
import warnings; warnings.filterwarnings("ignore")
import sys,os,math; import numpy as np, xgboost as xgb
H=os.path.join("data","raw","ml"); tag,seed,target,src=sys.argv[1],int(sys.argv[2]),sys.argv[3],sys.argv[4]; YEARS=eval(os.environ.get("YEARS","range(2022,2027)"))
d=np.load(f"{H}/all2.npz"); o=np.argsort(d["day"],kind="stable"); h,a,day,sea,hg,ag,xg,euro,prop,neu,ids=(d[k][o] for k in("h","a","day","season","hg","ag","xg","euro","proper","neutral","id")); nat=d["nat"]; n=len(h); hx=~np.isnan(xg[:,0]); y=np.where(hg>ag,0,np.where(hg==ag,1,2)); base=np.zeros(nat.max()+1); el={}; st={}; F=np.zeros((n,30)); i=0; nan=[np.nan]*9+[0,0,np.nan]
while i<n:
    j=i
    while j<n and day[j]==day[i]: j+=1
    for k in range(i,j):
        v=[]
        for c in(h[k],a[k]): s=st.get(c,nan); v+=[el.get(c,0.)+base[nat[c]],*s[:9],math.log1p(s[9]),math.log1p(s[10]),min(40,day[k]-s[11]) if s[9] else np.nan]
        F[k,:26]=v; F[k,26:]=[euro[k],prop[k],0 if neu[k] else 1,v[0]-v[13]]
    for k in range(i,j):
        gap=el.get(h[k],0.)+base[nat[h[k]]]-el.get(a[k],0.)-base[nat[a[k]]]+(0 if neu[k] else .35); mar=(hg[k]-ag[k]) if not hx[k] else .4*(hg[k]-ag[k])+.6*(xg[k,0]-xg[k,1]); err=max(-3,min(3,mar))-2.7*math.sinh(gap/2)
        for c,z,gf,ga,xf,xa in((h[k],1,hg[k],ag[k],xg[k,0],xg[k,1]),(a[k],-1,ag[k],hg[k],xg[k,1],xg[k,0])):
            s=list(st.get(c,nan)); new=[gf-ga,gf,ga,gf-ga,xf,xa,xf-xa,gf-xf,z*err]; r=(.2,.06,.06,.04,.08,.08,.2,.04,.15)
            for q in range(9):
                if not np.isnan(new[q]): s[q]=new[q] if np.isnan(s[q]) else (1-r[q])*s[q]+r[q]*new[q]
            s[9]+=1; s[10]+=euro[k]; s[11]=day[k]; st[c]=s; el[c]=el.get(c,0.)+.035*z*err
            if euro[k]: base[nat[c]]+=.012*z*err
    i=j
F=np.column_stack([F,F[:,1:10]-F[:,14:23]]); no=np.load(f"{H}/no.npz"); ob=set(no["id"][no["obos"]].tolist()); nor=~euro&np.isin(ids,no["id"]); isob=np.array([i in ob for i in ids.tolist()]); Q={}
kind=tag; RICH=os.environ.get("RICH","")
if RICH:
    z=np.load(f"{H}/rich.npz"); r=z["F"][o].astype(float); m=list(z["names"]); c=lambda q:r[:,m.index(q)]; assert (z["id"][o]==ids).all()
    if RICH=="days": keep=[i for i,q in enumerate(m) if q not in("regular","players")]; r=r[:,keep]; m=[m[i] for i in keep]        # what is known days ahead
    ex=[c(q+"_h")-c(q+"_a") for q in("ppg","gd","pos","last","busy")]; full=np.column_stack([F,r]+ex); small=np.column_stack([c("gap")/np.sqrt(1+np.nan_to_num(c("var"),nan=.1)),c("value_diff"),c("league_home"),c("league_goals"),F[:,26],F[:,27],F[:,28],F[:,30],F[:,34],F[:,36],c("ppg_h")-c("ppg_a")]+[c(q) for q in("regular","players") if q in m]); F=small if kind.startswith("few") else full; tag=tag+"_"+RICH
def put(l,k,p): Q.setdefault(l,np.full((n,3),np.nan))[k]=p
from sklearn.impute import SimpleImputer; from sklearn.pipeline import make_pipeline; from sklearn.preprocessing import StandardScaler,SplineTransformer,PolynomialFeatures; from sklearn.linear_model import LogisticRegression,PoissonRegressor; from sklearn.ensemble import RandomForestClassifier,ExtraTreesClassifier; from sklearn.neighbors import KNeighborsClassifier; from sklearn.kernel_approximation import Nystroem
def grid(a,b):
    k=np.arange(11); f=np.array([math.factorial(i) for i in k],float); A=np.exp(-a[:,None])*a[:,None]**k/f; B=np.exp(-b[:,None])*b[:,None]**k/f; cb,ca=np.cumsum(B,1),np.cumsum(A,1); p=np.stack([(A[:,1:]*cb[:,:-1]).sum(1),(A*B).sum(1),(B[:,1:]*ca[:,:-1]).sum(1)],1); return p/p.sum(1,keepdims=True)
def mlp(X,yy,w,Z):
    import torch,torch.nn as nn,torch.nn.functional as FF
    torch.manual_seed(seed); dv="cuda"; X,Z=(torch.tensor(v,dtype=torch.float32,device=dv).clamp(-5,5) for v in(X,Z)); yy=torch.tensor(yy,device=dv); w=torch.tensor(w,dtype=torch.float32,device=dv); M,D,K=16,X.shape[1],48      # 16 networks at once
    P=[nn.Parameter(torch.randn(M,D,K,device=dv)/D**.5),nn.Parameter(torch.zeros(M,1,K,device=dv)),nn.Parameter(torch.zeros(M,K,3,device=dv)),nn.Parameter(torch.zeros(M,1,3,device=dv)),nn.Parameter(torch.zeros(M,D,3,device=dv))]; opt=torch.optim.AdamW(P,lr=2e-3,weight_decay=.1); f=lambda x,dr:torch.bmm(FF.dropout(FF.silu(torch.bmm(FF.dropout(x,.1 if dr else 0),P[0])+P[1]),.3 if dr else 0),P[2])+P[3]+torch.bmm(x,P[4])
    steps=6*len(X)//512
    for st in range(steps):
        for q in opt.param_groups: q["lr"]=2e-3*(1-st/steps)
        b=torch.randint(len(X),(M,512),device=dv); lo=f(X[b],True); l=(FF.cross_entropy(lo.reshape(-1,3),yy[b].reshape(-1),reduction="none")*w[b].reshape(-1)).sum()/w[b].sum()*M; opt.zero_grad(); l.backward(); opt.step()
    with torch.no_grad(): return torch.softmax(torch.log_softmax(f(Z.expand(M,-1,-1),False),-1).mean(0),-1).cpu().numpy()
def fit(X,k,w,Z):
    global kind
    if kind in("few","fewgoals","fewmlp"): was=kind; kind={"few":"linear","fewgoals":"poisson","fewmlp":"mlp"}[kind]; q=fit(X,k,w,Z); kind=was; return q
    yy=y[k]; lin=lambda *s:make_pipeline(SimpleImputer(),StandardScaler(),*s)
    if kind=="lgbm":
        import lightgbm as lgb; return lgb.train(dict(objective="multiclass",num_class=3,verbose=-1,num_threads=4,seed=seed,learning_rate=.03,num_leaves=12,min_data_in_leaf=150,feature_fraction=.4,bagging_fraction=.7,bagging_freq=1,lambda_l2=30.),lgb.Dataset(X,yy,weight=w,params=dict(verbose=-1)),200).predict(Z)
    if kind=="catboost":
        from catboost import CatBoostClassifier; return CatBoostClassifier(iterations=400,learning_rate=.04,depth=5,l2_leaf_reg=30,random_seed=seed,verbose=0,task_type="GPU",loss_function="MultiClass").fit(X,yy,sample_weight=w).predict_proba(Z)
    if kind in("forest","extra"):
        m=make_pipeline(SimpleImputer(),(RandomForestClassifier if kind=="forest" else ExtraTreesClassifier)(400,min_samples_leaf=50,max_features=.3,n_jobs=5,random_state=seed)); m.fit(X,yy,**{m.steps[-1][0]+"__sample_weight":w}); return m.predict_proba(Z)
    if kind=="poisson":
        i1=lin().fit(X); A,B=i1.transform(X),i1.transform(Z); r=[PoissonRegressor(alpha=.05,max_iter=300).fit(A,t[k].clip(max=6),sample_weight=w).predict(B) for t in(hg,ag)]; return grid(*r)
    if kind=="mlp":
        i1=lin().fit(X); return mlp(i1.transform(X),yy,w,i1.transform(Z))
    m={"linear":lambda:lin(LogisticRegression(C=.01,max_iter=400)),"curves":lambda:lin(SplineTransformer(4,extrapolation="linear"),LogisticRegression(C=.003,max_iter=400)),"pairs":lambda:lin(PolynomialFeatures(2,include_bias=False),StandardScaler(),LogisticRegression(C=.0003,max_iter=300)),
       "kernel":lambda:lin(Nystroem(gamma=.004,n_components=500,random_state=seed),LogisticRegression(C=.1,max_iter=400)),"neighbours":lambda:lin(KNeighborsClassifier(400,weights="distance",n_jobs=5))}[kind]()
    if kind=="neighbours": m.fit(X,yy)
    else: m.fit(X,yy,**{m.steps[-1][0]+"__sample_weight":w})
    return m.predict_proba(Z)
for T in YEARS:
    t=np.flatnonzero((nor if target=="no" else euro)&(sea==T)); b=day<day[t].min(); g=np.flatnonzero(b&(hx if src=="xg" else sea>=2015)); mine=(nor if target=="no" else euro)[g]
    # what the features say about the mean season is the same for all, so nothing of the test season is used
    put("general",t,fit(F[g],g,np.ones(len(g)),F[t]))
    if kind!="neighbours": put("tuned",t,fit(F[g],g,np.where(mine,6.,1.),F[t]))
np.savez(f"{H}/gen_{tag}_{target}_{src}_{seed}.npz",id=ids,**Q)
