"""Board for layout: footprints from the netlist and PCBWay design rules.

Run in the hw Docker image (KiCad's pcbnew module); ``make -C hw pcb``. The
rules are PCBWay's standard 2-layer FR-4 service, see docs/adapter.md.
"""

import argparse
import json
from pathlib import Path

import kinet
import pcbnew

MM = pcbnew.FromMM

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
    "m_MinSilkTextHeight": MM(0.8),
    "m_MinSilkTextThickness": MM(0.15),
    "m_SilkClearance": MM(0.15),
    "m_SolderMaskMinWidth": MM(0.1),
    "m_SolderMaskExpansion": MM(0.05),
}
NETCLASS = {"Clearance": 0.2, "TrackWidth": 0.25, "ViaDiameter": 0.8, "ViaDrill": 0.4}
POWER = {"Clearance": 0.3, "TrackWidth": 1.0, "ViaDiameter": 1.0, "ViaDrill": 0.5}
POWER_NETS = ("VIN", "VIN_SW", "+5V", "GND")
THICKNESS = 1.6
# Sheets carry schematizer's copies of the library symbols, which KiCad flags.
ERC_IGNORE = ("lib_symbol_mismatch",)
PITCH = 25.0


def place(board):
    """Spread footprints on a grid so none overlap before layout."""
    fps = sorted(board.GetFootprints(), key=lambda f: f.GetReference())
    cols = 8
    for i, fp in enumerate(fps):
        x, y = 20 + PITCH * (i % cols), 20 + PITCH * (i // cols)
        fp.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))


def rules(board):
    """Apply the fabrication limits and net classes."""
    ds = board.GetDesignSettings()
    for name, value in RULES.items():
        setattr(ds, name, value)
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
    for net in POWER_NETS:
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


def build(net, libraries):
    """A board holding every component's footprint, pads on their nets."""
    board = pcbnew.BOARD()
    for name in sorted(net.nets):
        board.Add(pcbnew.NETINFO_ITEM(board, name))
    for ref in sorted(net.components):
        comp = net.components[ref]
        fp = footprint(libraries, comp.footprint)
        fp.SetReference(ref)
        fp.SetValue(comp.value)
        for pad in fp.Pads():
            name = net.net(ref, pad.GetNumber())
            if name is not None:
                pad.SetNet(board.FindNet(name))
        board.Add(fp)
    return board


def project(path):
    """Set the project's ERC severities."""
    data = json.loads(path.read_text())
    severities = data.setdefault("erc", {}).setdefault("rule_severities", {})
    for rule in ERC_IGNORE:
        severities[rule] = "ignore"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def main(argv=None):
    """Build the board file from the netlist."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("board", type=Path)
    parser.add_argument("--libraries", nargs="+", required=True)
    args = parser.parse_args(argv)
    board = build(kinet.read(args.netlist), args.libraries)
    place(board)
    rules(board)
    pcbnew.SaveBoard(str(args.board), board)
    project(args.board.with_suffix(".kicad_pro"))


if __name__ == "__main__":
    main()
