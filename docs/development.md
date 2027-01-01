# Development

```sh
sudo apt-get install cc65
pip install -e ".[dev]"
make ORG=2000
make images                     # the packaged images
make clib                       # llvm-mos, in docker
pytest                          # xdist, coverage
black src tests tools hw
pylint src/kimdos tests tools
pylint --disable=import-error hw     # skidl and pcbnew are in the hw image
```

## Layout

| Path | |
| --- | --- |
| `asm/lib/iec.s` | bus primitives |
| `asm/lib/dos.s` | file operations |
| `asm/lib/con.s` | TTY helpers, over kimtape's fastlink |
| `asm/lib/flbuf.s` | fastlink's frame buffer |
| `asm/app/shell.s` | the resident image: jump table, keypad entries, shell |
| `asm/app/remote.s` | remote mode's server ([remote.md](remote.md)) |
| `asm/include/kimdos.inc` | the library interface |
| `asm/include/kim1.inc`, `src/kimdos/c/include/kim1.inc` | the KIM-1's addresses, written by `make kim1` |
| `asm/cfg/ram.cfg` | ld65 layout for a RAM image at `__ORG__` |
| `src/kimdos/c/include/kimdos.h` | the C library interface |
| `src/kimdos/c/src/` | the C library: `iec.s` bus, `dos.c` files, `dir.c` directory, `con.s` TTY |
| `src/kimdos/c/kim1/` | llvm-mos KIM-1 platform: `link.ld`, `crt.s` |
| `src/kimdos/c/test/kdtest.c` | C library exerciser run by `tests/test_clib.py` |
| `src/kimdos/c/Dockerfile` | pins the llvm-mos toolchain image |
| `src/kimdos/` | build helper, board driver, CLI; `remote.py` the remote mode client; `clib.py` locates the packaged C library |
| `src/kimdos/images/` | `make images`: the shell at $0400, $2000 and $C000, packaged in the wheel (`kimdos.build.packaged`) |
| `tools/check_dist.py` | checks a built sdist and wheel carry the C library and images |
| `tools/pdfnet.py` | netlist from a KiCad schematic PDF ([pdfnet.md](pdfnet.md)) |
| `tools/kinet.py`, `tools/netsim.py` | KiCad netlist reader, switch-level circuit evaluator ([adapter.md](adapter.md)) |
| `hw/` | the PAL-II adapter schematic as code, KiCad project and BOM ([adapter.md](adapter.md)) |
| `tests/kicadpdf.py` | synthetic KiCad-style schematic PDFs for its tests |

The Makefile takes fastlink's source from the installed kimtape
(`python -m kimtape.fastlink`). The image puts its jump table in segment
`JUMPS` and fastlink's timed code in `FLCODE` straight after it; the 12
spare bytes at the end of the jump table keep those loops off page
boundaries, which the linker checks. `make ORG=0400` leaves remote mode out
(`REMOTE=0`).

## The simulator

The simulator and drive model live in [kimulator](https://github.com/anarkiwi/kimulator), which kimdos uses as its test oracle. `kimulator.sim.Kim` runs the image on jennings with the monitor's `GETCH`,
`OUTCH` and `START` trapped, and a 6530 at $1700 wired to the bus as the
adapter is. `kimulator.iec.Drive` is an independent model of a drive written from
the bus protocol: files, directory, status channel, DOS commands, and the
sd2iec behaviour the C library relies on: `,S,W`/`,P,W`/`,A` open suffixes on
any channel, `@0:` replace, and the `P` (position) command on open files.

`tests/test_remote.py` runs remote mode with both: `Kim(tty=...)` models the
TTY lines bit by bit, and kimulator's `SimLink` is the PC's end, so the
client in `kimdos.remote` talks to the 6502 server at real bit timing while
the server talks to the drive model. `kimdos.bench.remote_rig` sets that up;
`kimdos bench --remote` reports remote mode's throughput at each rate. Every
6502 test runs on jennings.

The drive can be made slower or less forgiving: `latency` delays its view of
the host's lines, `t_ready`, `t_setup`, `t_valid`, `t_ne` and `t_ack` stretch
its own timing, and `sector_delay` stalls every 254 bytes. It records
protocol violations in `drive.errors`, which every test checks is empty.

The drive speaks JiffyDOS by default with sd2iec's LPC17xx timing; `jiffy`
takes `JIFFY_AVR_EARLY` or `JIFFY_AVR_LATE` for the AVR build at either end
of its polling phase, or `None` for a drive without it. In Jiffy transfers
it also checks that the host reads and drives the bus at least `margin` us
(default 2) away from its own edges and sample points, and it ignores ATN
where sd2iec does. `kimulator.host.HostBitbang` is a scripted host for the
model, standard or Jiffy (`jiffy=True`), with the 6502 library's schedules.

Traps clobber X and Y, as the real monitor may, so code that relies on them
surviving fails in the tests.

## Throughput and margins

`kimdos bench` (`kimdos.bench`) runs the library on the simulator and
prints cycles per byte, with fixed costs cancelled over two file sizes, for
`dos_read` of an open file, `dos_write` and `dos_load` (1 MHz: cycles are
microseconds), then the largest margin each device timing leaves at a
latency of 0-2 us:

| | Standard | JiffyDOS |
| --- | --- | --- |
| read | 508 | 259 |
| write | 1339 | 370 |
| load | 508 | 114 |

| Device timing | 0 us | 1 us | 2 us |
| --- | --- | --- | --- |
| sd2iec LPC17xx | 4.00 | 4.25 | 4.00 |
| sd2iec AVR, early phase | 3.75 | 4.50 | 3.50 |
| sd2iec AVR, late phase | 4.50 | 4.00 | 3.00 |

`tests/test_jiffy.py` requires 3 us at latencies 0 and 1 us for every
timing. A Jiffy read pays a handshake and the call path (`dos_getb`,
`iec_acptr`) per byte; load uses LOAD mode, one byte per 114 cycles with no
handshake.

## On a board

`kimdos board --port /dev/ttyUSB0 --install <commands>` loads the image with
the monitor, starts the shell and runs each command, printing the replies.
The board must be in TTY mode with RS pressed beforehand.

## Releases

`.github/workflows/release.yml` publishes to PyPI by trusted publishing (no
token): PyPI project `kimdos`, owner `anarkiwi`, repository `kimdos`, workflow
`release.yml`, environment `pypi`.

1. Bump `version` in `pyproject.toml` and merge.
2. Publish a GitHub release tagged `v<version>`.

The workflow checks the tag matches the version, builds the images into the
package, checks the sdist and wheel with `tools/check_dist.py`, publishes
them to PyPI, and attaches to the release the shell images
(`kimdos-{2000,0400,C000}.{bin,ptp,lbl}`), `libkimdos.a`, `kimdos.h` and a
source tarball of the C library. It also builds the adapter with the tag on
the silkscreen and attaches its Gerber zip, renders, plots, mated drawing,
schematic, DigiKey BOMs and DRC report as `kimdos-adapter-<tag>-*`
([adapter.md](adapter.md#building)). Run from `workflow_dispatch` it is a dry
run: it builds everything, with `v<version>` as the tag, and uploads it as
workflow artifacts only (`adapter-release` for the adapter assets).
