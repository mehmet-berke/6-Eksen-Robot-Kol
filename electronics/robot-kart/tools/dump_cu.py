# copper of the power nets as plain polygons for tools/power.py
import json
from cad import kicad_pcb
b=kicad_pcb.read("robot-kart.kicad_pcb"); o={"fills":[],"tracks":[],"vias":[],"pads":[]}
L=lambda r:[[round(p[0]-30,4),round(p[1]-30,4)] for p in r]
for z in b.zones:
    for f in z.fills: o["fills"].append([z.net,z.layer,[L(r) for r in f] if isinstance(f[0][0],(tuple,list)) else [L(f)]])
for t in b.tracks: o["tracks"].append([t.net,t.layer,L([t.points[0],t.points[-1]]),t.width])
for v in b.vias: o["vias"].append([v.net,*L([v.at])[0]])
for q in b.parts:
    for p in q.pads: o["pads"].append([q.ref if hasattr(q,"ref") else q.reference,p.number,p.net,*L([p.at])[0]])
json.dump(o,open("tmp/cu.json","w"))
