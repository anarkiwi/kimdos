"""pdfnet on the PAL-II schematic, against its User Manual and datasheets.

The schematic is fetched once, checked against a pinned hash and kept in the
gitignored .cache/pal2; it is not ours to redistribute. In CI a failed fetch
fails the tests.
"""

import hashlib
import os
import urllib.request
from pathlib import Path

import pytest

import pdfnet

URL = "http://pal2.aibs.ws/assets/Schematic.pdf"
SHA256 = "2167cef5076e1ca3a66a0b686ba9198e3d260442cab8f725de6dac02cba75fb4"
CACHE = Path(__file__).resolve().parents[1] / ".cache" / "pal2" / "Schematic.pdf"

# W65C02S (DIP-40) pins, from the WDC datasheet.
CPU = {"RDY": "2", "IRQ": "4", "NMI": "6", "SYNC": "7", "SO": "38", "RES": "40"}
CPU_A = [str(p) for p in (*range(9, 21), *range(22, 26))]
CPU_D = [str(p) for p in range(33, 25, -1)]

# 6532 RIOT pins, from the MOS datasheet: PA0-PA7 are 8-15.
RIOT_PA = [str(p) for p in range(8, 16)]
RIOT_PB = ["24", "23", "22", "21", "19", "18", "17", "16"]
RIOT_RES = "34"

# User Manual connector pins: 1-22 upper row, A-Z less G, I, O, Q lower row.
LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in "GIOQ"]


def fetch():
    """The pinned PAL-II schematic, from the cache or fetched into it."""
    if CACHE.exists() and hashlib.sha256(CACHE.read_bytes()).hexdigest() == SHA256:
        return CACHE
    try:
        with urllib.request.urlopen(URL, timeout=60) as resp:
            data = resp.read()
    except OSError as err:
        if os.environ.get("CI"):
            pytest.fail(f"cannot fetch {URL}: {err}")
        pytest.skip(f"offline and {CACHE} is not cached: {err}")
    digest = hashlib.sha256(data).hexdigest()
    assert digest == SHA256, f"{URL} changed: sha256 {digest}"
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    part = CACHE.with_suffix(f".{os.getpid()}")
    part.write_bytes(data)
    part.replace(CACHE)
    return CACHE


@pytest.fixture(scope="module", name="net")
def net_fixture():
    """The extracted PAL-II netlist."""
    return pdfnet.extract(str(fetch()))


def pins_of(net, ref, pin):
    """The set of (ref, pin) on the net holding ref.pin (empty if none)."""
    return pdfnet.net_of(net, ref, pin)[1]


def by_value(net, value):
    """References of components with this value."""
    return sorted(r for r, c in net["components"].items() if c["value"] == value)


def riots(net):
    """The application 6532 (U3, -003) and the keypad/TTY 6532 (U2, -002)."""
    assert by_value(net, "6532") == ["U2", "U3"]
    return "U3", "U2"


def test_application_port_a(net):
    app, _ = riots(net)
    for j2, pa in (("14", 0), ("4", 1), ("3", 2), ("2", 3), ("5", 4), ("6", 5)):
        assert ("J2", j2) in pins_of(net, app, RIOT_PA[pa]), (j2, pa)
    for j2, pa in (("7", 6), ("8", 7)):
        assert ("J2", j2) in pins_of(net, app, RIOT_PA[pa]), (j2, pa)


def test_application_port_b(net):
    app, _ = riots(net)
    for j2, pb in (("9", 0), ("10", 1), ("11", 2), ("12", 3), ("13", 4)):
        assert ("J2", j2) in pins_of(net, app, RIOT_PB[pb]), (j2, pb)
    assert ("J2", "15") in pins_of(net, app, RIOT_PB[7])
    assert ("J2", "16") in pins_of(net, app, RIOT_PB[5])


def test_application_power_and_named_lines(net):
    comps = net["components"]
    j2 = comps["J2"]["pins"]
    assert comps["J2"]["value"] == "Application"
    assert j2["1"]["net"] == "GND" and j2["A"]["net"] == "VCC"
    assert j2["K"]["net"] == "DEC_EN"
    assert j2["L"]["net"] == "8K7_SELECT"
    assert j2["M"]["net"] == "8K7_ROM"
    for pin in "NPRS":
        assert j2[pin]["net"] is None


def test_application_keypad(net):
    _, kim = riots(net)
    keypad_cols = {RIOT_PA[i] for i in range(7)}
    for pin in ("18", "19", "20", "21", "22", "W", "Y"):
        on = pins_of(net, "J2", pin)
        assert {p for r, p in on if r == kim} & keypad_cols, pin
        assert sum(r.startswith("SW") for r, _ in on) == 3, pin
    rows = by_value(net, "74LS145")
    for pin in ("17", "V", "X", "Z"):
        assert any(r in rows for r, _ in pins_of(net, "J2", pin)), pin


def test_application_tty(net):
    kybd, ptr = pins_of(net, "J2", "T"), pins_of(net, "J2", "U")
    assert kybd and ptr and kybd != ptr
    assert all(r == "J2" or r.startswith("U") for r, _ in kybd | ptr)


def test_expansion(net):
    comps = net["components"]
    j1 = comps["J1"]["pins"]
    assert comps["J1"]["value"] == "Expansion"
    assert j1["21"]["net"] == "VCC" and j1["22"]["net"] == "GND"
    for pin, line in (("2", "RDY"), ("4", "IRQ"), ("5", "SO")):
        assert ("U1", CPU[line]) in pins_of(net, "J1", pin), pin
    assert ("U1", CPU["NMI"]) in pins_of(net, "J1", "6")
    assert ("U1", CPU["RES"]) in pins_of(net, "J1", "7")
    for k, pin in enumerate(range(8, 16)):
        assert ("U1", CPU_D[7 - k]) in pins_of(net, "J1", str(pin)), pin
    for k, pin in enumerate(LETTERS[:16]):
        assert ("U1", CPU_A[k]) in pins_of(net, "J1", pin), pin
    assert LETTERS[15] == "T"


def test_expansion_sync_through_rc(net):
    sync, cpu = pins_of(net, "J1", "1"), pins_of(net, "U1", CPU["SYNC"])
    assert sync != cpu
    (res,) = {r for r, _ in sync} & {r for r, _ in cpu}
    assert net["components"][res]["value"] == "1K"
    caps = [r for r, _ in sync if net["components"][r]["value"] == "220p"]
    assert len(caps) == 1
    assert "GND" in {p["net"] for p in net["components"][caps[0]]["pins"].values()}


def test_reset(net):
    rst = pins_of(net, "U1", CPU["RES"])
    for riot in riots(net):
        assert (riot, RIOT_RES) in rst
    assert ("J1", "7") in rst
    (timer,) = by_value(net, "LM556")
    assert {p for r, p in rst if r == timer} in ({"1"}, {"13"})
    assert net["components"][timer]["pins"]["5"]["net"] is None
    assert net["components"][timer]["pins"]["9"]["net"] is None
    pullups = [r for r, _ in rst if net["components"][r]["value"] == "3K3"]
    assert pullups == ["R1"]
    assert {p["net"] for p in net["components"]["R1"]["pins"].values()} == {
        "VCC",
        net["components"]["U1"]["pins"][CPU["RES"]]["net"],
    }


def test_nmi(net):
    nmi = pins_of(net, "U1", CPU["NMI"])
    assert ("J1", "6") in nmi
    (timer,) = by_value(net, "LM556")
    rst_dis = {p for r, p in pins_of(net, "U1", CPU["RES"]) if r == timer}
    assert {p for r, p in nmi if r == timer} == {"1", "13"} - rst_dis
    pullups = [r for r, _ in nmi if net["components"][r]["value"] == "3K3"]
    assert len(pullups) == 1
    assert "VCC" in {p["net"] for p in net["components"][pullups[0]]["pins"].values()}


def test_nmi_single_step_through_switch(net):
    nmi = pins_of(net, "U1", CPU["NMI"])
    (gate,) = by_value(net, "74LS38")
    stepped = set()
    for sw in {r for r, _ in nmi if r.startswith("SW")}:
        for pin in net["components"][sw]["pins"]:
            stepped |= pins_of(net, sw, pin)
    assert {p for r, p in stepped if r == gate} & {"3", "6", "8", "11"}
    assert not {p for r, p in nmi if r == gate}


def test_clean(net):
    assert not [w for w in net["warnings"] if "no connected pins" not in w]
