"""Which knowledge the trees use in qualifying: XGBoost without one group at a time, blended 35 %; and the smallest set that keeps the gain"""
import os,numpy as np,xgboost as xgb
HERE=os.path.join('data','raw','ml'); d=dict(np.load(f"{HERE}/eu_dev.npz")); X,y,s,p=d["X"],d["y"],d["season"],d["p"]; names=list(d["names"]); prop=d["proper"]
ll=lambda p,y:-np.log(np.clip(p[np.arange(len(y)),y],1e-6,1)); T=lambda v:v.mean()/(v.std(ddof=1)/len(v)**.5); pool=lambda a,b,w:(lambda q:q/q.sum(1,keepdims=True))(a**(1-w)*b**w)
def cols(ns): return np.column_stack([X[:,names.index(n)] for n in names if n in ns]+[X[:,names.index(n)]-X[:,names.index(n[:-2]+"_a")] for n in names if n in ns and n.endswith("_h")])
def run(ns,on=None):
    Z=cols(ns); q=np.full_like(p,np.nan)
    for t in range(2018,2025):
        tr=s<t
        if on is not None: tr&=on
        q[s==t]=xgb.train(dict(objective="multi:softprob",num_class=3,eta=.03,max_depth=3,min_child_weight=40,subsample=.7,colsample_bynode=.4,reg_lambda=20.,nthread=10,seed=1,verbosity=0),xgb.DMatrix(Z[tr],y[tr]),200).predict(xgb.DMatrix(Z[s==t]))
    return q
def say(l,q):
    out=[]
    for g in(~prop,prop):
        k=g&~np.isnan(q[:,0])&~np.isnan(p[:,0]); v=ll(pool(p[k],q[k],.35),y[k])-ll(p[k],y[k]); out.append("%+.4f (t %+.1f)"%(v.mean(),T(v)))
    print(f"{l:44s} qualifying {out[0]} | proper {out[1]}",flush=True)
full=set(names); sig=[n for n in names if n.startswith("sig_")]; two=lambda *b:{f"{n}_{z}" for n in b for z in "ha"}
say("everything",run(full)); say("everything, trained on qualifying alone",run(full,~prop))
for l,g in (("the current strengths",{"m","v"}|two("dev","eur","lev","base")),("the signals",set(sig)|two("dominance","value","europe")),("squad value",{"sig_value"}|two("value","worth")),("plain form",two("fast","slow","xgm","eform")),("goals",{"level"}|two("total")),("rest",two("rest")),("matches seen",two("cnt","ecnt")),("round, month, leg",{"comp","month","second","sig_lead","proper"})): say("without "+l,run(full-g))
core={"m","v","ground","level","proper"}|set(sig); say("only what the current model reads",run(core))
for l,g in (("+ matches seen",two("cnt","ecnt")),("+ rest",two("rest")),("+ squad value itself",two("worth")),("+ form",two("fast","slow","xgm","eform")),("+ parts of the strength",two("dev","eur","lev","base"))): say("  "+l,run(core|g))
# where the current model is off in qualifying
k=~prop&~np.isnan(p[:,0]); f=X[:,names.index("m")]
print("said/was home, draw, away by the gap (qualifying):"); e=np.quantile(f[k],[0,.1,.25,.5,.75,.9,1]); 
for a,b in zip(e,e[1:]):
    j=k&(f>=a)&(f<=b); print("  gap %.2f..%.2f n %d said %s was %s"%(a,b,j.sum(),p[j].mean(0).round(3),np.eye(3)[y[j]].mean(0).round(3)))
sec=X[:,names.index("second")]>0; lead=X[:,names.index("sig_lead")]
for l,j in (("first legs",k&~sec),("second legs, home behind 2+",k&sec&(lead<=-2)),("home behind 1",k&sec&(lead==-1)),("level",k&sec&(lead==0)),("home ahead 1",k&sec&(lead==1)),("home ahead 2+",k&sec&(lead>=2))): print("  %-28s n %d said %s was %s"%(l,j.sum(),p[j].mean(0).round(3),np.eye(3)[y[j]].mean(0).round(3)))
