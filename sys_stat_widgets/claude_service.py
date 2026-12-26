"""Keeps what is known about Claude current: reads logs and limits on worker threads and describes what to draw.

One for the whole app. It works only while a Claude gadget can be seen; the rest of the time nothing is read or asked.
Each kind of job runs one at a time, on a thread and a database connection of its own. A job that fails is logged and
never stops the timer.
"""

import contextlib
import logging
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from sys_stat_widgets.claude import ingest, pace, paths, setup, store
from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.claude.view import (
    REFRESH_FAILED_TEXT,
    ClaudeView,
    LastPoll,
    assign_colors,
    build_view,
    current_limits,
    empty_view,
)
from sys_stat_widgets.config import Config

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sys_stat_widgets.claude.models import LimitSnapshot

    type Ask = Callable[[sqlite3.Connection, Path, datetime], list[LimitSnapshot]]

LOOK, READ_LOGS, ASK = "look", "read the logs", "ask the backup source"
_FAILURES_SHOWN = 3  # looks that failed in a row before the gadgets say so
_LAST_JOBS_S = 2  # when sys-stat-widgets ends; what is not saved by then is read again the next time

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Seen:
    """What a look at the database found."""

    view: ClaudeView
    newer: bool  # the database is of a later claude-usage
    ask: bool  # the backup source is due


def ask_anthropic(conn: sqlite3.Connection, credentials: Path, now: datetime) -> list[LimitSnapshot]:
    from sys_stat_widgets.claude import limits_api  # brings Python's encryption along

    return limits_api.poll(conn, credentials, now)


class ClaudeService(QObject):
    updated = Signal(object)  # a ClaudeView
    status_changed = Signal()
    _ended = Signal(str, bool, bool, object)  # kind of job, if it worked, if the database is damaged, and its result

    def __init__(
        self,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        ask: Ask = ask_anthropic,
        read_logs: Callable[[sqlite3.Connection, Path], object] = ingest.ingest_all,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._clock, self._ask, self._read_logs = clock, ask, read_logs
        self._config = Config()
        self.view: ClaudeView | None = None
        self._colors: dict[str, str] = {}  # of models, kept while the app runs. Only the thread of the UI uses it.
        self._jobs: dict[str, threading.Thread] = {}
        self._look_again = False  # something changed since the look that is under way began
        self._closed = False
        self._failures = 0  # of looks, in a row
        self._failed: set[str] = set()  # kinds of jobs that failed last time
        self._newer = False
        self._damaged: set[str] = set()  # kinds of jobs for which claude-usage's database was found to be damaged
        self._setting_aside = threading.Lock()
        self._problem = ""
        self._plan: str | None = None
        self._plan_wanted = True
        self._backfilled = False
        self._logs_started: datetime | None = None
        self._logs_read: datetime | None = None
        # Kept here too, because an attempt that fails on the database is never recorded there.
        self._asked: datetime | None = None
        self._last_poll: LastPoll | None = None  # the last that worked
        self._timer = QTimer(self)
        self._timer.setInterval(pace.LOOK_S * 1000)
        self._timer.timeout.connect(self._tick)
        self._ended.connect(self._job_ended, Qt.ConnectionType.QueuedConnection)

    @property
    def available(self) -> bool:
        """Whether Claude Code is or was used on this PC."""
        return paths.claude_dir().is_dir()

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def set_config(self, config: Config) -> None:
        before, self._config = self._config, config
        if self.view is not None:
            chosen = self._as_chosen(self.view)
            if chosen != self.view:  # at once, as the user has just clicked
                self.view = chosen
                self.updated.emit(chosen)
        limits = ("claude_warn", "claude_critical", "claude_backup_source")
        if any(getattr(before, name) != getattr(config, name) for name in limits):
            self._plan_wanted = True
            self._look()

    def start(self) -> None:
        if not self.running and not self._closed:
            self._plan_wanted = True
            self._timer.start()
            self._tick()

    def stop(self) -> None:
        """Jobs that have begun go on, but nothing follows from them until the next start."""
        self._timer.stop()

    def refresh(self) -> None:
        """Read and ask now. Returns at once; a view follows as each ends."""
        self._plan_wanted = True
        self._look()
        self._start_reading_logs()
        if self._config.claude_backup_source:
            self._start_asking()

    def close(self) -> None:
        self.stop()
        self._closed = True
        until = time.monotonic() + _LAST_JOBS_S
        for thread in tuple(self._jobs.values()):
            thread.join(max(until - time.monotonic(), 0))

    # --- Claude Code's status line ------------------------------------------------------------

    def status(self) -> ClaudeStatus:
        return ClaudeStatus(
            setup.line_state(),
            self._problem,
            shared=paths.db_path() != paths.own_db_path(),
            damaged=bool(self._damaged),
            newer=self._newer,
        )

    def connect_line(self) -> None:
        """As the user asks. The only thing, with the next one, that changes anything of Claude Code's."""
        self._line_changed(setup.add_line(), Line.OURS)

    def disconnect_line(self) -> None:
        self._line_changed(setup.remove_line(), Line.NONE)

    def _line_changed(self, state: Line, wanted: Line) -> None:
        self._problem = "" if state is wanted else setup.MESSAGES[state]
        self.status_changed.emit()

    # --- jobs ---------------------------------------------------------------------------------

    def _tick(self) -> None:
        self._look()
        if self._logs_started is None or _seconds(self._logs_started, self._clock()) >= pace.READ_LOGS_S:
            self._start_reading_logs()

    def _start(self, kind: str, job: Callable[[], object]) -> bool:
        """Run it on a thread, unless the last one of its kind is still at it."""
        if not self.running or kind in self._jobs or not self.available:
            return False

        def run() -> None:
            worked, damaged, result = False, False, None
            try:
                try:
                    result = job()
                except sqlite3.DatabaseError as e:
                    if not store.is_damage(e) or not self._begin_anew():
                        raise
                    result = job()
                worked = True
            except Exception as e:
                self._note_failure(kind, e)
                damaged = isinstance(e, sqlite3.DatabaseError) and store.is_damage(e)
            with contextlib.suppress(RuntimeError):  # sys-stat-widgets has ended meanwhile
                self._ended.emit(kind, worked, damaged, result)

        self._jobs[kind] = threading.Thread(target=run, name=f"claude: {kind}", daemon=True)
        self._jobs[kind].start()
        return True

    def _note_failure(self, kind: str, error: Exception) -> None:
        if kind in self._failed:  # said already; it is tried again and again
            return
        # What went wrong while asking could quote the sign-in, in its text or its traceback: the kind of error only.
        detail = type(error).__name__ if kind == ASK else f"{type(error).__name__}: {error}"
        log.error("Claude: could not %s (%s)", kind, detail)

    def _begin_anew(self) -> bool:
        """After a job found the database damaged. The app's own is put aside: a new one is filled from the logs again.

        That of claude-usage is never touched. Whether there is a database to try again with.
        """
        with self._setting_aside:
            own = paths.own_db_path()
            if paths.db_path() != own:
                return False
            if not store.set_aside(own):
                return False
            self._backfilled = False
            self._logs_started = None  # at the next tick
            return True

    def _job_ended(self, kind: str, worked: bool, damaged: bool, result: object) -> None:
        self._jobs.pop(kind, None)
        (self._failed.discard if worked else self._failed.add)(kind)
        before = bool(self._damaged)
        (self._damaged.add if damaged else self._damaged.discard)(kind)
        if bool(self._damaged) != before:
            self.status_changed.emit()
        if kind == ASK and result:  # there is nothing in it if asking failed, and always a core window if not
            self._last_poll = result
        if kind == READ_LOGS and worked and result is not None:
            self._logs_read = result
        if not self.running:
            return
        if kind == LOOK:
            self._looked(result if worked else None)
        else:
            self._look()

    def _look(self) -> None:
        if self._start(LOOK, self._look_job()):
            self._look_again = self._plan_wanted = False
        else:
            self._look_again = LOOK in self._jobs

    def _look_job(self) -> Callable[[], _Seen]:
        config, now, last_poll = self._config, self._clock(), self._last_poll
        read_plan = self._plan_wanted and config.claude_backup_source

        def look() -> _Seen:
            if read_plan:
                self._plan = _plan_name()
            plan = self._plan if config.claude_backup_source else None
            with closing(store.connect(paths.db_path())) as conn:
                view = build_view(conn, now, config, plan, last_ingest=self._logs_read, last_poll=last_poll)
                newer = store.is_newer(conn)
                due = config.claude_backup_source and not newer and self._backup_due(conn, now, last_poll)
                return _Seen(view, newer, due)

        return look

    def _backup_due(self, conn: sqlite3.Connection, now: datetime, last_poll: LastPoll | None) -> bool:
        snaps = current_limits(store.latest_limits(conn), last_poll)
        core = {key: snaps[key].captured_at if key in snaps else None for key in pace.CORE_WINDOWS}
        models = any(key.startswith("seven_day_") for key in snaps)
        tries = [t for t in (store.get_api_status(conn).last_attempt, self._asked) if t is not None]
        return pace.should_ask_backup(now, core, max(tries, default=None), models)

    def _looked(self, seen: _Seen | None) -> None:
        if seen is None:
            self._failures += 1
            if self._failures >= _FAILURES_SHOWN:
                view = self.view or empty_view(self._clock())
                self._show(replace(view, refresh_error=REFRESH_FAILED_TEXT))
        else:
            self._failures = 0
            if seen.newer != self._newer:
                self._newer = seen.newer
                self.status_changed.emit()
            self._show(seen.view)
            if seen.ask and self._config.claude_backup_source:
                self._start_asking()
        if self._look_again:
            self._look()

    def _show(self, view: ClaudeView) -> None:
        self._colors = assign_colors(view.usage_days, self._colors) or self._colors  # kept if there is nothing to show
        self.view = self._as_chosen(replace(view, assigned_colors=self._colors))
        self.updated.emit(self.view)

    def _as_chosen(self, view: ClaudeView) -> ClaudeView:
        config = self._config
        return replace(view, measure=config.claude_measure, split=config.claude_split, chart_days=config.claude_days)

    def _start_reading_logs(self) -> None:
        backfill = not self._backfilled

        def read() -> datetime | None:
            with closing(store.connect(paths.db_path())) as conn:
                if store.is_newer(conn):
                    return None
                if backfill:
                    ingest.load_backfill(conn, paths.stats_cache_path())
                    self._backfilled = True
                self._read_logs(conn, paths.projects_dir())
                return self._clock()

        if self._start(READ_LOGS, read):
            self._logs_started = self._clock()

    def _start_asking(self) -> None:
        now = self._clock()

        def ask() -> LastPoll | None:
            with closing(store.connect(paths.db_path())) as conn:
                if store.is_newer(conn):
                    return None
                snaps = self._ask(conn, paths.credentials_path(), now)
                return LastPoll(now, frozenset(s.window for s in snaps)) if snaps else None

        if self._start(ASK, ask):
            self._asked = now


def _plan_name() -> str | None:
    from sys_stat_widgets.claude import limits_api

    try:
        return limits_api.plan_name(paths.credentials_path())
    except Exception as e:
        log.warning("Could not read the plan name (%s)", type(e).__name__)
        return None


def _seconds(since: datetime, now: datetime) -> float:
    return (now - since).total_seconds()
