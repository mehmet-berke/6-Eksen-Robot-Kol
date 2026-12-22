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
        for i,x in enumerate((64,93.5,123)):
            trk("+24V",1.2,(x,17),(x,13.8))                       # VM pin to its ceramic
            trk("GND",.8,(x+2.04,13.8),(x+2.04,16.4),(x+2.54,17))
            trk("+3V3",.6,(x+15.24,17),(x+15.24,13.8)); trk("GND",.8,(x+17.54,13.8),(x+17.78,17))
        exec(open("tools/hand.py").read())
        b.create_items(items)
    plan=[]
    for i in range(3):
        for a,j in((6,1),(5,2),(4,3),(3,4)): plan.append({"net":netof(f"A{4+i}",a),"layers":K,"vias":0})
        plan+=[{"net":netof(f"A{4+i}",14),"layers":K},{"net":netof(f"A{4+i}",13),"layers":K},(f"A{4+i}.12",f"JP{2+i}.1")]
    plan+=[{"net":netof("Q1",1),"layers":K,"width":.5}]
    plan+=[netof("D3",2),netof("D5",2),netof("D7",2)]
    plan+=[{"net":netof("A1",19),"width":1.2}]
    plan+=[{"net":netof(f"R{8+i}",2),"layers":K} for i in range(3)]+[{"net":netof(f"R{8+i}",1),"layers":{"B.Cu":1,"F.Cu":4}} for i in range(3)]
    plan+=[netof(f"J{10+i}",1) for i in range(3)]
    plan+=["/TMC_TX",("U1.1","U1.4")] if 0 else ["/TMC_TX"]
    plan+=["/STEP1","/DIR1","/STEP2","/DIR2","/STEP3","/DIR3","/TMC_EN","/TMC_UART"]
    plan+=["/SERVO1","/SERVO2","/SERVO3","/SCL","/SDA","/LIMIT1","/LIMIT2","/LIMIT3","/IO4","/IO36"]
    plan+=[{"net":"+5V","width":1.0},{"net":"+3V3","width":.5}]
    b.refill_zones()
    r=route(b,plan,layers=F,via_cost=3); b.refill_zones()
print("\n".join(l for l in r.human_lines() if "NOT" in l or "warning" in l)); print(len(r.failed),"failed")
