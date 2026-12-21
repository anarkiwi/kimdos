"""tools/kinet.py and tools/netsim.py on small hand-built cases."""

import pytest

import kinet
import netsim

NET = """(export (version "E")
  (components
    (comp (ref "R1") (value "10k") (footprint "R:R") (libsource (lib "Device") (part "R")))
    (comp (ref "Q1") (value "2N3904") (footprint "T:T")
      (datasheet "https://example.org/2N3904.pdf") (description "NPN transistor")
      (libsource (lib "Transistor_BJT") (part "2N3904")))
    (comp (ref "#PWR01") (value "GND") (libsource (lib "power") (part "GND"))))
  (nets
    (net (code "1") (name "IN") (node (ref "R1") (pin "1")))
    (net (code "2") (name "B") (node (ref "R1") (pin "2")) (node (ref "Q1") (pin "2")))
    (net (code "3") (name "GND") (node (ref "Q1") (pin "1")) (node (ref "#PWR01") (pin "1")))
    (net (code "4") (name "OUT") (node (ref "Q1") (pin "3")))))
"""


def test_parse_and_read(tmp_path):
    path = tmp_path / "a.net"
    path.write_text(NET)
    net = kinet.read(path)
    assert set(net.components) == {"R1", "Q1"}
    assert net.components["Q1"].part == "2N3904"
    assert net.net("Q1", 2) == "B" and net.net("Q1", 9) is None
    assert net.partition() == {frozenset({("R1", "2"), ("Q1", "2")})}
    assert kinet.parse('(a "b \\" c" (d))') == [["a", 'b \\" c', ["d"]]]
    for bad in ("(a", "a)"):
        with pytest.raises(ValueError):
            kinet.parse(bad)


def test_component_fields():
    parts = kinet.from_text(NET).components
    assert parts["Q1"].description == "NPN transistor"
    assert parts["Q1"].datasheet == "https://example.org/2N3904.pdf"
    assert parts["R1"].description == parts["R1"].datasheet == ""


def test_differences_and_cli(tmp_path, capsys):
    a, b = tmp_path / "a.net", tmp_path / "b.net"
    a.write_text(NET)
    b.write_text(NET.replace('(name "B") (node (ref "R1") (pin "2"))', '(name "B")'))
    assert kinet.main(["same", str(a), str(a)]) == 0
    assert kinet.main(["same", str(a), str(b)]) == 1
    assert "only in first" in capsys.readouterr().out
    c = tmp_path / "c.net"
    c.write_text(NET.replace('(value "10k")', '(value "4k7")'))
    before = kinet.Component("10k", "R:R", "Device", "R", "/")
    after = before._replace(value="4k7")
    assert kinet.differences(kinet.read(a), kinet.read(c)) == [
        f"R1: {before} != {after}"
    ]


def test_switch_from_netlist():
    net = kinet.from_text(NET)
    for volts, on in ((5.0, True), (0.0, False)):
        c = netsim.from_netlist(net)
        c.source("IN", volts, 10.0)
        c.resistor("+5V", "OUT", 1000.0)
        c.source("+5V", 5.0, 0.1)
        v = c.solve()
        assert (v["OUT"] < 0.2) == on
        assert v["B"] == pytest.approx(netsim.VBE, abs=0.05) if on else v["B"] < 0.1
        assert not c.unsaturated(v)


def test_unsaturated():
    c = netsim.Circuit()
    c.source("V", 5.0, 0.1)
    c.resistor("V", "B", 1e6)
    c.resistor("V", "C", 100.0)
    c.bjt("B", "C", netsim.GND)
    v = c.solve()
    assert c.unsaturated(v) == [("B", "C")]


def test_values():
    assert netsim.parse_value("4k7") == pytest.approx(4700)
    assert netsim.parse_value("470uF 16V") == pytest.approx(470e-6)
    assert netsim.parse_value("1.0A hold") == pytest.approx(1.0)
    with pytest.raises(ValueError):
        netsim.parse_value("Green")


def test_gate_undefined_input():
    c = netsim.Circuit()
    c.source("A", 1.4, 10.0)
    c.resistor("Y", netsim.GND, 1e3)
    c.gate("A", "Y")
    with pytest.raises(netsim.Unresolved):
        c.solve()
    assert c.solve(strict=False)["A"] == pytest.approx(1.4)


def test_rc_step():
    c = netsim.Circuit()
    c.source("IN", 1.0, 1000.0)
    c.capacitor("IN", netsim.GND, 1e-3)
    dt, tau = 1e-3, 1.0
    v = [c.step(dt)["IN"] for _ in range(1000)]
    assert v[0] < 0.01
    assert v[-1] == pytest.approx(1 - 2.718281828 ** (-1000 * dt / tau), abs=0.01)
