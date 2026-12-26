"""Type and speed of the memory modules, from the tables that the PC's firmware leaves for Windows (SMBIOS).

What is in them is up to the maker of the PC, and is often incomplete or wrong. So nothing here is taken for granted:
what does not make sense is left out.
"""

import ctypes
import logging
import struct
from ctypes import wintypes

from sys_stat_widgets.model import MemoryModules

log = logging.getLogger(__name__)

_RSMB = 0x52534D42  # the provider of these tables
_PREFIX = 8  # RawSMBIOSData, before the tables themselves; its last four bytes are their length
_MODULE, _END = 17, 127  # kinds of table: "Memory Device", and the last one
# Places in a Memory Device, from its beginning.
_SIZE, _TYPE, _RUNS_AT, _RUNS_AT_LONG = 0x0C, 0x12, 0x20, 0x58
_IN_LONG = 0xFFFF  # the speed did not fit
_TYPES = {
    0x12: "DDR",
    0x13: "DDR2",
    0x18: "DDR3",
    0x1A: "DDR4",
    0x1C: "LPDDR2",
    0x1D: "LPDDR3",
    0x1E: "LPDDR4",
    0x22: "DDR5",
    0x23: "LPDDR5",
}
_SPEEDS = range(100, 30_001)  # millions of transfers per second


def parse_modules(data: bytes) -> MemoryModules:
    """``data`` is what ``GetSystemFirmwareTable`` gives. The type is left out if modules differ in it, and of several
    speeds it is the lowest.
    """
    kinds: set[str] = set()
    speeds: list[int] = []
    if len(data) < _PREFIX:
        return MemoryModules()
    tables = data[_PREFIX : _PREFIX + int.from_bytes(data[4:_PREFIX], "little")]
    at = 0
    while at + 4 <= len(tables):
        kind, length = tables[at], tables[at + 1]
        if length < 4 or kind == _END:
            break
        table = tables[at : at + length]
        if kind == _MODULE and _number(table, _SIZE, "<H"):  # an empty slot has no size
            if name := _TYPES.get(_number(table, _TYPE, "<B")):
                kinds.add(name)
            speed = _number(table, _RUNS_AT, "<H")
            if speed == _IN_LONG:
                speed = _number(table, _RUNS_AT_LONG, "<I")
            if speed in _SPEEDS:
                speeds.append(speed)
        end = tables.find(b"\0\0", at + length)  # texts follow, the last one with an empty one after it
        if end < 0:
            break
        at = end + 2
    return MemoryModules(kinds.pop() if len(kinds) == 1 else "", min(speeds, default=None))


def _number(table: bytes, at: int, form: str) -> int:
    """0 if the table ends before it, as in older versions."""
    return struct.unpack_from(form, table, at)[0] if at + struct.calcsize(form) <= len(table) else 0


def read_modules() -> MemoryModules:
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get = kernel32.GetSystemFirmwareTable
        get.argtypes = (wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        get.restype = wintypes.UINT
        size = get(_RSMB, 0, None, 0)
        buffer = ctypes.create_string_buffer(max(size, 1))
        if not size or not 0 < get(_RSMB, 0, buffer, size) <= size:
            raise ctypes.WinError(ctypes.get_last_error())
        return parse_modules(buffer.raw)
    except (OSError, AttributeError) as e:
        log.warning("The firmware does not say what the memory is (%s)", e)
        return MemoryModules()
