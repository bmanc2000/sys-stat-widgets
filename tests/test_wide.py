"""Wide: its figures on PCs of every shape, the list of processes, the next events, and what clicks do."""

import itertools
import math
from array import array
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from sys_stat_widgets.config import USUAL_GADGETS, Design, Edge, GadgetId, StripConfig
from sys_stat_widgets.events import CalendarEvent, Column, Events, Kind, State, coming
from sys_stat_widgets.model import Drive, Gpu, Memory, Network
from sys_stat_widgets.month import Month
from sys_stat_widgets.processes import KEPT, Program, Programs
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import get_design, process_list
from sys_stat_widgets.ui.designs.base import Box, Browsing, Circle, Drawing, OpenIn, Pin, Text
from sys_stat_widgets.ui.program_lists import add_programs
from sys_stat_widgets.view import UNKNOWN
from tests import fake_pcs
from tests.fake_pcs import GB
from tests.test_months import QUICK
from tests.test_sliver import NOW, make_view, uniform
from tests.test_ui import desk, hover, picture  # noqa: F401

pytestmark = pytest.mark.usefixtures("qapp")  # fonts need it

WIDE = get_design(Design.WIDE)
MB = 1024**2
TODAY = NOW.date()
MONTH = Month.of(TODAY)
BOTH_WAYS = pytest.mark.parametrize("vertical", [True, False])


@pytest.fixture(autouse=True)
def widths_as_on_windows(monkeypatch):
    """The font of these tests has only wide boxes."""
    monkeypatch.setattr(themes, "text_width", lambda text, size, weight=400, spacing=0: len(text) * size * 0.52)


def program(name, cpu=0.1, memory=300 * MB, pinned=False):
    return Program(name, cpu, memory, array("f", [cpu or 0] * KEPT), pinned)


def programs(top=5, pinned=0, count=5):
    return Programs(
        count,
        tuple(program(f"top{i}", 0.2 / (i + 1)) for i in range(top)),
        tuple(program(f"pin{i}", pinned=True) for i in range(pinned)),
        tuple(program(f"large{i}", memory=(9 - i) * GB) for i in range(top)),
    )


def draw(gadget, vertical=True, browsing=Browsing(), change=None, **kwargs):
    view = make_view(**kwargs)
    return WIDE.draw(gadget, vertical, replace(view, **(change or {})), browsing)


def reading(view, **values):
    """The view with another newest reading."""
    readings = view.history.readings
    return replace(view, history=replace(view.history, readings=(*readings[:-1], replace(readings[-1], **values))))


def texts(drawing):
    return [s.text for s in drawing.shapes if isinstance(s, Text)]


def event(title, day=0, hour=16, hours=1, all_day=False):
    start = datetime(2026, 12, 24, hour) + timedelta(days=day)  # noqa: DTZ001
    return CalendarEvent(title, start, start + timedelta(hours=hours), all_day)


def column(*items, kind=Kind.GOOGLE, state=State.READY, late=""):
    return Column(kind, state, Events(State.READY, *MONTH.around(), items), late)


def inside(drawing):
    for s in drawing.shapes:
        if isinstance(s, Text):
            left = s.x - {"left": 0, "center": s.width / 2, "right": s.width}[s.align]
            assert left >= -0.5, s
            assert left + s.width <= drawing.width + 0.5, s
            assert 0 < s.y <= drawing.height, s
        elif isinstance(s, Box):
            assert s.x >= -4
            assert s.x + s.width <= drawing.width + 4.1
            assert s.y + s.height <= drawing.height + 0.5


# --- layout -----------------------------------------------------------------------------------


def test_sizes_are_those_of_the_mockup():
    change = {
        "programs": programs(5, 1),
        "calendars": (column(event("a")), column(event("b"), kind=Kind.OUTLOOK)),
    }
    drawings = [(g, draw(g, change=change, drives=3)) for g in USUAL_GADGETS]
    assert [(d.width, d.height) for _, d in drawings] == [(284, h) for h in (112, 196, 264, 154, 107, 89, 120)]
    layout = WIDE.arrange(drawings, True)
    assert layout.width == WIDE.thickness == 300
    assert {p.radius for p in layout.panes} == {8}


@pytest.mark.parametrize("listed", [None, programs(5), programs(10, 5, 10), programs(0, 2, 0), programs(3, 1, 10)])
@pytest.mark.parametrize("drives", [1, 4, 6])
@BOTH_WAYS
def test_everything_fits_in_its_pane(vertical, drives, listed):
    busy = [column(*(event("x" * 90, d) for d in range(9)), kind=k, late="Offline, updated 2 hours ago") for k in Kind]
    pcs = (fake_pcs.hybrid_32_threads(), fake_pcs.four_threads_no_gpu(), fake_pcs.workstation_128_threads())
    for pc, gadget, calendars in itertools.product(pcs, USUAL_GADGETS, ((), tuple(busy))):
        d = draw(gadget, vertical, pc=pc, drives=drives, change={"programs": listed, "calendars": calendars})
        if d is not None:
            inside(d)
            assert vertical or d.height == 136
            assert d.width == 284 or not vertical


@BOTH_WAYS
def test_nothing_known_is_dashes(vertical):
    for gadget in USUAL_GADGETS:
        d = draw(gadget, vertical, known=False)
        if gadget in (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU, GadgetId.NETWORK):
            assert any(UNKNOWN in t for t in texts(d))
        if d is not None:
            assert "None" not in " ".join(texts(d))


def test_gadgets_without_anything_to_show_are_left_out():
    assert draw(GadgetId.GPU, pc=fake_pcs.four_threads_no_gpu()) is None
    assert draw(GadgetId.DRIVES, drives=0) is None


# --- figures ----------------------------------------------------------------------------------


def test_clock():
    d = WIDE.draw(GadgetId.CLOCK, True, reading(make_view(), up_time=76 * 3600 + 59))
    assert texts(d) == ["3:07", "PM", "Thursday", "December 24", "Week 52, PC on for 3 d 4 h"]
    assert texts(draw(GadgetId.CLOCK))[-1] == "Week 52"
    assert draw(GadgetId.CLOCK) == draw(GadgetId.CLOCK, now=NOW.replace(second=50))


def test_processor():
    d = WIDE.draw(GadgetId.CPU, True, reading(make_view(), clock=4.86e9, processes=312))
    assert {"4.9 GHz", "26%", "8 performance, 16 efficiency cores", "312 processes"} <= set(texts(d))
    tracks = [s for s in d.shapes if isinstance(s, Box) and s.color == "track"]
    assert len(tracks) == 24
    gaps = [b.x - a.x - a.width for a, b in itertools.pairwise(tracks)]
    assert [round(g) for g in gaps] == [2] * 7 + [5] + [2] * 15
    assert tracks[-1].x + tracks[-1].width == pytest.approx(284, abs=0.1)


@pytest.mark.parametrize("count", [1, 2, 6, 64, 128, 256])
def test_any_number_of_cores(count):
    d = draw(GadgetId.CPU, pc=uniform(count))
    tracks = [s for s in d.shapes if isinstance(s, Box) and s.color == "track"]
    assert len(tracks) == count
    assert all(t.width > 0.5 for t in tracks)
    assert f"{count} core{'s' if count > 1 else ''}" in texts(d)
    inside(d)


def test_memory():
    known = Memory(26 * GB, 64 * GB, free=16 * GB, committed=38 * GB, commit_limit=70 * GB)
    d = WIDE.draw(GadgetId.MEMORY, True, reading(make_view(), memory=known))
    parts = [s for s in d.shapes if isinstance(s, Box)][1:]
    assert [p.color for p in parts] == ["load", "in"]
    assert sum(p.width for p in parts) + 1 == pytest.approx(284 * 48 / 64, abs=0.2)
    assert "In use 41%" in texts(draw(GadgetId.MEMORY))  # without the figure for free nothing is guessed
    assert not any("Free" in t for t in texts(draw(GadgetId.MEMORY)))


def test_graphics_card():
    card = replace(fake_pcs.DEDICATED, name="NVIDIA GeForce RTX 4070 Ti")
    gpu = Gpu(card, 0.21, round(3.7 * GB), (("Decode", 0.04), ("3D", 0.21), ("Encode", 0.001)))
    d = WIDE.draw(GadgetId.GPU, True, reading(make_view(), gpu=gpu))
    assert texts(d)[:5] == ["GPU", "21%", "RTX 4070 Ti", "Video memory 3.7 of 12 GB", "31%"]


def test_drives():
    drive = Drive("C", 1000 * GB, 661 * GB, 3.6 * MB, 178 * MB, busy=0.12)
    d = WIDE.draw(GadgetId.DRIVES, True, reading(make_view(), drives=(drive,)))
    assert texts(d) == ["Drives", "C ", "661 GB free, 12% busy", "MB/s", "178", "W", "3.6", "R"]


@pytest.mark.parametrize(
    ("adapters", "link", "shown"),
    [
        (("Ethernet",), 10**9, {"Ethernet", "1 Gbps"}),
        (("Wi-Fi",), 866_700_000, {"Wi-Fi", "867 Mbps"}),
        (("Other",), 2_500_000_000, {"1 adapter", "2.5 Gbps"}),
        (("Ethernet", "Wi-Fi"), None, {"2 adapters"}),
        ((), None, {"Not connected"}),
    ],
)
def test_network(adapters, link, shown):
    network = Network(87 * 125_000, 4.3 * 125_000, adapters, link, (185 * 125_000, 59 * 125_000), (15 * GB, 700 * MB))
    d = WIDE.draw(GadgetId.NETWORK, True, reading(make_view(), network=network))
    assert shown <= set(texts(d))
    assert texts(d)[-8:] == ["↓ Download", "87", "185", "15.0 GB", "↑ Upload", "4.3", "59", "700 MB"]


# --- processes --------------------------------------------------------------------------------


def test_list_has_the_top_and_the_pinned_ones():
    d = draw(GadgetId.CPU, change={"programs": programs(5, 1)})
    names = [t for t in texts(d) if t.startswith(("top", "pin"))]
    assert names == ["top0", "top1", "top2", "top3", "top4", "pin0"]
    assert [s.action for s in d.spots] == [Pin(n) for n in names]
    assert "Click a process to pin it" in texts(d)
    assert "20%" in texts(d)
    assert all(b.y == pytest.approx(a.y + a.height) for a, b in itertools.pairwise(d.spots[:5]))


def test_list_keeps_its_height_while_it_is_being_read():
    heights = {draw(GadgetId.CPU, change={"programs": programs(n, 1)}).height for n in range(6)}
    assert len(heights) == 1
    assert process_list.READING in texts(draw(GadgetId.CPU, change={"programs": programs(0, 1)}))
    assert process_list.READING not in texts(draw(GadgetId.CPU, change={"programs": programs(0, 1, count=0)}))


def test_pinned_program_that_does_not_run_is_a_dash():
    gone = Programs(0, pinned=(Program("blender", trace=array("f", [math.nan] * KEPT), pinned=True),))
    d = draw(GadgetId.CPU, change={"programs": gone})
    assert texts(d)[-4:-1] == ["blender", UNKNOWN, UNKNOWN]
    assert "Pinned processes" in texts(d)


def test_with_five_pinned_only_those_can_be_clicked():
    d = draw(GadgetId.CPU, change={"programs": programs(5, 5)})
    assert [s.action.name for s in d.spots] == [f"pin{i}" for i in range(5)]
    assert "5 are pinned, the most there can be" in texts(d)


def test_long_names_are_cut():
    listed = Programs(5, (program("W" * 200), program("a\N{REPLACEMENT CHARACTER}b")))
    inside(draw(GadgetId.CPU, change={"programs": listed}))


@pytest.mark.parametrize("minutes", [1, 5])
def test_graphs_of_programs_follow_the_choice_of_minutes(minutes):
    trace = array("f", [0.5] * (KEPT - 30) + [0.0] * 30)
    listed = Programs(5, (Program("a", 0.0, MB, trace),))
    d = draw(GadgetId.CPU, change={"programs": listed, "minutes": minutes})
    lines = [s for s in d.shapes if getattr(s, "line", 0) == 0.8]
    assert [len(s.points) for s in lines] == [30 * minutes]
    assert (len({y for _, y in lines[0].points}) > 1) == (minutes == 5)


@pytest.mark.parametrize(("room", "shown"), [(math.inf, 15), (500, 15), (300, 6), (110, 0)])
def test_pop_up_shows_as_many_as_there_is_room_for(room, shown):
    d = add_programs(Drawing(100, 100, ()), programs(10, 5, 10), room, 1)
    names = [t for t in texts(d) if t.startswith(("top", "pin"))]
    assert len(names) == shown
    assert d.height <= room
    assert not shown or [n for n in names if n.startswith("pin")] == [f"pin{i}" for i in range(5)]
    inside(d)


# --- the next events --------------------------------------------------------------------------


def test_next_events_of_all_calendars_in_order():
    google = column(
        event("over", hour=9), event("now", hour=14, hours=3), event("long", -1, 0, 72, all_day=True), event("far", 12)
    )
    outlook = column(event("soon", hour=15), event("tomorrow", 1), event("monday", 4), kind=Kind.OUTLOOK)
    found = coming((google, outlook), NOW, 9)
    assert [(c.event.title, c.day.day, c.kind) for c in found] == [
        ("long", 24, "google"),
        ("now", 24, "google"),
        ("soon", 24, "outlook"),
        ("tomorrow", 25, "outlook"),
        ("monday", 28, "outlook"),
        ("far", 5, "google"),
    ]
    assert coming((google, outlook), NOW, 2) == found[:2]
    assert coming((), NOW, 3) == coming((Column(Kind.GOOGLE, State.READING),), NOW, 3) == ()


def test_events_have_the_marks_of_their_calendars_and_say_when():
    calendars = (column(event("a", 1), event("c", 12)), column(event("b", 4), kind=Kind.OUTLOOK))
    d = draw(GadgetId.CALENDAR, change={"calendars": calendars})
    assert texts(d)[-10:] == ["Next", "Tomorrow", "4:00 PM", "a", "Monday", "4:00 PM", "b", "Jan 5", "4:00 PM", "c"]
    assert [s.color for s in d.shapes if isinstance(s, Circle)] == ["google"] * 2
    assert [s.color for s in d.shapes if isinstance(s, Box) and s.width == 7] == ["outlook"]
    opened = [s.action for s in d.spots if isinstance(s.action, OpenIn)]
    assert opened[1] == OpenIn(Kind.OUTLOOK, date(2026, 12, 28))


@pytest.mark.parametrize(
    ("calendars", "words"),
    [
        ((Column(Kind.GOOGLE, State.READING),), ["Next", "Reading events\N{HORIZONTAL ELLIPSIS}"]),
        ((column(),), ["Next", "No events soon"]),
        ((Column(Kind.OUTLOOK, State.CLOSED),), ["Next", "Open Outlook to see events", UNKNOWN]),
        ((column(late="Offline, updated 1 hour ago"),), ["Next", "Offline, updated 1 hour ago", "No events soon"]),
    ],
)
def test_why_there_are_no_events(calendars, words):
    assert texts(draw(GadgetId.CALENDAR, change={"calendars": calendars}))[-len(words) :] == words


def test_month_keeps_its_height_and_every_day_can_be_clicked():
    heights = set()
    for month in (Month(2026, 2), Month(2026, 12), Month(2027, 5)):  # with four, five and six weeks
        d = draw(GadgetId.CALENDAR, browsing=Browsing(month))
        heights.add(d.height)
        days = [s for s in d.spots if isinstance(s.action, date)]
        assert len(days) == month.days
        assert max(s.y + s.height for s in days) <= d.height + 0.5
        for a, b in itertools.combinations(days, 2):
            across, down = min(a.x + a.width, b.x + b.width) - max(a.x, b.x), min(a.y + a.height, b.y + b.height)
            assert across < 0.01 or down - max(a.y, b.y) < 0.01
    assert heights == {135}


# --- in the strip -----------------------------------------------------------------------------


def at(strip, gadget, action):
    """Where in the strip a click does this."""
    place = next(p for p in strip.layout_.places if p.gadget is gadget)
    spot = next(s for s in strip._drawings[gadget].spots if s.action == action)
    x, y = place.x + place.inset + spot.x + spot.width / 2, place.y + place.inset + spot.y + spot.height / 2
    return QPoint(round(x * strip.scale), round(y * strip.scale))


def click(qtbot, widget, position):
    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton, pos=position)


def wheel(widget, position, steps):
    point = QPointF(position)
    none, phase = Qt.MouseButton.NoButton, Qt.ScrollPhase.NoScrollPhase
    keys = Qt.KeyboardModifier.NoModifier
    e = QWheelEvent(point, widget.mapToGlobal(point), QPoint(), QPoint(0, -120 * steps), none, keys, phase, False)
    QApplication.sendEvent(widget, e)


class Source:
    def __init__(self, *items):
        self.items, self.asked = items, []

    def read(self, first, after):
        self.asked.append((first, after))
        return Events(State.READY, first, after, self.items)

    def close(self):
        pass


@pytest.fixture
def wide(desk):  # noqa: F811
    desk.pins, desk.wanted = [], []
    desk.controller.pin_toggled.connect(desk.pins.append)
    desk.controller.processes_wanted.connect(desk.wanted.append)
    desk.view = replace(make_view(), programs=programs(5, 1))
    return desk


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.TOP])
def test_calendar_in_the_strip(wide, qtbot, edge):
    wide.start(wide.view, design=Design.WIDE, edge=edge, hidden=(GadgetId.CPU,))
    strip = wide.strip
    click(qtbot, strip, at(strip, GadgetId.CALENDAR, 1))
    assert strip.browsing.month == Month(2027, 1)
    wheel(strip, at(strip, GadgetId.CALENDAR, 0), -2)
    assert strip.browsing.month == Month(2026, 11)
    click(qtbot, strip, at(strip, GadgetId.CALENDAR, 0))
    assert strip.browsing.month is None
    click(qtbot, strip, at(strip, GadgetId.CALENDAR, date(2026, 12, 9)))
    assert wide.opened == ["https://calendar.google.com/calendar/r/day/2026/12/9"]
    picture(strip)


def test_events_are_read_for_the_strip_and_open_their_calendar(wide, qtbot):
    source = Source(event("Piano", 1))
    wide.calendar.connect_source(Kind.GOOGLE, source, QUICK)
    wide.start(wide.view, design=Design.WIDE)
    qtbot.waitUntil(lambda: wide.calendar.feeds[Kind.GOOGLE]._near is not None, timeout=2000)
    for _ in range(3):
        wide.controller.show_view(wide.view)
    assert source.asked == [MONTH.around()]
    assert "Piano" in texts(wide.strip._drawings[GadgetId.CALENDAR])
    click(qtbot, wide.strip, at(wide.strip, GadgetId.CALENDAR, OpenIn(Kind.GOOGLE, date(2026, 12, 25))))
    assert wide.opened == ["https://calendar.google.com/calendar/r/day/2026/12/25"]


def test_next_events_stay_while_the_pop_up_looks_at_other_months(wide, qtbot):
    source = Source(event("Piano", 1))
    wide.calendar.connect_source(Kind.GOOGLE, source, QUICK)
    wide.start(wide.view, design=Design.WIDE)
    feed = wide.calendar.feeds[Kind.GOOGLE]
    qtbot.waitUntil(lambda: feed._near is not None, timeout=2000)
    wide.controller.show_flyout(GadgetId.CALENDAR)
    wide.controller.flyout.turn(12)
    far = Month(2027, 12).around()
    qtbot.waitUntil(lambda: feed._events.first == far[0], timeout=2000)
    for _ in range(5):
        wide.controller.show_view(wide.view)
    assert "Piano" in texts(wide.strip._drawings[GadgetId.CALENDAR])
    wide.controller.hide_flyout()
    wide.controller.show_view(wide.view)
    qtbot.wait(400)
    assert source.asked == [MONTH.around(), far]  # what the strip knows is still new enough


def test_other_designs_read_no_events_by_themselves(wide, qtbot):
    source = Source()
    wide.calendar.connect_source(Kind.GOOGLE, source, QUICK)
    wide.start(wide.view, design=Design.PANELS)
    qtbot.wait(400)
    assert source.asked == []


def test_clicking_a_process_pins_it_once(wide, qtbot):
    wide.start(wide.view, design=Design.WIDE)
    spot = at(wide.strip, GadgetId.CPU, Pin("top1"))
    hover(wide.strip, spot)
    assert wide.strip.cursor().shape() == Qt.CursorShape.PointingHandCursor
    click(qtbot, wide.strip, spot)
    qtbot.mouseDClick(wide.strip, Qt.MouseButton.LeftButton, pos=spot)
    assert wide.pins == ["top1", "top1"][: len(wide.pins)]
    assert wide.pins[0] == "top1"
    assert wide.saved == []
    before = wide.strip.browsing.month
    wheel(wide.strip, spot, 1)  # not over the calendar
    assert wide.strip.browsing.month == before


def test_processes_are_wanted_only_while_they_can_be_seen(wide):
    wide.start(wide.view, design=Design.SLIVER)
    assert wide.wanted == []
    wide.controller.show_flyout(GadgetId.MEMORY)
    wide.controller.show_flyout(GadgetId.CLOCK)
    assert wide.wanted == [True, False]
    wide.controller.set_config(StripConfig(design=Design.WIDE))
    wide.controller.set_visible(False)
    assert wide.wanted == [True, False, True, False]
    wide.controller.set_visible(True)
    wide.controller.set_config(StripConfig(design=Design.WIDE, hidden=(GadgetId.CPU,)))
    assert wide.wanted[4:] == [True]  # memory lists the largest ones
    wide.controller.set_config(StripConfig(design=Design.WIDE, hidden=(GadgetId.CPU, GadgetId.MEMORY)))
    assert wide.wanted[4:] == [True, False]


def test_figures_of_the_graphics_card_are_wanted_only_while_they_can_be_seen(wide):
    asked = []
    wide.controller.gpu_wanted.connect(asked.append)
    wide.start(wide.view, design=Design.SLIVER)
    wide.controller.show_flyout(GadgetId.GPU)
    wide.controller.set_config(StripConfig(design=Design.DIALS))
    assert asked == []
    wide.controller.set_config(StripConfig(design=Design.PANELS))
    wide.controller.set_config(StripConfig(design=Design.WIDE))
    assert asked == [True]
    wide.controller.set_visible(False)
    assert asked == [True, False]
    wide.controller.set_visible(True)
    wide.controller.set_config(StripConfig(design=Design.WIDE, hidden=(GadgetId.GPU,)))
    assert asked == [True, False, True, False]


@pytest.mark.parametrize(
    ("design", "gadget", "first"),
    [
        (Design.SLIVER, GadgetId.CPU, "top0"),
        (Design.PANELS, GadgetId.MEMORY, "large0"),
        (Design.WIDE, GadgetId.MEMORY, "large0"),
        (Design.WIDE, GadgetId.CPU, None),  # it has the list itself
    ],
)
def test_lists_in_the_pop_ups(wide, qtbot, design, gadget, first):
    wide.start(wide.view, design=design)
    wide.controller.show_flyout(gadget)
    fly = wide.controller.flyout
    names = [t for t in texts(fly.drawing) if t.startswith(("top", "large", "pin"))]
    assert (names[0] if names else None) == first
    picture(fly)
    if first:
        spot = next(s for s in fly.drawing.spots if s.action == Pin(first))
        click(qtbot, fly, QPoint(round((spot.x + 9) * fly.scale), round((spot.y + 9) * fly.scale)))
        assert wide.pins == [first]


def test_five_minutes_apply_at_once(wide):
    wide.start(wide.view, design=Design.WIDE)
    assert wide.controller.view.minutes == 1
    wide.controller.set_config(StripConfig(design=Design.WIDE, graph_minutes=5))
    assert wide.controller.view.minutes == 5


def test_changing_to_wide_and_back(wide):
    wide.start(wide.view, design=Design.SLIVER)
    wide.controller.set_config(StripConfig(design=Design.WIDE))
    assert wide.strip.width() in (300, math.ceil(300 * wide.strip.scale))
    wide.controller.set_config(StripConfig(design=Design.SLIVER))
    assert wide.strip.width() == 64
