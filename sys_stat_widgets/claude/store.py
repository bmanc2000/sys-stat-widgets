"""The SQLite store of what is read about Claude: connection setup, migrations and every SQL statement.

The file and its schema are those of claude-usage, and both apps may write to it at the same time.

Timestamps are stored as UTC ISO-8601 text. Connections are in autocommit mode; each write
function wraps its statements in one ``BEGIN IMMEDIATE`` transaction.
"""

import logging
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import pairwise
from typing import TYPE_CHECKING

from sys_stat_widgets.claude import paths
from sys_stat_widgets.claude.models import LimitSnapshot, MessageUsage
from sys_stat_widgets.claude.pricing import LONG_PROMPT_TOKENS

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

# MIGRATIONS[n] takes the file from user_version n to n + 1. Statements are split on ";".
MIGRATIONS = [
    """
    CREATE TABLE limit_snapshot (
      id INTEGER PRIMARY KEY,
      captured_at TEXT NOT NULL,
      source TEXT NOT NULL,
      window TEXT NOT NULL,
      used_pct REAL NOT NULL,
      resets_at TEXT
    );
    CREATE INDEX limit_snapshot_window_time ON limit_snapshot(window, captured_at);
    CREATE TABLE message_usage (
      message_id TEXT NOT NULL,
      request_id TEXT NOT NULL,
      ts TEXT NOT NULL,
      model TEXT NOT NULL,
      project TEXT NOT NULL,
      input_tokens INTEGER, output_tokens INTEGER,
      cache_read_tokens INTEGER, cache_write_tokens INTEGER,
      PRIMARY KEY (message_id, request_id)
    );
    CREATE TABLE daily_backfill (
      day TEXT NOT NULL, model TEXT NOT NULL, tokens INTEGER NOT NULL,
      PRIMARY KEY (day, model)
    );
    CREATE TABLE ingest_file (
      path TEXT PRIMARY KEY, size INTEGER, mtime REAL, offset INTEGER
    );
    CREATE TABLE api_status (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      last_attempt TEXT, last_success TEXT, last_error TEXT
    )
    """,
    # Version 2: usage_by_day filters messages by time on every redraw.
    "CREATE INDEX message_usage_ts ON message_usage(ts)",
    # Version 3: what the cost depends on. Forgetting how far the logs were read makes ingestion read them
    # again and fill these in; messages whose logs are gone keep NULL. The index holds all that usage_by_day
    # reads, which makes it several times faster with a long history.
    """
    ALTER TABLE message_usage ADD COLUMN cache_write_1h_tokens INTEGER;
    ALTER TABLE message_usage ADD COLUMN fast INTEGER;
    DROP INDEX message_usage_ts;
    CREATE INDEX message_usage_ts ON message_usage(
      ts, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cache_write_1h_tokens, fast
    );
    DELETE FROM ingest_file
    """,
]
SCHEMA_VERSION = len(MIGRATIONS)  # claude-usage writes to the same file, so never beyond its own version, which is 3


STATUS_LINE = "statusline"  # the source of limits that can be old; the answers of Anthropic's endpoint never are
_LONGEST_WINDOW = timedelta(days=8)
_SAME_RESET = timedelta(minutes=5)  # the two sources round the time differently
_HIGHEST = "used_pct DESC, captured_at DESC"


log = logging.getLogger(__name__)


class NewerDatabaseError(Exception):
    """A later claude-usage has changed the database. It is only read then."""


# Grouped by everything the price depends on, so costs worked out from the sums are exact.
_USAGE_SQL = """
    SELECT model,
      COALESCE(input_tokens, 0) + COALESCE(cache_read_tokens, 0) + COALESCE(cache_write_tokens, 0) > ? AS long_prompt,
      COALESCE(fast, 0) AS is_fast,
      SUM(COALESCE(input_tokens, 0)), SUM(COALESCE(output_tokens, 0)),
      SUM(COALESCE(cache_read_tokens, 0)), SUM(COALESCE(cache_write_tokens, 0)),
      SUM(COALESCE(cache_write_1h_tokens, 0))
    FROM message_usage WHERE ts >= ? AND ts < ?
    GROUP BY model, long_prompt, is_fast
"""


@dataclass(frozen=True, slots=True)
class IngestState:
    """How far one session log has been read."""

    path: str
    size: int
    mtime: float
    offset: int


@dataclass(frozen=True, slots=True)
class ApiStatus:
    """Health of the backup source. Datetimes are tz-aware UTC."""

    last_attempt: datetime | None
    last_success: datetime | None
    last_error: str | None


@dataclass(frozen=True, slots=True)
class UsageRow:
    """The tokens of one day's messages that share a price."""

    model: str
    long_prompt: bool
    fast: bool
    input: int
    output: int
    cache_read: int
    cache_write: int
    cache_write_1h: int  # part of cache_write; 0 where the log didn't say

    @property
    def total(self) -> int:
        return self.input + self.output + self.cache_read + self.cache_write


@dataclass(frozen=True, slots=True)
class DayRows:
    """One local day: its messages, or tokens by model id from the backfill when it has none."""

    day: date
    messages: list[UsageRow]
    backfill: dict[str, int]


def connect(path: Path | None = None, busy_timeout_ms: int = 5000) -> sqlite3.Connection:
    """Open the database, creating or migrating it as needed. One that is newer is left as it is."""
    conn = sqlite3.connect(path or paths.db_path(), timeout=busy_timeout_ms / 1000, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        # 16 MB, used only as needed. With the default 2 MB, adding up 90 days reads the same pages repeatedly.
        conn.execute("PRAGMA cache_size = -16000")
        if not is_newer(conn):
            _enable_wal(conn, busy_timeout_ms)
            _migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def is_damage(error: sqlite3.DatabaseError) -> bool:
    """Whether the file is damaged, or no database at all."""
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def set_aside(path: Path) -> bool:
    """Give a damaged database another name, so that a new one can take its place.

    True also if it is in order, as another thread was faster. False if it can't be done now, such as while the status
    line has it open.
    """
    try:
        with closing(connect(path)) as conn:
            if conn.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok":
                return True
    except sqlite3.DatabaseError as e:
        if not is_damage(e):
            return False
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"  # noqa: DTZ005 - local time, for the user to recognize
    kept = path.with_name(f"{path.stem}.damaged-{stamp}{path.suffix}")
    try:
        path.rename(kept)
        for end in ("-wal", "-shm"):
            beside = path.with_name(path.name + end)
            if beside.exists():
                beside.rename(kept.with_name(kept.name + end))
    except OSError as e:
        log.warning("The damaged %s could not be put aside (%s)", path.name, type(e).__name__)
        return False
    log.warning("%s was damaged. It is kept as %s, and a new one is made from Claude Code's logs", path.name, kept)
    return True


def _enable_wal(conn: sqlite3.Connection, busy_timeout_ms: int) -> None:
    # Switching a new file to WAL fails at once, ignoring the busy timeout, if another connection
    # is doing the same (the app and the status line can both be first). So retry here.
    deadline = time.monotonic() + busy_timeout_ms / 1000
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _user_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def is_newer(conn: sqlite3.Connection) -> bool:
    """Whether a later version of claude-usage made this file. Writing to it then raises ``NewerDatabaseError``."""
    return _user_version(conn) > SCHEMA_VERSION


def _migrate(conn: sqlite3.Connection) -> None:
    # Checked without a lock first, so opening an up-to-date file never waits on a writer.
    if _user_version(conn) >= SCHEMA_VERSION:
        return
    with _transaction(conn):
        # Read again under the lock: another process may have migrated in the meantime.
        for version in range(_user_version(conn), SCHEMA_VERSION):
            for statement in MIGRATIONS[version].split(";"):
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {version + 1}")


@contextmanager
def _transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        if is_newer(conn):  # asked under the lock, as claude-usage can be updated at any moment
            raise NewerDatabaseError
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _to_text(dt: datetime) -> str:
    if dt.utcoffset() is None:
        raise ValueError(f"naive datetime not allowed: {dt!r}")
    return dt.astimezone(UTC).isoformat()


def _from_text(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def save_limit_snapshots(conn: sqlite3.Connection, snaps: list[LimitSnapshot], dedupe_s: int = 60) -> int:
    """Insert snapshots, skipping repeats of the latest row for the same window and source.

    A repeat has equal ``used_pct`` and ``resets_at`` and follows that row by less than ``dedupe_s``
    seconds. What the status line says of an earlier state is skipped too, see ``_is_older``. Returns the number of
    rows written.
    """
    written = 0
    with _transaction(conn):
        for s in snaps:
            captured = _to_text(s.captured_at)
            resets = None if s.resets_at is None else _to_text(s.resets_at)
            if s.source == STATUS_LINE and _is_older(s, _latest_limit(conn, s.window)):
                continue
            last = conn.execute(
                "SELECT captured_at, used_pct, resets_at, source FROM limit_snapshot"
                # An answer is a repeat only if the status line has said nothing since.
                " WHERE window = ? AND source IN (?, ?) ORDER BY captured_at DESC, id DESC LIMIT 1",
                (s.window, s.source, STATUS_LINE),
            ).fetchone()
            if (
                last is not None
                and last["source"] == s.source
                and last["used_pct"] == s.used_pct
                and last["resets_at"] == resets
                and s.captured_at - datetime.fromisoformat(last["captured_at"]) < timedelta(seconds=dedupe_s)
            ):
                continue
            conn.execute(
                "INSERT INTO limit_snapshot (captured_at, source, window, used_pct, resets_at) VALUES (?, ?, ?, ?, ?)",
                (captured, s.source, s.window, s.used_pct, resets),
            )
            written += 1
    return written


def latest_limits(conn: sqlite3.Connection) -> dict[str, LimitSnapshot]:
    """The current state of each window, whichever source it came from.

    A session of Claude Code that nobody uses passes the limits it knew last each time it draws its status line, and
    claude-usage saves those too. So the newest snapshot is not always the current one, see ``_is_older``.
    """
    windows = [r[0] for r in conn.execute("SELECT DISTINCT window FROM limit_snapshot")]
    return {window: found for window in windows if (found := _latest_limit(conn, window)) is not None}


def _latest_limit(conn: sqlite3.Connection, window: str) -> LimitSnapshot | None:
    def first(where: str, order: str, *values: str) -> LimitSnapshot | None:
        r = conn.execute(
            f"SELECT * FROM limit_snapshot WHERE window = ? AND {where} ORDER BY {order}, id DESC LIMIT 1",
            (window, *values),
        ).fetchone()
        if r is None:
            return None
        return LimitSnapshot(
            window, r["used_pct"], _from_text(r["resets_at"]), _from_text(r["captured_at"]), r["source"]
        )

    answer = first("source <> ?", "captured_at DESC", STATUS_LINE)
    told = first("source = ?", "captured_at DESC", STATUS_LINE)
    if told is None or (answer is not None and answer.captured_at >= told.captured_at):
        return answer
    since = told.captured_at - _LONGEST_WINDOW  # what is older says nothing about the window of now
    if answer is not None:
        since = max(since, answer.captured_at)
    of_line = "source = ? AND captured_at > ?"
    values = STATUS_LINE, _to_text(since)
    # Of the window that ends last, the highest use; it only goes up until the window starts again.
    best = first(f"{of_line} AND resets_at > captured_at", "resets_at DESC", *values)
    if best is not None:
        begin = _to_text(best.resets_at - _SAME_RESET)
        best = first(f"{of_line} AND resets_at > captured_at AND resets_at >= ?", _HIGHEST, *values, begin)
    undated = first(f"{of_line} AND resets_at IS NULL", "captured_at DESC", *values)
    for snap in (best, undated):
        if (
            snap is not None
            and not _is_older(snap, answer)
            and (answer is None or snap.captured_at > answer.captured_at)
        ):
            answer = snap
    return answer


def _is_older(told: LimitSnapshot, known: LimitSnapshot | None) -> bool:
    """Whether the status line tells of an earlier state than the one that is known: its window has ended, or ends
    before the known one, or is the same one with less use.
    """
    if told.resets_at is not None and told.resets_at <= told.captured_at:
        return True
    if known is None or known.resets_at is None:
        return False
    if told.resets_at is None:
        return known.resets_at > told.captured_at and told.used_pct < known.used_pct
    later = told.resets_at - known.resets_at
    return later < -_SAME_RESET or (later <= _SAME_RESET and told.used_pct < known.used_pct)


def latest_capture(conn: sqlite3.Connection, source: str) -> datetime | None:
    """When ``source`` last had a snapshot saved."""
    row = conn.execute("SELECT MAX(captured_at) FROM limit_snapshot WHERE source = ?", (source,)).fetchone()
    return _from_text(row[0])


def upsert_messages(conn: sqlite3.Connection, rows: Iterable[MessageUsage]) -> int:
    """Insert or replace messages by ``(message_id, request_id)``. Returns the number of rows processed."""
    # Built before the transaction so the write lock is not held while the caller parses logs.
    values = [
        (
            m.message_id,
            m.request_id,
            _to_text(m.ts),
            m.model,
            m.project,
            m.input_tokens,
            m.output_tokens,
            m.cache_read_tokens,
            m.cache_write_tokens,
            m.cache_write_1h_tokens,
            m.fast,
        )
        for m in rows
    ]
    with _transaction(conn):
        conn.executemany(
            "INSERT OR REPLACE INTO message_usage (message_id, request_id, ts, model, project, input_tokens,"
            " output_tokens, cache_read_tokens, cache_write_tokens, cache_write_1h_tokens, fast)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            values,
        )
    return len(values)


def get_ingest_state(conn: sqlite3.Connection, path: str) -> IngestState | None:
    row = conn.execute("SELECT path, size, mtime, offset FROM ingest_file WHERE path = ?", (path,)).fetchone()
    return None if row is None else IngestState(*row)


def set_ingest_state(conn: sqlite3.Connection, st: IngestState) -> None:
    with _transaction(conn):
        conn.execute("INSERT OR REPLACE INTO ingest_file VALUES (?, ?, ?, ?)", (st.path, st.size, st.mtime, st.offset))


def upsert_backfill(conn: sqlite3.Connection, rows: dict[tuple[date, str], int]) -> None:
    """Insert or replace backfill rows. Keys are ``(day, model id)``.

    Rows missing from ``rows`` are kept: ``stats-cache.json`` drops old days, and their history must stay.
    """
    with _transaction(conn):
        conn.executemany(
            "INSERT OR REPLACE INTO daily_backfill VALUES (?, ?, ?)",
            [(day.isoformat(), model, tokens) for (day, model), tokens in rows.items()],
        )


def usage_by_day(conn: sqlite3.Connection, start: date, end: date, tz: tzinfo | None = None) -> list[DayRows]:
    """One entry per local day from ``start`` to ``end`` inclusive, added up by what decides the price.

    ``tz`` defaults to the zone the PC is in now. Days with no messages fall back to backfill.
    """
    from_backfill: dict[date, dict[str, int]] = {}
    for r in conn.execute(
        "SELECT day, model, tokens FROM daily_backfill WHERE day BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ):
        from_backfill.setdefault(date.fromisoformat(r["day"]), {})[r["model"]] = r["tokens"]

    # Adding up in SQL between the UTC times of local midnights keeps this fast, and right in every time zone.
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    from sys_stat_widgets.win32.localtime import midnight  # the status line, which has to be fast, does without ctypes

    midnights = [_to_text(midnight(day, tz)) for day in (*days, end + timedelta(days=1))]
    result = []
    for day, (lower, upper) in zip(days, pairwise(midnights), strict=True):
        rows = _usage_rows(conn, lower, upper)
        result.append(DayRows(day, rows, {} if rows else from_backfill.get(day, {})))
    return result


def usage_between(conn: sqlite3.Connection, start: datetime, end: datetime) -> list[UsageRow]:
    """The messages from ``start`` until just before ``end``, added up by what decides the price."""
    return _usage_rows(conn, _to_text(start), _to_text(end))


def _usage_rows(conn: sqlite3.Connection, lower: str, upper: str) -> list[UsageRow]:
    return [
        UsageRow(r[0], bool(r[1]), bool(r[2]), *r[3:])
        for r in conn.execute(_USAGE_SQL, (LONG_PROMPT_TOKENS, lower, upper))
    ]


def record_api_status(conn: sqlite3.Connection, at: datetime, error: str | None) -> None:
    """Record one backup-source attempt. ``error`` None means success; a failure keeps ``last_success``."""
    attempt = _to_text(at)
    with _transaction(conn):
        conn.execute(
            "INSERT INTO api_status (id, last_attempt, last_success, last_error) VALUES (1, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET last_attempt = excluded.last_attempt,"
            " last_success = COALESCE(excluded.last_success, last_success), last_error = excluded.last_error",
            (attempt, attempt if error is None else None, error),
        )


def get_api_status(conn: sqlite3.Connection) -> ApiStatus:
    row = conn.execute("SELECT last_attempt, last_success, last_error FROM api_status WHERE id = 1").fetchone()
    if row is None:
        return ApiStatus(None, None, None)
    return ApiStatus(_from_text(row["last_attempt"]), _from_text(row["last_success"]), row["last_error"])
