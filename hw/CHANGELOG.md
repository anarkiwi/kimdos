# Adapter board revisions

The silkscreen prints `rev N` and the short commit hash of the build that
made the Gerbers (`make GITREV=...`; CI passes `git rev-parse --short HEAD`).
To tie a fabricated board to its sources, read the hash off the board and
`git checkout` it; the CI `adapter` artifact of that commit holds the same
Gerbers. A `dev` hash means a local build without `GITREV`.

## rev 1

First fabricated revision.

| Area | Parts |
| --- | --- |
| Power entry | USB-B receptacle J5 (Same Sky UJ2-BH-1-TH), power only; toggle SW1 (E-Switch 100SP1T1B4M2QE, 5 A); polyfuse F1 MF-RHT500; C1 Rubycon 16ZLH470MEFC8X11.5 |
| Module inputs | 2N3904 inverters Q71-Q75 with R77-R87 on DSR, CTS, RI and RXD |
| Transistors | all TO-92 on `TO-92_Inline_Wide`, pads E-B-C |
| Flying lead | J6 1x3: NMI, RST, GND to E-6, E-7, E-22 |
| Silkscreen | text 1.0 mm or taller, commit hash after rev, PCBWay order number box, J2 pin 1 label |
| Fabrication | Gerber X2, Excellon PTH/NPTH and job file, no drill maps |
| uIEC clearance | J7 4 mm further from J2, its courtyard 2 mm or more past the uIEC's board; the uIEC's 35 x 2 mm footprint on F.Fab; "order no." below its box, clear of D7's K; silkscreen overlaps are DRC errors |
