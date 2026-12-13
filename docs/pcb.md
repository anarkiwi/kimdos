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

The PAL-II Application (A) and Expansion (E) connectors are 2x22 2.54 mm
female right-angle headers on its left edge, E above A, numbered row upper,
lettered row lower. The board mates A with a 2x22 male right-angle header and
lies flat beside the PAL-II.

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

A-K, A-L and A-M (decode enable, 8K7 select) are left unconnected. On the
PAL-II, RST has a 3K3 pull-up (R1) and is pulled low only by the LM556's
open-collector DIS output, its Q outputs being unused; NMI has a 3K3 pull-up
(R5) and is pulled low by the other DIS output and the 74LS38 single-step
gate. Both are wired-OR lines, so the board pulls them low with
open-collector outputs and fights no driver. The 556 is triggered only by the
RS and ST keys: the PAL-II has no power-on reset.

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
| Serial | [Adafruit CP2102N Friend](https://www.adafruit.com/product/5335) on 0.1" female headers |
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

The CP2102N has 3.3 V I/O. With USB unplugged its I/O pins may not exceed
about 2.5 V, while the board and PAL-II stay powered, so no 5 V signal
connects to the module directly and nothing it drives may act when it is
unpowered. The module's 5 V pin (USB, about 100 mA) is not connected to the
board's 5 V; its 3.3 V pin powers the module side of the interface.

| Direction | Circuit |
| --- | --- |
| Module output to an open-collector line | 2N3906, emitter on the module's 3.3 V, base from the pin; its collector drives a 2N3904 that pulls the line low. Pin low asserts; pin high, or the module unpowered, releases. |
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

- Position and height of the A header against a 1:1 print, the row order of
  the mating header, and the reach of the flying lead to E-6/E-7.
- `gpioinfo` on the CP2102N Friend lists IO2 and IO3 as usable (not
  alternate-function), and they are open-drain with reset latch 1.
- Total current of the PAL-II and the uIEC against the jack, the supply and
  the polyfuse hold current; the polyfuse trips before the PAL-II's 6.2 V
  zener (D1, 1N4735A) fails under an overvoltage.
