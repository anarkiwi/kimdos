"""Adapter board: footprints from the netlist, placement, outline, rules, routing.

Run in the hw Docker image (KiCad's pcbnew module); see docs/adapter.md.
Coordinates are mm from the board's top left corner, x right, y down;
rotations are KiCad's, counter-clockwise in degrees.
"""

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

import kinet
import pcbnew
from pcbnew import FromMM as MM

# PCBWay standard PCB limits, and the default netclass laid out with.
RULES = {
    "m_MinClearance": MM(0.1),
    "m_TrackMinWidth": MM(0.1),
    "m_ViasMinAnnularWidth": MM(0.15),
    "m_ViasMinSize": MM(0.5),
    "m_MinThroughDrill": MM(0.2),
    "m_HoleToHoleMin": MM(0.4),
    "m_HoleClearance": MM(0.2),
    "m_CopperEdgeClearance": MM(0.3),
    "m_MinSilkTextHeight": MM(1.0),
    "m_MinSilkTextThickness": MM(0.15),
    "m_SilkClearance": MM(0.15),
    "m_SolderMaskMinWidth": MM(0.1),
    "m_SolderMaskExpansion": MM(0.05),
}
NETCLASS = {"Clearance": 0.2, "TrackWidth": 0.25, "ViaDiameter": 0.8, "ViaDrill": 0.4}
POWER = {"Clearance": 0.2, "TrackWidth": 1.0, "ViaDiameter": 1.0, "ViaDrill": 0.5}
POWER_NETS = ("VBUS", "VIN_SW", "+5V", "GND")
THICKNESS = 1.6
# Sheets carry schematizer's copies of the library symbols, which KiCad flags.
ERC_IGNORE = ("lib_symbol_mismatch",)
# DRC checks raised to errors.
DRC_ERRORS = ("silk_overlap", "silk_over_copper")

# Silkscreen variables; make passes the commit for GITREV when plotting.
TEXT_VARIABLES = {"GITREV": "dev"}
# Board outline and where it sits on the drawing sheet.
ORIGIN = (40.0, 40.0)
WIDTH, HEIGHT, CORNER = 100.0, 96.0, 3.0
HOLE_FP = ("MountingHole", "MountingHole_3.2mm_M3_Pad_Via")
HOLES = ((4.0, 4.0), (4.0, 92.0), (86.0, 92.0), (96.0, 4.0))
ROW = 2.54
# Interface stage: R(n), R(n+1), R(n+2), R(n+3) stacked, Q(n) and Q(n+1) beside.
STAGE_R = ((0, 0), (0, 3.81), (0, 7.62), (0, 11.43))
STAGE_Q = ((13.5, 1.5), (13.5, 9.5))
# Module input inverter: pull-up, base and base-emitter resistors stacked,
# the transistor beside the middle one.
INVERTERS = {
    "Q71": ("R71", "R77", "R78"),
    "Q72": ("R72", "R79", "R80"),
    "Q73": ("R73", "R81", "R82"),
    "Q75": ("R85", "R86", "R87"),
    "Q74": ("R74", "R83", "R84"),
    "Q70": ("R70", "R75", "R76"),
}


def stage(n, x, y):
    """Places of interface stage n with its first resistor at x, y."""
    out = {f"R{n + i}": (x + dx, y + dy, 0) for i, (dx, dy) in enumerate(STAGE_R)}
    out.update({f"Q{n + i}": (x + dx, y + dy, 0) for i, (dx, dy) in enumerate(STAGE_Q)})
    return out


def inverter(q, x, y):
    """Places of the module input inverter around transistor q."""
    out = {r: (x, y + 3.81 * i, 0) for i, r in enumerate(INVERTERS[q])}
    out[q] = (x + 13.5, y + 3.81, 0)
    return out


# Footprint origin (x, y) and rotation of every part.
PLACE = {
    "J1": (93.42, 39.0, 0),
    "J5": (15.01, 17.0, 180),
    "SW1": (19.5, 5.5, 0),
    "F1": (35.0, 5.5, 0),
    "C1": (47.0, 5.0, 0),
    "D2": (56.0, 4.0, 0),
    "R1": (61.0, 4.0, 0),
    "J6": (84.5, 4.0, 90),
    "J8": (5.08, 40.0, 90),
    "J4": (22.86, 27.3, 270),
    "J3": (0.5, 84.0, 0),
    "J2": (24.0, 92.0, 90),
    "J7": (63.0, 92.0, 90),
    "U1": (34.0, 65.0, 0),
    "C2": (45.0, 61.6, 0),
    "R2": (47.0, 65.0, 0),
    "R3": (47.0, 68.81, 0),
    "R4": (47.0, 72.62, 0),
    "R5": (47.0, 76.43, 0),
    "JP4": (60.0, 84.0, 90),
    "D7": (74.16, 84.0, 180),
    "JP1": (87.0, 83.0, 0),
    "JP2": (87.0, 69.5, 0),
    "JP3": (87.0, 44.62, 0),
    "R50": (66.0, 71.0, 0),
    "R60": (73.0, 29.5, 0),
    "R61": (73.0, 33.31, 0),
    "C3": (73.0, 37.12, 0),
    "Q60": (86.5, 31.0, 0),
    **inverter("Q71", 31.0, 14.5),
    **inverter("Q72", 31.0, 26.0),
    **inverter("Q73", 31.0, 37.5),
    **inverter("Q75", 52.0, 14.5),
    **inverter("Q74", 52.0, 26.0),
    **inverter("Q70", 52.0, 37.5),
    **stage(40, 73.0, 14.5),
    **stage(30, 62.0, 52.0),
    **stage(10, 2.0, 50.0),
    **stage(20, 23.0, 50.0),
}

# Supply rails laid before routing, wide for the drop budget: net, width,
# layers, board points.
RAILS = (
    ("VBUS", 2.5, ("B.Cu",), ((16.3, 17.0), (20.0, 17.0), (24.2, 12.8), (24.2, 5.5))),
    ("VIN_SW", 3.0, ("B.Cu",), ((28.9, 5.5), (35.0, 5.5))),
    ("+5V", 4.0, ("B.Cu", "F.Cu"), ((40.1, 6.7), (40.1, 10.5), (75.0, 10.5))),
    ("+5V", 4.0, ("B.Cu",), ((75.0, 10.5), (95.96, 10.5))),
    ("+5V", 2.5, ("B.Cu", "F.Cu"), ((95.96, 10.5), (95.96, 39.0))),
)

ORDER_BOX = (70.5, 88.0, 82.0, 92.0)
RAIL_VIAS = ("+5V", ((57.5, 10.5), (75.0, 10.5), (95.96, 10.5), (95.96, 24.75)))

# Reference designators placed by hand, board coordinates.
REF_AT = {
    "SW1": (15.2, 5.5),
    "J5": (3.5, 8.6),
    "D2": (57.27, 7.4),
    "C1": (43.0, 1.6),
    "J7": (65.54, 89.6),
    "J3": (6.0, 64.6),
}
# Board silkscreen: text, x, y, size, layer, rotation.
TEXTS = (
    ("KIMDOS PAL-II adapter", 72.0, 77.0, 1.5, "F.SilkS", 0),
    ("rev 1  ${GITREV}", 72.0, 79.5, 1.2, "F.SilkS", 0),
    ("NMI RST GND", 87.04, 7.0, 1.0, "F.SilkS", 0),
    ("E-6 E-7 E-22", 87.04, 8.8, 1.0, "F.SilkS", 0),
    ("1", 93.42, 36.0, 1.0, "F.SilkS", 0),
    ("A", 95.96, 36.0, 1.0, "F.SilkS", 0),
    ("22", 93.42, 94.6, 1.0, "F.SilkS", 0),
    ("Z", 95.96, 94.6, 1.0, "F.SilkS", 0),
    ("PAL-II APPLICATION", 90.4, 65.67, 1.0, "F.SilkS", 90),
    ("PA1>CTS", 81.7, 45.9, 1.0, "F.SilkS", 0),
    ("PA0>DSR", 81.7, 70.8, 1.0, "F.SilkS", 0),
    ("TTY", 83.5, 84.3, 1.0, "F.SilkS", 0),
    ("RST>IEC", 61.27, 86.6, 1.0, "F.SilkS", 0),
    ("USB-B 5V", 4.6, 23.6, 1.0, "F.SilkS", 0),
    ("POWER", 24.15, 11.6, 1.0, "F.SilkS", 0),
    ("CP2102N Friend", 14.0, 33.9, 1.0, "F.SilkS", 0),
    ("USB-C", 2.0, 33.9, 1.0, "F.SilkS", 90),
    ("IEC", 10.5, 64.6, 1.2, "F.SilkS", 0),
    ("1", 15.5, 84.0, 1.0, "F.SilkS", 0),
    ("uIEC/SD", 39.24, 89.6, 1.0, "F.SilkS", 0),
    ("1 GND", 24.6, 94.6, 1.0, "F.SilkS", 0),
    ("G TX RX", 65.54, 94.6, 1.0, "F.SilkS", 0),
    ("order no.", 76.25, 94.6, 1.0, "F.SilkS", 0),
)
# Board silkscreen outlines: (x0, y0, x1, y1); the module, and the box
# PCBWay prints its order number in.
SILK_BOXES = ((0.5, 24.76, 27.94, 42.54), ORDER_BOX)

# Simple visual models, footprint coordinates in mm (y down): boxes and
# vertical cylinders with an RGB colour; the parts' makers publish no models.
BLACK, GREY, SILVER = (0.1, 0.1, 0.1), (0.5, 0.5, 0.5), (0.8, 0.8, 0.8)
SHAPES = {
    "DIN-6_Cliff_FM6726": (
        ("box", (0.6, -18.0, 0.0), (19.2, 3.0, 20.0), SILVER),
        ("box", (0.0, -17.5, 0.5), (0.6, 2.5, 19.5), BLACK),
    ),
    "USB_B_UJ2-BH-TH": (
        ("box", (-1.49, -4.8, 0.0), (15.01, 7.3, 10.8), SILVER),
        ("box", (15.01, -2.4, 2.0), (15.11, 4.9, 8.6), BLACK),
    ),
    "SW_E-Switch_100SP1T1B4M2QE": (
        ("box", (-1.65, -4.445, 0.0), (11.05, 4.445, 11.43), BLACK),
        ("cyl", (4.7, 0.0, 11.43), 3.2, 7.0, SILVER),
        ("cyl", (4.7, 0.0, 18.43), 1.2, 11.0, SILVER),
    ),
    "Fuse_Bourns_MF-RHT500": (
        ("box", (-3.05, -0.9, 2.0), (8.15, 2.1, 20.9), (0.9, 0.7, 0.1)),
    ),
    "CP2102N_Friend": (
        ("box", (-2.54, -5.08, 11.0), (15.24, 22.86, 12.6), (0.1, 0.2, 0.6)),
        ("box", (1.88, -5.58, 12.6), (10.82, 2.0, 15.8), SILVER),
    ),
}
MODELS = {
    "J3": ("DIN-6_Cliff_FM6726",),
    "J5": ("USB_B_UJ2-BH-TH",),
    "SW1": ("SW_E-Switch_100SP1T1B4M2QE",),
    "F1": ("Fuse_Bourns_MF-RHT500",),
    "J8": (None, "CP2102N_Friend"),
}
MODEL_DIR = "kimdos.3dshapes"
# Stitching via grid pitch and keep-out from other copper, mm.
STITCH = 5.08
# The uIEC/SD 3.2 standing in J2, pin 1 at J2 pin 1: its board's reach past
# pin 1 and past pin 13 along the row, and its thickness across it.
UIEC_PAST_PIN1, UIEC_PAST_PIN13, UIEC_THICK = 2.0, 2.7, 2.0
UIEC_PINS = 13


def uiec_envelope():
    """The uIEC's footprint on the board (x0, y0, x1, y1), J2 along x."""
    x, y, _ = PLACE["J2"]
    return (
        x - UIEC_PAST_PIN1,
        y - UIEC_THICK / 2,
        x + ROW * (UIEC_PINS - 1) + UIEC_PAST_PIN13,
        y + UIEC_THICK / 2,
    )


# Plug-in module envelopes drawn on F.Fab: label, x0, y0, x1, y1.
ENVELOPES = (("uIEC/SD 3.2 stands here", *uiec_envelope()),)


def xy(x, y):
    """A point in board coordinates, on the drawing sheet."""
    return pcbnew.VECTOR2I(MM(ORIGIN[0] + x), MM(ORIGIN[1] + y))


def rules(board, power_nets):
    """Apply the fabrication limits and net classes; power nets by name."""
    ds = board.GetDesignSettings()
    for name, value in RULES.items():
        setattr(ds, name, value)
    ds.m_MinResolvedSpokes = 1
    ds.SetCopperLayerCount(2)
    ds.SetBoardThickness(MM(THICKNESS))
    ns = ds.m_NetSettings
    default = ns.GetDefaultNetclass()
    for key, value in NETCLASS.items():
        getattr(default, "Set" + key)(MM(value))
    power = pcbnew.NETCLASS("Power")
    for key, value in POWER.items():
        getattr(power, "Set" + key)(MM(value))
    ns.SetNetclass("Power", power)
    for net in power_nets:
        ns.SetNetclassPatternAssignment(net, "Power")


def footprint(libraries, name):
    """Load lib:name from the first library directory holding lib.pretty."""
    lib, fp = name.split(":")
    for directory in libraries:
        path = Path(directory) / f"{lib}.pretty"
        if path.is_dir():
            loaded = pcbnew.FootprintLoad(str(path), fp)
            if loaded is not None:
                return loaded
    raise FileNotFoundError(name)


def renamed(net, names):
    """Map net's names to the names netlist's for the same pins."""
    if kinet.differences(net, names):
        raise ValueError("schematic netlist differs from the design netlist")
    by_pins = {frozenset(pins): name for name, pins in names.nets.items()}
    return {name: by_pins[frozenset(pins)] for name, pins in net.nets.items()}


def build(net, names, libraries):
    """A board holding every component's footprint, pads on names' nets.

    Parts come from the design netlist net, net names from the schematic's
    netlist names, so DRC's schematic parity finds the same nets.
    """
    board = pcbnew.BOARD()
    for name in sorted(names.nets):
        board.Add(pcbnew.NETINFO_ITEM(board, name))
    for ref in sorted(net.components):
        comp = net.components[ref]
        fp = footprint(libraries, comp.footprint)
        fp.SetFPIDAsString(comp.footprint)
        fp.SetReference(ref)
        fp.SetValue(comp.value)
        symbol = names.components[ref]
        fp.GetField("Description").SetText(symbol.description)
        fp.GetField("Datasheet").SetText(symbol.datasheet)
        fp.SetPath(pcbnew.KIID_PATH(comp.path))
        for pad in fp.Pads():
            name = names.net(ref, pad.GetNumber())
            if name is not None:
                pad.SetNet(board.FindNet(name))
        board.Add(fp)
    return board


def place(board):
    """Move every footprint to its place."""
    for fp in board.GetFootprints():
        x, y, rot = PLACE[fp.GetReference()]
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(xy(x, y))


def graphic(board, kind, layer, width):
    """A new graphic shape of kind on layer, added to board."""
    shape = pcbnew.PCB_SHAPE(board, kind)
    shape.SetLayer(layer)
    shape.SetWidth(MM(width))
    board.Add(shape)
    return shape


def segment(board, layer, a, b, width=0.1):
    """A graphic line in board coordinates."""
    shape = graphic(board, pcbnew.SHAPE_T_SEGMENT, layer, width)
    shape.SetStart(xy(*a))
    shape.SetEnd(xy(*b))


def arc(board, layer, centre, start, angle):
    """A graphic arc from start about centre through angle degrees."""
    shape = graphic(board, pcbnew.SHAPE_T_ARC, layer, 0.1)
    shape.SetCenter(xy(*centre))
    shape.SetStart(xy(*start))
    shape.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T), True)


def box(board, layer, rect, width=0.1):
    """A rectangle (x0, y0, x1, y1) of graphic lines."""
    x0, y0, x1, y1 = rect
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    for a, b in zip(corners, corners[1:] + corners[:1]):
        segment(board, layer, a, b, width)


def outline_points():
    """The board outline as (kind, data) pieces: lines and corner arcs."""
    w, h, r = WIDTH, HEIGHT, CORNER
    return [
        ("line", ((r, 0), (w - r, 0))),
        ("arc", ((w - r, r), (w - r, 0))),
        ("line", ((w, r), (w, h - r))),
        ("arc", ((w - r, h - r), (w, h - r))),
        ("line", ((w - r, h), (r, h))),
        ("arc", ((r, h - r), (r, h))),
        ("line", ((0, h - r), (0, r))),
        ("arc", ((r, r), (0, r))),
    ]


def outline(board):
    """Rounded rectangle on Edge.Cuts."""
    for kind, data in outline_points():
        if kind == "line":
            segment(board, pcbnew.Edge_Cuts, *data)
        else:
            arc(board, pcbnew.Edge_Cuts, *data, 90)


def holes(board, libraries):
    """M3 mounting holes on GND, not in the schematic."""
    gnd = board.FindNet("GND")
    for i, (x, y) in enumerate(HOLES, 1):
        fp = footprint(libraries, ":".join(HOLE_FP))
        fp.SetFPIDAsString(":".join(HOLE_FP))
        fp.SetReference(f"H{i}")
        fp.SetValue("M3")
        fp.SetBoardOnly(True)
        fp.SetExcludedFromBOM(True)
        fp.SetExcludedFromPosFiles(True)
        for pad in fp.Pads():
            pad.SetNet(gnd)
        fp.SetPosition(xy(x, y))
        board.Add(fp)


def zones(board):
    """GND pours on both copper layers over the whole board."""
    gnd = board.FindNet("GND")
    corners = [(0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT)]
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetNet(gnd)
        zone.SetLocalClearance(MM(0.3))
        zone.SetMinThickness(MM(0.25))
        zone.SetThermalReliefGap(MM(0.5))
        zone.SetThermalReliefSpokeWidth(MM(0.5))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        poly = zone.Outline()
        poly.NewOutline()
        for x, y in corners:
            poly.Append(xy(x, y))
        board.Add(zone)


def rails(board, mapping):
    """The supply rails as locked tracks and vias, which the router keeps."""
    for name, width, layers, pts in RAILS:
        net = board.FindNet(mapping[name])
        for layer in layers:
            for a, b in zip(pts, pts[1:]):
                track = pcbnew.PCB_TRACK(board)
                track.SetStart(xy(*a))
                track.SetEnd(xy(*b))
                track.SetWidth(MM(width))
                track.SetLayer(getattr(pcbnew, layer.replace(".", "_")))
                track.SetNet(net)
                track.SetLocked(True)
                board.Add(track)
    name, points = RAIL_VIAS
    for point in points:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(xy(*point))
        via.SetWidth(MM(POWER["ViaDiameter"]))
        via.SetDrill(MM(POWER["ViaDrill"]))
        via.SetNet(board.FindNet(mapping[name]))
        via.SetLocked(True)
        board.Add(via)


def texts(board):
    """Board silkscreen labels and outlines."""
    for item in TEXTS:
        text(board, *item)
    for rect in SILK_BOXES:
        box(board, pcbnew.F_SilkS, rect, 0.15)


def wrl(shapes):  # pylint: disable=too-many-locals
    """VRML 2.0 text for shapes in footprint mm; KiCad's VRML unit is 2.54 mm."""
    out = ["#VRML V2.0 utf8"]
    for kind, *data in shapes:
        if kind == "box":
            (x0, y0, z0), (x1, y1, z1), colour = data
            centre = ((x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2)
            geometry = "Box {{ size {:.4f} {:.4f} {:.4f} }}".format(
                *(abs(b - a) / 2.54 for a, b in ((x0, x1), (y0, y1), (z0, z1)))
            )
            rotation = ""
        else:
            (cx, cy, z0), radius, height, colour = data
            centre = (cx, -cy, z0 + height / 2)
            geometry = "Cylinder {{ radius {:.4f} height {:.4f} }}".format(
                radius / 2.54, height / 2.54
            )
            rotation = " rotation 1 0 0 1.5708"
        out.append(
            "Transform {{ translation {:.4f} {:.4f} {:.4f}{} children Shape {{ "
            "appearance Appearance {{ material Material {{ diffuseColor "
            "{:.2f} {:.2f} {:.2f} }} }} geometry {} }} }}".format(
                *(c / 2.54 for c in centre), rotation, *colour, geometry
            )
        )
    return "\n".join(out) + "\n"


def write_models(directory):
    """Write the visual models into directory."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, shapes in SHAPES.items():
        (directory / f"{name}.wrl").write_text(wrl(shapes))


def models(board):
    """Point footprints at the visual models; None keeps the library model."""
    for fp in board.GetFootprints():
        names = MODELS.get(fp.GetReference())
        if names is None:
            continue
        library = [m.m_Filename for m in fp.Models()]
        fp.Models().clear()
        for name in names:
            model = pcbnew.FP_3DMODEL()
            if name is None:
                model.m_Filename = library[0]
            else:
                model.m_Filename = f"${{KIPRJMOD}}/{MODEL_DIR}/{name}.wrl"
            fp.Models().append(model)


def envelopes(board):
    """Outlines of the plug-in modules on F.Fab."""
    for label, *rect in ENVELOPES:
        box(board, pcbnew.F_Fab, rect)
        x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        text(board, label, x, y, 1.0, "F.Fab", 0)


def text(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    board, string, x, y, size, layer, rot
):
    """A board text item."""
    item = pcbnew.PCB_TEXT(board)
    item.SetText(string)
    item.SetLayer(getattr(pcbnew, layer.replace(".", "_")))
    item.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
    item.SetTextThickness(MM(max(0.15, size * 0.15)))
    item.SetTextAngleDegrees(rot)
    item.SetPosition(xy(x, y))
    if layer.startswith("B."):
        item.SetMirrored(True)
    board.Add(item)
    return item


def refs(board):
    """Reference designators inside axial bodies, upright, the same size."""
    for fp in board.GetFootprints():
        ref = fp.Reference()
        ref.SetTextSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
        ref.SetTextThickness(MM(0.15))
        pads = sorted(fp.Pads(), key=lambda p: p.GetNumber())
        name = fp.GetFPIDAsString()
        if fp.GetReference().startswith("H"):
            ref.SetVisible(False)
        if any(k in name for k in ("R_Axial", "D_DO-", "C_Disc_D4.7")):
            a, b = pads[0].GetPosition(), pads[-1].GetPosition()
            ref.SetPosition(pcbnew.VECTOR2I((a.x + b.x) // 2, (a.y + b.y) // 2))
            ref.SetTextAngleDegrees(fp.GetOrientationDegrees() % 180)
        if fp.GetReference() in REF_AT:
            x, y = REF_AT[fp.GetReference()]
            ref.SetPosition(xy(x, y))
            ref.SetTextAngleDegrees(0)


def stitch(board):  # pylint: disable=too-many-locals
    """GND vias on a grid wherever both pours have room, outside courtyards."""
    gnd = board.FindNet("GND")
    radius = MM(POWER["ViaDiameter"] / 2 + 0.1)
    fills = []
    for zone in board.Zones():
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
            if zone.HasFilledPolysForLayer(layer):
                fills.append(zone.GetFilledPolysList(layer))
    yards = [fp.GetBoundingBox(False) for fp in board.GetFootprints()]
    drills = [p.GetPosition() for p in board.GetPads()]
    count = 0
    steps_x, steps_y = int(WIDTH / STITCH), int(HEIGHT / STITCH)
    for i in range(1, steps_x + 1):
        for j in range(1, steps_y + 1):
            pos = xy(i * STITCH - STITCH / 2, j * STITCH - STITCH / 2)
            if any(box.Contains(pos) for box in yards):
                continue
            if any((pos - h).EuclideanNorm() < MM(2.0) for h in drills):
                continue
            ring = [pos] + [
                pos
                + pcbnew.VECTOR2I(
                    int(radius * math.cos(k * math.pi / 8)),
                    int(radius * math.sin(k * math.pi / 8)),
                )
                for k in range(16)
            ]
            if not all(f.Contains(p) for f in fills for p in ring):
                continue
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pos)
            via.SetWidth(MM(POWER["ViaDiameter"]))
            via.SetDrill(MM(POWER["ViaDrill"]))
            via.SetNet(gnd)
            board.Add(via)
            count += 1
    return count


def _on_segment(track, point):
    """The point on track's centre line nearest point, if point is within
    the track and short of its ends; else None."""
    a, b = track.GetStart(), track.GetEnd()
    d = b - a
    length2 = float(d.x) ** 2 + float(d.y) ** 2
    if length2 == 0:
        return None
    t = ((point.x - a.x) * d.x + (point.y - a.y) * d.y) / length2
    if not 0.0 < t < 1.0:
        return None
    near = pcbnew.VECTOR2I(int(a.x + t * d.x), int(a.y + t * d.y))
    if (point - near).EuclideanNorm() > track.GetWidth() / 2:
        return None
    if min((near - a).EuclideanNorm(), (near - b).EuclideanNorm()) < MM(0.01):
        return None
    return near


def _like(board, track, start, end):
    """A new track from start to end with track's net, layer, width, lock."""
    out = pcbnew.PCB_TRACK(board)
    out.SetStart(start)
    out.SetEnd(end)
    out.SetWidth(track.GetWidth())
    out.SetLayer(track.GetLayer())
    out.SetNet(track.GetNet())
    out.SetLocked(track.IsLocked())
    return out


def join_rails(board):
    """Split the locked rails where routed tracks end on them, so every track
    end meets another; returns how many joins were made."""
    joins = 0
    tracks = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    for track in tracks:
        if track.IsLocked():
            continue
        for end in (track.GetStart(), track.GetEnd()):
            for rail in [
                t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T
            ]:
                if not rail.IsLocked() or rail.GetNetCode() != track.GetNetCode():
                    continue
                if rail.GetLayer() != track.GetLayer():
                    continue
                near = _on_segment(rail, end)
                if near is None:
                    continue
                board.Add(_like(board, rail, near, rail.GetEnd()))
                rail.SetEnd(near)
                if (near - end).EuclideanNorm() > 0:
                    board.Add(_like(board, track, end, near))
                joins += 1
                break
    return joins


def finish(board):
    """Join tracks to the rails, stitch the pours together, then fill them
    without islands."""
    join_rails(board)
    for zone in board.Zones():
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_NEVER)
    fill(board)
    stitch(board)
    for zone in board.Zones():
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    fill(board)


def fill(board):
    """Fill every zone."""
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def project(path, fresh):
    """Set the project's ERC severities, text variables, and board settings
    from fresh."""
    data = fresh
    if path.exists():
        data = json.loads(path.read_text())
        data["net_settings"] = fresh["net_settings"]
        data["board"]["design_settings"] = fresh["board"]["design_settings"]
    data["text_variables"] = dict(TEXT_VARIABLES)
    severities = data.setdefault("erc", {}).setdefault("rule_severities", {})
    for rule in ERC_IGNORE:
        severities[rule] = "ignore"
    drc = data.setdefault("board", {}).setdefault("design_settings", {})
    for rule in DRC_ERRORS:
        drc.setdefault("rule_severities", {})[rule] = "error"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def save(board, path):
    """Write the board; its project keeps ERC settings and takes the board's."""
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / path.with_suffix(".kicad_pro").name
        pcbnew.GetSettingsManager().SaveProjectCopy(str(scratch), board.GetProject())
        fresh = json.loads(scratch.read_text())
    pcbnew.SaveBoard(str(path), board, aSkipSettings=True)
    project(path.with_suffix(".kicad_pro"), fresh)


def make(net, names, libraries):
    """The placed, unrouted board."""
    board = build(net, names, libraries)
    place(board)
    holes(board, libraries)
    outline(board)
    zones(board)
    texts(board)
    envelopes(board)
    models(board)
    refs(board)
    mapping = renamed(net, names)
    rules(board, [mapping[n] for n in POWER_NETS])
    rails(board, mapping)
    return board


def misplaced(board):
    """Footprints not where PLACE puts them."""
    out = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in PLACE:
            continue
        x, y, rot = PLACE[ref]
        pos, want = fp.GetPosition(), xy(x, y)
        if (
            abs(pos.x - want.x) > MM(0.001)
            or abs(pos.y - want.y) > MM(0.001)
            or not math.isclose(fp.GetOrientationDegrees() % 360, rot % 360)
        ):
            out.append(ref)
    return out


def _owner(item):
    parent = item.GetParentFootprint()
    return parent.GetReference() if parent else ""


def _label(item):
    shown = item.GetText() if hasattr(item, "GetText") else item.GetClass()
    number = item.GetNumber() if hasattr(item, "GetNumber") else ""
    return f"{_owner(item) or 'board'} {shown}{number}".strip()


def define_vars(board, pairs):
    """Set board text variables from KEY=VALUE pairs, so text boxes measure
    the text as plotted."""
    props = board.GetProperties()
    for pair in pairs:
        key, _, value = pair.partition("=")
        props[key] = value
    board.SetProperties(props)
    for item in board.GetDrawings():
        if item.GetClass() == "PCB_TEXT":
            item.ClearBoundingBoxCache()
            item.ClearRenderCache()


def silk_items(board):
    """Front silkscreen texts shown, and the other front silkscreen shapes."""
    words, shapes = [], []
    items = list(board.GetDrawings())
    for fp in board.GetFootprints():
        items += [f for f in fp.GetFields() if f.IsVisible()]
        items += list(fp.GraphicalItems())
    for item in items:
        if item.GetLayer() != pcbnew.F_SilkS:
            continue
        is_text = item.GetClass() in ("PCB_TEXT", "PCB_FIELD")
        (words if is_text else shapes).append(item)
    return words, shapes


def silk_overlaps(board):
    """Front silkscreen texts whose boxes meet another text's box, a pad, or
    a silkscreen shape not of their own footprint: (text, other) labels."""
    words, shapes = silk_items(board)
    out = []
    for n, item in enumerate(words):
        rect = pcbnew.SHAPE_RECT(item.GetBoundingBox())
        for other in words[n + 1 :]:
            if rect.Collide(pcbnew.SHAPE_RECT(other.GetBoundingBox()), 0):
                out.append((_label(item), _label(other)))
        for pad in board.GetPads():
            if pad.GetEffectiveShape(pcbnew.F_Cu).Collide(rect, 0):
                out.append((_label(item), _label(pad)))
        for shape in shapes:
            if _owner(item) and _owner(shape) == _owner(item):
                continue
            if shape.GetEffectiveShape(pcbnew.F_SilkS).Collide(rect, 0):
                out.append((_label(item), _label(shape)))
    return out


def main(argv=None):  # pylint: disable=too-many-return-statements
    """Board commands: build, dsn, ses, finish, verify."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="placed, unrouted board from the netlist")
    p.add_argument("netlist", type=Path)
    p.add_argument("names", type=Path, help="netlist exported from the schematic")
    p.add_argument("board", type=Path)
    p.add_argument("--libraries", nargs="+", required=True)
    p = sub.add_parser("dsn", help="Specctra DSN for the autorouter")
    p.add_argument("board", type=Path)
    p.add_argument("dsn", type=Path)
    p = sub.add_parser("ses", help="import a routed Specctra session")
    p.add_argument("board", type=Path)
    p.add_argument("ses", type=Path)
    p.add_argument("out", type=Path)
    p = sub.add_parser("finish", help="fill zones")
    p.add_argument("board", type=Path)
    p = sub.add_parser("verify", help="placement matches this file, silk clear")
    p.add_argument("board", type=Path)
    p.add_argument(
        "-D",
        "--define-var",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="text variable for the silkscreen, as kicad-cli takes it",
    )
    p = sub.add_parser("models", help="write the visual 3D models")
    p.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "models":
        write_models(args.directory)
        return 0
    if args.cmd == "build":
        project_path = args.board.with_suffix(".kicad_pro").resolve()
        pcbnew.GetSettingsManager().LoadProject(str(project_path))
        net, names = kinet.read(args.netlist), kinet.read(args.names)
        save(make(net, names, args.libraries), args.board)
        return 0
    board = pcbnew.LoadBoard(str(args.board))
    if args.cmd == "dsn":
        return 0 if pcbnew.ExportSpecctraDSN(board, str(args.dsn)) else 1
    if args.cmd == "ses":
        if not pcbnew.ImportSpecctraSES(board, str(args.ses)):
            return 1
        save(board, args.out)
        return 0
    if args.cmd == "finish":
        finish(board)
        save(board, args.board)
        return 0
    define_vars(board, args.define_var)
    bad = misplaced(board)
    for ref in bad:
        print(f"{ref}: not at its place in pcb.py")
    overlaps = silk_overlaps(board)
    for a, b in overlaps:
        print(f"silkscreen: {a} overlaps {b}")
    return 1 if bad or overlaps else 0


if __name__ == "__main__":
    sys.exit(main())
