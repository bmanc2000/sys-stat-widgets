"""Classic Outlook on this PC: open its calendar at a day, and read events from it. No Qt.

The work is done by a helper process that lives for a moment (``cli_tools/outlook_helper.py``). Calls into Outlook wait
for as long as Outlook is busy, such as while it shows a message; a process can be ended then, a thread can't.

Nothing but dates goes to the helper. What comes back goes through a pipe into memory, never into a file or the log.
"""

import ctypes
import json
import logging
import subprocess
import sys
import threading
from ctypes import wintypes
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sys_stat_widgets.events import CalendarEvent, Events, State

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Protocol

    class Automation(Protocol):
        """What is used of ``win32.dispatch.Object``, so that tests can put something else in its place."""

        def get(self, name: str, *arguments: Any) -> Any: ...
        def call(self, name: str, *arguments: Any) -> Any: ...
        def put(self, name: str, value: Any) -> None: ...
        def same_kind(self, other: Any) -> Any: ...


log = logging.getLogger(__name__)

HELPER = [sys.executable, "-I", "-m", "sys_stat_widgets.cli_tools.outlook_helper"]
READ_S, OPEN_S = 20, 120  # after that the helper is ended; Outlook can take a minute to start
MOST_EVENTS = 2000
MOST_TIME_S = 12  # for reading them, so that what was read still arrives in time

# Numbers from Outlook's object model.
_CALENDAR_FOLDER, _APPOINTMENT_ITEM, _APPOINTMENT = 9, 1, 26
_PRIVATE, _DECLINED = 2, 4
_CANCELED = (5, 7)  # by its organizer: the organizer's own copy, and one that was received
_MINIMIZED, _NORMAL_WINDOW = 1, 2

# When the user or a rule of the company says no: "Access denied", "Operation aborted".
REFUSALS = {0x80070005, 0x80004004}


class OutlookEvents:
    """An ``EventSource``. Reads only while Outlook runs; never starts it."""

    def __init__(self, command: list[str] | None = None, limit_s: float = READ_S) -> None:
        self._command = command or HELPER
        self._limit_s = limit_s
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._closed = False

    def read(self, first: date, after: date) -> Events:
        with self._lock:
            if self._closed:
                return Events(State.FAILED, first, after)
            try:
                process = self._process = _start([*self._command, "read", first.isoformat(), after.isoformat()])
            except OSError as e:
                log.warning("The helper for Outlook did not start (%s)", e)
                return Events(State.FAILED, first, after)
        try:
            output, _ = process.communicate(timeout=self._limit_s)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            log.warning("Outlook did not answer in time")
            return Events(State.FAILED, first, after)
        finally:
            self._process = None
        return unpack(output, first, after)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._process is not None:
                self._process.kill()


def open_day(day: date, command: list[str] | None = None, limit_s: float = OPEN_S) -> bool:
    """Show Outlook's calendar at a day, starting Outlook if needed. Takes as long as that does."""
    try:
        process = _start([*(command or HELPER), "open", day.isoformat()])
    except OSError as e:
        log.warning("The helper for Outlook did not start (%s)", e)
        return False
    try:
        return process.wait(limit_s) == 0
    except subprocess.TimeoutExpired:
        process.kill()
        return False


def let_come_forward() -> None:
    """Allow the next program to put its window in front. Only the program that was just clicked may give that right."""
    allow = ctypes.WinDLL("user32").AllowSetForegroundWindow
    allow.argtypes, allow.restype = (wintypes.DWORD,), wintypes.BOOL
    allow(0xFFFFFFFF)  # any program: Outlook's process is not known, and may not exist yet


def _start(command: list[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,  # an error message could quote what was read
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def pack(events: Events, items: list[CalendarEvent]) -> bytes:
    rows = [(e.title, e.start.isoformat(), e.end.isoformat(), e.all_day) for e in items]
    until = events.until.isoformat() if events.until else None
    return json.dumps({"state": events.state, "until": until, "events": rows}).encode()


def unpack(data: bytes, first: date, after: date) -> Events:
    try:
        raw = json.loads(data)
        items = tuple(
            CalendarEvent(title, datetime.fromisoformat(start), datetime.fromisoformat(end), all_day)
            for title, start, end, all_day in raw["events"]
        )
        until = datetime.fromisoformat(raw["until"]) if raw["until"] else None
        return Events(State(raw["state"]), first, after, items, until)
    except ValueError, KeyError, TypeError:
        log.warning("The helper for Outlook ended without an answer")  # and not with what it said
        return Events(State.FAILED, first, after)


# --- in the helper process --------------------------------------------------------------------


def read_calendar(
    application: Automation, first: date, after: date, filter_date: Callable[[date], str], clock: Callable[[], float]
) -> tuple[list[CalendarEvent], datetime | None]:
    """The events of the default calendar, and from when on some are missing because there are too many.

    Reads title, times and what decides whether to show it. Never the text, who is invited or by whom: that could make
    Outlook ask the user for permission.
    """
    folder = application.call("GetNamespace", "MAPI").call("GetDefaultFolder", _CALENDAR_FOLDER)
    items = folder.get("Items")
    # In this order: Outlook only lists the single dates of a series when the items are sorted by start first. And only
    # the visible months: a series without an end would go on for ever, and a work calendar holds thousands of items.
    items.call("Sort", "[Start]")
    items.put("IncludeRecurrences", True)
    items = items.call("Restrict", f"[End] >= '{filter_date(first)}' AND [Start] <= '{filter_date(after)}'")
    begins, ends = (datetime.combine(d, datetime.min.time()) for d in (first, after))
    found: list[CalendarEvent] = []
    deadline = clock() + MOST_TIME_S
    item = items.call("GetFirst")
    seen = 0
    last = begins
    while item is not None:
        seen += 1
        if seen > MOST_EVENTS or clock() > deadline:
            return found, last
        if item.get("Class") == _APPOINTMENT:
            start, end = item.get("Start"), item.get("End")
            if start >= ends:
                break
            last = max(last, start)
            shown = end > begins or start >= begins
            if shown and item.get("MeetingStatus") not in _CANCELED and item.get("ResponseStatus") != _DECLINED:
                private = item.get("Sensitivity") == _PRIVATE
                title = "Private" if private else item.get("Subject") or "(No title)"
                found.append(CalendarEvent(title, start, max(start, end), bool(item.get("AllDayEvent"))))
        following = items.call("GetNext")
        item = None if following is None else following.same_kind(item)
    return found, None


def show_calendar(application: Automation, day: date) -> None:
    """In a window that shows a calendar already, or else in a new one, so that the user's mail stays as it is."""
    windows = application.get("Explorers")
    window = None
    for number in range(1, windows.get("Count") + 1):
        candidate = windows.call("Item", number)
        folder = candidate.get("CurrentFolder")
        if folder is not None and folder.get("DefaultItemType") == _APPOINTMENT_ITEM:
            window = candidate
            break
    if window is None:
        folder = application.call("GetNamespace", "MAPI").call("GetDefaultFolder", _CALENDAR_FOLDER)
        window = folder.call("GetExplorer")
        window.call("Display")
    elif window.get("WindowState") == _MINIMIZED:
        window.put("WindowState", _NORMAL_WINDOW)
    window.call("Activate")
    try:
        window.get("CurrentView").call("GoToDate", day)
    except OSError:  # the user has the calendar shown as a list, which has no days to go to
        log.info("Outlook's calendar is open, but its view can't go to a day")
