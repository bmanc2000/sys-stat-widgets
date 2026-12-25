"""Shortcuts to the app, made through the shell's ``IShellLinkW``: for "Start at login" and for the install script.

No Qt here. ``IShellLinkW`` takes any file name; ``WScript.Shell`` only those in the PC's code page.

``SYS_STAT_WIDGETS_STARTUP_DIR`` overrides the Startup folder (used by tests).
"""

import ctypes
import logging
import os
import shutil
import sys
import uuid
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)

SHORTCUT_NAME = "sys-stat-widgets.lnk"
ICON = Path(__file__).with_name("sys-stat-widgets.ico")
_MODULE_ARGS = "-m sys_stat_widgets.cli_tools.launcher"
_DESCRIPTION = "Desktop gadget strip"

_CLSID_SHELL_LINK = "00021401-0000-0000-C000-000000000046"
_IID_SHELL_LINK = "000214F9-0000-0000-C000-000000000046"
_IID_PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"
_IN_PROCESS = 1
_APARTMENT = 2
_OTHER_APARTMENT = -2147417850  # RPC_E_CHANGED_MODE: COM is already in use on this thread, which will do
# Places in the interfaces' function tables; the first three of each are IUnknown's.
_QUERY_INTERFACE, _RELEASE, _SAVE = 0, 2, 6
_SET_DESCRIPTION, _SET_WORKING_DIRECTORY, _SET_ARGUMENTS, _SET_ICON_LOCATION, _SET_PATH = 7, 9, 11, 17, 20


def startup_dir() -> Path:
    """The folder whose shortcuts Windows runs at login."""
    override = os.environ.get("SYS_STAT_WIDGETS_STARTUP_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _shortcut() -> Path:
    return startup_dir() / SHORTCUT_NAME


def is_enabled() -> bool:
    return _shortcut().exists()


def set_enabled(on: bool) -> None:
    """Turn it on or off. A failure is logged; ask ``is_enabled`` for the result."""
    try:
        if on:
            enable(*launch_target())
        else:
            _shortcut().unlink(missing_ok=True)
    except OSError:
        log.exception("Could not change Start at login")


def enable(target: Path, arguments: str = "") -> None:
    """Make or replace the Startup shortcut. Raises ``OSError``."""
    save_shortcut(_shortcut(), target, arguments)


def make_shortcut(folder: Path) -> None:
    """Make or replace a shortcut to this sys-stat-widgets in ``folder``. Raises ``OSError``."""
    save_shortcut(folder / SHORTCUT_NAME, *launch_target())


def save_shortcut(link: Path, target: Path, arguments: str = "") -> None:
    """Write the shortcut file ``link``. Raises ``OSError``."""
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = ()
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = (
        ctypes.c_char_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    )
    ole32.CoCreateInstance.restype = ctypes.HRESULT  # which raises OSError when it fails
    started = ole32.CoInitializeEx(None, _APARTMENT)
    if started < 0 and started != _OTHER_APARTMENT:
        raise OSError(f"COM could not be started ({started & 0xFFFFFFFF:#010x})")
    try:
        shell_link = ctypes.c_void_p()
        ole32.CoCreateInstance(
            _guid(_CLSID_SHELL_LINK), None, _IN_PROCESS, _guid(_IID_SHELL_LINK), ctypes.byref(shell_link)
        )
        try:
            _call(shell_link, _SET_PATH, (wintypes.LPCWSTR,), str(target))
            _call(shell_link, _SET_ARGUMENTS, (wintypes.LPCWSTR,), arguments)
            _call(shell_link, _SET_WORKING_DIRECTORY, (wintypes.LPCWSTR,), str(target.parent))
            _call(shell_link, _SET_ICON_LOCATION, (wintypes.LPCWSTR, ctypes.c_int), str(ICON), 0)
            _call(shell_link, _SET_DESCRIPTION, (wintypes.LPCWSTR,), _DESCRIPTION)
            file = ctypes.c_void_p()
            _call(
                shell_link,
                _QUERY_INTERFACE,
                (ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)),
                _guid(_IID_PERSIST_FILE),
                ctypes.byref(file),
            )
            try:
                _call(file, _SAVE, (wintypes.LPCWSTR, wintypes.BOOL), str(link.absolute()), True)
            finally:
                _release(file)
        finally:
            _release(shell_link)
    finally:
        if started >= 0:
            ole32.CoUninitialize()


def _guid(text: str) -> bytes:
    return uuid.UUID(text).bytes_le


def _function(interface: ctypes.c_void_p, place: int) -> int:
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return table[place]


def _call(interface: ctypes.c_void_p, place: int, argtypes: tuple, *arguments: object) -> None:
    """Call a COM method. Raises ``OSError`` when it reports a failure."""
    prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    prototype(_function(interface, place))(interface, *arguments)


def _release(interface: ctypes.c_void_p) -> None:
    ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(_function(interface, _RELEASE))(interface)


def launch_target() -> tuple[Path, str]:
    """What the shortcut starts: the installed ``sys-stat-widgets.exe``, else ``pythonw -m ...``."""
    folder = Path(sys.executable).parent
    for candidate in (folder / "sys-stat-widgets.exe", folder / "Scripts" / "sys-stat-widgets.exe"):
        if candidate.exists():
            return candidate, ""
    if found := shutil.which("sys-stat-widgets"):
        return Path(found), ""
    pythonw = folder / "pythonw.exe"
    return (pythonw if pythonw.exists() else Path(sys.executable)), _MODULE_ARGS
