#!/bin/sh
# Placed board and a layer preview PDF: sh preview.sh (in the hw image, in hw/).
set -e
mkdir -p build/layout
cp -r kicad/kimdos-adapter.kicad_pro kicad/kimdos-adapter.kicad_dru kicad/fp-lib-table kicad/kimdos.pretty build/layout/
kicad-cli sch export netlist -o build/kimdos-adapter-sch.net kicad/kimdos-adapter.kicad_sch >/dev/null
PYTHONPATH=../tools python3 pcb.py build kicad/kimdos-adapter.net build/kimdos-adapter-sch.net build/layout/kimdos-adapter.kicad_pcb --libraries /usr/share/kicad/footprints kicad
kicad-cli pcb export pdf --mode-single -l F.Fab,F.CrtYd,F.SilkS,Edge.Cuts,F.Cu -o build/layout/preview.pdf build/layout/kimdos-adapter.kicad_pcb
kicad-cli pcb drc --format json -o build/layout/drc.json build/layout/kimdos-adapter.kicad_pcb >/dev/null
python3 drcsummary.py build/layout/drc.json
PYTHONPATH=../tools python3 pcb.py verify build/layout/kimdos-adapter.kicad_pcb || echo "verify: failed"
