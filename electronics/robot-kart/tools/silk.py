for y0,ls in((11,("24V+","GND","STOP","STOP")),(33.5,("IN+","IN-","OUT-","OUT+")),(56,("IN+","IN-","OUT-","OUT+"))):
    for k,t in enumerate(ls): txt(t,13.08,y0+5.08*k,.8,"",90,True)
txt("24V GİRİŞ",10.6,6.7,.8,"",0,True); txt("LM2596",6,29.95,.8,"",0,True); txt("XL4016",6.6,52.45,.8,"",0,True)
txt("F1 5A",18.5,1.7,1); txt("F2 3.15A",27.3,63.6,1); txt("F3 6.3A",27.3,65.4,1); txt("JP1 ESP 5V",18.2,51.6,.8)
for i,x in enumerate(MX):
    txt(f"TMC2209 {i+1}",x+8.9,18.7,1.4); txt("VM",x+.3,14.7,.9); txt("EN",x+.1,23.1,.9); txt("DIR",x+17.4,23.1,.9)
for x,t in((41.7,"MOTOR 1"),(63.8,"MOTOR 2"),(85.8,"MOTOR 3")): txt(t,x,7.9,1,"",0,True)
for x,t in((11,"SERVO1"),(18,"SERVO2"),(25,"SERVO3"),(32,"SERVO4")): txt(t,x+1,97.7,1)
for y,t in((89.5,"S"),(92,"+"),(94.6,"-")): txt(t,8.3,y,1)
for i,x in enumerate((39.2,47.8,56.4)): txt(f"LİMİT {i+1}",x+1.2,92.05,.8)
txt("E-STOP",95.6,80.15,.8)
txt("ROBOT KONTROL v0.4",76.5,37,1.4,"",0,True)
for i,t in enumerate("3V3 RST 36 39 34 35 32 33 25 26 27 14 12 GND 13 9 10 11 5V".split()): txt(t,EX+1.5,EY+2.54*i,.8,"left")
for i,t in enumerate("GND 23 22 TX RX 21 GND 19 18 5 17 16 4 0 2 15 8 7 6".split()): txt(t,EX+21.5,EY+2.54*i,.8,"right")
