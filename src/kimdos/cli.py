"""kimdos: build, simulate and drive the KIMDOS shell."""

import argparse
import sys
from pathlib import Path

from kimulator.iec import Drive
from kimulator.sim import INPUT, Kim

from . import bench, kimreset
from .build import build, packaged
from .remote import RemoteError


def hexaddr(text):
    """Parse a hex address argument."""
    return int(text, 16)


def read_dir(path):
    """Files of a host directory as a drive's {PETSCII name: contents}."""
    return {
        p.stem.upper().encode(): p.read_bytes()
        for p in sorted(Path(path).glob("*.prg"))
    }


def write_dir(path, files):
    """Store a drive's files back to a host directory as .prg files."""
    for name, data in files.items():
        (Path(path) / (name.decode("latin-1").lower() + ".prg")).write_bytes(data)


def cmd_build(args):
    """Assemble and link, and print the tape image path."""
    image = build(args.org)
    print(image.ptp)


def cmd_sim(args, stdin=sys.stdin, stdout=sys.stdout):
    """Run the shell interactively on a simulated board and drive."""
    image = build(args.org)
    files = read_dir(args.dir) if args.dir else {}
    drive = Drive(files=files, jiffy=None if args.no_jiffy else bench.TIMINGS["lpc"])
    kim = Kim(image.binary, image.org, drives=drive)
    kim.mpu.pc = image.org
    shown = 0
    while True:
        reason = kim.run(1_000_000_000)
        stdout.write(kim.output[shown:])
        stdout.flush()
        shown = len(kim.output)
        line = stdin.readline() if reason == INPUT else ""
        if not line:
            break
        kim.type(line.rstrip("\n") + "\r")
    if args.dir:
        write_dir(args.dir, kim.drive.files)


def cmd_bench(args):
    """Print cycles per byte, standard and JiffyDOS, and Jiffy timing margins;
    with --remote, remote mode's bytes a second at each rate instead."""
    if args.remote:
        print("| Rate | JiffyDOS | Put, B/s | Get, B/s |\n| --- | --- | --- | --- |")
        for rate, jiffy, put, get in bench.remote_report(build(args.org)):
            print(
                "| %d | %s | %.0f | %.0f |" % (rate, "yes" if jiffy else "no", put, get)
            )
        return
    rows, margins = bench.report(build(args.org))
    print("| | Standard | JiffyDOS |\n| --- | --- | --- |")
    for op, std, jif in rows:
        print("| %s | %.0f | %.0f |" % (op, std, jif))
    print("\n| Device timing | Latency, us | Margin, us |\n| --- | --- | --- |")
    for timing, lat, m in margins:
        print("| %s | %d | %.2f |" % (timing, lat, m))


def cmd_board(args):  # pragma: no cover - needs a board on a serial line
    """Send shell commands to a board, installing the image first if asked."""
    from .board import Board  # pylint: disable=import-outside-toplevel

    board = Board(args.port, args.baud, trace=args.trace)
    if args.install:
        reach_monitor(args, lambda: board.mon.await_monitor(MONITOR_WAIT))
        board.install(build(args.org).ptp.read_bytes(), args.org)
    for line in args.commands:
        print(">%s\n%s" % (line, board.command(line, args.timeout)))
    board.close()


def image_at(org):
    """The packaged shell image at org, or one built from this checkout."""
    try:
        return packaged(org)
    except FileNotFoundError:
        return build(org)


MONITOR_WAIT = 2.0
CONTROL_OPS = ("reset", "nmi", "drive-reset")


def reach_monitor(args, at_monitor, prompt=kimreset.ask):
    """Put the KIM-1 at its monitor for --install: reset it through the adapter,
    unless --no-auto-reset, and ask for RS if that cannot be done or checked."""
    return kimreset.to_monitor(
        args.port, at_monitor, auto=not args.no_auto_reset, prompt=prompt
    )


def connect(args):  # pragma: no cover - needs a board on a serial line
    """A Remote on the board at args.port, installing KIMDOS first if asked."""
    # pylint: disable=import-outside-toplevel
    from kimtape import Monitor, Port, fastlink
    from kimtape.bootstrap import Bootstrap

    from .remote import Remote

    if args.install:
        port = Port(args.port, args.monitor_baud, trace=args.trace)
        mon = Monitor(port, log=sys.stderr)
        reach_monitor(args, lambda: mon.await_monitor(MONITOR_WAIT))
        mon.sync()
        image = image_at(args.org)
        if "remote" not in image.labels:
            raise SystemExit("kimdos: the image at $%04X has no remote mode" % args.org)
        rates = [r for r in reversed(fastlink.RATES) if r <= args.baud]
        loader = Bootstrap(mon, rates, handoff=True)
        mem = dict(zip(range(image.org, image.org + len(image.binary)), image.binary))
        if not loader.load(mem, go=image["rentry"]) or not loader.rate:
            raise SystemExit("kimdos: the fast loader did not take the image")
        rate = loader.rate
    else:
        port = Port(args.port, args.baud, trace=args.trace)
        rate = args.baud
    remote = Remote(fastlink.Link(port, rate), progress=not args.quiet)
    try:
        remote.connect()
    except RemoteError:
        remote.link.send(b"R\r")
        remote.connect()
    return remote


def remote_op(remote, args, out=None):
    """Carry out one remote subcommand on a connected Remote."""
    out = sys.stdout if out is None else out
    op = args.op
    if op == "ls":
        for number, text in remote.directory(args.pattern or ""):
            out.write("%d %s\n" % (number, text.replace("\x12", "")))
    elif op == "get":
        data = remote.get(args.name)
        local = Path(args.file or args.name.lower() + ".prg")
        local.write_bytes(data)
        out.write("%s: %d bytes\n" % (local, len(data)))
    elif op == "put":
        data = Path(args.file).read_bytes()
        name = args.name or Path(args.file).stem.upper()
        remote.put(name, data, replace=args.replace)
        out.write("%s: %d bytes\n" % (name, len(data)))
    elif op == "rm":
        out.write("%d files scratched\n" % remote.delete(args.name))
    elif op in ("status", "cmd"):
        code, text = remote.status(args.text if op == "cmd" else "")
        out.write(text + "\n" if code != 0xFF else "?DEVICE NOT PRESENT\n")
    elif op == "info":
        out.write(" ".join("%s=%d" % kv for kv in remote.info().items()) + "\n")
    elif op == "quit":
        remote.quit()


def control_op(args, out=None, lines=kimreset.port_lines):
    """Pulse the KIM-1's RST or NMI, or reset the drive, through the adapter."""
    out = sys.stdout if out is None else out
    try:
        if args.op == "drive-reset":
            with lines(args.port, args.monitor_baud) as modem:
                kimreset.reset_drive(modem)
            out.write(
                "drive reset: DTR without RTS for %d ms on %s\n"
                % (kimreset.DRIVE_PULSE * 1000, args.port)
            )
            return
        pulse, name, line = {
            "reset": (kimreset.reset_kim, "RST", kimreset.RST_LINE),
            "nmi": (kimreset.nmi_kim, "NMI", kimreset.NMI_LINE),
        }[args.op]
        chip = pulse(args.port)
        out.write(
            "KIM-1 %s: %s line %d low for %d ms\n"
            % (name, chip, line, kimreset.PULSE * 1000)
        )
    except kimreset.ResetUnavailable as err:
        raise SystemExit("kimdos: cannot %s: %s" % (args.op, err)) from None


def cmd_remote(args, opener=connect):
    """Files on the board's drive through KIMDOS remote mode."""
    if args.op in CONTROL_OPS:
        control_op(args)
        return
    remote = opener(args)
    try:
        remote_op(remote, args)
    except RemoteError as err:
        raise SystemExit("kimdos: %s" % err) from None


def build_parser():
    """Command line parser."""
    parser = argparse.ArgumentParser(prog="kimdos", description=__doc__)
    parser.add_argument("--org", type=hexaddr, default=0x2000, help="load address")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="assemble and link the image").set_defaults(
        func=cmd_build
    )
    sim = sub.add_parser("sim", help="run the shell on a simulated KIM-1")
    sim.add_argument("--dir", help="host directory of .prg files to serve")
    sim.add_argument("--no-jiffy", action="store_true", help="a drive without JiffyDOS")
    sim.set_defaults(func=cmd_sim)
    bench_parser = sub.add_parser(
        "bench", help="simulated throughput and JiffyDOS timing margins"
    )
    bench_parser.add_argument(
        "--remote", action="store_true", help="remote mode's throughput instead"
    )
    bench_parser.set_defaults(func=cmd_bench)
    board = sub.add_parser("board", help="run shell commands on a board")
    board.add_argument("--port", required=True)
    board.add_argument("--baud", type=int, default=1200)
    board.add_argument("--install", action="store_true", help="load the image first")
    _no_auto_reset(board)
    board.add_argument("--timeout", type=float, default=120)
    board.add_argument("--trace", action="store_true")
    board.add_argument("commands", nargs="*")
    board.set_defaults(func=cmd_board)
    _remote_parser(sub)
    return parser


def _no_auto_reset(parser):
    parser.add_argument(
        "--no-auto-reset",
        action="store_true",
        help="with --install, ask for RS instead of resetting through the adapter",
    )


def _remote_parser(sub):
    rem = sub.add_parser(
        "remote", help="files on a board's drive through KIMDOS remote mode"
    )
    rem.add_argument("--port", required=True)
    rem.add_argument(
        "--baud", type=int, default=38400, help="link rate (9600, 19200, 38400)"
    )
    rem.add_argument(
        "--install",
        action="store_true",
        help="reset the board, load KIMDOS through the monitor with kimtape's "
        "fast loader and start remote mode",
    )
    _no_auto_reset(rem)
    rem.add_argument("--monitor-baud", type=int, default=1200)
    rem.add_argument("--trace", action="store_true")
    rem.add_argument("--quiet", action="store_true", help="no progress bars")
    ops = rem.add_subparsers(dest="op", required=True)
    ops.add_parser("ls", help="directory").add_argument("pattern", nargs="?")
    get = ops.add_parser("get", help="copy a file from the drive")
    get.add_argument("name")
    get.add_argument("file", nargs="?", help="local file (default name.prg)")
    put = ops.add_parser("put", help="copy a file to the drive")
    put.add_argument("file")
    put.add_argument("name", nargs="?", help="drive name (default the file's stem)")
    put.add_argument("--replace", action="store_true", help="save with @0:")
    ops.add_parser("rm", help="scratch files").add_argument("name")
    ops.add_parser("status", help="drive status")
    ops.add_parser("cmd", help="DOS command").add_argument("text")
    ops.add_parser("info", help="server version, frame size, rate, device")
    ops.add_parser("quit", help="leave remote mode for the shell")
    ops.add_parser("reset", help="reset the KIM-1 through the adapter (GPIO2)")
    ops.add_parser("nmi", help="NMI the KIM-1 through the adapter (GPIO3)")
    ops.add_parser("drive-reset", help="reset the drive through the adapter (DTR)")
    rem.set_defaults(func=cmd_remote)


def main(argv=None):
    """Entry point."""
    args = build_parser().parse_args(argv)
    args.func(args)
