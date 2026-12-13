"""The routed adapter board: connectivity, the PAL-II mating and the connectors."""

import math
from functools import lru_cache

import pytest

import adapter_world as aw
import kiboard
import kinet
import mate

DIN = aw.HW / "kimdos.pretty" / "DIN-6_240deg_Cliff_FM6726_Horizontal.kicad_mod"
CLIFF_DATASHEET = "https://www.cliffuk.co.uk/products/dins/screeneddins.pdf"
# Cliff PC layout, bottom view, face left: contact to (mm from face, mm down).
CLIFF_BOTTOM = {
    6: (17.5, -7.5),
    4: (15.0, -5.0),
    2: (12.5, 0.0),
    5: (15.0, 5.0),
    7: (17.5, 7.5),
    8: (17.5, 0.0),
}
CLIFF_TABS = ((2.75, -2.5), (2.75, 2.5))
# DIN 45322 / Commodore IEC pin to Cliff's DIN-6SA contact number.
IEC_TO_CLIFF = {1: 6, 2: 4, 3: 2, 4: 5, 5: 7, 6: 8}
# Adafruit CP2102N Friend, Eagle top view (y up): column x, pin 1 y, pin step.
FRIEND = {"control": (2.54, 22.86, -2.54), "modem": (15.24, 5.08, 2.54)}
FRIEND_USB_Y = 27.94
# The uIEC/SD 3.2 standing in J2 with its pin 1 at J2 pin 1, measured on the
# module: value in mm, what it is.
UIEC = {
    "past_pin1": (2.0, "its board past pin 1 along the row"),
    "past_pin13": (2.7, "its board past pin 13 along the row"),
    "thickness": (2.0, "its footprint across the row"),
}
UIEC_PINS = 13
# J7's courtyard from the uIEC along the row, at least.
J7_CLEARANCE = 2.0


@lru_cache(maxsize=1)
def board():
    """The committed board."""
    return kiboard.read(aw.BOARD)


def test_board_connectivity_is_the_netlist():
    assert not kinet.differences(aw.netlist(), kiboard.netlist(board()))


def test_board_is_routed():
    b = board()
    assert len(b.segments) > 100 and b.vias > 0
    widths = {round(w, 2) for _, _, w, _ in b.segments}
    assert {0.25, 1.0} <= widths and max(widths) >= 2.5
    assert all(layer in ("F.Cu", "B.Cu") for *_, layer in b.segments)


def test_supply_path_copper():
    """The supply's track resistance, J5 VBUS to J1 A-A, is a few milliohms."""
    assert 0.001 < aw.track_ohms() < 0.015
    b = board()
    assert b.resistance("+5V", ("F1", "2"), ("C1", "1")) < 0.01
    assert b.resistance("VBUS", ("J5", "1"), ("F1", "2")) == math.inf


# 2N3904 and 2N3906 in TO-92, flat face towards the viewer: 1 emitter,
# 2 base, 3 collector (onsemi data sheets).
TO92_EBC = {"E": "1", "B": "2", "C": "3"}


def test_to92_pinout_ebc():
    """Pads 1-2-3 in a line, base in the middle, and the emitters where the
    circuit puts them: NPNs on GND (Q60 on DTR, modem pin 6), PNPs on the
    module's 3.3 V (control pin 2)."""
    b = board()
    for ref, fp in b.footprints.items():
        if fp.value not in ("2N3904", "2N3906"):
            continue
        assert fp.lib_id == "Package_TO_SOT_THT:TO-92_Inline_Wide", ref
        e, base, c = (b.pad(ref, TO92_EBC[k]) for k in "EBC")
        assert math.dist((e.x, e.y), (c.x, c.y)) == pytest.approx(5.08)
        mid = ((e.x + c.x) / 2, (e.y + c.y) / 2)
        assert math.dist(mid, (base.x, base.y)) == pytest.approx(0, abs=1e-3)
        if fp.value == "2N3906":
            want = b.pad("J8", 2).net
        else:
            want = b.pad("J4", 6).net if ref == "Q60" else "GND"
        assert e.net == want, (ref, e.net)


def test_header_rows_mirror_the_pal_socket():
    pads = mate.mated_pads(board())
    names = aw.pal_pads()
    face = mate.socket_face()
    for k in range(1, mate.ROWS + 1):
        numbered = pads[names[str(k)]]
        lettered = pads[names[aw.LETTERS[k - 1]]]
        row = mate.PAL_A_ROW1 + mate.PITCH * (k - 1)
        assert numbered[1] == pytest.approx(row, abs=1e-3)
        assert lettered[1] == pytest.approx(row, abs=1e-3)
        assert face - numbered[0] > face - lettered[0]
        assert mate.PAL_NUMBERED_X - face > mate.PAL_LETTER_X - face
        assert lettered[0] - numbered[0] == pytest.approx(
            mate.PAL_NUMBERED_X - mate.PAL_LETTER_X
        )


def test_mating_parameters_are_labelled():
    for value, source, what in mate.MATING.values():
        assert value and source in (mate.DATASHEET, mate.TO_MEASURE) and what


def test_insertion_follows_from_the_parameters(monkeypatch):
    b = board()
    assert mate.param("contact_min") <= mate.insertion() <= mate.param("post")
    assert mate.body_gap() == pytest.approx(0)
    inside = b.bbox()[2] - mate.header_face(b)
    assert 0 < inside < 1.0
    gap = mate.summary(b)["gap"]
    assert gap == pytest.approx(
        mate.PAL_OUTLINE[0] - mate.socket_face() - inside, abs=1e-3
    )
    monkeypatch.setitem(mate.MATING, "socket_depth", (4.0, mate.TO_MEASURE, "x"))
    assert mate.insertion() == pytest.approx(4.0)
    assert mate.body_gap() == pytest.approx(mate.param("post") - 4.0)
    assert mate.summary(b)["gap"] == pytest.approx(gap + mate.body_gap(), abs=2e-3)
    assert board().footprints["J1"].rot == 0


def test_outline_clears_the_pal():
    b = board()
    out = mate.outline(b)
    assert mate.socket_face() < out[2] < mate.PAL_OUTLINE[0]
    assert not mate.overlaps(out, mate.j1_yard())
    assert not mate.overlaps(out, mate.PAL_OUTLINE)
    assert mate.overlaps(out, (0, 0, 1000, 1000))
    assert mate.summary(b)["gap"] > 3.0


def test_lead_header_top_right():
    b = board()
    net = aw.netlist()
    assert [net.net("J6", str(n)) for n in (1, 2, 3)] == ["NMI", "RST", "GND"]
    x0, y0, x1, _ = b.bbox()
    pad = b.pad("J6", 1)
    assert x1 - pad.x < 16 and pad.y - y0 < 8 and pad.x - x0 > (x1 - x0) / 2
    start, end, length = mate.lead(b)
    assert start[1] > end[1] and length < 120


def test_module_usb_at_the_edge():
    b = board()
    origin = b.pad("J8", 1)
    for ref, (col, first, step) in (("J8", FRIEND["control"]), ("J4", FRIEND["modem"])):
        for n in range(8):
            ey = first + step * n
            pad = b.pad(ref, n + 1)
            assert pad.x == pytest.approx(origin.x + (22.86 - ey), abs=1e-3)
            assert pad.y == pytest.approx(origin.y - (col - 2.54), abs=1e-3)
    usb = origin.x - (FRIEND_USB_Y - 22.86)
    assert usb == pytest.approx(b.bbox()[0], abs=0.5)


def din_pads():
    """DIN footprint pad number to its (x, y) list, footprint coordinates."""
    (root,) = kinet.parse(DIN.read_text(encoding="utf-8"))
    pads = {}
    for pad in kinet.find(root, "pad"):
        at = kinet.find(pad, "at")[0]
        pads.setdefault(pad[1], []).append((float(at[1]), float(at[2])))
    return pads


def test_din_footprint_matches_cliff_drawing():
    pads = din_pads()
    tabs = [p for p in pads["2"] if p[0] < 5]
    centre = sum(y for _, y in tabs) / len(tabs)
    top = {c: (d, -y) for c, (d, y) in CLIFF_BOTTOM.items()}
    for iec, cliff in IEC_TO_CLIFF.items():
        signal = [p for p in pads[str(iec)] if p[0] > 5]
        assert len(signal) == 1, iec
        x, y = signal[0]
        assert (x, y - centre) == pytest.approx(top[cliff]), iec
    got = sorted((x, y - centre) for x, y in tabs)
    for have, want in zip(got, sorted((d, -y) for d, y in CLIFF_TABS)):
        assert have == pytest.approx(want)


def test_din_pin1_on_the_viewers_right():
    """Facing the socket, x increasing away from the viewer, right is +y."""
    pads = din_pads()
    assert pads["1"][0][1] > pads["3"][0][1] > pads["5"][0][1]
    j3 = board().footprints["J3"]
    assert j3.rot == 0 and j3.x - board().bbox()[0] < 1.0


def test_rotate():
    assert kiboard.rotate(0, 2.54, 90) == pytest.approx((2.54, 0))
    assert kiboard.rotate(1, 0, 90) == pytest.approx((0, -1))
    assert math.dist(kiboard.rotate(3, 4, 37), (0, 0)) == pytest.approx(5)


def test_mated_drawing(tmp_path, capsys):
    out = tmp_path / "mated.svg"
    assert mate.main([str(aw.BOARD), str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<svg") and "flying lead" in text
    assert f'x="{mate.outline(board())[0]:.3f}"' in text
    printed = capsys.readouterr().out
    assert f"gap: {mate.summary(board())['gap']}" in printed and "vias:" in printed
    assert "socket_face: -12.57 mm (to measure)" in printed


def uiec_row():
    """J2 pin 1 and the unit vector along the row to pin 13."""
    first, last = board().pad("J2", 1), board().pad("J2", UIEC_PINS)
    length = math.dist((first.x, first.y), (last.x, last.y))
    assert length == pytest.approx(2.54 * (UIEC_PINS - 1))
    return (first.x, first.y), (
        (last.x - first.x) / length,
        (last.y - first.y) / length,
    )


def uiec_extent():
    """The uIEC's reach along J2's row from pin 1, (start, end)."""
    return -UIEC["past_pin1"][0], 2.54 * (UIEC_PINS - 1) + UIEC["past_pin13"][0]


def clearance_along_row(box):
    """How far box (x0, y0, x1, y1) starts past the uIEC's end along the row."""
    origin, (ux, uy) = uiec_row()
    corners = [(x, y) for x in box[::2] for y in box[1::2]]
    near = min((x - origin[0]) * ux + (y - origin[1]) * uy for x, y in corners)
    return near - uiec_extent()[1]


def test_debug_header_clears_the_uiec():
    yard = board().yard_box("J7")
    assert clearance_along_row(yard) >= J7_CLEARANCE
    back = 4.0
    _, (ux, uy) = uiec_row()
    moved = (yard[0] - back * ux, yard[1] - back * uy)
    moved += (yard[2] - back * ux, yard[3] - back * uy)
    assert clearance_along_row(moved) < J7_CLEARANCE


def test_uiec_drawn_on_fab():
    """The F.Fab outline is the uIEC's footprint: its reach along the row
    and its thickness centred across it."""
    (x0, y0), (ux, uy) = uiec_row()
    assert (ux, uy) == pytest.approx((1, 0))
    start, end = uiec_extent()
    half = UIEC["thickness"][0] / 2
    want = (x0 + start, y0 - half, x0 + end, y0 + half)
    assert board().layer_box("F.Fab") == pytest.approx(want, abs=0.01)
