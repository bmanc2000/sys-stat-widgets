"""Claude Code's status line: whether it is sys-stat-widgets', and setting or removing it, as the user asks.

This is the one place that writes to Claude Code's folder, and only to the ``statusLine`` of ``settings.json``, after
keeping a copy, and only if everything else in it stays as it is. Another program's status line is never replaced. No
Qt, so that the command starts fast.
"""

import contextlib
import json
import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sys_stat_widgets.claude import paths

if TYPE_CHECKING:
    from pathlib import Path

COMMAND = "sys-stat-widgets-statusline"
STATUSLINE = {"type": "command", "command": COMMAND}
BACKUP_SUFFIX = ".bak-sys-stat-widgets"
_FORMER_COMMAND = "winfo-statusline"  # the app's own up to 1.0; counts as none, so that connecting replaces it
_CLAUDE_USAGE = "claude-usage-statusline"  # leaves the limits in the database that sys-stat-widgets reads too

log = logging.getLogger(__name__)


class Line(StrEnum):
    OURS = "ours"
    CLAUDE_USAGE = "claude-usage"
    OTHER = "other"  # another program's
    NONE = "none"
    UNREADABLE = "unreadable"  # settings.json is not what it should be
    NO_CLAUDE = "no-claude"  # Claude Code is not on this PC
    NO_COMMAND = "no-command"  # Windows does not find sys-stat-widgets-statusline, so Claude Code would show nothing
    FAILED = "failed"  # settings.json could not be written


@dataclass(frozen=True, slots=True)
class ClaudeStatus:
    """What the settings window says about where the numbers come from."""

    line: Line = Line.NO_CLAUDE
    problem: str = ""  # why the last change did not work
    shared: bool = False  # with claude-usage
    damaged: bool = False  # that database can't be read
    newer: bool = False  # the database is of a later claude-usage, so sys-stat-widgets only reads it
    running: bool = False  # a Claude gadget can be seen, so that Anthropic can be asked
    checking: bool = False  # Anthropic is being asked, or Claude Code is renewing its sign-in
    checked: str = ""  # when Anthropic was asked last, such as "Dec 27, 2026, 9:05 AM"; empty: not yet
    check_problem: str = ""  # why that did not work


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


def replace_former_line() -> Line:
    """Make the status line ours if it is still that of winfo, this app's former name. Otherwise nothing changes."""
    try:
        entry = _parse(_read(_settings())).get("statusLine")
    except OSError, ValueError, RecursionError:
        return line_state()
    if isinstance(entry, dict) and entry.get("command") == _FORMER_COMMAND:
        return add_line()
    return line_state()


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


def _exactly(content: bytes | None) -> dict:
    """The settings with every digit of their numbers. Raises ``ValueError`` if a key is there twice."""

    def once(pairs: list[tuple[str, object]]) -> dict:
        if len(found := dict(pairs)) != len(pairs):
            raise ValueError("a key is there twice")
        return found

    if content is None:
        return {}
    return json.loads(content.decode("utf-8-sig"), parse_float=Decimal, object_pairs_hook=once)


def _state(data: dict) -> Line:
    entry = data.get("statusLine")
    command = entry.get("command") if isinstance(entry, dict) else None
    if entry is None or command == _FORMER_COMMAND:
        return Line.NONE
    if command == COMMAND:
        return Line.OURS
    return Line.CLAUDE_USAGE if command == _CLAUDE_USAGE else Line.OTHER


def _change(expected: Line, change) -> Line:
    """Replace the file in one step, unless Claude Code or the user changed it at the same moment."""
    settings = _settings()
    temporary = settings.with_name(settings.name + ".tmp-sys-stat-widgets")
    try:
        before = _read(settings)
        data = _parse(before)
        if (state := _state(data)) is not expected:
            return state
        after = (json.dumps(change(data), indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
        if _exactly(after) != change(_exactly(before)):  # such as a number with more digits than Python keeps
            raise ValueError("not all settings would stay as they are")
        temporary.write_bytes(after)
        if before is not None:
            _keep_copy(settings, before)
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


def _keep_copy(settings: Path, content: bytes) -> None:
    """The first copy is from before sys-stat-widgets. Each later change adds one beside it."""
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"  # noqa: DTZ005 - local time, for the user to recognize
    for end in ("", f"-{stamp}", *(f"-{stamp}-{n}" for n in range(1, 100))):
        with (
            contextlib.suppress(FileExistsError),
            settings.with_name(settings.name + BACKUP_SUFFIX + end).open("xb") as f,
        ):
            f.write(content)
            return
    raise FileExistsError(settings.name + BACKUP_SUFFIX)


MESSAGES = {
    Line.OURS: f"Claude Code's status line is {COMMAND}.",
    Line.CLAUDE_USAGE: "Claude Code's status line is that of claude-usage, which sys-stat-widgets "
    "can use too. It was left alone.",
    Line.OTHER: "Claude Code already has another status line. It was left alone.",
    Line.NONE: "Claude Code has no status line.",
    Line.UNREADABLE: "Claude Code's settings.json can't be read. It was left alone.",
    Line.NO_CLAUDE: "Claude Code was not found on this PC.",
    Line.NO_COMMAND: f"Windows does not find {COMMAND}. Install sys-stat-widgets again, or run: uv tool update-shell",
    Line.FAILED: "Claude Code's settings.json could not be changed.",
}
