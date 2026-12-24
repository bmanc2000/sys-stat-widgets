"""The Windows calls themselves, on whatever PC runs the tests (including CI runners without a graphics card)."""

import time

import pytest

from winfo.sensors import pdh, topology
from winfo.sensors.sampler import Sampler
from winfo.sensors.source import WindowsSource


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
        time.sleep(0.3)
        r = sampler.sample()
    finally:
        sampler.close()
    assert 0 <= r.cpu <= 1
    assert all(0 <= load <= 1 for load in r.threads)
    assert r.memory is not None
    assert "C" in [d.letter for d in r.drives]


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
