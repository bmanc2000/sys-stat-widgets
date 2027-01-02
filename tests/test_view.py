from datetime import date, datetime

import pytest

from sys_stat_widgets import view
from sys_stat_widgets.config import GadgetId
from sys_stat_widgets.model import Drive, Gpu, History, Memory, Reading, Topology
from sys_stat_widgets.month import Month
from sys_stat_widgets.view import UNKNOWN, View, details
from tests import fake_pcs
from tests.fake_pcs import GB

MB = 1024**2


def view_of(pc, *readings, now=datetime(2026, 12, 24, 15, 7), letters=()):  # noqa: DTZ001
    return View(now, Topology(pc.cores(), tuple(g for g in pc.gpu_list if not g.software)), History(readings), letters)


# --- months -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("when", "column", "days"),
    [((2026, 12), 2, 31), ((2026, 2), 0, 28), ((2028, 2), 2, 29), ((2027, 5), 6, 31)],
)
def test_month_grid(when, column, days):
    assert (Month(*when).first_column, Month(*when).days) == (column, days)


def test_moving_by_months_and_years():
    assert Month(2026, 12).move(1) == Month(2027, 1)
    assert Month(2026, 1).move(-1) == Month(2025, 12)
    assert Month(2026, 3).move(-12) == Month(2025, 3)
    assert Month(9999, 12).move(12) == Month(9999, 12)
    assert Month(1, 1).move(-1) == Month(1, 1)
    assert Month(9999, 12).days == 31


def test_months_around():
    assert Month(2026, 12).around() == (date(2026, 11, 1), date(2027, 2, 1))
    assert Month(9999, 12).around() == (date(9999, 11, 1), date.max)
    assert Month(1, 1).around() == (date(1, 1, 1), date(1, 3, 1))


# --- numbers ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "text"),
    [(None, UNKNOWN), (0, "0"), (0.04, "0"), (0.05, "0.1"), (4.26, "4.3"), (9.94, "9.9"), (9.95, "10"), (87.5, "88")],
)
def test_number(value, text):
    assert view.number(value) == text


def test_percent():
    assert [view.percent(v) for v in (None, 0, 0.005, 0.414, 1)] == [UNKNOWN, "0%", "1%", "41%", "100%"]


def test_series_puts_each_reading_in_its_second():
    readings = [Reading(time=t, memory=Memory(m, 100)) for t, m in ((10.0, 10), (11.02, 20), (14.0, 30), (14.6, 40))]
    series = view_of(fake_pcs.four_threads_no_gpu(), *readings).series(view.memory_load)
    assert len(series) == 60
    assert series[-6:] == (0.1, 0.2, None, None, 0.3, 0.4)
    assert set(series[:-6]) == {None}


def test_series_is_limited_to_a_minute():
    readings = [Reading(time=float(t), cpu=t / 100) for t in range(80)]
    series = view_of(fake_pcs.four_threads_no_gpu(), *readings).series(lambda r: r.cpu)
    assert series == tuple(t / 100 for t in range(20, 80))


def test_chosen_drives():
    drives = tuple(Drive(letter, 100 * GB, 50 * GB, 1.0 * MB, 2.0 * MB) for letter in "CDEFGHI")
    pc = fake_pcs.four_threads_no_gpu()
    everything = view_of(pc, Reading(time=1, drives=drives))
    assert [d.letter for d in everything.drives] == list("CDEFGH")
    assert everything.disk_read(everything.reading) == 6
    chosen = view_of(pc, Reading(time=1, drives=drives), letters=("I", "X", "C"))
    assert [d.letter for d in chosen.drives] == ["I", "C"]
    assert chosen.disk_write(chosen.reading) == 4


def test_large_pc_shows_cores_instead_of_threads():
    pc = fake_pcs.workstation_128_threads()
    marks, efficient = view_of(pc, Reading(time=1, threads=(0.2, 0.4) * 64)).core_marks()
    assert efficient == ()
    assert marks == pytest.approx((0.3,) * 64)


def test_marks_are_grouped_by_core_type():
    pc = fake_pcs.hybrid_efficiency_first()
    assert view_of(pc, Reading(time=1, threads=(0.8, 0.9, 0.1, 0.2))).core_marks() == ((0.8, 0.9), (0.1, 0.2))


# --- flyout texts -----------------------------------------------------------------------------


@pytest.mark.parametrize(("hour", "text"), [(0, "12:07 AM"), (9, "9:07 AM"), (12, "12:07 PM"), (15, "3:07 PM")])
def test_clock_details(hour, text):
    now = datetime(2026, 12, 24, hour, 7)  # noqa: DTZ001
    d = details(GadgetId.CLOCK, view_of(fake_pcs.four_threads_no_gpu(), now=now))
    assert (d.title, d.text) == (text, "Thursday, December 24\nWeek 52")


def test_cores_are_labelled_by_type():
    hybrid = view.core_groups(view_of(fake_pcs.hybrid_32_threads()).topology)
    assert [len(group) for group in hybrid] == [8, 16]
    assert (hybrid[0][0], hybrid[1][0], hybrid[1][-1]) == ((0, "P1"), (8, "E1"), (23, "E16"))
    alike = view.core_groups(view_of(fake_pcs.four_threads_no_gpu()).topology)
    assert alike == [[(0, "Core 1"), (1, "Core 2")]]


def test_memory_and_video_memory_details():
    pc = fake_pcs.two_gpus()
    r = Reading(time=1, memory=Memory(16 * GB, 64 * GB), gpu=Gpu(fake_pcs.DEDICATED, 0.27, round(3.72 * GB)))
    v = view_of(pc, r)
    assert details(GadgetId.MEMORY, v).text == "16.0 GB used, 48.0 GB free"
    assert view.video_memory(r) == ("Video memory", "3.7 of 12 GB")
    shared = view_of(pc, Reading(time=1, gpu=Gpu(fake_pcs.INTEGRATED, 0.1, 2 * GB)))
    assert view.video_memory(shared.reading) == ("Video and shared memory", "2.0 of 16.1 GB")
    assert view.video_memory(Reading(time=1)) == ("Video memory", UNKNOWN)
    assert details(GadgetId.MEMORY, shared).text == UNKNOWN


def test_drive_details():
    drives = (Drive("C", 1000 * GB, 661 * GB, 3.4 * MB, None),)
    v = view_of(fake_pcs.four_threads_no_gpu(), Reading(time=1, drives=drives))
    assert details(GadgetId.DRIVES, v).table[1] == ("C", "661 GB", "34%", "3.4", UNKNOWN)


def test_memory_and_drive_details_with_everything_known():
    memory = Memory(26 * GB, 64 * GB, free=16 * GB, committed=38 * GB, commit_limit=70 * GB)
    drives = (Drive("C", 1000 * GB, 661 * GB, 0, 0, busy=0.12), Drive("D", 1000 * GB, 661 * GB, 0, 0))
    v = view_of(fake_pcs.four_threads_no_gpu(), Reading(time=1, memory=memory, drives=drives))
    assert details(GadgetId.MEMORY, v).table == (
        ("", "Size"),
        ("Free, used as a cache", "22.0 GB"),
        ("Free and empty", "16.0 GB"),
        ("Committed", "38.0 GB of 70.0 GB"),
    )
    assert [row[-1] for row in details(GadgetId.DRIVES, v).table] == ["Busy", "12%", UNKNOWN]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, UNKNOWN),
        (0, "0 MB"),
        (412 * MB, "412 MB"),
        (999 * MB, "999 MB"),
        (1000 * MB, "1.0 GB"),
        (14.24 * GB, "14.2 GB"),
        (661 * GB, "661 GB"),
        (1.84 * 1024 * GB, "1.8 TB"),
    ],
)
def test_size(value, text):
    assert view.size(value) == text


@pytest.mark.parametrize(
    ("value", "text"),
    [(1e9, "1 Gbps"), (2.5e9, "2.5 Gbps"), (1e10, "10 Gbps"), (866.7e6, "867 Mbps"), (1e8, "100 Mbps")],
)
def test_bit_rate(value, text):
    assert view.bit_rate(value) == text


@pytest.mark.parametrize(
    ("seconds", "text"), [(30, "0 min"), (59 * 60, "59 min"), (3 * 3600 + 61, "3 h 1 min"), (76 * 3600, "3 d 4 h")]
)
def test_duration(seconds, text):
    assert view.duration(seconds) == text


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("NVIDIA GeForce RTX 4070 Ti", "RTX 4070 Ti"),
        ("AMD Radeon RX 7800 XT", "Radeon RX 7800 XT"),
        ("Intel(R) UHD Graphics 770", "UHD Graphics 770"),
        ("Something", "Something"),
    ],
)
def test_short_names_of_graphics_cards(name, text):
    assert view.short_gpu_name(name) == text
