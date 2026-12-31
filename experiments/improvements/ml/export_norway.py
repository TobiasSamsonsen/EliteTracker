"""Everything known before each Norwegian match and v9.1's walk-forward odds -> ml/no.npz"""
import os,json,datetime as dt; from pathlib import Path
import numpy as np
from elitetracker.model import benchmark
from elitetracker.model.probabilities import AWAY_WIN,DRAW,HOME_WIN
from elitetracker.research import load_slices,market_values,playoff_played,prediction_shifts,red_table,seed_ratings,shipped_cards,shot_table,threat_table
HERE=os.path.join('data','raw','ml'); SIDES=(HOME_WIN,DRAW,AWAY_WIN)
sl=load_slices(); seeds={t:s.rating for t,s in seed_ratings().items()}; G={}; shots=shot_table(); vals=market_values(); shifts=prediction_shifts()
first=min(s.season for s in sl)
elo,card=shipped_cards(sl,seeds,score_from_season=first,shots=shots,values=vals,stakes=shifts,playoffs=playoff_played(),reds=red_table(),threat=threat_table(),goals=G)
prices=benchmark.load_norsk_tipping()|{m:tuple(p) for m,p in json.loads(Path("data/raw/odds_nt.json").read_text(encoding="utf-8"))["odds"].items()}
rows=sorted(((m,s.league,s.season) for s in sl for m in s.matches if m.played and m.match_id in card.predictions),key=lambda r:(r[0].date,r[0].match_id))
from elitetracker.normalize.surfaces import is_grass
fast,slow,xgm,tot,last,hmg,nth={},{},{},{},{},{},{}; X=[]; names=None
for m,lg,s in rows:
    d=dt.date.fromisoformat(str(m.date)[:10]).toordinal(); x=shots.get(m.match_id); h,a=m.home_id,m.away_id
    e=elo.predictions[m.match_id][0]; pe=[e.of(k) for k in SIDES]; g=G[m.match_id]; v=vals.get(s,{}); 
    def surf(c):
        try: return float(is_grass(c,str(m.date)[:10]))
        except Exception: return np.nan
    f=dict(gap=e.rating_gap,elo_h=pe[0],elo_d=pe[1],elo_a=pe[2],goals_h=g[0],goals_a=g[1],stakes=shifts.get(m.match_id,0.0),obos=float(lg=="obosligaen"),month=int(str(m.date)[5:7]),round=m.round or np.nan,grass_h=surf(h),grass_a=surf(a))
    for n,D in (("fast",fast),("slow",slow),("xgm",xgm),("tot",tot),("hmg",hmg)): f[n+"_h"],f[n+"_a"]=D.get(h,np.nan),D.get(a,np.nan)
    f["rest_h"],f["rest_a"]=[min(40,d-last[c]) if c in last else np.nan for c in (h,a)]; f["nth_h"],f["nth_a"]=[nth.get((s,c),0) for c in (h,a)]
    f["val_h"],f["val_a"]=[np.log(v[c]) if v.get(c) else np.nan for c in (h,a)]; f["month"]=float(f["month"]); names=list(f); X.append(list(f.values()))
    for c,sg in ((h,1),(a,-1)):
        mg=sg*(m.home_goals-m.away_goals); up=lambda D,v,r: D.__setitem__(c,v if c not in D else (1-r)*D[c]+r*v)
        up(fast,mg,.2); up(slow,mg,.04); up(tot,m.home_goals+m.away_goals,.06); last[c]=d; nth[s,c]=nth.get((s,c),0)+1
        if x: up(xgm,sg*(x[0]-x[1]),.1)
        if sg==1: up(hmg,mg,.1)
P=np.array([[card.predictions[m.match_id][0].of(k) for k in SIDES] for m,_,_ in rows]); y=np.array([SIDES.index(card.predictions[m.match_id][1]) for m,_,_ in rows])
book=np.array([benchmark.devig(tuple(prices[m.match_id]),"power") if m.match_id in prices else (np.nan,)*3 for m,_,_ in rows])
clubs=sorted({c for m,_,_ in rows for c in (m.home_id,m.away_id)}); at={c:i for i,c in enumerate(clubs)}
np.savez_compressed(os.path.join(HERE,"no.npz"),X=np.array(X,float),names=np.array(names),p=P,y=y,season=np.array([s for *_,s in rows]),obos=np.array([l=="obosligaen" for _,l,_ in rows]),book=book,id=np.array([m.match_id for m,_,_ in rows]),
 h=[at[m.home_id] for m,_,_ in rows],a=[at[m.away_id] for m,_,_ in rows],club=np.array(clubs),hg=[m.home_goals for m,_,_ in rows],ag=[m.away_goals for m,_,_ in rows],day=[dt.date.fromisoformat(str(m.date)[:10]).toordinal()-dt.date(2014,1,1).toordinal() for m,_,_ in rows],
 xg=np.array([tuple(shots[m.match_id][:2]) if m.match_id in shots else (np.nan,np.nan) for m,_,_ in rows],float))
S=np.array([s for *_,s in rows]); L=-np.log(P[np.arange(len(y)),y]); print(len(rows),{int(s):(int((S==s).sum()),round(float(L[S==s].mean()),4)) for s in np.unique(S)}, 'nan share',dict(zip(names,np.isnan(np.array(X,float)).mean(0).round(2))))
