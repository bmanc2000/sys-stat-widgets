"""What the firmware says about memory, and what a graphics card says about itself."""

import ctypes
import struct

import pytest

from sys_stat_widgets.model import GpuFigures, MemoryModules
from sys_stat_widgets.sensors import gpu, topology
from sys_stat_widgets.sensors.firmware import parse_modules, read_modules
from sys_stat_widgets.sensors.gpu import AdapterPerfData, AdapterPerfDataCaps, FigureReader, NodePerfData

DDR4, DDR5, LPDDR5, UNKNOWN_KIND = 0x1A, 0x22, 0x23, 0x02


def module(size=16384, kind=DDR5, runs_at=4800, rated=5600, length=0x5C, long=0):
    """One "Memory Device" as the SMBIOS specification lays it out."""
    table = bytearray(0x5C)
    struct.pack_into("<BBH", table, 0, 17, length, 0x40)
    struct.pack_into("<H", table, 0x0C, size)
    table[0x12] = kind
    struct.pack_into("<H", table, 0x15, rated)
    struct.pack_into("<H", table, 0x20, runs_at)
    struct.pack_into("<I", table, 0x58, long)
    return bytes(table[:length]) + b"DIMM 0\0Maker\0\0"


def tables(*items, length=None):
    body = b"".join(items) + b"\x7f\x04\x00\x00\0\0"
    return struct.pack("<BBBBI", 0, 3, 4, 0, len(body) if length is None else length) + body


OTHER = b"\x01\x06\x00\x00\x01\x02One\0Two\0\0"  # a table of another kind
BARE = b"\x20\x04\x00\x00\0\0"  # one without any text


@pytest.mark.parametrize(
    ("modules", "expected"),
    [
        ([module(), module()], ("DDR5", 4800)),
        ([module(0, UNKNOWN_KIND, 0), module(), module(0, DDR4, 2133)], ("DDR5", 4800)),  # empty slots
        ([module(kind=DDR4, runs_at=3200), module(kind=DDR4, runs_at=2666)], ("DDR4", 2666)),
        ([module(kind=DDR4), module(kind=DDR5)], ("", 4800)),
        ([module(kind=LPDDR5, runs_at=0xFFFF, long=70_000 // 8)], ("LPDDR5", 8750)),
        ([module(kind=UNKNOWN_KIND, runs_at=0)], ("", None)),
        ([module(runs_at=3)], ("DDR5", None)),
        ([module(length=0x1B)], ("DDR5", None)),  # older versions end sooner
        ([module(length=0x15)], ("DDR5", None)),
        ([], ("", None)),
    ],
)
def test_memory_modules(modules, expected):
    assert parse_modules(tables(OTHER, BARE, *modules, OTHER)) == MemoryModules(*expected)


def test_broken_tables_do_no_harm():
    whole = tables(OTHER, module(), module())
    for end in range(len(whole)):
        parse_modules(whole[:end])
    assert parse_modules(tables(b"\x11\x00\x00\x00", module())) == MemoryModules()
    assert parse_modules(tables(module(), length=2**32 - 1)) == MemoryModules("DDR5", 4800)
    assert parse_modules(b"\xff" * 5000) == MemoryModules()


def test_modules_of_this_pc():
    modules = read_modules()  # virtual machines may say nothing
    assert modules.kind == "" or "DDR" in modules.kind
    assert modules.speed is None or 100 <= modules.speed <= 30_000


# --- graphics card ----------------------------------------------------------------------------


def test_units():
    now = AdapterPerfData(MemoryFrequency=10_500_000_000, FanRPM=1075, Power=253, Temperature=441)
    most = AdapterPerfDataCaps(MaxFanRPM=3000, TemperatureMax=900)
    engine = NodePerfData(Frequency=1_150_000_000)
    assert gpu.describe_figures(now, most, engine) == GpuFigures(44.1, 90, 1.15e9, 10.5e9, 0.253, 1075)


def test_what_a_card_does_not_give():
    assert gpu.describe_figures(None, None, None) == GpuFigures()
    assert gpu.describe_figures(AdapterPerfData(), AdapterPerfDataCaps(), NodePerfData()) == GpuFigures()
    assert gpu.describe_figures(AdapterPerfData(Temperature=65535), None, None) == GpuFigures()


def test_a_fan_stands_still_only_where_there_is_one():
    assert gpu.describe_figures(AdapterPerfData(), AdapterPerfDataCaps(MaxFanRPM=3000), None).fan == 0
    assert gpu.describe_figures(AdapterPerfData(), None, None).fan is None
    assert gpu.describe_figures(AdapterPerfData(FanRPM=900), None, None).fan == 900


def test_structures_are_as_large_as_windows_has_them():
    assert [ctypes.sizeof(s) for s in (AdapterPerfData, AdapterPerfDataCaps, NodePerfData)] == [64, 40, 64]


@pytest.mark.parametrize("accepted", [64, 56, None])
def test_the_size_that_windows_takes_is_remembered(monkeypatch, accepted):
    reader, asked = FigureReader(), []

    def query(question):
        if question.Type != 61:
            return -1
        asked.append(question.PrivateDriverDataSize)
        if question.PrivateDriverDataSize != accepted:
            return -1073741811
        NodePerfData.from_address(question.pPrivateDriverData).Frequency = 5
        return 0

    closed = []
    reader._open, reader._query, reader._close = lambda _a: 0, query, closed.append
    first, second = reader(1), reader(1)
    assert first == second == GpuFigures(clock=5 if accepted else None)
    assert asked == {64: [64, 64], 56: [64, 56, 56], None: [64, 56, 64, 56]}[accepted]
    assert len(closed) == 2


def test_a_card_that_can_not_be_opened():
    assert FigureReader()(0x7FFF_FFFF_1234_5678) == GpuFigures()


def test_cards_of_this_pc():
    reader = FigureReader()
    for card in topology.read_gpus():
        figures = reader(card.luid)
        assert figures.temperature is None or 0 < figures.temperature < 150
        assert figures.power is None or 0 < figures.power < 5
        assert figures.clock is None or 1e6 < figures.clock < 1e10
        if card.software:
            assert figures == GpuFigures()
