"""The startup error message, and a plain Windows message box that needs no Qt.

Qt-free on purpose: the launcher uses it when PySide6 itself won't load.
"""

import ctypes
from ctypes import wintypes

from sys_stat_widgets import paths

TITLE = "sys-stat-widgets"
_MAX_REASON = 300
_MB_ICONERROR = 0x10
_MB_SETFOREGROUND = 0x10000


def startup_message(error: BaseException) -> str:
    """The error's class and first line, and where the log is. No traceback: the log has it."""
    first_line = next(iter(str(error).splitlines()), "")
    reason = f"{type(error).__name__}: {first_line}" if first_line else type(error).__name__
    if len(reason) > _MAX_REASON:
        reason = reason[: _MAX_REASON - 3] + "..."
    try:
        where = str(paths.log_path())
    except OSError:  # the data directory itself may be what failed
        where = r"sys-stat-widgets.log in %LOCALAPPDATA%\sys-stat-widgets"
    return f"sys-stat-widgets couldn't start.\n\n{reason}\n\nDetails are in {where}"


def win32_message_box(text: str) -> None:
    """Plain Windows message box, for when Qt itself can't show one."""
    message_box = ctypes.WinDLL("user32").MessageBoxW
    message_box.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
    message_box.restype = ctypes.c_int
    message_box(None, text, TITLE, _MB_ICONERROR | _MB_SETFOREGROUND)
