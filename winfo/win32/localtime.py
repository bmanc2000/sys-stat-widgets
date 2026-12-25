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


class Zone(ctypes.Structure):
    """``DYNAMIC_TIME_ZONE_INFORMATION``: a time zone as Windows knows it."""

    _fields_ = (
        ("Bias", wintypes.LONG),
        ("StandardName", wintypes.WCHAR * 32),
        ("StandardDate", _SystemTime),
        ("StandardBias", wintypes.LONG),
        ("DaylightName", wintypes.WCHAR * 32),
        ("DaylightDate", _SystemTime),
        ("DaylightBias", wintypes.LONG),
        ("KeyName", wintypes.WCHAR * 128),
        ("DynamicDaylightTimeDisabled", wintypes.BOOLEAN),
    )


def find_zone(name: str) -> Zone | None:
    """By the name it has in Windows, such as ``Eastern Standard Time``, or elsewhere, such as ``America/New_York``."""
    ask = ctypes.WinDLL("advapi32").EnumDynamicTimeZoneInformation
    ask.argtypes, ask.restype = (wintypes.DWORD, ctypes.POINTER(Zone)), wintypes.DWORD
    wanted = {name.casefold(), _name_in_windows(name).casefold()} - {""}
    number, zone = 0, Zone()
    while ask(number, zone) == 0:
        if zone.KeyName.casefold() in wanted:
            return zone
        number += 1
    return None


def _name_in_windows(name: str) -> str:
    try:
        convert = ctypes.CDLL("icu.dll").ucal_getWindowsTimeZoneID  # part of Windows since version 1903
    except OSError, AttributeError:
        return ""
    convert.argtypes = (
        *(wintypes.LPCWSTR, ctypes.c_int32, wintypes.LPWSTR, ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int),
    )
    convert.restype = ctypes.c_int32
    text, error = ctypes.create_unicode_buffer(128), ctypes.c_int(0)
    convert(name, -1, text, len(text), error)
    return text.value if error.value <= 0 else ""


def from_utc(moment: datetime, zone: Zone | None = None) -> datetime:
    """A moment in UTC as local time, by the rules of that year. Without a zone, that of this PC."""
    return _convert(moment, "SystemTimeToTzSpecificLocalTimeEx", zone)


def to_utc(moment: datetime, zone: Zone | None = None) -> datetime:
    """The other way round. A local time that is skipped in spring counts as the one an hour later."""
    return _convert(moment, "TzSpecificLocalTimeToSystemTimeEx", zone)


def _convert(moment: datetime, name: str, zone: Zone | None) -> datetime:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = getattr(kernel32, name)
    function.argtypes = (ctypes.c_void_p, ctypes.POINTER(_SystemTime), ctypes.POINTER(_SystemTime))
    function.restype = wintypes.BOOL
    given = _SystemTime(
        moment.year, moment.month, 0, moment.day, moment.hour, moment.minute, moment.second, moment.microsecond // 1000
    )
    t = _SystemTime()
    if not function(None if zone is None else ctypes.byref(zone), given, t):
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
