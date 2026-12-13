"""Throughput and JiffyDOS timing margins of the 6502 library, and remote
mode's throughput over the fast link, simulated."""

from kimtape import fastlink
from kimulator.iec import JIFFY_AVR_EARLY, JIFFY_AVR_LATE, JIFFY_LPC, Drive
from kimulator.link import SimLink, attach
from kimulator.sim import RETURN, Kim
from tqdm import tqdm

from .remote import Remote

TIMINGS = {"lpc": JIFFY_LPC, "avr-early": JIFFY_AVR_EARLY, "avr-late": JIFFY_AVR_LATE}
BUF = 0x4000
NAME = 0x3F00
SIZES = (1016, 2032)
OPS = ("read", "write", "load")


def _kim(image, files, **kw):
    kim = Kim(image.binary, image.org, drives=Drive(files=files, **kw))
    return kim, kim.drive


def _call(kim, image, name, **kw):
    r = kim.call(image[name], max_cycles=100_000_000, **kw)
    assert r.reason == RETURN, name
    return r


def _setnam(kim, image, name):
    kim.write(NAME, name)
    _call(kim, image, "dos_setnam", a=len(name), x=NAME & 0xFF, y=NAME >> 8)


def _range(kim, image, beg, end):
    kim.write(image["dos_beg"], beg.to_bytes(2, "little") + end.to_bytes(2, "little"))


def op_cycles(image, op, n, **kw):
    """CPU cycles for one library operation moving n bytes: dos_read of an
    open file, dos_write to one, or a whole dos_load (open, transfer, close)."""
    data = bytes(i * 7 & 0xFF for i in range(n))
    kim, drive = _kim(image, {b"F": b"\x00\x40" + data}, **kw)
    if op == "load":
        _setnam(kim, image, b"F")
        c = _call(kim, image, "dos_load").cycles
        assert kim.read(BUF, n) == data
    else:
        _setnam(kim, image, b"F" if op == "read" else b"G,S,W")
        _call(kim, image, "dos_open", a=2)
        if op == "write":
            kim.write(BUF, data)
        _range(kim, image, BUF, BUF + n + 2 if op == "read" else BUF + n)
        c = _call(kim, image, "dos_" + op, a=2).cycles
        _call(kim, image, "dos_close", a=2)
        got = kim.read(BUF, n + 2)[2:] if op == "read" else drive.files[b"G"]
        assert got == data, op
    assert not drive.errors, drive.errors
    return c


def per_byte(image, op, **kw):
    """Cycles per byte of op, fixed costs cancelled over two sizes."""
    lo, hi = (op_cycles(image, op, n, **kw) for n in SIZES)
    return (hi - lo) / (SIZES[1] - SIZES[0])


def margin_ok(image, margin, **kw):
    """Whether a load, a save and a status read stay margin us clear of
    every device edge and sample point."""
    data = bytes(range(256)) * 2
    kim, drive = _kim(image, {b"F": b"\x00\x40" + data}, margin=margin, **kw)
    _setnam(kim, image, b"F")
    _call(kim, image, "dos_load")
    _setnam(kim, image, b"G")
    _range(kim, image, BUF, BUF + len(data))
    _call(kim, image, "dos_save")
    _call(kim, image, "dos_status")
    return not drive.errors and drive.files.get(b"G", b"")[2:] == data


def max_margin(image, step=0.25, **kw):
    """Largest margin, in steps of step us, at which margin_ok holds."""
    m = 0
    while margin_ok(image, m + step, **kw):
        m += step
    return m


def report(image, latencies=(0, 1, 2)):
    """Throughput rows (op, standard, Jiffy) and margin rows (timing,
    latency, margin), with progress bars."""
    rows = []
    for op in tqdm(OPS, desc="throughput"):
        rows.append((op, per_byte(image, op, jiffy=None), per_byte(image, op)))
    cases = [(t, lat) for t in TIMINGS for lat in latencies]
    margins = [
        (t, lat, max_margin(image, jiffy=TIMINGS[t], latency=lat))
        for t, lat in tqdm(cases, desc="margins")
    ]
    return rows, margins


def remote_rig(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    image, rate, files=None, jiffy=True, present=True, entry="rentry", **link
):
    """(kim, link, Remote) for remote mode on a simulated board with a drive,
    started at entry with the loader's handoff at rate; link: SimLink options."""
    tty = attach(rate, fastlink.stop_bits(rate))
    drive = Drive(
        files={} if files is None else files,
        jiffy=JIFFY_LPC if jiffy else None,
        present=present,
    )
    kim = Kim(image.binary, image.org, drives=drive, tty=tty)
    for addr, value in fastlink.handoff(rate).items():
        kim.write(addr, bytes([value]))
    kim.mpu.pc = image[entry]
    sim = SimLink(kim, **link)
    return kim, sim, Remote(sim, progress=False)


def remote_throughput(image, rate, size=2976, jiffy=True):
    """(put, get) bytes a second of simulated time through remote mode."""
    data = bytes(i * 13 & 0xFF for i in range(size))
    _, link, remote = remote_rig(image, rate, jiffy=jiffy)
    remote.connect()
    began = link.now
    remote.put("F", data)
    put = size / (link.now - began)
    began = link.now
    assert remote.get("F") == data
    return put, size / (link.now - began)


def remote_report(image, rates=fastlink.RATES):
    """Rows (rate, JiffyDOS, put B/s, get B/s), with a progress bar."""
    cases = [(rate, jiffy) for rate in rates for jiffy in (False, True)]
    return [
        (rate, jiffy, *remote_throughput(image, rate, jiffy=jiffy))
        for rate, jiffy in tqdm(cases, desc="remote")
    ]
