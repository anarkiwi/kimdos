"""Resetting the KIM-1 and the drive through the adapter's serial module: the
sysfs walk, the GPIO requests, the fallback prompt, kimulator's RST and NMI,
and the DTR/RTS sequence against the adapter's decode filter."""

import contextlib
import io
import os
import pty
import struct
import termios

import pytest
from gpiod.line import Direction, Drive, Value
from kimulator.sim import NMI, RESET

import adapter_world as aw
import netsim
from kimdos import bench, kimreset
from kimdos.cli import build_parser, cmd_remote, control_op, reach_monitor

DTR, RTS = termios.TIOCM_DTR, termios.TIOCM_RTS
USB = "devices/pci0000:00/0000:00:14.0/usb1"


def make_sysfs(root, chip=True, hub_chip=False, tty="ttyUSB0"):
    """A sysfs tree with a USB serial module on port 1 of a hub, its gpiochip
    on the interface if chip, and another device's chip on port 2."""
    usb = root / USB
    iface = usb / "1-1" / "1-1:1.0"
    (iface / tty).mkdir(parents=True)
    (usb / "1-1" / "idVendor").write_text("10c4\n")
    if chip:
        (iface / "gpiochip3").mkdir()
    (usb / "1-2" / "1-2:1.0" / "gpiochip7").mkdir(parents=True)
    (usb / "1-2" / "idVendor").write_text("10c4\n")
    if hub_chip:
        (usb / "gpiochip0").mkdir()
    (root / "class" / "tty" / tty).mkdir(parents=True)
    os.symlink(iface / tty, root / "class" / "tty" / tty / "device")
    return root


@pytest.fixture(name="sysfs")
def sysfs_fixture(tmp_path, monkeypatch):
    """A fake sysfs with the module's gpiochip, used by default."""
    root = make_sysfs(tmp_path / "sys")
    monkeypatch.setattr(kimreset, "SYSFS", str(root))
    return root


@pytest.fixture(name="port")
def port_fixture(tmp_path):
    """/dev/kimdos, the udev symlink to ttyUSB0."""
    dev = tmp_path / "dev"
    dev.mkdir()
    os.symlink(dev / "ttyUSB0", dev / "kimdos")
    return str(dev / "kimdos")


class Clock:  # pylint: disable=too-few-public-methods
    """Stands in for kimreset's time: sleeping advances it."""

    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds):
        """Advance the clock."""
        self.now += seconds


class Gpio:
    """gpiod's request_lines, recording each line's levels; the optional
    board maps them onto a simulated KIM-1's RST and NMI."""

    def __init__(self, clock, kim=None, error=None):
        self.clock, self.kim, self.error = clock, kim, error
        self.events = []

    def request_lines(self, path, config, consumer=None):
        """Request one line, driven to its output value at once."""
        if self.error is not None:
            raise self.error
        ((line, settings),) = config.items()
        self.events.append(
            (
                "request",
                path,
                line,
                consumer,
                settings.direction,
                settings.drive,
                self.clock.now,
            )
        )
        self.level(line, settings.output_value)
        return Request(self, line)

    def level(self, line, value):
        """A line's new level, on the board if there is one."""
        self.events.append(("level", line, value, self.clock.now))
        if self.kim is None:
            return
        if line == kimreset.RST_LINE and value == Value.ACTIVE:
            self.kim.reset()
        if line == kimreset.NMI_LINE and value == Value.INACTIVE:
            self.kim.nmi()


class Request:
    """A held line request."""

    def __init__(self, gpio, line):
        self.gpio, self.line = gpio, line

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.gpio.events.append(("release", self.line, self.gpio.clock.now))

    def set_value(self, line, value):
        """Drive a requested line."""
        assert line == self.line
        self.gpio.level(line, value)


@pytest.fixture(name="clock")
def clock_fixture(monkeypatch):
    """kimreset's sleeps on a fake clock."""
    clock = Clock()
    monkeypatch.setattr(kimreset, "time", clock)
    return clock


def wire(monkeypatch, gpio):
    """Put gpio at the gpiod boundary."""
    monkeypatch.setattr(kimreset.gpiod, "request_lines", gpio.request_lines)
    return gpio


def test_chip_is_the_modules_own(sysfs, port):
    assert kimreset.find_chip(port) == "/dev/gpiochip3"
    assert kimreset.find_chip("/dev/ttyUSB0", str(sysfs)) == "/dev/gpiochip3"


def test_no_chip_on_the_module_is_not_borrowed_from_the_hub(tmp_path, port):
    root = make_sysfs(tmp_path / "sys", chip=False, hub_chip=True)
    with pytest.raises(kimreset.ResetUnavailable, match="no gpiochip on ttyUSB0"):
        kimreset.find_chip(port, str(root))


def test_not_a_serial_device(sysfs):
    with pytest.raises(kimreset.ResetUnavailable, match="not a serial device"):
        kimreset.find_chip("/dev/ttyACM0", str(sysfs))


@pytest.mark.parametrize(
    "pulse, line", [(kimreset.reset_kim, 2), (kimreset.nmi_kim, 3)]
)
@pytest.mark.usefixtures("sysfs")
def test_pulse_holds_the_line_low_then_releases_it(
    monkeypatch, port, clock, pulse, line
):
    gpio = wire(monkeypatch, Gpio(clock))
    assert pulse(port) == "/dev/gpiochip3"
    assert gpio.events == [
        (
            "request",
            "/dev/gpiochip3",
            line,
            "kimdos",
            Direction.OUTPUT,
            Drive.OPEN_DRAIN,
            0.0,
        ),
        ("level", line, Value.INACTIVE, 0.0),
        ("level", line, Value.ACTIVE, kimreset.PULSE),
        ("release", line, kimreset.PULSE),
    ]


@pytest.mark.usefixtures("sysfs")
def test_a_refused_request_is_unavailable(monkeypatch, port, clock):
    wire(monkeypatch, Gpio(clock, error=PermissionError(13, "Permission denied")))
    with pytest.raises(kimreset.ResetUnavailable, match="line 2: Permission denied"):
        kimreset.reset_kim(port)


def kim_rig(image):
    """A board serving remote mode, and a monitor check: the machine has
    taken RST to the monitor's entry."""
    kim, link, remote = bench.remote_rig(image, 38400)
    assert remote.connect()["rate"] == 16

    def at_monitor():
        link.run(0.01)
        return link.reason == RESET

    return kim, link, at_monitor


def install_args(port, *extra):
    """Parsed ``kimdos remote --install`` arguments."""
    return build_parser().parse_args(["remote", "--port", port, "--install", *extra])


def never():
    """A prompt that must not be needed."""
    raise AssertionError("prompted for RS")


@pytest.mark.usefixtures("sysfs")
def test_install_resets_the_board_to_the_monitor(
    image, monkeypatch, port, clock, capsys
):
    kim, _, at_monitor = kim_rig(image)
    wire(monkeypatch, Gpio(clock, kim))
    assert not at_monitor()
    assert reach_monitor(install_args(port, "ls"), at_monitor, prompt=never)
    assert "KIM-1 reset through /dev/gpiochip3" in capsys.readouterr().err


def manual(kim, asked):
    """A prompt answered by pressing RS."""

    def press():
        asked.append(True)
        kim.reset()

    return press


def fallback(image, monkeypatch, clock, port, *argv, gpio=None):
    """reach_monitor's result, whether RS was asked for and the board's state."""
    kim, _, at_monitor = kim_rig(image)
    gpio = Gpio(clock) if gpio is None else gpio
    wire(monkeypatch, gpio)
    asked = []
    done = reach_monitor(install_args(port, *argv), at_monitor, manual(kim, asked))
    return done, asked, at_monitor(), gpio


def test_install_without_a_chip_asks_for_rs(image, monkeypatch, tmp_path, port, clock):
    root = make_sysfs(tmp_path / "sys", chip=False)
    monkeypatch.setattr(kimreset, "SYSFS", str(root))
    done, asked, there, gpio = fallback(image, monkeypatch, clock, port, "ls")
    assert (done, asked, there, gpio.events) == (False, [True], True, [])


@pytest.mark.usefixtures("sysfs")
def test_install_after_a_failed_request_asks_for_rs(
    image, monkeypatch, port, clock, capsys
):
    gpio = Gpio(clock, error=OSError(16, "Device or resource busy"))
    done, asked, there, _ = fallback(image, monkeypatch, clock, port, "ls", gpio=gpio)
    assert (done, asked, there) == (False, [True], True)
    assert "busy" in capsys.readouterr().err


@pytest.mark.usefixtures("sysfs")
def test_install_with_no_answer_after_the_pulse_asks_for_rs(
    image, monkeypatch, port, clock, capsys
):
    done, asked, there, gpio = fallback(image, monkeypatch, clock, port, "ls")
    assert (done, asked, there) == (False, [True], True)
    assert [e[0] for e in gpio.events] == ["request", "level", "level", "release"]
    assert "no answer from the monitor" in capsys.readouterr().err


@pytest.mark.usefixtures("sysfs")
def test_no_auto_reset_goes_straight_to_the_prompt(image, monkeypatch, port, clock):
    done, asked, there, gpio = fallback(
        image, monkeypatch, clock, port, "--no-auto-reset", "ls"
    )
    assert (done, asked, there, gpio.events) == (False, [True], True, [])


def run_op(port, op, **kw):
    """control_op's output for ``kimdos remote op``."""
    out = io.StringIO()
    args = build_parser().parse_args(["remote", "--port", port, op])
    control_op(args, out, **kw)
    return out.getvalue()


@pytest.mark.usefixtures("sysfs")
def test_reset_and_nmi_subcommands_reach_the_board(
    image, monkeypatch, port, clock, capsys
):
    kim, link, _ = kim_rig(image)
    wire(monkeypatch, Gpio(clock, kim))
    assert run_op(port, "nmi") == "KIM-1 NMI: /dev/gpiochip3 line 3 low for 50 ms\n"
    link.run(0.01)
    assert link.reason == NMI
    link.reason = None
    cmd_remote(build_parser().parse_args(["remote", "--port", port, "reset"]))
    assert capsys.readouterr().out == "KIM-1 RST: /dev/gpiochip3 line 2 low for 50 ms\n"
    link.run(0.01)
    assert link.reason == RESET


def test_subcommands_say_why_they_cannot(monkeypatch, tmp_path, port, clock):
    root = make_sysfs(tmp_path / "sys", chip=False)
    monkeypatch.setattr(kimreset, "SYSFS", str(root))
    wire(monkeypatch, Gpio(clock))
    with pytest.raises(SystemExit, match="cannot nmi: no gpiochip on ttyUSB0"):
        cmd_remote(build_parser().parse_args(["remote", "--port", port, "nmi"]))


class Lines:
    """ModemLines on a fake clock, recording each setting."""

    def __init__(self, clock, bits=DTR | RTS):
        self.clock, self.bits = clock, bits
        self.sets = []

    def get(self):
        """The modem control bits."""
        return self.bits

    def set(self, bits):
        """Set the modem control bits at once."""
        self.bits = bits
        self.sets.append((self.clock.now, bits))


def test_drive_reset_subcommand(port, clock):
    lines = Lines(clock)
    opened = []

    def opener(dev, baud):
        opened.append((dev, baud))
        return contextlib.nullcontext(lines)

    got = run_op(port, "drive-reset", lines=opener)
    assert got == "drive reset: DTR without RTS for 100 ms on %s\n" % port
    assert opened == [(port, 1200)]
    assert lines.sets == [(0.0, DTR), (kimreset.DRIVE_PULSE, DTR | RTS)]


def pins(bits):
    """DTR and RTS pin levels, low asserted."""
    return int(not bits & DTR), int(not bits & RTS)


def session(clock, reset):
    """Decode steps for a port opened, optionally reset_drive, then closed:
    cp210x asserts both lines in one request on open, and kimtape's port
    leaves them on close."""
    steps = [(0.05, 1, 1, aw.V3), (0.05, 0, 0, aw.V3)]
    lines = Lines(clock)
    if reset:
        kimreset.reset_drive(lines)
    times = [t for t, _ in lines.sets] + [clock.now + 0.05]
    for (start, bits), end in zip(lines.sets, times[1:]):
        steps.append((end - start, *pins(bits), aw.V3))
    steps.append((0.05, 0, 0, aw.V3))
    return steps, lines


def test_drive_reset_holds_dtr_alone_past_the_decode(clock):
    dt = 2e-4
    steps, lines = session(clock, True)
    assert [pins(b) for _, b in lines.sets] == [(0, 1), (0, 0)]
    trace = aw.decode_trace(steps, dt)
    low = [k * dt for k, v in enumerate(trace) if v < netsim.TTL_VIL]
    alone = sum(s for s, d, r, _ in steps if (d, r) == (0, 1))
    start = sum(s for s, *_ in steps[:2])
    delay = low[0] - start
    assert 0.02 < delay < kimreset.DRIVE_PULSE / 2
    assert alone >= 2 * delay
    assert low[-1] - low[0] > kimreset.DRIVE_PULSE - delay
    assert trace[-1] > netsim.TTL_VIH


def test_open_and_close_do_not_reset_the_drive(clock):
    steps, lines = session(clock, False)
    assert not lines.sets
    assert min(aw.decode_trace(steps)) > netsim.TTL_VIH


def test_modem_lines_set_both_in_one_call(monkeypatch):
    calls = []

    def ioctl(fd, request, arg):
        calls.append((fd, request, arg))
        return struct.pack("i", DTR | RTS)

    monkeypatch.setattr(kimreset.fcntl, "ioctl", ioctl)
    lines = kimreset.ModemLines(5)
    assert lines.get() == DTR | RTS
    lines.set(DTR)
    assert [c[1] for c in calls] == [termios.TIOCMGET, termios.TIOCMSET]
    assert calls[1][2] == struct.pack("i", DTR)


def test_port_lines_opens_and_closes_through_kimtape():
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    os.close(slave)
    try:
        with kimreset.port_lines(name) as lines:
            fd = lines.fd
            assert not termios.tcgetattr(fd)[2] & (termios.HUPCL | termios.CRTSCTS)
        with pytest.raises(OSError):
            os.fstat(fd)
    finally:
        os.close(master)


def test_ask_waits_for_enter():
    out = io.StringIO()
    kimreset.ask(stream=out, stdin=io.StringIO("\n"))
    assert out.getvalue() == "Press RS on the KIM-1, then Enter\n"
