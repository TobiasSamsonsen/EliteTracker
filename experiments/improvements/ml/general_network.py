"""A general model from every league with xG, then fine-tuned on Norway or on the European matches. args: tag seed dim layers epochs target(no|eu) from(xg|all). A transformer on the graphics card: each club's last 24 matches (goals, xG, opponent, place, days ago) -> the match. args: tag seed dim layers epochs more first last [since]"""
import sys,os,time,math; import numpy as np, torch, torch.nn as nn, torch.nn.functional as F
H=os.path.join("data","raw","ml"); tag=sys.argv[1]; seed,DIM,LAY,EP=map(int,sys.argv[2:6]); target,src=sys.argv[6:8]; YEARS=eval(os.environ.get("YEARS","range(2022,2027)")); NS=24; dev="cuda"; torch.manual_seed(seed)
d=np.load(f"{H}/all2.npz"); o=np.argsort(d["day"],kind="stable"); g=lambda k:d[k][o]; h,a,day,sea,hg,ag,xg,euro,prop,neu=(g(k) for k in("h","a","day","season","hg","ag","xg","euro","proper","neutral")); nat=d["nat"]; n=len(h); N=int(nat.max())+1; hx=~np.isnan(xg[:,0]); X=np.nan_to_num(xg); y=np.where(hg>ag,0,np.where(hg==ag,1,2))
# a plain Elo, every club in one list, as the yardstick for who each opponent was; as it stood before the match
base=np.zeros(N); el={}; E=np.zeros((n,2)); past={}; idx=np.full((n,2,NS),-1); side=np.zeros((n,2,NS),bool); i=0
while i<n:
    j=i
    while j<n and day[j]==day[i]: j+=1
    for k in range(i,j):
        for q,c in enumerate((h[k],a[k])):
            E[k,q]=el.get(c,0.)+(base[nat[c]]); r=past.get(c,[])[-NS:]
            for z,(m,w) in enumerate(reversed(r)): idx[k,q,z]=m; side[k,q,z]=w
    for k in range(i,j):
        gap=E[k,0]-E[k,1]+(0 if neu[k] else .35); mar=(hg[k]-ag[k]) if not hx[k] else .4*(hg[k]-ag[k])+.6*(X[k,0]-X[k,1]); err=max(-3,min(3,mar))-1.35*2*math.sinh(gap/2)
        for c,s in((h[k],1),(a[k],-1)):
            el[c]=el.get(c,0.)+.035*s*err; past.setdefault(c,[]).append((k,s==1))
            if euro[k]: base[nat[c]]+=.012*s*err
    i=j
t=lambda v,ty=torch.float32:torch.tensor(np.asarray(v),dtype=ty,device=dev); L=torch.long
idx,side,yy,E_,dayT=t(idx,L),t(side),t(y,L),t(E),t(day); goals=t(np.stack([hg,ag],1)).clamp(max=6); Xx=t(X).clamp(max=5); hxT,eu,pr,ground,seaT=t(hx),t(euro),t(prop),t(np.where(neu,0,1)),t(sea); nh,na=t(nat[h],L),t(nat[a],L)
z=np.load(f"{H}/rich.npz"); r=z["F"][o].astype(float); nm_=list(z["names"]); c=lambda q:r[:,nm_.index(q)]; days=os.environ.get("RICH")=="days"
anti=np.stack([c("gap"),c("value_diff"),c("regular")*3*(not days),c("players")*2*(not days),c("ppg_h")-c("ppg_a"),c("gd_h")-c("gd_a"),(c("last_a")-c("last_h"))*2,c("new_a")-c("new_h"),(c("busy_h")-c("busy_a"))/2,c("euro_h")-c("euro_a")],1); sym=np.stack([c("var")*2,c("played")/20,c("league_home")*2,c("league_goals")-1.3,c("value_level")/2],1); miss=np.isnan(anti[:,1:4]).astype(float)
anti,sym=t(np.nan_to_num(anti)).clamp(-4,4),t(np.nan_to_num(np.column_stack([sym,miss]))).clamp(-4,4); GAP=anti[:,0]
def tokens(b):
    m=idx[b]; w=side[b][...,None]; ok=m>=0; m=m.clamp(min=0); G=goals[m]; x=Xx[m]; e=E_[m]; pick=lambda v:torch.where(w>0,v,v.flip(-1)); G,x,e=pick(G),pick(x),pick(e); ago=(dayT[b][:,None,None]-dayT[m])/365
    f=torch.cat([G/2,(G[...,:1]-G[...,1:])/2,x*hxT[m][...,None]/1.5,((x[...,:1]-x[...,1:])*hxT[m][...,None])/1.5,hxT[m][...,None],e,(e[...,:1]-e[...,1:]),w*2-1,(1-ground[m])[...,None],eu[m][...,None],pr[m][...,None],ago[...,None],torch.log1p(ago*20)[...,None],(seaT[b][:,None,None]==seaT[m]).float()[...,None]],-1); return f,ok
class Net(nn.Module):
    def __init__(s):
        super().__init__(); s.inp=nn.Linear(17,DIM); s.cls=nn.Parameter(torch.zeros(DIM)); s.nat=nn.Embedding(N,DIM); nn.init.normal_(s.nat.weight,std=.05); s.ctx=nn.Linear(5+18,DIM); s.lin=nn.Linear(10,1,bias=False); nn.init.zeros_(s.lin.weight)
        s.enc=nn.TransformerEncoder(nn.TransformerEncoderLayer(DIM,4,2*DIM,.15,batch_first=True,norm_first=True,activation="gelu"),LAY,enable_nested_tensor=False); s.out=nn.Sequential(nn.LayerNorm(2*DIM),nn.Linear(2*DIM,DIM),nn.GELU(),nn.Dropout(.2),nn.Linear(DIM,3)); s.d0=nn.Parameter(torch.zeros(1)); s.w=nn.Parameter(torch.tensor([1.,0.]))
    def forward(s,b):
        f,ok=tokens(b); B=len(b); me=torch.stack([nh[b],na[b]],1); e=E_[b]; gr=torch.stack([ground[b],-ground[b]],1); c=torch.cat([torch.stack([gr,eu[b][:,None].expand(-1,2),pr[b][:,None].expand(-1,2),e,e.flip(1)],-1),torch.stack([anti[b],-anti[b]],1),sym[b][:,None].expand(-1,2,-1)],-1)
        head=s.cls+s.nat(me)+s.ctx(c); z=torch.cat([head[:,:,None],s.inp(f)],2).reshape(2*B,NS+1,DIM); mask=torch.cat([torch.zeros(2*B,1,dtype=torch.bool,device=dev),~ok.reshape(2*B,NS)],1); v=s.enc(z,src_key_padding_mask=mask)[:,0].reshape(B,2,DIM)
        p=s.out(torch.cat([v[:,0],v[:,1]],1)); q=s.out(torch.cat([v[:,1],v[:,0]],1)); gap=GAP[b]+s.lin(anti[b])[:,0]
        return torch.stack([p[:,0]+s.w[0]*gap*.55,s.d0+p[:,1]+q[:,1]-.12*gap*gap,q[:,0]-s.w[0]*gap*.55],1),torch.stack([p[:,2]+gap*.4+.3,q[:,2]-gap*.4+.3],1).clamp(-3,2)
no=np.load(f"{H}/no.npz"); ob=set(no["id"][no["obos"]].tolist()); ids=d["id"][o]; nor=~euro&np.isin(ids,no["id"]); isob=np.array([i in ob for i in ids.tolist()]); eli=nor&~isob
W=torch.where(eu>0,2.,1.); Q={}; t0=time.time(); ll=lambda p,q:-np.log(p[np.arange(len(q)),q]).mean()
def train(net,rows,epochs,lr,bs):
    params=[q for q in net.parameters()]; opt=torch.optim.AdamW(params,lr=lr,weight_decay=.05); tr=t(rows,L); steps=epochs*math.ceil(len(tr)/bs); st=0; net.train()
    for ep in range(epochs):
        for b in tr[torch.randperm(len(tr),device=dev)].split(bs):
            for q in opt.param_groups: q["lr"]=lr*min(1,(st+1)/40)*(.5*(1+math.cos(math.pi*st/steps))+.02)
            with torch.autocast("cuda",dtype=torch.bfloat16): lo,ra=net(b)
            lo,ra=lo.float(),ra.float(); w=W[b]; loss=(w*(F.cross_entropy(lo,yy[b],reduction="none")+.2*(ra.exp()-goals[b]*ra).sum(1)+.3*(ra.exp()-Xx[b]*ra).sum(1)*hxT[b])).sum()/w.sum(); opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(params,1.); opt.step(); st+=1
def put(name,net,k):
    net.eval()
    with torch.no_grad(): Q.setdefault(name,np.full((n,3),np.nan))[k]=torch.cat([torch.softmax(net(b)[0].float(),1) for b in t(k,L).split(4096)]).cpu().numpy()
import copy
for T in YEARS:
    test=np.flatnonzero((nor if target=="no" else euro)&(sea==T)); cut=day[test].min(); before=day<cut
    general=np.flatnonzero(before&(hx if src=="xg" else sea>=2015)); net=Net().to(dev); train(net,general,EP,1e-3,512 if src=="xg" else 1024); put("general",net,test)
    sets={"eliteserien":eli&hx,"norway":nor&hx,"norway, no xG too":nor} if target=="no" else {"european xG":euro&hx,"european all":euro}
    for name,m in sets.items():
        for lab,lr,ep in(("light",1e-4,5),("hard",3e-4,12)):
            c=copy.deepcopy(net); train(c,np.flatnonzero(m&before),ep,lr,128); put(f"{name}, {lab}",c,test)
    print(T,"general from",len(general),"|"," | ".join("%s %.4f"%(k,ll(v[test][eli[test]] if target=="no" else v[test],y[test][eli[test]] if target=="no" else y[test])) for k,v in Q.items()),"| %.0f s"%(time.time()-t0),flush=True)
np.savez(f"{H}/gen_{tag}_{target}_{src}_{seed}.npz",id=ids,**{k.replace(", ","__").replace(" ","_"):v for k,v in Q.items()})
