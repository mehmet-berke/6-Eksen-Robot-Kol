# Placement, outline, pours and silkscreen. Tracks are added by route.py afterwards.
import sys,os,re,copy,uuid,math,json
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); from sx import *
R_=os.path.join(H,".."); OX=OY=30; W,HT=100,100
NS=uuid.UUID("0d0f3a53-2f0f-4b36-8f7c-61f6a4a0b001"); n_=[0]
def uid(k=None):
    if k is None: n_[0]+=1; k="i%d"%n_[0]
    return '"%s"'%uuid.uuid5(NS,k)
f=lambda v:('%.4f'%v).rstrip('0').rstrip('.') if abs(v)>1e-9 else '0'
sch=parse(open(os.path.join(R_,"robot-kart.kicad_sch"),encoding="utf8").read())
parts={}
for y in kids(sch,"symbol"):
    d={p[1].strip('"'):p[2].strip('"') for p in kids(y,"property")}
    if d.get("Footprint") and d["Reference"] not in parts: parts[d["Reference"]]=(d["Footprint"],d["Value"],kid(y,"uuid")[1].strip('"'))
net={}; code={"":0}
for m in kids(kid(parse(open(os.path.join(R_,"tmp/robot-kart.net"),encoding="utf8").read()),"nets"),"net"):
    nm=kid(m,"name")[1].strip('"'); code[nm]=len(code)
    for q in kids(m,"node"): net[kid(q,"ref")[1].strip('"'),kid(q,"pin")[1].strip('"')]=nm
P={}
def at(r,x,y,a=0): P[r]=(x,y,a)
MX=(36.9,58.4,79.9); MY=12.6; EX,EY=64.3,50     # VM pin of each driver, driver row, ESP32 pin 1
# power input, E-STOP loop, reverse polarity
at("J1",6.15,11,270); at("F1",18.5,4.6,270); at("Q1",27,27.4,90); at("D1",30,22.4,270); at("R1",30,26.75,270); at("C1",26.8,14.15)
# LM2596 side
at("J2",6.15,33.5,270); at("F4",21.5,37.2,180); at("D2",30,36); at("C2",28.5,39.35); at("R2",28.5,41.3); at("D3",32.4,41.3,180)
at("JP1",17,48.74,90); at("C6",19.4,44.8,180); at("R4",19.4,42.6,180); at("D7",15.5,42.6); at("C5",24.5,47.4); at("D6",33,47.3,270)
# XL4016 side
at("J3",6.15,56,270); at("F2",38.5,57.5,180); at("F3",16,71.5); at("C3",19,82); at("C4",30.5,82); at("D4",41.5,81.4,270); at("R3",12.5,79.5,180); at("D5",8.6,79.5)
at("D9",44.5,35); at("R30",44.5,39); at("D10",48.4,39,180)
for j,c,x in zip(("J4","J5","J6","J14"),("C8","C9","C10","C27"),(11,18,25,32)): at(j,x,89.5); at(c,x+3.2,93.3,270)
for i in range(3): at(f"R{8+i}",46.6,82+2.1*i,180)
at("R32",46,79.9,180); at("R31",94.5,90.5)
at("R5",93.4,60,90); at("R7",95.8,60,90); at("R6",59.8,65.3,180)
at("A1",EX,EY); at("C11",60,48.4,180); at("C12",60,50.6,180)
at("D8",59.5,78.5,180); at("C7",58.05,83.8,180); at("C26",61.35,83.6,90)
at("R11",59.8,70.3,180); at("R12",59.8,75.2,180); at("R13",93.4,67.4,270); at("R28",93.4,71.5,270); at("R29",95.8,71.5,270)
at("J13",96.1,83.9,270); at("R27",93.4,77.2,90); at("C25",95.8,77.2,90); at("R26",98.1,77.2,90)
for i,(x,j,c) in enumerate(zip(MX,(38,60,82.05),(32.4,54.5,76.55))):
    at(f"A{4+i}",x+17.78,MY,270); at(f"J{7+i}",j,3.5); at(f"C{14+3*i}",c,4.6,180); at(f"C{15+3*i}",x+1,MY-2.6); at(f"C{13+3*i}",x+16.5,MY-2.6)
    at(f"R{14+i}",x+1,29.3,90); at(f"R{17+i}",x+12.7,29.3,90); at(f"JP{2+i}",x+8.9,28.6)
for i,x in enumerate((39.2,47.8,56.4)): at(f"J{10+i}",x,95.5); at(f"R{23+i}",x-1.2,89.6,90); at(f"R{20+i}",x+1,89.6,270); at(f"C{22+i}",x+3.2,89.6,90)
for r,x,y in(("H1",4,4),("H2",96,4),("H3",4,96),("H4",96,96)): at(r,x,y)
assert set(P)==set(parts),(set(P)^set(parts))
hide=set("J1 J2 J3 F1 F2 F3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 H1 H2 H3 H4 A1 A4 A5 A6 JP1".split())
WIRED={("A1","26"),("A1","14"),("A1","20")}   # tied to the plane by its own track and via; the sliver between its two holes is an island
SOLID={("A4","8"),("A5","8"),("A6","8"),("Q1","3"),("J4","2"),("J5","2"),("J6","2"),("J14","2")}   # high-current pins, no thermal relief
REF={}   # reference text: offset from the part's origin in board mm
def cy(r):   # courtyard box and pad boxes on the board
    fp=parts[r][0]; l,n=fp.split(":"); x,y,a=P[r]; c,s_=math.cos(math.radians(a)),math.sin(math.radians(a)); R=lambda u,v:(x+u*c+v*s_,y-u*s_+v*c)
    base=os.path.join(R_,"robot.pretty") if l=="robot" else f"C:/Program Files/KiCad/10.0/share/kicad/footprints/{l}.pretty"
    m=parse(open(f"{base}/{n}.kicad_mod",encoding="utf8").read()); q=[]; pd=[]
    for k in m:
        if not isinstance(k,list): continue
        if k[0].startswith("fp_") and k[0]!="fp_text" and kid(k,"layer")[1]=='"F.CrtYd"':
            g=[tuple(map(float,kid(k,t)[1:3])) for t in("start","end","center") if kid(k,t)]+([tuple(map(float,i[1:3])) for i in kids(kid(k,"pts"),"xy")] if kid(k,"pts") else [])
            if k[0]=="fp_circle": r0_=math.dist(*g); u,v=g[-1]; g=[(u-r0_,v-r0_),(u+r0_,v+r0_)]
            q+=g
        if k[0]=="pad":
            u,v=map(float,kid(k,"at")[1:3]); w,h=map(float,kid(k,"size")[1:3]); (x0,y0),(x1,y1)=R(u-w/2,v-h/2),R(u+w/2,v+h/2); pd.append((min(x0,x1)-.2,min(y0,y1)-.2,max(x0,x1)+.2,max(y0,y1)+.2))
    b=[R(u,v) for u,v in((min(i[0] for i in q),min(i[1] for i in q)),(max(i[0] for i in q),max(i[1] for i in q)))]
    return (min(b[0][0],b[1][0]),min(b[0][1],b[1][1]),max(b[0][0],b[1][0]),max(b[0][1],b[1][1])),pd
def tb(t,x,y,s=1.2,just="",a=0,bold=False):
    w,h=len(t)*s*.92,s*1.15; x+= {"left":w/2,"right":-w/2}.get(just,0) if a==0 else 0
    if a==90: w,h=h,w
    return (x-w/2,y-h/2,x+w/2,y+h/2)
OB=[]; txt=lambda *k,**d:OB.append(tb(*k,**d))
exec(open(os.path.join(H,"silk.py"),encoding="utf8").read())
CY={r:cy(r) for r in P}
hit=lambda a,b:a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]
for r_n,(b,pd) in CY.items(): e=.35*(parts[r_n][0].startswith('LED')); OB.append((b[0]-e,b[1]-e,b[2]+e,b[3]+e)); OB+=pd
for r in sorted(P,key=lambda r:P[r][1]):   # reference text goes to the nearest free place beside its part
    if r in hide: continue
    b=CY[r][0]; best=None; cx_,cy_=(b[0]+b[2])/2,(b[1]+b[3])/2
    for a in(0,90):
        w,h=(len(r)*.8*.92,.92) if a==0 else (.92,len(r)*.8*.92)
        for i in range(-24,25):
            for j_ in range(-24,25):
                x,y=cx_+i*.25,cy_+j_*.25; t=(x-w/2,y-h/2,x+w/2,y+h/2)
                if t[0]<.8 or t[1]<.8 or t[2]>W-.8 or t[3]>HT-.8: continue
                gap=math.hypot(max(b[0]-t[2],t[0]-b[2],0),max(b[1]-t[3],t[1]-b[3],0))
                if gap>1.6: continue
                d=gap*3+math.hypot(x-cx_,y-cy_)+a*.004
                if best and d>=best[0]: continue
                if not any(hit(t,o) for o in OB): best=(d,x,y,a,t)
    if best: REF[r]=(best[1]-P[r][0],best[2]-P[r][1],best[3]); OB.append(best[4])
    else: hide.add(r); print("no room for label",r)
out=[]
def rot(x,y,a): c,s=math.cos(math.radians(a)),math.sin(math.radians(a)); return x*c+y*s,-x*s+y*c
def unrot(x,y,a): return rot(x,y,-a)
for r,(x,y,a) in P.items():
    fp,val,su=parts[r]; l,n=fp.split(":")
    base=os.path.join(R_,"robot.pretty") if l=="robot" else f"C:/Program Files/KiCad/10.0/share/kicad/footprints/{l}.pretty"
    m=parse(open(f"{base}/{n}.kicad_mod",encoding="utf8").read()); o=["footprint",f'"{fp}"',["layer",'"F.Cu"'],["uuid",uid(r)],["at",f(x+OX),f(y+OY),f(a)]]
    for k in m[2:]:
        if not isinstance(k,list) or k[0] in("version","generator","generator_version","layer","uuid"): continue
        k=copy.deepcopy(k)
        def turn(e):
            t=kid(e,"at")
            if t is None: return
            v=((float(t[3]) if len(t)>3 else 0)+a)%360
            t[3:]=[f(v)]
        if k[0]=="property":
            nm=k[1].strip('"')
            if nm=="Reference":
                k[2]=f'"{r}"'
                t=kid(k,"at"); dx,dy,ta=REF.get(r,(None,0,0))
                if dx is not None:
                    u=unrot(dx,dy,a); t[1:]=[f(u[0]),f(u[1]),f((ta-a)%360)]
                e=kid(kid(k,"effects"),"font")
                if 1: kid(e,"size")[1:]=["0.8","0.8"]; kid(e,"thickness")[1:]=["0.13"]
                if r in hide: k[:]=[i for i in k if not(isinstance(i,list) and i[0]=="hide")]; k.insert(4,["hide","yes"])
            elif nm=="Value": k[2]=f'"{val}"'
            turn(k)
        elif k[0] in("fp_text",): turn(k)
        elif k[0]=="attr": k[:]=[i for i in k if i!="exclude_from_bom"]
        elif k[0]=="pad":
            turn(k); num=k[1].strip('"'); nn=net.get((r,num))
            if nn: k.append(["net",str(code[nn]),f'"{nn}"'])
            if (r,num) in WIRED: k.append(["zone_connect","0"])
            if (r,num) in SOLID: k.append(["zone_connect","2"])
        for e in [k]+[i for i in k if isinstance(i,list)]:
            if e[0]=="uuid": e[1]=uid()
        o.append(k)
        if k[0]=="property" and k[1]=='"Value"': o.append(["path",f'"/{su}"'])
    out.append(dump(o,1))
S=lambda x:f(x+OX); T=lambda y:f(y+OY)
r0=3   # rounded corners
for a,b in(((r0,0),(W-r0,0)),((W,r0),(W,HT-r0)),((W-r0,HT),(r0,HT)),((0,HT-r0),(0,r0))): out.append(f'(gr_line (start {S(a[0])} {T(a[1])}) (end {S(b[0])} {T(b[1])}) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid {uid()}))')
k=r0*(1-math.sqrt(.5))
for a,m_,b in(((0,r0),(k,k),(r0,0)),((W-r0,0),(W-k,k),(W,r0)),((W,HT-r0),(W-k,HT-k),(W-r0,HT)),((r0,HT),(k,HT-k),(0,HT-r0))):
    out.append(f'(gr_arc (start {S(a[0])} {T(a[1])}) (mid {S(m_[0])} {T(m_[1])}) (end {S(b[0])} {T(b[1])}) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid {uid()}))')
def zone(nn,layers,pts,prio,gap=.4,br=1.0,name="",solid=False):
    p=' '.join(f'(xy {S(x)} {T(y)})' for x,y in pts); ls=' '.join(f'"{i}"' for i in layers)
    out.append(f'(zone (net {code[nn]}) (net_name "{nn}") (layers {ls}) (uuid {uid()}) (name "{name}") (hatch edge 0.5) (priority {prio}) (connect_pads {"yes " if solid else ""}(clearance {gap})) (min_thickness 0.3) (fill yes (thermal_gap {gap}) (thermal_bridge_width {br})) (polygon (pts {p})))')
def rect(x0,y0,x1,y1): return[(x0,y0),(x1,y0),(x1,y1),(x0,y1)]
full=rect(.5,.5,W-.5,HT-.5)
zone("GND",["F.Cu"],full,0,gap=.3,br=.6,name="GND_F"); zone("GND",["B.Cu"],full,0,gap=.3,br=.8,name="GND_B")
N=lambda r,p:net[r,p]
zone("+24V",["F.Cu"],[(4.7,19.3),(24,19.3),(24,12),(28.8,12),(28.8,19.4),(31.1,19.4),(31.1,21.9),(28.6,23.4),(4.7,23.4)],7,br=1.5,name="24V")
zone("+24V",["B.Cu"],[(22.6,20.8),(28.3,20.8),(28.3,23.3),(25.4,23.3),(25.4,31),(27.4,33),(27.4,37.6),(20.2,37.6),(20.2,35.4),(22.6,33)],7,br=1.5,name="24V_ALT",solid=True)
zone("+24V",["F.Cu"],[(20.2,34),(28.4,34),(28.4,42.2),(25,42.2),(25,41),(20.2,41)],7,br=1.2,name="24V_LM")
zone(N("J1","1"),["F.Cu"],[(4.9,9.4),(12.5,9.4),(16.6,5.3),(16.6,2.9),(20.3,2.9),(20.3,12.8),(4.9,12.8)],6,name="24V_GIRIS",solid=True)
zone(N("Q1","2"),["F.Cu"],[(16.8,24),(28.4,24),(28.4,25.8),(24.5,25.8),(21.6,28.7),(16.8,28.7)],8,name="24V_SIGORTALI",solid=True)
zone("+24V_MOT",["F.Cu"],[(4.7,24.8),(15.8,24.8),(15.8,29.2),(31.9,29.2),(31.9,20),(31.6,20),(31.6,3),(35.9,3),(35.9,11.2),(81.4,11.2),(81.4,23.7),(35.7,23.7),(35.7,32.3),(43.9,32.3),(43.9,40),(41.4,40),(41.4,60),(36.4,60),(36.4,33.4),(15,33.4),(15,31.3),(4.7,31.3)],5,br=1.5,name="24V_MOTOR")
zone(N("F4","2"),["F.Cu"],[(4.9,31.9),(14.4,31.9),(14.4,34.2),(18,34.2),(18,37.4),(12,37.4),(9.5,35),(4.9,35)],6,name="LM_IN",solid=True)
zone(N("JP1","1"),["F.Cu"],rect(4.7,46.9,18,50.5),6,name="LM_OUT",solid=True)
zone("+5V",["F.Cu"],[(18.8,43.7),(19.7,43.7),(19.7,41.8),(21.5,41.8),(21.5,43),(36,43),(36,51.8),(18.8,51.8)],6,br=1.2,name="5V")
zone(N("J3","1"),["F.Cu"],rect(4.7,54.4,18.3,59.4),6,name="XL_IN",solid=True)
zone(N("J3","4"),["F.Cu"],rect(4.7,69.3,18.3,73.6),6,name="XL_OUT",solid=True)
zone("+5V_SERVO",["F.Cu"],[(36.2,69.2),(44,69.2),(44,81.4),(39.4,81.4),(39.4,86),(36.4,89),(36.4,93.4),(9.8,93.4),(9.8,90.9),(11.6,87.5),(12.6,86.5),(12.6,76.8),(36.2,76.8)],5,br=1.5,name="5V_SERVO")
def keep(nm,layers,pts,tr,vi,cu):
    ls=' '.join(f'"{i}"' for i in layers); A=lambda v:"allowed" if v else "not_allowed"
    out.append(f'(zone (net 0) (net_name "") (layers {ls}) (uuid {uid()}) (name "{nm}") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) (keepout (tracks {A(tr)}) (vias {A(vi)}) (pads allowed) (copperpour {A(cu)}) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {" ".join(f"(xy {S(x)} {T(y)})" for x,y in pts)})))')
keep("ANTEN",["F.Cu","B.Cu"],[(EX-1+u,EY+v) for u,v in((0,-7.8),(27.5,-7.8),(27.5,-1.5),(22.3-1,-1.5),(21.3,6.7),(2.6,6.7),(2.6,-1.5),(0,-1.5))],0,0,0)
# nothing may cut the driver supply strip, nor the ground return under it (gaps only for each driver's 3V3 feed)
keep("24V_KORUMA",["F.Cu"],rect(36.3,14,81,23.5),0,1,1)
keep("24V_KORUMA2",["F.Cu"],[(16,29.4),(32,29.4),(32,20),(35.6,20),(35.6,32.4),(43.9,32.4),(43.9,40),(41.3,40),(41.3,56),(36.5,56),(36.5,33.3),(16,33.3)],0,1,1)
keep("SERVO_KORUMA",["F.Cu"],[(36.4,69.3),(43.9,69.3),(43.9,80),(38.5,80),(38.5,85.6),(35.8,88.3),(35.8,92),(12.5,92),(12.5,88),(13.5,87),(13.5,77),(36.4,77)],0,1,1)
for i,(x0,x1) in enumerate(((36.3,MX[0]+13.2),(MX[0]+14.7,MX[1]+13.2),(MX[1]+14.7,81))): keep(f"24V_KORUMA_ALT{i+1}",["B.Cu"],rect(x0,14,x1,23.5),0,1,1)
def txt(t,x,y,s=1.2,just="",a=0,bold=False):
    th=s*(.2 if bold else .15); j=f' (justify {just})' if just else ''
    out.append(f'(gr_text "{t}" (at {S(x)} {T(y)} {a}) (layer "F.SilkS") (uuid {uid()}) (effects (font (size {s} {s}) (thickness {f(th)})){j}))')
exec(open(os.path.join(H,"silk.py"),encoding="utf8").read())
nets='\n'.join(f'(net {c} "{n}")' for n,c in code.items())
lay='(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (9 "F.Adhes" user) (11 "B.Adhes" user) (13 "F.Paste" user) (15 "B.Paste" user) (5 "F.SilkS" user) (7 "B.SilkS" user) (1 "F.Mask" user) (3 "B.Mask" user) (17 "Dwgs.User" user) (19 "Cmts.User" user) (25 "Edge.Cuts" user) (27 "Margin" user) (31 "F.CrtYd" user) (29 "B.CrtYd" user) (35 "F.Fab" user) (33 "B.Fab" user))'
open(os.path.join(R_,"robot-kart.kicad_pcb"),"w",encoding="utf8",newline="\n").write(f'(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0") (general (thickness 1.6)) (paper "A4") (title_block (title "Robot Kontrol Kartı") (date "2026-12-23") (rev "0.4")) {lay} (setup (pad_to_mask_clearance 0))\n{nets}\n'+'\n'.join(out)+'\n)\n')
# rules and net classes
pp=os.path.join(R_,"robot-kart.kicad_pro"); j=json.load(open(pp))
j.setdefault("board",{}).setdefault("design_settings",{}).setdefault("rules",{}).update({"min_clearance":0.2,"min_track_width":0.2,"min_via_diameter":0.6,"min_through_hole_diameter":0.3,"min_copper_edge_clearance":0.4,"min_hole_clearance":0.25,"min_hole_to_hole":0.25,"min_via_annular_width":0.13,"solder_mask_to_copper_clearance":0.0})
def cls(n,w,c,v,d,p): return {"name":n,"track_width":w,"clearance":c,"via_diameter":v,"via_drill":d,"diff_pair_gap":.25,"diff_pair_width":.2,"diff_pair_via_gap":.25,"microvia_diameter":.3,"microvia_drill":.1,"wire_width":6,"bus_width":12,"line_style":0,"pcb_color":"rgba(0, 0, 0, 0.000)","schematic_color":"rgba(0, 0, 0, 0.000)","priority":p}
pw=["+24V","+24V_MOT","+5V","+5V_SERVO",N("J1","1"),N("Q1","2"),N("J3","1"),N("J3","4"),N("F4","2"),N("JP1","1"),N("A1","19")]
mot=[N(f"A{4+i}",str(p)) for i in range(3) for p in(3,4,5,6)]
j["net_settings"]={"classes":[cls("Default",.3,.2,.8,.4,2147483647),cls("Guc",1.0,.25,1.0,.5,0),cls("Motor",1.0,.25,1.0,.5,1),cls("Lojik3V3",.5,.2,.8,.4,2)],"meta":{"version":4},"netclass_assignments":None,"net_colors":None,
 "netclass_patterns":[{"netclass":"Guc","pattern":p} for p in pw]+[{"netclass":"Motor","pattern":p} for p in mot]+[{"netclass":"Lojik3V3","pattern":"+3V3"}]}
json.dump(j,open(pp,"w"),indent=2)
