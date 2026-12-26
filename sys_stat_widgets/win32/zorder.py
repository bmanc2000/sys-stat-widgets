"""Keep a window above all others, below all others or directly beneath one, and notice full-screen apps. No Qt here.

Also bring one to the front that is otherwise behind, and tell when the user has gone on to another window.
"""

import ctypes
import functools
import logging
import os
from ctypes import wintypes
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

log = logging.getLogger(__name__)

_BOTTOM, _TOPMOST, _NOT_TOPMOST = 1, -1, -2
_GW_HWNDNEXT, _GW_HWNDPREV = 2, 3
_NO_SIZE, _NO_MOVE, _NO_ACTIVATE, _NO_OWNER = 0x1, 0x2, 0x10, 0x200
_MOUSE_BUTTONS = (0x1, 0x2, 0x4)  # left, right and middle
_DOWN, _PRESSED_SINCE = 0x8000, 0x1  # of GetAsyncKeyState: now, or since it was last asked


@functools.cache
def _load() -> ctypes.WinDLL | None:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.IsWindow.argtypes = (wintypes.HWND,)
        user32.IsWindow.restype = wintypes.BOOL
        user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *(ctypes.c_int,) * 4, wintypes.UINT)
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = ()
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        user32.GetAsyncKeyState.restype = ctypes.c_short
        user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
        user32.GetCursorPos.restype = wintypes.BOOL
        user32.WindowFromPoint.argtypes = (wintypes.POINT,)
        user32.WindowFromPoint.restype = wintypes.HWND
    except (OSError, AttributeError) as e:
        log.warning("The window layer can't be changed (%s)", e)
        return None
    return user32


def set_on_top(hwnd: int, on_top: bool) -> bool:
    """Above other windows, or behind all of them. Returns whether Windows accepted it; never raises."""
    user32 = _load()
    if user32 is None or not hwnd or not user32.IsWindow(hwnd):
        return False
    flags = _NO_SIZE | _NO_MOVE | _NO_ACTIVATE | _NO_OWNER
    for place in (_TOPMOST,) if on_top else (_NOT_TOPMOST, _BOTTOM):
        if not user32.SetWindowPos(hwnd, place, 0, 0, 0, 0, flags):
            log.warning("Windows did not change the window layer (%s)", ctypes.get_last_error())
            return False
    return True


def bring_forward(hwnd: int) -> bool:
    """Above all windows that are not kept on top, where others can cover it again. Never raises."""
    user32 = _load()
    if user32 is None or not hwnd or not user32.IsWindow(hwnd):
        return False
    flags = _NO_SIZE | _NO_MOVE | _NO_ACTIVATE | _NO_OWNER
    # By way of the topmost ones: Windows does not let a program in the background put a window simply at the top.
    return all(user32.SetWindowPos(hwnd, place, 0, 0, 0, 0, flags) for place in (_TOPMOST, _NOT_TOPMOST))


class Front:
    """A window of this app that a click has brought to the front, and whether the user is still with it.

    It becomes the active window, as any window does that is clicked. Then a click on whatever was active before makes
    that active again, which it would not if it had stayed so. ``left`` looks at how things are now instead of waiting
    for Windows' events, so none can be missed or be about a window that was active only in passing.
    """

    def __init__(self, hwnd: int) -> None:
        self._user32 = _load()
        self._hwnd = hwnd if self._is_own(hwnd) else 0
        self._stayed = 0  # the active window, if Windows refused to make ours active
        if self._hwnd:
            if self._user32.GetForegroundWindow() != hwnd:
                bring_forward(hwnd)
                self._user32.SetForegroundWindow(hwnd)
            now = self._user32.GetForegroundWindow() or 0
            self._stayed = 0 if self._is_own(now) else now
            self._clicked_elsewhere()  # clicks from before do not count

    def left(self) -> bool:
        """Whether another program's window is active, or was clicked. This app's own windows are not others."""
        if not self._hwnd:
            return False
        now = self._user32.GetForegroundWindow()
        if not now:  # for a moment, while it changes
            return False
        if self._is_own(now):
            self._stayed = 0
            return False
        return now != self._stayed or self._clicked_elsewhere()

    def _is_own(self, hwnd: int | None) -> bool:
        if self._user32 is None or not hwnd:
            return False
        process = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, process)
        return process.value == os.getpid()

    def _clicked_elsewhere(self) -> bool:
        # All are asked, as asking is what makes Windows forget earlier clicks.
        states = [self._user32.GetAsyncKeyState(button) for button in _MOUSE_BUTTONS]
        at = wintypes.POINT()
        if not any(state & (_DOWN | _PRESSED_SINCE) for state in states) or not self._user32.GetCursorPos(at):
            return False
        return not self._is_own(self._user32.WindowFromPoint(at))


def place_below(hwnd: int, other: int) -> bool:
    """Put a window directly beneath another one of the same layer, unless it is there. Never raises."""
    user32 = _load()
    if user32 is None or not (hwnd and other and user32.IsWindow(hwnd) and user32.IsWindow(other)):
        return False
    if user32.GetWindow(other, _GW_HWNDNEXT) == hwnd:
        return True
    return bool(user32.SetWindowPos(hwnd, other, 0, 0, 0, 0, _NO_SIZE | _NO_MOVE | _NO_ACTIVATE | _NO_OWNER))


def window_above(hwnd: int) -> int:
    """The window next to it on the way to the front, or 0 if there are only windows kept on top. Never raises.

    A hidden window has a place among the others, too, and keeps it until it is shown.
    """
    user32 = _load()
    if user32 is None or not hwnd or not user32.IsWindow(hwnd):
        return 0
    above = user32.GetWindow(hwnd, _GW_HWNDPREV) or 0
    # Placed beneath one that is kept on top, it would be kept on top as well.
    return 0 if above and user32.GetWindowLongW(above, _GWL_EXSTYLE) & _EX_TOPMOST else above


def is_cloaked(hwnd: int) -> bool:
    """Whether Windows keeps the window from being seen though it is open, as on another virtual desktop."""
    if not hwnd:
        return False
    try:
        _, dwmapi = _load_full_screen()
    except (OSError, AttributeError) as e:
        log.warning("Virtual desktops can't be noticed (%s)", e)
        return False
    cloaked = wintypes.DWORD()
    failed = dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, cloaked, ctypes.sizeof(cloaked))
    return not failed and bool(cloaked.value)


# --- full-screen apps -------------------------------------------------------------------------

_GWL_STYLE, _GWL_EXSTYLE = -16, -20
_WS_CAPTION, _WS_THICKFRAME, _WS_MAXIMIZE = 0x00C00000, 0x00040000, 0x01000000
_SHAPE = _WS_CAPTION | _WS_THICKFRAME | _WS_MAXIMIZE  # the styles that say what kind of window it is
_EX_TOPMOST, _EX_TRANSPARENT, _EX_TOOL, _EX_LAYERED, _EX_NO_ACTIVATE = 0x8, 0x20, 0x80, 0x80000, 0x08000000
_DWMWA_CLOAKED = 14
_MONITOR_DEFAULT_TO_NEAREST = 2
_FRAME = 32
# The desktop, the taskbars, Start and Search, task switching: Windows' own, some as large as the display.
_SHELL = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "XamlExplorerHostIslandWindow",
    "MultitaskingViewFrame",
    "ForegroundStaging",
}


class TopWindow(NamedTuple):
    """A window that can be seen, as far as it matters here."""

    rect: tuple[int, int, int, int]  # left, top, right, bottom
    style: int
    extended: int
    window_class: str
    hwnd: int = 0


class FullScreen(NamedTuple):
    """A window taken to be full screen, and what about it would have to change for it to be another matter."""

    window_class: str
    hwnd: int
    rect: tuple[int, int, int, int]
    shape: int

    @classmethod
    def of(cls, w: TopWindow) -> FullScreen:
        return cls(w.window_class or "?", w.hwnd, w.rect, w.style & _SHAPE)


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    )


def is_full_screen(
    windows: Iterable[TopWindow], monitor: tuple[int, int, int, int], *, taskbar: bool = True
) -> TopWindow | None:
    """The full-screen window on a display, given all windows from front to back.

    The frontmost ordinary window on the display decides, whether or not it has the focus: a video goes on in full
    screen while the user works on another display. With an ordinary window in front of it the user is no longer in it.
    """
    left, top, right, bottom = monitor
    for w in windows:
        l, t, r, b = w.rect  # noqa: E741
        # Of a window maximized on the next display a few pixels of its frame reach onto this one.
        if min(r, right) - max(l, left) <= _FRAME or min(b, bottom) - max(t, top) <= _FRAME:
            continue
        # Overlays of games and graphics drivers can cover the display without being seen.
        if w.extended & (_EX_TRANSPARENT | _EX_TOOL | _EX_NO_ACTIVATE) or w.window_class in _SHELL:
            continue
        if w.extended & _EX_TOPMOST and w.extended & _EX_LAYERED:
            continue
        # A maximized window reaches past the edges with its frame, and covers the display if the taskbar hides itself.
        framed = w.style & (_WS_CAPTION | _WS_THICKFRAME)
        if w.rect == monitor:
            # One that draws its own title bar can be exactly this large when maximized. Without a taskbar to cover,
            # a window with a title bar is not told apart from that either.
            maximized = framed and w.style & _WS_MAXIMIZE
            captioned = w.style & _WS_CAPTION == _WS_CAPTION
            return None if maximized or (captioned and not taskbar) else w
        covers = l <= left and t <= top and r >= right and b >= bottom
        if covers and not framed:
            return w
        if w.extended & _EX_TOPMOST and not covers:
            continue  # a small window that stays in front, such as a video call
        return None
    return None


def full_screen_beside(hwnd: int) -> FullScreen | None:
    """The full-screen window on the display that ``hwnd`` is on, if there is one. Never raises."""
    if not hwnd:
        return None
    try:
        user32, dwmapi = _load_full_screen()
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULT_TO_NEAREST), info):
            return None
        m, work = info.rcMonitor, info.rcWork
        monitor = (m.left, m.top, m.right, m.bottom)
        taskbar = (work.left, work.top, work.right, work.bottom) != monitor
        found = is_full_screen(_windows(user32, dwmapi), monitor, taskbar=taskbar)
    except (OSError, AttributeError) as e:
        log.warning("Full-screen apps can't be noticed (%s)", e)
        return None
    return FullScreen.of(found) if found else None


def unchanged(found: FullScreen) -> bool:
    """Whether that window still has the place and kind it had, whatever is in front of it now. Never raises."""
    try:
        user32, _ = _load_full_screen()
        rect = wintypes.RECT()
        if not user32.GetWindowRect(found.hwnd, rect):
            return False
        style = user32.GetWindowLongW(found.hwnd, _GWL_STYLE) & _SHAPE
    except (OSError, AttributeError) as e:
        log.warning("Full-screen apps can't be noticed (%s)", e)
        return False
    return (rect.left, rect.top, rect.right, rect.bottom) == found.rect and style == found.shape


def _windows(user32: ctypes.WinDLL, dwmapi: ctypes.WinDLL) -> Iterator[TopWindow]:
    """Other programs' visible windows from front to back."""
    own, process, cloaked = os.getpid(), wintypes.DWORD(), wintypes.DWORD()
    rect, name = wintypes.RECT(), ctypes.create_unicode_buffer(64)
    hwnd = user32.GetTopWindow(None)
    for _ in range(5000):  # the order can change meanwhile, so make sure it ends
        if not hwnd:
            return
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            user32.GetWindowThreadProcessId(hwnd, process)
            status = dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, cloaked, ctypes.sizeof(cloaked))
            hidden = not status and cloaked.value  # on another desktop, or a suspended app
            if process.value != own and not hidden and user32.GetWindowRect(hwnd, rect):
                user32.GetClassNameW(hwnd, name, len(name))
                style, extended = (user32.GetWindowLongW(hwnd, i) & 0xFFFFFFFF for i in (_GWL_STYLE, _GWL_EXSTYLE))
                yield TopWindow((rect.left, rect.top, rect.right, rect.bottom), style, extended, name.value, hwnd)
        hwnd = user32.GetWindow(hwnd, _GW_HWNDNEXT)


_full_screen_dlls: tuple[ctypes.WinDLL, ctypes.WinDLL] | None = None


def _load_full_screen() -> tuple[ctypes.WinDLL, ctypes.WinDLL]:
    global _full_screen_dlls
    if _full_screen_dlls is None:
        user32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        hwnd, dword_p = wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
        for name, result, *arguments in (
            ("GetTopWindow", hwnd, hwnd),
            ("GetWindow", hwnd, hwnd, wintypes.UINT),
            ("IsWindowVisible", wintypes.BOOL, hwnd),
            ("IsIconic", wintypes.BOOL, hwnd),
            ("GetWindowThreadProcessId", wintypes.DWORD, hwnd, dword_p),
            ("GetWindowRect", wintypes.BOOL, hwnd, ctypes.POINTER(wintypes.RECT)),
            ("GetClassNameW", ctypes.c_int, hwnd, wintypes.LPWSTR, ctypes.c_int),
            ("GetWindowLongW", ctypes.c_long, hwnd, ctypes.c_int),
            ("MonitorFromWindow", wintypes.HMONITOR, hwnd, wintypes.DWORD),
            ("GetMonitorInfoW", wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)),
        ):
            function = getattr(user32, name)
            function.restype, function.argtypes = result, arguments
        dwmapi.DwmGetWindowAttribute.argtypes = (hwnd, wintypes.DWORD, dword_p, wintypes.DWORD)
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        _full_screen_dlls = user32, dwmapi
    return _full_screen_dlls
