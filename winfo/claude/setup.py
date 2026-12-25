"""Claude Code's status line: whether it is winfo's, and setting or removing it, as the user asks.

This is the one place that writes to Claude Code's folder, and only to the ``statusLine`` of ``settings.json``, after
keeping a copy. Another program's status line is never replaced. No Qt, so that the command starts fast.
"""

import contextlib
import json
import logging
import shutil
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from winfo.claude import paths

if TYPE_CHECKING:
    from pathlib import Path

COMMAND = "winfo-statusline"
STATUSLINE = {"type": "command", "command": COMMAND}
BACKUP_SUFFIX = ".bak-winfo"
_CLAUDE_USAGE = "claude-usage-statusline"  # leaves the limits in the database that winfo reads too

log = logging.getLogger(__name__)


class Line(StrEnum):
    OURS = "ours"
    CLAUDE_USAGE = "claude-usage"
    OTHER = "other"  # another program's
    NONE = "none"
    UNREADABLE = "unreadable"  # settings.json is not what it should be
    NO_CLAUDE = "no-claude"  # Claude Code is not on this PC
    NO_COMMAND = "no-command"  # Windows does not find winfo-statusline, so Claude Code would show nothing
    FAILED = "failed"  # settings.json could not be written


@dataclass(frozen=True, slots=True)
class ClaudeStatus:
    """What the settings window says about where the numbers come from."""

    line: Line = Line.NO_CLAUDE
    problem: str = ""  # why the last change did not work
    shared: bool = False  # with claude-usage
    newer: bool = False  # the database is of a later claude-usage, so winfo only reads it


def line_state() -> Line:
    if not paths.claude_dir().is_dir():
        return Line.NO_CLAUDE
    try:
        return _state(_parse(_read(_settings())))
    except OSError, ValueError, RecursionError:
        return Line.UNREADABLE


def add_line() -> Line:
    """Make the status line ours if there is none. ``Line.OURS`` if it is now; otherwise what is in the way."""
    state = line_state()
    if state is not Line.NONE:
        return state
    if shutil.which(COMMAND) is None:
        return Line.NO_COMMAND
    return _change(Line.NONE, lambda data: {**data, "statusLine": STATUSLINE})


def remove_line() -> Line:
    """Remove the status line if it is ours. ``Line.NONE`` if there is none now."""
    state = line_state()
    if state is not Line.OURS:
        return state
    return _change(Line.OURS, lambda data: {k: v for k, v in data.items() if k != "statusLine"})


def _settings() -> Path:
    path = paths.settings_path()
    return path.resolve() if path.is_symlink() else path  # a link stays a link


def _read(settings: Path) -> bytes | None:
    try:
        return settings.read_bytes()
    except FileNotFoundError:
        return None


def _parse(content: bytes | None) -> dict:
    """The settings; empty if there is no file. Raises ``ValueError`` if they can't be used."""
    if content is None:
        return {}
    data = json.loads(content.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def _state(data: dict) -> Line:
    entry = data.get("statusLine")
    if entry is None:
        return Line.NONE
    command = entry.get("command") if isinstance(entry, dict) else None
    if command == COMMAND:
        return Line.OURS
    return Line.CLAUDE_USAGE if command == _CLAUDE_USAGE else Line.OTHER


def _change(expected: Line, change) -> Line:
    """Replace the file in one step, unless Claude Code or the user changed it at the same moment."""
    settings = _settings()
    temporary = settings.with_name(settings.name + ".tmp-winfo")
    try:
        before = _read(settings)
        data = _parse(before)
        if (state := _state(data)) is not expected:
            return state
        temporary.write_bytes((json.dumps(change(data), indent=2, ensure_ascii=False) + "\n").encode())
        backup = settings.with_name(settings.name + BACKUP_SUFFIX)
        if before is not None and not backup.exists():  # the first one is kept: it is from before winfo
            backup.write_bytes(before)
        if _read(settings) != before:
            raise OSError("settings.json was changed at the same moment")
        temporary.replace(settings)
    except (OSError, ValueError, RecursionError) as e:
        log.warning(
            "Could not change Claude Code's status line (%s)", type(e).__name__
        )  # its text could quote settings
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
        return Line.FAILED
    return line_state()


MESSAGES = {
    Line.OURS: f"Claude Code's status line is {COMMAND}.",
    Line.CLAUDE_USAGE: "Claude Code's status line is that of claude-usage, which winfo can use too. It was left alone.",
    Line.OTHER: "Claude Code already has another status line. It was left alone.",
    Line.NONE: "Claude Code has no status line.",
    Line.UNREADABLE: "Claude Code's settings.json can't be read. It was left alone.",
    Line.NO_CLAUDE: "Claude Code was not found on this PC.",
    Line.NO_COMMAND: f"Windows does not find {COMMAND}. Install winfo again, or run: uv tool update-shell",
    Line.FAILED: "Claude Code's settings.json could not be changed.",
}
