# Tracks: hand-drawn power and socket links first, then cad's router with an explicit plan.
import sys
from cad import kicad_pcb
from cad.kicad import route
from kicode.board_types import Track, Via, Net
from kicode.geometry import Vector2
from kicode.util.units import from_mm
from kicode.proto.board.board_types_pb2 import BoardLayer
B="robot-kart.kicad_pcb"; O=30
rd=kicad_pcb.read(B)
pad=lambda r,n:[p for p in rd.part(r).pads if p.number==str(n)]
netof=lambda r,n:pad(r,n)[0].net
F,K={"F.Cu":1,"B.Cu":2.5},["F.Cu"]
with kicad_pcb.edit(B) as b:
    nets={n.name:n for n in b.get_nets()}; items=[]
    def trk(net,w,*pts,layer=BoardLayer.BL_F_Cu):
        for p,q in zip(pts,pts[1:]):
            t=Track(); t.start=Vector2.from_xy_mm(p[0]+O,p[1]+O); t.end=Vector2.from_xy_mm(q[0]+O,q[1]+O); t.width=from_mm(w); t.layer=layer; t.net=nets[net]; items.append(t)
    def via(net,x,y,d=.8,h=.4):
        v=Via(); v.position=Vector2.from_xy_mm(x+O,y+O); v.diameter=from_mm(d); v.drill_diameter=from_mm(h); v.net=nets[net]; items.append(v)
    if not b.get_tracks():
        for n in range(20,39):
            p,q=pad("A1",n); trk(p.net,.5,(p.at[0]-O,p.at[1]-O),(q.at[0]-O,q.at[1]-O))
        exec(open("tools/hand.py").read())
        b.create_items(items)
    plan=[]
    for i in range(3):
        for a,j in((6,1),(5,2),(4,3),(3,4)): plan.append({"net":netof(f"A{4+i}",a),"layers":K,"vias":0})
        plan+=[{"net":netof(f"A{4+i}",14),"layers":K},{"net":netof(f"A{4+i}",13),"layers":K},(f"A{4+i}.12",f"JP{2+i}.1")]
    plan+=[{"net":netof("Q1",1),"layers":K,"width":.5}]+[{"net":netof(d,2),"layers":K} for d in("D3","D5","D7","D10")]
    plan+=[{"net":netof("A1",19),"width":1.2}]
    plan+=[netof(f"J{k}",1) for k in(10,11,12,13)]
    plan+=[("A1.22","R28.2"),"/IO25","/IO14","/IO18","/TMC_TX"]
    plan+=["/LIMIT1","/LIMIT2","/LIMIT3","/ESTOP"]
    plan+=["/STEP1","/DIR1","/EN1","/STEP2","/DIR2","/EN2","/STEP3","/DIR3","/EN3","/TMC_UART"]
    plan+=["/SERVO1","/SERVO2","/SERVO3","/SERVO4"]+[{"net":netof(r,2),"layers":{"B.Cu":1,"F.Cu":3}} for r in("R8","R9","R10","R32")]
    plan+=[{"net":"+5V","width":1.2},{"net":"+3V3","width":.5}]
    b.refill_zones()
    r=route(b,plan,layers=F,via_cost=3); b.refill_zones()
print("\n".join(l for l in r.human_lines() if "NOT" in l or "warning" in l)); print(len(r.failed),"failed")
