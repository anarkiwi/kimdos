"""The adapter netlist (hw/) against the PAL-II, kimulator and the control table."""

import csv
import itertools
import random
from pathlib import Path

import pytest
from kimulator.iec import ALL, ATN, JIFFY_AVR_EARLY, Drive
from kimulator.sim import MONITOR, NMI, RESET, Kim, Port, Wiring

import adapter_world as aw
import kinet
import netsim
import pdfnet
import test_kimdos
from test_pdfnet_pal2 import RIOT_PA, by_value, fetch, pins_of, riots

BOM = Path(__file__).resolve().parents[1] / "hw" / "bom.csv"
PRG = test_kimdos.PRG
RELEASED = 3.5


@pytest.fixture(scope="module", name="pal")
def pal_fixture():
    """The PAL-II netlist extracted from its schematic."""
    return pdfnet.extract(str(fetch()))


def ours(name):
    """Our net on PAL-II Application pin name, None if unconnected."""
    return aw.netlist().net("J1", aw.pal_pads()[name])


def gate_pairs():
    """7406 (U1) input pin to output pin for each gate in use."""
    pairs = (("1", "2"), ("3", "4"), ("5", "6"), ("9", "8"), ("11", "10"), ("13", "12"))
    net = aw.netlist()
    return {a: y for a, y in pairs if net.net("U1", y)}


def test_header_geometry():
    pads = aw.pal_pads()
    assert len(pads) == 44 and set(pads.values()) == {str(n) for n in range(1, 45)}
    assert (pads["1"], pads["A"]) == ("1", "2")
    assert pads["22"] == "43" and pads["Z"] == "44"


def test_connector_power(pal):
    j2 = pal["components"]["J2"]["pins"]
    assert j2["1"]["net"] == "GND" and ours("1") == "GND"
    assert j2["A"]["net"] == "VCC" and ours("A") == "+5V"


def test_connector_port_a(pal):
    app, _ = riots(pal)
    net = aw.netlist()
    din = {name: net.net("J3", pin) for name, pin in (("ATN", "3"), ("CLK", "4"))}
    din["DATA"] = net.net("J3", "5")
    pal_of = {v: k for k, v in aw.pal_pads().items()}
    driven = {}
    for a, y in gate_pairs().items():
        pads = [p for r, p in net.nets[net.net("U1", a)] if r == "J1"]
        assert len(pads) == 1, a
        driven[net.net("U1", y)] = pal_of[pads[0]]
    for line, bit in (("ATN", 3), ("CLK", 4), ("DATA", 5)):
        pin = driven[din[line]]
        assert ("J2", pin) in pins_of(pal, app, RIOT_PA[bit]), (line, pin)
    for line, bit in (("CLK", 6), ("DATA", 7)):
        pads = [p for r, p in net.nets[din[line]] if r == "J1"]
        assert len(pads) == 1, line
        assert ("J2", pal_of[pads[0]]) in pins_of(pal, app, RIOT_PA[bit]), line
    for name, bit in (("14", 0), ("4", 1)):
        assert ("J2", name) in pins_of(pal, app, RIOT_PA[bit])
        jumper = {r for r, _ in net.nets[ours(name)]} - {"J1"}
        assert jumper and all(r.startswith("JP") for r in jumper), name


def test_connector_tty(pal):
    comps = pal["components"]
    kybd, ptr = pins_of(pal, "J2", "T"), pins_of(pal, "J2", "U")
    (gate,) = {r for r, _ in kybd if r != "J2"}
    assert comps[gate]["value"] == "74LS00"
    assert {p for r, p in kybd if r == gate} == {"4", "5"}
    assert {p for r, p in ptr if r == gate} == {"8"}
    net = aw.netlist()
    on_t = {(r, p) for r, p in net.nets[ours("T")] if r != "J1"}
    assert any(r.startswith("Q") and p == "3" for r, p in on_t)
    ((res, pin),) = [(r, p) for r, p in net.nets[ours("U")] if r != "J1"]
    assert net.components[res].part == "R"
    base = net.net(res, "2" if pin == "1" else "1")
    assert any(
        net.components[r].part == "2N3904" and p == "2" for r, p in net.nets[base]
    )
    assert ours("T") != ours("U")


def test_connector_tty_jumper(pal):
    _, kim = riots(pal)
    assert ("J2", "21") in pins_of(pal, kim, RIOT_PA[0])
    decoders = by_value(pal, "74LS145")
    assert any(r in decoders for r, _ in pins_of(pal, "J2", "V"))
    net = aw.netlist()
    (jumper,) = {r for r, _ in net.nets[ours("21")]} - {"J1"}
    assert {net.net(jumper, "1"), net.net(jumper, "2")} == {ours("21"), ours("V")}


def test_connector_unused(pal):
    j2 = pal["components"]["J2"]["pins"]
    used = {name for name in aw.pal_pads() if ours(name)}
    assert used == {"1", "A", "2", "5", "6", "7", "8", "14", "4", "T", "U", "21", "V"}
    for name in used:
        assert j2[name]["net"], name
    for name in "NPRS":
        assert j2[name]["net"] is None and ours(name) is None


def test_flying_lead_nets(pal):
    net = aw.netlist()
    for line, cpu_pin, expansion in (("NMI", "6", "6"), ("RST", "40", "7")):
        assert ("J1", expansion) in pins_of(pal, "U1", cpu_pin)
        ref, pin = aw.LEAD[line]
        on = net.nets[net.net(ref, pin)]
        assert any(r.startswith("Q") and p == "3" for r, p in on), line
    assert pal["components"]["J1"]["pins"]["22"]["net"] == "GND"
    assert net.net(*aw.LEAD["GND"]) == "GND"


def port_cases():
    """Every (out, ddr) pair, grouped by the pin levels they give."""
    cases = {}
    for out, ddr in itertools.product(range(256), repeat=2):
        cases.setdefault(Port.pins(out, ddr), []).append((out, ddr))
    return cases


def test_port_wiring_matches_default():
    default = Wiring()
    cases = port_cases()
    assert len(cases) == 256
    for pins in cases:
        if pins & 0xC0 != 0xC0:
            continue
        host, _ = aw.port_eval(pins)
        assert host == default.host(pins), hex(pins)
        for low in range(8):
            lines = host & ~low & ALL | (host & ATN)
            got = aw.NetlistWiring().read(pins, lines)
            assert got == default.read(pins, lines), (hex(pins), lines)


def test_port_outputs_on_input_pins_fight_the_bus():
    for pins in (0x40, 0x80, 0x00):
        with pytest.raises(netsim.Unresolved):
            aw.port_eval(pins)


@pytest.mark.parametrize("timing", [{"jiffy": None}, {}, {"jiffy": JIFFY_AVR_EARLY}])
def test_shell_on_netlist_wiring(image, timing):
    out, drive = test_kimdos.shell(
        image,
        "L HELLO",
        'S "NEW 1",0300,04FF',
        'V "NEW 1"',
        "$",
        "@",
        files={b"HELLO": PRG},
        wiring=aw.NetlistWiring(),
        **timing,
    )
    assert out[0] == "$0300-$05FF"
    assert out[1] == "00, OK,00,00"
    assert out[2] == "$0300-$04FF"
    assert '"HELLO"' in out[3] and "BLOCKS FREE." in out[3]
    assert out[4].startswith("00,")
    assert drive.files[b"NEW 1"] == PRG[:0x202]


def test_no_device_on_netlist_wiring(image):
    out, _ = test_kimdos.shell(
        image, "$", "L A", wiring=aw.NetlistWiring(), present=False
    )
    assert out == ["?DEVICE NOT PRESENT"] * 2


def control(module, closed=("SW1", "JP1")):
    """(RST, NMI, IEC RESET) asserted, and the world's voltages."""
    w = aw.World(module=module, closed=closed)
    v = w.c.solve()
    states = []
    for net in ("RST", "NMI", "IEC_RESET"):
        volts = v[net]
        assert volts < netsim.TTL_VIL or volts > RELEASED, (net, volts, module)
        states.append(volts < netsim.TTL_VIL)
    return tuple(states), w, v


def expected(m, jumper):
    """The serial control table in docs/pcb.md."""
    rst = m.powered and not m.io2
    nmi = m.powered and not m.io3
    iec = m.powered and not m.dtr and m.rts
    return rst, nmi, iec or (jumper and rst)


MODULES = [
    aw.Module(powered=p, io2=a, io3=b, dtr=c, rts=d)
    for p, a, b, c, d in itertools.product((True, False), *[(0, 1)] * 4)
]


@pytest.mark.parametrize("jumper", [False, True])
def test_control_table(jumper):
    closed = ("SW1", "JP1", "JP4") if jumper else ("SW1", "JP1")
    for m in MODULES:
        states, w, v = control(m, closed)
        assert states == expected(m, jumper), m
        assert not w.c.unsaturated(v), m
        vio = v[w.control("3V3")]
        for net in w.module_pins():
            assert v[net] <= vio + 0.3, (net, v[net], m)


def test_iec_reset_does_not_reset_pal():
    m = aw.Module(dtr=0, rts=1)
    states, _, _ = control(m, ("SW1", "JP1", "JP4"))
    assert states == (False, False, True)


def run_decode(steps, dt=2e-4):
    """IEC RESET voltages over (seconds, dtr, rts, vio) steps after settling."""
    w = aw.World()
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


@pytest.mark.parametrize("glitch", [0.002, 0.02])
def test_one_hot_glitch_ignored(glitch):
    trace = run_decode(
        [(glitch, 0, 1, aw.V3), (0.05, 0, 0, aw.V3), (0.05, 1, 1, aw.V3)]
    )
    assert min(trace) > RELEASED


def test_drive_reset_pulse():
    dt = 2e-4
    trace = run_decode([(0.1, 0, 1, aw.V3), (0.1, 1, 1, aw.V3)], dt)
    low = [k for k, volts in enumerate(trace) if volts < netsim.TTL_VIL]
    assert low and 0.02 < low[0] * dt < 0.05
    assert 0.1 < low[-1] * dt < 0.13
    assert trace[-1] > RELEASED


def test_module_plug_in_does_not_reset_drive():
    steps = [(0.05, 0, 0, 0.0)]
    steps += [(1e-4, 1, 1, aw.V3 * k / 10) for k in range(1, 11)]
    steps += [(0.1, 1, 1, aw.V3)]
    trace = run_decode(steps, 1e-4)
    assert min(trace) > RELEASED


@pytest.mark.parametrize("powered", [True, False])
def test_tty_kybd(powered):
    for txd in (1, 0):
        w = aw.World(module=aw.Module(powered=powered, txd=txd))
        v = w.c.solve()
        lvl = aw.level(v[w.pal_pin("T")])
        assert lvl == (txd if powered else 1), (txd, v[w.pal_pin("T")])


@pytest.mark.parametrize("powered", [True, False])
def test_tty_ptr(powered):
    for ptr in (1, 0):
        w = aw.World(aw.Pal(ptr=ptr), aw.Module(powered=powered))
        v = w.c.solve()
        rxd, vio = v[w.modem("RXD")], v[w.control("3V3")]
        assert rxd <= vio + 0.3
        if powered:
            assert aw.level(rxd, aw.CP_VIL, aw.CP_VIH) == ptr, (ptr, rxd)


def modem_inputs(strict=True, **kw):
    """CP2102N input pin levels (DCD, DSR, CTS, RI)."""
    w = aw.World(**kw)
    v = w.c.solve(strict=strict)
    return tuple(
        aw.level(v[w.modem(n)], aw.CP_VIL, aw.CP_VIH)
        for n in ("DCD", "DSR", "CTS", "RI")
    )


def modem_expected(pins, jumpers):
    """Pin levels: DCD low with board power; DSR and CTS low while PA0 and
    PA1 are high (jumpered); RI low while ATN is released (PA3 low)."""
    dsr = 0 if "JP2" in jumpers and pins & 1 else 1
    cts = 0 if "JP3" in jumpers and pins & 2 else 1
    ri = 0 if not pins & 8 else 1
    return (0, dsr, cts, ri)


@pytest.mark.parametrize("pins", [0xFF, 0xFC, 0xC7, 0xC4, 0xC5, 0xF6])
@pytest.mark.parametrize(
    "jumpers", [("SW1", "JP1", "JP2", "JP3"), ("SW1",), ("SW1", "JP2")]
)
def test_modem_inputs(pins, jumpers):
    got = modem_inputs(pal=aw.Pal(pins=pins), closed=jumpers)
    assert got == modem_expected(pins, jumpers)


def test_modem_dcd_without_board_power():
    assert modem_inputs(strict=False, closed=("JP1",))[0] == 1


# Datasheet limits: SN7406 VOL 0.4 V at 16 mA; R6532 VOL 0.4 V at 1.6 mA,
# VOH 2.4 V at 100 uA; SN74LS00 VOL 0.4 V at 4 mA, VOH 2.7 V; 2N3904
# VCE(sat) 0.2 V at 10 mA, 1 mA base.
VOL_MAX, VOH_MIN, VCE_SAT_MAX = 0.4, 2.4, 0.2
CORNER_LINES = {"DSR": "PA0_JP", "CTS": "PA1_JP", "RI": "ATN", "RXD": "TTY_PTR"}


@pytest.mark.parametrize("pin", sorted(CORNER_LINES))
def test_modem_inputs_worst_case(pin):
    """Each module input against its line held at VOL max and VOH min."""
    jumpers = ("SW1", "JP1", "JP2", "JP3")
    for volts in (VOL_MAX, VOH_MIN):
        w = aw.World(closed=jumpers, models=netsim.saturating(VCE_SAT_MAX))
        w.c.source(CORNER_LINES[pin], volts, 0.01)
        v = w.c.solve(strict=False)
        got = v[w.modem(pin)]
        inverted = pin != "RXD"
        want_low = (volts > 2.0) == inverted
        if want_low:
            assert got <= aw.CP_VIL - 0.2, (pin, volts, got)
        else:
            assert got >= aw.CP_VIH, (pin, volts, got)


def test_power_entry_is_usb_vbus_through_switch_and_polyfuse():
    net = aw.netlist()
    usb = {name: net.net("J5", pin) for name, pin in aw.USB_B.items()}
    assert usb["D-"] is None and usb["D+"] is None
    assert usb["GND"] == usb["Shield"] == "GND"
    path = aw.power_path()
    assert [name for name, _, _ in path] == [usb["VBUS"], path[1][0], "+5V"]
    (sw, _), (fuse, _) = path[0][2], path[1][2]
    assert net.components[sw].part == "SW_SPDT"
    assert net.components[fuse].part == "Polyfuse"
    assert {r for r, _ in net.nets[usb["VBUS"]]} == {"J5", sw}
    assert {r for r, _ in net.nets[path[1][0]]} == {sw, fuse}
    for ref in net.components:
        if net.components[ref].part in ("1N5822", "Q_PMOS", "TL431LP"):
            pytest.fail(ref)


def test_supply_drop_at_full_load():
    """5.0 V USB supply, PAL-II and uIEC drawing 0.8 A: A-A at least 4.85 V."""
    w = aw.World(load=0.8)
    v = w.c.solve()
    assert v["PAL_VCC"] >= 4.85, v["PAL_VCC"]
    assert v["PAL_VCC"] < v["+5V"] < aw.V5
    assert aw.track_ohms() < 0.02


def test_supply_drop_fails_with_a_smaller_polyfuse(monkeypatch):
    """The budget depends on the polyfuse: MF-RHT200's R1max breaks it."""
    net = aw.netlist()
    fuse = net.components["F1"]
    monkeypatch.setitem(net.components, "F1", fuse._replace(value="MF-RHT200"))
    w = aw.World(load=0.8)
    assert w.c.solve()["PAL_VCC"] < 4.85


def machine(image, files=None, **kw):
    """KIM-1 on the netlist wiring running the shell image, with one drive."""
    drive = Drive(files=dict(files or {}), **kw)
    kim = Kim(image.binary, image.org, drives=drive, wiring=aw.NetlistWiring())
    kim.write(image["__BSS_RUN__"], random.Random(1).randbytes(image["__BSS_SIZE__"]))
    return kim, drive


def session(kim, image, *lines):
    """Enter the shell at its origin, type lines; return the replies."""
    kim.mpu.pc, kim.mpu.sp = image.org, 0xFF
    start = len(kim.out)
    kim.type("".join(line + "\r" for line in lines) + "Q\r")
    assert kim.run(200_000_000) == MONITOR
    replies = bytes(kim.out[start:]).decode("latin-1").split("\r\n>")[1:]
    return [r.split("\r\n", 1)[1] if "\r\n" in r else "" for r in replies[:-1]]


def recover(kim, image, drive):
    """The shell loads, saves and lists after an event."""
    out = session(kim, image, "L HELLO", 'S "AFTER",0300,0301', "$")
    assert out[0] == "$0300-$05FF" and out[1] == "00, OK,00,00"
    assert '"AFTER"' in out[2]
    assert not drive.errors
    del drive.files[b"AFTER"]


def apply(kim, states):
    """Pulse what the evaluator asserted on the kimulator machine."""
    rst, nmi, iec = states
    t = kim.cycles
    if iec:
        kim.bus.set_reset(True, t)
    if rst:
        kim.reset()
        assert kim.run(1000) == RESET
    if nmi:
        kim.nmi()
        assert kim.run(1000) == NMI
    if iec:
        kim.bus.set_reset(False, kim.cycles + 2000)


@pytest.mark.parametrize("jumper", [False, True])
def test_control_recovery(image, jumper):
    closed = ("SW1", "JP1", "JP4") if jumper else ("SW1", "JP1")
    kim, drive = machine(image, {b"HELLO": PRG})
    recover(kim, image, drive)
    seen = set()
    for m in MODULES:
        states, _, _ = control(m, closed)
        if states in seen or not any(states):
            continue
        seen.add(states)
        apply(kim, states)
        recover(kim, image, drive)
    assert len(seen) >= 4


def test_bom_matches_netlist():
    net = aw.netlist()
    with BOM.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    refs = {}
    for row in rows:
        listed = row["References"].split()
        assert int(row["Quantity"]) >= len(listed), row
        for ref in listed:
            assert ref not in refs, ref
            refs[ref] = row
    for ref, comp in net.components.items():
        assert ref in refs, ref
        assert refs[ref]["Footprint"] == comp.footprint, ref
        assert refs[ref]["Value"] == comp.value, ref
    for row in rows:
        assert row["Manufacturer"] and row["Manufacturer Part Number"], row
        assert row["DigiKey Part Number"] or "unverified" in row["Notes"].lower(), row


def test_digikey_order_covers_the_bom():
    """hw/bom-digikey.csv (DigiKey bulk add) orders every BOM line, at least
    the BOM's quantity, with a customer reference DigiKey accepts."""
    with BOM.open(newline="", encoding="utf-8") as f:
        need = {}
        for row in csv.DictReader(f):
            dk = row["DigiKey Part Number"]
            need[dk] = need.get(dk, 0) + int(row["Quantity"])
    for name, full in (
        ("bom-digikey.csv", True),
        ("bom-digikey-alternates.csv", False),
    ):
        with (BOM.parent / name).open(newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            assert next(reader) == [
                "Digi-Key Part Number",
                "Quantity",
                "Customer Reference",
            ]
            order = {}
            for dk, qty, ref in reader:
                assert dk.endswith("-ND") and dk not in order, dk
                assert 0 < len(ref) <= 48 and int(qty) > 0, ref
                order[dk] = int(qty)
        if full:
            for dk, qty in need.items():
                assert order.get(dk, 0) >= qty, dk
        else:
            assert not set(order) & set(need)


def test_through_hole_only():
    (root,) = kinet.parse(aw.BOARD.read_text(encoding="utf-8"))
    footprints = kinet.find(root, "footprint")
    parts = [fp for fp in footprints if "board_only" not in kinet.find(fp, "attr")[0]]
    assert len(parts) == len(aw.netlist().components)
    for fp in footprints:
        if fp not in parts:
            assert fp[1].startswith("MountingHole:"), fp[1]
        else:
            assert kinet.find(fp, "attr")[0][1] == "through_hole", fp[1]
        for pad in kinet.find(fp, "pad"):
            assert pad[2] in ("thru_hole", "np_thru_hole"), (fp[1], pad[1])


def test_board_rules():
    import json  # pylint: disable=import-outside-toplevel

    pro = json.loads(aw.BOARD.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
    rules = pro["board"]["design_settings"]["rules"]
    assert rules["min_track_width"] >= 0.1 and rules["min_clearance"] >= 0.1
    assert rules["min_through_hole_diameter"] >= 0.2
    assert rules["min_via_annular_width"] >= 0.15
    assert rules["min_text_height"] >= 0.8 and rules["min_text_thickness"] >= 0.15
    (root,) = kinet.parse(aw.BOARD.read_text(encoding="utf-8"))
    setup = kinet.find(root, "general")[0]
    assert float(kinet.value(setup, "thickness")) == 1.6
    copper = [
        layer for layer in kinet.find(root, "layers")[0][1:] if layer[1].endswith(".Cu")
    ]
    assert len(copper) == 2
