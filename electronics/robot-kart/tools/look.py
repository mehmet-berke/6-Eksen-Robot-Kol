import sys,os,copy
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from sx import *
S="C:/Program Files/KiCad/10.0/share/kicad/symbols/"
want={"Device":["Fuse","R","C","C_Polarized","LED","D_Zener","D_TVS","D_Schottky","Q_PMOS"],"Transistor_FET":["IRF4905"],"Diode":["1N5817","1N4742A","P6KE30A","P6KE6.8A","1N47xxA"],"Connector":["Screw_Terminal_01x02"],"Connector_Generic":["Conn_01x02","Conn_01x03","Conn_01x04","Conn_01x05"],"74xx":["74AHCT125","74HCT125","74HC125","74LS125"],"Driver_Motor":["Pololu_Breakout_A4988"],"Jumper":["Jumper_2_Open","SolderJumper_2_Open"],"power":["+24V","+5V","+3V3","GND","PWR_FLAG"],"Mechanical":["MountingHole"]}
for lib,ns in want.items():
    r=parse(open(S+lib+".kicad_sym",encoding="utf8").read())
    d={s[1].strip('"'):s for s in kids(r,"symbol")}
    if lib=="Diode": print("  Diode:",[n for n in d if "KE" in n or "SMBJ" in n or "47" in n][:40])
    if lib in("74xx",): print("  125:",[n for n in d if "125" in n])
    if lib=="MCU_Module": pass
    for n in ns:
        s=d.get(n)
        if not s: print(lib,n,"MISSING"); continue
        e=kid(s,"extends"); b=d[e[1].strip('"')] if e else s
        fp=[p[2] for p in kids(s,"property") if p[1]=='"Footprint"']
        print(lib,n,"ext",e and e[1],"fp",fp)
        for u in kids(b,"symbol"):
            for p in kids(u,"pin"):
                a=kid(p,"at"); print("    ",u[1],kid(p,"number")[1],kid(p,"name")[1],p[1],a[1:],)
print(kid(r,"version"))
for lib in ("RF_Module","MCU_Module"):
    r=parse(open(S+lib+".kicad_sym",encoding="utf8").read())
    print(lib,[s[1] for s in kids(r,"symbol") if "ESP32" in s[1] ])
