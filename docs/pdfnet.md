# pdfnet: netlists from KiCad schematic PDFs

`tools/pdfnet.py` rebuilds a netlist from a schematic PDF plotted by KiCad 6
or later, when only the PDF is published.

```sh
python tools/pdfnet.py Schematic.pdf -o net.json     # the netlist as JSON
python tools/pdfnet.py Schematic.pdf --net RESET     # RESET J1.7 R1.?2 U1.40 ...
python tools/pdfnet.py Schematic.pdf --dump 300,0,400,100   # what was found in a box
```

```python
import pdfnet
net = pdfnet.extract("Schematic.pdf")          # a path or bytes; page=0
pdfnet.net_of(net, "U1", "40")                 # ("RESET", {("U1", "40"), ...})
```

The JSON has:

- `nets`: name → `labels` (every label or port name on it) and `pins`
  (`[ref, pin]` pairs);
- `components`: ref → `value`, `units` (`["A", "B"]` for U3A/U3B, `[""]` for
  a single unit) and `pins`: number → `name` and `net` (`null` if unconnected);
- `warnings`: anything the rules below could not resolve.

## How KiCad plots a sheet

Every text is an invisible (render mode 3) Helvetica string followed at once
by the strokes that draw its glyphs, so text keeps its string and position
while its colour and true ink box come from those strokes. Strings with
non-ASCII characters are written as UTF-16 hex and are decoded from the
content stream. Each symbol is plotted as its body, then each pin (stroke,
name, number), then its fields (reference first, then value); symbols appear
twice and the copy is dropped. KiCad 6 colours (`KICAD6`):

| Item | Colour |
| --- | --- |
| wire, junction dot | green (0, 0.518, 0) |
| bus | blue (0, 0, 0.518) |
| symbol, pin, pin number, global label | red (0.518, 0, 0) |
| field, pin name | teal (0, 0.518, 0.518) |
| local label | black |

Other colours (notes, frame) are ignored.

## Rules

1. **Glyphs.** The run of same-coloured strokes after a text, each no larger
   than a text height and inside the text's box grown by one height, are its
   glyphs. A closed outline right after them, around the ink, makes the text a
   global or hierarchical label flag.
2. **Wires** are green strokes; a filled green circle up to `junction_max`
   across is a junction dot. A diagonal wire ending on a bus is a bus entry
   and does not connect at that end.
3. **Pins** are straight axial red strokes `pin_min`..`pin_max` long (or of
   zero length) with one end, the outer one, on a wire end, a dot, a label
   flag or another pin's outer end. A pin-like stroke with both ends on wires
   is warned and ignored.
4. **Symbols.** Plotting order groups strokes, pins and fields into symbols:
   a new symbol starts at a red stroke after a field. A red text just after a
   pin stroke within `pin_number_dist` of its middle is its number; a teal one
   past its inner end (gap up to `pin_name_gap`, offset `pin_name_perp`) is
   its name. The first field matching `REF_RE` is the reference (U10F: U10
   unit F), the second the value. Pins without a plotted number (passives)
   are numbered `?1`, `?2`... top to bottom, then left to right.
5. **Power symbols** are symbols with one field, no reference and at most
   `port_max` across; any wire end or pin end on their strokes takes the
   field as a net name. An unconnected pin touching one becomes connected.
6. **Local labels** are black texts whose anchor, just below and before the
   start or past the end of the ink (beside it, if vertical), is within
   `label_tol` of a wire (`label_anchor` sets the offsets).
7. **Connections.** Wire ends, pin outer ends and port anchors within `tol`
   are one node. A dot joins every wire through it. Crossing wires without a
   dot stay apart, and a wire end on the middle of another wire without a dot
   does not connect and is warned. Nets with the same label or port name are
   one net.
8. **Names.** A net takes its shortest power or global name, else its
   shortest local label, else `Net-(REF-PadN)` after its first pin.

Every distance and colour is in `pdfnet.Params`; the tests in
`tests/test_pdfnet.py` build a synthetic sheet in KiCad's plotting order
(`tests/kicadpdf.py`) with a case for each rule.

## PAL-II

`tests/test_pdfnet_pal2.py` fetches the PAL-II schematic, checks it against a
pinned sha256, caches it in `.cache/pal2` (gitignored; cached in CI) and
checks the extracted J1 and J2 against the User Manual and the 6502 and 6532
pinouts. The PDF and its netlist are not in this repository.
