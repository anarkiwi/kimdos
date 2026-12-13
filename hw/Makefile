# Runs inside the hw Docker image, in hw/: see docs/adapter.md.
NAME = kimdos-adapter
KICAD = kicad
OUT = build
NET = $(KICAD)/$(NAME).net
SCHNET = $(OUT)/$(NAME)-sch.net
SCH = $(KICAD)/$(NAME).kicad_sch
BOARD = $(KICAD)/$(NAME).kicad_pcb
LIBS = /usr/share/kicad/footprints $(KICAD)
SAME = python3 ../tools/kinet.py same
PCB = PYTHONPATH=../tools python3 pcb.py
SKIDL_FILES = adapter.erc adapter.log adapter_sklib.py
LAYOUT = $(OUT)/layout
FAB = $(OUT)/pcb
GERBER_LAYERS = F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts
# Printed after "rev" on the silkscreen: CI passes the short commit, a
# release its tag.
GITREV ?= dev
REV = -D GITREV=$(GITREV)
SVG = kicad-cli pcb export svg $(REV) --mode-single --page-size-mode 2 --exclude-drawing-sheet
PDF = kicad-cli pcb export pdf $(REV) --mode-single
RENDER = kicad-cli pcb render $(REV) --quality high --width 2000 --height 2000 --background opaque

.PHONY: all design pcb layout session erc render check board board-render clean
all: erc render check board board-render

# Regenerate the committed netlist and schematic from adapter.py.
design:
	python3 adapter.py --netlist $(NET) --schematic $(SCH)
	rm -f $(KICAD)/$(NAME)-erc.rpt $(SKIDL_FILES)

# A placed, unrouted board file: overwrites the layout.
pcb: $(SCHNET)
	$(PCB) models $(KICAD)/kimdos.3dshapes
	$(PCB) build $(NET) $(SCHNET) $(BOARD) --libraries $(LIBS)

# Place, autoroute with Freerouting and finish: the committed board.
layout: $(SCHNET)
	mkdir -p $(LAYOUT)
	$(PCB) models $(KICAD)/kimdos.3dshapes
	$(PCB) build $(NET) $(SCHNET) $(LAYOUT)/$(NAME).kicad_pcb --libraries $(LIBS)
	$(PCB) dsn $(LAYOUT)/$(NAME).kicad_pcb $(LAYOUT)/$(NAME).dsn
	java -jar $(FREEROUTING_JAR) -de $(LAYOUT)/$(NAME).dsn -do $(LAYOUT)/$(NAME).ses \
		--router.max_threads=8 --gui.enabled=false
	$(PCB) ses $(LAYOUT)/$(NAME).kicad_pcb $(LAYOUT)/$(NAME).ses $(BOARD)
	$(PCB) finish $(BOARD)

# The committed board rebuilt from the last session: placement and
# silkscreen edits that keep the copper, without routing again.
session: $(SCHNET)
	$(PCB) build $(NET) $(SCHNET) $(LAYOUT)/$(NAME).kicad_pcb --libraries $(LIBS)
	$(PCB) ses $(LAYOUT)/$(NAME).kicad_pcb $(LAYOUT)/$(NAME).ses $(BOARD)
	$(PCB) finish $(BOARD)

$(SCHNET): $(SCH)
	mkdir -p $(OUT)
	kicad-cli sch export netlist -o $@ $<

erc:
	mkdir -p $(OUT)
	kicad-cli sch erc --exit-code-violations -o $(OUT)/erc.rpt $(SCH)

render:
	mkdir -p $(OUT)/svg
	kicad-cli sch export pdf -o $(OUT)/$(NAME).pdf $(SCH)
	kicad-cli sch export svg -o $(OUT)/svg $(SCH)

# The committed files match adapter.py, and every footprint loads.
check:
	mkdir -p $(OUT)/fresh $(OUT)/board
	python3 adapter.py --netlist $(OUT)/fresh/$(NAME).net
	rm -f $(SKIDL_FILES)
	$(SAME) $(NET) $(OUT)/fresh/$(NAME).net
	kicad-cli sch export netlist -o $(SCHNET) $(SCH)
	$(SAME) $(NET) $(SCHNET)
	$(PCB) build $(NET) $(SCHNET) $(OUT)/board/$(NAME).kicad_pcb --libraries $(LIBS)
	$(PCB) models $(OUT)/board/kimdos.3dshapes
	diff -r $(KICAD)/kimdos.3dshapes $(OUT)/board/kimdos.3dshapes

# The committed layout: placement as pcb.py has it, DRC clean with schematic parity.
board:
	mkdir -p $(FAB)
	$(PCB) verify $(REV) $(BOARD)
	kicad-cli pcb drc $(REV) --schematic-parity --severity-all --exit-code-violations \
		-o $(FAB)/drc.rpt $(BOARD)

# Renders, layer plots, the mated drawing and the PCBWay package.
board-render:
	mkdir -p $(FAB)/gerber
	$(RENDER) --side top -o $(FAB)/$(NAME)-top.png $(BOARD)
	$(RENDER) --side bottom -o $(FAB)/$(NAME)-bottom.png $(BOARD)
	$(RENDER) --rotate 310,0,30 --perspective --zoom 0.9 -o $(FAB)/$(NAME)-3d.png $(BOARD)
	$(SVG) -l F.Cu,F.SilkS,Edge.Cuts -o $(FAB)/$(NAME)-front.svg $(BOARD)
	$(SVG) -l B.Cu,B.SilkS,Edge.Cuts -o $(FAB)/$(NAME)-back.svg $(BOARD)
	$(SVG) -l Edge.Cuts -o $(FAB)/$(NAME)-edge.svg $(BOARD)
	$(SVG) -l F.Fab,F.CrtYd,Edge.Cuts -o $(FAB)/$(NAME)-fab.svg $(BOARD)
	$(PDF) -l F.Cu,F.SilkS,Edge.Cuts -o $(FAB)/$(NAME)-front.pdf $(BOARD)
	$(PDF) -l B.Cu,B.SilkS,Edge.Cuts -o $(FAB)/$(NAME)-back.pdf $(BOARD)
	$(PDF) -l Edge.Cuts -o $(FAB)/$(NAME)-edge.pdf $(BOARD)
	$(PDF) -l F.Fab,F.CrtYd,Edge.Cuts -o $(FAB)/$(NAME)-fab.pdf $(BOARD)
	$(PDF) --include-border-title -l F.Fab,F.SilkS,Edge.Cuts \
		-o $(FAB)/$(NAME)-assembly.pdf $(BOARD)
	python3 ../tools/mate.py $(BOARD) $(FAB)/$(NAME)-mated.svg > $(FAB)/mate.txt
	rm -rf $(FAB)/gerber $(FAB)/$(NAME)-gerbers.zip
	mkdir -p $(FAB)/gerber
	kicad-cli pcb export gerbers $(REV) -l $(GERBER_LAYERS) -o $(FAB)/gerber/ $(BOARD)
	kicad-cli pcb export drill --format excellon --excellon-units mm \
		--excellon-separate-th -o $(FAB)/gerber/ $(BOARD)
	cd $(FAB)/gerber && zip -q -X ../$(NAME)-gerbers.zip *

clean:
	rm -rf $(OUT)
