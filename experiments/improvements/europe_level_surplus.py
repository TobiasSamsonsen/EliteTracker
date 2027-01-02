"""`europe_level_speed.py`'s check on the 28 leagues of `rating_drift.py`, written after its scores: goals a match beyond the expected for the
stronger side, live and with the leagues' levels twice as fast and / or twice as far apart at the start. PYTHONPATH=src python experiments/improvements/europe_level_surplus.py"""
import numpy as np
from concurrent.futures import ProcessPoolExecutor
import europe_goal_share as g, europe_level_speed as s
from elitetracker.model import europe_rating as R
def one(knob):
    R.Q_LEVEL,R.LEVEL_COEFFICIENT=s.Q*knob[0],s.C*knob[1]
    w=g.W['world']; W=R.europe(w.results,w.country,w.home,w.coefficients,1.0,{'NOR'})
    have={}
    for r in w.results:
        if r.comp is None: have.setdefault(r.country,set()).add(r.day[:4])
    intl={w.country.get(c) for r in w.results if r.comp for c in (r.home,r.away)}
    st={n for n,y in have.items() if {str(z) for z in range(2016,2027)}<=y and n in intl}
    d=[]
    for m in W.meetings:
        r=m.result
        if r.home_goals is None: continue
        a,b=w.country.get(r.home),w.country.get(r.away)
        e=2*R.MU*np.sinh(m.gap/2); lev=m.home.level-m.away.level
        d.append((r.season,(a in st)-(b in st),r.home_goals-r.away_goals-e,np.sign(lev)*(a!=b),abs(lev)*257,'q' in r.comp,(a in have)+(b in have)))
    d=np.array(d,float); out=[f'{knob} {len(st)} leagues']
    f=lambda v:f'{v.mean():+.3f}+-{v.std()/len(v)**.5:.3f} n{len(v)}'
    for lo,hi in((2015,2018),(2019,2022),(2023,2026)):
        k=(d[:,0]>=lo)&(d[:,0]<=hi)
        out.append(f'  {lo}-{hi} 28 v rest '+f((d[:,2]*d[:,1])[k&(d[:,1]!=0)])+' | by level gap 0-100/100-200/200+: '+' '.join(f((d[:,2]*d[:,3])[k&(d[:,3]!=0)&(d[:,4]>=x)&(d[:,4]<y)]) for x,y in((0,100),(100,200),(200,9999))))
    return '\n'.join(out)
if __name__=='__main__':
    with ProcessPoolExecutor(3,initializer=g.load) as p:
        print(*p.map(one,[(1,1),(2,2),(1,2)]),sep='\n')
