"""How often each source is read, and when its numbers count as old. In seconds."""

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

LOOK_S = 30  # between looks at the database, where the status line leaves its numbers
READ_LOGS_S = 60
STALE_S = 900  # limits older than this are marked
FRESH_S = 600  # while the status line's numbers are younger, the backup is not asked
BACKUP_S = 300  # least time between two questions
BACKUP_MODELS_S = 900  # the same while only the limits per model need them

CORE_WINDOWS = ("five_hour", "seven_day")


def should_ask_backup(
    now: datetime,
    core_captures: Mapping[str, datetime | None],
    last_attempt: datetime | None,
    has_model_rows: bool,
) -> bool:
    """Whether the backup source is due.

    ``core_captures`` maps each always-shown window (``five_hour``, ``seven_day``) to its newest snapshot from any
    source, or None. The backup is due when any of them is missing or older than ``FRESH_S`` and ``BACKUP_S`` has passed
    since the last attempt, or when limits per model are shown and ``BACKUP_MODELS_S`` has passed.
    """
    stale = any(captured is None or (now - captured).total_seconds() > FRESH_S for captured in core_captures.values())
    since_try = math.inf if last_attempt is None else (now - last_attempt).total_seconds()
    return (stale and since_try >= BACKUP_S) or (has_model_rows and since_try >= BACKUP_MODELS_S)
