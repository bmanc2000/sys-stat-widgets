"""Reads a calendar in the iCalendar format (RFC 5545), as Outlook publishes it. No Qt.

Written for this app rather than taken from a package. Those that expand recurring events are under the LGPL or read
every line of every event, seconds for a full calendar, and python-dateutil walks each series from its first day and
never ends with a rule that nothing fits. The rules here are compared with python-dateutil in the tests.

Nothing here logs or prints anything of an event.
"""

import bisect
import calendar as months
import codecs
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Protocol

from sys_stat_widgets.events import CalendarEvent
from sys_stat_widgets.win32 import localtime

if TYPE_CHECKING:
    from collections.abc import Iterator

MOST_EVENTS = 5000  # in the months that are looked at
# How much is worked out of what repeats, in steps of some microseconds: an ordinary calendar needs a few thousand.
_MOST_STEPS, _MOST_FOR_ONE = 200_000, 40_000
_STEPS_A_YEAR = 20  # that take as long as going through all days of one
_LONGEST_TEXT = 1000
_DAY = timedelta(days=1)
_NOT_READABLE = (ValueError, OverflowError, OSError, KeyError, IndexError)
# What Outlook writes instead of titles when only the availability is published, in some languages.
_BUSY_WORDS = {
    *("busy", "free", "tentative", "away", "out of office", "working elsewhere"),
    *("gebucht", "beschäftigt", "frei", "mit vorbehalt", "abwesend", "occupé", "libre", "ocupado", "occupato", "bezet"),
}
_WANTED = {
    *("UID", "SUMMARY", "DTSTART", "DTEND", "DURATION", "RRULE", "RDATE", "EXDATE", "RECURRENCE-ID", "STATUS", "CLASS"),
    *("SEQUENCE", "TZID", "TZOFFSETFROM", "TZOFFSETTO", "X-WR-CALNAME", "NAME", "X-MICROSOFT-CDO-ALLDAYEVENT"),
}
_DATES = {"DTSTART", "DTEND", "RDATE", "EXDATE", "RECURRENCE-ID"}
_NAME = re.compile(r"[A-Za-z0-9-]+")
_TEXT = re.compile(r'[A-Za-z0-9-]+(?:;(?:"[^"]*"|[^":])*)?:(.*)', re.DOTALL)  # a colon can be inside of quotes
_ZONE = re.compile(r';TZID=(?:"([^"]*)"|(.*?))(?:;[A-Z-]+=|$)', re.IGNORECASE)
_MOMENT = re.compile(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)?(Z?))?", re.IGNORECASE)
_DURATION = re.compile(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", re.IGNORECASE)
_WEEKDAYS = {name: i for i, name in enumerate(("MO", "TU", "WE", "TH", "FR", "SA", "SU"))}


class NotACalendarError(Exception):
    pass


class _TooMuchError(ValueError):
    """Something repeats so often that working it out would take too long."""


class _Work:
    """Working out the events of one calendar: how much more of it there may be, and the times converted so far."""

    def __init__(self) -> None:
        self._left, self._left_for_one = _MOST_STEPS, _MOST_FOR_ONE
        self._local: dict[datetime, datetime] = {}
        self._utc: dict[tuple[int, datetime], datetime] = {}

    def next(self) -> None:
        """Another event, so that one alone can't use up everything."""
        self._left_for_one = _MOST_FOR_ONE

    def step(self, count: int = 1) -> None:
        self._left -= count
        self._left_for_one -= count
        if self._left < 0 or self._left_for_one < 0:
            raise _TooMuchError

    def local(self, moment: datetime) -> datetime:
        """In the time zone of this PC."""
        if moment not in self._local:
            self._local[moment] = localtime.from_utc(moment)
        return self._local[moment]

    def utc(self, zone: Zone, wall: datetime) -> datetime:
        key = id(zone), wall
        if key not in self._utc:
            self._utc[key] = zone.to_utc(wall)
        return self._utc[key]


# --- time zones -------------------------------------------------------------------------------


class Zone(Protocol):
    def to_utc(self, wall: datetime) -> datetime: ...
    def to_wall(self, utc: datetime) -> datetime: ...


class _Utc:
    def to_utc(self, wall: datetime) -> datetime:
        return wall

    to_wall = to_utc


class _OfWindows:
    """A zone Windows knows, or without one the zone of this PC."""

    def __init__(self, zone: object = None) -> None:
        self._zone = zone

    def to_utc(self, wall: datetime) -> datetime:
        return localtime.to_utc(wall, self._zone)

    def to_wall(self, utc: datetime) -> datetime:
        return localtime.from_utc(utc, self._zone)


class _Defined:
    """A zone as the file itself describes it, in VTIMEZONE."""

    def __init__(self, changes: list[tuple[datetime, timedelta, timedelta]]) -> None:
        """``changes``: the local time each happens at, in the offset before it; that offset, and the one after it."""
        changes.sort(key=lambda c: c[0] - c[1])
        self._changes = changes
        self._walls = [wall for wall, _, _ in changes]
        self._moments = [wall - before for wall, before, _ in changes]

    def to_utc(self, wall: datetime) -> datetime:
        i = bisect.bisect_right(self._walls, wall) - 1
        if i < 0:
            return wall - self._changes[0][1]
        at, before, after = self._changes[i]
        # A time that is skipped in spring counts by the offset before it, as RFC 5545 asks.
        return wall - (before if wall < at + (after - before) else after)

    def to_wall(self, utc: datetime) -> datetime:
        i = bisect.bisect_right(self._moments, utc) - 1
        return utc + (self._changes[0][1] if i < 0 else self._changes[i][2])


_UTC, _HERE = _Utc(), _OfWindows()


# --- recurring --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Rule:
    """RRULE, for what repeats by day, week, month or year."""

    every: str
    interval: int = 1
    count: int | None = None
    until: datetime | None = None  # the last start that is allowed, in the time zone of the event
    by_day: tuple[tuple[int, int], ...] = ()  # which one in the month or year, or 0, and the weekday
    by_month_day: tuple[int, ...] = ()
    by_year_day: tuple[int, ...] = ()
    by_month: tuple[int, ...] = ()
    by_position: tuple[int, ...] = ()
    week_start: int = 0

    def starts(self, start: datetime, low: datetime, high: datetime, work: _Work | None = None) -> Iterator[datetime]:
        """In order, up to and including ``high``. Some before ``low`` can be among them."""
        work = work or _Work()
        steps = _STEPS_A_YEAR if self.every == "YEARLY" else 1
        if self.until is not None:
            high = min(high, self.until)
        # Without a count the part before what is looked at can be skipped.
        n = 0 if self.count is not None or low <= start else max(self._periods(start.date(), low.date()) - 1, 0)
        found = 0
        while (first := self._first_day(start.date(), n)) <= high.date():
            work.step(steps)
            days = sorted(self._days(first, start.date()))
            if self.by_position:
                chosen = {p - 1 if p > 0 else len(days) + p for p in self.by_position}
                days = [day for i, day in enumerate(days) if i in chosen]
            for day in days:
                at = datetime.combine(day, start.time())
                if at < start:
                    continue
                found += 1
                if at > high or (self.count is not None and found > self.count):
                    return
                yield at
            n += 1

    def steps_before(self, start: datetime, first: datetime) -> int:
        """With a count, what comes before has to be counted too."""
        periods = max(self._periods(start.date(), first.date()), 0)
        return 1 + periods * (_STEPS_A_YEAR if self.every == "YEARLY" else 1)

    def _periods(self, start: date, day: date) -> int:
        """How many lie between two days."""
        match self.every:
            case "DAILY":
                count = (day - start).days
            case "WEEKLY":
                count = (day - self._week(start)).days // 7
            case "MONTHLY":
                count = 12 * (day.year - start.year) + day.month - start.month
            case _:
                count = day.year - start.year
        return count // self.interval

    def _first_day(self, start: date, n: int) -> date:
        n *= self.interval
        match self.every:
            case "DAILY":
                return start + n * _DAY
            case "WEEKLY":
                return self._week(start) + 7 * n * _DAY
            case "MONTHLY":
                year, month = divmod(12 * start.year + start.month - 1 + n, 12)
                return date(year, month + 1, 1)
        return date(start.year + n, 1, 1)

    def _week(self, day: date) -> date:
        return day - (day.weekday() - self.week_start) % 7 * _DAY

    def _days(self, first: date, start: date) -> set[date]:
        """Those of the period that begins with ``first``."""
        match self.every:
            case "DAILY":
                return {first} if self._allows(first) else set()
            case "WEEKLY":
                weekdays = {weekday for _, weekday in self.by_day} or {start.weekday()}
                week = (first + i * _DAY for i in range(7))
                return {day for day in week if day.weekday() in weekdays and self._allows(day)}
            case "MONTHLY":
                return self._in_month(first, start) if first.month in (self.by_month or (first.month,)) else set()
        length = 366 if months.isleap(first.year) else 365
        if self.by_year_day:
            return {day for day in _numbered(first, length, self.by_year_day) if self._allows(day)}
        if self.by_month or self.by_month_day:
            each = (first.replace(month=m) for m in self.by_month or range(1, 13))
            return {day for month in each for day in self._in_month(month, start)}
        if self.by_day:
            return _weekdays(first, length, self.by_day)
        return self._in_month(first.replace(month=start.month), start)

    def _allows(self, day: date) -> bool:
        length = months.monthrange(day.year, day.month)[1]
        return (
            (not self.by_month or day.month in self.by_month)
            and (not self.by_month_day or day.day in self.by_month_day or day.day - length - 1 in self.by_month_day)
            and (not self.by_day or any(day.weekday() == weekday for _, weekday in self.by_day))
        )

    def _in_month(self, first: date, start: date) -> set[date]:
        length = months.monthrange(first.year, first.month)[1]
        if not self.by_day:
            return _numbered(first, length, self.by_month_day or (start.day,))
        days = _weekdays(first, length, self.by_day)
        return days & _numbered(first, length, self.by_month_day) if self.by_month_day else days


def _numbered(first: date, length: int, numbers: tuple[int, ...]) -> set[date]:
    return {first + ((n if n > 0 else length + n + 1) - 1) * _DAY for n in numbers if 1 <= abs(n) <= length}


def _weekdays(first: date, length: int, wanted: tuple[tuple[int, int], ...]) -> set[date]:
    found = set()
    for n, weekday in wanted:
        days = range((weekday - first.weekday()) % 7, length, 7)
        if n == 0:
            found.update(days)
        elif abs(n) <= len(days):
            found.add(days[n - 1 if n > 0 else n])
    return {first + i * _DAY for i in found}


def read_rule(text: str, start: datetime, zone: Zone | None) -> Rule:
    """Raises ``ValueError`` for one that is not understood."""
    parts = dict(part.upper().split("=", 1) for part in text.replace(" ", "").strip(";").split(";"))

    def numbers(name: str, most: int) -> tuple[int, ...]:
        found = tuple(int(n) for n in parts.pop(name, "").split(",") if n)
        if any(not 1 <= abs(n) <= most for n in found):
            raise ValueError(name)
        return found

    by_day = [(int(d[:-2] or 0), _WEEKDAYS[d[-2:]]) for d in parts.pop("BYDAY", "").split(",") if d]
    count, until = parts.pop("COUNT", None), parts.pop("UNTIL", None)
    rule = Rule(
        parts.pop("FREQ"),
        int(parts.pop("INTERVAL", 1)),
        None if count is None else int(count),
        None if until is None else _until(until, zone),
        tuple(by_day),
        numbers("BYMONTHDAY", 31),
        numbers("BYYEARDAY", 366),
        numbers("BYMONTH", 12),
        numbers("BYSETPOS", 366),
        _WEEKDAYS[parts.pop("WKST", "MO")],
    )
    for name, own in (("BYHOUR", start.hour), ("BYMINUTE", start.minute), ("BYSECOND", start.second)):
        if int(parts.pop(name, own)) != own:
            raise ValueError(name)
    left = {name for name in parts if not name.startswith("X-")}  # such as BYWEEKNO
    if left or rule.every not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or rule.interval < 1:
        raise ValueError("RRULE")
    return rule


def _until(text: str, zone: Zone | None) -> datetime:
    at, kind = _moment(text)
    if zone is None:
        return datetime.combine(_day_of(at, kind), time())
    if kind == "date":
        return datetime.combine(at, time.max)
    return zone.to_wall(at) if kind == "utc" else at


# --- one event --------------------------------------------------------------------------------


@dataclass(slots=True)
class _Item:
    title: str = field(repr=False)
    start: datetime  # in its zone
    end: datetime
    zone: Zone | None  # none: all day
    end_zone: Zone | None
    rule: Rule | None = None
    more: list[datetime] = field(default_factory=list)  # RDATE, in its zone
    left_out: set[datetime] = field(default_factory=set)  # moments, in UTC
    days_left_out: set[date] = field(default_factory=set)

    @property
    def repeats(self) -> bool:
        return self.rule is not None or bool(self.more)

    def cost(self, first: datetime) -> int:
        """About how much work there is before the days that are looked at."""
        rule = self.rule
        return int(self.repeats) if rule is None or rule.count is None else rule.steps_before(self.start, first)

    def between(self, first: datetime, after: datetime, work: _Work) -> Iterator[CalendarEvent]:
        if not self.repeats:
            if self.start - 2 * _DAY < after and self.end + 2 * _DAY > first:
                yield from self._shown(self.start, first, after, work)
            return
        work.next()
        work.step(1 + len(self.more) // 10)
        # Two days more on both sides, for what lies between two time zones.
        low, high = first - max(self.end - self.start, timedelta()) - 2 * _DAY, after + 2 * _DAY
        starts = {self.start, *self.more}
        if self.rule is not None:
            starts.update(self.rule.starts(self.start, low, high, work))
        for start in sorted(starts):
            if low <= start <= high:
                work.step()
                yield from self._shown(start, first, after, work)

    def _shown(self, wall: datetime, first: datetime, after: datetime, work: _Work) -> Iterator[CalendarEvent]:
        length = self.end - self.start
        if self.zone is None:
            if wall.date() in self.days_left_out:
                return
            start, end = wall, wall + length
        else:
            moment = work.utc(self.zone, wall)
            if moment in self.left_out or wall.date() in self.days_left_out:
                return
            start = work.local(moment)
            if self.end_zone is self.zone:  # it ends at the same time of day, also when the clocks change
                last = work.utc(self.zone, wall + length)
            else:
                last = moment + (work.utc(self.end_zone, self.end) - work.utc(self.zone, self.start))
            end = max(work.local(last), start)
        if start < after and (end > first or start >= first):
            yield CalendarEvent(self.title, start, end, self.zone is None)


class IcsCalendar:
    def __init__(self, name: str, items: list[_Item], skipped: int, busy_only: bool) -> None:
        self.name, self.skipped, self.busy_only = name, skipped, busy_only
        self._items = items
        self.left_out = 0  # events that repeat too often to be worked out, in the days asked for last
        self._known: tuple[object, tuple[tuple[CalendarEvent, ...], datetime | None]] | None = None

    def __repr__(self) -> str:
        return f"IcsCalendar({len(self._items)} events, {self.skipped} skipped)"

    def __len__(self) -> int:
        return len(self._items)

    def between(self, first: date, after: date) -> tuple[tuple[CalendarEvent, ...], datetime | None]:
        """The events of these days, and if there are too many from when on some are missing.

        The last answer is kept, as the same days are asked for again and again.
        """
        asked = first, after, localtime.current_zone()
        if self._known is None or self._known[0] != asked:
            self._known = asked, self._between(first, after)
        return self._known[1]

    def _between(self, first: date, after: date) -> tuple[tuple[CalendarEvent, ...], datetime | None]:
        begins, ends = datetime.combine(first, time()), datetime.combine(after, time())
        found: list[CalendarEvent] = []
        work, left_out = _Work(), 0
        for item in sorted(self._items, key=lambda item: item.cost(begins)):  # so that the least is left out
            try:
                found += list(item.between(begins, ends, work))
            except _TooMuchError:
                left_out += 1
            except _NOT_READABLE:  # such as a time no calendar has
                continue
        self.left_out = left_out
        if len(found) <= MOST_EVENTS:
            return tuple(found), None
        found.sort(key=lambda e: e.start)
        return tuple(found[:MOST_EVENTS]), max(found[MOST_EVENTS].start, begins)


# --- the file ---------------------------------------------------------------------------------


type _Lines = defaultdict[str, list[str]]  # whole lines, by the name they begin with


def parse(data: bytes) -> IcsCalendar:
    """Raises ``NotACalendarError``."""
    calendar, zones, events = _components(_text(data))
    defined = {}
    work = _Work()
    for lines in zones:
        work.next()
        try:
            defined[_plain(lines, "TZID")] = _defined_zone(lines, work)
        except _NOT_READABLE:
            continue
    return _Reader(defined).calendar(_plain(calendar, "X-WR-CALNAME") or _plain(calendar, "NAME"), events)


def _text(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        data = data.decode("utf-16", "replace").encode()
    data = data.removeprefix(codecs.BOM_UTF8).lstrip()
    if not data[:15].upper().startswith(b"BEGIN:VCALENDAR"):
        raise NotACalendarError
    # Unfolded before it is decoded, as a line can be folded in the middle of a character.
    data = re.sub(rb"(?:\r\n|\r|\n)[ \t]", b"", data)
    try:
        return data.decode()
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _components(text: str) -> tuple[_Lines, list[_Lines], list[_Lines]]:
    calendar: _Lines = defaultdict(list)
    zones: list[_Lines] = []
    events: list[_Lines] = []
    into: list[_Lines | None] = []  # where the lines go of the parts that are open; none: nowhere, such as an alarm's
    for line in re.split(r"[\r\n]+", text):
        named = _NAME.match(line)
        name = named[0].upper() if named else ""
        if name == "BEGIN":
            kind = line[6:].strip().upper()
            place = None
            if kind == "VCALENDAR":
                place = calendar
            elif kind in ("VEVENT", "VTIMEZONE"):
                place = defaultdict(list)
                (events if kind == "VEVENT" else zones).append(place)
            elif kind in ("STANDARD", "DAYLIGHT") and into and into[-1] is not None:
                place = defaultdict(list)
                into[-1].setdefault("PARTS", []).append(place)
            into.append(place)
        elif name == "END":
            if into:
                into.pop()
        elif name in _WANTED and into and into[-1] is not None:
            into[-1][name].append(line)
    return calendar, zones, events


def _plain(lines: _Lines, name: str) -> str:
    """The text of the first line with this name."""
    found = _TEXT.fullmatch(lines[name][0]) if name in lines else None
    if found is None:
        return ""
    text = re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], found[1][:_LONGEST_TEXT])
    return " ".join(text.split())


def _moment(text: str) -> tuple[datetime, str]:
    """A date or a time, and which: date, utc or local."""
    found = _MOMENT.fullmatch(text.strip())
    if found is None:
        raise ValueError("not a time")
    year, month, day, hour, minute, second, utc = found.groups()
    if hour is None:
        return datetime(int(year), int(month), int(day)), "date"  # noqa: DTZ001
    at = datetime(int(year), int(month), int(day), int(hour), int(minute), min(int(second or 0), 59))  # noqa: DTZ001
    return at, "utc" if utc else "local"


def _day_of(at: datetime, kind: str) -> date:
    """The day that is meant where an event lasts all day but a time is given."""
    return (localtime.from_utc(at) if kind == "utc" and at.time() != time() else at).date()


def _defined_zone(lines: _Lines, work: _Work) -> _Defined:
    changes = []
    for part in lines["PARTS"]:
        before, after = _offset(_plain(part, "TZOFFSETFROM")), _offset(_plain(part, "TZOFFSETTO"))
        start = _moment(part["DTSTART"][0].rpartition(":")[2])[0]
        starts = {start}
        if "RRULE" in part:
            rule = read_rule(_plain(part, "RRULE"), start, _Fixed(before))
            starts.update(rule.starts(start, datetime(1970, 1, 1), datetime(2100, 1, 1), work))  # noqa: DTZ001
        for line in part["RDATE"]:
            starts.update(_moment(text.partition("/")[0])[0] for text in line.rpartition(":")[2].split(","))
        changes += [(at, before, after) for at in starts]
    if not changes:
        raise ValueError("VTIMEZONE")
    return _Defined(changes)


class _Fixed(_Utc):
    def __init__(self, offset: timedelta) -> None:
        self._offset = offset

    def to_wall(self, utc: datetime) -> datetime:
        return utc + self._offset


def _offset(text: str) -> timedelta:
    found = re.fullmatch(r"([+-]?)(\d\d):?(\d\d)(?::?(\d\d))?", text)
    if found is None:
        raise ValueError("not an offset")
    sign, hours, minutes, seconds = found.groups()
    offset = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    return -offset if sign == "-" else offset


class _Reader:
    def __init__(self, zones: dict[str, Zone]) -> None:
        self._zones = zones

    def calendar(self, name: str, events: list[_Lines]) -> IcsCalendar:
        # The newest version of each. One that differs in its start is another event, whatever its UID.
        newest: dict[object, tuple[int, _Lines]] = {}
        for number, lines in enumerate(events):
            uid = _plain(lines, "UID") or number
            key = uid, *(line.rpartition(":")[2] for n in ("RECURRENCE-ID", "DTSTART") for line in lines[n][:1])
            sequence = _plain(lines, "SEQUENCE")
            version = int(sequence) if sequence.isdecimal() else 0
            if key not in newest or version >= newest[key][0]:
                newest[key] = version, lines
        whole: dict[str, list[_Lines]] = defaultdict(list)  # by UID
        changed: dict[str, list[_Lines]] = defaultdict(list)  # single dates of a series that differ from it
        for key, (_, lines) in newest.items():
            (changed if lines["RECURRENCE-ID"] else whole)[key[0]].append(lines)
        items: list[_Item] = []
        skipped = 0
        private: set[str] = set()
        canceled: set[str] = set()
        for uid, all_of_it in whole.items():
            for lines in all_of_it:
                if _is_canceled(lines):
                    canceled.add(uid)
                    continue
                if _is_private(lines):
                    private.add(uid)
                try:
                    items.append(self._item(lines, changed.get(uid, ())))
                except _NOT_READABLE:
                    skipped += 1
        for uid, dates in changed.items():
            if uid in canceled and all(map(_is_canceled, whole[uid])):
                continue
            for lines in dates:
                if _is_canceled(lines):
                    continue
                try:
                    item = self._item(lines)
                except _NOT_READABLE:
                    skipped += 1
                    continue
                if uid in private:
                    item.title = "Private"
                items.append(item)
        if skipped and not items:
            raise NotACalendarError
        titles = {_plain(lines, "SUMMARY").casefold() for _, lines in newest.values() if not _is_private(lines)}
        return IcsCalendar(name[:100], items, skipped, bool(titles) and titles <= _BUSY_WORDS)

    def _item(self, lines: _Lines, changed: tuple[_Lines, ...] | list[_Lines] = ()) -> _Item:
        ((start, kind, zone),) = self._moments(lines["DTSTART"][0])
        end, end_zone = None, zone
        if lines["DTEND"]:
            ((end, end_kind, end_zone),) = self._moments(lines["DTEND"][0])
            if (end_kind == "date") != (kind == "date"):
                end, end_zone = None, zone
        elif lines["DURATION"]:
            end = start + _duration(_plain(lines, "DURATION"))
        whole_days = end is not None and start.time() == end.time() == time() and end > start
        if kind != "date" and whole_days and _plain(lines, "X-MICROSOFT-CDO-ALLDAYEVENT").upper() == "TRUE":
            kind = "date"
        if kind == "date":
            zone = end_zone = None
            end = max(end or start, start + _DAY)
        elif end is None or (end_zone is zone and end < start):
            end = start
        title = "Private" if _is_private(lines) else _plain(lines, "SUMMARY") or "(No title)"
        item = _Item(title, start, end, zone, end_zone)
        if lines["RECURRENCE-ID"]:
            return item
        if lines["RRULE"]:
            item.rule = read_rule(_plain(lines, "RRULE"), start, zone)
        for line in lines["RDATE"]:
            for at, more_kind, more_zone in self._moments(line):
                if zone is None:
                    item.more.append(datetime.combine(_day_of(at, more_kind), time()))
                elif more_kind == "date":
                    item.more.append(datetime.combine(at, start.time()))
                else:
                    item.more.append(zone.to_wall(more_zone.to_utc(at)))
        for line in [*lines["EXDATE"], *(line for each in changed for line in each["RECURRENCE-ID"][:1])]:
            for at, out_kind, out_zone in self._moments(line):
                if zone is None or out_kind == "date":
                    item.days_left_out.add(_day_of(at, out_kind))
                else:
                    item.left_out.add(out_zone.to_utc(at))
        return item

    def _moments(self, line: str) -> list[tuple[datetime, str, Zone]]:
        # The last colon, as Outlook has written names like (UTC-05:00) without quotes.
        head, _, values = line.rpartition(":")
        named = _ZONE.search(head)
        zone = self._zone((named[1] or named[2] or "").strip()) if named else _HERE
        found = []
        for text in filter(None, (v.strip() for v in values.split(","))):
            at, kind = _moment(text.partition("/")[0])  # a period begins with its start
            found.append((at, kind, _UTC if kind == "utc" else zone))
        return found

    def _zone(self, name: str) -> Zone:
        """By the file itself, or else by Windows. One that nobody knows is taken for this PC's."""
        if name not in self._zones:
            known = localtime.find_zone(name)
            self._zones[name] = _HERE if known is None else _OfWindows(known)
        return self._zones[name]


def _duration(text: str) -> timedelta:
    found = _DURATION.fullmatch(text)
    if found is None:
        raise ValueError("not a duration")
    weeks, days, hours, minutes, seconds = (int(n or 0) for n in found.groups()[1:])
    length = timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return timedelta() if found[1] == "-" else length


def _is_private(lines: _Lines) -> bool:
    return _plain(lines, "CLASS").upper() in ("PRIVATE", "CONFIDENTIAL")


def _is_canceled(lines: _Lines) -> bool:
    # Outlook puts the word before the title of a meeting that its organizer has canceled.
    canceled = _plain(lines, "SUMMARY").casefold().startswith(("canceled: ", "cancelled: "))
    return canceled or _plain(lines, "STATUS").upper() == "CANCELLED"
