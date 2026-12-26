"""Reading the window messages that matter to a window with glass. No Qt here."""

import ctypes
import logging
import uuid
from ctypes import wintypes
from enum import Enum, auto
from typing import ClassVar

log = logging.getLogger(__name__)

APP_BAR = 0x8057  # sent by Windows to a window that reserves screen space; a number free for apps
_APP_BARS_MOVED = 1
_WINDOW_POS_CHANGED = 0x0047
_SETTING_CHANGE = 0x001A
_SYSTEM_COLORS_CHANGE, _THEME_CHANGED = 0x0015, 0x031A  # these can come after the news of another contrast theme
_DISPLAY_CHANGE = 0x007E
_SYSTEM_COMMAND, _CLOSE = 0x0112, 0xF060
_CAPTURE_CHANGED = 0x0215
_POWER_BROADCAST = 0x0218
_SESSION_CHANGE = 0x02B1
_COMPOSITION_CHANGED = 0x031E  # Windows' compositor started again
_SUSPENDED = 0x04
_RESUMED = (0x07, 0x12)  # with and without the user being there
_POWER_SETTING_CHANGED = 0x8013
_CONNECTED = (0x1, 0x3, 0x8)  # console or remote connection, unlock
_DISCONNECTED = (0x2, 0x4, 0x7)  # the same, ended; lock
_NO_Z_ORDER = 0x0004
_REMOTE_SESSION = 0x1000  # SM_REMOTESESSION


class Event(Enum):
    STACKED = auto()  # the window's place among other windows may have changed
    SETTINGS = auto()  # some Windows setting changed, maybe transparency effects
    SPACE = auto()  # the taskbar or another app bar moved, so the reserved space may have to
    RENEW = auto()  # what the compositor held may be gone: display change
    TASKBAR = auto()  # Explorer started again and knows nothing of reserved space
    MOUSE_LOST = auto()  # the window no longer gets the mouse, also when a button was released
    CLOSE = auto()  # Alt+F4, while the window is the active one
    LOCKED = auto()  # or another user or a remote connection took over
    UNLOCKED = auto()
    SLEEP = auto()
    AWAKE = auto()
    DISPLAY_OFF = auto()
    DISPLAY_ON = auto()


class Presence:
    """Whether the desktop can be seen: not while the PC is locked or asleep, or its display off."""

    _ENDS: ClassVar = {
        Event.UNLOCKED: {Event.LOCKED, Event.SLEEP, Event.DISPLAY_OFF},  # someone is there
        Event.AWAKE: {Event.SLEEP},
        Event.DISPLAY_ON: {Event.DISPLAY_OFF},
    }

    def __init__(self) -> None:
        self._reasons: set[Event] = set()

    @property
    def away(self) -> bool:
        return bool(self._reasons)

    def note(self, event: Event) -> None:
        if event in (Event.LOCKED, Event.SLEEP, Event.DISPLAY_OFF):
            self._reasons.add(event)
        else:
            self._reasons -= self._ENDS.get(event, set())

    def seen(self) -> None:
        """The user is there, whatever was missed or misunderstood."""
        self._reasons.clear()


class _PowerSetting(ctypes.Structure):
    _fields_ = (("PowerSetting", ctypes.c_ubyte * 16), ("DataLength", wintypes.DWORD), ("Data", wintypes.DWORD))


# GUID_CONSOLE_DISPLAY_STATE: 0 off, 1 on, 2 dimmed
_DISPLAY_STATE = (ctypes.c_ubyte * 16)(*uuid.UUID("6fe69556-704a-47a0-8f24-c28d936fda47").bytes_le)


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
        case n if n in (_SETTING_CHANGE, _SYSTEM_COLORS_CHANGE, _THEME_CHANGED):
            return Event.SETTINGS
        case n if n in (_DISPLAY_CHANGE, _COMPOSITION_CHANGED):
            return Event.RENEW
        case n if n == _POWER_BROADCAST:
            return _power_event(msg)
        case n if n == _SESSION_CHANGE:
            if msg.wParam in _CONNECTED:
                return Event.UNLOCKED
            return Event.LOCKED if msg.wParam in _DISCONNECTED else None
        case n if n == _SYSTEM_COMMAND:
            return Event.CLOSE if msg.wParam & 0xFFF0 == _CLOSE else None
        case n if n == _CAPTURE_CHANGED:
            return Event.MOUSE_LOST
        case n if n == _taskbar_created():
            return Event.TASKBAR
    return None


def _power_event(msg: wintypes.MSG) -> Event | None:
    if msg.wParam == _SUSPENDED:
        return Event.SLEEP
    if msg.wParam in _RESUMED:
        return Event.AWAKE
    if msg.wParam != _POWER_SETTING_CHANGED or not msg.lParam:
        return None
    setting = _PowerSetting.from_address(msg.lParam)
    if bytes(setting.PowerSetting) != bytes(_DISPLAY_STATE) or _is_remote():  # this PC's display is not the one in use
        return None
    return Event.DISPLAY_ON if setting.Data else Event.DISPLAY_OFF


def _user32() -> ctypes.WinDLL:
    global _user32_now
    if _user32_now is None:
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.RegisterWindowMessageW.argtypes = (wintypes.LPCWSTR,)
        dll.RegisterWindowMessageW.restype = wintypes.UINT
        dll.GetSystemMetrics.argtypes = (ctypes.c_int,)
        dll.GetSystemMetrics.restype = ctypes.c_int
        dll.GetCapture.argtypes = ()
        dll.GetCapture.restype = wintypes.HWND
        dll.RegisterPowerSettingNotification.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
        dll.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        dll.UnregisterPowerSettingNotification.argtypes = (wintypes.HANDLE,)
        dll.UnregisterPowerSettingNotification.restype = wintypes.BOOL
        _user32_now = dll
    return _user32_now


_user32_now: ctypes.WinDLL | None = None
_taskbar_message: int | None = None


def _taskbar_created() -> int:
    global _taskbar_message
    if _taskbar_message is None:
        _taskbar_message = _user32().RegisterWindowMessageW("TaskbarCreated")
    return _taskbar_message


def _is_remote() -> bool:
    return bool(_user32().GetSystemMetrics(_REMOTE_SESSION))


def has_mouse() -> bool:
    """Whether one of this app's windows gets every mouse message, as it does while a button is held on it."""
    return bool(_user32().GetCapture())


def watch_display(hwnd: int) -> int:
    """Have Windows tell this window when the display goes off or on. Returns what ``unwatch_display`` needs."""
    try:
        handle = _user32().RegisterPowerSettingNotification(hwnd, _DISPLAY_STATE, 0)
    except (OSError, AttributeError) as e:
        log.warning("The display going off can't be followed (%s)", e)
        return 0
    if not handle:
        log.warning("The display going off can't be followed (%s)", ctypes.get_last_error())
    return handle or 0


def unwatch_display(handle: int) -> None:
    if handle and not _user32().UnregisterPowerSettingNotification(handle):
        log.warning("Could not stop following the display (%s)", ctypes.get_last_error())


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
