"""Where winfo keeps its files. ``WINFO_HOME`` overrides the folder (used by tests)."""

import os
from pathlib import Path


def data_dir() -> Path:
    """The data directory, created if missing."""
    override = os.environ.get("WINFO_HOME")
    if override:
        d = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        d = Path(base) / "winfo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.toml"


def log_path() -> Path:
    return data_dir() / "winfo.log"


def google_path() -> Path:
    """The sign-in at Google, which only this Windows user can read. See ``vault.py``."""
    return data_dir() / "google.dat"


def claude_code_dir() -> Path:
    """Claude Code's own folder, which is there if Claude Code is used on this PC. winfo only looks whether it is."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".claude"


def link_path() -> Path:
    """The link to the published Outlook calendar, kept in the same way."""
    return data_dir() / "calendar-link.dat"


def reserved_space_path() -> Path:
    """Exists while the strip reserves screen space, see ``win32/appbar.py``."""
    return data_dir() / "reserved-space.txt"
