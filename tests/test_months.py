"""The three-month pop-up: its layout, its events, and where they come from."""

import threading
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtWidgets import QApplication

from sys_stat_widgets.calendars import MailApp, Outlooks
from sys_stat_widgets.config import Align, CalendarApp, Config, Design, Edge, GadgetId
from sys_stat_widgets.events import CalendarEvent, Column, Events, Kind, State, ago
from sys_stat_widgets.month import Month
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.service import CalendarService, Pace
from sys_stat_widgets.ui.designs.base import Box, Circle, OpenDay, OpenIn, Rows, Text
from sys_stat_widgets.ui.months import draw_months, shortened
from sys_stat_widgets.ui.tables import TOP
from tests.test_sliver import NOW, make_view
from tests.test_ui import CLASSIC, Desk, click, desk, hover  # noqa: F401

pytestmark = pytest.mark.usefixtures("qapp")  # fonts need it

TODAY = NOW.date()
MONTH = Month.of(TODAY)
ANYWHERE = (1e9, 1e9)
QUICK = Pace(again=300, on_opening=60, after_failing=15, at_most=60)


def event(title, day=TODAY, hour=9, calendar=""):
    start = datetime(day.year, day.month, day.day, hour)  # noqa: DTZ001
    return CalendarEvent(title, start, start + timedelta(hours=1), calendar=calendar)


def column(*items, kind=Kind.GOOGLE, state=State.READY, late="", month=MONTH):
    return Column(kind, state, Events(State.READY, *month.around(), items), late)


def texts(drawing):
    return [s.text for s in drawing.shapes if isinstance(s, Text)]


def draw(*columns, day=TODAY, room=ANYWHERE, month=MONTH):
    return draw_months(month, TODAY, day, columns, room)


# --- drawing ----------------------------------------------------------------------------------


def test_without_a_calendar_there_are_just_three_months():
    d = draw()
    assert (d.width, d.height) == (702, 230)
    assert [t for t in texts(d) if " 20" in t] == ["November 2026", "December 2026", "January 2027"]
    assert sum(isinstance(s.action, date) for s in d.spots) == 30 + 31 + 31
    assert "Thursday, December 24" not in texts(d)


def test_one_calendar_uses_the_whole_width_and_two_share_it():
    alone = draw(column(event("a" * 200)))
    both = draw(column(event("a" * 200)), column(event("b"), kind=Kind.OUTLOOK))
    assert alone.width == both.width
    title = [next(s for s in d.shapes if isinstance(s, Text) and s.text.startswith("aaa")) for d in (alone, both)]
    assert title[0].width > 1.8 * title[1].width
    assert all(t.text.endswith("…") for t in title)
    assert {"Google Calendar", "Outlook", "G", "O"} <= set(texts(both))


def test_days_with_events_are_marked_by_shape_and_colour():
    other = date(2026, 12, 9)
    d = draw(column(event("a", other)), column(event("b", other), event("c"), kind=Kind.OUTLOOK))
    assert [s.color for s in d.shapes if isinstance(s, Circle) and s.radius == 2] == ["google"]
    assert [s.color for s in d.shapes if isinstance(s, Box) and s.width == 4] == ["outlook", "on_mark"]


def test_no_more_than_four_events_of_a_calendar_are_listed():
    google = [event(f"g{i}", hour=8 + i) for i in range(6)]
    d = draw(column(*google), column(*(event(f"o{i}") for i in range(4)), kind=Kind.OUTLOOK))
    shown = [t for t in texts(d) if t[0] in "go" and t[1:].isdigit()]
    assert shown == ["g0", "g1", "g2", "g3", "o0", "o1", "o2", "o3"]
    assert "2 more in Google Calendar" in texts(d)
    assert sum(isinstance(s.action, OpenIn) for s in d.spots) == 9


def test_size_is_the_same_for_every_day():
    columns = column(*(event("x") for _ in range(9)), event("y", date(2026, 12, 9)))
    assert len({draw(columns, day=date(2026, 12, d)).height for d in (1, 9, 24)}) == 1


@pytest.mark.parametrize(
    ("state", "text"),
    [
        (State.READING, "Reading events"),
        (State.CLOSED, "Open Outlook to see events"),
        (State.REFUSED, "does not let sys-stat-widgets"),
        (State.SIGN_IN, "Sign in again"),
        (State.FAILED, "can't be read"),
    ],
)
def test_calendar_without_events_says_why(state, text):
    d = draw(Column(Kind.OUTLOOK, state))
    assert any(text in t for t in texts(d))
    assert "No events" not in texts(d)


def test_offline_calendar_keeps_its_events_and_says_how_old_they_are():
    late = "Offline, updated 2 hours ago"
    d = draw(column(event("Piano"), state=State.FAILED, late=late))
    assert {"Piano", late} <= set(texts(d))
    d = draw(column(event("Piano"), state=State.FAILED, late=late), day=date(2026, 12, 9))
    assert "No events" in texts(d)  # which was known


def test_not_all_events_were_read():
    until = datetime(2026, 12, 20)  # noqa: DTZ001
    d = draw(Column(Kind.OUTLOOK, State.READY, Events(State.READY, *MONTH.around(), (), until)))
    assert "Too many events to read them all" in texts(d)


def test_months_that_are_still_being_read_do_not_say_too_many():
    until = datetime(2026, 12, 20)  # noqa: DTZ001
    for known in (Events(State.READY, *MONTH.around()), Events(State.READY, *MONTH.around(), (), until)):
        following = MONTH.move(12)
        d = draw_months(following, TODAY, date(2027, 12, 9), (Column(Kind.GOOGLE, State.READY, known),), ANYWHERE)
        assert "Reading events\N{HORIZONTAL ELLIPSIS}" in texts(d)
        assert not any("Too many" in t for t in texts(d))


@pytest.mark.parametrize("late", ["", "Offline, updated 2 hours ago"])
def test_last_row_fits_where_it_is_narrow(late):
    busy = [column(*(event("x") for _ in range(9)), late=late, kind=k) for k in Kind]
    d = draw(*busy, room=(230, 1000))
    last = max(s.y + s.height for s in d.spots if isinstance(s.action, OpenIn))
    assert d.height - last == pytest.approx(TOP)


@pytest.mark.parametrize(("room", "titles"), [((600, 1000), 3), ((230, 300), 1), (ANYWHERE, 3)])
def test_months_go_below_each_other_where_it_is_narrow(room, titles):
    busy = [column(*(event("x" * 99, calendar="y" * 99) for _ in range(9)), late="Offline", kind=k) for k in Kind]
    for columns in ((), busy):
        d = draw(*columns, room=room)
        assert len([t for t in texts(d) if " 20" in t]) == titles
        assert min(room[0] / d.width, room[1] / d.height) >= 0.4
        for s in d.shapes:
            if isinstance(s, Text) and s.text[0] in "xy":  # the rest is short enough with the real fonts
                left = s.x - {"left": 0, "center": s.width / 2, "right": s.width}[s.align]
                assert left >= 0
                assert left + s.width <= d.width + 0.5
                assert s.y < d.height


def test_words_in_other_scripts_are_drawn_with_other_fonts(qapp):
    assert shortened("Hello  there\nyou", 500, 13) == "Hello there you"
    assert shortened("会議 \N{PARTY POPPER}", 500, 13)
    assert shortened("会" * 500, 100, 13).endswith("…")
    assert shortened("abc", 0, 13) == "…"


def test_age_in_words():
    now = datetime(2026, 12, 24, 12)  # noqa: DTZ001
    ages = [ago(now - timedelta(minutes=m), now) for m in (0, 5, 60, 125, 60 * 24, 60 * 72)]
    assert ages == ["1 minute ago", "5 minutes ago", "1 hour ago", "2 hours ago", "1 day ago", "3 days ago"]


# --- beside the strip -------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(2560, 1440), (1366, 728), (800, 560), (640, 480)])
@pytest.mark.parametrize("edge", Edge)
@pytest.mark.parametrize("design", Design)
def test_pop_up_fits_beside_the_strip(desk, design, edge, size):  # noqa: F811
    area = Rect(0, 0, *size)
    desk.displays = [Display("one", area, area, True)]
    for kind in Kind:
        desk.calendar.connect_source(kind, Source(), QUICK)
        desk.calendar.feeds[kind]._events = column(*(event("x") for _ in range(9))).events
    desk.calendar._find_outlooks = lambda: CLASSIC
    desk.start(edge=edge, design=design, align=Align.END, x=30, y=30)
    desk.controller.show_flyout(GadgetId.CALENDAR)
    if GadgetId.CALENDAR in desk.strip.left_out:  # Wide is too long for the smallest display
        assert not desk.controller.flyout.isVisible()
        return
    g = desk.controller.flyout.geometry()
    assert (g.x() >= 0, g.y() >= 0) == (True, True)
    assert g.x() + g.width() <= size[0]
    assert g.y() + g.height() <= size[1]
    if edge is not Edge.FLOAT:
        assert not g.intersects(desk.strip.geometry())


def test_day_under_the_pointer_is_chosen_and_stays(desk):  # noqa: F811
    desk.calendar.connect_source(Kind.GOOGLE, Source(), QUICK)
    desk.start()
    desk.controller.show_flyout(GadgetId.CALENDAR)
    flyout = desk.controller.flyout
    assert "Thursday, December 24" in texts(flyout.drawing)
    spot = next(s for s in flyout.drawing.spots if s.action == date(2027, 1, 9))
    hover(flyout, QPoint(round(spot.x + 5), round(spot.y + 5)))
    assert "Saturday, January 9" in texts(flyout.drawing)
    QApplication.sendEvent(flyout, QEvent(QEvent.Type.Leave))
    assert "Saturday, January 9" in texts(flyout.drawing)
    flyout.turn(12)
    assert "Wednesday, December 1" in texts(flyout.drawing)  # one of the months that are shown
    desk.controller.hide_flyout()
    assert texts(flyout.drawing) == []  # nothing is kept
    desk.controller.show_flyout(GadgetId.CALENDAR)
    assert "Thursday, December 24" in texts(flyout.drawing)


def test_event_opens_its_day_in_its_own_calendar(qtbot):
    desk = Desk(outlooks=CLASSIC, source=Source())  # noqa: F811
    desk.calendar.connect_source(Kind.GOOGLE, Source(), QUICK)
    desk.start()
    desk.calendar.look()
    for kind in Kind:
        desk.calendar.feeds[kind]._events = column(event("x"), kind=kind).events
    desk.controller.show_flyout(GadgetId.CALENDAR)
    flyout = desk.controller.flyout
    click(qtbot, flyout, OpenIn(Kind.GOOGLE, TODAY))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2026/12/24"]
    click(qtbot, flyout, OpenIn(Kind.OUTLOOK, TODAY))
    desk.calendar._opening.join(10)
    assert desk.days == [TODAY]
    double_click(qtbot, flyout, date(2026, 12, 9))
    desk.calendar._opening.join(10)
    assert desk.days == [TODAY, date(2026, 12, 9)]
    desk.controller.close()
    desk.calendar.close()


# --- all events of a day ----------------------------------------------------------------------


def busy(count, kind=Kind.GOOGLE):
    return column(*(event(f"{kind[0]}{i}") for i in range(count)), kind=kind)


def listed(drawing):
    return [t for t in texts(drawing) if t[0] in "go" and t[1:].isdigit()]


def buttons(drawing):
    return [s for s in drawing.spots if isinstance(s.action, Rows)]


def expanded(*columns, rows=100, room=ANYWHERE, day=TODAY):
    return draw_months(MONTH, TODAY, day, columns, room, rows=rows)


def test_show_all_lists_every_event_and_makes_the_drawing_taller():
    columns = (busy(12),)
    before = draw(*columns)
    assert [s.action for s in buttons(before)] == [Rows(12)]
    assert "Show all" in texts(before)
    after = expanded(*columns, rows=12)
    assert listed(after) == [f"g{i}" for i in range(12)]
    assert after.height > before.height
    assert after.width == before.width
    assert not buttons(after)
    assert not any("more in" in t for t in texts(after))


def test_two_calendars_expand_together():
    columns = busy(7), busy(9, Kind.OUTLOOK)
    assert [s.action for s in buttons(draw(*columns))] == [Rows(9), Rows(9)]
    assert len(listed(expanded(*columns, rows=9))) == 16


@pytest.mark.parametrize("room", [ANYWHERE, (float("inf"), float("inf"))])
def test_no_button_for_four_events(room):
    assert not buttons(draw(busy(4), room=room))


def test_no_button_without_room():
    usual = draw(busy(12))
    tight = (usual.width, usual.height)
    d = expanded(busy(12), room=tight)
    assert not buttons(draw(busy(12), room=tight))
    assert (d.height, len(listed(d))) == (usual.height, 4)
    assert "8 more in Google Calendar" in texts(d)


def test_as_many_events_as_there_is_room_for():
    usual = draw(busy(50))
    room = (1000, usual.height + 100)
    before = draw(busy(50), room=room)
    assert "Show more" in texts(before)
    after = expanded(busy(50), room=room)
    assert 4 < len(listed(after)) < 50
    assert usual.height < after.height <= room[1]
    assert f"{50 - len(listed(after))} more in Google Calendar" in texts(after)
    assert not buttons(after)


def test_expanding_does_not_scale_the_drawing_down():
    usual = draw(busy(50))
    room = (usual.width / 2, 1000)  # which scales it by the width

    def scale(d):
        return min(1, room[0] / d.width, room[1] / d.height)

    after = expanded(busy(50), room=room)
    assert after.height > draw(busy(50), room=room).height
    assert scale(after) == scale(draw(busy(50), room=room))


def test_expanded_size_is_the_same_for_every_day():
    columns = column(*(event("x") for _ in range(9)), event("y", date(2026, 12, 9)))
    assert len({expanded(columns, day=date(2026, 12, d)).height for d in (1, 9, 24)}) == 1


@pytest.mark.parametrize(("count", "label"), [(16, "Show all"), (200, "Show more")])
def test_button_and_text_fit_in_a_narrow_row(monkeypatch, count, label):
    # About as wide as with Windows' fonts, which tests do not have.
    monkeypatch.setattr("sys_stat_widgets.ui.theme.text_width", lambda text, size, *_: len(text) * size * 0.48)
    d = draw(busy(count), room=(230, 1300))
    (button,) = buttons(d)
    row = next(s for s in d.spots if isinstance(s.action, OpenIn) and s.y == button.y)
    assert row.x + row.width <= button.x
    assert button.x + button.width <= d.width
    more = next(s for s in d.shapes if isinstance(s, Text) and "more in" in s.text)
    assert more.text == f"{count - 3} more in Google Calendar"
    assert more.x + more.width <= button.x
    assert label in texts(d)


def open_calendar(desk, count=12, **config):  # noqa: F811
    for kind in Kind:
        desk.calendar.connect_source(kind, Source(), QUICK)
        desk.calendar.feeds[kind]._events = column(*(event(f"e{i}") for i in range(count)), kind=kind).events
    desk.calendar._find_outlooks = lambda: CLASSIC
    desk.start(**config)
    desk.controller.show_flyout(GadgetId.CALENDAR)
    return desk.controller.flyout


def press(qtbot, flyout, spot, along=0.5):
    """Clicks ``spot``, ``along`` of the way from its left to its right. Gives where the pointer is on the desktop."""
    x = spot.x + min(spot.width * along, spot.width - 1)
    at = QPoint(round(x * flyout.scale), round((spot.y + spot.height / 2) * flyout.scale))
    pointer = flyout.mapToGlobal(at)
    qtbot.mouseClick(flyout, Qt.MouseButton.LeftButton, pos=at)
    return pointer


CALENDAR_LAST = (*(g for g in GadgetId if g is not GadgetId.CALENDAR), GadgetId.CALENDAR)


@pytest.mark.parametrize("along", [0.5, 1], ids=["center", "right-end"])
@pytest.mark.parametrize("order", [tuple(GadgetId)[:7], CALENDAR_LAST[-8:]], ids=["calendar-early", "calendar-last"])
@pytest.mark.parametrize("size", [(2560, 1440), (1366, 728), (800, 560)])
@pytest.mark.parametrize("align", [Align.START, Align.END])
@pytest.mark.parametrize("edge", Edge)
def test_expanded_pop_up_stays_on_the_display(desk, qtbot, edge, align, size, order, along):  # noqa: F811
    area = Rect(0, 0, *size)
    desk.displays = [Display("one", area, area, True)]
    flyout = open_calendar(desk, 40, edge=edge, align=align, x=30, y=size[1] - 100, order=order)
    before = flyout.geometry()
    pointer = press(qtbot, flyout, buttons(flyout.drawing)[-1], along)  # the one nearest the right edge
    g = flyout.geometry()
    assert g.height() > before.height()
    if edge in (Edge.LEFT, Edge.RIGHT):
        assert g.x() == before.x()  # not sideways to where the toolbar is
    assert (g.x() >= 0, g.y() >= 0) == (True, True)
    assert g.x() + g.width() <= size[0]
    assert g.y() + g.height() <= size[1]
    assert g.contains(pointer)  # or it would close
    if edge is not Edge.FLOAT:
        assert not g.intersects(desk.strip.geometry())


@pytest.mark.parametrize("along", [0.5, 1], ids=["center", "right-end"])
@pytest.mark.parametrize("y", [0, 300, 460, 700, 1000, 1300])
@pytest.mark.parametrize("size", [(3840, 2100), (2560, 1400)])
def test_pop_up_of_a_flat_strip_grows_on_the_side_it_opened(desk, qtbot, size, y, along):  # noqa: F811
    area = Rect(0, 0, *size)
    desk.displays = [Display("one", area, area, True)]
    flyout = open_calendar(desk, 40, edge=Edge.FLOAT, flat=True, x=30, y=y)
    strip = desk.strip.geometry()
    above = flyout.geometry().bottom() < strip.top()
    pointer = press(qtbot, flyout, buttons(flyout.drawing)[0], along)
    g = flyout.geometry()
    assert (g.bottom() < strip.top()) == above
    assert g.contains(pointer)
    assert not g.intersects(strip)
    assert area.y <= g.y() and g.y() + g.height() <= area.bottom


@pytest.mark.parametrize("edge", [Edge.RIGHT, Edge.BOTTOM])
def test_expanded_pop_up_does_not_shrink_in_a_quiet_month(desk, qtbot, edge):  # noqa: F811
    flyout = open_calendar(desk, 20, edge=edge)
    press(qtbot, flyout, buttons(flyout.drawing)[0])
    expanded_to = flyout.geometry()
    arrow = next(s for s in flyout.drawing.spots if s.action == 12 and type(s.action) is int)
    pointer = press(qtbot, flyout, arrow)
    assert flyout.month == MONTH.move(12)
    for kind in Kind:  # the events of those months have been read: there are none
        desk.calendar.feeds[kind]._events = column(month=MONTH.move(12), kind=kind).events
    desk.controller.events_changed()
    assert "No events" in texts(flyout.drawing)
    assert flyout.geometry() == expanded_to
    assert flyout.geometry().contains(pointer)


def test_height_that_is_kept_never_passes_the_room():
    usual = draw(busy(4))
    assert draw_months(MONTH, TODAY, TODAY, (busy(4),), ANYWHERE, least=900).height == 900
    room = (1000, usual.height + 100)
    assert draw_months(MONTH, TODAY, TODAY, (busy(4),), room, least=900).height == room[1]


def test_next_opening_is_of_the_usual_size(desk, qtbot):  # noqa: F811
    flyout = open_calendar(desk)
    before = flyout.height()
    click(qtbot, flyout, Rows(12))
    assert flyout.height() > before
    desk.controller.hide_flyout()
    desk.controller.show_flyout(GadgetId.CALENDAR)
    assert flyout.height() == before
    assert buttons(flyout.drawing)


def test_double_click_on_show_all_opens_nothing(desk, qtbot):  # noqa: F811
    flyout = open_calendar(desk)
    spot = buttons(flyout.drawing)[0]
    at = QPoint(round((spot.x + 2) * flyout.scale), round((spot.y + 2) * flyout.scale))
    qtbot.mouseClick(flyout, Qt.MouseButton.LeftButton, pos=at)
    under = next(s for s in flyout.drawing.spots if s.contains(at.x() / flyout.scale, at.y() / flyout.scale))
    assert isinstance(under.action, OpenIn)  # what the second click hits
    qtbot.mouseDClick(flyout, Qt.MouseButton.LeftButton, pos=at)
    qtbot.mouseRelease(flyout, Qt.MouseButton.LeftButton, pos=at)
    desk.calendar._opening and desk.calendar._opening.join(10)
    assert (desk.opened, desk.days) == ([], [])


# --- a day that is kept ------------------------------------------------------------------------

EARLY, LATER = date(2026, 12, 2), date(2026, 12, 23)


def spot_of(flyout, action):
    return next(s for s in flyout.drawing.spots if s.action == action and isinstance(s.action, type(action)))


def point_at(flyout, action):
    spot = spot_of(flyout, action)
    hover(flyout, QPoint(round(spot.x + spot.width / 2), round(spot.y + spot.height / 2)))


def double_click(qtbot, flyout, action):
    spot = spot_of(flyout, action)
    at = QPoint(round(spot.x + spot.width / 2), round(spot.y + spot.height / 2))
    qtbot.mouseClick(flyout, Qt.MouseButton.LeftButton, pos=at)
    qtbot.mouseDClick(flyout, Qt.MouseButton.LeftButton, pos=at)
    qtbot.mouseRelease(flyout, Qt.MouseButton.LeftButton, pos=at)


def outlines(drawing):
    return [s for s in drawing.shapes if isinstance(s, Box) and s.line]


@pytest.fixture
def kept(desk, qtbot):  # noqa: F811
    """The pop-up with two events on each of two days, the first of which was clicked, and what it asks to open."""
    desk.calendar.connect_source(Kind.GOOGLE, Source(), QUICK)
    items = [event(f"{day.day} {i}", day) for day in (EARLY, LATER) for i in range(2)]
    desk.calendar.feeds[Kind.GOOGLE]._events = column(*items).events
    desk.start()
    desk.controller.show_flyout(GadgetId.CALENDAR)
    flyout = desk.controller.flyout
    click(qtbot, flyout, EARLY)
    assert desk.opened == []
    return flyout


def test_events_of_a_day_that_was_clicked_can_be_reached(desk, qtbot, kept):  # noqa: F811
    size = kept.geometry()
    for day in (date(2026, 12, 9), date(2026, 12, 16), LATER):
        point_at(kept, day)
        assert {"Wednesday, December 2", "2 0", "2 1"} <= set(texts(kept.drawing))
        cell = spot_of(kept, day)
        assert Box(cell.x, cell.y, cell.width, cell.height, "track", 1, 4) in kept.drawing.shapes  # the hover mark
    click(qtbot, kept, OpenIn(Kind.GOOGLE, EARLY))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2026/12/2"]
    assert kept.geometry() == size


def test_second_click_lets_go_of_the_day(desk, qtbot, kept):  # noqa: F811
    point_at(kept, LATER)
    click(qtbot, kept, EARLY)
    assert not outlines(kept.drawing)
    assert "Wednesday, December 2" in texts(kept.drawing)
    point_at(kept, LATER)
    assert "Wednesday, December 23" in texts(kept.drawing)
    assert desk.opened == []


def test_click_on_another_day_keeps_that_one(desk, qtbot, kept):  # noqa: F811
    click(qtbot, kept, LATER)
    point_at(kept, EARLY)
    assert "Wednesday, December 23" in texts(kept.drawing)
    assert len(outlines(kept.drawing)) == 1
    assert desk.opened == []


@pytest.mark.parametrize("day", [EARLY, LATER], ids=["kept", "not-kept"])
def test_double_click_opens_the_day_once_and_keeps_it(desk, qtbot, kept, day):  # noqa: F811
    double_click(qtbot, kept, day)
    assert desk.opened == [f"https://calendar.google.com/calendar/r/day/2026/12/{day.day}"]
    assert kept._kept == day
    point_at(kept, date(2026, 12, 9))
    assert f"Wednesday, December {day.day}" in texts(kept.drawing)


def test_quick_clicks_on_two_days_open_neither(desk, qtbot, kept):  # noqa: F811
    spot, beside = spot_of(kept, LATER), spot_of(kept, date(2026, 12, 24))
    y = round(spot.y + 5)
    qtbot.mouseClick(kept, Qt.MouseButton.LeftButton, pos=QPoint(round(beside.x - 2), y))
    qtbot.mouseDClick(kept, Qt.MouseButton.LeftButton, pos=QPoint(round(beside.x + 2), y))
    qtbot.mouseRelease(kept, Qt.MouseButton.LeftButton, pos=QPoint(round(beside.x + 2), y))
    assert desk.opened == []
    assert kept._kept == date(2026, 12, 24)


@pytest.mark.parametrize("clicks", [click, double_click])
def test_open_button_opens_the_listed_day_once(desk, qtbot, kept, clicks):  # noqa: F811
    point_at(kept, LATER)
    clicks(qtbot, kept, OpenDay(EARLY))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2026/12/2"]
    assert kept._kept == EARLY


def test_without_calendars_a_click_opens_the_day_and_keeps_nothing(desk, qtbot):  # noqa: F811
    desk.start()
    desk.controller.show_flyout(GadgetId.CALENDAR)
    flyout = desk.controller.flyout
    click(qtbot, flyout, EARLY)
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2026/12/2"]
    assert flyout._kept is None
    assert not outlines(flyout.drawing)
    assert not any(isinstance(s.action, OpenDay) for s in flyout.drawing.spots)


def test_day_is_kept_until_its_month_is_not_shown(kept):
    kept.turn(1)  # December is still there
    point_at(kept, date(2027, 1, 9))
    assert "Wednesday, December 2" in texts(kept.drawing)
    kept.turn(1)
    assert not outlines(kept.drawing)
    point_at(kept, date(2027, 2, 9))
    assert "Tuesday, February 9" in texts(kept.drawing)
    kept.turn(0)
    assert not outlines(kept.drawing)  # it is not kept again


def test_day_is_let_go_where_only_one_month_fits(kept):
    kept.room = (230, 300)
    kept.show_months(MONTH, TODAY, kept._columns)
    assert len(outlines(kept.drawing)) == 1
    kept.show_months(MONTH.move(1), TODAY, kept._columns)
    assert kept._kept is None


def test_day_is_let_go_when_the_calendars_are_disconnected(kept):
    kept.show_months(MONTH, TODAY)
    assert kept._kept is None
    assert not outlines(kept.drawing)


def test_day_is_kept_when_events_and_readings_come_in(desk, kept):  # noqa: F811
    point_at(kept, LATER)
    desk.calendar.feeds[Kind.GOOGLE]._events = column(event("new", EARLY)).events
    desk.controller.events_changed()
    desk.controller.show_view(make_view())
    assert {"Wednesday, December 2", "new"} <= set(texts(kept.drawing))
    assert len(outlines(kept.drawing)) == 1


def test_no_day_is_kept_the_next_time(desk, kept):  # noqa: F811
    desk.controller.hide_flyout()
    assert kept._kept is None
    desk.controller.show_flyout(GadgetId.CALENDAR)
    assert not outlines(kept.drawing)
    point_at(kept, LATER)
    assert "Wednesday, December 23" in texts(kept.drawing)


def test_show_all_lists_the_events_of_the_kept_day(desk, qtbot, kept):  # noqa: F811
    items = [event(f"g{i}", EARLY) for i in range(9)] + [event(f"o{i}", LATER) for i in range(6)]
    desk.calendar.feeds[Kind.GOOGLE]._events = column(*items).events
    desk.controller.events_changed()
    point_at(kept, LATER)
    click(qtbot, kept, Rows(9))
    point_at(kept, LATER)
    assert listed(kept.drawing) == [f"g{i}" for i in range(9)]


def test_kept_day_looks_different_from_today_and_the_day_pointed_at():
    def outline(day, kept):
        return [s.color for s in outlines(draw_months(MONTH, TODAY, day, (busy(1),), ANYWHERE, kept=kept))]

    assert outline(EARLY, None) == outline(TODAY, None) == []
    assert outline(EARLY, EARLY) == ["mark"]
    assert outline(TODAY, TODAY) == ["on_mark"]  # which is filled with the other color


def test_open_button_fits_beside_the_longest_title(monkeypatch):
    # A little wider than with Windows' fonts, which tests do not have.
    monkeypatch.setattr("sys_stat_widgets.ui.theme.text_width", lambda text, size, *_: len(text) * size * 0.55)
    day = date(2026, 9, 30)
    d = draw_months(Month.of(day), TODAY, day, (busy(9),), (230, 1300))
    title = next(s for s in d.shapes if isinstance(s, Text) and s.text == "Wednesday, September 30")
    button = next(s for s in d.spots if s.action == OpenDay(day))
    assert title.x + title.width <= button.x
    assert button.x + button.width <= d.width
    assert "Open" in texts(d)


# --- reading in the background ----------------------------------------------------------------


class Source:
    """Answers as told, on the thread that asks."""

    def __init__(self, *items, state=State.READY):
        self.items, self.state = items, state
        self.asked, self.threads = [], []
        self.closed, self.wait = False, 0
        self.gate = threading.Event()
        self.gate.set()

    def read(self, first, after):
        found = self.items
        self.asked.append((first, after))
        self.threads.append(threading.current_thread())
        self.gate.wait(10)
        if isinstance(self.state, Exception):
            raise self.state
        items = [e for e in found if first <= e.start.date() < after]
        return Events(self.state, first, after, tuple(items) if self.state is State.READY else (), wait=self.wait)

    def close(self):
        self.closed = True


@pytest.fixture
def feed(qtbot, monkeypatch):
    """A service with one source, a clock to turn, and no waiting."""
    clock = [1000.0]
    monkeypatch.setattr(
        "sys_stat_widgets.service.time", type("Clock", (), {"monotonic": staticmethod(lambda: clock[0])})
    )
    monkeypatch.setattr("sys_stat_widgets.service._READ_AFTER_MS", 0)
    service = CalendarService(lambda _url: None)
    source = Source(event("Piano"))
    service.connect_source(Kind.GOOGLE, source, QUICK)
    service.source = source

    def later(seconds):
        clock[0] += seconds

    def look(opened=False, month=MONTH, reads=True):
        before = len(source.asked)
        if reads:
            with qtbot.waitSignal(service.changed):
                service.want(*month.around(), opened)
        else:
            service.want(*month.around(), opened)
            qtbot.wait(30)
        assert len(source.asked) == before + reads
        (found,) = service.want(*month.around())
        return found

    service.later, service.look = later, look
    yield service
    service.close()


def test_events_are_read_on_another_thread_and_again_after_a_while(feed):
    assert feed.want(*MONTH.around())[0].state is State.READING
    assert [e.title for e in feed.look().on(TODAY)] == ["Piano"]
    assert feed.source.threads[0] is not threading.main_thread()
    feed.look(reads=False)
    feed.later(61)
    feed.look(reads=False)
    feed.look(opened=True)
    feed.later(301)
    feed.look()


def test_other_months_are_read_when_they_are_looked_at(feed):
    feed.look()
    following = MONTH.move(1)
    (now,) = feed.want(*following.around())
    assert now.on(TODAY)  # known already
    assert not now.covers(date(2027, 2, 9))
    assert feed.look(month=following).covers(date(2027, 2, 9))


def test_nothing_is_read_after_the_pop_up_closed(feed, qtbot):
    feed.want(*MONTH.around())
    feed.rest()
    qtbot.wait(30)
    assert feed.source.asked == []


def test_failing_source_keeps_its_events_and_is_asked_less_and_less(feed):
    feed.look()
    feed.source.state = OSError("Piano")
    feed.later(301)
    found = feed.look()
    assert found.state is State.FAILED
    assert found.on(TODAY)
    assert found.late.startswith("Offline, updated")
    for wait in (15, 30, 60, 60, 60):
        feed.later(wait - 1)
        feed.look(opened=True, reads=False)
        feed.later(2)
        feed.look()
    feed.source.state = State.READY
    feed.later(61)
    assert feed.look().late == ""


def watched(service):
    """The titles of today that are shown, each time they change."""
    seen = []
    service.changed.connect(
        lambda: seen.extend(e.title for f in service.feeds.values() if f._events for e in f._events.on(TODAY))
    )
    return seen


def test_answer_from_before_the_question_changed_is_not_used(feed, qtbot):
    seen = watched(feed)
    feed.source.gate.clear()
    feed.want(*MONTH.around())
    qtbot.waitUntil(lambda: len(feed.source.asked) == 1)
    feed.source.items = [event("New")]
    feed.feeds[Kind.GOOGLE].ask_again()
    feed.source.gate.set()
    qtbot.waitUntil(lambda: "New" in seen)  # it is read again without being asked to
    assert "Piano" not in seen
    assert len(feed.source.asked) == 2


@pytest.mark.parametrize("other", [None, "account"])
def test_answer_of_a_source_that_is_gone_brings_nothing_back(feed, qtbot, other):
    seen = watched(feed)
    feed.source.gate.clear()
    feed.want(*MONTH.around())
    qtbot.waitUntil(lambda: len(feed.source.asked) == 1)
    feed.disconnect_source(Kind.GOOGLE)
    if other:
        feed.connect_source(Kind.GOOGLE, Source(event("Other")), QUICK)
        feed.want(*MONTH.around())
    feed.source.gate.set()
    feed.source.threads[0].join(10)
    qtbot.wait(100)
    assert seen == (["Other"] if other else [])


def test_opening_does_not_wait_out_a_long_pause(feed):
    feed.connect_source(Kind.GOOGLE, feed.source, Pace(again=600, on_opening=120, after_failing=30, at_most=1800))
    feed.source.state = State.FAILED
    for _ in range(8):
        feed.look()
        feed.later(1801)
    feed.look()
    feed.later(119)
    feed.look(opened=True, reads=False)
    feed.later(2)
    feed.look(reads=False)  # looking on is no reason to hurry
    feed.look(opened=True)


def test_source_that_says_how_long_to_wait_is_left_alone_that_long(feed):
    feed.source.state, feed.source.wait = State.FAILED, 1000
    feed.look()
    feed.later(999)
    feed.look(opened=True, reads=False)
    feed.look(month=MONTH.move(5), reads=False)
    feed.feeds[Kind.GOOGLE].ask_again()
    assert feed.look(opened=True, reads=False).state is State.FAILED  # not "Reading"
    feed.source.state, feed.source.wait = State.READY, 0
    feed.later(2)
    assert feed.look().on(TODAY)


def test_age_of_events_is_told_by_the_clock_of_the_strip(feed, monkeypatch):
    now = [datetime(2031, 5, 1, 9)]  # noqa: DTZ001
    monkeypatch.setattr("sys_stat_widgets.service.local_now", lambda: now[0])
    feed.look()
    assert feed.feeds[Kind.GOOGLE].updated == now[0]
    feed.source.state = State.FAILED
    feed.later(301)
    now[0] += timedelta(hours=2)
    assert feed.look().late == "Offline, updated 2 hours ago"


def test_errors_are_logged_without_their_words(feed, caplog):
    feed.source.state = OSError("Piano lesson")
    feed.look()
    assert "OSError" in caplog.text
    assert "Piano" not in caplog.text


@pytest.mark.parametrize("state", [State.REFUSED, State.SIGN_IN])
def test_source_that_says_no_is_not_asked_again(feed, state):
    feed.look()
    feed.source.state = state
    feed.later(301)
    found = feed.look()
    assert (found.state, found.on(TODAY)) == (state, ())
    feed.later(1e6)
    feed.look(opened=True, reads=False)
    feed.look(month=MONTH.move(5), reads=False)


def test_disconnecting_forgets_the_events_and_ignores_a_late_answer(feed, qtbot):
    feed.source.gate.clear()
    feed.want(*MONTH.around())
    qtbot.waitUntil(lambda: bool(feed.source.asked))
    feed.disconnect_source(Kind.GOOGLE)
    assert feed.source.closed
    feed.source.gate.set()
    qtbot.wait(30)
    assert feed.want(*MONTH.around()) == ()


def test_far_away_years_are_not_asked_for(feed, qtbot):
    for year in (1, 1800, 9999):
        (found,) = feed.want(*Month(year, 6).around())
        assert found.covers(date(year, 6, 1))
    qtbot.wait(30)
    assert feed.source.asked == []


def test_outlook_events_follow_the_settings(qtbot):
    made = []
    outlooks = [CLASSIC]
    service = CalendarService(lambda _url: None, lambda: outlooks[0], lambda: made.append(Source()) or made[-1])
    service.set_config(Config())
    assert list(service.feeds) == [Kind.OUTLOOK]
    service.feeds[Kind.OUTLOOK].state = State.REFUSED
    assert service.refused
    service.set_config(Config(outlook_events=False))
    assert made[0].closed
    assert service.want(*MONTH.around()) == ()
    service.set_config(Config())
    assert not service.refused  # so that it is asked again
    service.set_config(replace(Config(), calendar=CalendarApp.GOOGLE))
    assert not service.feeds
    service.set_config(Config())
    outlooks[0] = Outlooks(new=True, mail_app=MailApp.NEW_OUTLOOK)
    service.look()
    assert not service.feeds
    service.close()


def test_outlook_that_can_not_show_a_day_is_replaced_by_the_web(qtbot):
    opened = []
    service = CalendarService(opened.append, lambda: CLASSIC, Source, lambda _day: False)
    service.open(TODAY)
    qtbot.waitUntil(lambda: opened == ["https://outlook.office.com/calendar/view/day/2026/12/24"])
    service.close()


def test_new_outlook_opens_the_web(qtbot):
    opened = []
    only_new = Outlooks(new=True, mail_app=MailApp.NEW_OUTLOOK)
    service = CalendarService(opened.append, lambda: only_new)
    service.open(TODAY)
    assert opened == ["https://outlook.office.com/calendar/view/day/2026/12/24"]
    assert service.want(*MONTH.around()) == ()
    service.close()


def test_clicks_while_outlook_starts_open_it_once(qtbot):
    gate, days = threading.Event(), []

    def slow(day):
        days.append(day)
        return gate.wait(10)

    service = CalendarService(lambda _url: None, lambda: CLASSIC, Source, slow)
    service.open(TODAY)
    service.open(TODAY)
    gate.set()
    service._opening.join(10)
    assert days == [TODAY]
    service.close()


def test_left_button_only(desk, qtbot):  # noqa: F811
    desk.start()
    desk.controller.show_flyout(GadgetId.CALENDAR)
    flyout = desk.controller.flyout
    spot = next(s for s in flyout.drawing.spots if s.action == TODAY)
    qtbot.mouseClick(flyout, Qt.MouseButton.RightButton, pos=QPoint(round(spot.x + 5), round(spot.y + 5)))
    assert desk.opened == []
