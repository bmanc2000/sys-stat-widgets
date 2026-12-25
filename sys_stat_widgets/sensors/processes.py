"""Every process on the PC, from one question to Windows (``NtQuerySystemInformation``), without admin rights.

Asking for each process by itself would take a handle for each, and Windows refuses those of other users.
"""

import ctypes
import struct
from ctypes import wintypes
from typing import NamedTuple

_ALL_PROCESSES = 5  # SystemProcessInformation
_TOO_SMALL = 0xC0000004
_TRIES = 5  # more processes can start between asking for the size and asking again
_LARGEST = 256 * 1024**2
# SYSTEM_PROCESS_INFORMATION on 64-bit, up to the process id: next entry, private working set, time of creation, user
# time, kernel time, length of the name, its address, process id.
_ENTRY = struct.Struct("<I4xq16xqqqH6xQ8xQ")
_NO_NAME = "(no name)"
_PROGRAM = ".exe"


class Process(NamedTuple):
    pid: int
    started: int  # together with the pid this is unique: Windows uses the number of an ended process again
    cpu: int  # processor time so far, in units of 100 ns
    memory: int  # bytes that no other process shares, as in the Task Manager
    name: str


type Names = dict[tuple[int, int], str]


def plain_name(name: str) -> str:
    """The name to show: without ``.exe``, and without characters that would upset a line of text or a file."""
    if name.casefold().endswith(_PROGRAM):
        name = name[: -len(_PROGRAM)]
    name = "".join(c if c.isprintable() else "\N{REPLACEMENT CHARACTER}" for c in name)
    return " ".join(name.split()) or _NO_NAME


def parse_processes(data: memoryview, address: int, known: Names) -> list[Process]:
    """``address`` is where ``data`` was when Windows filled it in: the names are given by their address.

    ``known`` has the names from the last time, and is brought up to date.
    """
    found: list[Process] = []
    names: Names = {}
    at = 0
    while at + _ENTRY.size <= len(data):
        step, memory, started, user, kernel, length, name_at, pid = _ENTRY.unpack_from(data, at)
        if pid:  # 0 stands for the time nothing ran
            key = pid, started
            name = known.get(key)
            if name is None:
                begin = name_at - address
                raw = bytes(data[begin : begin + length]) if 0 <= begin <= len(data) - length else b""
                name = plain_name(raw.decode("utf-16-le", "replace"))
            names[key] = name
            found.append(Process(pid, started, user + kernel, memory, name))
        if step < _ENTRY.size:
            break
        at += step
    known.clear()
    known.update(names)
    return found


class ProcessReader:
    """Keeps its buffer, of about 1 MB, and the names from one time to the next."""

    def __init__(self) -> None:
        ntdll = ctypes.WinDLL("ntdll")
        self._ask = ntdll.NtQuerySystemInformation
        self._ask.argtypes = (ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG))
        self._ask.restype = wintypes.ULONG
        self._buffer = ctypes.create_string_buffer(256 * 1024)
        self._names: Names = {}

    def __call__(self) -> list[Process]:
        """Raises ``OSError`` if Windows does not say."""
        size = wintypes.ULONG()
        for _ in range(_TRIES):
            status = self._ask(_ALL_PROCESSES, self._buffer, len(self._buffer), size)
            if status != _TOO_SMALL:
                break
            room = max(size.value, len(self._buffer)) * 5 // 4
            if room > _LARGEST:
                break
            self._buffer = ctypes.create_string_buffer(room)
        if status:
            raise OSError(f"NtQuerySystemInformation failed (0x{status:08X})")
        data = memoryview(self._buffer)[: size.value]
        return parse_processes(data, ctypes.addressof(self._buffer), self._names)
