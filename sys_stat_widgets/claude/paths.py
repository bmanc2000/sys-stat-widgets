"""Where Claude Code keeps its files, and which database holds what sys-stat-widgets reads from them.

``CLAUDE_CONFIG_DIR`` overrides Claude Code's folder, as it does for Claude Code itself. ``CLAUDE_USAGE_HOME`` overrides
the folder of claude-usage, as it does there. Tests set both.
"""

import os
from pathlib import Path

from sys_stat_widgets import paths


def claude_dir() -> Path:
    """Claude Code's folder. Only ever read, except by ``setup.py``."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".claude"


def projects_dir() -> Path:
    return claude_dir() / "projects"


def credentials_path() -> Path:
    return claude_dir() / ".credentials.json"


def stats_cache_path() -> Path:
    return claude_dir() / "stats-cache.json"


def settings_path() -> Path:
    return claude_dir() / "settings.json"


def shared_db_path() -> Path | None:
    """The database of claude-usage, if that app is or was used on this PC. Its folder is never made here."""
    override = os.environ.get("CLAUDE_USAGE_HOME")
    if override:
        folder = Path(override)
    elif os.environ.get(
        "SYS_STAT_WIDGETS_HOME"
    ):  # a sys-stat-widgets that is being tried out leaves the user's real history alone
        return None
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        folder = Path(base) / "claude-usage"
    db = folder / "usage.db"
    return db if db.is_file() else None


def own_db_path() -> Path:
    return paths.data_dir() / "claude.db"


def db_path() -> Path:
    """claude-usage's database where there is one, so that both apps have one history. Otherwise sys-stat-widgets' own.

    Once the app has its own it stays with that: the history in it can be older than the logs that are left, and is
    nowhere in the database of a claude-usage that is installed later.
    """
    own = own_db_path()
    return own if own.is_file() else shared_db_path() or own


def long_path(p: Path) -> str:
    r"""Return ``p`` as a string Windows can open even past 260 characters.

    Adds the ``\\?\`` prefix to an absolute Windows drive path once; anything else is returned unchanged.
    """
    s = str(p)
    if s.startswith("\\\\?\\"):
        return s
    if len(s) >= 3 and s[1] == ":" and s[2] in "\\/":
        return "\\\\?\\" + s.replace("/", "\\")
    return s
