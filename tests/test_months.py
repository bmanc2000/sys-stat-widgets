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
from sys_stat_widgets.ui.designs.base import Box, Circle, OpenIn, Text
from sys_stat_widgets.ui.months import draw_months, shortened
from sys_stat_widgets.ui.tables import TOP
from tests.test_sliver import NOW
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
    click(qtbot, flyout, date(2026, 12, 9))
    desk.calendar._opening.join(10)
    assert desk.days == [TODAY, date(2026, 12, 9)]
    desk.controller.close()
    desk.calendar.close()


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
