"""Client for KIMDOS remote mode: framed requests over a fastlink byte link.

Frames, both ways: length n, then n bytes of type, sequence number, payload
and CRC-16/XMODEM, high byte first.  docs/remote.md has the protocol.  The
link is kimtape's ``fastlink.Link`` on a board, or kimulator's ``SimLink``.
"""

import binascii
import contextlib

from tqdm import tqdm

INFO, OPEN, READ, WRITE, CLOSE, DOS, QUIT = b"IORWCDQ"
NAK, UNKNOWN = ord("N"), ord("?")
FILL = b"\xff" * 256  # completes any partial frame, which then fails its CRC
ST_RTO, ST_EOI, ST_DNP = 0x02, 0x40, 0x80
LOAD_SA, SAVE_SA = 0, 1


class RemoteError(Exception):
    """The board did not answer, or not sensibly."""


class DosError(RemoteError):
    """The drive reported an error: ``code`` and ``text`` from its status."""

    def __init__(self, code, text):
        super().__init__(text if code != 0xFF else "DEVICE NOT PRESENT")
        self.code, self.text = code, text


def crc(data):
    """CRC-16/XMODEM."""
    return binascii.crc_hqx(data, 0)


def frame(kind, seq, payload=b""):
    """One frame: length, type, sequence, payload, CRC high byte first."""
    body = bytes([len(payload) + 4, kind, seq & 0xFF]) + bytes(payload)
    return body + crc(body).to_bytes(2, "big")


def petscii(name):
    """A file name or command as the drive takes it."""
    return name.upper().encode("ascii") if isinstance(name, str) else bytes(name)


def listing(raw):
    """(number, text) lines of a directory read as a BASIC program."""
    lines, pos = [], 2
    while pos + 4 <= len(raw) and raw[pos : pos + 2] != b"\0\0":
        number = int.from_bytes(raw[pos + 2 : pos + 4], "little")
        end = raw.index(b"\0", pos + 4)
        lines.append((number, raw[pos + 4 : end].decode("latin-1")))
        pos = end + 1
    return lines


class Remote:  # pylint: disable=too-many-instance-attributes
    """Requests to KIMDOS in remote mode over ``link``.

    timeout: seconds to wait for a reply; ``command_timeout`` for DOS commands,
    which a drive may take long over.  retries: attempts per request.
    """

    def __init__(self, link, timeout=3.0, retries=6, progress=True):
        self.link, self.timeout, self.retries = link, timeout, retries
        self.command_timeout = 60.0
        self.progress = progress
        self.seq = 0
        self.maxdata = 0
        self.errors = 0

    def _reply(self, kind, timeout):
        """The reply frame's (type, payload), or None if none came whole."""
        head = self.link.recv(1, timeout)
        if not head:
            return None
        body = self.link.recv(head[0], (head[0] + 4) * self.link.char_time + 0.5)
        raw = head + body
        if len(raw) < 5 or crc(raw):
            return None
        if raw[1] == NAK:
            return NAK, b""
        if raw[2] != self.seq or raw[1] not in (kind, UNKNOWN):
            return None
        return raw[1], raw[3:-2]

    def request(self, kind, payload=b"", timeout=None):
        """Send one request and return its reply's payload."""
        self.seq = (self.seq + 1) & 0xFF
        out = frame(kind, self.seq, payload)
        timeout = self.timeout if timeout is None else timeout
        for _ in range(self.retries):
            got = self._reply(kind, timeout) if self.link.send(out) else None
            if got is not None and got[0] == kind:
                return got[1]
            if got is not None and got[0] == UNKNOWN:
                raise RemoteError("the board does not know request %r" % chr(kind))
            self.errors += 1
            if got is None:
                self.link.discard()
                self.link.send(FILL)
                self._reply(NAK, 4 * len(FILL) * self.link.char_time + 0.5)
                self.link.discard()
        raise RemoteError("no answer to %r after %d tries" % (chr(kind), self.retries))

    def info(self, device=None, jiffy=None):
        """The server's version, frame size, rate code, device and JiffyDOS
        setting; with device and jiffy, set those first."""
        payload = b"" if device is None else bytes([device, int(bool(jiffy))])
        got = self.request(INFO, payload)
        self.maxdata = got[1]
        keys = ("version", "maxdata", "rate", "device", "jiffy")
        return dict(zip(keys, got))

    def connect(self):
        """Ask for info until the server answers; return it."""
        self.link.discard()
        return self.info()

    def status(self, command=b""):
        """The drive's status number and line, after a DOS command if given."""
        got = self.request(DOS, petscii(command), self.command_timeout)
        return got[0], got[1:].decode("latin-1")

    def command(self, text):
        """Send a DOS command; raise DosError if it fails."""
        code, msg = self.status(text)
        if code >= 20:
            raise DosError(code, msg)
        return code, msg

    def open(self, sa, name):
        """OPEN a channel; returns the bus status byte."""
        st = self.request(OPEN, bytes([sa]) + petscii(name))[0]
        if st & ST_DNP:
            raise DosError(0xFF, "DEVICE NOT PRESENT")
        return st

    def close(self, sa):
        """CLOSE a channel; returns the bus status byte."""
        return self.request(CLOSE, bytes([sa]))[0]

    def read(self, sa, count=None):
        """(status, data): up to a frame of data from an open channel."""
        count = (self.maxdata or 248) if count is None else count
        got = self.request(READ, bytes([sa, count]))
        return got[0], got[1:]

    def write(self, sa, data):
        """Write one frame's worth of data to an open channel; the bus status."""
        return self.request(WRITE, bytes([sa]) + bytes(data))[0]

    def _bar(self, name, total):
        return tqdm(
            total=total,
            desc=name,
            unit="B",
            unit_scale=True,
            disable=not self.progress,
            leave=False,
        )

    def _drain(self, sa, meter=None):
        """Read a channel to its end."""
        data = bytearray()
        while True:
            st, chunk = self.read(sa)
            data += chunk
            if meter is not None:
                meter.update(len(chunk))
            if st & (ST_EOI | ST_RTO) or not chunk:
                return bytes(data)

    def directory(self, pattern=""):
        """The directory as (number, text) lines, header and free blocks too."""
        self.open(LOAD_SA, b"$" + petscii(pattern))
        try:
            raw = self._drain(LOAD_SA)
        finally:
            self.close(LOAD_SA)
        if not raw:
            raise DosError(*self.status())
        return listing(raw)

    def get(self, name):
        """A file's contents, its load address first as on disk."""
        self.open(LOAD_SA, petscii(name))
        with contextlib.closing(self._bar(name, None)) as meter:
            try:
                data = self._drain(LOAD_SA, meter)
            finally:
                self.close(LOAD_SA)
        if not data:
            raise DosError(*self.status())
        return data

    def put(self, name, data, replace=False):
        """Save data, load address first, as a PRG file; @0: with replace."""
        self.open(SAVE_SA, (b"@0:" if replace else b"") + petscii(name))
        code, msg = self.status()
        if code >= 20:
            self.close(SAVE_SA)
            raise DosError(code, msg)
        size = self.maxdata or 248
        with contextlib.closing(self._bar(name, len(data))) as meter:
            for off in range(0, len(data), size):
                self.write(SAVE_SA, data[off : off + size])
                meter.update(len(data[off : off + size]))
        self.close(SAVE_SA)
        code, msg = self.status()
        if code >= 20:
            raise DosError(code, msg)

    def delete(self, name):
        """Scratch files matching name; returns how many."""
        code, msg = self.command(b"S0:" + petscii(name))
        return int(msg.split(",")[2]) if code == 1 else 0

    def quit(self):
        """Leave remote mode for the shell."""
        self.request(QUIT)
