"""The status line: format the line Claude Code shows and save the plan limits it passes in.

Runs on every status line refresh, so only light imports belong here (no Qt). The input is
whatever arrives on stdin; every field is treated as optional and possibly malformed.
"""

import json
import logging
import math
from contextlib import closing
from datetime import UTC, datetime
from typing import TYPE_CHECKING, TextIO

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import LimitSnapshot
from sys_stat_widgets.log import configure_logging

if TYPE_CHECKING:
    from pathlib import Path

_BAR_BLOCKS = 10

log = logging.getLogger(__name__)


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _number(value: object) -> float | None:
    """``value`` as a finite float, or None if it is not a usable JSON number."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def format_line(data: dict) -> str:
    """``{model} {context bar} {pct}%``, plus `` · 5h {n}%`` when the five-hour window is given."""
    name = _object(data.get("model")).get("display_name")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    used = _number(_object(data.get("context_window")).get("used_percentage"))
    pct = 0 if used is None else min(max(math.floor(used), 0), 100)
    filled = pct // _BAR_BLOCKS
    line = f"{name or 'Claude'} {'█' * filled}{'░' * (_BAR_BLOCKS - filled)} {pct}%"

    five_hour = _number(_object(_object(data.get("rate_limits")).get("five_hour")).get("used_percentage"))
    if five_hour is not None:
        line += f" · 5h {round(five_hour)}%"
    return line


def _reset_time(value: object) -> datetime | None:
    seconds = _number(value)
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except OverflowError, OSError, ValueError:
        return None


def parse_rate_limits(data: dict, now: datetime) -> list[LimitSnapshot]:
    """One snapshot per window under ``rate_limits`` that has a numeric ``used_percentage``."""
    snaps = []
    for window, value in _object(data.get("rate_limits")).items():
        entry = _object(value)
        used = _number(entry.get("used_percentage"))
        if used is None:
            continue
        snaps.append(LimitSnapshot(window, used, _reset_time(entry.get("resets_at")), now, "statusline"))
    return snaps


def run(
    stdin_text: str,
    out: TextIO,
    db_path: Path | None = None,
    now: datetime | None = None,
    busy_timeout_ms: int = 200,
) -> None:
    """Print the status line, then save the limits. A failed save is logged, never raised."""
    try:
        data = _object(json.loads(stdin_text))
    except ValueError, RecursionError:
        data = {}
    out.write(format_line(data) + "\n")
    out.flush()

    try:
        configure_logging()
        snaps = parse_rate_limits(data, now or datetime.now(UTC))
        if snaps:
            with closing(store.connect(db_path, busy_timeout_ms)) as conn:
                store.save_limit_snapshots(conn, snaps)
    except store.NewerDatabaseError:
        pass  # said here each time, it would fill the log; the settings window says it
    except Exception:
        log.exception("Could not save the status line limits")
