# board against schematic pin by pin, then widths and geometry of the tracks
import re,math,collections
from cad import kicad_pcb
b=kicad_pcb.read("robot-kart.kicad_pcb"); t=open("tmp/robot-kart.net",encoding="utf8").read(); want={}
for m in re.finditer(r'\(net\s+\(code "\d+"\)\s+\(name "([^"]+)"\)(.*?)(?=\(net\s|\Z)',t,re.S):
    for r,p in re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"',m[2]): want[r,p]=m[1]
got={}; bad=0
for r_,p in ((q.ref if hasattr(q,"ref") else q.reference,p) for q in b.parts for p in q.pads):
    if not p.number: continue
    k=(r_,p.number); got[k]=p.net
    if (p.net or "")!=want.get(k,""): bad+=1; print("NET",k,p.net,want.get(k))
print(len(want),"schematic pins,",len(got),"board pads, mismatches",bad,"missing",set(want)-set(got))
w=collections.defaultdict(collections.Counter); odd=0
for s in b.tracks:
    (x0,y0),(x1,y1)=s.points[0],s.points[-1]; d=math.dist((x0,y0),(x1,y1)); w[s.net][s.width]+=round(d,1)
    a=math.degrees(math.atan2(y1-y0,x1-x0))%45
    if d>1.5 and min(a,45-a)>1: odd+=1; print("angle",s.net,s.layer,(round(x0-30,1),round(y0-30,1)),(round(x1-30,1),round(y1-30,1)))
for n in sorted(w): print(n,{k:round(v,1) for k,v in w[n].items()})
print(len(b.vias),"vias; off-angle",odd)
