"""Two plain terms from what the trees found: the home edge in qualifying, and how many European matches each club has behind it. arg: final"""
import sys, os; HERE=os.path.join('data','raw','ml'); sys.path[:0]=['experiments/improvements']
src=open(os.path.join('experiments','improvements','europe_level.py'),encoding='utf-8').read(); a=src.index("    p, w = walk(slice(None))"); src=src[:a]+'''    d=np.load(os.path.join(HERE,"eu_dev.npz")); names=list(d["names"]); c=lambda n:d["X"][:,names.index(n)]; assert list(d["id"])==[m["id"] for m in rows]
    ground=c("ground"); q=(~proper).astype(float); old=np.log1p(c("ecnt_h"))-np.log1p(c("ecnt_a")); seen=np.log1p(c("cnt_h"))-np.log1p(c("cnt_a")); base=extra; out={}
    add={"now":[],"home in qualifying":[ground*q],"experience":[old/1.3],"experience, qualifying only":[old/1.3*q],"league matches seen":[seen/1.3*q],"home + experience":[ground*q,old/1.3],"home + experience in qualifying":[ground*q,old/1.3*q]}
    def walk2():
        n=extra.shape[1]; p=np.full((len(rows),3),np.nan); spread=np.array([1,1,.05,.05,.1,1,.3]+[.1]*n)
        for test in range(*((2025,int(season.max())+1) if final else (FIRST,2025))):
            k=(season<test)&(season>=test-6); w=st.newton(lambda w: st.loss(price(w,k),y[k]),[0.,1.4,0.,.04,1.,.7,0.]+[0.]*n,1/(2*spread**2*k.sum())); p[season==test]=price(w,season==test)
        return p,w
    for l,xs in add.items():
        extra=np.column_stack([base]+xs); out[l]=walk2()
    p0=out["now"][0]; done=~np.isnan(p0[:,0]); priced,book=d["priced"],d["book"]; early=season<2022
    for l,(p,w) in out.items():
        s=f"{l:32s}"
        for g,k in (("qualifying",done&~proper),("proper",done&proper))+((("quali 18-21",done&~proper&early),("quali 22-24",done&~proper&~early)) if not final else (("quali 2025",done&~proper&(season==2025)),("quali 2026",done&~proper&(season==2026)))):
            v=st.loss(p[k],y[k])-st.loss(p0[k],y[k]); s+=f" | {g} {v.mean():+.4f} (t {st.tstat(v) if l!='now' else 0:+.1f})"
        k=done&~proper&priced; s+=f" | NT quali {(st.loss(p[k],y[k])-st.loss(book[k],y[k])).mean():+.4f}"; print(s, w[14:].round(3))
    np.savez(os.path.join(HERE,"two_final.npz" if final else "two_dev.npz"),**{l:p for l,(p,_) in out.items()})


if __name__ == "__main__":
    main()
'''
exec(compile(src,'ml_two','exec'))
