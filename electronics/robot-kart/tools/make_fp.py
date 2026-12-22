# ESP32 38-pin DevKitC socket: left row, plus right rows at 22.86 and 25.40 mm (same numbers) for both board widths
import os
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","robot.pretty"); os.makedirs(D,exist_ok=True)
P=[]
for i in range(19):
    y=i*2.54
    P.append(f'(pad "{i+1}" thru_hole {"rect" if i==0 else "circle"} (at 0 {y:.2f}) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))')
    for x in(22.86,25.4): P.append(f'(pad "{i+20}" thru_hole circle (at {x} {y:.2f}) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))')
def rect(l,x0,y0,x1,y1,w): return f'(fp_rect (start {x0} {y0}) (end {x1} {y1}) (stroke (width {w}) (type solid)) (fill no) (layer "{l}"))'
def prop(k,v,y,l,h=0): return f'(property "{k}" "{v}" (at 12.7 {y} 0) (layer "{l}"){" (hide yes)" if h else ""} (effects (font (size 1 1) (thickness 0.15))))'
t='(footprint "ESP32_DevKitC_38_Dual" (version 20241229) (generator "pcbnew") (layer "F.Cu") (descr "ESP32 38-pin dev board on female headers, row spacing 22.86 or 25.40 mm") (attr through_hole)'
t+=prop("Reference","REF**",10,"F.SilkS")+prop("Value","ESP32_DevKitC_38_Dual",30,"F.Fab")
t+=rect("F.SilkS",-1.6,-1.6,27,47.4,.15)+rect("F.CrtYd",-1.9,-8,27.3,49.5,.05)+rect("F.Fab",-1.4,-7.5,26.8,49,.1)
t+='(fp_text user "ANTEN" (at 12.7 2.5 0) (layer "F.SilkS") (effects (font (size 1.2 1.2) (thickness 0.18))))(fp_text user "USB" (at 12.7 44.5 0) (layer "F.SilkS") (effects (font (size 1.5 1.5) (thickness 0.25))))'
open(os.path.join(D,"ESP32_DevKitC_38_Dual.kicad_mod"),"w").write(t+''.join(P)+')')
