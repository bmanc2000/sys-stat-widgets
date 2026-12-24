"""Windows performance counters (PDH): one query holding any number of counters.

Counters are added by their English names, so they work on every Windows language. A wildcard such as ``(*)`` is
matched again on every collection, so instances that start later (apps using the GPU, a USB drive) are included.
"""

import ctypes
import logging
import struct
from ctypes import wintypes

log = logging.getLogger(__name__)

_FMT_DOUBLE = 0x200
_FMT_NOCAP100 = 0x8000
_MORE_DATA = 0x800007D2
_INVALID_DATA = (0xC0000BBA, 0xC0000BC6)  # a rate that has only been collected once
_NO_DATA = 0x800007D5  # nothing matches the wildcard now
_CALC_NEGATIVE = (0x800007D6, 0x800007D7, 0x800007D8)  # a counter restarted between two collections
_ITEM = struct.Struct("QI4xd")  # PDH_FMT_COUNTERVALUE_ITEM_W on 64-bit: name pointer, status, value


def _load():
    pdh = ctypes.WinDLL("pdh")
    dword_p = ctypes.POINTER(wintypes.DWORD)
    handle_p = ctypes.POINTER(wintypes.HANDLE)
    for name, *argtypes in (
        ("PdhOpenQueryW", wintypes.LPCWSTR, ctypes.c_size_t, handle_p),
        ("PdhAddEnglishCounterW", wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, handle_p),
        ("PdhCollectQueryData", wintypes.HANDLE),
        ("PdhGetFormattedCounterArrayW", wintypes.HANDLE, wintypes.DWORD, dword_p, dword_p, ctypes.c_void_p),
        ("PdhCloseQuery", wintypes.HANDLE),
    ):
        function = getattr(pdh, name)
        function.argtypes = argtypes
        function.restype = wintypes.DWORD
    return pdh


class Counter:
    """One counter path in a query. Made by ``Query.add``."""

    def __init__(self, pdh, handle: wintypes.HANDLE, path: str) -> None:
        self._pdh = pdh
        self._handle = handle
        self._path = path
        self._buffer = ctypes.create_string_buffer(16 * 1024)
        self._failed = False

    def values(self) -> dict[str, float | None] | None:
        """Value per instance from the last collection, or ``None`` if there is none.

        An instance whose own value is not valid, such as a rate seen for the first time, is listed with ``None``.
        Two instances with the same name are added together.
        """
        while True:
            size = wintypes.DWORD(len(self._buffer))
            count = wintypes.DWORD()
            status = self._pdh.PdhGetFormattedCounterArrayW(
                self._handle, _FMT_DOUBLE | _FMT_NOCAP100, size, count, self._buffer
            )
            if status != _MORE_DATA:
                break
            # Some room to spare: the number of GPU instances changes all the time.
            self._buffer = ctypes.create_string_buffer(max(size.value, len(self._buffer)) * 3 // 2)
        if status:
            expected = status in (*_INVALID_DATA, _NO_DATA, *_CALC_NEGATIVE)
            if not expected and not self._failed:
                log.warning("Reading %s failed (0x%08X)", self._path, status)
            self._failed = not expected
            return None
        self._failed = False
        result: dict[str, float | None] = {}
        read_name = ctypes.wstring_at
        for pointer, item_status, value in _ITEM.iter_unpack(memoryview(self._buffer)[: count.value * _ITEM.size]):
            name = read_name(pointer)
            if item_status <= 1:  # valid data, or new data
                result[name] = (result.get(name) or 0.0) + value
            else:
                result.setdefault(name, None)
        return result


class Query:
    """An open PDH query. Raises ``OSError`` if Windows can't open one."""

    def __init__(self) -> None:
        self._pdh = _load()
        self._handle = wintypes.HANDLE()
        status = self._pdh.PdhOpenQueryW(None, 0, self._handle)
        if status:
            raise OSError(f"PdhOpenQueryW failed (0x{status:08X})")
        self._failed = False

    def add(self, path: str) -> Counter | None:
        """Add a counter by its English path. ``None``, and a log line, if this PC does not have it."""
        handle = wintypes.HANDLE()
        status = self._pdh.PdhAddEnglishCounterW(self._handle, path, 0, handle)
        if status:
            log.warning("Counter %s is not available (0x%08X)", path, status)
            return None
        return Counter(self._pdh, handle, path)

    def collect(self) -> bool:
        """Take a new sample of every counter."""
        status = self._pdh.PdhCollectQueryData(self._handle)
        if status and status != _NO_DATA and not self._failed:
            log.warning("Collecting performance counters failed (0x%08X)", status)
        self._failed = bool(status)
        return not status

    def close(self) -> None:
        if self._handle:
            self._pdh.PdhCloseQuery(self._handle)
            self._handle = wintypes.HANDLE()
