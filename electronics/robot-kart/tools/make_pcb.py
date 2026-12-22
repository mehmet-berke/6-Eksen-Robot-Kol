# Placement, outline, pours and silkscreen. Tracks are added by route.py afterwards.
import sys,os,re,copy,uuid,math,json
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); from sx import *
R_=os.path.join(H,".."); OX=OY=30; W,HT=150,100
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
for r,y in(("J1",14),("J13",28),("J15",42),("J16",56),("J14",70)): at(r,6.5,y,270)
at("F1",16,14); at("F2",38.5,28,180); at("F4",38.5,42,180); at("F3",16,70); at("JP1",17,56,90)
at("Q1",45,11.46,270); at("D1",52,17,90); at("R1",48.5,4); at("C1",48,24,270); at("D2",44,35,270); at("C2",49.5,35); at("R2",49.5,38); at("D3",53.9,38,180)
at("D6",24,56); at("C5",41,57); at("C6",49.5,54); at("R4",49.5,60); at("D7",53.9,60,180)
at("U1",60,54); at("C11",66.5,50.8,180); at("R5",56,56.5,180); at("R6",56,64.2,180); at("R7",71.6,65.5); at("D8",72,80,90); at("C7",70.5,87,270)
at("D4",18,79.5); at("C3",17,88); at("C4",28.5,88); at("R3",18.5,96); at("D5",22.9,96,180)
for i,x in enumerate((43,52,61)): at(f"J{2+i}",x,89.5); at(f"C{8+i}",x+3.5,93.3,270); at(f"R{8+i}",x,84.5,270)
at("A1",76,48.28)
for i,x in enumerate((64,93.5,123)):
    at(f"A{4+i}",x+17.78,17,270); at(f"J{7+i}",x+5.08,6.5); at(f"C{14+3*i}",x-5.85,19,270); at(f"C{15+3*i}",x+1,13.8); at(f"C{13+3*i}",x+16.5,13.8)
    at(f"R{15+i}",x+12.7,33.5,90); at(f"JP{2+i}",x+8.9,33)
at("R14",64,33.5,90); at("R13",106,75,270)
at("J5",145,44,270); at("C12",137,44,180); at("R11",137,49); at("R12",137,51.5); at("J6",145,61,270)
for i,x in enumerate((110,121,132)): at(f"J{10+i}",x,94); at(f"R{21+i}",x,86,90); at(f"R{18+i}",x+3,86,270); at(f"C{22+i}",x,81.5,90)
for r,x,y in(("H1",4,4),("H2",146,4),("H3",4,96),("H4",146,96)): at(r,x,y)
assert set(P)==set(parts),(set(P)^set(parts))
hide=set("J1 J13 J14 J15 J16 F1 F2 F3 F4 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 H1 H2 H3 H4 A1 A4 A5 A6 JP1".split())
WIRED={("C8","2"),("C9","2"),("C10","2"),("A1","20")}   # ground by their own track, no room for a full thermal relief
SOLID={("A4","8"),("A5","8"),("A6","8"),("Q1","3"),("J2","2"),("J3","2"),("J4","2")}   # high-current pins, no thermal relief
REF={}   # reference text: offset from the part's origin in board mm
exec(open(os.path.join(H,"refpos.py")).read()) if os.path.exists(os.path.join(H,"refpos.py")) else None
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
                if n.startswith(("R_0805","C_0805","LED_","SolderJ")): kid(e,"size")[1:]=["0.8","0.8"]; kid(e,"thickness")[1:]=["0.13"]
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
zone("+24V",["F.Cu"],[(42,15.6),(141,15.6),(141,27.8),(56.5,27.8),(56.5,39.8),(46.5,39.8),(46.5,45.5),(35,45.5),(35,24.5),(42,24.5)],5,br=1.5,name="24V")
zone(N("J1","1"),["F.Cu"],rect(4.5,11.5,18.5,16.8),6,name="24V_GIRIS",solid=True)
zone(N("Q1","2"),["F.Cu"],rect(36,10.8,46.3,15.25),6,name="24V_SIGORTALI",solid=True)
zone(N("J13","1"),["F.Cu"],rect(4.5,25.5,18.5,30.8),6,name="XL_IN",solid=True)
zone(N("J15","1"),["F.Cu"],rect(4.5,39.5,18.5,44.8),6,name="LM_IN",solid=True)
zone(N("J16","1"),["F.Cu"],rect(4.5,53.5,18,58.8),6,name="LM_OUT",solid=True)
zone(N("J14","1"),["F.Cu"],rect(4.5,67,18.5,73),6,name="XL_OUT",solid=True)
zone("+5V",["F.Cu"],rect(18.5,51.3,53,62.5),5,br=1.5,name="5V")
zone("+5V_SERVO",["F.Cu"],[(35.5,66.5),(53,66.5),(53,76),(66.3,76),(66.3,98.5),(15,98.5),(15,77.5),(35.5,77.5)],5,br=1.5,name="5V_SERVO")
ko=[(75,40.5),(102.5,40.5),(102.5,46.8),(97.3,46.8),(97.3,55),(77.6,55),(77.6,46.8),(75,46.8)]
out.append(f'(zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (uuid {uid()}) (name "ANTEN") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) (keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {" ".join(f"(xy {S(x)} {T(y)})" for x,y in ko)})))')
for nm,l,q in(("24V_KORUMA","F.Cu",rect(46.6,18.6,140.5,27.3)),("24V_KORUMA_ALT","B.Cu",rect(46.6,18.6,140.5,27.3))):   # nothing may cut the driver supply strip or the ground return under it
    out.append(f'(zone (net 0) (net_name "") (layers "{l}") (uuid {uid()}) (name "{nm}") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) (keepout (tracks not_allowed) (vias allowed) (pads allowed) (copperpour allowed) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {" ".join(f"(xy {S(x)} {T(y)})" for x,y in q)})))')
def txt(t,x,y,s=1.2,just="",a=0,bold=False):
    th=s*(.2 if bold else .15); j=f' (justify {just})' if just else ''
    out.append(f'(gr_text "{t}" (at {S(x)} {T(y)} {a}) (layer "F.SilkS") (uuid {uid()}) (effects (font (size {s} {s}) (thickness {f(th)})){j}))')
exec(open(os.path.join(H,"silk.py"),encoding="utf8").read())
nets='\n'.join(f'(net {c} "{n}")' for n,c in code.items())
lay='(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (9 "F.Adhes" user) (11 "B.Adhes" user) (13 "F.Paste" user) (15 "B.Paste" user) (5 "F.SilkS" user) (7 "B.SilkS" user) (1 "F.Mask" user) (3 "B.Mask" user) (17 "Dwgs.User" user) (19 "Cmts.User" user) (25 "Edge.Cuts" user) (27 "Margin" user) (31 "F.CrtYd" user) (29 "B.CrtYd" user) (35 "F.Fab" user) (33 "B.Fab" user))'
open(os.path.join(R_,"robot-kart.kicad_pcb"),"w",encoding="utf8",newline="\n").write(f'(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0") (general (thickness 1.6)) (paper "A4") (title_block (title "Robot Kontrol Kartı") (date "2026-12-22") (rev "0.2")) {lay} (setup (pad_to_mask_clearance 0))\n{nets}\n'+'\n'.join(out)+'\n)\n')
# rules and net classes
pp=os.path.join(R_,"robot-kart.kicad_pro"); j=json.load(open(pp))
j.setdefault("board",{}).setdefault("design_settings",{}).setdefault("rules",{}).update({"min_clearance":0.2,"min_track_width":0.2,"min_via_diameter":0.6,"min_through_hole_diameter":0.3,"min_copper_edge_clearance":0.4,"min_hole_clearance":0.25,"min_hole_to_hole":0.25,"min_via_annular_width":0.13,"solder_mask_to_copper_clearance":0.0})
def cls(n,w,c,v,d,p): return {"name":n,"track_width":w,"clearance":c,"via_diameter":v,"via_drill":d,"diff_pair_gap":.25,"diff_pair_width":.2,"diff_pair_via_gap":.25,"microvia_diameter":.3,"microvia_drill":.1,"wire_width":6,"bus_width":12,"line_style":0,"pcb_color":"rgba(0, 0, 0, 0.000)","schematic_color":"rgba(0, 0, 0, 0.000)","priority":p}
pw=["+24V","+5V","+5V_SERVO",N("J1","1"),N("Q1","2"),N("J13","1"),N("J14","1"),N("J15","1"),N("J16","1"),N("A1","19")]
mot=[N(f"A{4+i}",str(p)) for i in range(3) for p in(3,4,5,6)]
j["net_settings"]={"classes":[cls("Default",.3,.2,.8,.4,2147483647),cls("Guc",1.0,.25,1.0,.5,0),cls("Motor",1.0,.25,1.0,.5,1),cls("Lojik3V3",.5,.2,.8,.4,2)],"meta":{"version":4},"netclass_assignments":None,"net_colors":None,
 "netclass_patterns":[{"netclass":"Guc","pattern":p} for p in pw]+[{"netclass":"Motor","pattern":p} for p in mot]+[{"netclass":"Lojik3V3","pattern":"+3V3"}]}
json.dump(j,open(pp,"w"),indent=2)
