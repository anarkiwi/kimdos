# Adapter PCB (scope)

A through-hole board for the PAL-II that carries the IEC adapter described in
[hardware.md](hardware.md), a uIEC/SD 3.2, a USB serial module for the TTY,
5 V power, and serial-controlled reset of the PAL-II and the drive. It plugs
into the PAL-II Application connector; a two-way flying lead reaches RST and
NMI on the Expansion connector, which the Application connector does not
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

A 1x13 2.54 mm female header; the uIEC stands vertically in it.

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
| Module interface | 2N3906/2N3904 pairs, 2N3904 one-hot decode with RC filter, BAT85 Schottkys |
| Power | 5.5/2.1 mm barrel jack, slide switch, 2.5 A polyfuse, 1N5822 across the input (reverse polarity), 470 uF, power LED |
| Jumpers | TTY mode, PA0/PA1 status, RST to IEC RESET |
| Flying lead | 1x2 header to a 2-way 2.54 mm housing on E-6/E-7 |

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
| PAL-II TTY PTR (A-U) to RXD | BAT85, cathode on A-U; RXD pulled up to the module's 3.3 V. |
| TXD to PAL-II TTY KYBD (A-T) | A 2N3906/2N3904 pair as above pulls A-T low on a space; A-T has a 4K7 pull-up to 5 V, so it idles at mark when the module is unpowered. |
| 5 V lines to DCD, DSR, CTS, RI | BAT85, cathode on the line; the input pulled up to the module's 3.3 V. |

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

| Module input | Source |
| --- | --- |
| DCD | board +5 V present |
| DSR | PA0 (jumper) |
| CTS | PA1 (jumper) |
| RI | ATN |

## Verification against kimulator

1. KiCad schematic; `kicad-cli sch export netlist` in a Docker CI stage.
2. A netlist evaluator: nets, pull-ups, open-collector gates, transistors and
   diodes as switches.
3. Connector check: every A pin in the netlist against the table above and
   the PAL-II netlist extracted from its schematic.
4. Port check: every PA output and direction value through the netlist,
   against `kimulator.sim.Port.host_mask()` and its PA6/PA7 reads.
5. The kimdos tests with a `Port` whose wiring comes from the netlist; each
   test requires `drive.errors` empty.
6. The serial path with `kimulator.tty.Board`: bytes through A-T/A-U and the
   PAL-II echo.
7. Control: every DTR, RTS, IO2, IO3 state, and the module unpowered,
   against the table above; then the shell and drive after a PAL-II reset,
   an NMI and a drive reset.

## To check on hardware

- `gpioinfo` on a CP2102N Friend lists GPIO2 and GPIO3 as usable, i.e.
  Adafruit's configuration leaves them as GPIO with reset latch 1 (their
  guide describes them as GPIO).
- Total current of the PAL-II and the uIEC against the jack, the supply and
  the polyfuse hold current; the polyfuse trips before the PAL-II's 6.2 V
  zener (D1, 1N4735A) fails under an overvoltage.
