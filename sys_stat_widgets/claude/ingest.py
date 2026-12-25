"""Read Claude Code's session logs and ``stats-cache.json`` into the store.

Only ids, timestamps, model names and token counts are read out of a log; message text is never
kept or logged.
"""

import json
import logging
import os
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import BinaryIO

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import MessageUsage
from sys_stat_widgets.claude.paths import long_path

log = logging.getLogger(__name__)

# Anything larger is garbage, and near 2**63 it would not fit in SQLite.
_MAX_TOKENS = 10**15


def _count(value: object) -> int | None:
    """``value`` if it is a usable token count, else None."""
    return value if type(value) is int and 0 <= value <= _MAX_TOKENS else None


def _cache_write_1h(usage: dict[str, object], cache_write: int) -> int | None:
    """The part of the cache writes kept for an hour, or None if the log doesn't say."""
    detail = usage.get("cache_creation")
    tokens = _count(detail.get("ephemeral_1h_input_tokens")) if isinstance(detail, dict) else None
    return None if tokens is None else min(tokens, cache_write)


def _text(value: object) -> str | None:
    """``value`` if it is a non-empty string, else None."""
    return _storable(value) if isinstance(value, str) and value else None


def _storable(text: str) -> str:
    """Without lone surrogates, half of a character each: JSON and Windows' file names can hold them, SQLite can't."""
    return text.encode("utf-8", "backslashreplace").decode()


def _timestamp(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp with an offset or "Z" into UTC."""
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value)
        return None if ts.utcoffset() is None else ts.astimezone(UTC)
    except ValueError, OverflowError:
        return None


def parse_line(line: str, project: str) -> MessageUsage | None:
    """The token usage in one log line, or None if the line is not a usable assistant message."""
    try:
        record = json.loads(line)
    except ValueError, RecursionError:
        return None
    if not isinstance(record, dict) or record.get("type") != "assistant":
        return None
    message = record.get("message")
    if not isinstance(message, dict):
        return None
    usage = message.get("usage")
    message_id = _text(message.get("id"))
    request_id = _text(record.get("requestId"))
    model = _text(message.get("model"))
    ts = _timestamp(record.get("timestamp"))
    if not isinstance(usage, dict) or not (message_id and request_id and model and ts) or model.startswith("<"):
        return None
    cache_write = _count(usage.get("cache_creation_input_tokens")) or 0
    speed = _text(usage.get("speed"))
    return MessageUsage(
        message_id=message_id,
        request_id=request_id,
        ts=ts,
        model=model,
        project=project,
        input_tokens=_count(usage.get("input_tokens")) or 0,
        output_tokens=_count(usage.get("output_tokens")) or 0,
        cache_read_tokens=_count(usage.get("cache_read_input_tokens")) or 0,
        cache_write_tokens=cache_write,
        cache_write_1h_tokens=_cache_write_1h(usage, cache_write),
        fast=None if speed is None else speed == "fast",
    )


def _resume_offset(f: BinaryIO, size: int, state: store.IngestState | None) -> int:
    """Where to continue reading: the stored offset, or 0 if the file has been replaced.

    A replaced file either shrank or no longer has a line ending just before the offset. Reading
    lines again is safe because messages are upserted by id.
    """
    if state is None or state.offset <= 0 or size < state.size:
        return 0
    f.seek(state.offset - 1)
    return state.offset if f.read(1) == b"\n" else 0


def ingest_file(conn: sqlite3.Connection, path: Path, project: str) -> int:
    """Read the complete lines added to one log since the last call. Returns the number of messages saved.

    Raises OSError if the file cannot be read.
    """
    whole = os.path.abspath(path).removeprefix("\\\\?\\")
    key, project = _storable(whole), _storable(project)
    full = long_path(Path(whole))
    info = os.stat(full)
    state = store.get_ingest_state(conn, key)
    if state is not None and (state.size, state.mtime) == (info.st_size, info.st_mtime):
        return 0
    with open(full, "rb") as f:
        offset = _resume_offset(f, info.st_size, state)
        f.seek(offset)
        chunk = f.read()
    # A partial last line is left for the next scan.
    complete = chunk[: chunk.rfind(b"\n") + 1]

    messages: dict[tuple[str, str], MessageUsage] = {}
    for raw in complete.split(b"\n"):
        try:
            message = parse_line(raw.decode("utf-8"), project)
        except UnicodeDecodeError:
            continue
        if message is not None:
            messages[message.message_id, message.request_id] = message

    if messages:
        store.upsert_messages(conn, messages.values())
    # Saved after the messages, so an interrupted run reads these lines again.
    store.set_ingest_state(conn, store.IngestState(key, info.st_size, info.st_mtime, offset + len(complete)))
    return len(messages)


def _warn_unreadable(error: OSError) -> None:
    log.warning("Cannot read session log: %s", error)


# What one file can be at fault for. Anything else, such as a database that is locked, concerns them all.
_FAULTS_OF_A_FILE = (ValueError, OverflowError, sqlite3.DataError, sqlite3.IntegrityError, sqlite3.InterfaceError)


def ingest_all(conn: sqlite3.Connection, projects_dir: Path) -> int:
    """Ingest every ``*.jsonl`` under ``projects_dir``. Returns the number of messages saved."""
    base = projects_dir.absolute()
    top = long_path(base)
    if not os.path.isdir(top):
        return 0
    saved = 0
    for folder, _, names in os.walk(top, onerror=_warn_unreadable):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            relative = Path(os.path.relpath(os.path.join(folder, name), top))
            try:
                saved += ingest_file(conn, base / relative, relative.parts[0])
            except OSError as error:
                _warn_unreadable(error)
            except _FAULTS_OF_A_FILE as error:
                log.warning("Skipped a session log (%s)", type(error).__name__)  # not its text, which could quote it
    return saved


def load_backfill(conn: sqlite3.Connection, stats_cache: Path) -> int:
    """Load daily per-model totals from ``stats-cache.json``. Returns the number of (day, model) rows.

    Rows are upserted, never deleted: days the file no longer lists keep their stored totals. A missing or
    unusable file leaves the rows already stored.
    """
    try:
        with open(long_path(stats_cache), "rb") as f:
            entries = json.loads(f.read().decode("utf-8"))["dailyModelTokens"]
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, RecursionError, KeyError, TypeError) as error:
        log.warning("Cannot load %s: %s", stats_cache.name, type(error).__name__)
        return 0

    rows: dict[tuple[date, str], int] = {}
    for entry in entries if isinstance(entries, list) else []:
        try:
            day = date.fromisoformat(entry["date"])
            by_model = entry["tokensByModel"].items()
        except ValueError, KeyError, TypeError, AttributeError:
            continue
        for model, value in by_model:
            tokens = _count(value)
            if model and tokens is not None:
                rows[day, _storable(model)] = tokens

    if rows:
        store.upsert_backfill(conn, rows)
    return len(rows)
