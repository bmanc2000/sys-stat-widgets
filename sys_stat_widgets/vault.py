"""Keeps something secret in a file that only this Windows user on this PC can read. No Qt."""

import contextlib
import json
from typing import TYPE_CHECKING

from sys_stat_widgets.config import retry
from sys_stat_widgets.win32 import protect

if TYPE_CHECKING:
    from pathlib import Path


def load(path: Path) -> object:
    """Raises ``OSError``, also for what another user kept, or ``ValueError`` if it is damaged."""
    return json.loads(protect.unprotect(retry(path.read_bytes)))


def save(path: Path, content: object) -> None:
    """In one step. Raises ``OSError``."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(protect.protect(json.dumps(content).encode()))
        temporary.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise
