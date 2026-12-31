"""A network that keeps its own numbers for every club and league, moved by each match, trained end to end on 114,000 matches in order. args: seed threads first_test last_test epochs more [dim]"""
import sys,os,time; import numpy as np, torch, torch.nn as nn, torch.nn.functional as F
HERE=os.path.join('data','raw','ml'); seed,thr,T0,T1,EP,MORE=map(int,sys.argv[1:7]); D=int(sys.argv[7]) if len(sys.argv)>7 else 24; NTEST=int(os.environ.get("LIMIT","0"))
TB=int(os.environ.get("TB","24")); LR=float(os.environ.get("LR","2e-3")); torch.set_num_threads(thr); torch.manual_seed(seed); d=np.load(f"{HERE}/all2.npz"); n=len(d["h"]); order=np.argsort(d["day"],kind="stable")
g=lambda k: d[k][order]; h,a,day,season,hg,ag,xg,euro,proper,neu=(g(k) for k in("h","a","day","season","hg","ag","xg","euro","proper","neutral")); nat=d["nat"]; C,N=len(nat),nat.max()+1
y=np.where(hg>ag,0,np.where(hg==ag,1,2)); hasx=~np.isnan(xg[:,0]); X=np.nan_to_num(xg)
# batches in order of time, cut where a club would come twice
B=[]; cur=[]; seen=set(); s0=season[0]
for i in range(n):
    if h[i] in seen or a[i] in seen or len(cur)>=400: B.append(np.array(cur)); cur,seen=[],set()
    cur.append(i); seen|={h[i],a[i]}
B.append(np.array(cur))
last={}; gap=np.zeros((n,2)); fresh=np.zeros((n,2)); new=np.zeros((n,2)); lsea={}
for i in range(n):
    for k,c in enumerate((h[i],a[i])):
        gap[i,k]=min(60,day[i]-last.get(c,day[i]-60))/30; fresh[i,k]=c not in last and day[i]>430; new[i,k]=lsea.get(c,-1)!=season[i]; last[c]=day[i]; lsea[c]=season[i]
f=lambda v:torch.tensor(np.asarray(v),dtype=torch.float32); L=lambda v:torch.tensor(np.asarray(v),dtype=torch.long)
ctx=f(np.stack([euro,proper],1)); G=f(np.where(neu,0,1.)); th,ta,ty=L(h),L(a),L(y); tnat=L(nat); goals=f(np.stack([hg,ag],1)).clamp(max=6); TX=f(X).clamp(max=5); HX=f(hasx); E=f(euro); gp,fr,nw=f(gap),f(fresh),f(new)
class Net(nn.Module):
    """K attack and K defence numbers a club, each kind with its own memory; leagues with an attack and a defence level; a small network sets how far a match moves them"""
    def __init__(s):
        super().__init__(); K=s.K=3; z=lambda *q:nn.Parameter(torch.tensor(q,dtype=torch.float32))
        s.step_=z(-4.6,-3.5,-2.4); s.keep=nn.Parameter(torch.tensor([3.,1.5,0.])); s.late=nn.Parameter(torch.tensor([-.12]*2+[0.]*4).reshape(2,3)*1.); s.mixE=nn.Parameter(torch.ones(2,K)*.9); s.eu=nn.Parameter(torch.tensor(-3.3)); s.eukeep=nn.Parameter(torch.tensor(1.2))
        s.lev=nn.Parameter(torch.zeros(N,2)); s.base=nn.Parameter(torch.full((N,),.25)); s.home=nn.Parameter(torch.full((N,),.12)); s.hE=z(.12); s.bE=z(.3,.3); s.lstep=z(-4.5); s.wx=z(0.)
        s.m=nn.Sequential(nn.Linear(11,16),nn.Tanh(),nn.Linear(16,K+2)); nn.init.zeros_(s.m[2].weight); nn.init.zeros_(s.m[2].bias); s.o=z(1.2,-.1,-.25,-.15,.0); s.r=nn.Sequential(nn.Linear(12,16),nn.Tanh(),nn.Linear(16,2)); nn.init.zeros_(s.r[2].weight); nn.init.zeros_(s.r[2].bias)
    def start(s): return torch.zeros(C,2*s.K+3), s.lev*1.0, None      # attack, defence, extra in Europe (2), matches seen
    def step(s,S,Nn,b):
        K=s.K; i,j=th[b],ta[b]; e=E[b]; pre=[]
        for c,k in((i,0),(j,1)):
            v=S[c]; w=nw[b,k:k+1]; kp=torch.sigmoid(s.keep); kk=torch.cat([kp,kp,torch.sigmoid(s.eukeep).expand(2),torch.tensor([.6])]); v=v*(1-w+w*kk); v=v+fr[b,k:k+1]*torch.cat([s.late[0],s.late[1]*1.,torch.zeros(3)]); pre.append(v)
        def ad(v,c): return [torch.where(e>0,(v[:,q*K:q*K+K]*s.mixE[q]).sum(1)+v[:,2*K+q]+Nn[tnat[c],q],v[:,q*K:q*K+K].sum(1)) for q in(0,1)]
        A,B_=ad(pre[0],i),ad(pre[1],j); pr=ctx[b,1]; nt=tnat[i]; base=torch.where(e>0,s.bE[0]+(s.bE[1]-s.bE[0])*pr,s.base[nt]); hm=G[b]*torch.where(e>0,s.hE[0],s.home[nt])
        seen=[torch.log1p(v[:,-1])/3 for v in pre]
        lh,la=(base+hm+A[0]-B_[1]).clamp(-2.5,2),(base-hm+B_[0]-A[1]).clamp(-2.5,2)
        fx=torch.stack([lh-la,lh+la,(lh-la)**2,e,pr,seen[0],seen[1],pre[0][:,2]-pre[0][:,K+2]*-1,pre[1][:,2]-pre[1][:,K+2]*-1,gp[b,0],gp[b,1],G[b]],1); c=s.r(fx)*.3; g=lh-la+c[:,0]
        logit=torch.stack([s.o[0]*g+s.o[4]*G[b],s.o[1]+s.o[2]*(lh+la-.5)+s.o[3]*g*g*.3+c[:,1],-s.o[0]*g-s.o[4]*G[b]],1); rate=torch.stack([lh,la],1); r=rate.exp(); wx=torch.sigmoid(s.wx)*HX[b]; new=[]; nup=[]
        for k,(v,o) in enumerate(((pre[0],pre[1]),(pre[1],pre[0]))):
            sc=(goals[b,k].clamp(max=5)-r[:,k])*(1-wx)+(TX[b,k]-r[:,k])*wx; co=(goals[b,1-k].clamp(max=5)-r[:,1-k])*(1-wx)+(TX[b,1-k]-r[:,1-k])*wx
            q=s.m(torch.stack([seen[k],seen[1-k],nw[b,k],gp[b,k],e,pr,HX[b],rate[:,k],rate[:,1-k],G[b]*(1-2*k),fr[b,k]],1)); u=torch.exp(s.step_+q[:,:K].clamp(-3,3)); eu=e[:,None]*torch.exp(s.eu+q[:,K:K+1].clamp(-3,3))
            new.append(torch.cat([v[:,:K]+u*sc[:,None],v[:,K:2*K]-u*co[:,None],v[:,2*K:2*K+1]+eu*sc[:,None],v[:,2*K+1:2*K+2]-eu*co[:,None],v[:,-1:]+1],1)); nup.append(torch.stack([sc,-co],1)*torch.exp(s.lstep))
        S=S.index_copy(0,torch.cat([i,j]),torch.cat(new)); m=e>0
        if m.any(): Nn=Nn.index_add(0,torch.cat([tnat[i[m]],tnat[j[m]]]),torch.cat([nup[0][m],nup[1][m]]))
        return S,Nn,logit,rate
net=Net(); opt=torch.optim.AdamW(net.parameters(),lr=2e-3,weight_decay=float(os.environ.get("WD",".02"))); bs=[season[b].max() for b in B]; tb=[torch.tensor(b) for b in B]
W=torch.where(E>0,3.,1.)*torch.where(f(season)>=2016,1.,.3)
def epoch(upto,lr):
    net.train(); [q.__setitem__("lr",lr) for q in opt.param_groups]; S,Nn,_=net.start(); loss=0.; tot=[]; k=0
    for b,sb in zip(tb,bs):
        if sb>=upto: b=b[torch.tensor(season[b.numpy()]<upto)]
        if len(b)==0: continue
        S,Nn,lo,ra=net.step(S,Nn,b); w=W[b]; ce=F.cross_entropy(lo,ty[b],reduction="none"); po=(ra.exp()-goals[b]*ra).sum(1); px=((ra.exp()-TX[b]*ra).sum(1))*HX[b]
        loss=loss+(w*(ce+.25*po+.15*px)).sum()/150; tot.append(float(ce.detach().mean())); k+=1
        if k%TB==0:
            opt.zero_grad(); (loss/TB).backward(); nn.utils.clip_grad_norm_(net.parameters(),1.); opt.step(); S,Nn,loss=S.detach(),Nn.detach(),0.

    return np.mean(tot)
def predict(upto):
    net.eval(); out=np.full((n,3),np.nan)
    with torch.no_grad():
        S,Nn,_=net.start()
        for b,sb in zip(tb,bs):
            b=b[torch.tensor(season[b.numpy()]<=upto)]
            if len(b)==0: continue
            S,Nn,lo,ra=net.step(S,Nn,b); out[b.numpy()]=torch.softmax(lo,1).numpy()
    return out
Q=np.full((n,3),np.nan); ll=lambda p,q:-np.log(p[np.arange(len(q)),q]).mean(); t0=time.time()
for t in range(T0,T1+1):
    K=EP if t==T0 else MORE
    for e in range(K): tr=epoch(t,(LR if t==T0 else LR*.35)*(.5*(1+np.cos(np.pi*e/K))+.03))
    p=predict(t); k=season==t; Q[k]=p[k]
    print(t,"train %.4f | league n %d %.4f | qualifying %.4f | proper %.4f | %.0f s"%(tr,(k&~euro).sum(),ll(p[k&~euro],y[k&~euro]),ll(p[k&euro&~proper],y[k&euro&~proper]),ll(p[k&proper],y[k&proper]),time.time()-t0),flush=True)
np.savez(f"{HERE}/net2_{os.environ.get("TAG","x")}_{seed}_{T0}.npz",q=Q,id=d["id"][order])
