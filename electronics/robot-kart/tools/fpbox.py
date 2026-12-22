import re,os,sys
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__))); from sx import *
s=parse(open("robot-kart.kicad_sch",encoding="utf8").read()); seen={}
for y in kids(s,"symbol"):
    d={p[1].strip('"'):p[2].strip('"') for p in kids(y,"property")}
    if d.get("Footprint"): seen.setdefault(d["Footprint"],[]).append(d["Reference"])
for f,refs in sorted(seen.items()):
    l,n=f.split(":"); b="robot.pretty" if l=="robot" else f"C:/Program Files/KiCad/10.0/share/kicad/footprints/{l}.pretty"
    m=parse(open(f"{b}/{n}.kicad_mod",encoding="utf8").read()); xs=[];ys=[]
    for k in m:
        if isinstance(k,list) and k[0].startswith("fp_") and kid(k,"layer") and kid(k,"layer")[1]=='"F.CrtYd"':
            c=kid(k,"center")
            if k[0]=="fp_circle":
                cx,cy=map(float,c[1:3]); e=list(map(float,kid(k,"end")[1:3])); r=((e[0]-cx)**2+(e[1]-cy)**2)**.5; xs+=[cx-r,cx+r]; ys+=[cy-r,cy+r]
            for t in("start","end","mid"):
                if k[0]!="fp_circle" and kid(k,t): xs.append(float(kid(k,t)[1])); ys.append(float(kid(k,t)[2]))
            if kid(k,"pts"):
                for q in kids(kid(k,"pts"),"xy"): xs.append(float(q[1])); ys.append(float(q[2]))
    pads=[(p[1].strip('"'),*map(float,kid(p,"at")[1:3]),*map(float,kid(p,"size")[1:3])) for p in kids(m,"pad")]
    print(n[:45],"|",','.join(sorted(set(refs)))[:40],"| crt",xs and [round(v,1) for v in(min(xs),min(ys),max(xs),max(ys))],"| pads",pads[:3] if len(pads)<20 else "")
