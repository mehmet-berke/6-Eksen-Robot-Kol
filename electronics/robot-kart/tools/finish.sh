# convert the finished board to KiCad 10 format, put it in the project, check it with the installed KiCad
export PATH="$PATH:$USERPROFILE/.local/bin"
S="${TEMP//\\//}/robot-kart-k10"; rm -rf "$S"
cad run kicad-cli project downgrade --target 10.0 -o "$S" robot-kart.kicad_pro 2>/dev/null && cp "$S/robot-kart.kicad_pcb" robot-kart.kicad_pcb
K="/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"
"$K" pcb drc --schematic-parity --severity-all -o tmp/drc10.rpt robot-kart.kicad_pcb >/dev/null & "$K" sch erc --severity-all -o tmp/erc10.rpt robot-kart.kicad_sch >/dev/null &
"$K" pcb render --side top --zoom 1.0 --width 1700 --height 1700 --background opaque -o robot-kart-ust.png robot-kart.kicad_pcb >/dev/null & "$K" pcb render --side bottom --zoom 1.0 --width 1700 --height 1700 --background opaque -o robot-kart-alt.png robot-kart.kicad_pcb >/dev/null & wait
grep -E '^\[|Found' tmp/drc10.rpt | sort | uniq -c; grep -iE '^\[|hata|error' tmp/erc10.rpt | sort | uniq -c
