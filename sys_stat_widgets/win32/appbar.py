"""Reserving screen space, so that maximized windows stop beside the strip. No Qt here.

Windows calls a window that does this an app bar. The taskbar is one too, and Windows keeps them beside each other.
Space stays reserved until it is given back. Windows 11 did so by itself after a crash in a test, but that is not
documented. So the window is noted in a file while it holds space, and ``recover`` gives it back at the next start.

All numbers are physical pixels. Failures are logged, never raised.
"""

import ctypes
import logging
from ctypes import wintypes
from typing import TYPE_CHECKING, NamedTuple

from sys_stat_widgets.config import Edge
from sys_stat_widgets.win32.messages import APP_BAR

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger(__name__)

NEW, REMOVE, QUERY_POS, SET_POS = 0, 1, 2, 3
EDGES = {Edge.LEFT: 0, Edge.TOP: 1, Edge.RIGHT: 2, Edge.BOTTOM: 3}
_MONITOR_DEFAULT_TO_NEAREST = 2


class Area(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int


class AppBarData(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    )


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    )


class Windows:
    """What is asked of Windows, so that tests can put something else in its place."""

    def send(self, message: int, data: AppBarData) -> int:
        shell32 = ctypes.WinDLL("shell32")
        shell32.SHAppBarMessage.argtypes = (wintypes.DWORD, ctypes.POINTER(AppBarData))
        shell32.SHAppBarMessage.restype = ctypes.c_size_t
        return shell32.SHAppBarMessage(message, data)

    def exists(self, hwnd: int) -> bool:
        is_window = ctypes.WinDLL("user32").IsWindow
        is_window.argtypes = (wintypes.HWND,)
        is_window.restype = wintypes.BOOL
        return bool(is_window(hwnd))

    def display_at(self, x: int, y: int) -> Area | None:
        """The whole display a point is on."""
        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if not user32.GetMonitorInfoW(user32.MonitorFromPoint(wintypes.POINT(x, y), _MONITOR_DEFAULT_TO_NEAREST), info):
            return None
        return _area(info.rcMonitor)


class Note:
    """The windows that may hold space, in a file that outlives a crash: one number on each line, no file if none do."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._windows: list[int] = []

    def read(self) -> list[int]:
        try:
            self._windows = [int(n) for n in self._path.read_text(encoding="utf-8").split()] if self._path else []
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            log.warning("Could not read %s (%s)", self._path, e)
            self._write()
        return list(self._windows)

    def add(self, hwnd: int) -> None:
        self._windows.append(hwnd)
        self._write()

    def remove(self, hwnd: int) -> None:
        if hwnd in self._windows:
            self._windows.remove(hwnd)
            self._write()

    def _write(self) -> None:
        if self._path is None:
            return
        try:
            if self._windows:
                self._path.write_text("\n".join(map(str, self._windows)), encoding="utf-8")
            else:
                self._path.unlink(missing_ok=True)
        except OSError as e:
            log.warning("Could not change %s (%s)", self._path, e)


class AppBar:
    """The space reserved for one window. ``note`` remembers it across a crash.

    More than one window is noted while giving back the space of an earlier one has failed. That is tried again later.
    """

    def __init__(self, note: Note | None = None, windows: Windows | None = None) -> None:
        self._note = note or Note()
        self._windows = windows or Windows()
        self.hwnd = 0  # the window that holds it now
        self._noted: list[int] = []  # every window whose space may still be reserved
        self._edge: Edge | None = None
        self.area: Area | None = None  # what is reserved now

    def reserve(self, hwnd: int, edge: Edge, x: int, y: int, thickness: int) -> Area | None:
        """Reserve a band along an edge of the display at ``x``, ``y``, beside the taskbar and other app bars.

        Can be called at any time: Windows is only told of a real change. ``None`` if no space could be reserved.
        """
        try:
            possible = hwnd and edge in EDGES and thickness > 0
            display = self._windows.display_at(x, y) if possible else None
            if display is None:
                self.release()
                return None
            if hwnd != self.hwnd and not self._register(hwnd):
                return None
            data = _data(hwnd, edge, _band(display, edge, thickness))
            self._windows.send(QUERY_POS, data)  # moves the band away from what is there already
            wanted = _band(_area(data.rc), edge, thickness)
            if (edge, wanted) != (self._edge, self.area):
                data = _data(hwnd, edge, wanted)
                self._windows.send(SET_POS, data)
                self._edge, self.area = edge, _area(data.rc)
        except (OSError, AttributeError) as e:
            log.warning("Screen space can't be reserved (%s)", e)
            self.release()
        return self.area

    def _register(self, hwnd: int) -> bool:
        self.release()
        self._noted.append(hwnd)
        self._note.add(hwnd)  # first, so that there is no moment at which a crash would go unnoticed
        if not self._windows.send(NEW, _data(hwnd)):
            log.warning("Windows did not accept the strip as an app bar")
            self._forget(hwnd)
            return False
        self.hwnd = hwnd
        return True

    def release(self) -> None:
        """Give the space back. Harmless if none is reserved."""
        self.hwnd = 0
        self._edge = self.area = None
        for hwnd in tuple(self._noted):
            self._give_back(hwnd)

    def recover(self) -> None:
        """Give back what an earlier run reserved and never released."""
        self._noted = self._note.read()
        for hwnd in tuple(self._noted):
            if self._windows.exists(hwnd):  # the number belongs to another window by now
                self._forget(hwnd)
            else:
                log.warning("Giving back screen space that an earlier run left reserved")
                self._give_back(hwnd)

    def _give_back(self, hwnd: int) -> None:
        try:
            self._windows.send(REMOVE, _data(hwnd))
        except (OSError, AttributeError) as e:
            log.warning("Screen space may still be reserved (%s)", e)
            return  # it stays noted, for the next time or the next start
        self._forget(hwnd)

    def _forget(self, hwnd: int) -> None:
        self._noted.remove(hwnd)
        self._note.remove(hwnd)


class AppBars:
    """The space reserved for all strips: one band at most for each edge of a display, never two side by side."""

    def __init__(self, note: Path | None = None, windows: Windows | None = None) -> None:
        self._note, self._windows = Note(note), windows or Windows()
        self._earlier = AppBar(self._note, self._windows)  # what an earlier run left
        self._bars: dict[tuple[str, Edge], AppBar] = {}

    def at(self, display: str, edge: Edge) -> AppBar:
        if (display, edge) not in self._bars:
            self._bars[display, edge] = AppBar(self._note, self._windows)
        return self._bars[display, edge]

    def recover(self) -> None:
        self._earlier.recover()

    def release(self) -> None:
        for bar in (self._earlier, *self._bars.values()):
            bar.release()


def _data(hwnd: int, edge: Edge | None = None, area: Area = Area(0, 0, 0, 0)) -> AppBarData:
    return AppBarData(
        cbSize=ctypes.sizeof(AppBarData),
        hWnd=hwnd,
        uCallbackMessage=APP_BAR,
        uEdge=EDGES.get(edge, 0),
        rc=wintypes.RECT(*area),
    )


def _area(rect: wintypes.RECT) -> Area:
    return Area(rect.left, rect.top, rect.right, rect.bottom)


def _band(area: Area, edge: Edge, thickness: int) -> Area:
    """The outer ``thickness`` pixels of an area at one edge."""
    match edge:
        case Edge.LEFT:
            return area._replace(right=area.left + thickness)
        case Edge.RIGHT:
            return area._replace(left=area.right - thickness)
        case Edge.TOP:
            return area._replace(bottom=area.top + thickness)
        case _:
            return area._replace(top=area.bottom - thickness)
