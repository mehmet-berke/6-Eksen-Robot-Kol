# ground stitching vias on a grid, only where both sides are free of other nets; tidy small islands of pour
import math
from cad import kicad_pcb
from cad.kicad_pcb import inside
from kicode.board_types import Via
from kicode.geometry import Vector2
from kicode.util.units import from_mm
B="robot-kart.kicad_pcb"; O=30
rd=kicad_pcb.read(B)
F=[z for z in rd.zones if z.net=="GND"]
fl={l:[p for z in F if z.layer==l for p in z.fills] for l in("F.Cu","B.Cu")}
def ok(x,y):
    ring=[(x+O+.75*math.cos(a*math.pi/6),y+O+.75*math.sin(a*math.pi/6)) for a in range(12)]+[(x+O,y+O)]
    return all(any(all(inside(q,p) for q in ring) for p in ps) for ps in fl.values())
have=[(v.at[0]-O,v.at[1]-O) for v in rd.vias if v.net=="GND"]; new=[]
def far(x,y,d): return all(math.dist((x,y),h)>d for h in have+new)
for step,d in((8,6),(2,6.5)):
    for i in range(1,int(149/step)+1):
        for j in range(1,int(99/step)+1):
            x,y=i*step,j*step
            if 1.5<x<148.5 and 1.5<y<98.5 and far(x,y,d) and ok(x,y): new.append((x,y))
print(len(new),"stitching vias")
with kicad_pcb.edit(B) as b:
    n=[k for k in b.get_nets() if k.name=="GND"][0]; it=[]
    for x,y in new:
        v=Via(); v.position=Vector2.from_xy_mm(x+O,y+O); v.diameter=from_mm(.8); v.drill_diameter=from_mm(.4); v.net=n; it.append(v)
    if it: b.create_items(it)
    b.refill_zones()
