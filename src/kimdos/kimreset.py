"""Reset the KIM-1 and its drive through the adapter's serial module.

GPIO2 low asserts the PAL-II's RST, GPIO3 low its NMI, and DTR asserted with
RTS not the drive's IEC RESET (docs/pcb.md, Serial control).  The cp210x
gpiochip is found from the serial port's sysfs entry.
"""

import contextlib
import fcntl
import os
import re
import struct
import sys
import termios
import time

import gpiod
from gpiod.line import Direction, Drive, Value

SYSFS = "/sys"
DEV = "/dev"
RST_LINE, NMI_LINE = 2, 3
PULSE = 0.05
DRIVE_PULSE = 0.1
CHIP = re.compile(r"^gpiochip\d+$")
PROMPT = "Press RS on the KIM-1, then Enter"


class ResetUnavailable(Exception):
    """The adapter cannot pulse the line: no gpiochip, or the request failed."""


def tty_name(port):
    """The kernel's name for a serial port given by path or symlink."""
    return os.path.basename(os.path.realpath(port))


def find_chip(port, sysfs=None):
    """The gpiochip device of the USB serial module behind port.

    Walks up from the tty's device to the USB device (the first directory with
    an ``idVendor``), so a chip on another device on the same hub is never used.
    """
    sysfs = SYSFS if sysfs is None else sysfs
    tty = tty_name(port)
    link = os.path.join(sysfs, "class", "tty", tty, "device")
    if not os.path.exists(link):
        raise ResetUnavailable("%s is not a serial device in %s" % (port, sysfs))
    here = os.path.realpath(link)
    while here != os.path.dirname(here):
        chips = sorted(name for name in os.listdir(here) if CHIP.match(name))
        if chips:
            return os.path.join(DEV, chips[0])
        if os.path.exists(os.path.join(here, "idVendor")):
            break
        here = os.path.dirname(here)
    raise ResetUnavailable(
        "no gpiochip on %s's USB device (needs a CP2102N with GPIO2/GPIO3 as "
        "GPIOs; a CH340 has none)" % tty
    )


def pulse(chip, line, hold=PULSE):
    """Pull an open-drain line low for hold seconds, then release it."""
    settings = gpiod.LineSettings(
        direction=Direction.OUTPUT,
        drive=Drive.OPEN_DRAIN,
        output_value=Value.INACTIVE,
    )
    try:
        with gpiod.request_lines(
            chip, consumer="kimdos", config={line: settings}
        ) as request:
            time.sleep(hold)
            request.set_value(line, Value.ACTIVE)
    except OSError as err:
        raise ResetUnavailable(
            "%s line %d: %s" % (chip, line, err.strerror or err)
        ) from None


def reset_kim(port, hold=PULSE, sysfs=None):
    """Pulse the KIM-1's RST through GPIO2; the chip used."""
    chip = find_chip(port, sysfs)
    pulse(chip, RST_LINE, hold)
    return chip


def nmi_kim(port, hold=PULSE, sysfs=None):
    """Pulse the KIM-1's NMI through GPIO3; the chip used."""
    chip = find_chip(port, sysfs)
    pulse(chip, NMI_LINE, hold)
    return chip


class ModemLines:
    """DTR and RTS of an open serial port, set together in one TIOCMSET."""

    def __init__(self, fd):
        self.fd = fd

    def get(self):
        """The modem control bits."""
        raw = fcntl.ioctl(self.fd, termios.TIOCMGET, struct.pack("i", 0))
        return struct.unpack("i", raw)[0]

    def set(self, bits):
        """Set the modem control bits at once."""
        fcntl.ioctl(self.fd, termios.TIOCMSET, struct.pack("i", bits))


@contextlib.contextmanager
def port_lines(port, baud=1200):
    """ModemLines on port opened by kimtape: CLOCAL, no hardware flow control,
    no HUPCL, so opening asserts DTR and RTS together and closing leaves them."""
    from kimtape import Port  # pylint: disable=import-outside-toplevel

    opened = Port(port, baud)
    try:
        yield ModemLines(opened.fd)
    finally:
        opened.close()


def reset_drive(lines, hold=DRIVE_PULSE):
    """Reset the drive: DTR asserted with RTS not for hold seconds, then both
    asserted.  Each change is one TIOCMSET, so DTR is alone only on purpose."""
    both = lines.get() | termios.TIOCM_DTR | termios.TIOCM_RTS
    lines.set(both & ~termios.TIOCM_RTS)
    time.sleep(hold)
    lines.set(both)


def ask(prompt=PROMPT, stream=None, stdin=None):
    """Ask for RS by hand and wait for Enter."""
    stream = sys.stderr if stream is None else stream
    stream.write(prompt + "\n")
    stream.flush()
    (sys.stdin if stdin is None else stdin).readline()


def to_monitor(port, at_monitor, auto=True, prompt=ask, log=None):
    """Bring the KIM-1 to its monitor: pulse RST and check that the monitor
    answers, else prompt for RS.  True if the pulse did it."""
    log = sys.stderr if log is None else log
    if auto:
        try:
            chip = reset_kim(port)
        except ResetUnavailable as err:
            log.write("kimdos: no automatic reset: %s\n" % err)
        else:
            if at_monitor():
                log.write("kimdos: KIM-1 reset through %s\n" % chip)
                return True
            log.write("kimdos: no answer from the monitor after the reset pulse\n")
    prompt()
    return False
