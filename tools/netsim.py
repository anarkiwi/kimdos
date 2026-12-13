"""Switch-level DC and transient evaluation of a circuit.

Resistors and capacitors are linear; diodes, BJT junctions and open collector
gates are switches with fixed drops, their states iterated until consistent.
``from_netlist`` builds a circuit from a ``kinet.Netlist``.
"""

import re
from dataclasses import dataclass, field

import numpy as np

GND = "GND"
GMIN = 1e-9
RON = 10.0
TTL_VIL, TTL_VIH = 0.8, 2.0
SI, SCHOTTKY, LED_VF = 0.65, 0.3, 2.0
VBE, BETA = 0.65, 40.0
MAX_ITER = 500
SUFFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6}
# Bourns MF-RHT one hour post-trip resistance R1max, ohms, by value.
POLYFUSE_R1MAX = {
    "MF-RHT100": 0.43,
    "MF-RHT200": 0.110,
    "MF-RHT300": 0.079,
    "MF-RHT400": 0.060,
    "MF-RHT500": 0.045,
}
# Maximum initial contact resistance of a closed switch, ohms, by footprint.
SWITCH_RMAX = {
    "kimdos:SW_E-Switch_100SP1T1B4M2QE": 0.010,
    "Button_Switch_THT:SW_CW_GPTS203211B": 0.100,
}
JUMPER_OHMS = 0.05


def parse_value(text):
    """Ohms or farads from a value such as 4k7, 10k, 100nF, 4.7uF or 470uF 16V."""
    m = re.match(r"^(\d+(?:\.\d+)?)([pnumkM]?)(\d*)", text.strip())
    if not m:
        raise ValueError(f"no value in {text!r}")
    whole, prefix, frac = m.groups()
    number = float(f"{whole}.{frac}") if frac else float(whole)
    return number * SUFFIX.get(prefix, 1.0)


@dataclass
class Diode:
    """Anode to cathode: on is a drop vf behind ron, off is open."""

    anode: str
    cathode: str
    vf: float
    ron: float = RON
    on: bool = False

    def current(self, v):
        """Forward current at node voltages v."""
        return (
            (v[self.anode] - v[self.cathode] - self.vf) / self.ron if self.on else 0.0
        )


@dataclass
class Bjt:  # pylint: disable=too-many-instance-attributes
    """NPN (pnp False) or PNP; the base junction decides, C-E is a switch."""

    base: str
    collector: str
    emitter: str
    pnp: bool
    beta: float = BETA
    vce: float = 0.0
    junction: Diode = field(init=False)
    switch: Diode = field(init=False)

    def __post_init__(self):
        if self.pnp:
            self.junction = Diode(self.emitter, self.base, VBE)
            self.switch = Diode(self.emitter, self.collector, self.vce)
        else:
            self.junction = Diode(self.base, self.emitter, VBE)
            self.switch = Diode(self.collector, self.emitter, self.vce)

    @property
    def on(self):
        """Whether the base junction conducts."""
        return self.junction.on

    def saturated(self, v):
        """Whether an on transistor's collector current is within beta Ib."""
        if not self.on:
            return True
        s = self.switch
        ic = (v[s.anode] - v[s.cathode] - s.vf) / s.ron
        return -1e-6 <= ic <= self.beta * self.junction.current(v)


@dataclass
class Gate:
    """Open collector inverter: input above vih pulls output to GND."""

    input: str
    output: str
    vil: float = TTL_VIL
    vih: float = TTL_VIH
    on: bool = False


class Unresolved(Exception):
    """The switch states did not settle, or a gate input is undefined."""


class Circuit:  # pylint: disable=too-many-instance-attributes
    """Nets joined by elements; GND is 0 V."""

    def __init__(self):
        self.resistors, self.sources, self.caps = [], [], []
        self.sinks = []
        self.diodes, self.bjts, self.gates = [], [], []
        self.charge = {}
        self.nodes = {}

    def node(self, name):
        """Index of a net (GND is None)."""
        if name == GND:
            return None
        return self.nodes.setdefault(name, len(self.nodes))

    def _nodes(self, *names):
        for name in names:
            self.node(name)

    def resistor(self, a, b, ohms):
        """Resistor between nets a and b."""
        self._nodes(a, b)
        self.resistors.append((a, b, ohms))

    def source(self, net, volts, ohms):
        """Drive net to volts through ohms; returns its index for ``drive``."""
        self.node(net)
        self.sources.append([net, volts, ohms])
        return len(self.sources) - 1

    def drive(self, index, volts, ohms=None):
        """Change a source's voltage, and resistance if given."""
        self.sources[index][1] = volts
        if ohms is not None:
            self.sources[index][2] = ohms

    def sink(self, a, b, amps):
        """Constant current from net a to net b."""
        self._nodes(a, b)
        self.sinks.append((a, b, amps))

    def capacitor(self, a, b, farads):
        """Capacitor: open in DC, integrated by ``step``."""
        self._nodes(a, b)
        self.caps.append((a, b, farads))
        self.charge[len(self.caps) - 1] = 0.0

    def diode(self, anode, cathode, vf):
        """Diode with forward drop vf."""
        self._nodes(anode, cathode)
        self.diodes.append(Diode(anode, cathode, vf))

    def bjt(
        self, base, collector, emitter, pnp=False, vce=0.0
    ):  # pylint: disable=too-many-arguments,too-many-positional-arguments
        """NPN or PNP transistor; vce is its saturation voltage."""
        self._nodes(base, collector, emitter)
        self.bjts.append(Bjt(base, collector, emitter, pnp, vce=vce))

    def gate(self, inp, out):
        """Open collector inverter."""
        self._nodes(inp, out)
        self.gates.append(Gate(inp, out))

    def _switches(self):
        for b in self.bjts:
            yield b.junction
        yield from self.diodes

    def _solve(self, dt):  # pylint: disable=too-many-locals
        n = len(self.nodes)
        g, i = np.zeros((n, n)), np.zeros(n)
        g[np.diag_indices(n)] = GMIN

        def stamp(a, b, cond, amps=0.0):
            ia, ib = self.node(a), self.node(b)
            for x, y, s in ((ia, ia, 1), (ib, ib, 1), (ia, ib, -1), (ib, ia, -1)):
                if x is not None and y is not None:
                    g[x, y] += s * cond
            if ia is not None:
                i[ia] += amps
            if ib is not None:
                i[ib] -= amps

        for a, b, ohms in self.resistors:
            stamp(a, b, 1.0 / ohms)
        for net, volts, ohms in self.sources:
            stamp(net, GND, 1.0 / ohms, volts / ohms)
        for a, b, amps in self.sinks:
            stamp(a, b, 0.0, -amps)
        if dt:
            for k, (a, b, farads) in enumerate(self.caps):
                stamp(a, b, farads / dt, farads / dt * self.charge[k])
        for d in self._switches():
            if d.on:
                stamp(d.anode, d.cathode, 1.0 / d.ron, d.vf / d.ron)
        for b in self.bjts:
            if b.on:
                s = b.switch
                stamp(s.anode, s.cathode, 1.0 / s.ron, s.vf / s.ron)
        for gt in self.gates:
            if gt.on:
                stamp(gt.output, GND, 1.0 / RON)
        x = np.linalg.solve(g, i)
        v = {name: float(x[k]) for name, k in self.nodes.items()}
        v[GND] = 0.0
        return v

    def _violations(self, v):
        """(margin, element, wanted state) for every switch in the wrong state."""
        out = []
        for d in self._switches():
            if d.on and d.current(v) < 0:
                out.append((-d.current(v) * d.ron, d, False))
            elif not d.on and v[d.anode] - v[d.cathode] > d.vf:
                out.append((v[d.anode] - v[d.cathode] - d.vf, d, True))
        for gt in self.gates:
            vin = v[gt.input]
            if gt.on and vin <= gt.vil:
                out.append((gt.vil - vin, gt, False))
            elif not gt.on and vin >= gt.vih:
                out.append((vin - gt.vih, gt, True))
        return out

    def _state(self):
        return tuple(d.on for d in self._switches()) + tuple(g.on for g in self.gates)

    def solve(self, dt=None, strict=True):
        """Node voltages with consistent switch states.

        Every wrong switch flips at once until a state repeats, then only the
        one furthest from its threshold. strict: undefined gate inputs raise.
        """
        seen, single = set(), False
        for _ in range(MAX_ITER):
            v = self._solve(dt)
            wrong = self._violations(v)
            if not wrong:
                bad = [g.input for g in self.gates if g.vil < v[g.input] < g.vih]
                if bad and strict:
                    raise Unresolved(f"undefined gate inputs {bad}")
                return v
            state = self._state()
            single |= state in seen
            seen.add(state)
            if single:
                wrong = [max(wrong, key=lambda w: w[0])]
            for _, element, want in wrong:
                element.on = want
        raise Unresolved("switch states did not settle")

    def step(self, dt):
        """Advance the capacitors by dt seconds; returns node voltages."""
        v = self.solve(dt)
        for k, (a, b, _) in enumerate(self.caps):
            self.charge[k] = v[a] - v[b]
        return v

    def unsaturated(self, v):
        """On transistors short of saturation, as (base, collector) nets."""
        return [(b.base, b.collector) for b in self.bjts if not b.saturated(v)]


def from_netlist(net, closed=(), models=None):
    """Circuit of a netlist's parts; connectors are left to the caller.

    closed: references of switches and jumpers that conduct. models: extra
    builders by (lib, part), called as f(circuit, ref, pins) with pins a
    function from pin number to net name.
    """
    circuit = Circuit()
    builders = dict(MODELS)
    builders.update(models or {})
    for ref, comp in sorted(net.components.items()):
        build = builders.get((comp.lib, comp.part))
        if build is None:
            continue

        def pins(num, ref=ref):
            return net.net(ref, num) or f"{ref}.{num}"

        build(circuit, ref, pins, comp, ref in closed)
    return circuit


def _r(c, _ref, p, comp, _closed):
    c.resistor(p("1"), p("2"), parse_value(comp.value))


def _c(c, _ref, p, comp, _closed):
    c.capacitor(p("1"), p("2"), parse_value(comp.value))


def _diode(vf):
    def build(c, _ref, p, _comp, _closed):
        c.diode(p("2"), p("1"), vf)

    return build


def _bjt(pnp, vce=0.0):
    def build(c, _ref, p, _comp, _closed):
        c.bjt(p("2"), p("3"), p("1"), pnp, vce)

    return build


def saturating(vce):
    """BJT builders with a saturation voltage, for ``from_netlist(models=)``."""
    return {
        ("Transistor_BJT", "2N3904"): _bjt(False, vce),
        ("Transistor_BJT", "2N3906"): _bjt(True, vce),
    }


def _switch(c, _ref, p, comp, closed):
    if closed:
        c.resistor(p("1"), p("2"), SWITCH_RMAX.get(comp.footprint, JUMPER_OHMS))


def _spdt(c, _ref, p, comp, closed):
    """Common B (pin 2) to C (pin 3) when closed, to A (pin 1) when open."""
    c.resistor(p("2"), p("3") if closed else p("1"), SWITCH_RMAX[comp.footprint])


def _fuse(c, _ref, p, comp, _closed):
    c.resistor(p("1"), p("2"), POLYFUSE_R1MAX[comp.value])


def _open_collector_hex(c, ref, p, _comp, _closed):
    pairs = (("1", "2"), ("3", "4"), ("5", "6"), ("9", "8"), ("11", "10"), ("13", "12"))
    for a, y in pairs:
        ttl_input(c, f"{ref}.{a}", p(a), p("14"))
        c.gate(p(a), p(y))


def ttl_input(
    c, name, net, vcc, *, ohms=4000.0, vf=SI
):  # pylint: disable=too-many-arguments
    """TTL input: ohms from vcc through a junction, sourcing current when low.

    Standard TTL is 4k and a silicon junction; LS about 10k and a Schottky.
    """
    inner = f"{name}.in"
    c.resistor(vcc, inner, ohms)
    c.diode(inner, net, vf)


MODELS = {
    ("Device", "R"): _r,
    ("Device", "C"): _c,
    ("Device", "C_Polarized"): _c,
    ("Diode", "BAT85"): _diode(SCHOTTKY),
    ("Device", "LED"): _diode(LED_VF),
    ("Transistor_BJT", "2N3904"): _bjt(False),
    ("Transistor_BJT", "2N3906"): _bjt(True),
    ("74xx", "74LS06"): _open_collector_hex,
    ("Switch", "SW_SPST"): _switch,
    ("Switch", "SW_SPDT"): _spdt,
    ("Jumper", "Jumper_2_Open"): _switch,
    ("Device", "Polyfuse"): _fuse,
}
