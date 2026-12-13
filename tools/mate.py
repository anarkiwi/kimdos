"""The adapter mated with the PAL-II: geometry checks and an SVG drawing.

PAL-II numbers are from its KiCad interactive BOM (docs/pcb.md), in its
board coordinates (mm, y down); socket depth from KiCad's
PinSocket_2x22_P2.54mm_Horizontal, which the PAL-II's footprint matches.
"""

import argparse
import math
import sys
from pathlib import Path

import kiboard

PAL_OUTLINE = (86.30, 22.20, 254.27, 240.60)
PAL_CORNER = 2.25
PAL_NUMBERED_X, PAL_LETTER_X = 94.995, 92.455
PAL_A_ROW1, PAL_E_ROW1 = 175.00, 34.37
PITCH = 2.54
ROWS = 22
# Socket body: opening face and back, relative to the numbered column's pads.
SOCKET_FACE, SOCKET_BACK = -12.57, -4.06
# Socket courtyard (the interactive BOM's bounding box) from the pads.
SOCKET_YARD = (-13.075, -1.775, 1.825, 55.175)
PAL_HOLES = {
    "A": (94.11, 28.24),
    "B": (94.11, 234.41),
    "C": (190.67, 233.75),
    "D": (248.6, 28.24),
    "E": (249.01, 152.2),
}
E_LEAD = (6, 7)  # E-6 NMI, E-7 RST
# Our header's mating posts: Sullins PBC..DBAN, 0.230 in beyond the body.
POST = 5.84
# Insertion a 0.100 in dual-row socket contacts over (Samtec SSW): 3.68-6.35.
INSERTION = (3.68, 6.35)


def socket_face():
    """X of the PAL-II sockets' opening face."""
    return PAL_NUMBERED_X + SOCKET_FACE


def j1_yard():
    """PAL-II Expansion socket J1 courtyard (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = SOCKET_YARD
    return (PAL_NUMBERED_X + x0, PAL_E_ROW1 + y0, PAL_NUMBERED_X + x1, PAL_E_ROW1 + y1)


def _body_face(board):
    fp = board.footprints["J1"]
    xs = sorted({round(x, 3) for x, _ in fp.fab})
    tips = max(xs)
    return fp.x + max(x for x in xs if x < tips - 1.0)


def offset(board):
    """(dx, dy) taking our board coordinates to the PAL-II's when mated."""
    return socket_face() - _body_face(board), PAL_A_ROW1 - board.pad("J1", 1).y


def mated_pads(board):
    """Our J1 pads in PAL-II coordinates: pad number to (x, y)."""
    dx, dy = offset(board)
    return {p.number: (p.x + dx, p.y + dy) for p in board.footprints["J1"].pads}


def outline(board):
    """Our outline bounding box in PAL-II coordinates."""
    dx, dy = offset(board)
    x0, y0, x1, y1 = board.bbox()
    return x0 + dx, y0 + dy, x1 + dx, y1 + dy


def overlaps(a, b):
    """Whether two boxes (x0, y0, x1, y1) overlap."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def lead(board):
    """J6 pad 1 in PAL-II coordinates and its distance to E-6 at the face."""
    dx, dy = offset(board)
    p = board.pad("J6", 1)
    start = (p.x + dx, p.y + dy)
    end = (socket_face(), PAL_E_ROW1 + PITCH * (E_LEAD[0] - 1))
    return start, end, math.dist(start, end)


def summary(board):
    """Mating numbers for the docs."""
    x0, y0, x1, y1 = board.bbox()
    face = socket_face()
    start, end, length = lead(board)
    return {
        "board": (round(x1 - x0, 2), round(y1 - y0, 2)),
        "gap": round(PAL_OUTLINE[0] - outline(board)[2], 3),
        "insertion": POST,
        "socket_face": round(face, 3),
        "lead_from": tuple(round(v, 2) for v in start),
        "lead_to": tuple(round(v, 2) for v in end),
        "lead": round(length, 1),
        "tracks": round(board.track_length(), 1),
        "segments": len(board.segments),
        "vias": board.vias,
    }


def _rect(
    x0, y0, x1, y1, style, r=0.0
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    return (
        f'<rect x="{x0:.3f}" y="{y0:.3f}" width="{x1 - x0:.3f}" '
        f'height="{y1 - y0:.3f}" rx="{r}" {style}/>'
    )


def _text(x, y, s, size=2.5, anchor="start"):
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" '
        f'font-family="sans-serif" text-anchor="{anchor}">{s}</text>'
    )


def svg(board):  # pylint: disable=too-many-locals
    """The mated assembly, PAL-II coordinates, as SVG text."""
    out = []
    px0, py0, px1, py1 = PAL_OUTLINE
    out.append(_rect(px0, py0, px1, py1, 'fill="#cfe8cf" stroke="#264"', PAL_CORNER))
    for row1, name in ((PAL_E_ROW1, "J1 Expansion"), (PAL_A_ROW1, "J2 Application")):
        out.append(
            _rect(
                socket_face(),
                row1 - 1.27,
                PAL_NUMBERED_X + SOCKET_BACK,
                row1 + PITCH * (ROWS - 1) + 1.27,
                'fill="#333" stroke="none"',
            )
        )
        for k in range(ROWS):
            for x in (PAL_NUMBERED_X, PAL_LETTER_X):
                out.append(
                    f'<circle cx="{x}" cy="{row1 + PITCH * k:.3f}" r="0.5" '
                    'fill="#b80"/>'
                )
        out.append(_text(PAL_NUMBERED_X + 3, row1 + 27, name))
    for name, (x, y) in PAL_HOLES.items():
        out.append(f'<circle cx="{x}" cy="{y}" r="1.6" fill="white" stroke="#264"/>')
    out.append(_text(170, 130, "PAL-II", 8, "middle"))
    ax0, ay0, ax1, ay1 = outline(board)
    out.append(_rect(ax0, ay0, ax1, ay1, 'fill="#cdd8f0" stroke="#226"', 3))
    dx, dy = offset(board)
    for fp in board.footprints.values():
        if "board_only" in fp.attrs:
            out.append(
                f'<circle cx="{fp.x + dx:.3f}" cy="{fp.y + dy:.3f}" r="1.6" '
                'fill="white" stroke="#226"/>'
            )
    hx0, hy0, hx1, hy1 = board.fab_box("J1")
    out.append(
        _rect(hx0 + dx, hy0 + dy, hx1 + dx, hy1 + dy, 'fill="none" stroke="#226"')
    )
    for x, y in mated_pads(board).values():
        out.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="0.5" fill="#b80"/>')
    out.append(_text((ax0 + ax1) / 2, (ay0 + ay1) / 2, "adapter", 8, "middle"))
    start, end, length = lead(board)
    mid = (start[0] + 4, (start[1] + end[1]) / 2)
    out.append(
        f'<path d="M {start[0]:.2f} {start[1]:.2f} Q {mid[0]:.2f} {mid[1]:.2f} '
        f'{end[0]:.2f} {end[1]:.2f}" fill="none" stroke="#c00" stroke-width="0.6"/>'
    )
    out.append(
        _text(
            start[0] - 2,
            mid[1],
            f"flying lead J6 to E-6/E-7, {length:.0f} mm",
            2.5,
            "end",
        )
    )
    s = summary(board)
    out.append(
        _text(
            ax0,
            py1 + 8,
            f"adapter {s['board'][0]} x {s['board'][1]} mm; gap to PAL-II edge "
            f"{s['gap']} mm; header posts {POST} mm into the socket",
            3,
        )
    )
    x0 = min(ax0, px0) - 5
    y0, x1, y1 = min(ay0, py0) - 5, px1 + 5, max(ay1, py1) + 14
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f}" '
        f'width="{x1 - x0:.1f}mm" height="{y1 - y0:.1f}mm">\n'
        f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="white"/>\n'
        + "\n".join(out)
        + "\n</svg>\n"
    )


def main(argv=None):
    """Write the mated drawing and print the mating numbers."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("board", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args(argv)
    board = kiboard.read(args.board)
    args.svg.write_text(svg(board), encoding="utf-8")
    for key, value in summary(board).items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
