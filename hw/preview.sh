#!/bin/sh
# Placed board and a layer preview PDF: sh preview.sh (in the hw image, in hw/).
set -e
mkdir -p build/layout
cp kicad/kimdos-adapter.kicad_pro build/layout/
kicad-cli sch export netlist -o build/kimdos-adapter-sch.net kicad/kimdos-adapter.kicad_sch >/dev/null
PYTHONPATH=../tools python3 pcb.py build kicad/kimdos-adapter.net build/kimdos-adapter-sch.net build/layout/kimdos-adapter.kicad_pcb --libraries /usr/share/kicad/footprints kicad
kicad-cli pcb export pdf --mode-single -l F.Fab,F.CrtYd,F.SilkS,Edge.Cuts,F.Cu -o build/layout/preview.pdf build/layout/kimdos-adapter.kicad_pcb
kicad-cli pcb drc --format json -o build/layout/drc.json build/layout/kimdos-adapter.kicad_pcb >/dev/null
python3 -c "
import json, collections
d = json.load(open('build/layout/drc.json'))
c = collections.Counter(v['type'] for v in d['violations'])
print(dict(c), 'unconnected', len(d['unconnected_items']))
for v in d['violations']:
    if v['type'] in ('courtyards_overlap', 'pth_inside_courtyard', 'npth_inside_courtyard', 'copper_edge_clearance', 'hole_clearance', 'clearance'):
        print(v['type'], [i['description'] for i in v['items']])
"
