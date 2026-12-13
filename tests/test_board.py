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
    assert widths == {0.25, 1.0}
    assert all(layer in ("F.Cu", "B.Cu") for *_, layer in b.segments)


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


def test_header_posts_enter_the_socket():
    lo, hi = mate.INSERTION
    assert lo <= mate.POST <= hi
    assert mate.POST < mate.SOCKET_BACK - mate.SOCKET_FACE
    assert board().footprints["J1"].rot == 0


def test_outline_clears_the_pal():
    b = board()
    out = mate.outline(b)
    assert out[2] <= mate.socket_face() + 1e-6
    assert not mate.overlaps(out, mate.j1_yard())
    assert not mate.overlaps(out, mate.PAL_OUTLINE)
    assert mate.overlaps(out, (0, 0, 1000, 1000))
    assert mate.summary(b)["gap"] > 3.0


def test_lead_header_top_right():
    b = board()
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
    assert "gap: 3.875" in printed and "vias:" in printed
