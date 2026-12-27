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

from sys_stat_widgets.claude import ingest, pace, paths, renew, setup, store
from sys_stat_widgets.claude.renew import Renewal
from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.claude.view import (
    REFRESH_FAILED_TEXT,
    ClaudeView,
    LastPoll,
    assign_colors,
    build_view,
    current_limits,
    empty_view,
    format_age,
)
from sys_stat_widgets.config import Config

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sys_stat_widgets.claude.models import LimitSnapshot

    type Ask = Callable[[sqlite3.Connection, Path, datetime], list[LimitSnapshot]]  # can raise SignInExpired
    # The event is set when sys-stat-widgets ends; the function tells if the credentials file may still be opened.
    type Renew = Callable[[Path, threading.Event, Callable[[], bool]], Renewal]

LOOK, READ_LOGS, ASK, RENEW = "look", "read the logs", "ask the backup source", "renew the sign-in"
_FAILURES_SHOWN = 3  # looks that failed in a row before the gadgets say so
_LAST_JOBS_S = 2  # when sys-stat-widgets ends; what is not saved by then is read again the next time

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Seen:
    """What a look at the database found."""

    view: ClaudeView
    newer: bool  # the database is of a later claude-usage
    ask: bool  # the backup source is due


@dataclass(frozen=True, slots=True)
class _Answer:
    """What came of asking the backup source."""

    poll: LastPoll | None = None  # if it worked
    problem: str = ""
    expired: bool = False  # Claude Code's sign-in


def ask_anthropic(conn: sqlite3.Connection, credentials: Path, now: datetime) -> list[LimitSnapshot]:
    from sys_stat_widgets.claude import limits_api  # brings Python's encryption along

    return limits_api.poll(conn, credentials, now)


def anthropic_reachable() -> bool:
    from sys_stat_widgets.claude import limits_api

    return limits_api.reachable()


class ClaudeService(QObject):
    updated = Signal(object)  # a ClaudeView
    status_changed = Signal()
    _ended = Signal(str, bool, bool, object)  # kind of job, if it worked, if the database is damaged, and its result

    def __init__(
        self,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        ask: Ask = ask_anthropic,
        read_logs: Callable[[sqlite3.Connection, Path], object] = ingest.ingest_all,
        renew_sign_in: Renew = renew.renew_sign_in,
        reachable: Callable[[], bool] = anthropic_reachable,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._clock, self._ask, self._read_logs = clock, ask, read_logs
        self._renew, self._reachable = renew_sign_in, reachable
        self._config = Config()
        self._configured = False  # by the first ``set_config``, which is no change by the user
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
        self._answered: datetime | None = None  # when the backup source was last done, whatever came of it
        self._answer = _Answer()
        self._by_hand = False  # the user wants to know now, so a renewal need not wait for its hour
        # The other is the stamp of a credentials file with which Claude Code ran, but did not renew its sign-in.
        self._renewed, self._useless = renew.last_try()
        self._renew_problem = ""  # why that failed, for as long as the sign-in stays expired
        self._ending = threading.Event()  # tells a renewal under way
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
        configured, self._configured = self._configured, True
        if self.view is not None:
            chosen = self._as_chosen(self.view)
            if chosen != self.view:  # at once, as the user has just clicked
                self.view = chosen
                self.updated.emit(chosen)
        limits = ("claude_warn", "claude_critical", "claude_backup_source")
        if any(getattr(before, name) != getattr(config, name) for name in limits):
            self._plan_wanted = True
            self._look()
        if configured and before.claude_renew_sign_in != config.claude_renew_sign_in:
            self._renewed, self._useless, self._renew_problem = None, "", ""  # turned on, it may be tried at once
            renew.save_last_try(None)
            if self._answer.expired:
                self._start_asking()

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
            self._by_hand = ASK in self._jobs  # not during a renewal, which is what it would allow
            self.status_changed.emit()

    def close(self) -> None:
        self.stop()
        self._closed = True
        self._ending.set()
        until = time.monotonic() + _LAST_JOBS_S
        for thread in tuple(self._jobs.values()):
            thread.join(max(until - time.monotonic(), 0))

    # --- Claude Code's status line ------------------------------------------------------------

    def status(self) -> ClaudeStatus:
        answered = self._answered
        return ClaudeStatus(
            setup.line_state(),
            self._problem,
            shared=paths.db_path() != paths.own_db_path(),
            damaged=bool(self._damaged),
            newer=self._newer,
            running=self.running,
            checking=ASK in self._jobs or RENEW in self._jobs,
            checked="" if answered is None else format_age(_seconds(answered, self._clock())),
            check_problem=self._answer.problem,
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
        started, now = self._logs_started, self._clock()
        if started is None or not 0 <= _seconds(started, now) < pace.READ_LOGS_S:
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
        detail = type(error).__name__ if kind in (ASK, RENEW) else f"{type(error).__name__}: {error}"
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
        if kind == ASK:
            self._answered = self._clock()
            self._answer = result if worked else _Answer(problem=REFRESH_FAILED_TEXT)
            self._last_poll = self._answer.poll or self._last_poll
            if worked and not self._answer.expired:
                self._renew_problem = ""
        if kind == RENEW:
            self._renewal_ended(result if worked else Renewal.FAILED)
        if kind == READ_LOGS and worked and result is not None:
            self._logs_read = result
        by_hand = self._by_hand
        if kind == ASK:
            self._by_hand = False
        if self.running:
            if kind == LOOK:
                self._looked(result if worked else None)
            else:
                if kind == ASK and self._answer.expired:
                    self._start_renewing(by_hand)
                elif kind == RENEW and (result is Renewal.WORKED or not self._config.claude_renew_sign_in):
                    # Once: its answer starts no other renewal before the hour is over. Without the setting it only
                    # says again that the sign-in has expired, in place of what came of renewing it.
                    self._start_asking()
                self._look()
        if kind in (ASK, RENEW):
            self.status_changed.emit()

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
                due = config.claude_backup_source and not newer and self._backup_due(conn, last_poll)
                return _Seen(view, newer, due)

        return look

    def _backup_due(self, conn: sqlite3.Connection, last_poll: LastPoll | None) -> bool:
        snaps = current_limits(store.latest_limits(conn), last_poll)
        core = {key: snaps[key].captured_at if key in snaps else None for key in pace.CORE_WINDOWS}
        models = any(key.startswith("seven_day_") for key in snaps)
        tries = [t for t in (store.get_api_status(conn).last_attempt, self._asked) if t is not None]
        now = self._clock()  # after all that was read, or what was just saved would seem to be from the future
        tries = [t for t in tries if t <= now]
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
            if seen.ask:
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
        """If the user lets it, and not during a renewal, after which it is asked anyway."""
        if not self._config.claude_backup_source or RENEW in self._jobs:
            return
        now, renew_problem = self._clock(), self._renew_problem

        def ask() -> _Answer:
            from sys_stat_widgets.claude.limits_api import SignInExpired

            with closing(store.connect(paths.db_path())) as conn:
                if store.is_newer(conn):
                    return _Answer(problem="A newer claude-usage keeps the history")
                try:
                    snaps = self._ask(conn, paths.credentials_path(), now)
                except SignInExpired as e:
                    if renew_problem:  # says more than that it has expired
                        store.record_api_status(conn, now, renew_problem)
                    return _Answer(problem=renew_problem or str(e), expired=True)
                if snaps:
                    return _Answer(LastPoll(now, frozenset(s.window for s in snaps)))
                return _Answer(problem=store.get_api_status(conn).last_error or "")

        if self._start(ASK, ask):
            self._asked = now

    def _start_renewing(self, by_hand: bool) -> None:
        """Have Claude Code renew its expired sign-in, if the user wants that and it was not tried lately."""
        if not self._renewing_wanted():
            return
        lately = self._renewed is not None and 0 <= _seconds(self._renewed, self._clock()) < pace.RENEW_S
        # Claude Code may have paid in another way, and would every hour. Only a new sign-in changes that.
        useless = self._useless and self._useless == renew.stamp(paths.credentials_path())
        if (lately or useless) and not by_hand:
            return

        def try_it() -> Renewal:
            if not self._reachable():  # Claude Code could do nothing. Not counted as a try.
                return Renewal.OFFLINE
            if self._ending.is_set() or not self._renewing_wanted():
                return Renewal.LEFT
            self._note_try()
            credentials, useless = paths.credentials_path(), ""
            try:
                result = self._renew(credentials, self._ending, lambda: self._config.claude_backup_source)
                if result is Renewal.USELESS:
                    useless = renew.stamp(credentials)
                return result
            finally:
                self._note_try(useless)  # the hour counts from its end

        def run() -> Renewal:
            result = try_it()
            if result in renew.MESSAGES and self._renewing_wanted():
                # For the pop-ups. If it can't be saved now, the next question to the backup source does it.
                unsaved = contextlib.suppress(sqlite3.Error, store.NewerDatabaseError)
                with unsaved, closing(store.connect(paths.db_path())) as conn:
                    store.record_api_status(conn, self._clock(), renew.MESSAGES[result])
            return result

        self._start(RENEW, run)

    def _renewing_wanted(self) -> bool:
        return self._config.claude_backup_source and self._config.claude_renew_sign_in

    def _note_try(self, useless: str = "") -> None:
        self._renewed, self._useless = self._clock(), useless
        renew.save_last_try(self._renewed, useless)  # so that a restart does not start another

    def _renewal_ended(self, result: Renewal) -> None:
        problem = renew.MESSAGES.get(result, "") if self._renewing_wanted() else ""
        self._renew_problem = "" if result is Renewal.OFFLINE else problem  # that can be over the next time
        if problem:
            self._answer = replace(self._answer, problem=problem)


def _plan_name() -> str | None:
    from sys_stat_widgets.claude import limits_api

    try:
        return limits_api.plan_name(paths.credentials_path())
    except Exception as e:
        log.warning("Could not read the plan name (%s)", type(e).__name__)
        return None


def _seconds(since: datetime, now: datetime) -> float:
    return (now - since).total_seconds()
