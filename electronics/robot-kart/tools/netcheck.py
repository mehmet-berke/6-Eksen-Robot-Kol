# intended circuit, written by hand, compared with KiCad's netlist
from cad import kicad_sch
W='''GND: J1.2 R1.2 D2.2 C1.2 C2.2 D3.1 J2.2 J2.3 J3.2 J3.3 D4.2 C3.2 C4.2 D5.1 D6.2 C5.2 C6.2 D7.1 D9.2 D10.1 A1.14 A1.20 A1.26 C7.2 C26.2 C11.2 C12.2 R5.2 R6.2 R7.2 C8.2 C9.2 C10.2 J4.3 J5.3 J6.3 J14.3 C27.2 R31.2 J13.2 C25.2 A4.1 A4.7 A5.1 A5.7 A6.1 A6.7 A4.10 A4.11 A5.11 A6.10 R17.1 R18.1 R19.1 C13.2 C14.2 C15.2 C16.2 C17.2 C18.2 C19.2 C20.2 C21.2 J10.2 J11.2 J12.2 C22.2 C23.2 C24.2
+24V: Q1.3 D1.1 D2.1 C1.1 C2.1 R2.1 F4.1 J1.3
+24V_MOT: J1.4 F2.1 A4.8 A5.8 A6.8 C14.1 C15.1 C17.1 C18.1 C20.1 C21.1 D9.1 R30.1
+5V_SERVO: F3.2 D4.1 C3.1 C4.1 R3.1 J4.2 J5.2 J6.2 J14.2 C27.1 C8.1 C9.1 C10.1
+5V: JP1.2 D6.1 C5.1 C6.1 R4.1 D8.2
+3V3: A1.1 C11.1 C12.1 A4.2 A5.2 A6.2 A5.10 A6.11 C13.1 C16.1 C19.1 R20.1 R21.1 R22.1 R26.1 R14.1 R15.1 R16.1 R29.1
in: J1.1 F1.1
fused: F1.2 Q1.2
gate: Q1.1 D1.2 R1.1
xi: F2.2 J3.1
xo: J3.4 F3.1
li: F4.2 J2.1
lo: J2.4 JP1.1
esp5: D8.1 C7.1 C26.1 A1.19
l1: R2.2 D3.2
l2: R3.2 D5.2
l3: R4.2 D7.2
l4: R30.2 D10.2
SERVO1: A1.21 R5.1 R8.1
SERVO2: A1.7 R6.1 R9.1
SERVO3: A1.30 R7.1 R10.1
SERVO4: A1.32 R31.1 R32.1
o4: R32.2 J14.1
o1: R8.2 J4.1
o2: R9.2 J5.1
o3: R10.2 J6.1
TX: A1.31 R28.1
UART: A1.22 R28.2 R29.2 A4.12 A5.12 A6.12 JP2.1 JP3.1 JP4.1
u1: JP2.2 A4.13
u2: JP3.2 A5.13
u3: JP4.2 A6.13
c1: R17.2 A4.14
c2: R18.2 A5.14
c3: R19.2 A6.14
IO25: A1.9 R11.1
IO14: A1.12 R12.1
IO18: A1.28 R13.1
STEP1: R11.2 A4.15
STEP2: R12.2 A5.15
STEP3: R13.2 A6.15
DIR1: A1.10 A4.16
DIR2: A1.15 A5.16
DIR3: A1.27 A6.16
EN1: A1.11 R14.2 A4.9
EN2: A1.8 R15.2 A5.9
EN3: A1.25 R16.2 A6.9
LIMIT1: A1.3 R23.2 C22.1
LIMIT2: A1.6 R24.2 C23.1
LIMIT3: A1.4 R25.2 C24.1
k1: J10.1 R20.2 R23.1
k2: J11.1 R21.2 R24.1
k3: J12.1 R22.2 R25.1
ESTOP: A1.5 R27.2 C25.1
k4: J13.1 R26.2 R27.1'''
for i,a in((7,4),(8,5),(9,6)): W+=''.join(f'\nm{i}{k}: J{i}.{k} A{a}.{p}' for k,p in((1,6),(2,5),(3,4),(4,3)))
sch=kicad_sch.read("robot-kart.kicad_sch"); have={}
for p in sch.pins:
    if not p.ref.startswith("#"): have.setdefault(p.net or f"nc{p.ref}.{p.number}",set()).add(f"{p.ref}.{p.number}")
want=[set(l.split(": ")[1].split()) for l in W.split("\n")]
bad=0
for l,s in zip(W.split("\n"),want):
    if s not in have.values(): bad+=1; print("DIFF",l.split(":")[0],[(n,sorted(h^s)) for n,h in have.items() if h&s])
allw=set().union(*want)
print("nets",len(want),"bad",bad,"| parts",len({p.split('.')[0] for h in have.values() for p in h}))
print("unlisted pins:",sorted(p for h in have.values() for p in h if p not in allw))
