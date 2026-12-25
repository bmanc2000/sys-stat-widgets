"""The PC's local time, asked from Windows each time.

Python reads the time zone once at the start, so ``datetime.now`` would stay wrong after travelling with a laptop.
"""

import ctypes
from ctypes import wintypes
from datetime import datetime


class _SystemTime(ctypes.Structure):
    _fields_ = tuple(
        (name, wintypes.WORD)
        for name in ("Year", "Month", "DayOfWeek", "Day", "Hour", "Minute", "Second", "Milliseconds")
    )


_get_local_time = ctypes.WinDLL("kernel32").GetLocalTime
_get_local_time.argtypes = (ctypes.POINTER(_SystemTime),)
_get_local_time.restype = None


def local_now() -> datetime:
    t = _SystemTime()
    _get_local_time(t)
    return datetime(t.Year, t.Month, t.Day, t.Hour, t.Minute, t.Second, t.Milliseconds * 1000)  # noqa: DTZ001
