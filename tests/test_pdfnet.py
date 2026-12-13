"""pdfnet on a synthetic sheet plotted the way KiCad 6 plots one."""

import json

import pytest

from kicadpdf import BUS, Sheet

import pdfnet


def _parts(sh):
    sh.line((20, 200), (30, 200))
    sh.rect(100, 50, 140, 110)
    sh.pin((86, 60), (100, 60), "1", "A")
    sh.pin((86, 80), (100, 80), "2", "B")
    sh.pin((154, 60), (140, 60), "3", "ϕ2", wide=True)
    sh.pin((154, 100), (140, 100), "4", "NC")
    sh.pin((120, 36), (120, 50), "8", "VCC")
    sh.fields("U1", "TEST", 102, 120)
    sh.rect(200, 50, 240, 110)
    for n, y in (("1", 60), ("2", 80), ("3", 100)):
        sh.pin((186, y), (200, y), n)
    sh.pin((254, 60), (240, 60), "4")
    sh.pin((254, 100), (240, 100), "5")
    sh.fields("U2", "TEST", 202, 120)
    sh.rect(115, 150, 125, 170)
    sh.pin((120, 140), (120, 150))
    sh.pin((120, 180), (120, 170))
    sh.fields("R1", "10K", 128, 158)
    sh.rect(30, 150, 50, 170)
    sh.pin((16, 160), (30, 160), "1")
    sh.fields("U3A", "74X", 32, 178)
    sh.rect(60, 150, 80, 170)
    sh.pin((94, 160), (80, 160), "2")
    sh.fields("U3B", "74X", 62, 178)
    sh.rect(20, 20, 40, 35)
    sh.pin((30, 49), (30, 35), "7", "GND")
    sh.fields("U5", None, 42, 25)
    sh.line((220, 150), (230, 160))
    sh.line((218, 148), (218, 148))
    sh.line((232, 162), (232, 162))
    sh.fields("SW1", None, 235, 150)
    sh.rect(260, 150, 270, 160)
    sh.pin((280, 155), (270, 155), "1")
    sh.fields("U4", None, 258, 145)


def _names(sh):
    sh.power("VCC", 165, 40)
    sh.power("VCC", 120, 30)
    sh.power("GND", 120, 185, up=False)
    sh.power("GND", 30, 49, up=False)
    sh.poly([(290, 180), (295, 175), (295, 185)], closed=True)
    sh.flag("EXT", 100, 160)
    sh.flag("EXT", 176, 115)
    sh.flag("LOST", 250, 205)
    sh.label("SIG", 42, 100)
    sh.label("SIG", 130, 130)
    sh.label("D0", 255, 60)
    sh.label("D1", 255, 100)
    sh.label("D0", 212, 148)
    sh.label("D1", 236, 162)


def _wires(sh):
    sh.wire((154, 60), (186, 60))
    sh.wire((165, 40), (165, 80), (186, 80))
    sh.wire((120, 36), (120, 30))
    sh.wire((86, 60), (60, 60), (60, 100), (40, 100))
    sh.wire((86, 80), (60, 80))
    sh.dot(60, 80)
    sh.wire((186, 100), (176, 100))
    sh.wire((176, 92), (176, 115))
    sh.wire((120, 140), (120, 130), (150, 130))
    sh.wire((120, 180), (120, 185))
    sh.wire((16, 160), (10, 160), (10, 140))
    sh.label("TOP", 10, 150, vertical=True)
    sh.wire((94, 160), (100, 160))
    sh.line((273, 40), (273, 140), BUS, 0.86)
    sh.wire((254, 60), (266, 60), (273, 67))
    sh.wire((254, 100), (260, 100), (260, 74), (266, 74), (273, 67))
    sh.wire((218, 148), (210, 148))
    sh.wire((232, 162), (245, 162))
    sh.wire((280, 180), (290, 180))
    sh.wire((10, 200), (20, 200))
    sh.wire((30, 200), (40, 200))


def build():
    """A sheet exercising each connection rule; see the tests for the facts."""
    sh = Sheet(300, 220)
    _parts(sh)
    _names(sh)
    _wires(sh)
    return sh.pdf()


@pytest.fixture(scope="module", name="sheet")
def sheet_fixture(tmp_path_factory):
    """The synthetic sheet as a PDF file."""
    path = tmp_path_factory.mktemp("pdfnet") / "sheet.pdf"
    path.write_bytes(build())
    return path


@pytest.fixture(scope="module", name="net")
def net_fixture(sheet):
    """The netlist of the synthetic sheet."""
    return pdfnet.extract(str(sheet))


def test_crossing_without_dot_stays_apart(net):
    name, pins = pdfnet.net_of(net, "U1", "3")
    assert pins == {("U1", "3"), ("U2", "1")}
    assert name == "Net-(U1-Pad3)"


def test_power_symbols_join_by_name(net):
    assert pdfnet.net_of(net, "U2", "2") == ("VCC", {("U1", "8"), ("U2", "2")})


def test_dot_joins_tee_and_label_joins_nets(net):
    name, pins = pdfnet.net_of(net, "U1", "1")
    assert name == "SIG"
    assert pins == {("U1", "1"), ("U1", "2"), ("R1", "?1")}


def test_tee_without_dot_is_apart_and_warned(net):
    assert pdfnet.net_of(net, "U2", "3")[1] == {("U2", "3")}
    assert "end at (176.0,100.0) on a wire without a dot" in net["warnings"]


def test_bus_entries_meet_only_through_labels(net):
    assert pdfnet.net_of(net, "U2", "4") == ("D0", {("U2", "4"), ("SW1", "?1")})
    assert pdfnet.net_of(net, "U2", "5") == ("D1", {("U2", "5"), ("SW1", "?2")})


def test_power_symbol_on_a_pin_end(net):
    assert pdfnet.net_of(net, "U5", "7") == ("GND", {("U5", "7"), ("R1", "?2")})


def test_vertical_label(net):
    assert pdfnet.net_of(net, "U3", "1") == ("TOP", {("U3", "1")})


def test_global_label(net):
    name, pins = pdfnet.net_of(net, "U3", "2")
    assert (name, pins) == ("EXT", {("U3", "2")})
    assert net["nets"]["EXT"]["labels"] == ["EXT"]
    assert "label LOST touches no wire" in net["warnings"]


def test_components(net):
    comps = net["components"]
    assert comps["U3"]["units"] == ["A", "B"]
    assert comps["U3"]["value"] == "74X"
    assert comps["R1"]["value"] == "10K"
    assert comps["U1"]["pins"]["3"]["name"] == "ϕ2"
    assert comps["U1"]["pins"]["8"]["name"] == "VCC"
    assert comps["U1"]["pins"]["4"] == {"name": "NC", "net": None}
    assert comps["U4"]["pins"] == {"1": {"name": None, "net": None}}
    assert "U4 has no connected pins" in net["warnings"]
    assert "U5 has no connected pins" not in net["warnings"]


def test_odd_strokes_are_warned(net):
    assert "unnamed symbol at (290.0,180.0)" in net["warnings"]
    assert "pin-like stroke with both ends on wires at (20.0,200.0)" in net["warnings"]


def test_cli(sheet, tmp_path, capsys):
    out = tmp_path / "net.json"
    assert pdfnet.main([str(sheet), "-o", str(out)]) == 0
    assert json.loads(out.read_text()) == pdfnet.extract(sheet.read_bytes())
    assert pdfnet.main([str(sheet)]) == 0
    assert json.loads(capsys.readouterr().out)["nets"]["VCC"]
    assert pdfnet.main([str(sheet), "--net", "VCC"]) == 0
    assert capsys.readouterr().out.strip() == "VCC U1.8 U2.2"
    assert pdfnet.main([str(sheet), "--dump", "180,55,190,65"]) == 0
    assert "pin U2.1 None outer=(186.0,60.0)" in capsys.readouterr().out


def test_colours_select_what_is_a_wire(sheet):
    prm = pdfnet.Params()
    prm.colors["wire"] = (1.0, 0.0, 1.0)
    comps = pdfnet.extract(str(sheet), params=prm)["components"]
    assert comps["U1"]["pins"]["3"]["net"] is None
    assert comps["U2"]["pins"]["1"]["net"] is None
