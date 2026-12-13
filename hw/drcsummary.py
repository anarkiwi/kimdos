"""Summarise a kicad-cli DRC JSON report: counts by type, then the details
of every type not listed in --quiet."""

import argparse
import collections
import json
import sys


def main(argv=None):
    """Print the DRC counts and details."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report")
    parser.add_argument("--quiet", nargs="*", default=["unconnected_items"])
    args = parser.parse_args(argv)
    with open(args.report, encoding="utf-8") as f:
        data = json.load(f)
    counts = collections.Counter(v["type"] for v in data["violations"])
    print(dict(counts), "unconnected", len(data["unconnected_items"]))
    for v in data["violations"]:
        if v["type"] not in args.quiet:
            print(v["type"], [i["description"] for i in v["items"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
