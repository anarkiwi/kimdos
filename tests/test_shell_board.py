"""Board against a fake KIM-1 monitor on a pty."""

import os
import pty
import termios
import threading

import pytest

from kimdos.board import PROMPT, Board

ORG = 0x2000
BANNER = b"\r\nKIMDOS V1\r\n>"


class FakeMonitor:
    """Echoes what it receives and answers CR as the monitor does; G starts
    the shell, whose banner and prompt follow once release is set."""

    def __init__(self):
        self.fd, self.slave = pty.openpty()
        for fd in (self.fd, self.slave):
            attrs = termios.tcgetattr(fd)
            attrs[0] = attrs[1] = attrs[3] = 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
        self.dev = os.ttyname(self.slave)
        self.typed = bytearray()
        self.release = threading.Event()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        """The monitor's command loop, until the line closes."""
        while True:
            try:
                ch = os.read(self.fd, 1)
            except OSError:
                return
            if not ch:
                return
            self.typed += ch
            os.write(self.fd, ch)
            if ch == b"\r":
                os.write(self.fd, b"\r\nKIM\r\n")
            elif ch == b"G":
                self.release.wait()
                os.write(self.fd, BANNER)

    def close(self):
        """Release a waiting G and close both ends."""
        self.release.set()
        os.close(self.fd)
        os.close(self.slave)


@pytest.fixture(name="kim")
def fixture_kim():
    """A fake monitor and a Board on it."""
    fake = FakeMonitor()
    board = Board(fake.dev, 115200)
    yield fake, board
    board.close()
    fake.close()


def test_go_returns_before_the_prompt(kim):
    fake, board = kim
    board.port.rx += b"stale"
    board.go(ORG)
    assert not fake.release.is_set()
    assert PROMPT not in board.port.rx and b"stale" not in board.port.rx
    fake.release.set()
    out = board.wait_prompt(5)
    assert out.endswith(b"\r\nKIMDOS V1") and b"stale" not in out
    assert bytes(fake.typed).endswith(b"\r%04X G" % ORG)
    assert not board.port.rx


def test_start_waits_for_the_prompt(kim):
    fake, board = kim
    fake.release.set()
    board.start(ORG)
    assert bytes(fake.typed).endswith(b"%04X G" % ORG)
    assert PROMPT not in board.port.rx
    with pytest.raises(TimeoutError):
        board.wait_prompt(0.3)
