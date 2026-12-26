"""The Windows calls themselves, on whatever PC runs the tests (including CI runners without a graphics card)."""

import time

import pytest

from sys_stat_widgets.sensors import pdh, topology
from sys_stat_widgets.sensors.sampler import Sampler
from sys_stat_widgets.sensors.source import WindowsSource


def test_cores_cover_every_thread_once():
    import os

    threads = [t for core in topology.read_cores() for t in core.threads]
    assert len(threads) == len(set(threads))
    assert len(threads) == os.cpu_count()


def test_memory_and_drives():
    memory = topology.read_memory()
    assert 0 < memory.used < memory.total
    assert "C" in topology.read_drive_letters()
    total, free = topology.read_drive_space("C")
    assert 0 <= free < total
    unused = next(c for c in "BQXYZ" if c not in topology.read_drive_letters())
    assert topology.read_drive_space(unused) is None


def test_graphics_cards_and_network_adapters_can_be_listed():
    assert all(g.name and g.luid for g in topology.read_gpus())
    assert all(a.name for a in topology.read_network_adapters())


def test_two_samples_give_rates():
    sampler = Sampler(WindowsSource())
    try:
        assert sampler.sample().cpu is None
        time.sleep(1)  # over a shorter time an idle thread's load is often unknown
        r = sampler.sample()
    finally:
        sampler.close()
    assert 0 <= r.cpu <= 1
    assert all(0 <= load <= 1 for load in r.threads)
    assert r.memory.modified > 0
    assert r.memory.kernel > 0
    assert r.memory.paging >= 0
    assert "C" in [d.letter for d in r.drives]


def _collected(*moments):
    """Collections that take no time."""
    return iter([(at, at) for at in moments]).__next__


class RawPdh:
    """Stands in for pdh.dll: raw idle time and timestamp per processor."""

    def __init__(self, *samples):
        self.samples = list(samples)

    def PdhGetRawCounterArrayW(self, _handle, size, count, buffer):
        rows = self.samples.pop(0)
        self.names = [pdh.ctypes.create_unicode_buffer(name) for name in rows]
        data = b"".join(
            pdh._RAW_ITEM.pack(pdh.ctypes.addressof(name), 0, *values, 0)
            for name, values in zip(self.names, rows.values(), strict=True)
        )
        buffer[: len(data)] = data
        count.value = len(rows)
        return 0


def test_processor_idle_for_longer_than_the_time_passed_does_not_hide_the_others():
    raw = RawPdh(
        {"0,0": (0, 1000), "0,1": (0, 1000), "_Total": (0, 1000)},
        {"0,0": (1200, 2000), "0,1": (250, 2000), "_Total": (1100, 2000), "0,2": (5, 2000)},
    )
    counter = pdh.Counter(raw, None, "test", _collected(50.0, 50.0001))
    assert counter.busy_percent() is None
    result = counter.busy_percent()
    assert result["0,0"] == pytest.approx(-20)
    assert result["0,1"] == pytest.approx(75)
    assert result["0,2"] is None  # seen for the first time


def test_a_collection_that_takes_long_still_gives_a_load():
    second = 10_000_000
    raw = RawPdh({"0,0": (0, 50 * second)}, {"0,0": (0, int(51.4 * second))})  # stamped as the first one began
    counter = pdh.Counter(raw, None, "test", iter([(7.0, 7.4), (8.4, 8.41)]).__next__)
    counter.busy_percent()
    assert counter.busy_percent()["0,0"] == pytest.approx(100)


@pytest.mark.parametrize(("stamp_seconds", "known"), [(1, True), (1.15, True), (2, False), (0.5, False), (-1, False)])
def test_correcting_the_pc_clock_gives_no_false_load(stamp_seconds, known):
    second = 10_000_000
    raw = RawPdh(
        {"0,0": (0, 50 * second)},
        {"0,0": (second, int((50 + stamp_seconds) * second))},
        {"0,0": (2 * second, int((51 + stamp_seconds) * second))},
    )
    counter = pdh.Counter(raw, None, "test", _collected(7.0, 8.0, 9.0))
    counter.busy_percent()
    assert (counter.busy_percent() is not None) == known
    assert counter.busy_percent()["0,0"] == pytest.approx(0)


@pytest.mark.parametrize(
    ("dedicated", "shared", "total", "shares"),
    [
        (128 * 1024**2, 16 * 1024**3, 16 * 1024**3 + 128 * 1024**2, True),
        (12 * 1024**3, 32 * 1024**3, 12 * 1024**3, False),
    ],
)
def test_memory_of_graphics_cards_with_and_without_their_own(dedicated, shared, total, shares):
    gpu = topology.describe_gpu(topology._AdapterDesc1(DedicatedVideoMemory=dedicated, SharedSystemMemory=shared))
    assert (gpu.memory_total, gpu.shares_memory, gpu.software) == (total, shares, False)


def test_unknown_counter_is_logged_not_raised(caplog):
    query = pdh.Query()
    try:
        assert query.add(r"\No Such Object(*)\Nothing") is None
    finally:
        query.close()
        query.close()  # harmless
    assert "No Such Object" in caplog.text


def test_buffer_grows_to_fit():
    query = pdh.Query()
    try:
        counter = query.add(r"\Process(*)\ID Process")
        counter._buffer = pdh.ctypes.create_string_buffer(8)
        assert query.collect()
        assert len(counter.values()) > 5
    finally:
        query.close()


def test_without_performance_counters_the_other_readings_work(monkeypatch, caplog):
    def fail():
        raise OSError("broken")

    monkeypatch.setattr(pdh, "Query", fail)
    sampler = Sampler(WindowsSource())
    r = sampler.sample()
    sampler.close()
    assert r.memory is not None
    assert r.drives
    assert r.cpu is None
    assert "broken" in caplog.text


@pytest.mark.parametrize("function", [topology.read_gpus, topology.read_network_adapters, topology.read_cores])
def test_missing_windows_library_gives_an_empty_answer(monkeypatch, function):
    def fail(*_args, **_kwargs):
        raise OSError("not found")

    monkeypatch.setattr(topology.ctypes, "WinDLL", fail)
    assert function() == ()


def test_idle_instances_can_be_left_out():
    rows = {"idle": (0, 0.0), "busy": (0, 7.0), "new": (0xC0000BC6, 0.0)}
    names = [pdh.ctypes.create_unicode_buffer(name) for name in rows]

    class FormattedPdh:
        def PdhGetFormattedCounterArrayW(self, _handle, _format, _size, count, buffer):
            data = b"".join(
                pdh._ITEM.pack(pdh.ctypes.addressof(name), *row) for name, row in zip(names, rows.values(), strict=True)
            )
            buffer[: len(data)] = data
            count.value = len(rows)
            return 0

    counter = pdh.Counter(FormattedPdh(), None, "test", _collected())
    assert counter.values() == {"idle": 0.0, "busy": 7.0, "new": None}
    assert counter.values(zeros=False) == {"busy": 7.0}
