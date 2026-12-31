"""What the current models know, for every match of every league, as it stood before kick-off -> data/raw/ml/rich.npz"""
import sys,json,os,math,datetime as dt; from collections import defaultdict,Counter; import numpy as np
sys.path.insert(0,'experiments/improvements'); H=os.path.join('data','raw','ml'); import europe_level as lv, europe_state as st
src=open('experiments/improvements/europe_level.py',encoding='utf-8').read(); a=src.index('def usual_starters'); b=src.index('def beyond'); part=src[a:b].replace('if m["comp"] and None not in share','if None not in share').replace('        if m["comp"]:\n            ask','        if True:\n            ask'); assert part.count('if True:')==1; ns=dict(vars(lv)); exec(part,ns)
M,coef,country=st.load(); ids,raw=lv.our_ids(M); xg=lv.league_xg(M,ids,raw); L=json.load(open('data/raw/europe_lineups.json',encoding='utf-8')); el={ids[p]:v for p,v in L.items() if v and p in ids}
import time; T0=time.time(); say=lambda s:print(s,round(time.time()-T0),"s",flush=True)
for f in ("lineups","lineups_archive"):          # Eliteserien's, from the site's own files
    for i,v in json.load(open(f"data/{f}.json",encoding="utf-8"))["matches"].items():
        el[i]=[[[q[0],q[2]] for q in v[s]["starters"]] for s in("home","away")]+[[q[0] for q in v[s].get("subs",[])] for s in("home","away")]
        if len(el[i][0])!=11 or len(el[i][1])!=11: del el[i]
told=[]; known=st.home(M,xg=xg,told=told); S=st.run(M,coef,country,known); A=dict(np.load(os.path.join(H,'all2.npz'))); N0=dict(np.load(os.path.join(H,'no.npz'))); day0=dt.date(2014,1,1).toordinal(); club=N0["club"]
# both Norwegian divisions in one filter: OBOS-ligaen's clubs on the same scale as every other league's
both=[dict(id=str(N0["id"][i]),utc=dt.date.fromordinal(day0+int(N0["day"][i])).isoformat()+"T12:00:00Z",h=str(club[N0["h"][i]]),a=str(club[N0["a"][i]]),hg=int(N0["hg"][i]),ag=int(N0["ag"][i]),comp=None,season=int(N0["season"][i]),country="NO2") for i in range(len(N0["id"]))]
nxg={str(i):tuple(x) for i,x in zip(N0["id"],N0["xg"]) if not np.isnan(x[0])}; told2=[]; st.home(both,xg=nxg,told=told2); own2={m["id"]:(g,v) for m,g,v in told2}; obs=set(N0["id"][N0["obos"]].tolist())
gap=own2|{m["id"]:(g,v) for m,g,v in told}; gap|={i:(m,v) for i,m,v in zip(S["id"].tolist(),S["m"],S["v"])}; tempo=st.tempo(M,country,dict(zip(S["id"],S["m"])),xg=xg)
say("ratings"); reg=ns["usual_starters"](M,el); ply=ns["player_ratings"](M,el,xg,country); say("line-ups"); vals=json.load(open(os.path.join(H,'vals_all.json')))
d=dict(np.load(os.path.join(H,'all2.npz'))); no=np.load(os.path.join(H,'no.npz')); nn=list(no["names"]); nv={i:(x[nn.index("val_h")],x[nn.index("val_a")]) for i,x in zip(no["id"].tolist(),no["X"])}; ngap={i:x[nn.index("gap")]/400*1.6 for i,x in zip(no["id"].tolist(),no["X"])}; ob=set(no["id"][no["obos"]].tolist())
o=np.argsort(d["day"],kind="stable"); idl=d["id"].tolist(); F=np.full((len(idl),24),np.nan); lastv=defaultdict(dict); table={}; prev={}; days=defaultdict(list); abroad={}; homeadv=defaultdict(lambda:.35); goals=defaultdict(lambda:1.35)
i=0; D=d["day"]; 
def key(k): return ("E",0) if d["euro"][k] else (int(d["nat"][d["h"][k]]), idl[k] in ob)
while i<len(o):
    j=i
    while j<len(o) and D[o[j]]==D[o[i]]: j+=1
    for k in o[i:j]:
        m=idl[k]; h,a=int(d["h"][k]),int(d["a"][k]); lg=key(k); s=int(d["season"][k]); g=gap.get(m,(np.nan,np.nan)); f=[g[0],g[1],tempo.get(m,np.nan),reg.get(m,np.nan),ply.get(m,np.nan)]
        v=vals.get(m) or (None,None); v=v if None not in v else nv.get(m,(np.nan,np.nan)); mean=[x for x in lastv[lg].values()]; f+=[v[0]-v[1],(v[0]+v[1])/2-(np.mean(mean) if len(mean)>8 else np.nan)]
        t=table.get((lg,s),{}); ppg=lambda c:(t[c][0]+4)/(t[c][2]+3) if c in t else np.nan; gd=lambda c:t[c][1]/(t[c][2]+3) if c in t else np.nan
        pos=lambda c:(sum(x[0]/max(x[2],1)>t[c][0]/max(t[c][2],1) for x in t.values())/max(len(t),1)) if c in t and len(t)>5 else np.nan; old=lambda c: prev.get((lg,s-1),{}).get(c,np.nan)
        if lg[0]=="E": f+=[np.nan]*10
        else: f+=[ppg(h),ppg(a),gd(h),gd(a),pos(h),pos(a),old(h),old(a),float((lg,s-1) in prev and np.isnan(old(h))),float((lg,s-1) in prev and np.isnan(old(a)))]
        f+=[t[h][2] if h in t else 0]+[sum(1 for x in days[c] if D[k]-x<=14) for c in(h,a)]+[float(D[k]-abroad.get(c,-99)<=4) for c in(h,a)]+[homeadv[lg],goals[lg]]; F[k]=f
    for k in o[i:j]:
        m=idl[k]; h,a=int(d["h"][k]),int(d["a"][k]); lg=key(k); s=int(d["season"][k]); x,y=int(d["hg"][k]),int(d["ag"][k]); v=vals.get(m) or (None,None); v=v if None not in v else nv.get(m,(None,None))
        for c,w in((h,v[0]),(a,v[1])):
            if w is not None: lastv[lg][c]=w
            days[c]=days[c][-6:]+[D[k]]
            if d["euro"][k]: abroad[c]=D[k]
        if (lg,s) not in table:
            table[lg,s]={}
            if (lg,s-1) in table: r=sorted(table[lg,s-1].items(),key=lambda q:(-q[1][0]/q[1][2],-q[1][1])); prev[lg,s-1]={c:z/max(1,len(r)-1) for z,(c,_) in enumerate(r)}
        for c,p,q in((h,x,y),(a,y,x)): u=table[lg,s].setdefault(c,[0,0,0]); u[0]+=3*(p>q)+(p==q); u[1]+=p-q; u[2]+=1
        if not d["neutral"][k]: homeadv[lg]+=.004*((x-y)-homeadv[lg])
        goals[lg]+=.004*((x+y)/2-goals[lg])
    i=j
say("rows"); names="gap var tempo regular players value_diff value_level ppg_h ppg_a gd_h gd_a pos_h pos_a last_h last_a new_h new_a played busy_h busy_a euro_h euro_a league_home league_goals".split(); np.savez_compressed(os.path.join(H,"rich.npz"),F=F,names=np.array(names),id=d["id"])
hx=~np.isnan(d["xg"][:,0]); nor=np.isin(d["id"],no["id"]); isob=np.array([q in ob for q in idl]); R=F[:,0]; print("spread of the ratings: OBOS",np.nanstd(R[isob]).round(3),"Eliteserien",np.nanstd(R[nor&~isob]).round(3),"all",np.nanstd(R).round(3)); y=np.sign(d["hg"].astype(int)-d["ag"]); print("known in xG matches / Eliteserien xG / OBOS 2023+; correlation with the result")
for z,nme in enumerate(names): u=F[:,z]; k=~np.isnan(u)&hx; print(f"{nme:12s} {(~np.isnan(u[hx])).mean():.2f} {(~np.isnan(u[hx&nor&~isob])).mean():.2f} {(~np.isnan(u[hx&isob])).mean():.2f}  {np.corrcoef(u[k],y[k])[0,1]:+.3f}")
