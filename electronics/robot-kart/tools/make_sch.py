import sys,os,copy,uuid,math
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H)
from sx import *
OUT=os.path.join(H,"..","robot-kart.kicad_sch"); PRJ="robot-kart"
S="C:/Program Files/KiCad/10.0/share/kicad/symbols/"
G=2.54; NS=uuid.UUID("5b0c9a52-6a51-4c0e-9d57-0f0f7a1c2209"); cnt=[0]
def uid(k=None):
    if k is None: cnt[0]+=1; k="n%d"%cnt[0]
    return '"%s"'%uuid.uuid5(NS,k)
ROOT=uid("root")
q=lambda s:'"'+str(s).replace('\\','\\\\').replace('"','\\"').replace('\n','\\n')+'"'
def f(v): return ('%.4f'%v).rstrip('0').rstrip('.') if abs(v)>1e-9 else '0'
# ---- project library -------------------------------------------------
def pin(n,name,typ,x,y,a): return f'(pin {typ} line (at {f(x*G)} {f(y*G)} {a}) (length 5.08) (name {q(name)} (effects (font (size 1.27 1.27)))) (number {q(n)} (effects (font (size 1.27 1.27)))))'
def mksym(name,ref,w,h,pins,desc):
    P=lambda k,v,y,hide:f'(property {q(k)} {q(v)} (at 0 {f(y*G)} 0) (effects (font (size 1.27 1.27)){" (hide yes)" if hide else ""}))'
    return (f'(symbol {q(name)} (exclude_from_sim no) (in_bom yes) (on_board yes) '+P("Reference",ref,h+1,0)+P("Value",name,-h-1,0)+P("Footprint","",0,1)+P("Datasheet","",0,1)+P("Description",desc,0,1)
     +f'(symbol {q(name+"_1_1")} (rectangle (start {f(-w*G)} {f(h*G)}) (end {f(w*G)} {f(-h*G)}) (stroke (width 0.254) (type default)) (fill (type background)))'+''.join(pin(*p) for p in pins)+') (embedded_fonts no))')
L="3V3 EN IO36 IO39 IO34 IO35 IO32 IO33 IO25 IO26 IO27 IO14 IO12 GND IO13 IO9 IO10 IO11 5V".split()
R="GND IO23 IO22 TX0 RX0 IO21 GND IO19 IO18 IO5 IO17 IO16 IO4 IO0 IO2 IO15 IO8 IO7 IO6".split()
def et(n): return {"3V3":"power_out","GND":"power_in","5V":"passive","EN":"input"}.get(n,"input" if n in("IO34","IO35","IO36","IO39") else "bidirectional")
esp=[(str(i+1),n,et(n),-7,9-i,0) for i,n in enumerate(L)]+[(str(i+20),n,et(n),7,9-i,180) for i,n in enumerate(R)]
tmc=[("9","~{EN}","input",-6,6,0),("15","STEP","input",-6,5,0),("16","DIR","input",-6,4,0),("12","PDN_UART","bidirectional",-6,2,0),("13","PDN2","passive",-6,0,0),("14","CLK","input",-6,-2,0),("10","MS1","input",-6,-4,0),("11","MS2","input",-6,-6,0),
 ("6","2B","output",6,1,180),("5","2A","output",6,0,180),("4","1A","output",6,-1,180),("3","1B","output",6,-2,180),("2","VIO","power_in",-2,10,270),("8","VM","power_in",2,10,270),("1","GND","power_in",-2,-10,90),("7","GND","power_in",2,-10,90)]
buck=[("1","IN+","passive",-4,1,0),("2","IN-","passive",-4,-1,0),("3","OUT+","passive",4,1,180),("4","OUT-","passive",4,-1,180)]
own={"ESP32_DevKitC_38":mksym("ESP32_DevKitC_38","A",5,10,esp,"ESP32-WROOM-32 38-pin DevKitC"),
 "TMC2209_StepStick":mksym("TMC2209_StepStick","A",4,8,tmc,"TMC2209 StepStick; pin numbers follow Module:Pololu_Breakout-16")}
open(os.path.join(H,"..","robot.kicad_sym"),"w",encoding="utf8").write('(kicad_symbol_lib (version 20241209) (generator "make_sch")\n'+'\n'.join(own.values())+'\n)\n')
cache={}; libs={}
def lib(id):
    if id in cache: return cache[id]
    l,n=id.split(":")
    if l=="robot": s=parse(own[n])
    else:
        if l not in libs: libs[l]={x[1].strip('"'):x for x in kids(parse(open(S+l+".kicad_sym",encoding="utf8").read()),"symbol")}
        s=copy.deepcopy(libs[l][n]); e=kid(s,"extends")
        if e:
            pn=e[1].strip('"'); b=copy.deepcopy(libs[l][pn]); mine={p[1]:p for p in kids(s,"property")}
            for i,x in enumerate(b):
                if isinstance(x,list) and x[0]=="property" and x[1] in mine: b[i]=mine.pop(x[1])
            at=max(i for i,x in enumerate(b) if isinstance(x,list) and x[0]=="property")+1
            b[at:at]=list(mine.values()); b[1]=q(n)
            for u in kids(b,"symbol"): u[1]=u[1].replace('"'+pn+'_','"'+n+'_')
            s=b
    s[1]=q(id); cache[id]=s; return s
def pins_of(id,unit):
    s=lib(id); r={}
    for u in kids(s,"symbol"):
        a=u[1].strip('"').rsplit("_",2)
        if int(a[1]) not in(0,unit): continue
        for p in kids(u,"pin"):
            at=kid(p,"at"); r[kid(p,"number")[1].strip('"')]=(float(at[1])/G,float(at[2])/G)
    return r
items=[]; wires=[]; ends=[]; pcount=[0]
def tr(p,rot,m):
    x,y=p
    if m: x=-x
    c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[rot]
    return (x*c-y*s, -(x*s+y*c))
def put(id,ref,val,x,y,rot=0,m=False,unit=1,fp="",rp=None,vp=None,hv=False,hr=False,**fld):
    pn=pins_of(id,unit); pos={k:(round(x+tr(p,rot,m)[0],3),round(y+tr(p,rot,m)[1],3)) for k,p in pn.items()}
    ends.extend(pos.values())
    a=90 if rot in(90,270) else 0
    def off(txt,d,dy): return (x+d+.3+len(txt)*0.24,y+dy)
    vert=(id.split(":")[1] in("R","C","C_Polarized") and rot==0) or (rot in(90,270) and id.split(":")[1].startswith(("LED","D_Zener")))
    if rp is None: rp=off(ref,.9,-.45) if vert else (x,y-1.2)
    else: rp=(x+rp[0],y+rp[1])
    if vp is None: vp=off(val,.9,.45) if vert else (x,y+1.2)
    else: vp=(x+vp[0],y+vp[1])
    pr=lambda k,v,p,h:f'(property {q(k)} {q(v)} (at {f(p[0]*G)} {f(p[1]*G)} {a}) (effects (font (size 1.27 1.27)){" (hide yes)" if h else ""}))'
    t=f'(symbol (lib_id {q(id)}) (at {f(x*G)} {f(y*G)} {rot}){" (mirror y)" if m else ""} (unit {unit}) (exclude_from_sim no) (in_bom {"no" if ref[0]=="#" else "yes"}) (on_board yes) (dnp no) (uuid {uid(ref+"u"+str(unit))}) '
    t+=pr("Reference",ref,rp,hr or ref[0]=="#")+pr("Value",val,vp,hv)+pr("Footprint",fp,(x,y),1)+pr("Datasheet","",(x,y),1)
    for k,v in fld.items(): t+=pr(k,v,(x,y),1)
    t+=''.join(f'(pin {q(k)} (uuid {uid(ref+"p"+k)}))' for k in pn)
    t+=f'(instances (project {q(PRJ)} (path "/{ROOT[1:-1]}" (reference {q(ref)}) (unit {unit})))))'
    items.append(t); return pos
def pwr(n,x,y,rot=0):
    pcount[0]+=1
    if n=="GND": vp={0:(0,1.6),270:(-1.8,0),90:(1.8,0)}[rot]
    else: vp={0:(0,-1.5),90:(-1.1-len(n)*.27,0),180:(0,1.6)}[rot]
    put("power:"+n,"#PWR%03d"%pcount[0],n,x,y,rot,vp=vp,hv=(n=="GND" and rot!=0))
fl=[0]
def flag(x,y,rot=0):
    fl[0]+=1; put("power:PWR_FLAG","#FLG%02d"%fl[0],"PWR_FLAG",x,y,rot,vp=(0,1.7 if rot else -1.7))
def w(*pts):
    for a,b in zip(pts,pts[1:]): wires.append((a,b))
def label(n,x,y,left=True,glob=False):
    a=180 if left else 0; j="right" if left else "left"; ends.append((x,y))
    if glob: items.append(f'(global_label {q(n)} (shape passive) (at {f(x*G)} {f(y*G)} {a}) (effects (font (size 1.27 1.27)) (justify {j})) (uuid {uid()}) (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {f(x*G)} {f(y*G)} 0) (effects (font (size 1.27 1.27)) (hide yes))))')
    else: items.append(f'(label {q(n)} (at {f(x*G)} {f(y*G)} {a}) (effects (font (size 1.27 1.27)) (justify {j} bottom)) (uuid {uid()}))')
def nc(x,y): items.append(f'(no_connect (at {f(x*G)} {f(y*G)}) (uuid {uid()}))')
def text(t,x,y,s=1.27,b=False): items.append(f'(text {q(t)} (exclude_from_sim no) (at {f(x*G)} {f(y*G)} 0) (effects (font (size {s} {s}){" (bold yes)" if b else ""}) (justify left top)) (uuid {uid()}))')
def box(x0,y0,x1,y1,t):
    items.append(f'(rectangle (start {f(x0*G)} {f(y0*G)}) (end {f(x1*G)} {f(y1*G)}) (stroke (width 0.2) (type dash)) (fill (type none)) (uuid {uid()}))'); text(t,x0+.6,y0+.5,2,True)
FUSE="Fuse:Fuseholder_Cylinder-5x20mm_Schurter_0031_8201_Horizontal_Open"
R08="Resistor_SMD:R_0805_2012Metric_Pad1.20x1.40mm_HandSolder"; C08="Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder"; L08="LED_SMD:LED_0805_2012Metric_Pad1.15x1.40mm_HandSolder"
DO41="Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal"; SMB="Diode_SMD:D_SMB_Handsoldering"; SOD="Diode_SMD:D_SOD-123"
XH=lambda n:f"Connector_JST:JST_XH_B{n}B-XH-A_1x{n:02d}_P2.50mm_Vertical"
CP={"470u/50V":"Capacitor_THT:CP_Radial_D10.0mm_P5.00mm","1000u/16V":"Capacitor_THT:CP_Radial_D10.0mm_P5.00mm","470u/16V":"Capacitor_THT:CP_Radial_D8.0mm_P3.50mm","100u/50V":"Capacitor_THT:CP_Radial_D8.0mm_P3.50mm","100u/16V":"Capacitor_THT:CP_Radial_D6.3mm_P2.50mm"}
def shunt(kind,ref,val,x,y,**k):   # part from the rail at y down to GND
    w((x,y),(x,y+1))
    if kind=="C": put("Device:C",ref,val,x,y+2.5,fp=C08)
    if kind=="CP": put("Device:C_Polarized",ref,val,x,y+2.5,fp=CP[val])
    if kind=="TVS": put("Device:D_Zener",ref,val,x,y+2.5,270,fp=SMB)
    if kind=="R": put("Device:R",ref,val,x,y+2.5,fp=R08)
    pwr("GND",x,y+4)
def led(rr,rv,dr,dv,x,y):
    w((x,y),(x,y+1)); put("Device:R",rr,rv,x,y+2.5,fp=R08); put("Device:LED",dr,dv,x,y+5.5,90,fp=L08); pwr("GND",x,y+7)
def hr(ref,val,x,y,vy=1): put("Device:R",ref,val,x,y,90,fp=R08,rp=(0,-1 if vy>0 else -1.8),vp=(0,vy))
TB="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-3-2-5.08_1x02_P5.08mm_Horizontal"
TB4="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-3-4-5.08_1x04_P5.08mm_Horizontal"
def buckconn(ref,val,y):   # module sits off the board; IN+ IN- OUT- OUT+ on one terminal block, grounds in the middle
    conn(4,ref,val,18,y+1,False,TB4)
    w((16,y+1),(15,y+1),(15,y+2),(16,y+2)); w((15,y+2),(14,y+2)); pwr("GND",14,y+2,270)
    w((16,y+3),(15,y+3),(15,y+6),(24,y+6),(24,y))
def conn(n,ref,val,x,y,m=False,fp="",**k):
    lib_=f"Connector:Screw_Terminal_01x{n:02d}" if "Terminal" in fp else f"Connector_Generic:Conn_01x{n:02d}"
    top={2:0,3:-1,4:-1,5:-2}[n]; bot={2:1,3:1,4:2,5:2}[n]
    return put(lib_,ref,val,x,y,0,m,fp=fp,rp=(0,top-1.3),vp=(0,bot+1.4))
# ---- 1 power input ---------------------------------------------------
box(4,7,61,23.5,"1. ANA GÜÇ GİRİŞİ 24V: sigorta, ters bağlantı, ani gerilim, E-STOP")
y=14
conn(4,"J1","24V + E-STOP",8,y+1,True,TB4)
w((10,y),(14,y)); w((10,15),(12,15)); pwr("GND",12,15,90)
w((10,16),(12,16)); label("+24V",12,16,False,True); w((10,17),(12,17)); label("+24V_MOT",12,17,False,True)
w((13,20.5),(15,20.5)); pwr("GND",13,20.5); flag(15,20.5)
put("Device:Fuse","F1","T5A",15.5,y,90,fp=FUSE); w((17,y),(20,y))
put("Transistor_FET:IRF4905","Q1","IRF4905",22,15,90,fp="Package_TO_SOT_THT:TO-220-3_Vertical",rp=(0,-3.4),vp=(0,-2.4))
w((24,y),(59,y)); put("Device:D_Zener","D1","BZT52C12",27,15.5,270,fp=SOD); w((22,17),(27,17)); w((22,17),(22,18))
put("Device:R","R1","10k",22,19.5,fp=R08); pwr("GND",22,21)
shunt("TVS","D2","SMBJ26A",35,y); shunt("CP","C1","470u/50V",41,y); shunt("C","C2","100n/50V",47,y); led("R2","10k","D3","24V",53,y)
pwr("+24V",55,y); flag(59,y)
# ---- 2 servo supply --------------------------------------------------
box(4,24.5,61,40,"2. SERVO BESLEMESİ 5V: XL4016 modülü (E-STOP sonrası)")
y=30
label("+24V_MOT",9,y,True,True); w((9,y),(11,y)); put("Device:Fuse","F2","T3.15A",12.5,y,90,fp=FUSE); w((14,y),(16,y))
buckconn("J3","XL4016",y)
w((24,y),(28,y)); put("Device:Fuse","F3","T6.3A",29.5,y,90,fp=FUSE); w((31,y),(54.5,y))
shunt("TVS","D4","SMBJ6.0A",34,y); shunt("CP","C3","1000u/16V",40,y); shunt("CP","C4","1000u/16V",46,y); led("R3","1k","D5","SERVO",52,y)
flag(49,y); label("+5V_SERVO",54.5,y,False,True)
# ---- 3 logic supply --------------------------------------------------
box(4,41,61,56.5,"3. LOJİK BESLEMESİ 5V: LM2596 modülü (E-STOP öncesi, hep açık)")
y=47
pwr("+24V",8,y); w((8,y),(11,y)); put("Device:Polyfuse","F4","PTC 0.5A/60V",12.5,y,90,fp="Fuse:Fuse_Bourns_MF-RHT050"); w((14,y),(16,y))
buckconn("J2","LM2596",y)
w((24,y),(27,y)); put("Jumper:Jumper_2_Open","JP1","ESP32 5V",29,y,fp="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"); w((31,y),(59,y))
shunt("TVS","D6","SMBJ6.0A",34,y); shunt("CP","C5","470u/16V",40,y); shunt("C","C6","100n",46,y); led("R4","1k","D7","5V",52,y)
pwr("+5V",55,y); flag(59,y)
# ---- 4 ESP32 ---------------------------------------------------------
box(62,7,99,40,"4. ESP32 (38 pin, dişi header)")
cx,cy=84,23
put("robot:ESP32_DevKitC_38","A1","ESP32 DevKitC 38 pin",cx,cy,fp="robot:ESP32_DevKitC_38_Dual",rp=(0,-11),vp=(0,11))
nl={"IO39":"LIMIT3","IO36":"LIMIT1","IO34":"ESTOP","IO35":"LIMIT2","IO32":"SERVO2","IO33":"EN2","IO25":"IO25","IO26":"DIR1","IO27":"EN1","IO14":"IO14","IO13":"DIR2",
 "IO23":"SERVO1","IO22":"TMC_UART","IO21":"EN3","IO19":"DIR3","IO18":"IO18","IO17":"SERVO3","IO16":"TMC_TX","IO4":"SERVO4"}
for side,names in((-1,L),(1,R)):
    for i,n in enumerate(names):
        px,py=cx+7*side,cy-9+i
        if n in nl: w((px,py),(px+2*side,py)); label(nl[n],px+2*side,py,side<0)
        elif n=="GND": w((px,py),(px+side,py)); pwr("GND",px+side,py,270 if side<0 else 90)
        elif n=="3V3": w((px,py),(65,py)); pwr("+3V3",65,py); shunt("C","C11","10u",68.5,py); shunt("C","C12","100n",65,py)
        elif n!="5V": nc(px,py)
y=cy+9; pwr("+5V",63.5,y); w((63.5,y),(64,y)); put("Device:D_Schottky","D8","1N5817",65.5,y,180,fp=DO41,rp=(0,-1.2),vp=(0,1.2)); w((67,y),(77,y))
shunt("CP","C7","100u/16V",70,y); shunt("C","C26","100n",75,y)
# ---- 5 servo outputs -------------------------------------------------
box(100,7,137,40,"5. SERVO ÇIKIŞLARI (3.3V sinyal, açılışta pull-down)")
for i,nm in enumerate(("J4 MG996R","GRIPPER","J5 MG996R","J6 MG996R"),1):
    y=12+(i-1)*7
    rp,rs,c,j=(f"R{4+i}",f"R{7+i}",f"C{7+i}",f"J{3+i}") if i<4 else ("R31","R32","C27","J14")
    label(f"SERVO{i}",105,y); w((105,y),(110,y)); shunt("R",rp,"10k",107,y)
    hr(rs,"330",111.5,y,-1); w((113,y),(131,y))
    put("Connector_Generic:Conn_01x03",j,nm,133,y+1,fp="Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",rp=(0,-2.4),vp=(-.5,2.5))
    label("+5V_SERVO",125,y+1,True,True); w((125,y+1),(131,y+1)); shunt("C",c,"100n",126,y+1)
    w((131,y+2),(130,y+2)); pwr("GND",130,y+2,270)
# ---- 6 estop sense, UART, pull-ups ----------------------------------
box(100,41,137,56.5,"6. E-STOP ALGILAMA (2. NC kontak)")
b=106; y=50
conn(2,"J13","E-STOP SİNYAL",b,y,True,XH(2)); w((b+2,y),(b+9,y)); w((b+2,y+1),(b+3,y+1),(b+3,y+2)); pwr("GND",b+3,y+2)
put("Device:R","R26","4k7",b+6,47.5,fp=R08); pwr("+3V3",b+6,46); w((b+6,49),(b+6,y))
hr("R27","1k",b+10.5,y); w((b+12,y),(b+17,y)); shunt("C","C25","100n",b+14,y); label("ESTOP",b+17,y,False)
box(138,7,161,56.5,"7. SİNYAL DİRENÇLERİ")
for i,io in((1,25),(2,14),(3,18)):
    y=11+i*3.5; label(f"IO{io}",145,y); w((145,y),(147,y)); hr(f"R{10+i}","100",148.5,y,1); w((150,y),(152,y)); label(f"STEP{i}",152,y,False)
for i in(1,2,3):
    x=138+i*5; pwr("+3V3",x,27); put("Device:R",f"R{13+i}","10k",x,28.5,fp=R08); w((x,30),(x,31.5),(x+.5,31.5)); label(f"EN{i}",x+.5,31.5,False)
label("TMC_TX",146,41); w((146,41),(148,41)); hr("R28","1k",149.5,41); w((151,41),(154,41)); label("TMC_UART",154,41,False)
pwr("+3V3",152,37); put("Device:R","R29","10k",152,38.5,fp=R08); w((152,40),(152,41))
for i in range(4): put("Mechanical:MountingHole",f"H{i+1}","M3",143+i*4.5,53.5,fp="MountingHole:MountingHole_3.2mm_M3",rp=(0,-1.3),vp=(0,1.3))
# ---- 7 drivers -------------------------------------------------------
box(4,57.5,161,91,"8. STEP MOTOR SÜRÜCÜLERİ (TMC2209, UART adresleri 0 / 1 / 2)")
for i in(1,2,3):
    cx=24+(i-1)*52; cy=76; y=62
    put("robot:TMC2209_StepStick",f"A{3+i}","TMC2209",cx,cy,fp="Module:Pololu_Breakout-16_15.2x20.3mm",rp=(3.2,-8.7),vp=(-6.2,8.7))
    for n,o in((f"EN{i}",-6),(f"STEP{i}",-5),(f"DIR{i}",-4),("TMC_UART",-2)): w((cx-6,cy+o),(cx-8,cy+o)); label(n,cx-8,cy+o)
    put("Jumper:SolderJumper_2_Open",f"JP{1+i}","UART2",cx-9,cy,fp="Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm",rp=(0,-.9),hv=True); w((cx-7,cy),(cx-6,cy)); w((cx-11,cy),(cx-12,cy)); label("TMC_UART",cx-12,cy)
    hr(f"R{16+i}","10k",cx-9.5,cy+2); w((cx-8,cy+2),(cx-6,cy+2)); pwr("GND",cx-11,cy+2,270)
    for bit,o in((1,4),(2,6)):
        w((cx-6,cy+o),(cx-8,cy+o)); hi=(i-1)&bit; pwr("+3V3" if hi else "GND",cx-8,cy+o,90 if hi else 270)
    w((cx-2,66),(cx-2,y),(cx-9,y)); pwr("+3V3",cx-2,y); shunt("C",f"C{10+3*i}","100n",cx-9,y)
    w((cx+2,66),(cx+2,y),(cx+15,y)); label("+24V_MOT",cx+15,y,False,True); shunt("CP",f"C{11+3*i}","100u/50V",cx+8,y); shunt("C",f"C{12+3*i}","100n/50V",cx+14,y)
    for k in(-2,2): pwr("GND",cx+k,86)
    conn(4,f"J{6+i}",f"STEP MOTOR {i}",cx+16,cy,fp=XH(4))
    for k in range(4): w((cx+6,cy-1+k),(cx+14,cy-1+k))
label("+24V_MOT",46,76,True,True); w((46,76),(56,76)); shunt("TVS","D9","SMBJ26A",48,76); led("R30","10k","D10","MOTOR",53,76); flag(56,76)
# ---- 8 limit switches ------------------------------------------------
box(4,92,88,109,"9. LİMİT SWITCH GİRİŞLERİ (NC kontak, GND'ye)")
for i in(1,2,3):
    b=8+(i-1)*27; y=101
    conn(2,f"J{9+i}",f"LİMİT {i}",b,y,True,XH(2)); w((b+2,y),(b+9,y)); w((b+2,y+1),(b+3,y+1),(b+3,y+2)); pwr("GND",b+3,y+2)
    put("Device:R",f"R{19+i}","4k7",b+6,98.5,fp=R08); pwr("+3V3",b+6,97); w((b+6,100),(b+6,y))
    hr(f"R{22+i}","1k",b+10.5,y); w((b+12,y),(b+17,y)); shunt("C",f"C{21+i}","100n",b+14,y); label(f"LIMIT{i}",b+17,y,False)
text("DİKKAT\n1) İlk çalıştırmada JP1 ve F3 takılı DEĞİLKEN LM2596'yı 5.0V, XL4016'yı 5.0-5.5V'a ayarlayın.\n2) USB takılıyken JP1 köprüsü ÇIKARILIR; yalnız ESP32'nin 5V'unu keser.\n3) J1: 3-4 arasına E-STOP 1. NC kontağı, J13'e 2. NC kontağı bağlanır.\n4) Enerji varken step motor kablosu söküp takmayın.\n5) Adaptör 24V DC'yi aşmamalı (TMC2209 en fazla 29V).",91,93,1.5)
# ---- write -----------------------------------------------------------
P=set(ends)|{p for a in wires for p in a}
def on(p,a,b): return min(a[0],b[0])-1e-6<=p[0]<=max(a[0],b[0])+1e-6 and min(a[1],b[1])-1e-6<=p[1]<=max(a[1],b[1])+1e-6 and abs((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]))<1e-6
seg=[]
for a,b in wires:
    pts=sorted({p for p in P if on(p,a,b)}); seg+=list(zip(pts,pts[1:]))
seg=list(dict.fromkeys(seg))
from collections import Counter
c=Counter([p for s in seg for p in s]+ends)
for a,b in seg: items.append(f'(wire (pts (xy {f(a[0]*G)} {f(a[1]*G)}) (xy {f(b[0]*G)} {f(b[1]*G)})) (stroke (width 0) (type default)) (uuid {uid()}))')
for p,n in c.items():
    if n>2: items.append(f'(junction (at {f(p[0]*G)} {f(p[1]*G)}) (diameter 0) (color 0 0 0 0) (uuid {uid()}))')
ls=''.join('\n'+dump(s,1) for s in cache.values())
open(OUT,"w",encoding="utf8",newline="\n").write(f'(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid {ROOT}) (paper "A3")\n(title_block (title "Robot Kontrol Kartı") (date "2026-12-23") (rev "0.4") (comment 1 "ESP32 + 3x TMC2209 + 4x servo"))\n(lib_symbols{ls})\n'+'\n'.join(items)+'\n(sheet_instances (path "/" (page "1")))\n(embedded_fonts no))\n')
D=os.path.join(H,"..")
used=sorted({i.split(":")[0] for i in cache}-{"robot"})
open(os.path.join(D,"sym-lib-table"),"w").write('(sym_lib_table\n  (version 7)\n  (lib (name "robot")(type "KiCad")(uri "${KIPRJMOD}/robot.kicad_sym")(options "")(descr ""))\n'+''.join(f'  (lib (name "{l}")(type "KiCad")(uri "${{KICAD10_SYMBOL_DIR}}/{l}.kicad_sym")(options "")(descr ""))\n' for l in used)+')\n')
import re
fps=sorted(x for x in set(re.findall(r'"Footprint" "([^":]+):([^"]+)"','\n'.join(items))) if x[0]!='robot')
open(os.path.join(D,"fp-lib-table"),"w").write('(fp_lib_table\n  (version 7)\n  (lib (name "robot")(type "KiCad")(uri "${KIPRJMOD}/robot.pretty")(options "")(descr ""))\n'+''.join(f'  (lib (name "{l}")(type "KiCad")(uri "${{KICAD10_FOOTPRINT_DIR}}/{l}.pretty")(options "")(descr ""))\n' for l in sorted({a for a,_ in fps}))+')\n')
for a,b in fps:
    if not os.path.exists(f"C:/Program Files/KiCad/10.0/share/kicad/footprints/{a}.pretty/{b}.kicad_mod"): print("NO FOOTPRINT",a,b)
pro=os.path.join(D,PRJ+".kicad_pro")
if not os.path.exists(pro): open(pro,"w").write('{"meta":{"filename":"robot-kart.kicad_pro","version":3}}')
