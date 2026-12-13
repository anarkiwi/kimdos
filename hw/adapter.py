"""KIMDOS PAL-II adapter: parts and nets (SKiDL, KiCad 9 libraries).

Run in the hw Docker image (``make -C hw``); docs/pcb.md describes the
circuit and docs/adapter.md the design files.
"""

import argparse
import builtins
from pathlib import Path

from skidl import KICAD9, Net, Part, SubCircuit, generate_netlist, generate_schematic
from skidl import set_default_tool

NC = builtins.NC  # pylint: disable=no-member  # set by the skidl import

# PAL-II connector rows: 1-22 and A-Z without G, I, O, Q.
LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in "GIOQ"]

FP_R = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"
FP_C = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P2.50mm"
FP_C_FILTER = "Capacitor_THT:C_Disc_D4.7mm_W2.5mm_P5.00mm"
FP_Q = "Package_TO_SOT_THT:TO-92_Inline_Wide"
FP_SCHOTTKY = "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal"
FP_PIN = "Connector_PinHeader_2.54mm:PinHeader_1x{:02d}_P2.54mm_Vertical"
FP_SOCKET = "Connector_PinSocket_2.54mm:PinSocket_1x{:02d}_P2.54mm_Vertical"


def pal_pad(pin):
    """Footprint pad of a PAL-II Application pin name ("1".."22", "A".."Z").

    The numbered row is the odd pads (the column further from the header's
    body and so from the board edge), the lettered row the even pads.
    """
    if pin.isdigit():
        return str(2 * int(pin) - 1)
    return str(2 * (LETTERS.index(pin) + 1))


class Board:  # pylint: disable=too-many-instance-attributes
    """The adapter's parts and nets, built on construction."""

    def __init__(self):
        set_default_tool(KICAD9)
        self.nets = {}
        self.gnd = self.net("GND")
        self.vcc = self.net("+5V")
        self.v3 = self.net("+3V3_USB")
        for name, block in (
            ("power", self.power),
            ("pal", self.pal),
            ("iec", self.iec),
            ("serial", self.module),
        ):
            with SubCircuit(name):
                block()
        self.flags()

    def net(self, name):
        """The named net, created once."""
        if name not in self.nets:
            self.nets[name] = Net(name)
        return self.nets[name]

    @staticmethod
    def part(lib, name, ref, value=None, footprint=None, **fields):
        """A part with a fixed reference and its footprint."""
        p = Part(lib, name, ref=ref, tag=ref, footprint=footprint, **fields)
        if value is not None:
            p.value = value
        return p

    def resistor(self, ref, value, a, b):
        """A 1/4 W axial resistor between nets a and b."""
        r = self.part("Device", "R", ref, value, FP_R)
        r[1] += a
        r[2] += b
        return r

    def power(self):
        """USB-B for 5 V only, switch, polyfuse, bulk cap, LED."""
        vbus, vsw = self.net("VBUS"), self.net("VIN_SW")
        usb = self.part(
            "Connector",
            "USB_B",
            "J5",
            "USB-B 5V power",
            "Connector_USB:USB_B_OST_USB-B1HSxx_Horizontal",
        )
        usb["VBUS"] += vbus
        usb["GND"] += self.gnd
        usb["Shield"] += self.gnd
        usb["D-"] += NC
        usb["D+"] += NC
        sw = self.part(
            "Switch",
            "SW_SPDT",
            "SW1",
            "Power",
            "kimdos:SW_E-Switch_100SP1T1B4M2QE",
        )
        sw["B"] += vbus
        sw["A"] += NC
        sw["C"] += vsw
        fuse = self.part(
            "Device",
            "Polyfuse",
            "F1",
            "MF-RHT500",
            "Fuse:Fuse_Bourns_MF-RHT500",
        )
        fuse[1] += vsw
        fuse[2] += self.vcc
        bulk = self.part(
            "Device",
            "C_Polarized",
            "C1",
            "470uF 16V",
            "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
        )
        bulk[1] += self.vcc
        bulk[2] += self.gnd
        led = self.part("Device", "LED", "D2", "Green", "LED_THT:LED_D3.0mm")
        self.resistor("R1", "1k", self.vcc, self.net("LED_A"))
        led["A"] += self.net("LED_A")
        led["K"] += self.gnd

    def pal(self):
        """PAL-II Application header, TTY jumper and the Expansion lead."""
        hdr = self.part(
            "Connector_Generic",
            "Conn_02x22_Odd_Even",
            "J1",
            "PAL-II Application",
            "Connector_PinHeader_2.54mm:PinHeader_2x22_P2.54mm_Horizontal",
        )
        nc = []
        for name, net in {
            "1": "GND",
            "A": "+5V",
            "2": "PA3",
            "5": "PA4",
            "6": "PA5",
            "7": "CLK",
            "8": "DATA",
            "14": "PA0",
            "4": "PA1",
            "T": "TTY_KYBD",
            "U": "TTY_PTR",
            "21": "TTY_COL",
            "V": "TTY_ROW",
        }.items():
            hdr[pal_pad(name)] += self.net(net)
        used = {"1", "A", "2", "5", "6", "7", "8", "14", "4", "T", "U", "21", "V"}
        for name in [str(n) for n in range(1, 23)] + LETTERS:
            if name not in used:
                nc.append(hdr[pal_pad(name)])
        for pin in nc:
            pin += NC
        tty = self.part("Jumper", "Jumper_2_Open", "JP1", "TTY", FP_PIN.format(2))
        tty[1] += self.net("TTY_COL")
        tty[2] += self.net("TTY_ROW")
        lead = self.part(
            "Connector",
            "Conn_01x03_Pin",
            "J6",
            "E-6 NMI, E-7 RST, E-22 GND",
            FP_PIN.format(3),
        )
        lead[1] += self.net("NMI")
        lead[2] += self.net("RST")
        lead[3] += self.gnd

    def iec(self):
        """7406 driver, pull-ups, uIEC header, DIN socket, RST jumper."""
        u1 = self.part(
            "74xx", "74LS06", "U1", "7406", "Package_DIP:DIP-14_W7.62mm_Socket"
        )
        for a, y, net in (("1", "2", "ATN"), ("3", "4", "CLK"), ("5", "6", "DATA")):
            u1[a] += self.net({"ATN": "PA3", "CLK": "PA4", "DATA": "PA5"}[net])
            u1[y] += self.net(net)
        for a in ("9", "11", "13"):
            u1[a] += self.gnd
        for y in ("8", "10", "12"):
            u1[y] += NC
        u1["VCC"] += self.vcc
        u1["GND"] += self.gnd
        dec = self.part("Device", "C", "C2", "100nF", FP_C)
        dec[1] += self.vcc
        dec[2] += self.gnd
        for ref, net in (
            ("R2", "ATN"),
            ("R3", "CLK"),
            ("R4", "DATA"),
            ("R5", "IEC_RESET"),
        ):
            self.resistor(ref, "1k", self.vcc, self.net(net))
        uiec = self.part(
            "Connector", "Conn_01x13_Socket", "J2", "uIEC/SD", FP_SOCKET.format(13)
        )
        for pin, net in enumerate(
            (
                "GND",
                "+5V",
                "IEC_RESET",
                "NC",
                "CLK",
                "DATA",
                "ATN",
                "NC",
                "NC",
                "NC",
                "UIEC_TXD",
                "UIEC_RXD",
                "NC",
            ),
            1,
        ):
            uiec[str(pin)] += NC if net == "NC" else self.net(net)
        dbg = self.part(
            "Connector", "Conn_01x03_Pin", "J7", "uIEC serial", FP_PIN.format(3)
        )
        dbg[1] += self.gnd
        dbg[2] += self.net("UIEC_TXD")
        dbg[3] += self.net("UIEC_RXD")
        din = self.part(
            "Connector",
            "DIN-6",
            "J3",
            "IEC",
            "kimdos:DIN-6_240deg_Cliff_FM6726_Horizontal",
        )
        for pin, net in (
            ("1", "NC"),
            ("2", "GND"),
            ("3", "ATN"),
            ("4", "CLK"),
            ("5", "DATA"),
            ("6", "IEC_RESET"),
        ):
            din[pin] += NC if net == "NC" else self.net(net)
        jp = self.part("Jumper", "Jumper_2_Open", "JP4", "RST to IEC", FP_PIN.format(2))
        jp[1] += self.net("IEC_RESET")
        jp[2] += self.net("RST_JP")
        d = self.part("Diode", "BAT85", "D7", "BAT85", FP_SCHOTTKY)
        d["A"] += self.net("RST_JP")
        d["K"] += self.net("RST")

    def module(self):
        """CP2102N Friend headers and the 3.3 V interface stages."""
        modem = self.part(
            "Connector", "Conn_01x08_Socket", "J4", "CP2102N modem", FP_SOCKET.format(8)
        )
        for pin, net in enumerate(
            ("CTS", "RTS", "RXD", "TXD", "DSR", "DTR", "DCD", "RI"), 1
        ):
            modem[str(pin)] += self.net(net)
        ctrl = self.part(
            "Connector",
            "Conn_01x08_Socket",
            "J8",
            "CP2102N control",
            FP_SOCKET.format(8),
        )
        for pin, net in enumerate(
            (
                "NC",
                "+3V3_USB",
                "GND",
                "NC",
                "IO3",
                "IO2",
                "NC",
                "NC",
            ),
            1,
        ):
            ctrl[str(pin)] += NC if net == "NC" else self.net(net)
        stages = (
            ("IO2", "RST", 10),
            ("IO3", "NMI", 20),
            ("TXD", "TTY_KYBD", 30),
            ("DEC_F", "IEC_RESET", 40),
        )
        for pin, line, n in stages:
            self.stage(pin, line, n)
        self.resistor("R50", "4k7", self.vcc, self.net("TTY_KYBD"))
        self.decode()
        self.inputs()

    def stage(self, pin, line, n):
        """Pin low pulls line low: 2N3906 from +3V3_USB into a 2N3904."""
        base_p, coll_p, base_n = (
            self.net(f"{pin}_QB"),
            self.net(f"{pin}_QC"),
            self.net(f"{pin}_NB"),
        )
        qp = self.part("Transistor_BJT", "2N3906", f"Q{n}", "2N3906", FP_Q)
        qn = self.part("Transistor_BJT", "2N3904", f"Q{n + 1}", "2N3904", FP_Q)
        rb, rbe = ("10k", "4k7") if pin == "DEC_F" else ("10k", "10k")
        self.resistor(f"R{n}", rb, self.net(pin), base_p)
        self.resistor(f"R{n + 1}", rbe, base_p, self.v3)
        qp["E"] += self.v3
        qp["B"] += base_p
        qp["C"] += coll_p
        self.resistor(f"R{n + 2}", "4k7", coll_p, base_n)
        self.resistor(f"R{n + 3}", "10k", base_n, self.gnd)
        qn["B"] += base_n
        qn["E"] += self.gnd
        qn["C"] += self.net(line)

    def decode(self):
        """DTR asserted (low) with RTS not (high) pulls DEC low; RC filtered."""
        q = self.part("Transistor_BJT", "2N3904", "Q60", "2N3904", FP_Q)
        self.resistor("R60", "10k", self.net("RTS"), self.net("DEC_B"))
        q["B"] += self.net("DEC_B")
        q["E"] += self.net("DTR")
        q["C"] += self.net("DEC")
        self.resistor("R61", "4k7", self.net("DEC"), self.net("DEC_F"))
        cap = self.part("Device", "C", "C3", "4.7uF", FP_C_FILTER)
        cap[1] += self.v3
        cap[2] += self.net("DEC_F")

    def inputs(self):
        """5 V lines to module inputs through 2N3904s, collectors pulled up to
        3.3 V: DSR, CTS and RI inverted, RXD through two stages; DCD pulled
        low while the board has 5 V."""
        rows = (
            ("Q71", "R71", "R77", "R78", "DSR", "PA0_JP"),
            ("Q72", "R72", "R79", "R80", "CTS", "PA1_JP"),
            ("Q73", "R73", "R81", "R82", "RI", "ATN"),
            ("Q74", "R74", "R83", "R84", "RXD", "RXD_N"),
        )
        for qref, up, rb, rbe, inp, line in rows:
            self.inverter(qref, (up, rb, rbe), inp, line)
        self.inverter("Q75", ("R85", "R86", "R87"), "RXD_N", "TTY_PTR")
        self.resistor("R70", "10k", self.v3, self.net("DCD"))
        self.resistor("R75", "10k", self.vcc, self.net("DCD_B"))
        self.resistor("R76", "10k", self.net("DCD_B"), self.gnd)
        q = self.part("Transistor_BJT", "2N3904", "Q70", "2N3904", FP_Q)
        q["B"] += self.net("DCD_B")
        q["E"] += self.gnd
        q["C"] += self.net("DCD")
        for ref, pa in (("JP2", "PA0"), ("JP3", "PA1")):
            jp = self.part("Jumper", "Jumper_2_Open", ref, pa, FP_PIN.format(2))
            jp[1] += self.net(pa)
            jp[2] += self.net(pa + "_JP")

    def inverter(self, qref, refs, out, line):
        """out, pulled up to 3.3 V, low while line is high: a 2N3904 with a
        47K/47K base divider from line."""
        up, rb, rbe = refs
        base = self.net(f"{out}_B")
        self.resistor(up, "10k", self.v3, self.net(out))
        self.resistor(rb, "47k", self.net(line), base)
        self.resistor(rbe, "47k", base, self.gnd)
        q = self.part("Transistor_BJT", "2N3904", qref, "2N3904", FP_Q)
        q["B"] += base
        q["E"] += self.gnd
        q["C"] += self.net(out)

    def flags(self):
        """Power flags for ERC on nets fed through passive parts; the USB-B
        symbol drives VBUS and GND."""
        for i, net in enumerate(("+5V", "+3V3_USB"), 1):
            flag = self.part("power", "PWR_FLAG", f"#FLG0{i}")
            flag[1] += self.net(net)


def undate(*paths):
    """Drop the dates so regenerated files compare equal."""
    for path in paths:
        lines = path.read_text().splitlines(keepends=True)
        path.write_text(
            "".join(s for s in lines if not s.lstrip().startswith("(date "))
        )


def main(argv=None):
    """Write the netlist and, with --schematic, the KiCad schematic."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--netlist", type=Path, required=True)
    parser.add_argument("--schematic", type=Path)
    args = parser.parse_args(argv)
    Board()
    generate_netlist(file_=str(args.netlist))
    undate(args.netlist)
    if args.schematic:
        generate_schematic(
            filepath=str(args.schematic.parent),
            top_name=args.schematic.stem,
            title="KIMDOS PAL-II adapter",
            seed=1,
            auto_stub=True,
            check_netlist=True,
        )
        undate(*args.schematic.parent.glob("*.kicad_sch"))


if __name__ == "__main__":
    main()
