"""Start at login: a shortcut in the user's Startup folder, made with PowerShell's ``WScript.Shell``. No Qt here.

``WINFO_STARTUP_DIR`` overrides the Startup folder (used by tests).
"""

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

SHORTCUT_NAME = "winfo.lnk"
ICON = Path(__file__).with_name("winfo.ico")
_MODULE_ARGS = "-m winfo.cli_tools.launcher"
# Runs on the UI thread: a PowerShell that never returns must not freeze the strip.
POWERSHELL_TIMEOUT_S = 15

# The paths travel in environment variables, so no quoting of a user's folder names is needed.
_PS_SCRIPT = (
    "$ErrorActionPreference = 'Stop'; "
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:WINFO_LNK); "
    "$s.TargetPath = $env:WINFO_TARGET; "
    "$s.Arguments = $env:WINFO_ARGS; "
    "$s.WorkingDirectory = $env:WINFO_WORKDIR; "
    "$s.IconLocation = $env:WINFO_ICON; "
    "$s.Save()"
)


def startup_dir() -> Path:
    """The folder whose shortcuts Windows runs at login."""
    override = os.environ.get("WINFO_STARTUP_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _shortcut() -> Path:
    return startup_dir() / SHORTCUT_NAME


def _powershell() -> Path:
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    return system / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def is_enabled() -> bool:
    return _shortcut().exists()


def set_enabled(on: bool) -> None:
    """Turn it on or off. A failure is logged; ask ``is_enabled`` for the result."""
    try:
        if on:
            enable(*launch_target())
        else:
            _shortcut().unlink(missing_ok=True)
    except (OSError, subprocess.SubprocessError) as e:
        log.exception(
            "Could not change Start at login. %s", (getattr(e, "stderr", None) or b"").decode(errors="replace")
        )


def enable(target: Path, arguments: str = "") -> None:
    """Make or replace the shortcut. Raises ``CalledProcessError``, or ``TimeoutExpired`` if PowerShell hangs."""
    env = {
        **os.environ,
        "WINFO_LNK": str(_shortcut()),
        "WINFO_TARGET": str(target),
        "WINFO_ARGS": arguments,
        "WINFO_WORKDIR": str(target.parent),
        "WINFO_ICON": str(ICON),
    }
    subprocess.run(
        # By full path, so a powershell.exe earlier on PATH can't stand in. No -ExecutionPolicy: it only governs script
        # files, and -Command runs none.
        [str(_powershell()), "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
        check=True,
        capture_output=True,
        timeout=POWERSHELL_TIMEOUT_S,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def launch_target() -> tuple[Path, str]:
    """What the shortcut starts: the installed ``winfo.exe``, else ``pythonw -m ...``."""
    folder = Path(sys.executable).parent
    for candidate in (folder / "winfo.exe", folder / "Scripts" / "winfo.exe"):
        if candidate.exists():
            return candidate, ""
    if found := shutil.which("winfo"):
        return Path(found), ""
    pythonw = folder / "pythonw.exe"
    return (pythonw if pythonw.exists() else Path(sys.executable)), _MODULE_ARGS
