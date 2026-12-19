# Remote mode

KIMDOS can serve the drive to a PC over the KIM-1's TTY line: the PC lists,
reads, writes and scratches files and sends DOS commands, at 9600, 19200 or
38400 baud, using kimtape's [fastlink](https://github.com/anarkiwi/kimtape/blob/main/docs/fastlink.md)
on the 6502 and its `Link` on the PC. It is in the `$2000` and `$C000` images;
the `$0400` image leaves it out to fit below `$1400`.

## From the PC

```sh
kimdos remote --port /dev/ttyUSB0 --install ls        # resets the board first
kimdos remote --port /dev/ttyUSB0 get GAME game.prg
kimdos remote --port /dev/ttyUSB0 put game.prg GAME --replace
kimdos remote --port /dev/ttyUSB0 rm GAME
kimdos remote --port /dev/ttyUSB0 status
kimdos remote --port /dev/ttyUSB0 cmd "R0:NEW=OLD"
kimdos remote --port /dev/ttyUSB0 info
kimdos remote --port /dev/ttyUSB0 quit                # back to the shell
kimdos remote --port /dev/ttyUSB0 reset               # pulse the KIM-1's RST
kimdos remote --port /dev/ttyUSB0 nmi                 # pulse its NMI
kimdos remote --port /dev/ttyUSB0 drive-reset         # reset the drive
```

`--install` resets the KIM-1 through the adapter, checks that the monitor
answers at `--monitor-baud` (1200), loads the image with kimtape's XMODEM loader at `--baud` (38400) or
the fastest slower rate that works, and starts it at `ORG+81` with the
loader's handoff, so remote mode starts at that rate. Without it the board
must already be in remote mode at `--baud`, or at the shell prompt at that
rate, where the client types `R` itself. Files are PRG files, read and
written whole with their load address first, as `L` and `S` see them.
Transfers show a progress bar with the rate; `--quiet` turns it off.

On the PAL-II adapter ([pcb.md](pcb.md#serial-control)) the client resets
the KIM-1 by pulling the CP2102N's GPIO2 low for 50 ms, on the gpiochip it
finds under the serial port's USB device in sysfs. Without one (a CH340
prototype, or a CP2102N whose GPIOs are not configured as GPIOs), if the
request is refused, or if the monitor does not answer after the pulse, it
prints `Press RS on the KIM-1, then Enter` and waits; `--no-auto-reset`
goes straight to that prompt. `reset`, `nmi` and `drive-reset` pulse RST
(GPIO2), NMI (GPIO3) and the drive's IEC RESET (DTR without RTS, 100 ms)
on their own and print what they did or why they could not. A module
other than the CP2102N needs its supply and ground wired as well as TXD and
RXD ([build.md](build.md#other-serial-modules)).
[build.md](build.md#host-setup-linux) covers the CP2102N GPIO configuration
and the udev rule that gives the gpiochip to the `dialout` group.

As a library:

```python
from kimtape import Port, fastlink
from kimdos.remote import Remote

remote = Remote(fastlink.Link(Port("/dev/ttyUSB0", 38400), 38400))
remote.connect()
remote.put("GAME", open("game.prg", "rb").read())
data = remote.get("GAME")
for blocks, text in remote.directory():
    print(blocks, text)
```

`Remote` also has `status`, `command`, `delete`, `info` (and, with a device
and JiffyDOS flag, sets them), `quit`, and the channel requests `open`,
`read`, `write`, `close` for other file types (`open(2, "LOG,S,R")`).
`DosError` carries the drive's code and text; `RemoteError` means no sensible
answer after the retries.

## Entering and leaving

| From | How | Rate |
| --- | --- | --- |
| kimtape's loader | `ORG+81`, the jump table's remote entry, with `--handoff` | the loader's |
| the shell | `R` | the shell's, or 38400 if the shell is on the monitor's routines |
| the shell | `R 9600`, `R 19200`, `R 38400` | that one |

The shell itself takes the handoff when started at `ORG` by the loader, and
then runs over the fast line too. A `Q` request leaves remote mode: from the
shell's `R` back to the shell, from `ORG+81` to the monitor (which speaks at
the rate it measured at reset). The shell keeps the rate remote mode ran at:
after `R 38400` and `Q` it is at 38400, and its own `Q` then reaches the
monitor at the rate it measured at reset.

The shell reads typed lines through fastlink too, so a terminal on it at
38400 must send two stop bits (8N2), or commands come back as `?SYNTAX`.

## Frames

Both ways a frame is:

| Byte | |
| --- | --- |
| 0 | n, the number of bytes that follow, 4-255 |
| 1 | type |
| 2 | sequence number |
| 3 .. n-2 | payload, up to 251 bytes |
| n-1, n | CRC-16/XMODEM (polynomial $1021, initial 0) of bytes 0 .. n-2, high byte first |

The PC sends a request and waits for its reply; the board never sends
unasked, so the line is half duplex. A request is received whole into a 256
byte buffer, in a loop that does nothing else, before KIMDOS touches the
serial bus, and the reply goes out only when the bus work is done. Serial
and bus code are both cycle timed and never overlap; interrupts stay masked.

At 38400 baud the PC sends two stop bits (the board needs 32 cycles between
bytes); the board sends two at every rate.

### Requests

| Type | Payload | Reply payload |
| --- | --- | --- |
| `I` | none, or device and JiffyDOS (0/1) to set | version (1), data per frame (248), rate code, device, JiffyDOS |
| `O` | secondary address, name | bus status |
| `R` | secondary address, count (up to 248) | bus status, then up to count bytes |
| `W` | secondary address, up to 248 bytes | bus status |
| `C` | secondary address | bus status |
| `D` | none, or a DOS command | status number ($FF: no device), status text |
| `Q` | none | none; then remote mode ends |

The reply carries the request's type and sequence number. The bus status is
`iec_st`: `$02` the talker sent nothing (file not found), `$40` the last byte
read was the end of the file, `$80` no device. A read stops at count bytes
or the end of the file; the client reads until `$40` or `$02`. A write sends
its bytes with EOI on the last, as each LISTEN session must end, and the
drive appends them to the open file.

The client builds the operations from these: `get` is `O` 0 name, `R` until
the end, `C` 0; `put` is `O` 1 name (`@0:name` to replace), `D` (to catch
`63,FILE EXISTS` before sending anything), `W` per 248 bytes, `C` 1, `D`;
`ls` is `O` 0 `$pattern`, `R`, `C` 0, parsed as the BASIC listing the drive
sends; `rm` is `D` `S0:name`.

### Errors

- A request that fails its CRC or is shorter than 4 bytes: the board waits
  for the line to be idle 25 ms and replies `N` (sequence 0, no payload). The
  PC sends the request again.
- A request type the board does not know, or one too short for its type:
  reply `?`.
- The same sequence number as the last request: the board sends its last
  reply again without doing the request again. So a reply the PC lost or
  received damaged is recovered by repeating the request, and a write is
  never done twice.
- No reply within the timeout (3 s; 60 s for `D`, which a drive may take long
  over): bytes may have been lost inside the request, leaving the board
  waiting for the rest. The PC sends 256 bytes of `$FF`, which completes any
  partial frame, waits for the `N` that follows, and sends the request again.
- The PC gives up after six attempts.

The KIM-1 echoes everything the PC sends; the PC reads that echo back before
the reply and checks it, and a mismatch counts as a failed attempt.

## Memory

Remote mode adds about 660 bytes of code to the image and a 256 byte reply
buffer; fastlink and its 256 byte frame buffer, which the shell also uses for
its input line, are in every image. The `$2000` image takes `$2000`-`$3337`.
