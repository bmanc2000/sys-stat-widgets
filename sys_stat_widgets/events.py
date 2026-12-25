"""Events of a calendar, and what a source of them has to offer. No Qt.

Events are private: they are kept in memory only. Nothing here or elsewhere writes them to a file or the log, and a
title is left out when an event is printed.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Protocol


class Kind(StrEnum):
    """Whose events they are, in the order they are shown."""

    GOOGLE = "google"
    OUTLOOK = "outlook"


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    """Local time. The end is the first moment after it."""

    title: str = field(repr=False)
    start: datetime
    end: datetime
    all_day: bool = False
    calendar: str = field(default="", repr=False)  # its name, where there are several

    def on(self, day: date) -> bool:
        begins = datetime.combine(day, time())
        ends = begins + timedelta(days=1)
        # An event without length counts on the day it is on, also at midnight.
        return begins <= self.start < ends or (self.start < begins < self.end)

    def label(self, day: date) -> str:
        """When it is, as seen from one of its days."""
        begins = datetime.combine(day, time())
        if self.all_day or (self.start <= begins and self.end >= begins + timedelta(days=1)):
            return "All day"
        return clock(self.start) if self.start >= begins else f"to {clock(self.end)}"


def clock(at: datetime) -> str:
    return f"{at.hour % 12 or 12}:{at.minute:02} {'AM' if at.hour < 12 else 'PM'}"


def ago(then: datetime, now: datetime) -> str:
    minutes = max(int((now - then).total_seconds() // 60), 1)
    for size, unit in ((24 * 60, "day"), (60, "hour"), (1, "minute")):
        if minutes >= size:
            count = minutes // size
            return f"{count} {unit}{'s' if count > 1 else ''} ago"
    raise AssertionError


class State(StrEnum):
    """How reading them went."""

    READY = "ready"
    READING = "reading"
    CLOSED = "closed"  # the program that has them does not run
    UNREACHABLE = "unreachable"  # it runs, but as an administrator or somebody else
    REFUSED = "refused"  # by the company's rules or the user; not to be asked again
    GONE = "gone"  # the calendar is no longer where it was
    SIGN_IN = "sign in"  # the permission has run out or was taken back
    FAILED = "failed"

    @property
    def final(self) -> bool:
        """Asking again changes nothing until the user has done something."""
        return self in {State.REFUSED, State.SIGN_IN}


class Events:
    """What a source found from one day up to, but not including, another one."""

    def __init__(
        self,
        state: State,
        first: date,
        after: date,
        items: tuple[CalendarEvent, ...] = (),
        until: datetime | None = None,
        wait: float = 0,
        as_of: datetime | None = None,
    ) -> None:
        """``until``: there were too many; those that start later are missing.

        ``wait``: seconds the source does not want to be asked again, whoever looks.
        ``as_of``: when they were right, for a source that keeps them. It then has some also when it could not read.
        """
        self.as_of = as_of
        self.state, self.first, self.after, self.until, self.wait = state, first, after, until, wait
        self.count = len(items)
        days: defaultdict[date, list[CalendarEvent]] = defaultdict(list)
        for event in items:
            day = max(event.start.date(), first)
            while day < after and event.on(day):
                days[day].append(event)
                day += timedelta(days=1)
        self._days = {
            day: tuple(sorted(events, key=lambda e: (e.label(day) != "All day", e.start)))
            for day, events in days.items()
        }

    def __repr__(self) -> str:
        return f"Events({self.state}, {self.first} to {self.after}, {self.count})"

    def on(self, day: date) -> tuple[CalendarEvent, ...]:
        return self._days.get(day, ())

    def covers(self, day: date) -> bool:
        return self.first <= day < self.after and (self.until is None or day < self.until.date())

    def cut(self, day: date) -> bool:
        """Whether there were too many events for the ones of this day to be read."""
        return self.first <= day < self.after and not self.covers(day)

    @property
    def most(self) -> int:
        """Events on the busiest day."""
        return max(map(len, self._days.values()), default=0)


@dataclass(frozen=True, slots=True)
class Column:
    """What the pop-up shows of one calendar: the events read last, and how it stands now."""

    kind: Kind
    state: State
    events: Events | None = None
    late: str = ""  # said beside its name when the events are not of now

    def on(self, day: date) -> tuple[CalendarEvent, ...]:
        return self.events.on(day) if self.events else ()

    def covers(self, day: date) -> bool:
        return self.events is not None and self.events.covers(day)

    @property
    def most(self) -> int:
        return self.events.most if self.events else 0


@dataclass(frozen=True, slots=True)
class Coming:
    """An event that is going on or still to come, and the first day from today on that it is on."""

    kind: Kind
    day: date
    event: CalendarEvent


def coming(columns: tuple[Column, ...], now: datetime, count: int) -> tuple[Coming, ...]:
    """The next events of all calendars together, by day. An event over several days is there once."""
    found: list[Coming] = []
    seen: set[int] = set()
    day, after = now.date(), max((c.events.after for c in columns if c.events), default=date.min)
    while day < after and len(found) < count:
        today = [
            Coming(c.kind, day, e)
            for c in columns
            for e in c.on(day)
            if id(e) not in seen and (e.end > now or e.start >= now)
        ]
        seen.update(id(c.event) for c in today)
        found += sorted(today, key=lambda c: (c.event.label(day) != "All day", c.event.start))
        day += timedelta(days=1)
    return tuple(found[:count])


class EventSource(Protocol):
    """Where events come from: classic Outlook, a published calendar, or Google Calendar."""

    def read(self, first: date, after: date) -> Events:
        """May take many seconds; called on a thread of its own. Says how it went in ``Events.state``."""
        ...

    def close(self) -> None:
        """End a ``read`` that is going on. Called from another thread."""
        ...
