"""New versions: asks GitHub for the latest release, and runs that release's own installer. No Qt.

Nothing is asked before the user clicks, and what is sent holds nothing about the user or this PC. The log gets the kind
of a failure or its number, never an address.
"""

import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import override

from sys_stat_widgets import paths
from sys_stat_widgets.version import __version__

log = logging.getLogger(__name__)

LATEST = "https://api.github.com/repos/bmanc2000/sys-stat-widgets/releases/latest"
DOWNLOADS = "https://github.com/bmanc2000/sys-stat-widgets/releases/download"
INSTALLER = "install.ps1"
_REQUEST_S = 15  # without an answer
_WHOLE_S = 60
_LARGEST_ANSWER = 2 * 1024 * 1024
_LARGEST_INSTALLER = 1024 * 1024
_NUMBER = r"[0-9]{1,6}"
_TAG = re.compile(rf"v({_NUMBER}\.{_NUMBER}\.{_NUMBER})")
_VERSION = re.compile(rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})(-.+)?")
_DIGEST = re.compile(r"sha256:([0-9a-f]{64})")
_NOT_UNDERSTOOD = "GitHub's answer was not understood. Try again later."
# The installer's own exit code decides whether the window stays. It needs a PowerShell of its own, as its "exit" would
# end this one. This one always ends with 0: Windows Terminal keeps a window open after anything else.
_RUN = (
    "& (Join-Path $PSHOME 'powershell.exe') -NoProfile -ExecutionPolicy Bypass "
    "-File (Join-Path ([Environment]::CurrentDirectory) '{script}'); "
    "if ($LASTEXITCODE -ne 0) {{ Write-Host 'The update did not finish. Press Enter to close'; $null = Read-Host }}; "
    "exit 0"
)


class UpdateError(Exception):
    """Something the user can be told, in ``str()``."""


class UpdateState(StrEnum):
    IDLE = "idle"  # nothing was asked yet
    CHECKING = "checking"
    UP_TO_DATE = "up to date"
    AVAILABLE = "available"
    UPDATING = "updating"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class UpdateStatus:
    """What is known about a new version, as the settings window shows it."""

    state: UpdateState = UpdateState.IDLE
    version: str = ""  # the one that is available
    problem: str = ""
    installed: bool = True  # rather than run from a source folder, which can't be updated from here


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    digest: str  # SHA-256 of its installer, or empty if GitHub does not say


def is_newer(version: str, than: str = __version__) -> bool:
    """1.0.4-dev0 is older than 1.0.4 and newer than 1.0.3."""
    return _order(version) > _order(than)


def _order(version: str) -> tuple[int, int, int, bool]:
    found = _VERSION.fullmatch(version)
    if found is None:
        raise ValueError("not a version")
    major, minor, patch, before = found.groups()
    return int(major), int(minor), int(patch), before is None


def is_installed(prefix: str = sys.prefix) -> bool:
    """Whether uv installed this sys-stat-widgets as a tool, which is what the installer does."""
    return (Path(prefix) / "uv-receipt.toml").is_file()


# --- requests ---------------------------------------------------------------------------------


def fetch(address: str, most: int) -> bytes:
    """What is at the address, if it has no more than ``most`` bytes. Raises ``UpdateError``."""
    # Imported when needed, as in google.py.
    import http.client
    import urllib.error
    import urllib.request

    class OnlySecure(urllib.request.HTTPRedirectHandler):
        """GitHub sends downloads on to another server."""

        @override
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not newurl.lower().startswith("https://"):
                log.warning("GitHub redirected to an address without https")
                raise UpdateError(_NOT_UNDERSTOOD)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    until = time.monotonic() + _WHOLE_S
    request = urllib.request.Request(address, headers={"User-Agent": "sys-stat-widgets"})
    try:
        with urllib.request.build_opener(OnlySecure).open(request, timeout=_REQUEST_S) as answer:
            parts, size = [], 0
            while part := answer.read1(65536):
                size += len(part)
                if size > most:
                    log.warning("GitHub's answer is too large")
                    raise UpdateError(_NOT_UNDERSTOOD)
                if time.monotonic() > until:
                    raise TimeoutError
                parts.append(part)
            if answer.length:  # it ended before all of it had come
                raise ConnectionError
    except urllib.error.HTTPError as e:
        e.close()
        log.info("GitHub answered with %d", e.code)
        raise UpdateError(_refusal(e.code)) from None
    except (OSError, http.client.HTTPException) as e:  # URLError and timeouts are among them
        log.info("GitHub can't be reached (%s)", type(getattr(e, "reason", e)).__name__)
        raise UpdateError("GitHub can't be reached now. Check the connection, or a proxy, and try again.") from None
    return b"".join(parts)


def _refusal(status: int) -> str:
    if status in (403, 429):
        return "GitHub gets too many requests from your network now. Try again in an hour."
    if status == 404:
        return "GitHub has no release of sys-stat-widgets now."
    return f"GitHub answered with an error ({status}). Try again later."


def latest() -> Release:
    """The latest release. Raises ``UpdateError``."""
    try:
        content = json.loads(fetch(LATEST, _LARGEST_ANSWER))
        tag = _TAG.fullmatch(content["tag_name"])
        digests = [asset.get("digest") for asset in content["assets"] if asset["name"] == INSTALLER]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        log.warning("GitHub's answer is not a release (%s)", type(e).__name__)
        raise UpdateError(_NOT_UNDERSTOOD) from None
    if tag is None:
        log.warning("The latest release has a tag of an unknown form")
        raise UpdateError(_NOT_UNDERSTOOD)
    digest = _DIGEST.fullmatch(digests[0]) if len(digests) == 1 and isinstance(digests[0], str) else None
    return Release(tag[1], digest[1] if digest else "")


# --- the installer ----------------------------------------------------------------------------


def download(release: Release) -> Path:
    """Keep the installer of this release, if it is the one GitHub describes. Raises ``UpdateError``."""
    import hashlib  # not needed at startup

    if not release.digest:
        log.warning("GitHub gives no digest of the installer")
        raise UpdateError("The installer can't be verified, so it was not run. Try again later.")
    content = fetch(f"{DOWNLOADS}/v{release.version}/{INSTALLER}", _LARGEST_INSTALLER)
    if hashlib.sha256(content).hexdigest() != release.digest:
        log.warning("The installer is not the one that GitHub describes")
        raise UpdateError("The installer is not the one GitHub describes, so it was not run. Try again later.")
    folder = paths.update_dir()
    script = folder / f"install-{release.version}.ps1"
    try:
        folder.mkdir(exist_ok=True)
        for old in _kept_installers():
            old.unlink(missing_ok=True)
        script.write_bytes(content)
    except OSError as e:
        log.warning("The installer can't be saved (%s)", type(e).__name__)
        raise UpdateError("The installer could not be saved. Try again.") from None
    return script


def remove_old() -> None:
    """Delete installers of this version and older ones. That of a newer one failed; its window says how to run it."""
    for script in _kept_installers():
        with contextlib.suppress(OSError, ValueError):
            if not is_newer(script.stem.removeprefix("install-")):
                script.unlink()
    with contextlib.suppress(OSError):
        paths.update_dir().rmdir()


def _kept_installers() -> list[Path]:
    return list(paths.update_dir().glob("install-*.ps1"))


def command(script: Path) -> list[str]:
    """Runs the installer. To be started in the folder above the script's.

    So no path has to be quoted for PowerShell, whatever the user is called: it finds out the folder by itself, and the
    rest is made of known letters.
    """
    windows = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    powershell = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    run = _RUN.format(script=rf"{script.parent.name}\{script.name}")
    return [str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", run]


def start(script: Path) -> subprocess.Popen:
    """Run the installer in a window of its own, which outlives this app. Raises ``OSError``.

    uv's launcher has the app in a job that ends with it, but lets the app's own children out of that job
    (``JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK``), so nothing has to be asked for here.
    """
    # Windows PowerShell can't use the modules of a PowerShell 7 that this was started from.
    env = {name: value for name, value in os.environ.items() if name.upper() != "PSMODULEPATH"}
    for name, value in env.items():
        if name.upper() == "SYS_STAT_WIDGETS_HOME" and value:  # the installer runs in another folder
            env[name] = str(Path(value).absolute())
    flags = subprocess.CREATE_NEW_CONSOLE
    return subprocess.Popen(command(script), cwd=script.parent.parent, env=env, creationflags=flags, close_fds=True)
