"""The process that talks to classic Outlook for sys-stat-widgets, see ``outlook.py``. Qt-free, and gone after a moment.

    python -m sys_stat_widgets.cli_tools.outlook_helper read 2026-11-01 2027-02-01
    python -m sys_stat_widgets.cli_tools.outlook_helper open 2026-12-24

``read`` answers in JSON on its output, which must be a pipe: events are private.
"""

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes
from datetime import date

from sys_stat_widgets import outlook
from sys_stat_widgets.calendars import PROGRAM
from sys_stat_widgets.events import CalendarEvent, Events, State
from sys_stat_widgets.win32 import dispatch
from sys_stat_widgets.win32.localtime import short_midnight

_CLASSIC_WINDOW = "rctrl_renwnd32"
_BUSY = {0x80010001, 0x8001010A}  # call rejected, try again later
_PATIENCE_S, _PAUSE_S = 6, 0.5


def main(arguments: list[str]) -> int:
    match arguments:
        case ["read", first, after]:
            _give_up_after(outlook.READ_S)
            sys.stdout.buffer.write(read(date.fromisoformat(first), date.fromisoformat(after)))
            sys.stdout.buffer.flush()
            return 0
        case ["open", day]:
            _give_up_after(outlook.OPEN_S)
            dispatch.initialize()
            _patiently(lambda: outlook.show_calendar(dispatch.start(PROGRAM), date.fromisoformat(day)))
            return 0
    print(__doc__)
    return 2


def read(first: date, after: date) -> bytes:
    items: list[CalendarEvent] = []
    until = None
    try:
        dispatch.initialize()
        application = dispatch.running(PROGRAM)
    except OSError:
        state = State.UNREACHABLE if _window_there() else State.CLOSED
        return outlook.pack(Events(state, first, after), items)
    try:
        items, until = _patiently(
            lambda: outlook.read_calendar(application, first, after, short_midnight, time.monotonic)
        )
        state = State.READY
    except dispatch.ComError as e:
        state = State.REFUSED if e.code in outlook.REFUSALS else State.FAILED
    return outlook.pack(Events(state, first, after, until=until), items)


def _patiently[T](action) -> T:
    """Outlook refuses calls while it is busy, such as while it shows a question."""
    deadline = time.monotonic() + _PATIENCE_S
    while True:
        try:
            return action()
        except dispatch.ComError as e:
            if e.code not in _BUSY or time.monotonic() > deadline:
                raise
        time.sleep(_PAUSE_S)


def _window_there() -> bool:
    """Whether classic Outlook shows a window, also one that belongs to an administrator."""
    find = ctypes.WinDLL("user32").FindWindowW
    find.argtypes, find.restype = (wintypes.LPCWSTR, wintypes.LPCWSTR), wintypes.HWND
    return bool(find(_CLASSIC_WINDOW, None))


def _give_up_after(seconds: float) -> None:
    """End even if Outlook never answers and sys-stat-widgets is gone by then."""
    timer = threading.Timer(seconds + 5, lambda: os._exit(3))
    timer.daemon = True
    timer.start()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
