"""Reading the window messages that matter to a window with glass. No Qt here."""

import ctypes
import logging
from ctypes import wintypes
from enum import Enum, auto

log = logging.getLogger(__name__)

APP_BAR = 0x8057  # sent by Windows to a window that reserves screen space; a number free for apps
_APP_BARS_MOVED = 1
_WINDOW_POS_CHANGED = 0x0047
_SETTING_CHANGE = 0x001A
_DISPLAY_CHANGE = 0x007E
_POWER_BROADCAST = 0x0218
_SESSION_CHANGE = 0x02B1
_COMPOSITION_CHANGED = 0x031E  # Windows' compositor started again
_RESUMED = (0x07, 0x12)  # with and without the user being there
_CONNECTED = (0x1, 0x3, 0x8)  # console or remote connection, unlock
_NO_Z_ORDER = 0x0004


class Event(Enum):
    STACKED = auto()  # the window's place among other windows may have changed
    SETTINGS = auto()  # some Windows setting changed, maybe transparency effects
    SPACE = auto()  # the taskbar or another app bar moved, so the reserved space may have to
    RENEW = auto()  # what the compositor held may be gone: unlock, resume, display change


class _WindowPos(ctypes.Structure):
    _fields_ = (
        ("hwnd", wintypes.HWND),
        ("hwndInsertAfter", wintypes.HWND),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("cx", ctypes.c_int),
        ("cy", ctypes.c_int),
        ("flags", wintypes.UINT),
    )


def read_event(message: int) -> Event | None:
    """What the message at address ``message`` (a ``MSG``) means here, if anything."""
    msg = wintypes.MSG.from_address(message)
    match msg.message:
        case n if n == _WINDOW_POS_CHANGED:
            stacked = msg.lParam and not _WindowPos.from_address(msg.lParam).flags & _NO_Z_ORDER
            return Event.STACKED if stacked else None
        case n if n == APP_BAR:
            return Event.SPACE if msg.wParam == _APP_BARS_MOVED else None
        case n if n == _SETTING_CHANGE:
            return Event.SETTINGS
        case n if n in (_DISPLAY_CHANGE, _COMPOSITION_CHANGED):
            return Event.RENEW
        case n if n == _POWER_BROADCAST:
            return Event.RENEW if msg.wParam in _RESUMED else None
        case n if n == _SESSION_CHANGE:
            return Event.RENEW if msg.wParam in _CONNECTED else None
    return None


def watch_session(hwnd: int, on: bool = True) -> None:
    """Have Windows tell this window about locking and unlocking, which it only does on request."""
    try:
        wtsapi = ctypes.WinDLL("wtsapi32", use_last_error=True)
        if on:
            wtsapi.WTSRegisterSessionNotification.argtypes = (wintypes.HWND, wintypes.DWORD)
            wtsapi.WTSRegisterSessionNotification.restype = wintypes.BOOL
            done = wtsapi.WTSRegisterSessionNotification(hwnd, 0)  # this session only
        else:
            wtsapi.WTSUnRegisterSessionNotification.argtypes = (wintypes.HWND,)
            wtsapi.WTSUnRegisterSessionNotification.restype = wintypes.BOOL
            done = wtsapi.WTSUnRegisterSessionNotification(hwnd)
    except (OSError, AttributeError) as e:
        log.warning("Lock and unlock can't be followed (%s)", e)
        return
    if not done:
        log.warning("Lock and unlock can't be followed (%s)", ctypes.get_last_error())
