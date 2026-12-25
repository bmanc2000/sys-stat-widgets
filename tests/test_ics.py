"""Reading calendars, with made-up files. The rules for what repeats are compared with python-dateutil."""

import random
import time
from datetime import date, datetime, timedelta

import pytest
from dateutil import rrule

from sys_stat_widgets import ics
from sys_stat_widgets.ics import NotACalendarError, parse, read_rule
from sys_stat_widgets.win32 import localtime

NEW_YORK = """BEGIN:VTIMEZONE
TZID:Eastern Standard Time
BEGIN:STANDARD
DTSTART:16010101T020000
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=11
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=2SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE"""
ZONE = "TZID=Eastern Standard Time"
YEAR = date(2026, 1, 1), date(2027, 1, 1)


@pytest.fixture(autouse=True)
def in_new_york(monkeypatch):
    """The PC is in New York, wherever the tests run."""
    here = localtime.find_zone("Eastern Standard Time")
    from_utc, to_utc = localtime.from_utc, localtime.to_utc
    monkeypatch.setattr(localtime, "from_utc", lambda at, zone=None: from_utc(at, zone or here))
    monkeypatch.setattr(localtime, "to_utc", lambda at, zone=None: to_utc(at, zone or here))


def at(month, day, hour=0, minute=0, year=2026):
    return datetime(year, month, day, hour, minute)  # noqa: DTZ001


def event(*lines, uid="1", title="Meeting"):
    return "\n".join(["BEGIN:VEVENT", f"UID:{uid}", *([f"SUMMARY:{title}"] if title else []), *lines, "END:VEVENT"])


def file(*parts, name="Calendar"):
    return "\r\n".join(
        ["BEGIN:VCALENDAR", "VERSION:2.0", f"X-WR-CALNAME:{name}", *"\n".join(parts).split("\n"), "END:VCALENDAR", ""]
    )


def read(*parts, days=YEAR):
    return sorted(parse(file(NEW_YORK, *parts).encode()).between(*days)[0], key=lambda e: e.start)


def starts(*parts, days=YEAR):
    return [e.start for e in read(*parts, days=days)]


# --- single events ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "begins", "ends"),
    [
        (f"DTSTART;{ZONE}:20260701T090000", f"DTEND;{ZONE}:20260701T100000", at(7, 1, 9), at(7, 1, 10)),
        ("DTSTART:20260701T130000Z", "DURATION:PT1H30M", at(7, 1, 9), at(7, 1, 10, 30)),
        ("DTSTART:20260101T130000Z", "DTEND:20260101T140000Z", at(1, 1, 8), at(1, 1, 9)),
        ("DTSTART:20260701T090000", "DTEND:20260701T100000", at(7, 1, 9), at(7, 1, 10)),  # wherever one is
        ("DTSTART;TZID=Tokyo Standard Time:20260702T090000", "DURATION:PT1H", at(7, 1, 20), at(7, 1, 21)),
        ("DTSTART;TZID=Europe/Berlin:20260701T090000", "DURATION:PT1H", at(7, 1, 3), at(7, 1, 4)),
        ('DTSTART;TZID="Europe/Berlin":20260701T090000', "DURATION:PT1H", at(7, 1, 3), at(7, 1, 4)),
        ("DTSTART;TZID=Nowhere/Land:20260701T090000", "DURATION:PT1H", at(7, 1, 9), at(7, 1, 10)),
        (f"DTSTART;{ZONE}:20260701T220000", "DTEND;TZID=Europe/London:20260702T090000", at(7, 1, 22), at(7, 2, 4)),
        ("DTSTART:20260701T130000Z", "X-NOTHING:1", at(7, 1, 9), at(7, 1, 9)),
        ("DTSTART:20260701T130000Z", "DTEND:20260701T120000Z", at(7, 1, 9), at(7, 1, 9)),
    ],
)
def test_times(start, end, begins, ends):
    (found,) = read(event(start, end))
    assert (found.start, found.end, found.all_day) == (begins, ends, False)


@pytest.mark.parametrize(
    ("lines", "last"),
    [
        (["DTSTART;VALUE=DATE:20260701", "DTEND;VALUE=DATE:20260702"], at(7, 2)),
        (["DTSTART;VALUE=DATE:20260701"], at(7, 2)),
        (["DTSTART;VALUE=DATE:20260701", "DTEND;VALUE=DATE:20260701"], at(7, 2)),
        (["DTSTART;VALUE=DATE:20260701", "DTEND;VALUE=DATE:20260704"], at(7, 4)),
        (["DTSTART;VALUE=DATE:20260701", "DURATION:P3D"], at(7, 4)),
        (
            [
                "DTSTART;TZID=Tokyo Standard Time:20260701T000000",
                "DTEND;TZID=Tokyo Standard Time:20260702T000000",
                "X-MICROSOFT-CDO-ALLDAYEVENT:TRUE",
            ],
            at(7, 2),
        ),
    ],
)
def test_all_day(lines, last):
    (found,) = read(event(*lines))
    assert (found.start, found.end, found.all_day) == (at(7, 1), last, True)


def test_only_what_touches_the_days():
    parts = [
        event("DTSTART;VALUE=DATE:20260630", "DTEND;VALUE=DATE:20260701", uid="ends before"),
        event("DTSTART;VALUE=DATE:20260628", "DTEND;VALUE=DATE:20260702", uid="b", title="goes into it"),
        event(f"DTSTART;{ZONE}:20260731T230000", f"DTEND;{ZONE}:20260801T010000", uid="c", title="goes out of it"),
        event(f"DTSTART;{ZONE}:20260801T000000", "DURATION:PT1H", uid="begins after"),
        event(f"DTSTART;{ZONE}:20260701T000000", uid="d", title="no length"),
    ]
    assert [e.title for e in read(*parts, days=(date(2026, 7, 1), date(2026, 8, 1)))] == [
        "goes into it",
        "no length",
        "goes out of it",
    ]


def test_titles():
    day = "DTSTART;VALUE=DATE:20260701"
    parts = [
        event(day, uid="1", title=None),
        event(day, uid="2", title="  "),
        event(day, "CLASS:PRIVATE", uid="3", title="Secret"),
        event(day, "CLASS:CONFIDENTIAL", uid="4", title="Secret"),
        event(day, r'SUMMARY;LANGUAGE=en-us;X="a:b":Lunch\, then\; tea\nand \\ cake: yes', uid="5", title=None),
        event(day, "STATUS:CANCELLED", uid="6"),
        event(day, uid="7", title="Canceled: Meeting"),
    ]
    titles = [e.title for e in read(*parts)]
    assert titles == ["(No title)", "(No title)", "Private", "Private", r"Lunch, then; tea and \ cake: yes"]


def test_alarm_does_not_change_its_event():
    alarm = "BEGIN:VALARM\nDURATION:PT15M\nSUMMARY:Reminder\nDTSTART:20200101T000000Z\nEND:VALARM"
    (found,) = read(event(alarm, "DTSTART:20260701T130000Z", "DTEND:20260701T140000Z"))
    assert (found.title, found.end) == ("Meeting", at(7, 1, 10))


def test_name_of_a_zone_with_a_colon_and_without_quotes():
    zone = NEW_YORK.replace("Eastern Standard Time", "(UTC-09:00) Made up").replace("-0400", "-0900")
    zone = zone.replace("-0500", "-0900")
    (found,) = read(zone, event("DTSTART;TZID=(UTC-09:00) Made up;VALUE=DATE-TIME:20260701T090000"))
    assert found.start == at(7, 1, 14)


# --- the file ---------------------------------------------------------------------------------


def test_folded_lines_and_encodings():
    title = "Besprechung über Zürich, 東京 und \N{SNOWMAN}"
    text = file(event("DTSTART;VALUE=DATE:20260701", title=title.replace(",", "\\,")), name="Büro")
    first, rest = text.encode().split(b"\r\n", 1)
    folded = b"\r\n".join(b"\r\n ".join(bytes([c]) for c in line) for line in rest.split(b"\r\n"))
    folded = first + b"\r\n" + folded
    for data in (text.encode(), b"\xef\xbb\xbf" + text.encode(), text.encode("utf-16"), folded):
        calendar = parse(data)
        assert calendar.name == "Büro"
        assert calendar.between(*YEAR)[0][0].title == title
    old = parse(file(event("DTSTART;VALUE=DATE:20260701", title="Zürich")).encode("cp1252"))
    assert old.between(*YEAR)[0][0].title == "Zürich"
    for ending in (b"\n", b"\r"):
        assert len(parse(text.encode().replace(b"\r\n", ending))) == 1


@pytest.mark.parametrize("data", [b"", b"<!DOCTYPE html><html>", b"BEGIN:VCARD\nEND:VCARD", b"\xff\xfe", b"{}"])
def test_other_things_are_not_a_calendar(data):
    with pytest.raises(NotACalendarError):
        parse(data)


def test_empty_calendar_is_one():
    calendar = parse(b"BEGIN:VCALENDAR\nEND:VCALENDAR")
    assert (len(calendar), calendar.name, calendar.busy_only) == (0, "", False)


def test_bad_events_do_not_hide_the_others():
    good = event("DTSTART;VALUE=DATE:20260701", uid="good")
    bad = [
        event("DTSTART:yesterday", uid="1"),
        event(uid="2"),
        event("DTSTART:20261345T990000Z", uid="3"),
        event("DTSTART:20260701T000000Z", "RRULE:FREQ=SECONDLY", uid="4"),
        event("DTSTART:20260701T000000Z", "RRULE:nonsense", uid="5"),
        event("DTSTART:00010101T000000Z", "RRULE:FREQ=DAILY", uid="6"),
        event("DTSTART:20260701T000000Z", "RRULE:FREQ=DAILY;INTERVAL=0", uid="7"),
    ]
    assert "Meeting" in [e.title for e in read(*bad, good)]
    with pytest.raises(NotACalendarError):
        parse(file(*bad[:3]).encode())  # rather than a calendar that looks empty


def test_nothing_private_is_printed():
    calendar = parse(file(event("DTSTART;VALUE=DATE:20260701", title="Secret")).encode())
    assert "Secret" not in repr(calendar) + repr(calendar._items)


@pytest.mark.parametrize(
    ("titles", "only"), [(["Busy", "Tentative"], True), (["Busy", "Lunch"], False), (["Busy", None], False)]
)
def test_calendar_that_only_shows_when_one_is_busy(titles, only):
    parts = [event("DTSTART;VALUE=DATE:20260701", uid=str(i), title=t) for i, t in enumerate(titles)]
    assert parse(file(*parts).encode()).busy_only is only


# --- recurring --------------------------------------------------------------------------------


def test_series_keeps_its_time_of_day_when_the_clocks_change():
    found = starts(event(f"DTSTART;{ZONE}:20260302T090000", "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=3"))
    assert found == [at(3, 2, 9), at(3, 9, 9), at(3, 16, 9)]
    berlin = event("DTSTART;TZID=W. Europe Standard Time:20260302T090000", "RRULE:FREQ=WEEKLY;COUNT=5")
    assert [s.hour for s in starts(berlin)] == [3, 4, 4, 4, 3]  # the clocks there change three weeks later


def test_night_in_which_the_clocks_change():
    night = event(f"DTSTART;{ZONE}:20260307T220000", f"DTEND;{ZONE}:20260308T060000", "RRULE:FREQ=DAILY;COUNT=2")
    assert [e.end for e in read(night)] == [at(3, 8, 6), at(3, 9, 6)]
    skipped = event(f"DTSTART;{ZONE}:20260308T023000")
    assert starts(skipped) == [at(3, 8, 3, 30)]
    twice = parse(file(NEW_YORK, event(f"DTSTART;{ZONE}:20261101T013000")).encode())._items[0]
    assert twice.zone.to_utc(twice.start) == at(11, 1, 5, 30)  # the first of the two


def test_end_of_a_series():
    daily = f"DTSTART;{ZONE}:20260701T200000"
    assert len(starts(event(daily, "RRULE:FREQ=DAILY;UNTIL=20260704T000000Z"))) == 3  # which is 20:00 the day before
    assert len(starts(event(daily, "RRULE:FREQ=DAILY;UNTIL=20260703T235959Z"))) == 2
    assert len(starts(event(daily, "RRULE:FREQ=DAILY;UNTIL=20260703"))) == 3
    assert len(starts(event(daily, "RRULE:FREQ=DAILY;UNTIL=20260703T200000"))) == 3
    whole = "DTSTART;VALUE=DATE:20260701"
    for until in ("20260703", "20260703T000000Z", "20260703T040000Z"):
        assert len(starts(event(whole, f"RRULE:FREQ=DAILY;UNTIL={until}"))) == 3


def test_series_from_long_ago():
    old = event("DTSTART;VALUE=DATE:19040229", "RRULE:FREQ=YEARLY")
    assert starts(old, days=(date(2028, 1, 1), date(2029, 1, 1))) == [at(2, 29, year=2028)]
    assert starts(old) == []
    long = event("DTSTART;VALUE=DATE:20250101", "DTEND;VALUE=DATE:20250111", "RRULE:FREQ=MONTHLY")
    (first, *_) = read(long, days=(date(2026, 7, 5), date(2026, 7, 6)))
    assert (first.start, first.end) == (at(7, 1), at(7, 11))


def test_exceptions():
    series = [f"DTSTART;{ZONE}:20260706T090000", f"DTEND;{ZONE}:20260706T100000", "RRULE:FREQ=WEEKLY;COUNT=6"]
    parts = [
        # Outlook writes what is changed before or after the series.
        event(f"RECURRENCE-ID;{ZONE}:20260713T090000", f"DTSTART;{ZONE}:20260714T150000", title="Moved"),
        event(*series, f"EXDATE;{ZONE}:20260720T090000,20260727T090000"),
        event("RECURRENCE-ID:20260803T130000Z", "DTSTART:20260803T130000Z", "STATUS:CANCELLED"),
    ]
    found = [(e.title, e.start) for e in read(*parts)]
    assert found == [("Meeting", at(7, 6, 9)), ("Moved", at(7, 14, 15)), ("Meeting", at(8, 10, 9))]
    # Moved out of the days that are looked at, or into them.
    assert starts(*parts, days=(date(2026, 7, 13), date(2026, 7, 14))) == []
    assert starts(*parts, days=(date(2026, 7, 14), date(2026, 7, 15))) == [at(7, 14, 15)]


def test_exceptions_of_whole_days():
    series = ["DTSTART;VALUE=DATE:20260701", "RRULE:FREQ=DAILY;COUNT=5", "EXDATE;VALUE=DATE:20260702"]
    parts = [
        event(*series, "EXDATE:20260703T000000Z", "EXDATE:20260704T040000Z"),
        event("RECURRENCE-ID;VALUE=DATE:20260705", "DTSTART;VALUE=DATE:20260710", title="Moved"),
    ]
    assert starts(*parts) == [at(7, 1), at(7, 10)]
    timed = event(f"DTSTART;{ZONE}:20260701T090000", "RRULE:FREQ=DAILY;COUNT=3", "EXDATE;VALUE=DATE:20260702")
    assert starts(timed) == [at(7, 1, 9), at(7, 3, 9)]


def test_more_dates():
    more = event(
        f"DTSTART;{ZONE}:20260701T090000", "RDATE:20260710T130000Z,20260711T130000Z/PT1H", "RDATE;VALUE=DATE:20260712"
    )
    assert starts(more) == [at(7, 1, 9), at(7, 10, 9), at(7, 11, 9), at(7, 12, 9)]


def test_changed_date_of_a_private_or_canceled_series():
    series = [f"DTSTART;{ZONE}:20260706T090000", "RRULE:FREQ=WEEKLY;COUNT=2"]
    change = event(f"RECURRENCE-ID;{ZONE}:20260713T090000", f"DTSTART;{ZONE}:20260714T150000", title="Secret")
    assert [e.title for e in read(event(*series, "CLASS:PRIVATE"), change)] == ["Private", "Private"]
    assert read(event(*series, "STATUS:CANCELLED"), change) == []
    assert [e.title for e in read(change)] == ["Secret"]  # its series is not in the file


def test_versions():
    day = "DTSTART;VALUE=DATE:20260701"
    assert [e.title for e in read(event(day, "SEQUENCE:2", title="New"), event(day, "SEQUENCE:1", title="Old"))] == [
        "New"
    ]
    assert len(read(event(day), event("DTSTART;VALUE=DATE:20260702"))) == 2  # the same UID, but another event
    without = "\n".join(["BEGIN:VEVENT", day, "END:VEVENT"])
    assert len(read(without, without)) == 2


def random_rule(pick):
    every = pick.choice(["DAILY", "WEEKLY", "MONTHLY", "YEARLY"])
    parts = [f"FREQ={every}", f"INTERVAL={pick.choice([1, 1, 2, 3, 5])}", f"WKST={pick.choice(['MO', 'SU'])}"]
    days = pick.sample(list(ics._WEEKDAYS), pick.randint(1, 3))
    if pick.random() < 0.5:
        if every in ("MONTHLY", "YEARLY") and pick.random() < 0.6:
            days = [f"{pick.choice([1, 2, 3, 4, 5, -1, -2])}{d}" for d in days]
        parts.append("BYDAY=" + ",".join(days))
    elif every in ("DAILY", "MONTHLY", "YEARLY") and pick.random() < 0.6:
        parts.append("BYMONTHDAY=" + ",".join(str(pick.choice([1, 13, 28, 30, 31, -1, -3])) for _ in range(2)))
    elif every == "YEARLY" and pick.random() < 0.3:
        parts.append(f"BYYEARDAY={pick.choice([1, 60, 200, 366, -1])}")
    if pick.random() < 0.4:
        parts.append("BYMONTH=" + ",".join(map(str, sorted(pick.sample(range(1, 13), 3)))))
    if every != "DAILY" and "BY" in parts[-1] and pick.random() < 0.4:
        parts.append(f"BYSETPOS={pick.choice([1, 2, -1])}")
    if (end := pick.random()) < 0.3:
        parts.append(f"COUNT={pick.randint(1, 40)}")
    elif end < 0.6:
        parts.append(f"UNTIL=20{pick.randint(21, 30)}0615T090000")
    return ";".join(parts)


def test_rules_are_those_of_dateutil():
    pick = random.Random(5545)
    low, high = at(1, 1, year=2025), at(12, 31, year=2030)
    for _ in range(200):  # 3000 agree as well, but dateutil needs a minute for those that nothing fits
        start = at(1, 1, 9, year=2019) + timedelta(days=pick.randrange(1500))
        text = random_rule(pick)
        ours = [s for s in read_rule(text, start, ics._HERE).starts(start, low, high) if s >= low]
        assert ours == rrule.rrulestr(text, dtstart=start).between(low, high, inc=True), (text, start)


# --- large ones -------------------------------------------------------------------------------


def test_thousands_of_events_are_quick():
    import time

    many = [
        event(f"DTSTART;{ZONE}:2026{i % 12 + 1:02}{i % 28 + 1:02}T090000", "DESCRIPTION:" + "text " * 100, uid=str(i))
        for i in range(8000)
    ]
    many += [event(f"DTSTART;{ZONE}:20100104T100000", "RRULE:FREQ=DAILY", uid=f"s{i}") for i in range(20)]
    data = file(NEW_YORK, *many).encode()
    began = time.perf_counter()
    calendar = parse(data)
    found, until = calendar.between(date(2026, 6, 1), date(2026, 9, 1))
    assert time.perf_counter() - began < 5  # about half a second, but the PC can be busy
    assert until is None
    assert len(found) == 20 * 92 + sum(i % 12 in (5, 6, 7) for i in range(8000))
    found, until = calendar.between(*YEAR)
    assert len(found) == ics.MOST_EVENTS
    assert at(4, 1) < until < at(12, 1)


def test_rule_that_nothing_fits_ends():
    assert starts(event("DTSTART:20260701T000000Z", "RRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30")) == [at(6, 30, 20)]


# --- how long it takes ------------------------------------------------------------------------


def test_events_are_worked_out_once(monkeypatch):
    calendar = parse(file(NEW_YORK, event("DTSTART:20260701T130000Z", "RRULE:FREQ=DAILY")).encode())
    asked = []
    from_utc = localtime.from_utc
    monkeypatch.setattr(localtime, "from_utc", lambda *a: asked.append(1) or from_utc(*a))
    first = calendar.between(*YEAR)
    count = len(asked)
    assert calendar.between(*YEAR) is first
    assert len(asked) == count > 100
    monkeypatch.setattr(localtime, "current_zone", lambda: b"another place")
    assert calendar.between(*YEAR) == first
    assert len(asked) == 2 * count
    assert calendar.between(date(2027, 1, 1), date(2027, 2, 1))[0][0].start.year == 2027


def test_kernel32_is_loaded_once(monkeypatch):
    monkeypatch.setattr(localtime.ctypes, "WinDLL", lambda *_a, **_k: pytest.fail("loaded again"))
    assert localtime.from_utc(localtime.to_utc(at(7, 1, 9))) == at(7, 1, 9)


@pytest.mark.parametrize(
    ("rule", "left_out"),
    [("FREQ=DAILY;COUNT=400000", 300), ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30;COUNT=5", 277)],
)
def test_what_repeats_too_often_takes_nothing_from_the_others(rule, left_out):
    began = time.perf_counter()
    endless = [event(f"DTSTART;{ZONE}:16010101T090000", f"RRULE:{rule}", uid=f"x{i}") for i in range(300)]
    usual = event("DTSTART:20260701T130000Z", uid="usual", title="Usual")
    weekly = event("DTSTART:20260701T140000Z", "RRULE:FREQ=WEEKLY;COUNT=2", uid="weekly", title="Weekly")
    calendar = parse(file(NEW_YORK, *endless, weekly, usual).encode())
    found, until = calendar.between(date(2026, 7, 1), date(2026, 8, 1))
    assert [e.title for e in sorted(found, key=lambda e: e.start)] == ["Usual", "Weekly", "Weekly"]
    assert (until, calendar.left_out) == (None, left_out)
    assert time.perf_counter() - began < 10
