# Adapter design files

The provisional schematic of the PAL-II adapter scoped in [pcb.md](pcb.md),
as code, with its BOM and checks. Layout is not done; the board file holds
the footprints and fabrication rules to start it from.

| Path | |
| --- | --- |
| `hw/adapter.py` | the design in [SKiDL](https://github.com/devbisme/skidl): parts, footprints and nets, the source of truth |
| `hw/kicad/kimdos-adapter.net` | its KiCad netlist (generated, committed) |
| `hw/kicad/kimdos-adapter*.kicad_sch` | the KiCad 9 schematic, one sheet per block (generated, committed) |
| `hw/kicad/kimdos-adapter.kicad_pro` | the project: board design rules, net classes, ERC settings |
| `hw/kicad/kimdos-adapter.kicad_pcb` | 2-layer 1.6 mm board with every footprint, unplaced and unrouted |
| `hw/kicad/kimdos.pretty` | footprints not in KiCad's libraries (the DIN-6 socket) |
| `hw/pcb.py` | writes the board file from the netlist and sets the rules |
| `hw/bom.csv` | preliminary BOM, DigiKey part numbers |
| `hw/Dockerfile`, `hw/requirements.txt` | KiCad 9 (`kicad/kicad:9.0`) with SKiDL and schematizer, pinned |
| `tools/kinet.py` | KiCad netlist reader and comparison |
| `tools/netsim.py` | switch-level circuit evaluator |
| `tests/adapter_world.py`, `tests/test_adapter.py` | the netlist against the PAL-II, kimulator and the control table |

All symbols and footprints are KiCad 9's own except the DIN-6 socket.

## Building

```sh
docker build -t kimdos-hw hw
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work kimdos-hw make           # ERC, render, check
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work kimdos-hw make design    # after editing adapter.py
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work kimdos-hw make pcb       # a fresh board file
```

Outputs go to `hw/build/` (gitignored): `kimdos-adapter.pdf`, `svg/` (a page
per sheet), `erc.rpt`. `make pcb` overwrites the board file, so after
layout starts only `design` is rerun and KiCad's "Update PCB from
Schematic" carries changes to the board.

`make` (the CI `hw` job) runs:

1. `kicad-cli sch erc --exit-code-violations`: no errors or warnings.
2. `kicad-cli sch export pdf` and `svg`.
3. `adapter.py` again into `build/fresh/`; its netlist must have the same
   parts, footprints and connectivity as the committed one.
4. `kicad-cli sch export netlist` from the committed schematic; the same
   comparison, so the drawing and the design agree.
5. A board from the committed netlist, which fails if any footprint does
   not load.

The CI job uploads the PDF, SVGs, ERC report and BOM as the `adapter`
artifact.

## Rendering

SKiDL 3.0 hands schematic drawing to [schematizer](https://pypi.org/project/schematizer/),
which writes KiCad 9 sheets directly (`generate_schematic`, seeded, with
labels for hard-to-route nets and its own netlist check through
`kicad-cli`). With a `.kicad_sch` available, kicad-cli does ERC and plots,
so netlistsvg is not used. Each `SubCircuit` (power, pal, iec, serial) is a
sheet. Drawing is automatic and only roughly tidy; connectivity is what the
checks hold to.

Regenerated sheets differ from the committed ones in element order only,
so the checks compare netlists, not bytes.

## Board rules

PCBWay standard PCB, 2 layers, FR-4, 1.6 mm, 1 oz, from
[pcbway.com/capabilities.html](https://www.pcbway.com/capabilities.html)
(read 2026-12-13). The KiCad minimums are set at PCBWay's no-extra-cost
limits; the net classes are what to lay out with.

| Rule | KiCad | PCBWay |
| --- | --- | --- |
| Minimum track | 0.10 mm | 0.1 mm (4 mil) |
| Minimum clearance | 0.10 mm | 0.1 mm (4 mil) |
| Minimum drill | 0.20 mm | 0.15-6.0 mm; below 0.2 mm costs extra |
| Minimum annular ring | 0.15 mm | 0.15 mm (6 mil) |
| Minimum via | 0.50 mm | drill + 2 x ring |
| Hole to hole | 0.40 mm | 16 mil component holes (advanced table) |
| Copper to edge | 0.30 mm | 0.25 mm milled (advanced table) |
| Silkscreen line | 0.15 mm | 0.15 mm character width |
| Silkscreen text height | 0.80 mm | 0.8 mm |
| Solder mask web | 0.10 mm | 4 mil (advanced table) |
| Board thickness | 1.6 mm | 0.2-3.2 mm |
| Default net class | 0.25 mm track, 0.2 mm clearance, 0.8/0.4 mm via | |
| Power net class (VIN, VIN_SW, +5V, GND) | 1.0 mm track, 0.3 mm clearance, 1.0/0.5 mm via | |

## Tests

`tests/test_adapter.py` reads the committed netlist and board file; none of
it imports `adapter.py`. `tests/adapter_world.py` wires the netlist to
models of what it plugs into, each taken from outside the design:

- **PAL-II header pads.** From the right-angle header's geometry in the
  board file: the numbered row is the pad column further from the pin
  tips, as [pcb.md](pcb.md) requires.
- **PAL-II.** The netlist `tools/pdfnet.py` extracts from its schematic:
  application 6532 port A, VCC/GND, the 74LS00 TTY gate (A-T inputs, A-U
  output), the keypad 6532 PA0 on A-21 and a 74LS145 row on A-V, N/P/R/S
  unconnected, and 6502 NMI/RES on E-6/E-7. Electrically: 6532 port pins
  (low 250 ohm, high and input a 26k pull-up), 3K3 RES and NMI pull-ups,
  74LS00 input and output models.
- **CP2102N Friend.** Adafruit's header pinout; push-pull TXD, RTS, DTR;
  open-drain GPIOs with a weak pull-up; every I/O pin clamped to VIO; VIO
  at 3.3 V or, unplugged, 0 V. Inputs read low below 0.6 V and high above
  VIO - 0.6 V.
- **Drive.** Open collector pulls on the uIEC header's CLK and DATA.

`tools/netsim.py` solves the circuit: resistors and capacitors linear;
diodes, BJT junctions and the 7406 gates as switches with fixed drops
(silicon 0.65 V, Schottky 0.3 V, LED 2.0 V), their states iterated until
consistent. A conducting transistor must be saturated with hFE 40; TTL
inputs read low below 0.8 V and high above 2.0 V, and a level between is
an error. Capacitors integrate by backward Euler for the RC checks.

| Test | Checks |
| --- | --- |
| `test_connector_*`, `test_flying_lead_nets` | every used A pin against the PAL-II netlist: the 7406 inputs are the application 6532's PA3/PA4/PA5 and drive ATN/CLK/DATA (DIN pins 3/4/5), CLK/DATA reach PA6/PA7, PA0/PA1 go only to jumpers, A-T is an open collector, A-U a Schottky, the TTY jumper joins A-21 and A-V, the 13 used pins and nothing else |
| `test_port_wiring_matches_default` | all 65536 port A output/direction pairs (256 pin states) and every drive pull: the lines the netlist drives and the byte port A reads equal `kimulator.sim.Wiring` |
| `test_port_outputs_on_input_pins_fight_the_bus` | PA6 or PA7 as an output low leaves CLK or DATA between levels (the default `Wiring` ignores port A outputs on PA6/PA7; KIMDOS never makes them outputs) |
| `test_shell_on_netlist_wiring`, `test_no_device_on_netlist_wiring` | the shell's load, save, verify, directory and status on `Kim(wiring=NetlistWiring())`, JiffyDOS off, LPC and AVR, `drive.errors` empty |
| `test_control_table` | every IO2, IO3, DTR, RTS level, module powered and not, RST-to-IEC jumper off and on: RST, NMI and IEC RESET as the table in pcb.md, all transistors saturated, no module pin above VIO + 0.3 V |
| `test_one_hot_glitch_ignored`, `test_drive_reset_pulse`, `test_module_plug_in_does_not_reset_drive` | the RC decode in time |
| `test_control_recovery` | each distinct asserted set (RST, NMI, IEC RESET, with and without the jumper) applied to kimulator with `Kim.reset()`, `Kim.nmi()` and `Bus.set_reset()`; then the shell loads, saves and lists with `drive.errors` empty |
| `test_tty_kybd`, `test_tty_ptr` | TXD mark/space to A-T levels, A-T at mark with the module unplugged, A-U to RXD levels, RXD never above VIO |
| `test_modem_inputs` | DCD, DSR, CTS, RI pin levels from board power, PA0, PA1 and ATN |
| `test_bom_matches_netlist`, `test_through_hole_only`, `test_board_rules` | every part in the BOM with its value and footprint; every footprint and pad through-hole; rules at least PCBWay's limits, 2 copper layers, 1.6 mm |

## BOM

`hw/bom.csv`: references, quantity, value, description, footprint,
manufacturer, part number, DigiKey part number, notes. Every manufacturer
and DigiKey number was checked active and through-hole on DigiKey
(2026-12-13). Parts not in the netlist: the DIP-14 socket, four jumper
shunts, the CP2102N Friend, and the flying lead's two housings with two
female and two male crimp pins (bought in packs). The DIN-6 footprint and
its pin numbering are drawn from Cliff's datasheet and are unverified
against a part.
