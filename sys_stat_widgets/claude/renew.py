"""Has Claude Code renew its own sign-in, by running it hidden for a moment with a tiny message. No Qt.

sys-stat-widgets never uses the refresh token and never writes the credentials file: Claude Code does both, as it does
whenever it is used. Whether that worked is read from the file afterwards. What Claude Code prints is discarded and
never logged.
"""

import contextlib
import ctypes
import json
import logging
import os
import subprocess
import time
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from sys_stat_widgets import paths
from sys_stat_widgets.claude import paths as claude_paths
from sys_stat_widgets.win32.job import Job

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable

LIMIT_S = 120  # while the PC is awake. It usually takes about 2; ended halfway, it can lose the sign-in
_MOST_S = 1  # that a look counts for, so that the time asleep does not
_LOOK_S = 0.1  # between looks whether it has ended, or should
_PROMPT = "Reply with: ok"
# No tools, no servers, no settings of the user's and no log of the session: as little as possible is loaded and left.
ARGUMENTS = (
    *("-p", _PROMPT, "--model", "haiku", "--safe-mode", "--tools", "", "--strict-mcp-config"),
    *("--setting-sources", "", "--no-session-persistence", "--system-prompt", _PROMPT, "--output-format", "json"),
)
# Of the variables for Claude Code only these go along. Others can choose another sign-in or somebody else to pay, or
# say that it runs inside another Claude Code.
_PREFIXES = ("ANTHROPIC_", "CLAUDE")
_KEPT = {
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_GIT_BASH_PATH",
    "CLAUDE_CODE_CERT_STORE",
    "CLAUDE_CODE_CLIENT_CERT",
    "CLAUDE_CODE_CLIENT_KEY",
    "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE",
    "CLAUDE_CODE_PROXY_RESOLVES_HOSTS",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
}
# Claude Code would take these from the user's settings, which it is told not to load. Nothing else is used of them.
_FROM_SETTINGS = {
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "NODE_EXTRA_CA_CERTS",
    "CLAUDE_CODE_CLIENT_CERT",
    "CLAUDE_CODE_CLIENT_KEY",
    "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE",
}

log = logging.getLogger(__name__)


class Renewal(StrEnum):
    WORKED = "worked"
    NOT_FOUND = "not-found"  # Claude Code's command
    FAILED = "failed"  # or took too long
    USELESS = "useless"  # Claude Code is content, but its sign-in is still expired: somebody else may have paid
    OFFLINE = "offline"  # so it was not tried
    LEFT = "left"  # nobody waits for it any more: the app ends, or may not open the credentials file now


_FAILED_TEXT = "Claude Code could not renew its sign-in; if this stays, run claude and type /login"
# Shown after "Backup unavailable: ".
MESSAGES = {
    Renewal.NOT_FOUND: "Claude Code's sign-in has expired, and its command was not found",
    Renewal.FAILED: _FAILED_TEXT,
    Renewal.USELESS: _FAILED_TEXT,
    Renewal.OFFLINE: "Offline or unreachable",  # as limits_api.py says it
}


def renew_sign_in(
    credentials: Path, stop: threading.Event, wanted: Callable[[], bool], limit_s: float = LIMIT_S
) -> Renewal:
    """Takes as long as Claude Code does. After ``stop`` that goes on, but nobody waits for it.

    The credentials file is only opened if it is still ``wanted`` afterwards.
    """
    program = find_program()
    if program is None:
        log.warning("Claude Code's sign-in was not renewed (command not found)")
        return Renewal.NOT_FOUND
    try:
        ended = _run(program, stop, limit_s)
    except OSError as e:
        ended = type(e).__name__
    if stop.is_set() or not wanted():
        return Renewal.LEFT
    # Only the file counts: Claude Code can renew its sign-in and then fail to answer, or the other way round.
    if _signed_in(credentials):
        log.info("Claude Code renewed its sign-in")
        return Renewal.WORKED
    log.warning("Claude Code's sign-in was not renewed (%s)", f"exit code {ended}" if isinstance(ended, int) else ended)
    return Renewal.USELESS if ended == 0 else Renewal.FAILED


def stamp(credentials: Path) -> str:
    """Changes when the file does, which is not opened for it. Empty if there is none."""
    try:
        found = credentials.stat()
    except OSError:
        return ""
    return f"{found.st_mtime_ns} {found.st_size}"


def last_try() -> tuple[datetime | None, str]:
    """When it was tried last, also before this start of the app, and the ``stamp`` of the file if that was useless.

    None and empty if that is not known.
    """
    try:
        time_, _, useless = _last_try_path().read_text(encoding="ascii").partition("\n")
        at = datetime.fromisoformat(time_)
    except OSError, ValueError:
        return None, ""
    return (at, useless.strip()) if at.utcoffset() is not None else (None, "")


def save_last_try(at: datetime | None, useless: str = "") -> None:
    """None: as if it had never been tried."""
    try:
        if at is None:
            _last_try_path().unlink(missing_ok=True)
        else:
            _last_try_path().write_text(f"{at.isoformat()}\n{useless}", encoding="ascii")
    except OSError as e:
        log.warning("Could not save when Claude Code's sign-in was renewed (%s)", type(e).__name__)


def _last_try_path() -> Path:
    return paths.data_dir() / "claude-renewal.txt"


def find_program() -> Path | None:
    """Claude Code's command: ``claude.exe``, or ``claude.cmd`` if npm installed it.

    ``shutil.which`` would look in the current folder first, where anybody could have put one.
    """
    folders = [Path(name.strip('"')) for name in os.environ.get("PATH", "").split(os.pathsep)]
    names = [folder / f"claude{suffix}" for folder in folders if folder.is_absolute() for suffix in (".exe", ".cmd")]
    # cmd.exe replaces what is between two % even within quotes, so it could run something else.
    candidates = [path for path in names if path.suffix == ".exe" or "%" not in str(path)]
    candidates.append(Path.home() / ".local" / "bin" / "claude.exe")
    return next((path for path in candidates if path.is_file()), None)


def environment(empty: Path) -> dict[str, str]:
    """This app's, without what would make Claude Code use another sign-in than its own. ``empty`` is a folder."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _KEPT or not k.upper().startswith(_PREFIXES)}
    if folder := env.get("CLAUDE_CONFIG_DIR"):  # it runs in another folder
        env["CLAUDE_CONFIG_DIR"] = str(Path(folder).absolute())
    env |= _network_settings()
    env["DISABLE_AUTOUPDATER"] = "1"  # an update could be cut off at the time limit
    # Where profiles of `ant auth login` are. With an expired sign-in Claude Code could use one, at its owner's cost.
    env["ANTHROPIC_CONFIG_DIR"] = str(empty)
    return env


def _network_settings() -> dict[str, str]:
    """How Claude Code reaches the network, from its settings.json. Never logged, as it can hold passwords."""
    try:
        env = json.loads(claude_paths.settings_path().read_bytes().decode("utf-8-sig"))["env"]
        found = {name.upper(): value for name, value in env.items()}
    except OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError:
        return {}
    return {k: v for k, v in found.items() if k in _FROM_SETTINGS and isinstance(v, str) and "\0" not in v}


def command_line(program: Path) -> str:
    """For ``claude.cmd`` with the path always in quotes: ``subprocess`` leaves them out where there is no space, and
    then cmd.exe ends the path at an & or a bracket.
    """
    arguments = subprocess.list2cmdline(ARGUMENTS)
    if program.suffix != ".cmd":
        return f'"{program}" {arguments}'
    # /d: no commands from the registry first; /v:off: ! stays as it is; /s: only the outer quotes are taken away.
    return f'"{_system_folder() / "cmd.exe"}" /d /v:off /s /c ""{program}" {arguments}"'


def _system_folder() -> Path:
    buffer = ctypes.create_unicode_buffer(260)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GetSystemDirectoryW(buffer, len(buffer)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buffer.value)


def _run(program: Path, stop: threading.Event, limit_s: float) -> int | str:
    """Its exit code, or how else it ended. Only at the time limit is it ended, with all it started. Raises ``OSError``.

    Claude Code may be saving a new sign-in at any moment, and the old one is worth nothing by then. So it goes on when
    this app ends, however that happens, and what it leaves running when it is done goes on too.
    """
    # Always the same empty folder, as Claude Code can remember in which ones it ran.
    folder = paths.data_dir() / "renew"
    folder.mkdir(exist_ok=True)
    try:
        with Job() as job:
            process = job.start(
                command_line(program),
                subprocess.CREATE_NO_WINDOW,
                cwd=folder,
                env=environment(folder),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            spent, before = 0.0, time.monotonic()
            while process.poll() is None:
                if stop.wait(_LOOK_S):
                    return "left running"
                now = time.monotonic()
                spent, before = spent + min(now - before, _MOST_S), now
                if spent >= limit_s:
                    job.end()
                    process.wait()
                    return "timed out"
            return process.returncode
    finally:
        with contextlib.suppress(OSError):  # still in use; then the next time uses it again
            folder.rmdir()


def _signed_in(credentials: Path) -> bool:
    from sys_stat_widgets.claude import limits_api  # brings Python's encryption along

    try:
        limits_api.read_token(credentials, datetime.now(UTC))
    except limits_api.BackupError:
        return False
    return True
