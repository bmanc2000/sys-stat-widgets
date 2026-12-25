from datetime import date, datetime

import pytest

from tests import fake_pcs
from tests.fake_pcs import GB
from winfo import month, view
from winfo.config import GadgetId
from winfo.model import Drive, Gpu, History, Memory, Network, Reading, Topology
from winfo.month import Month
from winfo.view import UNKNOWN, View, details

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


def test_google_calendar_links():
    day = date(2027, 1, 5)
    assert month.day_url(day) == "https://calendar.google.com/calendar/r/day/2027/1/5"
    assert month.month_url(day) == "https://calendar.google.com/calendar/r/month/2027/1/5"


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
    assert (d.title, d.text) == (text, "Thursday, December 24")


def test_cores_are_labelled_by_type():
    hybrid = view_of(fake_pcs.hybrid_32_threads(), Reading(time=1, cpu=0.5, threads=(0.5,) * 32))
    d = details(GadgetId.CPU, hybrid)
    assert d.title == "CPU 50%"
    assert [len(c) for c in d.columns] == [8, 8, 8]
    assert [c[0] for c in d.columns] == [("P1", "50%"), ("E1", "50%"), ("E9", "50%")]
    alike = details(GadgetId.CPU, view_of(fake_pcs.four_threads_no_gpu(), Reading(time=1)))
    assert alike.columns == ((("Core 1", UNKNOWN), ("Core 2", UNKNOWN)),)
    large = details(GadgetId.CPU, view_of(fake_pcs.workstation_128_threads(), Reading(time=1)))
    assert [len(c) for c in large.columns] == [16] * 4


def test_memory_and_video_memory_details():
    pc = fake_pcs.two_gpus()
    r = Reading(time=1, memory=Memory(16 * GB, 64 * GB), gpu=Gpu(fake_pcs.DEDICATED, 0.27, round(3.72 * GB)))
    v = view_of(pc, r)
    assert details(GadgetId.MEMORY, v).text == "16.0 GB used, 48.0 GB free"
    assert details(GadgetId.GPU, v).text == "3.7 of 12 GB video memory"
    shared = view_of(pc, Reading(time=1, gpu=Gpu(fake_pcs.INTEGRATED, 0.1, 2 * GB)))
    assert details(GadgetId.GPU, shared).text == "2.0 of 16.1 GB video and shared memory"
    assert details(GadgetId.MEMORY, shared).text == UNKNOWN


def test_drive_and_network_details():
    drives = (Drive("C", 1000 * GB, 661 * GB, 3.4 * MB, None),)
    readings = [Reading(time=float(t), network=Network(n * 125_000, 0), drives=drives) for t, n in enumerate((80, 12))]
    v = view_of(fake_pcs.four_threads_no_gpu(), *readings)
    assert details(GadgetId.DRIVES, v).table[1] == ("C", "661 GB", "34%", "3.4", UNKNOWN)
    assert details(GadgetId.NETWORK, v).table[1:] == (("Download", "12", "80"), ("Upload", "0", "0"))
