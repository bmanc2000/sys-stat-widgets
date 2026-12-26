"""Shapes of Panels and Dials: the mockup's numbers on the mockup's PC, and sensible ones on others."""

import itertools
from datetime import date, datetime

import pytest

from sys_stat_widgets.config import Design, GadgetId
from sys_stat_widgets.model import History, Memory, Reading, Topology
from sys_stat_widgets.month import Month
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Arc, Box, Browsing, Line, Path, Text
from sys_stat_widgets.view import UNKNOWN, View
from tests import fake_pcs
from tests.fake_pcs import GB
from tests.test_sliver import GADGETS, NOW, make_view, texts, uniform

PANELS, DIALS = get_design(Design.PANELS), get_design(Design.DIALS)
BOTH = pytest.mark.parametrize("design", [PANELS, DIALS])
BOTH_WAYS = pytest.mark.parametrize("vertical", [True, False])
BROWSING = Browsing()


def draw(design, gadget, vertical=True, browsing=BROWSING, **kwargs):
    return design.draw(gadget, vertical, make_view(**kwargs), browsing)


def layout_of(design, vertical):
    return design.arrange([(g, draw(design, g, vertical)) for g in GADGETS], vertical)


@pytest.mark.parametrize(
    ("design", "vertical", "lengths", "size"),
    [
        (PANELS, True, [108, 112, 108, 72, 78, 112, 80], (136, 706)),
        (PANELS, False, [112, 136, 136, 136, 136, 136, 136], (964, 112)),
        (DIALS, True, [104] * 7, (104, 764)),
        (DIALS, False, [104] * 7, (764, 104)),
    ],
)
def test_sizes_are_those_of_the_mockup(design, vertical, lengths, size):
    layout = layout_of(design, vertical)
    assert (layout.width, layout.height) == size
    assert [p.height if vertical else p.width for p in layout.panes] == lengths
    starts = [p.y if vertical else p.x for p in layout.panes]
    assert starts == [sum(lengths[:i]) + 6 * i for i in range(7)]
    assert design.thickness == (136 if design is PANELS else 104)


def test_dials_are_round_except_the_calendar():
    panes = layout_of(DIALS, True).panes
    assert [p.radius for p in panes] == [52, 14, *[52] * 5]
    assert all(p.radius == 8 for p in layout_of(PANELS, True).panes)


@BOTH
def test_strip_without_gadgets_still_has_a_size(design):
    layout = design.arrange([], True)
    assert layout.width >= 1
    assert layout.height >= 1


# --- calendar ---------------------------------------------------------------------------------


@BOTH
def test_calendar_marks_today_and_every_day_can_be_clicked(design):
    d = draw(design, GadgetId.CALENDAR)
    (mark,) = (s for s in d.shapes if isinstance(s, Box))
    days = [s for s in d.spots if isinstance(s.action, date)]
    assert [s.action for s in days] == [date(2026, 12, n) for n in range(1, 32)]
    today = days[23]
    assert (mark.color, mark.x, mark.y) == ("mark", today.x, today.y)
    assert today.x == pytest.approx(4 * d.width / 7)  # a Thursday
    assert today.y == 14 + 10 + 3 * 12
    assert texts(d)[:8] == ["Dec 2026", *"SMTWTFS"]


@BOTH
def test_arrows_show_only_on_hover_and_nothing_moves(design):
    plain, hovered = (draw(design, GadgetId.CALENDAR, browsing=Browsing(hovered=h)) for h in (False, True))
    assert (plain.width, plain.height, plain.spots) == (hovered.width, hovered.height, hovered.spots)
    assert set(plain.shapes) < set(hovered.shapes)
    assert len(texts(hovered)) == len(texts(plain)) + 2


@BOTH
def test_day_under_the_pointer_is_marked(design):
    spot = draw(design, GadgetId.CALENDAR).spots[5]
    d = draw(design, GadgetId.CALENDAR, browsing=Browsing(hovered=True, under_pointer=spot))
    assert Box(spot.x, spot.y, spot.width, spot.height, "track", 1, 4) in d.shapes


@BOTH
def test_another_month_has_no_today_and_six_rows_fit(design):
    d = draw(design, GadgetId.CALENDAR, browsing=Browsing(Month(2027, 5)))
    assert texts(d)[0] == "May 2027"
    assert not [s for s in d.shapes if isinstance(s, Box)]
    assert max(s.y + s.height for s in d.spots) == d.height == 96


# --- other PCs --------------------------------------------------------------------------------


@BOTH_WAYS
@pytest.mark.parametrize(
    ("cores", "threads", "marks"), [(2, 2, 4), (4, 2, 8), (16, 2, 32), (32, 2, 64), (64, 2, 64), (128, 1, 128)]
)
def test_cpu_fits_any_number_of_cores(vertical, cores, threads, marks):
    pc = uniform(cores, threads)
    bars = [s for s in draw(PANELS, GadgetId.CPU, vertical, pc=pc).shapes if isinstance(s, Box) and s.color == "track"]
    assert len(bars) == marks
    assert bars[-1].x + bars[-1].width <= 120
    assert all(b.x >= a.x + a.width for a, b in itertools.pairwise(bars))
    marked = [s for s in draw(DIALS, GadgetId.CPU, vertical, pc=pc).shapes if isinstance(s, Line)]
    tracks = [s for s in marked if s.color == "track"]
    assert len(tracks) == marks
    assert tracks[0].width * marks <= 2 * 3.1416 * 31  # they don't overlap at their inner ends


def test_cpu_marks_are_where_the_mockup_has_them():
    bars = [s for s in draw(PANELS, GadgetId.CPU).shapes if isinstance(s, Box)][::2]
    assert [(round(b.x, 2), b.y, b.width, b.height) for b in (bars[0], bars[1], bars[16])] == [
        (0, 17, 2.6, 38),
        (3.65, 17, 2.6, 38),
        (61.6, 17, 2.6, 38),
    ]
    tracks = [s for s in draw(DIALS, GadgetId.CPU).shapes if isinstance(s, Line)][::2]
    assert [round(((s.x2 - 48) ** 2 + (s.y2 - 48) ** 2) ** 0.5) for s in (tracks[0], tracks[31])] == [46, 41]
    assert tracks[0].width == 4


@BOTH
def test_unknown_core_loads_are_only_tracks(design):
    d = draw(design, GadgetId.CPU, known=False)
    assert {s.color for s in d.shapes if isinstance(s, Box | Line)} == {"track"}


@BOTH_WAYS
@pytest.mark.parametrize("count", range(1, 7))
def test_drives_fit(vertical, count):
    d = draw(PANELS, GadgetId.DRIVES, vertical, drives=count)
    assert d.height == (count * 25 - 4 if vertical else 96)
    assert d.width == (120 if vertical or count <= 4 else 256)
    letters = [s for s in d.shapes if isinstance(s, Text) and s.weight == 600]
    assert [s.text for s in letters] == list("CDEFGH"[:count])
    assert len({(s.x, s.y) for s in letters}) == count
    assert all(0 < s.y <= d.height for s in d.shapes if isinstance(s, Text))
    arcs = [s for s in draw(DIALS, GadgetId.DRIVES, vertical, drives=count).shapes if isinstance(s, Arc)]
    tracks = [s for s in arcs if s.color == "track"]
    assert len(tracks) == count
    assert all(b.start - a.end == pytest.approx(18, abs=0.2) for a, b in itertools.pairwise(tracks))


@BOTH
def test_gadgets_without_anything_to_show_are_left_out(design):
    assert draw(design, GadgetId.GPU, pc=fake_pcs.four_threads_no_gpu()) is None
    assert draw(design, GadgetId.DRIVES, drives=0) is None


@BOTH
@BOTH_WAYS
def test_unknown_readings_are_dashes(design, vertical):
    view = make_view(known=False)
    for gadget in (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU):
        assert UNKNOWN in texts(design.draw(gadget, vertical, view))
    assert f"↓ {UNKNOWN}" in texts(design.draw(GadgetId.NETWORK, vertical, view))


@pytest.mark.parametrize(
    ("used", "total", "shown"),
    [(26.2, 63.8, "26.2 of 64 GB"), (100.4, 128, "100 of 128 GB"), (1000, 2000, "50%"), (None, 1, UNKNOWN)],
)
def test_memory_is_shown_as_exactly_as_there_is_room_for(monkeypatch, used, total, shown):
    monkeypatch.setattr(themes, "text_width", lambda text, *_: 5.6 * len(text))  # tests have no Segoe UI
    memory = None if used is None else Memory(round(used * GB), round(total * GB))
    view = View(NOW, Topology(), History((Reading(time=1, memory=memory),)))
    assert texts(PANELS.draw(GadgetId.MEMORY, True, view))[:2] == ["Memory", shown]


@BOTH
def test_clock_only_changes_with_the_minute(design):
    now = datetime(2026, 12, 24, 15, 7, 36)  # noqa: DTZ001
    assert draw(design, GadgetId.CLOCK) == draw(design, GadgetId.CLOCK, now=now.replace(second=40))
    assert draw(design, GadgetId.CLOCK) != draw(design, GadgetId.CLOCK, now=now.replace(minute=8))


def test_graphs_stay_inside():
    for gadget, vertical in itertools.product(GADGETS, (True, False)):
        d = draw(PANELS, gadget, vertical)
        assert all(0 <= y <= d.height for s in d.shapes if isinstance(s, Path) for _, y in s.points)
