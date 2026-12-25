"""Events from classic Outlook: with a pretend one, and with helpers that misbehave. Never the real one."""

import json
import sys
import threading
import time
from datetime import date, datetime, timedelta

import pytest

from sys_stat_widgets import outlook
from sys_stat_widgets.cli_tools import outlook_helper
from sys_stat_widgets.events import CalendarEvent, Events, State, clock
from sys_stat_widgets.outlook import OutlookEvents, open_day, pack, read_calendar, show_calendar, unpack
from sys_stat_widgets.win32 import dispatch

FIRST, AFTER = date(2026, 11, 1), date(2027, 2, 1)
SECRET = "Merger with Contoso"


def at(day, hour=0, minute=0, month=12, year=2026):
    return datetime(year, month, day, hour, minute)  # noqa: DTZ001 - local time, as Outlook gives it


# --- events and days --------------------------------------------------------------------------


def test_events_are_listed_on_each_of_their_days():
    night = CalendarEvent("Night shift", at(10, 22), at(11, 6))
    until_midnight = CalendarEvent("Party", at(12, 20), at(13))
    trip = CalendarEvent("Trip", at(14), at(17), all_day=True)
    moment = CalendarEvent("Reminder", at(18), at(18))
    events = Events(State.READY, FIRST, AFTER, (night, until_midnight, trip, moment))
    days = {d: [e.title for e in events.on(date(2026, 12, d))] for d in range(9, 20)}
    assert {d: titles for d, titles in days.items() if titles} == {
        10: ["Night shift"],
        11: ["Night shift"],
        12: ["Party"],
        **{day: ["Trip"] for day in (14, 15, 16)},
        18: ["Reminder"],
    }
    assert night.label(date(2026, 12, 10)) == "10:00 PM"
    assert night.label(date(2026, 12, 11)) == "to 6:00 AM"
    assert trip.label(date(2026, 12, 15)) == "All day"


def test_middle_day_of_a_long_event_counts_as_all_day():
    event = CalendarEvent("Conference", at(10, 9), at(12, 17))
    assert [event.label(date(2026, 12, d)) for d in (10, 11, 12)] == ["9:00 AM", "All day", "to 5:00 PM"]


def test_day_lists_all_day_events_first_and_then_by_time():
    items = (
        CalendarEvent("late", at(9, 16), at(9, 17)),
        CalendarEvent("early", at(9, 8), at(9, 9)),
        CalendarEvent("holiday", at(9), at(10), all_day=True),
    )
    events = Events(State.READY, FIRST, AFTER, items)
    assert [e.title for e in events.on(date(2026, 12, 9))] == ["holiday", "early", "late"]
    assert events.most == 3


def test_event_from_before_the_first_day_and_past_the_last():
    event = CalendarEvent("Leave", datetime(2026, 1, 1), datetime(2028, 1, 1), all_day=True)  # noqa: DTZ001
    events = Events(State.READY, FIRST, AFTER, (event,))
    assert events.on(FIRST)
    assert events.on(AFTER - timedelta(days=1))
    assert not events.on(AFTER)


def test_times_read_as_on_the_clock():
    assert [clock(at(1, h, m)) for h, m in ((0, 5), (9, 30), (12, 0), (23, 59))] == [
        *("12:05 AM", "9:30 AM", "12:00 PM", "11:59 PM")
    ]


def test_titles_are_not_shown_when_events_are_printed():
    event = CalendarEvent(SECRET, at(9, 8), at(9, 9))
    assert SECRET not in f"{event!r} {event} {Events(State.READY, FIRST, AFTER, (event,))!r}"


# --- a pretend Outlook ------------------------------------------------------------------------


class Fake:
    """An automation object. Anything not foreseen, such as reading who is invited, fails the test."""

    def __init__(self, **values):
        self.values, self.asked = values, []

    def get(self, name, *arguments):
        self.asked.append((name, *arguments))
        value = self.values[name]
        return value(*arguments) if callable(value) else value

    call = get

    def put(self, name, value):
        self.asked.append((name, value))
        self.values[name] = value

    def same_kind(self, _other):
        return self


def appointment(title, start, end, **more):
    values = {"AllDayEvent": False, "Sensitivity": 0, "MeetingStatus": 0, "ResponseStatus": 0, "Class": 26}
    return Fake(Subject=title, Start=start, End=end, **{**values, **more})


def pretend(items):
    """Outlook with one calendar. Gives the application and its list of items."""
    remaining = iter(items)
    following = lambda: next(remaining, None)  # noqa: E731
    found = Fake(GetFirst=following, GetNext=following)
    listed = Fake(Sort=lambda _by: None, Restrict=lambda _filter: found)
    space = Fake(GetDefaultFolder=lambda number: {9: Fake(Items=listed)}[number])
    return Fake(GetNamespace=lambda _name: space), listed


def read(items, clock=lambda: 0.0):
    application, listed = pretend(items)
    return *read_calendar(application, FIRST, AFTER, str, clock), listed


def test_items_are_sorted_then_repeated_then_limited_to_the_months():
    _, _, listed = read([])
    assert listed.asked == [
        ("Sort", "[Start]"),
        ("IncludeRecurrences", True),
        ("Restrict", "[End] >= '2026-11-01' AND [Start] <= '2027-02-01'"),
    ]


def test_what_is_shown_of_a_calendar():
    items = [
        appointment("Ended at midnight", at(31, month=10), at(1, month=11), AllDayEvent=True),
        appointment("Standup", at(9, 9, 30), at(9, 10)),
        appointment("Standup", at(10, 9, 30), at(10, 10)),  # another date of the series
        appointment("Doctor", at(11, 9), at(11, 10), Sensitivity=2),
        appointment("Canceled: Review", at(12, 9), at(12, 10), MeetingStatus=5),
        appointment("Canceled: Plan", at(12, 9), at(12, 10), MeetingStatus=7),
        appointment("Declined", at(13, 9), at(13, 10), ResponseStatus=4),
        Fake(Class=53),  # a meeting request that lies in the calendar
        appointment("", at(14, 9), at(14, 10)),
        appointment("Next year", at(1, month=2, year=2027), at(2, month=2, year=2027), AllDayEvent=True),
    ]
    found, until, _ = read(items)
    assert [e.title for e in found] == ["Standup", "Standup", "Private", "(No title)"]
    assert until is None
    asked = {name for item in items for name, *_ in item.asked}
    assert asked <= {
        *("Class", "Subject", "Start", "End", "AllDayEvent"),
        *("Sensitivity", "MeetingStatus", "ResponseStatus"),
    }
    assert "Subject" not in {name for name, *_ in items[3].asked}


def test_reading_stops_at_too_many_events():
    def endless():
        while True:
            yield appointment("again", at(9, 9), at(9, 10))

    found, until, _ = read(endless())
    assert len(found) == outlook.MOST_EVENTS
    assert until == at(9, 9)
    events = Events(State.READY, FIRST, AFTER, tuple(found), until)
    assert events.covers(date(2026, 12, 8))
    assert not events.covers(date(2026, 12, 9))


def test_reading_stops_in_time():
    ticks = iter(range(1000))
    found, until, _ = read([appointment("slow", at(d, 9), at(d, 10)) for d in range(1, 31)], lambda: next(ticks))
    assert 0 < len(found) < 30
    assert until is not None


class Window(Fake):
    pass


def window(item_type, state=2):
    view = Fake(GoToDate=lambda _day: None)
    folder = Fake(DefaultItemType=item_type)
    return Window(CurrentFolder=folder, WindowState=state, Activate=lambda: None, CurrentView=view, view=view)


def outlook_with(*windows):
    new = window(1)
    new.values["Display"] = lambda: None
    space = Fake(GetDefaultFolder=lambda _number: Fake(GetExplorer=lambda: new))
    explorers = Fake(Count=len(windows), Item=lambda number: windows[number - 1])
    return Fake(Explorers=explorers, GetNamespace=lambda _name: space), new


def test_a_day_opens_in_a_window_of_its_own_beside_the_mail():
    mail = window(0)
    application, new = outlook_with(mail)
    show_calendar(application, date(2026, 12, 9))
    assert ("Display",) in new.asked
    assert ("GoToDate", date(2026, 12, 9)) in new.values["view"].asked
    assert mail.asked == [("CurrentFolder",)]


def test_a_calendar_that_is_open_is_used_again():
    shown = window(1, state=1)  # minimized
    application, new = outlook_with(window(0), shown)
    show_calendar(application, date(2026, 12, 9))
    assert new.asked == []
    assert shown.values["WindowState"] == 2
    assert ("Activate",) in shown.asked


def test_a_calendar_shown_as_a_list_still_opens():
    shown = window(1)

    def cannot(_day):
        raise dispatch.ComError(0x80020003, "GoToDate")

    shown.values["view"].values["GoToDate"] = cannot
    show_calendar(outlook_with(shown)[0], date(2026, 12, 9))


# --- the helper process -----------------------------------------------------------------------


def helper(code):
    return [sys.executable, "-I", "-c", code]


def answer(code):
    return OutlookEvents(helper(code), limit_s=10).read(FIRST, AFTER)


def test_events_survive_the_way_through_the_pipe():
    items = (
        CalendarEvent('Zoë\'s \N{PARTY POPPER} "day"', at(9, 8), at(9, 9)),
        CalendarEvent("b", at(9), at(10), True),
    )
    events = Events(State.READY, FIRST, AFTER, until=at(20))
    back = unpack(pack(events, list(items)), FIRST, AFTER)
    assert [back.on(date(2026, 12, 9))] == [(items[1], items[0])]
    assert (back.state, back.until) == (State.READY, at(20))


def test_helper_gets_nothing_but_dates():
    events = answer(
        "import sys, json; assert sys.argv[1:] == ['read', '2026-11-01', '2027-02-01'];"
        "print(json.dumps({'state': 'closed', 'until': None, 'events': []}))"
    )
    assert events.state is State.CLOSED


@pytest.mark.parametrize("code", ["raise SystemExit(3)", f"print('{SECRET}')", "print('{}')", "print('[]')"])
def test_helper_that_fails(code, caplog):
    assert answer(code).state is State.FAILED
    assert SECRET not in caplog.text


def test_helper_that_does_not_exist():
    assert OutlookEvents(["no-such-program"]).read(FIRST, AFTER).state is State.FAILED
    assert not open_day(FIRST, ["no-such-program"])


def test_helper_that_hangs_is_ended():
    before = time.monotonic()
    source = OutlookEvents(helper("import time; time.sleep(60)"), limit_s=0.5)
    assert source.read(FIRST, AFTER).state is State.FAILED
    assert not open_day(FIRST, helper("import time; time.sleep(60)"), limit_s=0.5)
    assert time.monotonic() - before < 20


def test_closing_ends_a_helper_that_is_busy():
    source = OutlookEvents(helper("import time; time.sleep(60)"), limit_s=60)
    got = []
    thread = threading.Thread(target=lambda: got.append(source.read(FIRST, AFTER)))
    thread.start()
    while source._process is None:
        time.sleep(0.01)
    source.close()
    thread.join(20)
    assert got[0].state is State.FAILED
    assert source.read(FIRST, AFTER).state is State.FAILED  # and it starts no other one


@pytest.fixture
def pretended(monkeypatch):
    """The helper's own code, with something else for Outlook."""
    monkeypatch.setattr(dispatch, "initialize", lambda: None)
    monkeypatch.setattr(outlook_helper, "_window_there", lambda: False)
    monkeypatch.setattr(outlook_helper, "_PAUSE_S", 0)
    monkeypatch.setattr(outlook_helper, "_PATIENCE_S", 0.2)

    def use(application):
        def running(_name):
            if isinstance(application, Exception):
                raise application
            return application

        monkeypatch.setattr(dispatch, "running", running)
        return json.loads(outlook_helper.read(FIRST, AFTER))

    return use


def failing(code, times=10**9):
    application, _ = pretend([appointment("x", at(9, 8), at(9, 9))])
    works, left = application.values["GetNamespace"], [times]

    def answer(name):
        if left[0]:
            left[0] -= 1
            raise dispatch.ComError(code, "GetNamespace")
        return works(name)

    return Fake(GetNamespace=answer)


def test_helper_reads(pretended):
    raw = pretended(pretend([appointment("x", at(9, 8), at(9, 9))])[0])
    assert raw == {
        "state": "ready",
        "until": None,
        "events": [["x", "2026-12-09T08:00:00", "2026-12-09T09:00:00", False]],
    }


def test_helper_never_starts_outlook(pretended, monkeypatch):
    monkeypatch.setattr(dispatch, "start", lambda *_: pytest.fail("started Outlook"))
    assert pretended(dispatch.ComError(0x800401E3, "GetActiveObject"))["state"] == "closed"


def test_outlook_of_an_administrator_is_told_from_a_closed_one(pretended, monkeypatch):
    monkeypatch.setattr(outlook_helper, "_window_there", lambda: True)
    assert pretended(dispatch.ComError(0x800401E3, "GetActiveObject"))["state"] == "unreachable"


@pytest.mark.parametrize(
    ("code", "state"),
    [(0x80070005, "refused"), (0x80004004, "refused"), (0x80010001, "failed"), (0x800706BA, "failed")],
)
def test_problems_while_reading(pretended, code, state):
    assert pretended(failing(code))["state"] == state


def test_busy_outlook_is_asked_again(pretended):
    raw = pretended(failing(0x80010001, times=2))
    assert raw["state"] == "ready"
    assert len(raw["events"]) == 1


def test_helper_explains_itself(capsys):
    assert outlook_helper.main([]) == 2
    assert "read 2026-11-01" in capsys.readouterr().out


# --- automation -------------------------------------------------------------------------------


def test_values_go_to_a_real_object_and_back():
    dispatch.initialize()
    words = dispatch.start("Scripting.Dictionary", where=1)
    values = ["Zoë \N{PARTY POPPER}", "", True, False, -7, at(9, 9, 30), at(9, 9, 31)]
    for number, value in enumerate(values):
        words.call("Add", number, value)
    assert [words.get("Item", n) for n in range(len(values))] == values
    assert words.get("Count") == len(values)
    assert words.call("Exists", 99) is False
    another = dispatch.start("Scripting.Dictionary", where=1).same_kind(words)
    another.put("CompareMode", 1)
    assert (another.get("CompareMode"), another.get("Count")) == (1, 0)


def test_com_errors_have_the_real_code():
    dispatch.initialize()
    words = dispatch.start("Scripting.Dictionary", where=1)
    words.call("Add", "a", 1)
    with pytest.raises(dispatch.ComError) as error:
        words.call("Add", "a", 1)
    assert error.value.code == 0x800A01C9  # "This key is already associated"
    with pytest.raises(dispatch.ComError):
        words.get("NoSuchName")
    with pytest.raises(dispatch.ComError):
        dispatch.start("No.Such.Program")


def test_dates_for_a_filter_are_in_the_users_format():
    from sys_stat_widgets.win32.localtime import short_midnight

    text = short_midnight(date(2026, 12, 24))
    assert "24" in text
    assert "12" in text
