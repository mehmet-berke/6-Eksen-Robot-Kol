# hand-drawn links; run inside route.py's edit block. MX/MY/EX/EY as in make_pcb.py
MX=(36.9,58.4,79.9); MY=12.6; EX,EY=64.3,50
BL=BoardLayer.BL_B_Cu
at=lambda r,n:tuple(v-O for v in pad(r,n)[0].at)
for x in MX:
    trk("+24V_MOT",1.2,(x,MY),(x,MY-2.6))                                # VM pin to its ceramic
    trk("GND",.8,(x+2.04,MY-2.6),(x+2.04,MY-.5),(x+2.54,MY))
    trk("+3V3",.6,(x+15.24,MY),(x+15.24,MY-2.6)); trk("GND",.8,(x+17.54,MY-2.6),(x+17.78,MY))
    trk("+3V3",.5,(x+15.24,MY),(x+13.97,MY+1.27),(x+13.97,27.6),layer=BL)  # 3V3 feed: one narrow crossing under the 24 V strip
for i in(1,2):                                                          # bulk capacitor to VM
    cx,cy=at(f"C{14+3*i}",1); x=MX[i]; trk("+24V_MOT",1.5,(cx,cy),(x-1.75,cy+(x-1.75-cx)),(x-1.75,MY-1.75-1.2),(x,MY-1.2))
for x,y in((23.4,36.4),(24.7,36.4),(23.4,35),(24.7,37.2),(26,37.2)): via("+24V",x,y,1.0,.5)
trk("+24V",2,at("Q1",3),(27,20.2))
def gnd(r,n,*pts,w=.8):                                                 # ground pad straight to the plane
    trk("GND",w,at(r,n),*pts); via("GND",*pts[-1])
gnd("R1",2,(30.9,28.6),w=.5); gnd("D2",2,(34.8,38.1)); gnd("D3",1,(34.9,39.8),w=.6); gnd("D6",2,(33,52.5)); gnd("D9",2,(50,35)); gnd("D9",2,(50,36.4)); gnd("D2",2,(34.8,34.6))
gnd("D4",2,(40.4,85.6)); gnd("D10",1,(51,39),w=.6)
for r in("C22","C23","C24"): p=at(r,2); gnd(r,2,(p[0],87.1),w=.6)
trk("GND",.6,at("C11",2),at("C12",2)); gnd("C11",2,(57.4,48.4),w=.6); gnd("C25",2,(95.8,74.8),w=.6)
# ESP32 5 V passes under the motor supply on the back
for x in(27.9,29.6,43,44.6): via("+5V",x,50.8,1.0,.5)
trk("+5V",1.5,(27.9,50.8),(44.6,50.8),layer=BL); trk("+5V",1.5,(43,50.8),(44.6,50.8),(49.34,55.54),(49.34,78.5))
gnd("R5",2,(93.4,57.6),w=.6); gnd("R7",2,(95.8,57.6),w=.6)
gnd("R6",2,(58.8,63.8),w=.6); gnd("A1",26,(84.6,65.24),w=.6)
gnd("C26",2,(61.35,81.1),w=.6); trk("GND",.6,at("C26",2),(61.81,83.02),at("A1",14))   # USB-side ground of the ESP32
trk("GND",.6,(89.7,50),(91.7,50)); via("GND",91.7,50)
# 3V3 rail of the limit pull-ups on the back, between the resistors and the driver outputs
for r in("R20","R21","R22"): p=at(r,1); trk("+3V3",.5,p,(p[0],87.1)); via("+3V3",p[0],87.1)
trk("+3V3",.5,*[q for x in(40.2,48.8,57.4) for q in((x-1.1,88.2),(x,87.1),(x+1.1,88.2))][1:-1],layer=BL)
