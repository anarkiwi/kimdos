"""Extract a netlist from a schematic PDF plotted by KiCad.

Connectivity is rebuilt from the plotted strokes, their plotting order and the
text; the rules, and the ``Params`` that tune them, are in docs/pdfnet.md.
"""

import argparse
import bisect
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pymupdf
from tqdm import tqdm

KICAD6 = {
    "wire": (0.0, 0.518, 0.0),
    "bus": (0.0, 0.0, 0.518),
    "symbol": (0.518, 0.0, 0.0),
    "pin_number": (0.518, 0.0, 0.0),
    "field": (0.0, 0.518, 0.518),
    "label": (0.0, 0.0, 0.0),
}

REF_RE = re.compile(r"^([A-Z]+)(\d+)([A-Z]?)$")

HEX_TJ = re.compile(rb"(<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\)])*\))\s*Tj")


@dataclass
class Params:  # pylint: disable=too-many-instance-attributes
    """Colours and distances (in PDF points) that drive the extraction."""

    colors: dict = field(default_factory=lambda: dict(KICAD6))
    color_tol: float = 0.03
    tol: float = 0.25
    pin_min: float = 2.5
    pin_max: float = 40.0
    junction_max: float = 4.0
    pin_number_dist: float = 6.0
    pin_name_gap: float = 10.0
    pin_name_perp: tuple = (0.0, 3.0)
    port_max: float = 20.0
    label_anchor: tuple = (0.5, 1.2)
    label_tol: float = 1.5


@dataclass
class Text:  # pylint: disable=too-many-instance-attributes
    """One plotted text string; ink is the box of its plotted strokes."""

    s: str
    bbox: tuple
    vertical: bool
    seq: int
    color: tuple = None
    ink: tuple = None
    used: str = ""

    @property
    def center(self):
        """Middle of the text's box."""
        x0, y0, x1, y1 = self.bbox
        return ((x0 + x1) / 2, (y0 + y1) / 2)


@dataclass
class Path:  # pylint: disable=too-many-instance-attributes
    """One stroked or filled path: its colours, segments and bounding box."""

    stroke: tuple
    fill: tuple
    segs: list
    bbox: tuple
    straight: bool
    seq: int


@dataclass
class Stub:  # pylint: disable=too-many-instance-attributes
    """A pin: outer (connection) end, inner (body) end, number and name."""

    outer: tuple
    inner: tuple
    path: int
    number: str = None
    name: str = None
    ref: str = None
    unit: str = ""
    loose: bool = False


@dataclass
class Record:
    """The paths, pins and field texts of one plotted symbol or label."""

    paths: list = field(default_factory=list)
    stubs: list = field(default_factory=list)
    fields: list = field(default_factory=list)
    loose: list = field(default_factory=list)
    ref: Text = None


def _same(a, b, tol):
    if a is None or b is None:
        return False
    return max(abs(x - y) for x, y in zip(a, b)) <= tol


def _bezier(p0, p1, p2, p3, n=8):
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    pts = (
        (1 - t) ** 3 * p0
        + 3 * (1 - t) ** 2 * t * p1
        + 3 * (1 - t) * t**2 * p2
        + t**3 * p3
    )
    return [(tuple(pts[i]), tuple(pts[i + 1])) for i in range(n)]


def _path_segs(items):
    segs = []
    for item in items:
        kind = item[0]
        if kind == "l":
            segs.append(((item[1].x, item[1].y), (item[2].x, item[2].y)))
        elif kind == "c":
            segs.extend(_bezier(*[np.array((q.x, q.y)) for q in item[1:5]]))
        elif kind in ("re", "qu"):
            q = item[1].quad if kind == "re" else item[1]
            c = [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]
            segs.extend((c[i], c[(i + 1) % 4]) for i in range(4))
    return segs


def _utf16_shows(page):
    """UTF-16 strings of the page's Tj operators, in order (None if not hex)."""
    data = b"".join(page.parent.xref_stream(x) for x in page.get_contents())
    out = []
    for op in HEX_TJ.findall(data):
        raw = bytes.fromhex(op[1:-1].decode()) if op.startswith(b"<") else b""
        wide = raw[:2] == b"\xfe\xff"
        out.append(raw[2:].decode("utf-16-be", "replace") if wide else None)
    return out


def _read_paths(page):
    paths, seen = [], set()
    for d in sorted(page.get_drawings(), key=lambda d: d["seqno"]):
        segs = _path_segs(d["items"])
        if d.get("closePath") and segs and segs[-1][1] != segs[0][0]:
            segs.append((segs[-1][1], segs[0][0]))
        stroke = tuple(d["color"]) if d.get("color") and "s" in d["type"] else None
        fill = tuple(d["fill"]) if d.get("fill") and "f" in d["type"] else None
        key = (
            stroke,
            fill,
            tuple(round(v, 2) for seg in segs for pt in seg for v in pt),
        )
        if not segs or key in seen:
            continue
        seen.add(key)
        r = d["rect"]
        straight = len(d["items"]) == 1 and d["items"][0][0] == "l"
        box = (r.x0, r.y0, r.x1, r.y1)
        paths.append(Path(stroke, fill, segs, box, straight, d["seqno"]))
    return paths


def _read_texts(page):
    texts, seen = [], set()
    spans = sorted(page.get_texttrace(), key=lambda sp: sp["seqno"])
    shows = _utf16_shows(page)
    if len(shows) != len(spans):
        shows = [None] * len(spans)
    for span, wide in zip(spans, shows):
        s = (wide or "".join(chr(c[0]) for c in span["chars"])).strip()
        bbox = tuple(span["bbox"])
        key = (s, tuple(round(v, 1) for v in bbox))
        if not s or key in seen:
            continue
        seen.add(key)
        vertical = abs(span["dir"][1]) > abs(span["dir"][0])
        texts.append(Text(s, bbox, vertical, span["seqno"]))
    return texts


def read_page(page):
    """Paths and texts of a page in plotting order, without repeats.

    KiCad plots symbols twice; the first copy is kept. Strings KiCad writes as
    UTF-16 hex are decoded from the content stream.
    """
    return _read_paths(page), _read_texts(page)


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        """Root of a's set."""
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        """Merge the sets of a and b."""
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def _seg_dist(pts, a, b):
    """Distance from each of pts (N x 2) to segment a-b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    den = float(d @ d)
    t = np.zeros(len(pts)) if den == 0 else np.clip((pts - a) @ d / den, 0.0, 1.0)
    return np.hypot(*(pts - (a + t[:, None] * d)).T)


def _pt_segs(p, segs):
    """Distance from point p to each segment of segs (N x 2 x 2)."""
    p = np.asarray(p, float)
    a, d = segs[:, 0], segs[:, 1] - segs[:, 0]
    den = np.einsum("ij,ij->i", d, d)
    t = np.einsum("ij,ij->i", p - a, d)
    t = np.clip(np.divide(t, den, out=np.zeros_like(t), where=den > 0), 0.0, 1.0)
    return np.hypot(*(p - (a + t[:, None] * d)).T)


class Grid:
    """Points bucketed on a square grid for neighbourhood queries."""

    def __init__(self, pts, cell=8.0):
        self.pts = np.asarray(pts, float).reshape((-1, 2))
        self.cell = cell
        self.buckets = defaultdict(list)
        for i, (x, y) in enumerate(self.pts):
            self.buckets[(int(x // cell), int(y // cell))].append(i)

    def in_box(self, x0, y0, x1, y1):
        """Indices of points in cells overlapping the box (a superset)."""
        c = self.cell
        out = []
        for i in range(int(x0 // c) - 1, int(x1 // c) + 2):
            for j in range(int(y0 // c) - 1, int(y1 // c) + 2):
                out.extend(self.buckets.get((i, j), ()))
        return np.array(out, dtype=int)

    def on_seg(self, a, b, r):
        """Indices of points within r of segment a-b (a point if a == b)."""
        idx = self.in_box(
            min(a[0], b[0]) - r,
            min(a[1], b[1]) - r,
            max(a[0], b[0]) + r,
            max(a[1], b[1]) + r,
        )
        if not idx.size:
            return idx
        return idx[_seg_dist(self.pts[idx], a, b) <= r]

    def near(self, p, r):
        """Indices of points within r of p."""
        return self.on_seg(p, p, r)


class SegGrid:  # pylint: disable=too-few-public-methods
    """Segments bucketed on a square grid for point queries."""

    def __init__(self, segs, cell=8.0):
        self.segs = np.asarray(segs, float).reshape((-1, 2, 2))
        self.cell = cell
        self.buckets = defaultdict(list)
        if not self.segs.size:
            return
        lo = np.floor(self.segs.min(axis=1) / cell).astype(int)
        hi = np.floor(self.segs.max(axis=1) / cell).astype(int)
        for k in range(len(self.segs)):
            for i in range(lo[k, 0], hi[k, 0] + 1):
                for j in range(lo[k, 1], hi[k, 1] + 1):
                    self.buckets[(i, j)].append(k)

    def near(self, p, r):
        """Indices of segments within r of point p."""
        c = self.cell
        idx = set()
        for i in range(int((p[0] - r) // c), int((p[0] + r) // c) + 1):
            for j in range(int((p[1] - r) // c), int((p[1] + r) // c) + 1):
                idx.update(self.buckets.get((i, j), ()))
        idx = np.array(sorted(idx), dtype=int)
        if not idx.size:
            return idx
        return idx[_pt_segs(p, self.segs[idx]) <= r]


def _contains(outer, inner, tol):
    return (
        outer[0] <= inner[0] + tol
        and outer[1] <= inner[1] + tol
        and outer[2] >= inner[2] - tol
        and outer[3] >= inner[3] - tol
    )


def _box_dist(p, box):
    x0, y0, x1, y1 = box
    return float(np.hypot(max(x0 - p[0], 0, p[0] - x1), max(y0 - p[1], 0, p[1] - y1)))


def _along(st, t):
    """Stub orientation, text offset across it, text position along it, extent."""
    (ox, oy), (ix, iy) = st.outer, st.inner
    cx, cy = t.center
    if abs(oy - iy) < 0.01:
        return True, cy - oy, cx, (min(ox, ix), max(ox, ix))
    return False, cx - ox, cy, (min(oy, iy), max(oy, iy))


def _r(v):
    return "(" + ",".join("%.1f" % x for x in v) + ")"


def _num_key(s):
    return [
        (0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", s)
    ]


def _pin_key(rp):
    return (_num_key(rp[0]), _num_key(rp[1]))


class Extractor:  # pylint: disable=too-many-instance-attributes
    """Rebuilds the netlist of one page from its paths and texts."""

    def __init__(self, paths, texts, params=None):
        self.prm = params or Params()
        self.paths, self.texts = paths, texts
        self.warnings = []
        self.wires, self.junctions, self.stubs, self.symbol = [], [], [], []
        self.buses, self.dead = [], set()
        self.glyphs = set()
        self.flags = []
        self.records = []
        self.ports = []
        self.labels = []

    def _is(self, color, role):
        return _same(color, self.prm.colors[role], self.prm.color_tol)

    def _free(self, role):
        return [t for t in self.texts if not t.used and self._is(t.color, role)]

    def color_texts(self):
        """Give each text the colour and ink box of its plotted glyph strokes.

        KiCad plots a text's strokes right after the invisible text: the run
        of same-coloured strokes that follow it, inside its box grown by a text
        height, are its glyphs. A closed outline plotted next, around the
        glyphs, makes the text a global or hierarchical label.
        """
        seqs = [p.seq for p in self.paths]
        order = sorted(self.texts, key=lambda t: t.seq)
        for n, t in enumerate(order):
            stop = order[n + 1].seq if n + 1 < len(order) else float("inf")
            self._glyph_run(t, bisect.bisect(seqs, t.seq), stop)

    def _glyph_run(self, t, start, stop):
        x0, y0, x1, y1 = t.bbox
        h = (x1 - x0) if t.vertical else (y1 - y0)
        grown = (x0 - h, y0 - h, x1 + h, y1 + h)
        mine = []
        for i in range(start, len(self.paths)):
            p = self.paths[i]
            if p.seq > stop or not p.stroke:
                break
            if t.color is not None and not _same(p.stroke, t.color, 0.01):
                break
            if mine and self._outline(p, t, h):
                self.flags.append((t, i))
                self.glyphs.add(i)
                t.used = "port"
                break
            if not _contains(grown, p.bbox, 0) or not self._glyph_sized(p, t, h):
                break
            t.color = tuple(round(c, 3) for c in p.stroke)
            mine.append(i)
            ink = np.array([self.paths[k].bbox for k in mine])
            t.ink = (ink[:, 0].min(), ink[:, 1].min(), ink[:, 2].max(), ink[:, 3].max())
        self.glyphs.update(mine)

    @staticmethod
    def _glyph_sized(p, t, h):
        """Glyph strokes are no longer than a text height, overbars aside."""
        x0, y0, x1, y1 = p.bbox
        along, across = (y1 - y0, x1 - x0) if t.vertical else (x1 - x0, y1 - y0)
        return across <= h and (along <= h or "~{" in t.s)

    def _outline(self, p, t, h):
        """Whether p is a closed shape around t's ink, at most a few heights out."""
        (a, _), (_, z) = p.segs[0], p.segs[-1]
        if len(p.segs) < 3 or not _same(a, z, self.prm.tol):
            return False
        x0, y0, x1, y1 = t.ink
        far = (x0 - 4 * h, y0 - 4 * h, x1 + 4 * h, y1 + 4 * h)
        return _contains(p.bbox, t.ink, 0) and _contains(far, p.bbox, 0)

    def split_geometry(self):
        """Wires, buses, junction dots, and symbol strokes."""
        for i, p in enumerate(self.paths):
            w = max(p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1])
            if self._is(p.fill, "wire") and w <= self.prm.junction_max:
                self.junctions.append(
                    ((p.bbox[0] + p.bbox[2]) / 2, (p.bbox[1] + p.bbox[3]) / 2)
                )
            elif self._is(p.stroke, "wire"):
                self.wires.extend(p.segs)
            elif self._is(p.stroke, "bus"):
                self.buses.extend(p.segs)
            elif self._is(p.stroke, "symbol"):
                self.symbol.append(i)
        buses = SegGrid(self.buses)
        for k, (a, b) in enumerate(self.wires):
            if abs(a[0] - b[0]) > 0.01 and abs(a[1] - b[1]) > 0.01:
                for end, pt in enumerate((a, b)):
                    if buses.near(pt, self.prm.tol).size:
                        self.dead.add((k, end))

    def _ends(self):
        """Wire ends that connect to other wires, with their wire's index.

        The bus end of a bus entry (a diagonal wire ending on a bus) does not.
        """
        return [
            (pt, k)
            for k, seg in enumerate(self.wires)
            for end, pt in enumerate(seg)
            if (k, end) not in self.dead
        ]

    def _pin_candidates(self):
        """Straight axial (or zero-length) symbol strokes of a pin's length."""
        prm, cand = self.prm, []
        for i in self.symbol:
            p = self.paths[i]
            (a, b), w = p.segs[0], max(p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1])
            axial = abs(a[0] - b[0]) < 0.01 or abs(a[1] - b[1]) < 0.01
            if p.straight and axial and (w == 0 or prm.pin_min <= w <= prm.pin_max):
                cand.append(i)
        return cand

    def find_stubs(self):
        """Pins: candidates with one end on a wire end, junction dot, label
        flag or another pin's end."""
        tol = self.prm.tol
        cand = self._pin_candidates()
        flags = [pt for _, i in self.flags for seg in self.paths[i].segs for pt in seg]
        ends = Grid([pt for pt, _ in self._ends()] + self.junctions + flags)
        chosen = {}
        for i in cand:
            a, b = self.paths[i].segs[0]
            ta, tb = ends.near(a, tol).size, ends.near(b, tol).size
            if ta and tb and a != b:
                self.warnings.append(
                    "pin-like stroke with both ends on wires at %s" % _r(a)
                )
            elif ta or tb:
                chosen[i] = (a, b) if ta else (b, a)
        grew = True
        while grew:
            outers = Grid([o for o, _ in chosen.values()])
            grew = False
            for i in set(cand) - set(chosen):
                a, b = self.paths[i].segs[0]
                for o, inner in ((a, b), (b, a)):
                    if i not in chosen and outers.near(o, tol).size:
                        chosen[i], grew = (o, inner), True
        self.stubs = [Stub(*chosen[i], i) for i in cand if i in chosen]

    def check_tees(self):
        """Warn about wire or pin ends on the middle of a wire with no dot."""
        tol = self.prm.tol
        grid = Grid([pt for pt, _ in self._ends()] + [s.outer for s in self.stubs])
        dots = Grid(self.junctions)
        for a, b in self.wires:
            for k in grid.on_seg(a, b, tol):
                p = grid.pts[k]
                if _same(p, a, tol) or _same(p, b, tol) or dots.near(p, tol).size:
                    continue
                self.warnings.append("end at %s on a wire without a dot" % _r(p))

    def _number_ok(self, st, t):
        horizontal, perp, pos, (lo, hi) = _along(st, t)
        return (
            t.vertical != horizontal
            and lo - 1 <= pos <= hi + 1
            and abs(perp) <= self.prm.pin_number_dist
        )

    def _name_ok(self, st, t):
        horizontal, perp, _, _ = _along(st, t)
        lo, hi = self.prm.pin_name_perp
        if t.vertical == horizontal or not lo <= perp <= hi:
            return False
        x0, y0, x1, y1 = t.ink or t.bbox
        k = 0 if horizontal else 1
        if st.inner[k] > st.outer[k]:
            gap = (x0, y0)[k] - st.inner[k]
        else:
            gap = st.inner[k] - (x1, y1)[k]
        return -0.5 <= gap <= self.prm.pin_name_gap

    def split_records(self):
        """Walk the plot in order, cutting it into symbols and naming pins.

        KiCad plots a symbol's body, then each pin's stroke followed by its
        name and number, then the symbol's fields, then the next symbol. A
        text right after a pin stroke that sits where that pin's name or number
        would is the pin's; any other text is a field, and a symbol stroke
        after a field starts the next record.
        """
        stub_of = {st.path: st for st in self.stubs}
        events = [(self.paths[i].seq, 0, i) for i in self.symbol]
        events += [
            (t.seq, 1, k)
            for k, t in enumerate(self.texts)
            if not t.used
            and (self._is(t.color, "field") or self._is(t.color, "symbol"))
        ]
        rec, in_fields, pin = Record(), False, None
        for _, kind, k in sorted(events):
            if kind:
                t = self.texts[k]
                if pin and self._pin_text(pin, t):
                    if t.used == "pin_number":
                        pin = None
                    continue
                pin = None
                rec.fields.append(t)
                in_fields = True
                continue
            if k in self.glyphs and k not in stub_of:
                continue
            if in_fields:
                self.records.append(rec)
                rec, in_fields = Record(), False
            rec.paths.append(k)
            if k in stub_of:
                pin = stub_of[k]
                rec.stubs.append(pin)
            elif self._loose_pin(k):
                pin = self._loose_pin(k)
                rec.loose.append(pin)
        self.records.append(rec)

    def _loose_pin(self, k):
        """An unconnected pin-like stroke, as a pin for its texts to match."""
        p = self.paths[k]
        if not p.straight or k in self.glyphs:
            return None
        a, b = p.segs[0]
        if abs(a[0] - b[0]) > 0.01 and abs(a[1] - b[1]) > 0.01:
            return None
        return Stub(a, b, k, loose=True)

    def _pin_text(self, pin, t):
        """Give t to pin as its number or name if it is placed like one."""
        if self._is(t.color, "pin_number") and self._number_ok(pin, t):
            pin.number, t.used = t.s, "pin_number"
            return True
        if pin.name or not self._is(t.color, "field"):
            return False
        flips = (pin, Stub(pin.inner, pin.outer, pin.path)) if pin.loose else (pin,)
        for st in flips:
            if self._name_ok(st, t):
                pin.name, t.used = t.s, "pin_name"
                return True
        return False

    def assign_refs(self):
        """A record whose first field is a designator (U10F: U10 unit F) is a part."""
        for rec in self.records:
            m = REF_RE.match(rec.fields[0].s) if rec.fields else None
            if m is None:
                continue
            rec.ref = rec.fields[0]
            rec.fields[0].used = "ref"
            for st in rec.stubs:
                st.ref, st.unit = m.group(1) + m.group(2), m.group(3)

    def find_ports(self):
        """Label flags, and small records with one field and no designator
        (power symbols), that touch a wire or pin end name its net."""
        ends = [pt for pt, _ in self._ends()]
        ends += [st.outer for st in self.stubs if st.ref]
        grid = Grid(ends)
        for t, i in self.flags:
            anchors = self._touching(grid, [i])
            if anchors:
                self.ports.append((t.s, anchors))
            else:
                self.warnings.append("label %s touches no wire" % t.s)
        loose = [
            (st, rec, e)
            for rec in self.records
            if rec.ref
            for st in rec.loose
            for e in (0, 1)
        ]
        loose_ends = Grid([(st.outer, st.inner)[e] for st, _, e in loose])
        for rec in self.records:
            if rec.ref or not rec.paths or len(rec.fields) > 1:
                continue
            box = np.array([self.paths[i].bbox for i in rec.paths])
            size = np.max(box[:, 2:].max(axis=0) - box[:, :2].min(axis=0))
            if size > self.prm.port_max:
                continue
            anchors = [st.outer for st in rec.stubs] + self._touching(grid, rec.paths)
            anchors += [
                self._promote(*loose[k])
                for k in self._touching(loose_ends, rec.paths, True)
            ]
            if not anchors:
                continue
            if not rec.fields:
                self.warnings.append("unnamed symbol at %s" % _r(anchors[0]))
                continue
            rec.fields[0].used = "port"
            self.ports.append((rec.fields[0].s, anchors))

    def _touching(self, grid, paths, index=False):
        """Points of grid (or their indices) on the segments of paths."""
        tol = self.prm.tol
        hits = [
            k
            for i in paths
            for a, b in self.paths[i].segs
            for k in grid.on_seg(a, b, tol)
        ]
        return hits if index else [tuple(grid.pts[k]) for k in hits]

    def _promote(self, st, rec, end):
        """Make an unconnected pin whose end touches a power symbol a pin."""
        if st in rec.loose:
            rec.loose.remove(st)
            if end:
                st.outer, st.inner = st.inner, st.outer
            m = REF_RE.match(rec.ref.s)
            st.ref, st.unit, st.loose = m.group(1) + m.group(2), m.group(3), False
            rec.stubs.append(st)
            self.stubs.append(st)
        return st.outer

    def find_labels(self):
        """Label-coloured texts whose anchor, just below the start or end of
        the text (left of it, if vertical), is on a wire."""
        prm = self.prm
        segs = np.array(self.wires, dtype=float).reshape((-1, 2, 2))
        if not segs.size:
            return
        dx, dy = prm.label_anchor
        for t in self._free("label"):
            x0, y0, x1, y1 = t.ink or t.bbox
            if t.vertical:
                anchors = ((x1 + dy, y1 + dx), (x1 + dy, y0 - dx))
            else:
                anchors = ((x0 - dx, y1 + dy), (x1 + dx, y1 + dy))
            dist = np.min([_pt_segs(p, segs) for p in anchors], axis=0)
            k = int(np.argmin(dist))
            if dist[k] <= prm.label_tol:
                t.used = "label"
                self.labels.append((t.s, k))

    def _terminals(self):
        """Connection points, and the wire, pin or port each belongs to."""
        nw, ns = len(self.wires), len(self.stubs)
        pts, who = [], []
        for pt, k in self._ends():
            pts.append(pt)
            who.append(k)
        for k, st in enumerate(self.stubs):
            pts.append(st.outer)
            who.append(nw + k)
        for k, (_, anchors) in enumerate(self.ports):
            pts += anchors
            who += [nw + ns + k] * len(anchors)
        return pts, who

    def _join_dots(self, uf, grid, who):
        """A junction dot joins every wire through it and every end on it."""
        tol = self.prm.tol
        wires = SegGrid(self.wires)
        for p in self.junctions:
            on = [int(k) for k in wires.near(p, tol)]
            on += [who[j] for j in grid.near(p, tol)]
            for other in on[1:]:
                uf.union(on[0], other)

    def build_nets(self):
        """Union wires, pins and ports at shared points, dots and names."""
        tol = self.prm.tol
        nw, ns = len(self.wires), len(self.stubs)
        uf = _UF(nw + ns + len(self.ports))
        pts, who = self._terminals()
        grid = Grid(pts)
        for k, p in enumerate(grid.pts):
            for j in grid.near(p, tol):
                uf.union(who[k], who[j])
        self._join_dots(uf, grid, who)
        names = [(s, k, 1) for s, k in self.labels]
        names += [(s, nw + ns + k, 0) for k, (s, _) in enumerate(self.ports)]
        first = {}
        for s, k, _ in names:
            uf.union(first.setdefault(s, k), k)
        return uf, names

    def run(self):
        """All stages; returns the netlist."""
        stages = [
            self.color_texts,
            self.split_geometry,
            self.find_stubs,
            self.check_tees,
            self.split_records,
            self.assign_refs,
            self.find_ports,
            self.find_labels,
        ]
        for stage in tqdm(stages, desc="pdfnet", leave=False):
            stage()
        return self.netlist(*self.build_nets())

    def dump(self, box):
        """Lines describing the pins, texts and ports inside box."""
        out = []
        for st in self.stubs:
            if _box_dist(st.outer, box) == 0:
                out.append(
                    "pin %s%s.%s %s outer=%s inner=%s"
                    % (st.ref, st.unit, st.number, st.name, _r(st.outer), _r(st.inner))
                )
        for t in self.texts:
            if _box_dist(t.center, box) == 0:
                out.append(
                    "text %r %s v=%s color=%s used=%s"
                    % (t.s, _r(t.bbox), t.vertical, t.color, t.used)
                )
        for s, pts in self.ports:
            if any(_box_dist(p, box) == 0 for p in pts):
                out.append("port %s %s" % (s, " ".join(_r(p) for p in pts)))
        return out

    def _number_hidden(self):
        """Pins with no plotted number become ?1, ?2... top-down, left-right."""
        hidden = defaultdict(list)
        for st in self.stubs:
            if st.ref and st.number is None:
                hidden[st.ref].append(st)
        for sts in hidden.values():
            sts.sort(key=lambda st: (st.outer[1], st.outer[0]))
            for n, st in enumerate(sts, 1):
                st.number = "?%d" % n

    def _components(self):
        comps = {}
        for rec in self.records:
            if not rec.ref:
                continue
            if not rec.stubs:
                self.warnings.append("%s has no connected pins" % rec.ref.s)
            m = REF_RE.match(rec.ref.s)
            comp = comps.setdefault(
                m.group(1) + m.group(2), {"value": None, "units": set(), "pins": {}}
            )
            comp["units"].add(m.group(3))
            if len(rec.fields) > 1 and comp["value"] is None:
                comp["value"] = rec.fields[1].s
            for st in rec.loose:
                if st.number:
                    comp["pins"][st.number] = {"name": st.name, "net": None}
        return comps

    def netlist(self, uf, names):
        """Nets with their names and pins, and each component's pin map.

        A net is named by its power or global label, else its local label,
        else after its first pin as KiCad does.
        """
        self._number_hidden()
        nets = defaultdict(lambda: {"labels": {}, "pins": set()})
        for s, k, rank in names:
            labels = nets[uf.find(k)]["labels"]
            labels[s] = min(rank, labels.get(s, rank))
        comps = self._components()
        for k, st in enumerate(self.stubs):
            if st.ref:
                root = uf.find(len(self.wires) + k)
                nets[root]["pins"].add((st.ref, st.number))
                comps[st.ref]["pins"][st.number] = {"name": st.name, "net": root}
        title = {root: _title(net) for root, net in nets.items()}
        for comp in comps.values():
            comp["units"] = sorted(comp["units"])
            for pin in comp["pins"].values():
                pin["net"] = title.get(pin["net"])
            comp["pins"] = dict(
                sorted(comp["pins"].items(), key=lambda kv: _num_key(kv[0]))
            )
        return {
            "nets": {
                title[r]: {
                    "labels": sorted(n["labels"]),
                    "pins": [list(p) for p in sorted(n["pins"], key=_pin_key)],
                }
                for r, n in sorted(nets.items(), key=lambda rn: title[rn[0]])
            },
            "components": dict(sorted(comps.items(), key=lambda kv: _num_key(kv[0]))),
            "warnings": self.warnings,
        }


def _title(net):
    if net["labels"]:
        return min(net["labels"], key=lambda s: (net["labels"][s], len(s), s))
    return "Net-(%s-Pad%s)" % min(net["pins"], key=_pin_key)


def extract(pdf, page=0, params=None):
    """Netlist of one page of a KiCad schematic PDF, given as a path or bytes."""
    doc = pymupdf.open(stream=pdf) if isinstance(pdf, bytes) else pymupdf.open(pdf)
    with doc:
        paths, texts = read_page(doc[page])
    return Extractor(paths, texts, params).run()


def net_of(netlist, ref, pin):
    """Name and (ref, pin) members of the net on ref.pin; (None, empty) if open."""
    name = netlist["components"][ref]["pins"][pin]["net"]
    if name is None:
        return None, set()
    return name, {tuple(p) for p in netlist["nets"][name]["pins"]}


def main(argv=None):
    """Write the netlist of a KiCad schematic PDF as JSON, or list named nets."""
    ap = argparse.ArgumentParser(description="Netlist from a KiCad schematic PDF.")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--output", help="JSON file (default stdout)")
    ap.add_argument("--page", type=int, default=0, help="page index (default 0)")
    ap.add_argument("--net", action="append", help="print only this net's pins")
    ap.add_argument("--dump", help="x0,y0,x1,y1: print what was found in this box")
    args = ap.parse_args(argv)
    if args.dump:
        with pymupdf.open(args.pdf) as doc:
            ex = Extractor(*read_page(doc[args.page]))
        ex.run()
        print("\n".join(ex.dump(tuple(float(v) for v in args.dump.split(",")))))
        return 0
    result = extract(args.pdf, args.page)
    if args.net:
        for n in args.net:
            pins = result["nets"].get(n, {}).get("pins", [])
            print(n, " ".join("%s.%s" % tuple(p) for p in pins))
        return 0
    text = json.dumps(result, indent=1) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
