"""The PC's local time, asked from Windows each time.

Python reads the time zone once at the start, so ``datetime.now`` would stay wrong after travelling with a laptop.
"""

import ctypes
from ctypes import wintypes
from datetime import date, datetime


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


def from_utc(moment: datetime) -> datetime:
    """A moment in UTC as local time, by the rules of that year."""
    return _convert(moment, "SystemTimeToTzSpecificLocalTimeEx")


def to_utc(moment: datetime) -> datetime:
    """The other way round. A local time that is skipped in spring counts as the one an hour later."""
    return _convert(moment, "TzSpecificLocalTimeToSystemTimeEx")


def _convert(moment: datetime, name: str) -> datetime:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = getattr(kernel32, name)
    function.argtypes = (ctypes.c_void_p, ctypes.POINTER(_SystemTime), ctypes.POINTER(_SystemTime))
    function.restype = wintypes.BOOL
    given = _SystemTime(
        moment.year, moment.month, 0, moment.day, moment.hour, moment.minute, moment.second, moment.microsecond // 1000
    )
    t = _SystemTime()
    if not function(None, given, t):
        raise ctypes.WinError(ctypes.get_last_error())
    return datetime(t.Year, t.Month, t.Day, t.Hour, t.Minute, t.Second, t.Milliseconds * 1000)  # noqa: DTZ001


def short_midnight(day: date) -> str:
    """The first moment of a day in the user's own short format, such as ``12/24/2026 12:00 AM``.

    Outlook reads dates in a filter that way.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    moment = _SystemTime(Year=day.year, Month=day.month, Day=day.day)
    text = ctypes.create_unicode_buffer(100)
    parts = []
    common = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_SystemTime), wintypes.LPCWSTR, wintypes.LPWSTR)
    for name, flag, rest in (("GetDateFormatEx", 1, (None,)), ("GetTimeFormatEx", 2, ())):  # short date; no seconds
        function = getattr(kernel32, name)
        function.argtypes = (*common, ctypes.c_int, *((wintypes.LPCWSTR,) if rest else ()))
        function.restype = ctypes.c_int
        if not function(None, flag, moment, None, text, len(text), *rest):
            raise ctypes.WinError(ctypes.get_last_error())
        parts.append(text.value)
    return " ".join(parts).replace("'", "''")
