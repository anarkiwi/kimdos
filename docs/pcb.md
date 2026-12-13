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

A-K, A-L and A-M (decode enable, 8K7 select) are left unconnected. RST and
NMI on the PAL-II have 3K3 pull-ups and are pulled low by the 556 debounce
outputs, so the board pulls them low with open-collector outputs.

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

## Blocks

| Block | Parts |
| --- | --- |
| IEC driver | 7406 (DIP-14), 1K pull-ups on ATN, CLK, DATA, RESET; 100 nF |
| Serial | [Adafruit CP2102N Friend](https://www.adafruit.com/product/5335) on 0.1" female headers |
| Control outputs | SN7407N open-collector buffers, 2x 2N3904 one-hot decode with RC filter, BAT85 |
| Drive power | 5 V SIL reed relay, form B (normally closed), flyback 1N4148 |
| Power | 5.5/2.1 mm barrel jack, slide switch, 2.5 A polyfuse, 1N5822 across the input (reverse polarity), 470 uF, power LED |
| Jumpers | TTY mode, PA0/PA1 status, RST to IEC RESET |
| Flying lead | 1x2 header to a 2-way 2.54 mm housing on E-6/E-7 |

The 7406 keeps the existing polarity: writing 1 to PA3-PA5 asserts the line,
and from reset until KIMDOS runs the 6532's pull-ups hold all three lines
low. A non-inverting driver would release the bus at reset but needs the
library's polarity changed; pull-downs cannot fix it, as a 6532 port A pin
in input mode and driving high are both only its internal pull-up.

The CP2102N Friend has 3.3 V logic with 5 V tolerant inputs; its 5 V pin
supplies about 100 mA, so the barrel jack is the only power input and the
module's 5 V is not connected.

## Serial control

Outputs go through the 7407, so a high output, or no module, leaves the
target released.

| Module | Effect |
| --- | --- |
| IO2 low | PAL-II RST |
| IO3 low | PAL-II NMI (ST) |
| DTR asserted, RTS not | IEC RESET (drive only) |
| RTS asserted, DTR not | relay opens: drive power off |
| DTR and RTS both or neither | nothing (opening and closing the port) |

IO2 and IO3 are CP2102N GPIOs, set independently of the port's open state.
The DTR/RTS pair is decoded as on ESP32 auto-reset circuits, so a port open
or close, which moves both lines together, does nothing. An RC filter on each
decoded output ignores the brief one-hot states of software that sets DTR
and RTS in two steps; control software sets both in one `TIOCMSET`. IEC RESET has its
own 7407 gate; with the jumper fitted, PAL-II RST also drives it, through the
Schottky so a drive reset does not reset the PAL-II.

| Module input | Source |
| --- | --- |
| DCD | PAL-II +5 V present |
| DSR | PA0 (jumper) |
| CTS | PA1 (jumper) |
| RI | ATN |

## Verification against kimulator

1. KiCad schematic; `kicad-cli sch export netlist` in a Docker CI stage.
2. A netlist evaluator: nets, pull-ups, open-collector gates, transistors and
   the relay as switches.
3. Connector check: every A pin in the netlist against the table above.
4. Port check: every PA output and direction value through the netlist,
   against `kimulator.sim.Port.host_mask()` and its PA6/PA7 reads.
5. The kimdos tests with a `Port` whose wiring comes from the netlist; each
   test requires `drive.errors` empty.
6. The serial path with `kimulator.tty.Board`: bytes through A-T/A-U and the
   PAL-II echo.
7. Control: every DTR, RTS, IO2, IO3 state against the table above, then the
   shell and drive after a reset. Needs `Kim.reset()`, `Kim.nmi()` and a
   drive reset in kimulator.

## To check before layout

On the PAL-II:

- RST and NMI are pulled up and driven by the 556 discharge outputs: E-7 and
  E-6 idle at 5 V, and grounding either through 100 ohms resets or stops the
  board cleanly.
- Position and height of the A header against a 1:1 print, the row order of
  the mating header, and the reach of the flying lead to E-6/E-7.
- Monitor autobaud and the shell over the CP2102N at the baud rates used.

On the serial module:

- CP2102N GPIO through the Linux `cp210x` driver (`gpiodetect`, toggling IO2
  and IO3), IO2 and IO3 configured as GPIO, and their level at power-up and
  USB enumeration is high (released).
- RXD tolerates the PAL-II TTY output (1K pull-up to 5 V), or a series
  resistor is needed.
- DTR and RTS move together on open and close (`cp210x` sets both in one
  request) and stay one-hot long enough to pass the RC filter when set
  deliberately.

On the uIEC/SD:

- Its response to IEC RESET low: threshold, minimum pulse, and time to
  answer the bus afterwards.
- With its power cut, it releases ATN, CLK and DATA and does not load them,
  so a drive on the DIN socket still works.
- It boots with ATN held low by the 7406 after a PAL-II reset.

Power:

- Total current of the PAL-II, the uIEC and the relay coil, against the jack,
  the supply and the polyfuse hold current; the polyfuse trips before the
  PAL-II's 6.2 V zener fails under an overvoltage.
