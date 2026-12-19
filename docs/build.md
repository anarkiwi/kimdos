# Ordering and building the adapter

How to order, assemble, bring up and use the PAL-II adapter
([pcb.md](pcb.md), [adapter.md](adapter.md)). The order files are assets of
each [GitHub release](https://github.com/anarkiwi/kimdos/releases), named for
its tag: `kimdos-adapter-<tag>-gerbers.zip`, `-bom-digikey.csv` and
`-bom-digikey-alternates.csv`, with the renders, plots, schematic and DRC
report. Between releases, the same files are in the CI `adapter` artifact,
or `make` in `hw/` writes them ([adapter.md](adapter.md#building)):
`hw/build/pcb/kimdos-adapter-gerbers.zip` and the CSVs in `hw/`.

Nothing needs checking before ordering; the mating dimensions are
confirmed at assembly ([Check at assembly](#check-at-assembly)).

## PCBWay order

Upload the Gerber zip: Gerber X2 layers, Excellon PTH and NPTH
drill files and the Gerber job file. Leave every other option at its default.

| Option | Value |
| --- | --- |
| Board type | single pieces |
| Size | 100.0 x 96.0 mm |
| Quantity | 5 (the minimum) |
| Layers | 2 |
| Material | FR-4, TG 130-140 |
| Thickness | 1.6 mm |
| Min track/spacing | 6/6 mil (the design uses 0.25 mm tracks with 0.2 mm clearance) |
| Min hole size | 0.3 mm (the smallest is a 0.4 mm via) |
| Solder mask | green |
| Silkscreen | white |
| Edge connector | no |
| Surface finish | HASL with lead, or lead free |
| Via process | tenting vias |
| Finished copper | 1 oz |
| Product No. | "Specify a location": the box above "order no." at the bottom right |
| Remarks | none. The holes are all round, so there are no slots. |

The silkscreen reads `rev 1` followed by the release tag, or for CI and
local builds the short commit hash ([hw/CHANGELOG.md](../hw/CHANGELOG.md)).

## DigiKey order

`bom-digikey.csv` is in DigiKey's bulk-add format (Digi-Key Part
Number, Quantity, Customer Reference). Paste it into a cart's "Upload a
List". The quantities include spares: 5 of each resistor and transistor, and
2 of each capacitor and LED. `bom-digikey-alternates.csv` holds the
alternates, to add only if a primary part is out of stock. `hw/bom.csv` has
the full BOM with descriptions.

Every line was checked active and in stock on DigiKey on 2026-12-13.

| Item | Part | Note |
| --- | --- | --- |
| C1 | Rubycon 16ZLH470MEFC8X11.5, 8 mm, 3.5 mm pitch | alternate Nichicon UVR1C471MPD |
| J5 | Same Sky UJ2-BH-1-TH USB-B, 1 A | alternate Amphenol 61729-0010BLF: check its PCB layout against the footprint (USB-B standard, unverified) |
| SW1 | E-Switch 100SP1T1B4M2QE toggle, 5 A, 10 mOhm | C&K 7101SYCQE is 5 A, but its pin pitch is unchecked against the footprint |
| F1 | Bourns MF-RHT500-0 | low stock (about 500) |
| J3 | Cliff FM6726 DIN-6 | low stock (about 70): order it first |
| J1 | Sullins PBC36DBAN 2x36, cut to 2x22 | |
| uIEC header | Sullins PREC013SAAN-RC 1x13 male | soldered to the uIEC/SD |
| Module pins | the two 1x8 strips in the CP2102N Friend's bag | the FTDI-style end header stays unpopulated |
| U1 socket, shunts | On Shore ED14DT, 4+ Sullins SPC02SYAN | |
| Standoffs | 4 Keystone 25511, M3 nylon F-F 12 mm, with 8 M3 x 6 mm screws | **the length is a placeholder**: confirm it after measuring (below), then pick the 25500-series length |
| Flying lead | Pololu 1902 (3 way), 1901 (2 way), 1900 (1 way) housings; 1930 female and 1931 male crimps | crimp with Pololu 1929, or use any crimper for 0.1 in housings |
| Wire | 24-26 AWG stranded, about 0.5 m in 3 colours | not in the CSV; for example Alpha Wire 3049 |

## Assembly

Solder from the lowest part to the tallest. Every part is through-hole on
the top side.

| Step | Parts | Orientation |
| --- | --- | --- |
| 1 | resistors R1-R87 | any way round |
| 2 | D7 BAT85 | cathode band to the K mark |
| 3 | U1 socket | notch towards the top of the board, matching the silkscreen |
| 4 | C2, C3 | any way round |
| 5 | Q10-Q75 2N3904 / 2N3906 | flat face to the silkscreen flat. These are TO-92 wide, pads E-B-C. Check the value: the 2N3906s are Q10, Q20, Q30 and Q40 only. A substitute must be E-B-C too, or be fitted turned round: TO-92 2N2222A, P2N2222A and many PN2222A are C-B-E |
| 6 | D2 LED | long lead (anode) to the round pad; the square pad is the cathode |
| 7 | JP1-JP4, J6, J7 | short pins down |
| 8 | J4, J8 sockets; J2 socket | vertical, flush |
| 9 | C1 | + lead to the + mark |
| 10 | F1 | either way |
| 11 | SW1 | bushing up, flush to the board |
| 12 | J5 USB-B | push the shield tabs fully home, then solder the tabs as well as the pins |
| 13 | J3 DIN-6 | flush; solder the screen tabs |
| 14 | J1 2x22 right angle | body flat on the board, posts out past the right edge. Solder one pin at each end, check that it is square, then solder the rest |

## uIEC/SD preparation

- The uIEC/SD 3.2 has male pins and stands vertically in J2. Stood with
  pin 1 to the left, its SD card goes in from above and its PWR/ACT LEDs
  face up, so either facing works ([pcb.md](pcb.md#uiecsd-32-header)).
- J2 pin 1 is marked "1 GND" on the silkscreen. Match the uIEC's own pin 1
  marking to it.
- Load the sd2iec firmware the uIEC ships with. KIMDOS needs nothing else.

## Jumpers

| Jumper | Fitted | Removed |
| --- | --- | --- |
| JP1 TTY | PAL-II in TTY mode (A-21 to A-V): the console is the serial module | keypad and display |
| JP2 PA0>DSR | the host reads PA0 as DSR (status bit) | PA0 unused |
| JP3 PA1>CTS | the host reads PA1 as CTS (status bit) | PA1 unused |
| JP4 RST>IEC | PAL-II RST also resets the drive | resetting the PAL-II leaves the drive alone |

Remove JP4 when a separately powered external drive is on the DIN socket
and should not be reset with the PAL-II. Fit it for the uIEC alone.

## Flying lead

J6 carries NMI, RST and GND (pins 1-3, silkscreen "NMI RST GND",
"E-6 E-7 E-22").

| End | Parts |
| --- | --- |
| Board | 3-way housing (Pololu 1902) with female crimps on J6 |
| PAL-II | 2-way housing (1901) with male crimps into E-6 (NMI) and E-7 (RST); 1-way housing (1900) with a male crimp into E-22 (GND) |
| Length | 120 mm to E-6/E-7 (94 mm in a straight line from J6); 80 mm to E-22 |

E-6, E-7 and E-22 are on the Expansion connector's upper, numbered row.
Nothing may be plugged into the Expansion connector while the lead is in
it.

## Bring-up

Use a meter with the board on the bench, unmated, with no U1, module or
uIEC fitted and all jumpers off.

| Step | Do | Expect |
| --- | --- | --- |
| 1 | Unpowered: measure across J5 VBUS-GND (pads 1, 4) and across C1 | more than 1 kOhm once C1 has charged from the meter; no short |
| 2 | Plug in the USB charger and switch SW1 on | D2 lights; A-A (J1 pad 2) to A-1 (J1 pad 1) is 4.95-5.05 V; U1 socket pin 14 is 5 V and pin 7 is 0 V |
| 3 | Switch off, fit U1, switch on | 7406 inputs float high with the PAL-II absent, so ATN, CLK and DATA (J2) read 0.1-0.4 V; IEC RESET reads about 5 V |
| 4 | Fit the CP2102N Friend in J4/J8 and plug its USB-C into the host | J8 pin 2 is 3.3 V. `gpioinfo -c gpiochipN` (N from `ls /sys/bus/usb-serial/devices/ttyUSB0/../..`, or the newest gpiochip) lists 4 lines, with lines 2 and 3 usable inputs |
| 5 | `kimdos remote --port /dev/kimdos drive-reset` (DTR without RTS for 100 ms) | IEC RESET (J2 RESET pin) goes low about 30 ms after DTR asserts and returns about 10 ms after it releases |
| 6 | Switch off; mate with the PAL-II on its standoffs; fit the flying lead; switch on | A-A is 4.85 V or more with the PAL-II running, measured at the PAL-II's own +5 V |
| 7 | `kimdos remote --port /dev/kimdos reset` (GPIO2 low for 50 ms) | E-7 (RST) low for 50 ms, and the PAL-II resets |
| 8 | `kimdos remote --port /dev/kimdos nmi` (GPIO3 low for 50 ms) | E-6 (NMI) low for 50 ms, and the PAL-II stops to the monitor |
| 9 | Fit JP1; open the port at 1200 baud 8N1, `stty -F /dev/kimdos 1200 clocal -crtscts`, in a terminal; press RS then RUBOUT on the PAL-II | the KIM monitor prompt |
| 10 | USB power under load: switch off, fit the uIEC in J2 and JP4; switch on | A-A still 4.85 V or more; uIEC LEDs come on; F1 cool |
| 11 | `kimdos remote --port /dev/kimdos --install status` | the drive's status (`00, OK,00,00`), after the KIMDOS load |

Each command prints what it pulsed, or why it could not: no gpiochip on
the port's USB device, or a refused line request (see
[Host setup](#host-setup-linux) for the permissions and
[CP2102N GPIO configuration](#cp2102n-gpio-configuration)). The gpiochip is
found from the port, so `/dev/kimdos` or `/dev/ttyUSBn` both work. Opening
the port sets DTR and RTS together, which does nothing; `drive-reset` changes
both lines in one `TIOCMSET` each time, so DTR is alone only for the pulse.

`kimdos remote --install` and `kimdos board --install` reset the PAL-II this
way before loading, and ask for RS only if that fails or the monitor does
not answer ([remote.md](remote.md#from-the-pc)).

### TTY path

If the monitor does not answer at step 9, follow the line with a meter
while the host toggles TXD slowly (for example, a break held 5 s on, 5 s
off). Every point is a component lead reachable with the boards mated; GND
is Q31 pad 1. On the TO-92s pad 1 is the emitter and pad 3 the collector.

| Point | Net | Expect |
| --- | --- | --- |
| R74 pad 1 | +3V3_USB | the module's supply, steady |
| R30 pad 1 | TXD (J4 pin 4) | follows the host: high idle, low on a break |
| R50 pad 2 | A-T, TTY KYBD | inverted from R30 pad 1: 5 V idle, under 0.4 V on a break |
| R86 pad 2 | Q75 base | 0.6-0.7 V while A-U is high, 0 V while it is low |
| R85 pad 2 | Q75 collector | the inverse of A-U |
| R74 pad 2 | RXD (J4 pin 3) | follows A-U: the module's supply idle, under 0.4 V low, with the module connected |

The PAL-II's TTY gate passes A-T to A-U in hardware while the monitor
idles, so A-U follows the toggle and every character the host sends comes
straight back. No echo at all means the return path (Q75, Q74, R74 or the
RXD wire) is open or stuck; an echo with no monitor prompt means the
monitor has not seen RS then a RUBOUT or carriage return at the host's rate.
A low on RXD that only reaches 1-3 V with the module connected, and 0 V
without it, means Q74 cannot sink the module's RX pin: most likely a C-B-E
substitute fitted to the silkscreen ([Other serial modules](#other-serial-modules)).

### Power supply

| Need | Why |
| --- | --- |
| A USB charger rated 2 A or more at 5.0 V | the PAL-II, uIEC and board draw up to about 0.8 A |
| A short USB-B cable (1 m or less) with 24 AWG or heavier power wires | the budget below counts no cable. 1 m of 24 AWG pair loses 0.13 V at 0.8 A, 1 m of 28 AWG 0.34 V; chargers that hold 5.1-5.25 V at the plug cover the first, nothing covers the second |
| Not a PC port | USB 2.0 ports supply 500 mA and USB 3 ports 900 mA, both under the load; the port may also shut down |

D+ and D- are unconnected, so a Quick Charge or other negotiating charger
stays at 5 V. Never connect a second 5 V source, such as the PAL-II's own
supply, while the adapter is powered.

Worst-case drop from J5 to A-A at 0.8 A, from data sheet maxima
(`test_supply_drop_at_full_load` computes the same from the netlist and the
routed copper):

| Element | mOhm |
| --- | --- |
| J5 VBUS and GND contacts (UJ2-BH, 30 mOhm max each) | 60 |
| SW1 (10 mOhm max) | 10 |
| F1 MF-RHT500 (R1max) | 45 |
| Tracks J5 to J1 A-A (computed from the board copper) | 12 |
| GND return pour (allowance) | 2 |
| J1 A-A and A-1 contacts (Sullins, 20 mOhm max each) | 40 |
| Total | 169 |

169 mOhm x 0.8 A = 0.135 V, so A-A is 4.865 V from a 5.00 V supply. With
MF-RHT200 (110 mOhm) instead, A-A would be 4.81 V. No polyfuse here trips on
a charger's 2-3 A: F1 is chosen for low resistance, and a short is limited
by the charger's own current limit.

## Host setup (Linux)

| Item | How |
| --- | --- |
| cp210x GPIO | the `cp210x` driver with `CONFIG_GPIOLIB` (all mainstream distribution kernels). The module appears as `/dev/ttyUSBn` and one `gpiochipN` |
| Permissions | the user in `dialout`; the gpiochip given the same group by the udev rule below |
| Stable name | udev symlink by serial number, which `udevadm info -q property -n /dev/ttyUSB0 \| grep ID_SERIAL_SHORT` prints |
| ModemManager | `ENV{ID_MM_DEVICE_IGNORE}="1"` in the rule, so it never probes the port and pulses DTR |
| brltty | `grep -l ea60 /usr/lib/udev/rules.d/*brltty*` finds a rule that claims 10c4:ea60. If `journalctl -k \| grep -i brltty` shows it taking the port, `sudo systemctl mask brltty-udev.service brltty.service`, or remove brltty |
| Flow control | never enable hardware flow control (`-crtscts`): RTS is part of the reset decode |
| CLOCAL | always set (`stty -F /dev/kimdos clocal`); DCD is the board-power flag, not carrier |

`/etc/udev/rules.d/70-kimdos.rules`, with your module's serial:

```
SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", ATTRS{serial}=="SERIAL", SYMLINK+="kimdos", GROUP="dialout", MODE="0660", ENV{ID_MM_DEVICE_IGNORE}="1"
SUBSYSTEM=="gpio", KERNEL=="gpiochip*", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", ATTRS{serial}=="SERIAL", GROUP="dialout", MODE="0660"
```

Then `sudo udevadm control --reload && sudo udevadm trigger`.

### CP2102N GPIO configuration

GPIO2 and GPIO3 must be GPIOs in open-drain mode with reset latch 1. This
is the CP2102N default, and Adafruit's guide describes them as GPIO, but
check with `gpioinfo` (bring-up step 4). If they are not:

1. Install Simplicity Studio 5 and open the Xpress Configurator for the
   CP2102N with the module plugged in. Silicon Labs AN721, "USBXpress
   Device Configuration and Programming Guide", covers this.
2. In the port configuration, set GPIO.2 and GPIO.3 to GPIO (not their
   alternate functions), drive mode open-drain, reset latch 1.
3. Program the device, unplug and replug it, and check `gpioinfo` again.

### Other serial modules

Another USB serial module, such as a CH340 board, works for the TTY line
with four wires:

| Module | Adapter |
| --- | --- |
| TXD | J4 pin 4 |
| RXD | J4 pin 3 |
| VCC (3.3 V or 5 V) | J8 pin 2 |
| GND | J8 pin 3 |

J8 pins 2 and 3 are required: the TXD stage and the RXD inverters run from
the module's supply, and the adapter's own supply shares no ground with the
host. A 5 V module is fine. Some boards load their RX pin with an LED or
a strong pull-up, which a correctly fitted Q74 sinks and a reversed one does
not; check that RXD goes under 0.4 V ([TTY path](#tty-path)). Without the
CP2102N's GPIOs, DTR and RTS there is no RST, NMI or drive reset: use
`--no-auto-reset` and press RS when asked.

## Known risks

- **IEC lines held low until KIMDOS runs.** From reset, the 6532's pull-ups
  drive the 7406 inputs high, so ATN, CLK and DATA are asserted until KIMDOS
  sets port A. A drive on the bus sees ATN held until then.
- **Back-feed from an external drive.** A powered external drive on the DIN
  socket back-feeds a switched-off board through the 1K pull-ups. Power the
  board first and switch it off last.
- **Module back-feed.** With the board off and USB plugged in, the module's
  3.3 V reaches the PAL-II through the DSR, CTS and RI pull-ups and
  inverters. This is under 1 mA, at about 1 V.
- **No power-on reset.** The board has none; the PAL-II's own reset
  circuit is all there is. Press RS, or run
  `kimdos remote --port /dev/kimdos reset`, if it starts badly.
- **Never add a second 5 V source.** J5 is the only supply; the PAL-II's own
  supply input must be left unconnected.
- **uIEC on one header row.** The uIEC stands in J2 on a single 1x13 row
  with no other support. Support it before moving the boards.
- **Insertion force.** 22 pairs of posts need a firm, straight push. Support
  both boards on their standoffs, and never lever the adapter.
- **Transistor pinout.** The board is laid out for E-B-C (2N3904,
  2N3906). A C-B-E part fitted to the silkscreen still switches, with a
  gain of a few, and fails only under load: Q74 then cannot pull RXD low
  against a module's RX pin. Fit substitutes turned round.
- **Edge-triggered NMI.** NMI is edge triggered. A loose flying lead can
  bounce and give a spurious NMI. Seat the housings fully.

## Check at assembly

The connector fixes the pitch, rows and pin mapping from the PAL-II's own
layout. The PAL-II BOM gives J1/J2 only as "2x22 P2.54mm Horizontal
connector", so the socket's body depends on the kit's supplier. Its
dimensions set the standoffs and the board gap, not the copper.
`tools/mate.py` prints each mating parameter as "datasheet" or "to measure",
and `hw/build/pcb/mate.txt` lists them.

| Check | Parameter | What it changes |
| --- | --- | --- |
| Socket lower row centre height above the PAL-II (h_PAL), the header's above the adapter (h_adapter), and the PAL-II's own standoff length | standoff | standoff length = PAL-II standoff + h_PAL - h_adapter, so the header goes in straight: pick the standoff length |
| Application socket face from the numbered row's pad centres | `socket_face` | the board gap; the adapter's edge projects 0.48 mm past the header body, under the socket face |
| Socket depth, and minimum insertion for contact | `socket_depth`, `contact_min` | confirms the 5.84 mm posts seat and make contact |
| E-6, E-7 and E-22 on the Expansion connector | lead | the flying lead's lengths |
| Current at A-A with the uIEC | budget | confirms the 0.8 A design budget |

## Revisions

[hw/CHANGELOG.md](../hw/CHANGELOG.md) lists each board revision.
