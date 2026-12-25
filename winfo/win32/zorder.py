"""Keep a window above all others, below all others or directly beneath one of them. No Qt here."""

import ctypes
import logging
from ctypes import wintypes

log = logging.getLogger(__name__)

_BOTTOM, _TOPMOST, _NOT_TOPMOST = 1, -1, -2
_GW_HWNDNEXT = 2
_NO_SIZE, _NO_MOVE, _NO_ACTIVATE, _NO_OWNER = 0x1, 0x2, 0x10, 0x200


def _load() -> ctypes.WinDLL | None:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.IsWindow.argtypes = (wintypes.HWND,)
        user32.IsWindow.restype = wintypes.BOOL
        user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetWindow.restype = wintypes.HWND
        user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *(ctypes.c_int,) * 4, wintypes.UINT)
        user32.SetWindowPos.restype = wintypes.BOOL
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


def place_below(hwnd: int, other: int) -> bool:
    """Put a window directly beneath another one of the same layer, unless it is there. Never raises."""
    user32 = _load()
    if user32 is None or not (hwnd and other and user32.IsWindow(hwnd) and user32.IsWindow(other)):
        return False
    if user32.GetWindow(other, _GW_HWNDNEXT) == hwnd:
        return True
    return bool(user32.SetWindowPos(hwnd, other, 0, 0, 0, 0, _NO_SIZE | _NO_MOVE | _NO_ACTIVATE | _NO_OWNER))
