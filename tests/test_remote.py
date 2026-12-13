"""Remote mode: the 6502 server against the client over simulated bit-level
serial, with the drive model on the serial bus."""

import random

import pytest
from kimtape import fastlink
from kimulator.link import SimLink, attach
from kimulator.sim import MONITOR, Kim

from kimdos import bench
from kimdos.build import build
from kimdos.cli import build_parser, cmd_remote
from kimdos.remote import FILL, DosError, Remote, RemoteError, frame, listing

PRG = b"\x00\x20" + bytes(random.Random(7).randrange(256) for _ in range(600))


def rig(image, rate=38400, files=None, **kw):
    """A served board with one file on its drive, connected."""
    kim, link, remote = bench.remote_rig(
        image, rate, {b"OLD": PRG} if files is None else files, **kw
    )
    remote.connect()
    return kim, link, remote


@pytest.mark.parametrize("rate", fastlink.RATES)
@pytest.mark.parametrize("jiffy", [False, True])
def test_put_then_get_is_byte_identical(image, rate, jiffy):
    kim, _, remote = rig(image, rate, jiffy=jiffy)
    assert remote.info()["rate"] == fastlink.code(rate)
    remote.put("NEW", PRG[::-1])
    assert kim.drive.files[b"NEW"] == PRG[::-1]
    assert remote.get("NEW") == PRG[::-1]
    assert remote.get("OLD") == PRG
    assert remote.errors == 0 and not kim.drive.errors


def test_directory(image):
    _, _, remote = rig(image, files={b"OLD": PRG, b"OTHER": b"\x01\x08x"})
    lines = remote.directory()
    assert lines[0][1].endswith('"KIMDOS          " KD 2A')
    assert [t.split('"')[1] for _, t in lines[1:-1]] == ["OLD", "OTHER"]
    assert lines[-1][1] == "BLOCKS FREE."
    assert [t.split('"')[1] for _, t in remote.directory("OT*")[1:-1]] == ["OTHER"]


def test_missing_file_and_existing_file(image):
    kim, _, remote = rig(image)
    with pytest.raises(DosError) as err:
        remote.get("NOPE")
    assert err.value.code == 62 and str(err.value) == "62,FILE NOT FOUND,00,00"
    with pytest.raises(DosError) as err:
        remote.put("OLD", b"\x00\x20x")
    assert err.value.code == 63
    assert kim.drive.files[b"OLD"] == PRG
    remote.put("OLD", b"\x00\x20x", replace=True)
    assert kim.drive.files[b"OLD"] == b"\x00\x20x"


def test_commands_and_status(image):
    kim, _, remote = rig(image, files={b"A1": b"..", b"A2": b"..", b"B": b".."})
    assert remote.delete("A*") == 2 and list(kim.drive.files) == [b"B"]
    assert remote.status() == (0, "00, OK,00,00")
    with pytest.raises(DosError) as err:
        remote.command("XYZZY")
    assert err.value.code == 31
    assert remote.command("R0:C=B") == (0, "00, OK,00,00")
    assert list(kim.drive.files) == [b"C"]


def test_no_drive(image):
    _, _, remote = rig(image, present=False)
    with pytest.raises(DosError, match="DEVICE NOT PRESENT"):
        remote.get("OLD")
    assert remote.status()[0] == 0xFF


def test_device_and_jiffy_settings(image):
    _, _, remote = rig(image)
    assert remote.info(9, False)["device"] == 9
    with pytest.raises(DosError):
        remote.directory()
    info = remote.info(8, True)
    assert info["device"] == 8 and info["jiffy"] == 1
    assert info["version"] == 1 and info["maxdata"] == 248


def garble_a_write(link, _, seen):
    """The first W request arrives with a bit flipped: the board NAKs it."""
    send = link.send

    def fault(data):
        if not seen and data[1:2] == b"W":
            seen.append(data)
            data = data[:3] + bytes([data[3] ^ 0x40]) + data[4:]
        return send(data)

    link.send = fault


def lose_a_reply(link, remote, seen):
    """The reply to the first W is lost: the board sends it again, once."""
    recv = link.recv

    def fault(count, timeout):
        got = recv(count, timeout)
        if count == 1 and not seen and remote.seq == 4:
            seen.append(got + recv(255, 0.05))
            return b""
        return got

    link.recv = fault


def lose_a_byte(link, remote, seen):
    """A byte of the first W never arrives: the host fills the frame out."""
    send = link.send
    remote.timeout = 0.5

    def fault(data):
        if not seen and data[1:2] == b"W":
            seen.append(data)
            link.tty.uart.send(data[:50] + data[51:], link.kim.cycles)
            return True
        return send(data)

    link.send = fault


@pytest.mark.parametrize("fault", [garble_a_write, lose_a_reply, lose_a_byte])
def test_a_damaged_exchange_is_retried_and_done_once(image, fault):
    kim, link, remote = rig(image)
    seen = []
    fault(link, remote, seen)
    remote.put("NEW", PRG)
    assert seen and remote.errors == 1
    assert kim.drive.files[b"NEW"] == PRG
    assert remote.get("NEW") == PRG


def test_a_server_that_never_answers():
    kim = Kim(b"\x4c\x00\x20", 0x2000, tty=attach(38400, 2))
    remote = Remote(SimLink(kim), timeout=0.05, retries=2, progress=False)
    with pytest.raises(RemoteError, match="no answer"):
        remote.connect()
    assert remote.errors == 2


def test_unknown_requests_are_refused(image):
    _, _, remote = rig(image)
    with pytest.raises(RemoteError, match="does not know"):
        remote.request(ord("Z"))
    with pytest.raises(RemoteError, match="does not know"):
        remote.request(ord("R"))


def test_quit_from_the_jump_table_entry_returns_to_the_monitor(image):
    _, link, remote = rig(image)
    remote.quit()
    link.run(0.01)
    assert link.reason == MONITOR


def test_shell_runs_at_the_fast_rate_and_enters_remote_mode(image):
    kim, link, remote = bench.remote_rig(image, 38400, entry="shell")
    assert link.recv(11, 0.5) == b"\r\nKIMDOS\r\n>"
    for char in b"?\r":
        link.send(bytes([char]))
    assert b"R[RATE]      REMOTE MODE" in link.recv(400, 1.0)
    for char in b"R\r":
        link.send(bytes([char]))
    link.discard()
    assert remote.connect()["rate"] == 16
    remote.quit()
    assert link.recv(3, 0.1) == b"\r\n>"
    assert not kim.drive.errors


@pytest.mark.parametrize("rate", [9600, 19200])
def test_shell_at_the_monitor_rate_enters_remote_mode_at_another(image, rate):
    kim = Kim(image.binary, image.org, tty=attach(rate, fastlink.stop_bits(rate)))
    kim.type("R %d\r" % rate)
    remote = Remote(SimLink(kim), progress=False)
    assert remote.connect()["rate"] == fastlink.code(rate)


def test_shell_refuses_a_rate_it_lacks(image):
    kim = Kim(image.binary, image.org, tty=attach(38400, 2))
    kim.type("R 4800\r")
    kim.run(2_000_000)
    assert "?SYNTAX" in kim.output


def test_image_at_0400_leaves_remote_mode_out(tmp_path):
    small = build(0x0400, tmp_path)
    assert "remote" not in small.labels and "c_remote" not in small.labels
    assert small["__BSS_RUN__"] + small["__BSS_SIZE__"] <= 0x1400
    assert small.binary[81:84] == b"\x4c\x4f\x1c"


def test_frames_and_listing():
    raw = frame(ord("I"), 300, b"ab")
    assert raw[:5] == b"\x06I\x2cab" and len(raw) == 7
    assert listing(b"\x01\x04\x01\x01\x0a\x00HI\x00\x00\x00") == [(10, "HI")]
    assert len(FILL) == 256


def test_cli_remote(image, tmp_path, monkeypatch, capsys):
    _, _, remote = rig(image)
    src = tmp_path / "game.prg"
    src.write_bytes(PRG[::-1])
    monkeypatch.chdir(tmp_path)

    def run(*argv):
        args = build_parser().parse_args(["remote", "--port", "x", *argv])
        cmd_remote(args, opener=lambda _: remote)
        return capsys.readouterr().out

    assert "GAME: 602 bytes" in run("put", str(src))
    assert "copy.prg: 602 bytes" in run("get", "GAME", "copy.prg")
    assert (tmp_path / "copy.prg").read_bytes() == PRG[::-1]
    assert "old.prg: 602 bytes" in run("get", "OLD")
    assert '"GAME"' in run("ls")
    assert run("status") == "00, OK,00,00\n"
    assert "1 files scratched" in run("rm", "GAME")
    assert run("cmd", "XYZZY").startswith("31,SYNTAX ERROR")
    assert "rate=16" in run("info")
    with pytest.raises(SystemExit, match="62,FILE NOT FOUND"):
        run("get", "GAME")
    run("quit")


def test_cli_remote_without_a_drive(image, capsys):
    _, _, remote = rig(image, present=False)
    args = build_parser().parse_args(["remote", "--port", "x", "status"])
    cmd_remote(args, opener=lambda _: remote)
    assert capsys.readouterr().out == "?DEVICE NOT PRESENT\n"
