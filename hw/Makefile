# Runs inside the hw Docker image, in hw/: see docs/adapter.md.
NAME = kimdos-adapter
KICAD = kicad
OUT = build
NET = $(KICAD)/$(NAME).net
SCH = $(KICAD)/$(NAME).kicad_sch
LIBS = /usr/share/kicad/footprints $(KICAD)
SAME = python3 ../tools/kinet.py same
SKIDL_FILES = adapter.erc adapter.log adapter_sklib.py

.PHONY: all design pcb erc render check clean
all: erc render check

# Regenerate the committed netlist and schematic from adapter.py.
design:
	python3 adapter.py --netlist $(NET) --schematic $(SCH)
	rm -f $(KICAD)/$(NAME)-erc.rpt $(SKIDL_FILES)

# A fresh board file: overwrites any layout.
pcb:
	PYTHONPATH=../tools python3 pcb.py $(NET) $(KICAD)/$(NAME).kicad_pcb --libraries $(LIBS)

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
	kicad-cli sch export netlist -o $(OUT)/$(NAME)-sch.net $(SCH)
	$(SAME) $(NET) $(OUT)/$(NAME)-sch.net
	PYTHONPATH=../tools python3 pcb.py $(NET) $(OUT)/board/$(NAME).kicad_pcb --libraries $(LIBS)

clean:
	rm -rf $(OUT)
