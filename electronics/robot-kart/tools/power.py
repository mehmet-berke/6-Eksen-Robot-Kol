# voltage drop and hottest neck of every supply path: resistive grid solve on the real copper (35 um, both layers, 0.2 mm cells)
import json,sys,numpy as np,scipy.sparse as sp
from scipy.sparse.linalg import spsolve
from matplotlib.path import Path
d=json.load(open("tmp/cu.json")); H=.2; N=500; RS=.5e-3; c=(np.arange(N)+.5)*H; X,Y=np.meshgrid(c,c); PT=np.c_[X.ravel(),Y.ravel()]
def mask(net):
    m={l:np.zeros((N,N),bool) for l in("F.Cu","B.Cu")}
    for n,l,rs in d["fills"]:
        if n==net:
            a=np.zeros(N*N,bool)
            for r in rs: a^=Path(r).contains_points(PT)
            m[l]|=a.reshape(N,N)
    for n,l,(p,q),w in d["tracks"]:
        if n==net:
            p,q=np.array(p),np.array(q); v=q-p; t=np.clip(((PT-p)@v)/max(v@v,1e-9),0,1); m[l]|=(np.hypot(*(PT-p-t[:,None]*v).T)<=w/2).reshape(N,N)
    return m
def pad(r,k): return [(p[2],p[3],p[4]) for p in d["pads"] if p[0]==r and p[1]==k][0]
def run(name,src,loads):
    net,sx,sy=pad(*src); m=mask(net); disc=lambda x,y,r:np.hypot(X-x,Y-y)<=r
    tht=[(p[3],p[4],.95) for p in d["pads"] if p[2]==net]+[(v[1],v[2],.4) for v in d["vias"] if v[0]==net]
    for x,y,r in tht:
        for l in m: m[l]|=disc(x,y,r)
    idx=-np.ones((2,N,N),int); on=np.stack([m["F.Cu"],m["B.Cu"]]); idx[on]=np.arange(on.sum()); n=on.sum(); I=[];J=[];G=[]
    def link(a,b,g):
        k=(a>=0)&(b>=0); I.append(a[k]);J.append(b[k]);G.append(np.full(k.sum(),g))
    link(idx[:,:,:-1].ravel(),idx[:,:,1:].ravel(),1/RS); link(idx[:,:-1].ravel(),idx[:,1:].ravel(),1/RS)
    for x,y,r in tht: k=disc(x,y,r); link(idx[0][k],idx[1][k],200.)
    I,J,G=map(np.concatenate,(I,J,G)); A=sp.coo_matrix((np.r_[-G,-G,G,G],(np.r_[I,J,I,J],np.r_[J,I,I,J])),(n,n)).tocsr()
    b=np.zeros(n); fix=idx[0][disc(sx,sy,.9)]; fix=fix[fix>=0]
    for r,k,i in loads:
        _,x,y=pad(r,k); q=idx[0][disc(x,y,.7)]; q=q[q>=0]; b[q]-=i/len(q)
    A=A+sp.diags(np.isin(np.arange(n),fix)*1e6)+sp.eye(n)*1e-9; v=spsolve(A.tocsc(),b)
    V=np.full(idx.shape,np.nan); V[on]=v
    jx=np.nan_to_num(np.diff(V,axis=2,prepend=np.nan))/RS/H; jy=np.nan_to_num(np.diff(V,axis=1,prepend=np.nan))/RS/H; j=np.hypot(jx,jy)
    for r,k,i in [(src[0],src[1],0)]+loads: _,x,y=pad(r,k); j[:,disc(x,y,2.0)]=0
    tot=sum(i for *_,i in loads); z=np.unravel_index(j.argmax(),j.shape); w=tot/np.percentile(j[j>0],99.5)
    # IPC-2221 outer copper: temperature rise of a long track of the equivalent width
    dT=(tot/(.048*(w/.0254*1.378)**.725))**(1/.44)
    print(f"{name:26} {tot:4.1f} A  drop {max(-v[idx[0][disc(*pad(r,k)[1:],.7)]].min()*1e3 for r,k,_ in loads):5.1f} mV  eq. width {w:4.1f} mm  rise <= {dT:4.1f} C  peak at ({X[z[1],z[2]]:.0f},{Y[z[1],z[2]]:.0f})")
run("24V input > F1",("J1","1"),[("F1","1",5)]); run("F1 > Q1",("F1","2"),[("Q1","2",5)]); run("Q1 > E-STOP out, LM2596",("Q1","3"),[("J1","3",4.5),("F4","1",.5)])
run("E-STOP return > motors, F2",("J1","4"),[("A4","8",.8),("A5","8",.8),("A6","8",.8),("F2","1",3)])
run("F2 > XL4016",("F2","2"),[("J3","1",3)]); run("XL4016 > F3",("J3","4"),[("F3","1",6.3)]); run("F3 > servos",("F3","2"),[("J4","2",2.5),("J5","2",1.3),("J6","2",2.5),("J14","2",2.5)])
run("LM2596 > JP1",("J2","4"),[("JP1","1",1)]); run("JP1 > D8",("JP1","2"),[("D8","2",1)]); run("D8 > ESP32",("D8","1"),[("A1","19",1)])
run("GND return, servos",("J3","3"),[("J4","3",2.5),("J5","3",1.3),("J6","3",2.5),("J14","3",2.5)]); run("GND return, all 24 V",("J1","2"),[("A4","7",.8),("A5","7",.8),("A6","7",.8),("J3","2",3),("J2","2",.5)])
run("3V3",("A1","1"),[("A6","2",.05),("R26","1",.01),("R20","1",.01)])
