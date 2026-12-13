"""KiCad board (.kicad_pcb) reader: footprint pads, outline and connectivity.

Coordinates are the file's: mm, y down. ``netlist(board)`` gives a
``kinet.Netlist`` of the parts in the schematic, so a routed board compares
with the design's netlist without KiCad.
"""

import math
from pathlib import Path
from typing import NamedTuple

import kinet
import netsim

# Sheet resistance of 1 oz (35 um) copper at 20 C, ohms per square.
COPPER_OHMS_SQ = 1.72e-8 / 35e-6


PAD_REACH = 1.5


class Pad(NamedTuple):
    """A footprint pad in board coordinates."""

    number: str
    x: float
    y: float
    net: str
    kind: str


class Footprint(NamedTuple):
    """A placed footprint."""

    ref: str
    lib_id: str
    value: str
    x: float
    y: float
    rot: float
    attrs: tuple
    pads: tuple
    fab: tuple
    yard: tuple


def rotate(x, y, degrees):
    """Footprint-local x, y turned by KiCad's counter-clockwise rotation, y down."""
    a = math.radians(degrees)
    return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))


def _at(node):
    at = kinet.find(node, "at")[0]
    return float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0


def _points(node, prefix, layer):
    """Start and end points of node's line, rectangle and polygon graphics
    (prefix "fp" or "gr") on layer."""
    out = []
    for kind in ("line", "rect", "poly"):
        for g in kinet.find(node, f"{prefix}_{kind}"):
            if kinet.value(g, "layer") == layer:
                for key in ("start", "end"):
                    for e in kinet.find(g, key):
                        out.append((float(e[1]), float(e[2])))
    return out


def _footprint(node):  # pylint: disable=too-many-locals
    props = {p[1]: p[2] for p in kinet.find(node, "property") if len(p) > 2}
    x, y, rot = _at(node)
    pads = []
    for pad in kinet.find(node, "pad"):
        px, py, _ = _at(pad)
        dx, dy = rotate(px, py, rot)
        net = kinet.find(pad, "net")
        pads.append(
            Pad(pad[1], x + dx, y + dy, net[0][2] if net else "", pad[2]),
        )
    fab, yard = _points(node, "fp", "F.Fab"), _points(node, "fp", "F.CrtYd")
    attrs = tuple(kinet.find(node, "attr")[0][1:]) if kinet.find(node, "attr") else ()
    return Footprint(
        props.get("Reference", ""),
        node[1],
        props.get("Value", ""),
        x,
        y,
        rot,
        attrs,
        tuple(pads),
        tuple(fab),
        tuple(yard),
    )


class Board:
    """Footprints and the Edge.Cuts outline of a board file."""

    def __init__(self, text):
        (self.root,) = kinet.parse(text)
        self.footprints = {
            fp.ref: fp for fp in map(_footprint, kinet.find(self.root, "footprint"))
        }
        self.edges = []
        for kind in ("gr_line", "gr_arc", "gr_rect"):
            for g in kinet.find(self.root, kind):
                if kinet.value(g, "layer") == "Edge.Cuts":
                    pts = [
                        (float(e[1]), float(e[2]))
                        for key in ("start", "mid", "end")
                        for e in kinet.find(g, key)
                    ]
                    self.edges.append((kind, tuple(pts)))
        self.vias = len(kinet.find(self.root, "via"))
        self.net_names = {n[1]: n[2] for n in kinet.find(self.root, "net")}
        self.segment_nets = [
            self.net_names[kinet.value(s, "net")]
            for s in kinet.find(self.root, "segment")
        ]
        self.segments = [
            (
                tuple(float(v) for v in kinet.find(s, "start")[0][1:3]),
                tuple(float(v) for v in kinet.find(s, "end")[0][1:3]),
                float(kinet.value(s, "width")),
                kinet.value(s, "layer"),
            )
            for s in kinet.find(self.root, "segment")
        ]

    def bbox(self):
        """Outline bounding box (x0, y0, x1, y1)."""
        xs = [p[0] for _, pts in self.edges for p in pts]
        ys = [p[1] for _, pts in self.edges for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def pad(self, ref, number):
        """The first pad of ref with this number."""
        return next(p for p in self.footprints[ref].pads if p.number == str(number))

    def fab_box(self, ref):
        """F.Fab extent of ref in board coordinates (x0, y0, x1, y1)."""
        return self._extent(ref, "fab")

    def yard_box(self, ref):
        """Courtyard extent of ref in board coordinates (x0, y0, x1, y1)."""
        return self._extent(ref, "yard")

    def _extent(self, ref, kind):
        fp = self.footprints[ref]
        pts = [rotate(x, y, fp.rot) for x, y in getattr(fp, kind)]
        return _box([(fp.x + x, fp.y + y) for x, y in pts])

    def layer_box(self, layer):
        """Extent of the board's own lines on layer (x0, y0, x1, y1)."""
        return _box(_points(self.root, "gr", layer))

    def net_circuit(self, net):
        """The net's tracks as a netsim circuit of resistors.

        Track ends within a pad's reach join the pad, named "ref.number";
        other ends that meet (vias included) join each other.
        """
        pads = {
            (fp.ref, p.number): (p.x, p.y)
            for fp in self.footprints.values()
            for p in fp.pads
            if p.net == net
        }

        def node(pt):
            near = min(pads, key=lambda k: math.dist(pads[k], pt))
            if math.dist(pads[near], pt) < PAD_REACH:
                return "{}.{}".format(*near)
            return "{:.3f},{:.3f}".format(*pt)

        circuit = netsim.Circuit()
        for (start, end, width, _), name in zip(self.segments, self.segment_nets):
            if name == net:
                ohms = COPPER_OHMS_SQ * math.dist(start, end) / width
                circuit.resistor(node(start), node(end), max(ohms, 1e-9))
        return circuit

    def resistance(self, net, a, b):
        """Track resistance of net between pads a and b, each (ref, number);
        infinite if the tracks do not join them."""
        circuit = self.net_circuit(net)
        a_node, b_node = "{}.{}".format(*a), "{}.{}".format(*b)
        circuit.node(a_node)
        circuit.node(b_node)
        circuit.source(a_node, 1.0, 1e-6)
        circuit.resistor(b_node, netsim.GND, 1e-6)
        v = circuit.solve()
        amps = v[b_node] / 1e-6
        return (v[a_node] - v[b_node]) / amps if amps > 1e-9 else math.inf

    def track_length(self):
        """Total length of track segments, mm."""
        return sum(math.dist(a, b) for a, b, _, _ in self.segments)


def _box(pts):
    xs = [x for x, _ in pts]
    ys = [y for _, y in pts]
    return min(xs), min(ys), max(xs), max(ys)


def read(path):
    """Board from a .kicad_pcb file."""
    return Board(Path(path).read_text(encoding="utf-8"))


def netlist(board):
    """The board's parts and pad connectivity as a kinet.Netlist."""
    comps, nets = {}, {}
    for fp in board.footprints.values():
        if "board_only" in fp.attrs:
            continue
        comps[fp.ref] = kinet.Component(fp.value, fp.lib_id, "", "")
        for pad in fp.pads:
            if pad.net and not pad.net.startswith("unconnected-"):
                nets.setdefault(pad.net, set()).add((fp.ref, pad.number))
    return kinet.Netlist(comps, nets)
