"""The line-ups of the qualifying matches as a signal in round five's model: with and without them (research only, manual).
Fotmob's elevens are matched to PitchAPI's players by name (94 % of them), then `europe_level.py` is run with them added. The answer, no, is in
`PROJECT_STATUS.md`, "The line-ups of the qualifying matches".

    PYTHONPATH=src python experiments/improvements/europe_qualifying_lineups.py [final]     (final: the last two seasons)
"""
import sys
sys.path.insert(0, "experiments/improvements")
import json, re, unicodedata, datetime as dt
from collections import Counter, defaultdict
from pathlib import Path
RAW = Path("data/raw")
SPECIAL = str.maketrans({"ø": "o", "đ": "d", "ł": "l", "ı": "i", "æ": "ae", "ß": "ss", "ð": "d", "þ": "th", "œ": "oe", "ə": "e"})
def words(name):
    flat = unicodedata.normalize("NFKD", name.lower().translate(SPECIAL))
    return tuple(re.findall(r"[a-z]+", "".join(c for c in flat if not unicodedata.combining(c)).replace("'", "")))
def alike(a, b):
    """3 the same name, 2 one inside the other, 1 the same surname and first letter; 0 neither"""
    if not a or not b: return 0
    if a == b or sorted(a) == sorted(b): return 3
    if set(a) <= set(b) or set(b) <= set(a): return 2 if min(len(a), len(b)) > 1 or a[-1] == b[-1] or len(a[0]) > 3 else 0
    return 1 if a[-1] == b[-1] and a[0][0] == b[0][0] else 0
def elevens_of(matches, held, ids):
    """match -> [home eleven, away eleven] as in europe_lineups.json; a player PitchAPI does not know keeps "f" + FotMob's id. `ids`: PitchAPI's match -> ours"""
    quali = json.loads((RAW / "europe_qualifying_lineups.json").read_text(encoding="utf-8"))
    names = {p: words(n) for p, n in json.loads((RAW / "europe_player_names.json").read_text(encoding="utf-8"))["names"].items()}
    day = lambda m: dt.date.fromisoformat(m["utc"][:10]).toordinal()
    squad = defaultdict(list); back = {o: p for p, o in ids.items()}
    for m in matches:
        if found := held.get(back.get(m["id"])):
            for k, c in enumerate((m["h"], m["a"])):
                squad[c].append((day(m), [p for p, _ in found[k]] + [p for p in found[k + 2] if p]))
    votes = defaultdict(Counter); rows = []
    for m in matches:
        if not (got := quali.get(m["id"])): continue
        for k, c in enumerate((m["h"], m["a"])):
            near = {p for d, ps in squad[c] if abs(d - day(m)) < 420 for p in ps if p in names}
            for f, name, *_ in got[k] + got[k + 2] if len(got) > 3 else got[k]:
                w = words(name); best = sorted(((alike(w, names[p]), p) for p in near), reverse=True)[:2]
                if best and best[0][0] and (len(best) < 2 or best[1][0] < best[0][0]): votes[str(f)][best[0][1]] += best[0][0]
        rows.append((m["id"], got))
    known = {f: v.most_common(1)[0][0] for f, v in votes.items()}
    return {i: [[[known.get(str(p[0]), f"f{p[0]}"), p[3]] for p in got[k]] for k in (0, 1)] for i, got in rows}, squad


src=open('experiments/improvements/europe_level.py',encoding='utf-8').read(); a=src.index("    p, w = walk(slice(None))"); src=src[:a]+'''    more,_=elevens_of(matches,lineups,ids); extra0=extra; both={**more,**elevens}
    reg,ply=usual_starters(matches,both),player_ratings(matches,both,xg,country)
    reg0,ply0=usual_starters(matches,elevens),player_ratings(matches,elevens,xg,country)
    has=np.array([m["id"] in more for m in rows]); nor=np.array([(country.get(m["h"])=="NOR")!=(country.get(m["a"])=="NOR") for m in rows])
    print("qualifying line-ups",len(more),"| with both clubs' usual starters known",sum(m["id"] in reg and m["id"] in more for m in rows),"| rated",sum(m["id"] in ply and m["id"] in more for m in rows))
    out={}
    for name,r,q in (("as now",reg0,ply0),("starters",reg,ply0),("players",reg0,ply),("both",reg,ply)):
        extra=signals(rows,state,country,r,q,values); out[name]=walk(slice(None))
    p0=out["as now"][0]; done=~np.isnan(p0[:,0])
    odds=json.loads((e.RAW/"odds_nt.json").read_text(encoding="utf-8"))["odds"]; priced=np.array([m["id"] in odds for m in rows]); book=power(np.array([[1/v for v in odds.get(m["id"],(3,3,3))] for m in rows]))
    for name,(p,w) in out.items():
        print(name,dict(zip(SIGNALS,w[7:].round(3))))
        for label,k in (("all",done),("proper",done&proper),("qualifying",done&~proper),("qualifying with line-ups",done&~proper&has),("Norwegian",done&nor&~proper)):
            if not k.any(): continue
            d=st.loss(p[k],y[k])-st.loss(p0[k],y[k]); j=k&priced; b=st.loss(p[j],y[j])-st.loss(book[j],y[j])
            print(f"   {label:25s} n {k.sum():4d} {st.loss(p[k],y[k]).mean():.4f} against now {d.mean():+.4f} (t {st.tstat(d) if name!='as now' else 0:+.1f}) | Norsk Tipping n {j.sum()} {b.mean():+.4f} (t {st.tstat(b):+.1f})")


if __name__ == "__main__":
    main()
'''
exec(compile(src, "europe_level with the qualifying line-ups", "exec"))
