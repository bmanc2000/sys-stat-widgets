"""Windows performance counters (PDH): one query holding any number of counters.

Counters are added by their English names, so they work on every Windows language. A wildcard such as ``(*)`` is
matched again on every collection, so instances that start later (apps using the GPU, a USB drive) are included.
"""

import ctypes
import logging
import struct
import time
from ctypes import wintypes
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)

_FMT_DOUBLE = 0x200
_FMT_NOCAP100 = 0x8000
_MORE_DATA = 0x800007D2
_INVALID_DATA = (0xC0000BBA, 0xC0000BC6)  # a rate that has only been collected once
_NO_DATA = 0x800007D5  # nothing matches the wildcard now
_CALC_NEGATIVE = (0x800007D6, 0x800007D7, 0x800007D8)  # a counter restarted between two collections
_TIMESTAMP_S = 1e-7  # raw processor counters carry the time of day in units of 100 ns
_CLOCK_TOLERANCE = 0.2
_ITEM = struct.Struct("QI4xd")  # PDH_FMT_COUNTERVALUE_ITEM_W on 64-bit: name pointer, status, value

_RAW_ITEM = struct.Struct("QI12xqqI4x")  # PDH_RAW_COUNTER_ITEM_W: name pointer, status, two values, multiplier


def _load():
    pdh = ctypes.WinDLL("pdh")
    dword_p = ctypes.POINTER(wintypes.DWORD)
    handle_p = ctypes.POINTER(wintypes.HANDLE)
    for name, *argtypes in (
        ("PdhOpenQueryW", wintypes.LPCWSTR, ctypes.c_size_t, handle_p),
        ("PdhAddEnglishCounterW", wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, handle_p),
        ("PdhCollectQueryData", wintypes.HANDLE),
        ("PdhGetFormattedCounterArrayW", wintypes.HANDLE, wintypes.DWORD, dword_p, dword_p, ctypes.c_void_p),
        ("PdhGetRawCounterArrayW", wintypes.HANDLE, dword_p, dword_p, ctypes.c_void_p),
        ("PdhCloseQuery", wintypes.HANDLE),
    ):
        function = getattr(pdh, name)
        function.argtypes = argtypes
        function.restype = wintypes.DWORD
    return pdh


class Counter:
    """One counter path in a query. Made by ``Query.add``."""

    def __init__(self, pdh, handle: wintypes.HANDLE, path: str, collected: Callable[[], tuple[float, float]]) -> None:
        """``collected``: when the last collection began and ended."""
        self._pdh = pdh
        self._handle = handle
        self._path = path
        self._buffer = ctypes.create_string_buffer(16 * 1024)
        self._failed = False
        self._collected = collected
        self._previous: dict[str, tuple[int, int]] = {}
        self._previous_times = (0.0, 0.0)

    def values(self, zeros: bool = True) -> dict[str, float | None] | None:
        """Value per instance from the last collection, or ``None`` if there is none.

        An instance whose own value is not valid, such as a rate seen for the first time, is listed with ``None``.
        Two instances with the same name are added together. Without ``zeros`` only instances with a value are listed.
        """
        result: dict[str, float | None] = {}
        get = self._pdh.PdhGetFormattedCounterArrayW
        rows = self._rows(lambda *args: get(self._handle, _FMT_DOUBLE | _FMT_NOCAP100, *args), _ITEM)
        if rows is None:
            return None
        read_name = ctypes.wstring_at
        for pointer, status, value in rows:
            if not (zeros or (value and status <= 1)):
                continue
            name = read_name(pointer)
            if status <= 1:  # valid data, or new data
                result[name] = (result.get(name) or 0.0) + value
            else:
                result.setdefault(name, None)
        return result

    def busy_percent(self) -> dict[str, float | None] | None:
        """Like ``values``, for a counter that stores idle time, such as ``% Processor Time``.

        Windows books idle time late, so an idle processor can seem to have been idle for longer than the time that
        passed. PDH then refuses that value, and all other processors' values too if it happens to the total. Here
        the result is simply below 0, for the caller to limit.

        The counter's timestamps come from the PC's time of day. When that is corrected between two collections, the
        time that passed is wrong and there is no result. A collection can take long, such as the first one or on a busy
        PC, and Windows stamps the values at any moment of it.
        """
        rows = self._rows(lambda *args: self._pdh.PdhGetRawCounterArrayW(self._handle, *args), _RAW_ITEM)
        if rows is None:
            return None
        current = {ctypes.wstring_at(row[0]): (row[2], row[3]) for row in rows if row[1] <= 1}
        previous, self._previous = self._previous, current
        began, ended = self._collected()
        began_before, ended_before = self._previous_times
        self._previous_times = began, ended
        least, most = (1 - _CLOCK_TOLERANCE) * (began - ended_before), (1 + _CLOCK_TOLERANCE) * (ended - began_before)
        result: dict[str, float | None] = {}
        for name, (idle, now) in current.items():
            idle_before, before = previous.get(name, (0, now))
            stamped = (now - before) * _TIMESTAMP_S
            plausible = stamped > 0 and least <= stamped <= most
            result[name] = 100 * (1 - (idle - idle_before) / (now - before)) if plausible else None
        return result if any(v is not None for v in result.values()) else None

    def _rows(self, get, item: struct.Struct):
        """The array ``get`` fills in, unpacked, or ``None`` if it has no data."""
        while True:
            size = wintypes.DWORD(len(self._buffer))
            count = wintypes.DWORD()
            status = get(size, count, self._buffer)
            if status != _MORE_DATA:
                break
            # Some room to spare: the number of GPU instances changes all the time.
            self._buffer = ctypes.create_string_buffer(max(size.value, len(self._buffer)) * 3 // 2)
        expected = status in (0, *_INVALID_DATA, _NO_DATA, *_CALC_NEGATIVE)
        if not expected and not self._failed:
            log.warning("Reading %s failed (0x%08X)", self._path, status)
        self._failed = not expected
        return None if status else item.iter_unpack(memoryview(self._buffer)[: count.value * item.size])


class Query:
    """An open PDH query. Raises ``OSError`` if Windows can't open one."""

    def __init__(self) -> None:
        self._pdh = _load()
        self._handle = wintypes.HANDLE()
        status = self._pdh.PdhOpenQueryW(None, 0, self._handle)
        if status:
            raise OSError(f"PdhOpenQueryW failed (0x{status:08X})")
        self._failed = False
        self._collected = (0.0, 0.0)

    def add(self, path: str) -> Counter | None:
        """Add a counter by its English path. ``None``, and a log line, if this PC does not have it."""
        handle = wintypes.HANDLE()
        status = self._pdh.PdhAddEnglishCounterW(self._handle, path, 0, handle)
        if status:
            log.warning("Counter %s is not available (0x%08X)", path, status)
            return None
        return Counter(self._pdh, handle, path, lambda: self._collected)

    def collect(self) -> bool:
        """Take a new sample of every counter."""
        began = time.monotonic()
        status = self._pdh.PdhCollectQueryData(self._handle)
        self._collected = began, time.monotonic()
        if status and status != _NO_DATA and not self._failed:
            log.warning("Collecting performance counters failed (0x%08X)", status)
        self._failed = bool(status)
        return not status

    def close(self) -> None:
        if self._handle:
            self._pdh.PdhCloseQuery(self._handle)
            self._handle = wintypes.HANDLE()
