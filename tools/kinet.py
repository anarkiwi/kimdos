"""KiCad netlist (.net, s-expression) reader.

``read(path)`` gives components by reference and nets by name; power and flag
symbols (``#`` references) are dropped. ``python tools/kinet.py same a b``
exits 1 unless two netlists have the same parts and connectivity.
"""

import argparse
import re
import sys
from pathlib import Path
from typing import NamedTuple

TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse(text):
    """Nested lists of strings from an s-expression."""
    stack, cur = [], []
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append(cur)
            cur = []
        elif tok == ")":
            if not stack:
                raise ValueError("unbalanced s-expression")
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(tok[1:-1] if tok.startswith('"') else tok)
    if stack:
        raise ValueError("unbalanced s-expression")
    return cur


def find(node, key):
    """Child lists of node whose head is key."""
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def value(node, key, default=None):
    """First atom of node's child key, or default."""
    found = find(node, key)
    return found[0][1] if found and len(found[0]) > 1 else default


class Component(NamedTuple):
    """A placed part."""

    value: str
    footprint: str
    lib: str
    part: str
    path: str = ""
    description: str = ""
    datasheet: str = ""


class Netlist:
    """Components and nets of a KiCad netlist."""

    def __init__(self, components, nets):
        self.components = components
        self.nets = nets
        self.net_of = {node: name for name, nodes in nets.items() for node in nodes}

    def net(self, ref, pin):
        """Net name of ref.pin, or None if unconnected."""
        return self.net_of.get((ref, str(pin)))

    def partition(self):
        """Connectivity without net names: the pin sets of multi-pin nets."""
        return {frozenset(n) for n in self.nets.values() if len(n) > 1}


def from_text(text):
    """Netlist from the text of a .net file."""
    (root,) = parse(text)
    comps = {}
    for comp in find(find(root, "components")[0], "comp"):
        ref = value(comp, "ref")
        if ref.startswith("#"):
            continue
        src = find(comp, "libsource")[0]
        sheet = find(comp, "sheetpath")
        comps[ref] = Component(
            value(comp, "value"),
            value(comp, "footprint", ""),
            value(src, "lib"),
            value(src, "part"),
            (value(sheet[0], "tstamps", "/") if sheet else "/")
            + value(comp, "tstamps", ""),
            value(comp, "description", ""),
            value(comp, "datasheet", ""),
        )
    nets = {}
    for net in find(find(root, "nets")[0], "net"):
        nodes = {
            (value(n, "ref"), value(n, "pin"))
            for n in find(net, "node")
            if not value(n, "ref").startswith("#")
        }
        if nodes:
            nets[value(net, "name")] = nodes
    return Netlist(comps, nets)


def read(path):
    """Netlist from a .net file."""
    return from_text(Path(path).read_text(encoding="utf-8"))


def differences(a, b):
    """Human readable differences in parts and connectivity."""
    out = []
    for ref in sorted(set(a.components) | set(b.components)):
        ca, cb = a.components.get(ref), b.components.get(ref)
        if ca is None or cb is None or ca[:2] != cb[:2]:
            out.append(f"{ref}: {ca} != {cb}")
    pa, pb = a.partition(), b.partition()
    for nodes in sorted(pa ^ pb, key=sorted):
        side = "first" if nodes in pa else "second"
        out.append(f"only in {side}: {sorted(nodes)}")
    return out


def main(argv=None):
    """Compare two netlists; return 1 if they differ."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    same = sub.add_parser("same", help="same parts and connectivity")
    same.add_argument("a", type=Path)
    same.add_argument("b", type=Path)
    args = parser.parse_args(argv)
    diff = differences(read(args.a), read(args.b))
    for line in diff:
        print(line)
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
