"""The 6502 library's throughput and JiffyDOS timing margins, on the simulator."""

import pytest
from kimulator.iec import JIFFY_LPC

from kimdos import bench


@pytest.mark.parametrize("latency", [0, 1])
@pytest.mark.parametrize("name", list(bench.TIMINGS))
def test_library_margins(image, name, latency):
    assert bench.margin_ok(image, 3, jiffy=bench.TIMINGS[name], latency=latency)


def test_library_margin_limit(image):
    m = bench.max_margin(image, step=1)
    assert 3 <= m < 6
    assert not bench.margin_ok(image, m + 1)


@pytest.mark.parametrize("op", bench.OPS)
def test_library_throughput(image, op):
    std, jif = (bench.per_byte(image, op, jiffy=j) for j in (None, JIFFY_LPC))
    assert jif < std / 1.8


def test_report(image):
    rows, margins = bench.report(image, latencies=(1,))
    assert [r[0] for r in rows] == list(bench.OPS)
    assert all(jif < std for _, std, jif in rows)
    assert [(t, lat) for t, lat, _ in margins] == [(t, 1) for t in bench.TIMINGS]
    assert all(m >= 3 for _, _, m in margins)
