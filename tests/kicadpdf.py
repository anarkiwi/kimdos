"""Write small schematic PDFs the way KiCad 6 plots them, for pdfnet tests.

Coordinates are PDF points from the top left, as pymupdf reports them. Each
text is plotted as invisible text followed by its stroked glyphs, and each item
is written in call order, so the plotting order matches KiCad's.
"""

import pymupdf

WIRE = (0.0, 0.518, 0.0)
BUS = (0.0, 0.0, 0.518)
SYMBOL = (0.518, 0.0, 0.0)
FIELD = (0.0, 0.518, 0.518)
LABEL = (0.0, 0.0, 0.0)
SIZE = 5.0


def _glyphs(xb, yb, width, n, vertical):
    """A Z stroke filling each character's cell, from a text's baseline."""
    out = []
    for i in range(n):
        lo, hi = i * width / n, (i + 1) * width / n
        if vertical:
            pts = [(xb - 4.9, yb - lo), (xb - 4.9, yb - hi), (xb - 1.3, yb - lo)]
            pts.append((xb - 1.3, yb - hi))
        else:
            pts = [(xb + lo, yb - 4.9), (xb + hi, yb - 4.9), (xb + lo, yb - 1.3)]
            pts.append((xb + hi, yb - 1.3))
        out.append(pts)
    return out


class Sheet:
    """A one-page PDF built from KiCad-like plot operations."""

    def __init__(self, width=300.0, height=200.0):
        self.w, self.h = width, height
        self.ops = []

    def _y(self, y):
        return self.h - y

    def _stroke(self, color, width, body):
        r, g, b = color
        self.ops.append(f"q {r} {g} {b} RG {width} w 1 J 1 j {body} S Q")

    def line(self, a, b, color=SYMBOL, width=0.43):
        """One straight stroke from a to b."""
        self._stroke(
            color,
            width,
            f"{a[0]} {self._y(a[1])} m {b[0]} {self._y(b[1])} l",
        )

    def poly(self, pts, color=SYMBOL, closed=False):
        """A polyline through pts, closed back to its start if asked."""
        body = f"{pts[0][0]} {self._y(pts[0][1])} m " + " ".join(
            f"{x} {self._y(y)} l" for x, y in pts[1:]
        )
        self._stroke(color, 0.43, body + (" h" if closed else ""))

    def rect(self, x0, y0, x1, y1, color=SYMBOL):
        """A stroked rectangle."""
        self._stroke(color, 0.43, f"{x0} {self._y(y1)} {x1 - x0} {y1 - y0} re")

    def dot(self, x, y, r=1.3, color=WIRE):
        """A filled and stroked junction dot."""
        k = 0.5523 * r
        y = self._y(y)
        path = (
            f"{x + r} {y} m {x + r} {y + k} {x + k} {y + r} {x} {y + r} c "
            f"{x - k} {y + r} {x - r} {y + k} {x - r} {y} c "
            f"{x - r} {y - k} {x - k} {y - r} {x} {y - r} c "
            f"{x + k} {y - r} {x + r} {y - k} {x + r} {y} c"
        )
        r_, g, b = color
        self.ops.append(f"q {r_} {g} {b} RG {r_} {g} {b} rg 0.43 w {path} B Q")

    def wire(self, *pts):
        """Wire segments through pts, one path each."""
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, WIRE)

    def text(self, s, at, color, vertical=False, wide=False):
        """Text whose ink box starts at at[0] (its left, or its bottom when
        vertical, reading upwards) with its bottom (or right side) at at[1];
        returns the ink box."""
        width = pymupdf.get_text_length(s, "helv", SIZE)
        show = "<FEFF" + s.encode("utf-16-be").hex().upper() + ">" if wide else f"({s})"
        if vertical:
            xb, yb = at[1] + 1.3, at[0]
            tm = f"0 1 -1 0 {xb} {self._y(yb)}"
        else:
            xb, yb = at[0], at[1] + 1.3
            tm = f"1 0 0 1 {xb} {self._y(yb)}"
        self.ops.append(f"BT /helv {SIZE} Tf 3 Tr {tm} Tm {show} Tj ET")
        for pts in _glyphs(xb, yb, width, len(s), vertical):
            self.poly(pts, color)
        if vertical:
            return (xb - 4.9, yb - width, xb - 1.3, yb)
        return (xb, yb - 4.9, xb + width, yb - 1.3)

    def pin(self, outer, inner, number=None, name=None, wide=False):
        """A pin stroke, then its name past the inner end and its number."""
        self.line(outer, inner)
        horizontal = outer[1] == inner[1]
        if name:
            k = 0 if horizontal else 1
            step = 1.5 if inner[k] > outer[k] else -1.5
            width = pymupdf.get_text_length(name, "helv", SIZE)
            if horizontal:
                x = inner[0] + step if step > 0 else inner[0] + step - width
                self.text(name, (x, inner[1] + 1.8), FIELD, wide=wide)
            else:
                y = inner[1] + step + width if step > 0 else inner[1] + step
                self.text(name, (y, inner[0] + 1.8), FIELD, vertical=True, wide=wide)
        if number:
            width = pymupdf.get_text_length(number, "helv", SIZE)
            if horizontal:
                mid = (outer[0] + inner[0]) / 2
                self.text(number, (mid - width / 2, outer[1] - 1.0), SYMBOL)
            else:
                mid = (outer[1] + inner[1]) / 2
                self.text(number, (mid + width / 2, outer[0] - 1.0), SYMBOL, True)

    def label(self, s, x, y, vertical=False):
        """A local label anchored at (x, y) on a wire, reading away from it
        (upwards, beside the wire, if vertical)."""
        if vertical:
            self.text(s, (y - 0.5, x - 1.2), LABEL, vertical=True)
        else:
            self.text(s, (x + 0.5, y - 1.2), LABEL)

    def flag(self, s, x, y):
        """A global label anchored at (x, y), its flag pointing left at it."""
        box = self.text(s, (x + 4.0, y + 1.8), SYMBOL)
        x1 = box[2] + 2.0
        self.poly(
            [
                (x, y),
                (x + 3.0, y - 4.0),
                (x1, y - 4.0),
                (x1, y + 4.0),
                (x + 3.0, y + 4.0),
            ],
            closed=True,
        )

    def power(self, s, x, y, up=True):
        """A power symbol anchored at (x, y) with its name beyond the arrow."""
        tip = y - 5.0 if up else y + 5.0
        self.line((x, y), (x, tip))
        self.poly(
            [(x - 2.0, tip), (x + 2.0, tip), (x, tip - 2 if up else tip + 2)],
            closed=True,
        )
        self.text(s, (x + 3.0, tip - 1.0 if up else tip + 6.0), FIELD)

    def fields(self, ref, value, x, y):
        """A symbol's reference and value fields."""
        self.text(ref, (x, y), FIELD)
        if value:
            self.text(value, (x, y + 7.0), FIELD)

    def pdf(self):
        """The PDF document as bytes."""
        doc = pymupdf.open()
        page = doc.new_page(width=self.w, height=self.h)
        page.insert_text((0, 0), " ", fontname="helv", fontsize=SIZE)
        doc.update_stream(page.get_contents()[0], "\n".join(self.ops).encode())
        return doc.tobytes()
