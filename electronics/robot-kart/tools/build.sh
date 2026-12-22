export PATH="$PATH:$USERPROFILE/.local/bin"
python tools/make_pcb.py && cad run tools/route.py 2>&1 | tail -40
cad run tools/stitch.py 2>&1 | grep -v "^warning: robot-kart.kicad_pcb is saved" | tail
cad kicad_pcb drc robot-kart.kicad_pcb > tmp/drc.txt & cad kicad_pcb snapshot robot-kart.kicad_pcb tmp/cu.png --display copper >/dev/null & cad kicad_pcb snapshot robot-kart.kicad_pcb tmp/cub.png --display '{"mode":"copper","side":"bottom"}' > /dev/null & wait
sed 's/ at .*//' tmp/drc.txt | cut -d: -f1-2 | sort | uniq -c; grep -v silk tmp/drc.txt | cut -c1-260 | head -${1:-25}
