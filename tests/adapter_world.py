"""The adapter netlist wired to models of the PAL-II, the CP2102N Friend and a drive.

Connector facts come from outside adapter.py: the PAL-II header pads from the
footprint geometry in the board file, the module pinout from Adafruit's design.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from kimulator.iec import ATN, CLK, DATA
from kimulator.sim import Wiring

import kiboard
import kinet
import netsim

HW = Path(__file__).resolve().parents[1] / "hw" / "kicad"
NETLIST = HW / "kimdos-adapter.net"
BOARD = HW / "kimdos-adapter.kicad_pcb"

LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in "GIOQ"]
V5, V3 = 5.0, 3.3
# 6532 port A: low sinks 1.6 mA at 0.4 V; high and input are the 2.4 V/100 uA pull-up.
PA_LOW_OHMS, PA_PULLUP_OHMS = 250.0, 26000.0
PAL_PULLUP = 3300.0  # PAL-II R1 (RES) and R4 (NMI)
LS_OUT_HIGH, LS_OUT_OHMS = 3.4, 100.0  # 74LS00 U24.8 on A-U
LS_IN_OHMS = 10000.0  # 74LS00 U24.4/5 on A-T
# CP2102N: push-pull TXD/RTS/DTR; open-drain GPIOs with a 10 uA pull-up.
PUSH_PULL_OHMS, WEAK_PULLUP_OHMS = 25.0, 330000.0
CP_VIL, CP_VIH = 0.6, V3 - 0.6
MODEM = ("CTS", "RTS", "RXD", "TXD", "DSR", "DTR", "DCD", "RI")
CONTROL = ("VBUS", "3V3", "GND", "RST", "GPIO3", "GPIO2", "nSUSPEND", "SUSPEND")
DRIVE_LOW_OHMS = 10.0
LEAD = {"NMI": ("J6", "1"), "RST": ("J6", "2"), "GND": ("J6", "3")}  # E-6, E-7, E-22
UIEC = {"GND": "1", "+5V": "2", "RESET": "3", "CLK": "5", "DATA": "6", "ATN": "7"}
LINES = ((ATN, "ATN"), (CLK, "CLK"), (DATA, "DATA"))
# USB 2.0 Standard-B receptacle pins; Same Sky UJ2-BH-TH contact resistance
# 30 mOhm max per contact.
USB_B = {"VBUS": "1", "D-": "2", "D+": "3", "GND": "4", "Shield": "5"}
USB_CONTACT_OHMS = 0.030
# Sullins PBC..DBAN header: contact resistance 20 mOhm max per mated pin.
HEADER_CONTACT_OHMS = 0.020
# Both GND pours from J5 to J1 A-1: about 90 mm by 40 mm of 1 oz copper
# per layer, two layers in parallel, rounded up.
GND_POUR_OHMS = 0.002


@lru_cache(maxsize=1)
def netlist():
    """The committed adapter netlist."""
    return kinet.read(NETLIST)


def footprint(board_text, ref):
    """The footprint s-expression of ref in a board file."""
    (root,) = kinet.parse(board_text)
    for fp in kinet.find(root, "footprint"):
        props = {p[1]: p[2] for p in kinet.find(fp, "property") if len(p) > 2}
        if props.get("Reference") == ref:
            return fp
    raise KeyError(ref)


@lru_cache(maxsize=1)
def board():
    """The committed routed board."""
    return kiboard.read(BOARD)


def power_path():
    """(net, pad, pad) runs of the supply from J5 VBUS to J1 A-A."""
    net = netlist()
    vbus = net.net("J5", USB_B["VBUS"])
    (sw,) = {r for r, _ in net.nets[vbus]} - {"J5"}
    (sw_out,) = [p for r, p in net.nets[vbus] if r == sw]
    out = [(vbus, ("J5", USB_B["VBUS"]), (sw, sw_out))]
    (here,) = [(sw, p) for p in ("1", "2", "3") if net.net(sw, p) not in (None, vbus)]
    while True:
        name = net.net(*here)
        others = [(r, p) for r, p in net.nets[name] if (r, p) != here]
        if name == net.net("J1", pal_pads()["A"]):
            out.append((name, here, ("J1", pal_pads()["A"])))
            return out
        (nxt,) = [(r, p) for r, p in others if r.startswith("F")]
        out.append((name, here, nxt))
        here = (nxt[0], "2" if nxt[1] == "1" else "1")


def track_ohms():
    """Track resistance along the supply path on the routed board."""
    b = board()
    return sum(b.resistance(b.pad(*a).net, a, z) for _, a, z in power_path())


@lru_cache(maxsize=1)
def pal_pads():
    """PAL-II Application pin name to J1 pad, from the header's geometry.

    The numbered row is the column further from the pin tips, the end of the
    fab drawing furthest from the pads; rows count from the first pad.
    """
    fp = footprint(BOARD.read_text(encoding="utf-8"), "J1")
    pads = {
        p[1]: tuple(float(c) for c in kinet.find(p, "at")[0][1:3])
        for p in kinet.find(fp, "pad")
    }
    xs = [
        float(e[1])
        for kind in ("fp_line", "fp_rect", "fp_poly")
        for g in kinet.find(fp, kind)
        if kinet.value(g, "layer") == "F.Fab"
        for key in ("start", "end")
        for e in kinet.find(g, key)
    ]
    middle = sum(x for x, _ in pads.values()) / len(pads)
    tips = max(xs, key=lambda x: abs(x - middle))
    numbered = max({x for x, _ in pads.values()}, key=lambda x: abs(x - tips))
    rows = sorted({y for _, y in pads.values()})
    names = {}
    for pad, (x, y) in pads.items():
        row = rows.index(y)
        names[str(row + 1) if x == numbered else LETTERS[row]] = pad
    return names


@dataclass
class Module:
    """CP2102N Friend pin levels (TXD, RTS, DTR, GPIO2, GPIO3) and power."""

    powered: bool = True
    txd: int = 1
    rts: int = 1
    dtr: int = 1
    io2: int = 1
    io3: int = 1


@dataclass
class Pal:
    """PAL-II side: port A pin levels and the TTY output."""

    pins: int = 0xFF
    ptr: int = 1


class World:
    """One circuit: the adapter netlist plus its surroundings."""

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        pal=None,
        module=None,
        bus_low=0,
        closed=("SW1", "JP1"),
        load=None,
        models=None,
    ):
        self.net = netlist()
        self.c = netsim.from_netlist(self.net, closed=set(closed), models=models)
        self.pal, self.module = pal or Pal(), module or Module()
        self.load = load
        self.module_sources = {}
        self.supply()
        self.palii()
        self.cp2102n()
        self.drive(bus_low)

    def pin(self, ref, num):
        """Net of a connector pin (its own name if unconnected)."""
        return self.net.net(ref, num) or f"{ref}.{num}"

    def pal_pin(self, name):
        """Net on PAL-II Application pin name."""
        return self.pin("J1", pal_pads()[name])

    def modem(self, name):
        """Net on a CP2102N Friend modem header pin."""
        return self.pin("J4", str(MODEM.index(name) + 1))

    def control(self, name):
        """Net on a CP2102N Friend control header pin."""
        return self.pin("J8", str(CONTROL.index(name) + 1))

    def supply(self):
        """5 V into the USB-B receptacle; the GND contact is lumped into VBUS."""
        self.c.source(self.pin("J5", USB_B["VBUS"]), V5, 2 * USB_CONTACT_OHMS)

    def pal_vcc(self):
        """The PAL-II's VCC: A-A, or with a load, beyond the board's copper
        and both header contacts (A-A, A-1) lumped in series."""
        if self.load is None:
            return self.pal_pin("A")
        return "PAL_VCC"

    def palii(self):
        """Port A, RST and NMI pull-ups and the TTY gates."""
        vcc = self.pal_vcc()
        if self.load is not None:
            series = 2 * HEADER_CONTACT_OHMS + GND_POUR_OHMS + track_ohms()
            self.c.resistor(self.pal_pin("A"), vcc, series)
            self.c.sink(vcc, netsim.GND, self.load)
        self.c.resistor(self.pal_pin("1"), netsim.GND, 0.01)
        for bit, name in enumerate(("14", "4", None, "2", "5", "6", "7", "8")):
            if name is None:
                continue
            if (self.pal.pins >> bit) & 1:
                self.c.resistor(vcc, self.pal_pin(name), PA_PULLUP_OHMS)
            else:
                self.c.resistor(self.pal_pin(name), netsim.GND, PA_LOW_OHMS)
        for line in ("NMI", "RST"):
            self.c.resistor(vcc, self.pin(*LEAD[line]), PAL_PULLUP)
        for k in (4, 5):
            netsim.ttl_input(
                self.c,
                f"U24.{k}",
                self.pal_pin("T"),
                vcc,
                ohms=LS_IN_OHMS,
                vf=netsim.SCHOTTKY,
            )
        level_ = LS_OUT_HIGH if self.pal.ptr else 0.0
        self.c.source(self.pal_pin("U"), level_, LS_OUT_OHMS)

    def cp2102n(self):
        """Module rail, outputs and the I/O protection diodes to VIO."""
        m = self.module
        v3 = self.control("3V3")
        self.c.resistor(self.control("GND"), netsim.GND, 0.01)
        self.module_sources["3V3"] = self.c.source(
            v3, V3 if m.powered else 0.0, 0.5 if m.powered else 100.0
        )
        for net in [self.modem(n) for n in MODEM] + [
            self.control(n) for n in ("GPIO2", "GPIO3")
        ]:
            self.c.diode(net, v3, netsim.SI)
        for name, net in (
            ("txd", self.modem("TXD")),
            ("rts", self.modem("RTS")),
            ("dtr", self.modem("DTR")),
        ):
            if m.powered:
                self.module_sources[name] = self.c.source(
                    net, V3 * getattr(m, name), PUSH_PULL_OHMS
                )
        for name, net in (
            ("io2", self.control("GPIO2")),
            ("io3", self.control("GPIO3")),
        ):
            if m.powered:
                high = getattr(m, name)
                ohms = WEAK_PULLUP_OHMS if high else PUSH_PULL_OHMS
                self.module_sources[name] = self.c.source(net, V3 * high, ohms)

    def drive(self, bus_low):
        """A drive pulling the lines in bus_low (ATN/CLK/DATA mask) low."""
        for bit, name in LINES:
            if bus_low & bit:
                self.c.resistor(self.pin("J2", UIEC[name]), netsim.GND, DRIVE_LOW_OHMS)

    def module_pins(self):
        """Nets on every CP2102N I/O pin."""
        return [self.modem(n) for n in MODEM] + [
            self.control(n) for n in ("GPIO2", "GPIO3")
        ]


def level(volts, vil=netsim.TTL_VIL, vih=netsim.TTL_VIH):
    """1, 0, or None between the thresholds."""
    if volts >= vih:
        return 1
    if volts <= vil:
        return 0
    return None


@lru_cache(maxsize=None)
def port_eval(pins, bus_low=0):
    """(released ATN|CLK|DATA mask, port A read byte) for pins and drive pulls."""
    w = World(Pal(pins=pins), bus_low=bus_low)
    v = w.c.solve()
    lines = 0
    for bit, name in LINES:
        lvl = level(v[w.pin("J2", UIEC[name])])
        if lvl is None:
            raise netsim.Unresolved(f"{name} undefined at pins {pins:02x}")
        lines |= bit * lvl
    read = pins & 4
    for bit, name in enumerate(("14", "4", None, "2", "5", "6", "7", "8")):
        if name is not None:
            lvl = level(v[w.pal_pin(name)])
            if lvl is None:
                raise netsim.Unresolved(f"PA{bit} undefined at pins {pins:02x}")
            read |= lvl << bit
    return lines, read


class NetlistWiring(Wiring):
    """kimulator wiring computed from the adapter netlist."""

    def host(self, pins):
        """Lines left released by the host side alone."""
        return port_eval(pins & 0xFF)[0]

    def read(self, pins, lines):
        """Port A read with the drives pulling the lines that are low."""
        return port_eval(pins & 0xFF, ~lines & (ATN | CLK | DATA))[1]


def decode_trace(steps, dt=2e-4):
    """IEC RESET voltages over (seconds, dtr, rts, vio) steps after settling;
    dtr and rts are pin levels, low asserted."""
    w = World()
    for _ in range(50):
        w.c.step(1e-3)
    src = w.module_sources
    trace = []
    for seconds, dtr, rts, vio in steps:
        w.c.drive(src["3V3"], vio)
        w.c.drive(src["dtr"], vio * dtr)
        w.c.drive(src["rts"], vio * rts)
        for _ in range(int(round(seconds / dt))):
            trace.append(w.c.step(dt)["IEC_RESET"])
    return trace
