# Adapter PCB

The schematic, BOM, board rules and checks are in [adapter.md](adapter.md);
the layout is under [Layout](#layout); ordering, assembly and bring-up are
in [build.md](build.md).

A through-hole board for the PAL-II that carries the IEC adapter described in
[hardware.md](hardware.md), a uIEC/SD 3.2, a USB serial module for the TTY,
5 V power, and serial-controlled reset of the PAL-II and the drive. It plugs
into the PAL-II Application connector; a three-way flying lead reaches RST,
NMI and GND on the Expansion connector, which the Application connector does not
carry.

References: [PAL-II User Manual](http://pal2.aibs.ws/assets/PAL-II_User_Manual.pdf),
[PAL-II schematic](http://pal2.aibs.ws/assets/Schematic.pdf) (rev 3).

## PAL-II connections

The PAL-II Application (A, J2) and Expansion (E, J1) connectors are 2x22
2.54 mm female right-angle headers ("2x22 P2.54mm Horizontal connector" in
its BOM) on its left edge, E above A. The board mates A with a 2x22 male
right-angle header and lies flat beside the PAL-II.

Geometry from the PAL-II's KiCad interactive BOM
([pal2.aibs.ws/ibom](http://pal2.aibs.ws/ibom)), in its board coordinates,
mm, y down:

| | |
| --- | --- |
| Board outline | x 86.30-254.27, y 22.20-240.60 (167.97 x 218.40) |
| J2 (A) pads | pins 1-22 at x 94.995, letters A-Z at x 92.455; row n at y 175.00 + 2.54 n |
| J1 (E) pads | the same columns; row n at y 34.37 + 2.54 n |
| Socket bodies | from x 81.92, overhanging the board edge by 4.38 |

A-1 and A-A share the first row. The numbered column is the one further
from the board edge, which the right-angle socket brings out as its upper
row. E-6/E-7 are at y 47.07/49.61, 125.39 above A-1, which sets the flying
lead length. The adapter header is the mirror image: numbered row in the
column further from its own edge.

| Pin | Signal | Use |
| --- | --- | --- |
| A-1 | GND | ground |
| A-A | VCC | +5 V to the PAL-II from the board |
| A-2, A-5, A-6 | PA3, PA4, PA5 | 7406 inputs: ATN, CLK, DATA out |
| A-7, A-8 | PA6, PA7 | CLK, DATA in |
| A-14, A-4 | PA0, PA1 | optional status bits to the serial module (jumpers) |
| A-T | TTL KYBD in | serial module TXD |
| A-U | TTL PTR out | serial module RXD |
| A-21, A-V | KB Col A, KB Row 3 | jumper: TTY mode |
| E-6 | NMI | flying lead |
| E-7 | RST | flying lead |
| E-22 | GND | flying lead return |

A-K, A-L and A-M (decode enable, 8K7 select) are left unconnected. From the
PAL-II netlist (`tools/pdfnet.py`, [pdfnet.md](pdfnet.md)): RESET (E-7) is
U1.40, U2.34, U3.34, the 3K3 pull-up R1 and the LM556 DIS output U13.13, the
556's Q outputs being unused; NMI (E-6) is U1.6, the 3K3 pull-up R4, the
other DIS output U13.1 and the SST switch SW3, which joins it to the 74LS38
single-step gate. Both are wired-OR lines, so the board pulls them low with
open-collector outputs and fights no driver. The 556 is triggered only by the
RS and ST keys: the PAL-II has no power-on reset. A-T drives both inputs of a
74LS00 gate (U24.4/5) and A-U is a 74LS00 totem-pole output (U24.8).

## uIEC/SD 3.2 header

A 1x13 2.54 mm vertical female socket, J2. The uIEC/SD 3.2 has male pins
and stands vertically in it, its pin 1 at J2 pin 1. Its board reaches about
2.0 mm past pin 1 and 2.7 mm past pin 13 along the row, and is about 38 mm
tall with the SD slot and the PWR/ACT LEDs on its top edge. Stood in J2 with
pin 1 to the left, the SD card goes in from above and the LEDs face up, so
either facing works.

| Pin | Signal | Board |
| --- | --- | --- |
| 1 | GND | GND |
| 2 | +5 V | +5 V |
| 3 | RESET | IEC RESET |
| 4 | SRQ | n/c |
| 5 | CLK | CLK |
| 6 | DATA | DATA |
| 7 | ATN | ATN |
| 8-10 | SW0-SW2 | n/c |
| 11, 12 | TXD, RXD | debug header |
| 13 | reserved | n/c |

A DIN-6 socket on the same bus takes a cabled drive (1541, other SD2IEC).

## uIEC/SD in sd2iec

The uIEC/SD 3.x runs sd2iec hardware variant 7 (`config-uIEC3`, ATmega1281
at 8 MHz, bootloader). The firmware has no IEC RESET input: header pin 3 is
the microcontroller's hardware reset, so IEC RESET low restarts the uIEC
through its bootloader whatever state the firmware is in. Its bus inputs
(PB4-PB7) and open-drain outputs (PD4-PD7, through its 74LVC06) are
separate pins.

At start `iec_init()` holds DATA low if ATN is already low, and the main loop
treats a low ATN as a command in progress until ATN is released. A uIEC
reset while the 7406 holds the bus low after a PAL-II reset therefore waits
with DATA low until KIMDOS releases ATN, then idles.

## Blocks

| Block | Parts |
| --- | --- |
| IEC driver | 7406 (DIP-14), 1K pull-ups on ATN, CLK, DATA, RESET; 100 nF |
| Serial | [Adafruit CP2102N Friend](https://www.adafruit.com/product/5335) on two 1x8 female headers |
| Module interface | 2N3906/2N3904 pairs, 2N3904 one-hot decode with RC filter, 2N3904 inverters on the module inputs |
| Power | USB-B receptacle used for power only, SPDT toggle (5 A), MF-RHT500 polyfuse, 470 uF, power LED |
| Jumpers | TTY mode, PA0/PA1 status, RST to IEC RESET |
| Flying lead | 1x3 header (NMI, RST, GND) to E-6/E-7 and E-22 |

The 7406 keeps the existing polarity: writing 1 to PA3-PA5 asserts the line,
and from reset until KIMDOS runs the 6532's pull-ups hold all three lines
low. A non-inverting driver would release the bus at reset but needs the
library's polarity changed; pull-downs cannot fix it, as a 6532 port A pin
in input mode and driving high are both only its internal pull-up.

A drive power switch is not needed: IEC RESET is a hardware reset of the
uIEC.

## Serial module interface

From Adafruit's Eagle design
([Adafruit-CP2102N-Friend-PCB](https://github.com/adafruit/Adafruit-CP2102N-Friend-PCB)):
a CP2102N in QFN24 with VDD and VIO both on its 3.3 V regulator, fed from
USB VBUS. GPIO0 and GPIO1 drive the red and green LEDs; GPIO2 and GPIO3 go
only to the control header. The module is 17.78 x 27.94 mm with the two 1x8
headers 12.70 mm apart on the 2.54 mm grid; the FTDI 1x6 header along one
end is not used.

| Header | Pin 1-8 |
| --- | --- |
| Modem (JP2) | CTS, RTS, RXD, TXD, DSR, DTR, DCD, RI |
| Control (JP4) | VBUS, 3.3V, GND, RST, GPIO3, GPIO2, #SUSPEND, SUSPEND |

From the CP2102N data sheet: the GPIOs default to open-drain inputs with
latch 1 and a 10-30 uA pull-up, and float high during a device reset; the
absolute maximum on any I/O pin is 5.8 V only while VIO is above 3.3 V, and
VIO + 2.5 V otherwise. With USB unplugged VIO is 0 V while the board and
PAL-II stay powered, so no 5 V signal connects to the module directly and
nothing it drives may act when it is unpowered. The module's VBUS pin is not
connected to the board's 5 V; its 3.3 V pin powers the module side of the
interface.

| Direction | Circuit |
| --- | --- |
| Module output to an open-collector line | 2N3906, emitter on the module's 3.3 V, base through a resistor from the pin with a base-emitter resistor holding it off against the pin's weak pull-up; its collector drives a 2N3904 that pulls the line low. Pin low asserts; pin high, or the module unpowered, releases. |
| PAL-II TTY PTR (A-U) to RXD | two 2N3904 inverters in series: A-U through 47K/47K to the first base, its collector (10K to 3.3 V) through 47K/47K to the second, whose collector is RXD with 10K to 3.3 V. |
| TXD to PAL-II TTY KYBD (A-T) | A 2N3906/2N3904 pair as above pulls A-T low on a space; A-T has a 4K7 pull-up to 5 V, so it idles at mark when the module is unpowered. |
| 5 V lines to DSR, CTS, RI | a 2N3904 inverter: base through 47K from the line with 47K to ground, collector on the input with 10K to the module's 3.3 V. |
| Board 5 V to DCD | 2N3904, base from 5 V through a 10K/10K divider, collector on DCD pulled up to the module's 3.3 V. |

## Serial control

| Module | Effect |
| --- | --- |
| IO2 low | PAL-II RST |
| IO3 low | PAL-II NMI (ST) |
| DTR asserted, RTS not | IEC RESET (drive only) |
| RTS asserted, DTR not | nothing (spare) |
| DTR and RTS both or neither | nothing (opening and closing the port) |

IO2 and IO3 are CP2102N GPIOs. The Linux `cp210x` driver exposes the
CP2102N's GPIOs as a gpiochip, reads the pin modes from the chip's factory
configuration, and marks pins assigned to alternate functions (such as the
TX/RX LEDs) unusable; open-drain pins whose reset latch is 1 power up high
and are reported as inputs. Opening and closing the port does not change
them. The DTR/RTS pair is decoded as on ESP32 auto-reset circuits: `cp210x`
sets DTR and RTS in one request when the port opens and closes, so that does
nothing. An RC filter on the decoded output ignores the brief one-hot state
of software that sets DTR and RTS in two steps; control software sets both
in one `TIOCMSET`. With the jumper fitted, PAL-II RST also drives IEC RESET,
through a Schottky so a drive reset does not reset the PAL-II.

| Module input | Pin low when | Modem bit set when |
| --- | --- | --- |
| DCD | board 5 V present | board 5 V present |
| DSR | PA0 high (jumper) | PA0 high |
| CTS | PA1 high (jumper) | PA1 high |
| RI | ATN released (PA3 low) | ATN released |

The modem inputs are active low at the pin, so a status bit reads set when
its pin is low. The inverters make DSR and CTS follow PA0 and PA1 directly
and RI read set while ATN is released; with the jumper off, or the board off,
DSR and CTS read clear.

A Schottky from the line pulling a 3.3 V pull-up down to a TTL low is not
enough: by data sheet maxima it reaches 0.4 V (LS VOL) + 0.25 V (BAT85 VF at
0.1 mA) = 0.65 V, above the CP2102N's 0.6 V VIL; no small Schottky gets under
it. A saturated 2N3904 is at most 0.2 V (VCE(sat) at 10 mA/1 mA), leaving
0.4 V of margin, and `test_modem_inputs_worst_case` checks that corner with
the driving line at its data sheet VOL max and VOH min.

The decode is a 2N3904 with its base through 10K from RTS and its emitter on
DTR; its collector pulls the filter node, 4K7 into 4.7 uF to the module's
3.3 V, which drives a 2N3906/2N3904 stage with a 10K/4K7 base divider so it
turns on below about 1.3 V. In the evaluator ([adapter.md](adapter.md)) IEC
RESET asserts about 31 ms after DTR alone is asserted and releases about
10 ms after it is not, and one-hot states up to 20 ms do nothing; control
software holds DTR alone for at least 100 ms. The capacitor goes to 3.3 V,
not ground, so the node follows the module's supply when USB is plugged in
and the drive is not reset then.

## Component values

| Part | Value | Reason |
| --- | --- | --- |
| ATN, CLK, DATA, RESET pull-ups | 1K | as the existing adapter; 5 mA into a 7406 output (40 mA rated) |
| A-T pull-up | 4K7 | mark with the module unplugged; 1 mA plus two LS inputs into the 2N3904 |
| 2N3906 base / base-emitter | 10K / 10K | pin low gives about 0.2 mA base current and sinks 0.33 mA; floating pin holds it off |
| 2N3904 base / base-emitter | 4K7 / 10K | about 0.5 mA base current; with hFE 40 it sinks 20 mA against at most 6.5 mA (IEC RESET 1K and PAL-II RES 3K3 with the jumper) |
| Decode base, filter | 10K; 4K7, 4.7 uF, 10K/4K7 divider | as above |
| Module input pull-ups, inverter bases | 10K to 3.3 V; 47K/47K | 0.33 mA collector current; a 2.4 V high gives 30 uA base current (hFE 11 needed), a 0.4 V low stays under the 0.65 V VBE |
| LED resistor | 1K | about 3 mA |
| Polyfuse | MF-RHT500: 5.0 A hold, 45 mOhm R1max | for the supply drop, see below |
| Bulk capacitor | 470 uF 16 V | as scoped |

## Decisions

- **Power entry.** A through-hole USB-B receptacle (Same Sky UJ2-BH-1-TH,
  1 A per contact, 30 mOhm max) on the left edge, used for VBUS and GND
  only; D+ and D- are unconnected so a negotiating charger stays at 5 V, and
  the shell is on GND. Its layout matches KiCad's
  `USB_B_OST_USB-B1HSxx_Horizontal` (four 0.92 mm holes on 2.50 x 2.00 mm,
  shield holes 2.30 mm, 12.04 mm apart): round holes, no slots. There is no
  over-voltage or reverse-polarity protection: USB cannot be reversed, and a
  USB charger is the only supply. The PJ-063AH and PJ-102AH jacks it
  replaces both have a 2.0 mm centre pin by their data sheets.
- **Switch.** E-Switch 100SP1T1B4M2QE, SPDT toggle, 5 A, 10 mOhm max (the
  1 A, 100 mOhm push switch before it was under-rated); its footprint is in
  `hw/kicad/kimdos.pretty` from the E-Switch M2 drawing.
- **Supply drop.** 5.0 V at J5 must give at least 4.85 V at A-A at 0.8 A,
  0.1 V above the TTL and NMOS parts' 4.75 V minimum. The cable drops before
  J5, so the charger must hold 5.1 V or more at its plug ([build.md](build.md)).
  The worst-case series resistance is the USB contacts 60, SW1 10, F1 45,
  tracks 12 (computed from the routed copper by `kiboard.Board.resistance`),
  the GND pour 2 and the A-A/A-1 contacts 40 mOhm: 169 mOhm, 0.135 V, 4.865
  V. MF-RHT200 (110 mOhm) gives 4.81 V. No polyfuse trips on a 2-3 A
  charger, so a short is limited by the charger itself; F1 only adds
  protection on a supply that can source more. [build.md](build.md#power-supply)
  gives the supply and cable needed.
- **DCD.** A Schottky from the 5 V rail let the module's 3.3 V back-feed a
  switched-off board through DCD's own pull-up and leave DCD between
  levels, so DCD comes from an NPN, which also makes it read set while the
  board is on. The DSR, CTS, RI and RXD inverters back-feed a switched-off
  PAL-II only through a collector-base junction and 57K, under 0.1 mA.
- **7406.** KiCad has no 7406 symbol; the 74LS06 symbol has the same
  pinout. The three spare gates have their inputs grounded.
- **uIEC debug.** Header pins 11 and 12 go to a 1x3 header with GND.
- **DIN-6 socket.** Cliff FM6726 (screened, 240 degree, right angle); its
  footprint is in `hw/kicad/kimdos.pretty`, with the screen tabs on GND.
  See [DIN-6 pinout](#din-6-pinout).
- **PA6 and PA7.** Made outputs and written low, they would fight the 1K
  pull-ups and leave CLK or DATA between levels; KIMDOS never does.

## DIN-6 pinout

From the Cliff screened DIN datasheet
([screeneddins.pdf](https://www.cliffuk.co.uk/products/dins/screeneddins.pdf),
page 1). Its PC layout is a bottom view with the front face on the left:
contact columns 12.50, 15.00 and 17.50 mm from the face, 1.5 mm drills,
screen tabs 2.5-3.0 mm from the face and 5.00 mm apart. The footprint is the
top view, the drawing mirrored about the centre line. Facing the socket, IEC
pin 1 is on the viewer's right, as on Pi1541io, pal1gadgets and
XUM1541-Pro-Micro boards; the silkscreen marks pin 1 beside its pad.

| IEC pin | Signal | Cliff contact | From face | Looking into the socket |
| --- | --- | --- | --- | --- |
| 1 | SRQ (not connected) | 6 | 17.5 mm | upper right |
| 2 | GND | 4 | 15.0 mm | lower right |
| 3 | ATN | 2 | 12.5 mm | bottom |
| 4 | CLK | 5 | 15.0 mm | lower left |
| 5 | DATA | 7 | 17.5 mm | upper left |
| 6 | RESET | 8 | 17.5 mm | centre |

`test_din_footprint_matches_cliff_drawing` holds the datasheet coordinates
and this map, mirrors them and compares the footprint's pads.

## Layout

`hw/kicad/kimdos-adapter.kicad_pcb`: 100.0 x 96.0 mm, 3 mm corner radius,
2 layers, FR-4 1.6 mm, 1 oz, GND poured on both layers and stitched with
1.0/0.5 mm vias on a 5.08 mm grid. Board coordinates below are mm from the
top-left corner, y down; "mated" coordinates are the PAL-II's.

Renders, plots, the mated drawing and Gerbers are CI artifacts
(`hw/build/pcb/`, [adapter.md](adapter.md#building)), not committed.

### Mating

`tools/mate.py` holds the mating parameters, each marked "datasheet" or
"to measure"; the socket face offset, socket depth and row heights are still
to measure, and the standoff length follows from them.

The adapter lies coplanar to the left of the PAL-II, its right edge facing
the PAL-II's left edge.

| | |
| --- | --- |
| Header | Sullins PBC36DBAN cut to 2x22, right angle, 5.84 mm (0.230") mating posts; KiCad `PinHeader_2x22_P2.54mm_Horizontal` at rotation 0 |
| Header position | pad 1 at board (93.42, 39.0); by the Sullins drawing the body face is 6.10 mm (0.240") from the far row, 0.48 mm inside the right edge, and the posts overhang it |
| Rows | pad 2k-1 (numbered row k) in the column further from the adapter's edge, pad 2k (letter) nearer: the mirror of the PAL-II socket |
| PAL-II socket | opening face at mated x 82.425, 12.57 mm from its numbered pads: KiCad's socket body until measured |
| Insertion | `tools/mate.py` derives it: the smaller of the post length (5.84 mm) and the socket depth (6.35 mm until measured), so 5.84 mm, with the header body on the socket face |
| Board gap | 3.395 mm between the adapter's right edge and the PAL-II's left edge; the adapter edge projects 0.48 mm under the socket face |
| Adapter in mated coordinates | x -17.095 to 82.905, y 136.0 to 232.0 |
| J1 Expansion socket | its courtyard ends at mated y 89.5; the adapter starts 46.5 mm below it |
| Mounting | four M3 (3.2 mm) plated holes on GND, 4 mm in from the corners except (86, 92), moved off the header |
| Standoffs | PAL-II standoff + h_PAL - h_adapter, the lower rows' heights above each board, so the header is straight; all three to measure ([build.md](build.md#check-at-assembly)) |
| Flying lead | J6 at board (84.5, 4), top right; 94 mm in a straight line to E-6/E-7, so a 120 mm lead, and 80 mm to E-22 |

`hw/build/pcb/kimdos-adapter-mated.svg` (`tools/mate.py`) draws both
boards, the sockets and the lead. Samtec's TSW header has a "-NA" option for
the same coplanar mating with its SSW-RA socket, if the Sullins posts do not
seat.

### Placement

- **Left edge, facing out:** USB-B power J5 (top), the CP2102N Friend's
  USB-C (J8/J4 put the module's USB end on the edge), the DIN-6 J3
  (bottom).
- **Top band:** the toggle SW1, F1, the 470 uF and the power LED along a
  locked power rail from J5 to J1; J6 at the top right towards the Expansion
  connector.
- **Middle:** the module input inverters and DCD in two columns east of the
  module, the RTS/DTR decode and its filter by the header, the IO2/IO3
  stages south of the module, the TXD stage by the TTY rows of the header.
- **Bottom:** the 7406 in a DIP-14 socket with its 100 nF beside it, the
  four 1K pull-ups, the RST-to-IEC jumper and Schottky, and the uIEC/SD
  header J2 along the bottom edge with its debug header J7, whose courtyard
  is 2 mm or more past the uIEC's board along the row
  (`test_debug_header_clears_the_uiec`). The uIEC stands vertically in J2;
  its 35 x 2 mm footprint is on F.Fab and nothing tall is above it.
- **Jumpers:** JP1 (TTY), JP2 (PA0>DSR), JP3 (PA1>CTS) beside the header
  rows they join, labelled with their function.
- **Silkscreen:** all text 1.0 mm or taller. Connector names, header row
  ends 1/A and 22/Z, PAL-II APPLICATION, jumper functions, NMI RST GND and
  E-6 E-7 E-22 at J6, "1 GND" at J2 pin 1 (the uIEC fits either facing,
  so no arrow), the DIN pin 1, USB-B 5V and POWER, the module outline,
  board name, "rev 1" and the build's commit, and a box for PCBWay's order
  number, labelled "order no." below it. No text's box meets another
  text, a pad, or another footprint's silkscreen (`pcb.py verify`).

### Routing

Freerouting 2.6.0 in the hw image, headless: `pcb.py` places every footprint
and writes the rules, KiCad exports Specctra DSN, Freerouting routes it, the
session is imported back, then `pcb.py finish` fills the GND zones, adds
stitching vias where both pours are solid and refills. Before routing,
`pcb.py` lays the supply as locked rails (VBUS 2.5 mm, VIN_SW 3.0 mm, +5V
4.0 mm on both layers along the top and 2.5 mm down to A-A); `finish` splits
a rail where a routed track ends on it. Other power tracks (VBUS, VIN_SW,
+5V, GND) are 1.0 mm, signals 0.25 mm, both with 0.2 mm clearance. The
result: 424 track segments, 2788 mm of track and 94 vias including
stitching. Tracks to the header's letter column pass between the
numbered pads; there is no other way in.

Freerouting is not reproducible run to run, so the routed board is
committed and CI checks it rather than routing again.

### Regenerating

```sh
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work kimdos-hw make layout
```

places, routes and finishes into the committed board. `make session`
rebuilds the committed board from the last routing session (placement,
silkscreen and model edits that keep the copper) without routing again. After editing
`PLACE`, the texts or the rules in `hw/pcb.py`, run it and commit the board;
`make board` fails if a footprint is not where `PLACE` says. `hw/preview.sh`
builds the placed, unrouted board and prints its DRC counts, for trying
placements.

### Status

`kicad-cli pcb drc --schematic-parity --severity-all`: 0 violations, 0
unconnected, 0 parity issues, with `lib_footprint_mismatch` at its default
severity: the footprints are the library's own. `silk_overlap` and
`silk_over_copper` are errors (`DRC_ERRORS` in `hw/pcb.py`). KiCad compares
the glyphs, so a letter sitting in the gap of another text passes it;
`pcb.py verify` compares the texts' boxes as well. J1's and J5's silkscreen
runs to the board edge with their bodies; `hw/kicad/kimdos-adapter.kicad_dru`
relaxes silk-to-edge clearance for those two footprints only, rather than a
global exclusion.

## Verification against kimulator

The connector, port wiring, kimdos shell, control table and TTY level checks
are in `tests/test_adapter.py` ([adapter.md](adapter.md)). Not yet covered:
bytes through A-T/A-U and the PAL-II echo with kimulator's bit-level TTY.

## To check on hardware

[build.md](build.md#check-at-assembly) lists what to check at assembly
and what each check changes; none of it comes before ordering. Also:

- The USB-B opening and the toggle against the board edge.
- Amphenol 61729-0010BLF's layout against the footprint, before using it in
  place of the UJ2-BH-1-TH.
- `gpioinfo` on a CP2102N Friend lists GPIO2 and GPIO3 as usable, i.e.
  Adafruit's configuration leaves them as GPIO with reset latch 1 (their
  guide describes them as GPIO).
- The current at A-A with the PAL-II and uIEC, against the 0.8 A budget.
- The CP2102N Friend's TXD, RTS and DTR are push-pull (the evaluator assumes
  so; the decode needs RTS to source base current).
