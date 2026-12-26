"""Where sys-stat-widgets keeps its files. ``SYS_STAT_WIDGETS_HOME`` overrides the folder (used by tests)."""

import os
from pathlib import Path

_FORMER_NAME = "winfo"  # up to 1.0; its settings, sign-ins and history are taken over


def data_dir() -> Path:
    """The data directory, created if missing."""
    override = os.environ.get("SYS_STAT_WIDGETS_HOME")
    if override:
        d = Path(override)
    else:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        d = base / "sys-stat-widgets"
        former = base / _FORMER_NAME
        if not d.exists() and former.is_dir():
            try:
                former.rename(d)
            except OSError:  # a file in it is in use: go on there, and move it another time
                if not d.exists() and former.is_dir():
                    return former
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.toml"


def log_path() -> Path:
    return data_dir() / "sys-stat-widgets.log"


def google_path() -> Path:
    """The sign-in at Google, which only this Windows user can read. See ``vault.py``."""
    return data_dir() / "google.dat"


def link_path() -> Path:
    """The link to the published Outlook calendar, kept in the same way."""
    return data_dir() / "calendar-link.dat"


def update_dir() -> Path:
    """The installer of a new version, while it is needed. Not created here."""
    return data_dir() / "update"


def reserved_space_path() -> Path:
    """Exists while the strip reserves screen space, see ``win32/appbar.py``."""
    return data_dir() / "reserved-space.txt"
