"""What runs in the background: taking a sample every second, and keeping the settings file and the app in step."""

import contextlib
import logging
import math
import os
import threading
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from sys_stat_widgets import calendars, groups, outlook, paths, updates
from sys_stat_widgets.calendars import GoogleStatus, Link, LinkState, LinkStatus, Opens, Outlooks
from sys_stat_widgets.colors import Colors, of_limits
from sys_stat_widgets.config import CalendarApp, Config, ConfigFile, retry
from sys_stat_widgets.events import Column, Events, Kind, State, ago
from sys_stat_widgets.history import Trace
from sys_stat_widgets.model import History, Reading
from sys_stat_widgets.month import Month
from sys_stat_widgets.processes import ProcessWatch
from sys_stat_widgets.updates import UpdateState, UpdateStatus
from sys_stat_widgets.view import View
from sys_stat_widgets.win32.localtime import local_now

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable
    from datetime import date
    from pathlib import Path

    from sys_stat_widgets.calendar_link import LinkEvents
    from sys_stat_widgets.claude.view import ClaudeView
    from sys_stat_widgets.config import StripConfig
    from sys_stat_widgets.events import EventSource
    from sys_stat_widgets.google import Account, GoogleEvents, Servers, SignIn
    from sys_stat_widgets.sensors.sampler import Sampler
    from sys_stat_widgets.sensors.topology import NetworkAdapter
    from sys_stat_widgets.zones import ZoneTime

log = logging.getLogger(__name__)

_AFTER_THE_SECOND_MS = 60  # Qt's timers may be up to 5% early; this keeps every tick within its own second
_RETRY_READING_MS = 5000
_SAVE_AFTER_MS = 400
_LOOK_AT_FILE_MS = 1000
_LOOK_AT_INSTALLER_MS = 500


class SamplerService(QObject):
    """While started, emits a new ``View`` just after every full second."""

    updated = Signal(object)

    def __init__(
        self,
        sampler: Sampler,
        now: Callable[[], datetime] = local_now,
        parent: QObject | None = None,
        processes: ProcessWatch | None = None,
        utc_now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        super().__init__(parent)
        self._sampler = sampler
        self._now, self._utc_now = now, utc_now
        self._config = Config()
        self._history = History()
        self._trace = Trace()
        self._processes = processes or ProcessWatch()
        self._watchers: set[object] = set()  # those who show processes now
        self._gpu_watchers: set[object] = set()  # and those who show the temperature and so on of the graphics card
        self._colors: Colors | None = None
        self._tried: dict[str, str] = {}  # colors the user is only trying
        self._failed = False
        self._view: View | None = None  # the last that was sent
        self._claude: ClaudeView | None = None  # with the colors of its limits
        self._limit_colors = of_limits(self._config)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)

    def set_claude(self, claude: ClaudeView | None) -> None:
        """Part of every view from now on; at once if there is one, as it may follow a click."""
        self._claude = claude and replace(claude, limit_colors=self._limit_colors)
        if self.running and self._view is not None:
            self._view = replace(self._view, claude=self._claude)
            self.updated.emit(self._view)

    def set_config(self, config: Config) -> None:
        zones, self._config = self._config.clock_zones, config
        self._sampler.pinned_gpu = config.gpu
        self._sampler.pinned_network = config.network
        shown = replace(config, **self._tried)
        before = self._colors, self._limit_colors
        self._colors, self._limit_colors = Colors.chosen(shown), of_limits(shown)
        if self._claude is not None and self._claude.limit_colors != self._limit_colors:
            self._claude = replace(self._claude, limit_colors=self._limit_colors)
        other_programs = self._processes.choose(config.top_processes, config.pinned_processes)
        other_zones = zones != config.clock_zones
        if (other_programs or other_zones or before != (self._colors, self._limit_colors)) and self.running:
            self._send()  # at once, as an answer to a click

    def try_colors(self, values: dict[str, str]) -> None:
        """Show these settings of colors instead of the saved ones, until this is called with none."""
        self._tried = values
        self.set_config(self._config)

    def watch_processes(self, who: object, on: bool) -> None:
        """Processes are read only while somebody shows them."""
        if on:
            self._watchers.add(who)
            self._processes.sample()  # the first loads are known at the second one
        else:
            self._watchers.discard(who)

    def watch_gpu(self, who: object, on: bool) -> None:
        """What a graphics card says about itself is asked only while somebody shows it."""
        if on:
            self._gpu_watchers.add(who)
        else:
            self._gpu_watchers.discard(who)
        before, self._sampler.gpu_figures = self._sampler.gpu_figures, bool(self._gpu_watchers)
        if self._sampler.gpu_figures and not before and self.running:
            # Soon rather than with the next sample, as they make the gadget higher.
            QTimer.singleShot(0, self, self._add_gpu_figures)

    def _add_gpu_figures(self) -> None:
        latest = self._history.latest
        if not self.running or latest is None or latest.gpu is None or latest.gpu.figures is not None:
            return
        reading = self._sampler.with_gpu_figures(latest)
        self._history = replace(self._history, readings=(*self._history.readings[:-1], reading))
        self._send()

    @property
    def network_adapters(self) -> tuple[NetworkAdapter, ...]:
        return self._sampler.network_adapters

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        if not self.running:
            self._tick()

    def stop(self) -> None:
        self._timer.stop()

    def close(self) -> None:
        self.stop()
        self._sampler.close()

    def _tick(self) -> None:
        # Started first, so that an error further on can't stop the clock.
        self._timer.start(_until_next_second(self._now()))
        reading = self._sample()
        self._history = self._history.add(reading)
        self._trace.add(reading, self._sampler.topology)
        if self._watchers:
            self._processes.sample()
        self._send()

    def _send(self) -> None:
        self._view = View(
            now=self._now(),
            topology=self._sampler.topology,
            history=self._history,
            drive_letters=self._config.drives,
            trace=self._trace,
            programs=self._processes.programs(),
            claude=self._claude,
            colors=self._colors,
            zones=self._zone_times(),
        )
        self.updated.emit(self._view)

    def _zone_times(self) -> tuple[ZoneTime, ...]:
        """From UTC, as this PC's own time is the same twice when daylight saving ends."""
        if not self._config.clock_zones:
            return ()
        from sys_stat_widgets import zones  # most users have none

        return zones.times(self._config.clock_zones, self._utc_now())

    def _sample(self) -> Reading:
        try:
            reading = self._sampler.sample()
        except Exception:
            if not self._failed:
                log.exception("Taking a sample failed")
            self._failed = True
            # Everything unknown, rather than the last values. The drives stay listed, and it is still said what figures
            # there are, so that the strip keeps its size.
            before = self._history.latest or Reading(time=0)
            return Reading(
                time=time.monotonic(),
                drives=tuple(replace(d, read=None, write=None) for d in before.drives),
                gpu=before.gpu and before.gpu.unknown(),
                gpus=tuple(g.unknown() for g in before.gpus),
                memory_gives=before.memory_gives,
            )
        self._failed = False
        return reading


def _until_next_second(now: datetime) -> int:
    return 1000 - now.microsecond // 1000 + _AFTER_THE_SECOND_MS


@dataclass(frozen=True, slots=True)
class Pace:
    """How often a source is asked, in seconds, while somebody looks."""

    again: float
    on_opening: float
    after_failing: float  # doubled each time it fails again
    at_most: float  # between tries


OUTLOOK_PACE = Pace(again=300, on_opening=60, after_failing=15, at_most=60)
GOOGLE_PACE = Pace(again=600, on_opening=120, after_failing=30, at_most=1800)
# The link's source keeps the whole calendar and decides itself when to ask for it again, so asking it costs little.
LINK_PACE = Pace(again=60, on_opening=5, after_failing=60, at_most=60)
_SAVE_AGAIN_MS = 30_000
_LAST_REQUEST_S = 3  # when sys-stat-widgets ends just after the user disconnected
_READ_AFTER_MS = 250
_READABLE_YEARS = 1950, 4400  # Outlook's own calendar ends in 4500


class Feed(QObject):
    """The events of one source: asks it on a thread of its own, and keeps what it said last. In memory only."""

    changed = Signal()
    _read = Signal(int, object)  # the number of the question, and Events, from the thread that read them

    def __init__(self, kind: Kind, source: EventSource, pace: Pace, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self._source: EventSource | None = source
        self._pace = pace
        self.state = State.READING
        self.updated: datetime | None = None  # when ``_events`` were read
        self._events: Events | None = None  # the last that were read well
        self._wanted: tuple[date, date] | None = None
        self._looked_at = False
        self._reading = False
        self._question = 0  # goes up when another answer is needed than the one that is on its way
        self._failures = 0
        self._asked_at = -math.inf
        self._not_before = -math.inf  # the source asked to be left alone until then
        # For a strip that lists the next events. The pop-up may be looking at other months than these.
        self._followed: tuple[date, date] | None = None
        self._near: Events | None = None
        self._near_asked_at, self._near_updated = -math.inf, None
        # A moment after the pop-up opens or turns, as the pointer may only pass by and the wheel turn on.
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.setInterval(_READ_AFTER_MS)
        self._start_timer.timeout.connect(self._start)
        self._read.connect(self._finished, Qt.ConnectionType.QueuedConnection)

    def want(self, first: date, after: date, opened: bool) -> None:
        self._wanted, self._looked_at = (first, after), True
        if self._due(opened) and not self._reading and not self._start_timer.isActive():
            self._start_timer.start()

    def follow(self, first: date, after: date, now: datetime) -> Column:
        """The events of the coming days, kept up to date. While the pop-up is open it decides what is read."""
        self._followed = first, after
        busy = self._looked_at or self._reading or self._start_timer.isActive()
        if not busy and self._due(opened=False, near=True):
            self._wanted = self._followed
            self._start_timer.start()
        return Column(self.kind, self.state, self._near, self._late(self._near, self._near_updated, now))

    def _due(self, opened: bool, near: bool = False) -> bool:
        if self.state.final:
            return False
        since = time.monotonic() - self._asked_at
        if time.monotonic() < self._not_before:
            return False
        have = self._near if near else self._events
        fits = have is not None and (have.first, have.after) == (self._followed if near else self._wanted)
        if self._failures:
            if self._events is not None and self._events.as_of and not fits:
                return True  # the source has the other months in memory
            pause = min(self._pace.after_failing * 2 ** (self._failures - 1), self._pace.at_most)
            return since > (min(pause, self._pace.on_opening) if opened else pause)
        if not fits:
            return True
        if near:
            return time.monotonic() - self._near_asked_at > self._pace.again
        return since > (self._pace.on_opening if opened else self._pace.again)

    def ask_again(self) -> None:
        """What is known is out of date, such as after other calendars were chosen. So is an answer on its way."""
        self._question += 1
        self._asked_at, self._failures = -math.inf, 0
        self._events = self._near = None
        self.state = State.FAILED if time.monotonic() < self._not_before else State.READING
        self.changed.emit()

    def rest(self) -> None:
        """Nobody looks any more."""
        self._looked_at = False
        self._start_timer.stop()

    def column(self, now: datetime) -> Column:
        return Column(self.kind, self.state, self._events, self._late(self._events, self.updated, now))

    def _late(self, events: Events | None, updated: datetime | None, now: datetime) -> str:
        if self.state is State.SIGN_IN:
            return "Sign in again"
        if self.state is State.GONE and events is not None:
            return "Link no longer works"
        if self._failures and events is not None and updated is not None:
            return f"Offline, updated {ago(updated, now)}"
        return ""

    def _start(self) -> None:
        if self._source is None or self._wanted is None or self._reading:
            return
        self._reading = True
        source, wanted, question = self._source, self._wanted, self._question

        def read() -> None:
            try:
                events = source.read(*wanted)
            except Exception as e:
                log.warning("Reading events failed (%s)", type(e).__name__)  # not its text, which could quote one
                events = Events(State.FAILED, *wanted)
            with contextlib.suppress(RuntimeError):  # sys-stat-widgets has ended meanwhile
                self._read.emit(question, events)

        threading.Thread(target=read, name="events", daemon=True).start()

    def _finished(self, question: int, events: Events) -> None:
        if self._source is None:
            return
        self._reading = False
        self._not_before = time.monotonic() + events.wait if events.wait else -math.inf
        if question != self._question:
            if self._looked_at and self._due(opened=False):
                self._start_timer.start()
            return
        self._asked_at = time.monotonic()
        self.state = events.state
        if events.state is State.READY:
            self._failures = 0
            self._keep(events, events.as_of or local_now())
        else:
            if events.as_of:
                self._keep(events, events.as_of)
            self._failures = min(self._failures + 1, 20)
            if events.state.final:
                self._events = self._near = None
        self.changed.emit()  # whoever looks at other months by now asks for those

    def _keep(self, events: Events, read_at: datetime) -> None:
        self._events, self.updated = events, read_at
        if (events.first, events.after) == self._followed:
            self._near, self._near_asked_at, self._near_updated = events, self._asked_at, read_at

    def close(self) -> None:
        self._start_timer.stop()
        if self._source is not None:
            self._source.close()
        self._source = self._events = self._near = None


class CalendarService(QObject):
    """Opens days in the user's calendar, and has the events of the months that are looked at."""

    changed = Signal()  # there are other events than before
    _not_opened = Signal(object, bool)

    def __init__(
        self,
        open_url: Callable[[str], object],
        find_outlooks: Callable[[], Outlooks] = calendars.find_outlooks,
        make_source: Callable[[], EventSource] = outlook.OutlookEvents,
        open_day: Callable[[date], bool] = outlook.open_day,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._open_url = open_url
        self._find_outlooks = find_outlooks
        self._make_source = make_source
        self._open_day = open_day
        self._setting: tuple[CalendarApp, bool] | None = None
        self._linked = False
        self.outlooks = Outlooks()
        self.opens = Opens.GOOGLE
        self.feeds: dict[Kind, Feed] = {}  # of the calendars that are connected
        self._opening: threading.Thread | None = None
        self._not_opened.connect(self._open_in_browser, Qt.ConnectionType.QueuedConnection)

    def set_config(self, config: Config) -> None:
        setting = config.calendar, config.outlook_events
        if setting != self._setting:
            self._setting = setting
            self.look()

    @property
    def refused(self) -> bool:
        """Whether Outlook does not let sys-stat-widgets read events."""
        feed = self.feeds.get(Kind.OUTLOOK)
        return feed is not None and feed.state is State.REFUSED

    def look(self) -> None:
        """Find out again what there is on this PC, as the mail app can be changed at any time."""
        setting, wanted = self._setting or (CalendarApp.AUTOMATIC, True)
        self.outlooks = self._find_outlooks()
        self.opens = calendars.opens(setting, self.outlooks)
        if self._linked:  # or the same events would show twice
            return
        possible = wanted and calendars.events_possible(self.opens, self.outlooks)
        if possible and Kind.OUTLOOK not in self.feeds:
            self.connect_source(Kind.OUTLOOK, self._make_source(), OUTLOOK_PACE)
        elif not possible:
            self.disconnect_source(Kind.OUTLOOK)

    def use_link(self, source: EventSource | None) -> None:
        """Have Outlook's events come from a published calendar, or without one from classic Outlook again."""
        self._linked = source is not None
        self.disconnect_source(Kind.OUTLOOK)
        if source is not None:
            self.connect_source(Kind.OUTLOOK, source, LINK_PACE)
        elif self._setting is not None:
            self.look()

    # --- events ---------------------------------------------------------------------------------

    def connect_source(self, kind: Kind, source: EventSource, pace: Pace) -> None:
        self.disconnect_source(kind)
        feed = self.feeds[kind] = Feed(kind, source, pace, self)
        feed.changed.connect(self.changed)
        self.changed.emit()

    def disconnect_source(self, kind: Kind) -> None:
        """Also forgets its events."""
        if feed := self.feeds.pop(kind, None):
            feed.close()
            feed.deleteLater()
            self.changed.emit()

    def want(self, first: date, after: date, opened: bool = False) -> tuple[Column, ...]:
        """The events of these days as far as they are known now. ``changed`` follows when there are more.

        Called again and again while the months are looked at. ``opened``: they have just been opened.
        """
        feeds = [self.feeds[kind] for kind in Kind if kind in self.feeds]
        if not _READABLE_YEARS[0] <= first.year < _READABLE_YEARS[1]:
            return tuple(Column(feed.kind, State.READY, Events(State.READY, first, after)) for feed in feeds)
        for feed in feeds:
            feed.want(first, after, opened)
        now = local_now()
        return tuple(feed.column(now) for feed in feeds)

    def follow(self, today: date) -> tuple[Column, ...]:
        """The events of the coming days, for a strip that lists the next ones. Called again and again.

        These are the months the pop-up opens with, so that both can use the same answer.
        """
        months, now = Month.of(today).around(), local_now()
        return tuple(self.feeds[kind].follow(*months, now) for kind in Kind if kind in self.feeds)

    def rest(self) -> None:
        """Nobody looks at the months any more."""
        for feed in self.feeds.values():
            feed.rest()

    # --- opening --------------------------------------------------------------------------------

    def open(self, day: date, whole_month: bool = False, kind: Kind | None = None) -> None:
        """In the calendar chosen in the settings, or in the one of ``kind``."""
        self.look()
        where = self.opens
        if kind is Kind.GOOGLE:
            where = Opens.GOOGLE
        elif kind is Kind.OUTLOOK and where is Opens.GOOGLE:
            where = Opens.CLASSIC_OUTLOOK if self.outlooks.classic else Opens.OUTLOOK_WEB
        if where is not Opens.CLASSIC_OUTLOOK:
            self._open_url(calendars.url(where, day, whole_month))
            return
        if self._opening is not None and self._opening.is_alive():
            return  # Outlook is still starting for the last click
        outlook.let_come_forward()

        def show() -> None:
            if not self._open_day(day):
                with contextlib.suppress(RuntimeError):
                    self._not_opened.emit(day, whole_month)

        self._opening = threading.Thread(target=show, name="open day", daemon=True)
        self._opening.start()

    def _open_in_browser(self, day: date, whole_month: bool) -> None:
        log.warning("Outlook could not show its calendar; opening it on the web")
        self._open_url(calendars.url(Opens.OUTLOOK_WEB, day, whole_month))

    def close(self) -> None:
        for kind in tuple(self.feeds):
            self.disconnect_source(kind)


class GoogleAccount(QObject):
    """The user's connection to Google Calendar: signing in, what is kept of it, and the source of its events.

    ``sys_stat_widgets.google`` is imported only by those who use it: it brings Python's encryption along.
    """

    changed = Signal()
    _page = Signal(object, str)  # these come from other threads
    _ended = Signal(object, object, str)
    _revoked = Signal(bool)

    def __init__(
        self,
        service: CalendarService,
        open_url: Callable[[str], object],
        servers: Servers | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service, self._open_url = service, open_url
        self._servers = {"servers": servers} if servers else {}
        self._account: Account | None = None
        self._source: GoogleEvents | None = None
        self._attempt: SignIn | None = None
        self._revoking: threading.Thread | None = None
        self._problem = ""
        self._kept: Account | None = None  # what the file holds, as far as is known
        self._unsaved = False
        self._save_again = QTimer(self)
        self._save_again.setSingleShot(True)
        self._save_again.timeout.connect(self._save_late)
        self._page.connect(self._show_page, Qt.ConnectionType.QueuedConnection)
        self._ended.connect(self._sign_in_ended, Qt.ConnectionType.QueuedConnection)
        self._revoked.connect(self._told_google, Qt.ConnectionType.QueuedConnection)
        service.changed.connect(self._look_at_source)
        if paths.google_path().exists():
            from sys_stat_widgets.google import Vault

            self._account = self._kept = Vault().load()
            if self._account is None:
                self._problem = "The connection that was kept can't be read. Choose the client file again."
            self._use_account()

    def status(self) -> GoogleStatus:
        feed = self._service.feeds.get(Kind.GOOGLE)
        unsaved = (
            "The connection to Google could not be saved yet. sys-stat-widgets keeps trying." if self._unsaved else ""
        )
        problem = self._problem or unsaved or (self._source.problem if self._source else "")
        account = self._account
        if account is None:
            return GoogleStatus(problem=problem)
        if self._attempt is not None:
            link = Link.SIGNING_IN
        elif not account.signed_in:
            link = Link.READY
        elif feed is not None and feed.state is State.SIGN_IN:
            link = Link.EXPIRED
        else:
            link = Link.CONNECTED
        return GoogleStatus(link, account.name, account.calendars, problem, feed.updated if feed else None)

    # --- what the user does -------------------------------------------------------------------

    def choose_client(self, path: Path) -> None:
        """Take over the client from the file that Google gave the user. The file itself is not needed again."""
        from sys_stat_widgets.google import Account, GoogleError, read_client_file

        try:
            client = read_client_file(path)
        except GoogleError as e:
            self._problem = str(e)
        else:
            self.cancel()
            self._problem = ""
            self._account = Account(client)
            self._keep()
            self._use_account()
        self.changed.emit()

    def sign_in(self) -> None:
        if self._account is None or self._attempt is not None:
            return
        from sys_stat_widgets.google import GoogleError, SignIn

        attempt = SignIn(self._account.client, lambda url: self._page.emit(attempt, url), **self._servers)

        def run() -> None:
            account, problem = None, ""
            try:
                account = attempt.run()
            except GoogleError as e:
                problem = str(e)
            except Exception as e:
                log.warning("Signing in at Google failed (%s)", type(e).__name__)  # its text could hold a secret
                problem = "Signing in failed."
            with contextlib.suppress(RuntimeError):  # sys-stat-widgets has ended meanwhile
                self._ended.emit(attempt, account, problem)

        self._attempt, self._problem = attempt, ""
        threading.Thread(target=run, name="sign in", daemon=True).start()
        self.changed.emit()

    def cancel(self) -> None:
        if self._attempt is not None:
            self._attempt.cancel()
            self._attempt = None
            self.changed.emit()

    def sign_out(self) -> None:
        """Forget the sign-in, the calendars and their events, here and at Google. The client stays."""
        if self._account is None or not self._account.signed_in:
            return
        token, self._account = self._account.refresh_token, self._account.signed_out()
        self._problem = ""
        self._use_account()
        self._keep()
        self._revoke(token)
        self.changed.emit()

    def choose_calendar(self, calendar_id: str, on: bool) -> None:
        if self._source is None:
            return
        self._account = self._source.choose(calendar_id, on)
        self._keep()
        self._service.feeds[Kind.GOOGLE].ask_again()
        self.changed.emit()

    # --- what follows from it -----------------------------------------------------------------

    def _use_account(self) -> None:
        """Have the calendar service ask Google, or stop that, which also forgets the events."""
        self._source = None
        if self._account is None or not self._account.signed_in:
            self._service.disconnect_source(Kind.GOOGLE)
            return
        from sys_stat_widgets.google import GoogleEvents

        self._source = GoogleEvents(self._account, **self._servers)
        self._service.connect_source(Kind.GOOGLE, self._source, GOOGLE_PACE)

    def _keep(self, tries: int = 5) -> None:
        """Save, or if that fails try again later and at the end."""
        from sys_stat_widgets.google import Vault

        account, kept = self._account, self._kept
        try:
            retry(lambda: Vault().save(account), tries)
        except OSError as e:
            log.warning("The connection to Google can't be saved (%s)", type(e).__name__)
            self._unsaved = True
            self._save_again.start(_SAVE_AGAIN_MS)
            if kept is None or (kept.client, kept.refresh_token) != (account.client, account.refresh_token):
                with contextlib.suppress(OSError):  # rather nothing than a sign-in that no longer holds
                    paths.google_path().unlink(missing_ok=True)
        else:
            self._kept, self._unsaved = account, False
            self._save_again.stop()

    def _save_late(self) -> None:
        self._keep(tries=1)
        self.changed.emit()

    def _look_at_source(self) -> None:
        """Reading also brings the list of calendars up to date."""
        if self._source is None or self._account is None:
            return
        account = self._source.account
        if account != self._account:
            self._account = account
            self._keep()
        self.changed.emit()

    def _show_page(self, attempt: SignIn, url: str) -> None:
        if attempt is self._attempt and self._open_url(url) is False:
            self.cancel()
            self._problem = "The browser could not be opened."
            self.changed.emit()

    def _sign_in_ended(self, attempt: SignIn, account: Account | None, problem: str) -> None:
        if attempt is not self._attempt:  # canceled
            if account is not None:
                self._revoke(account.refresh_token)
            return
        self._attempt, self._problem = None, problem
        if account is not None:
            before = {c.id: c.chosen for c in self._account.calendars} if self._account else {}
            calendars = tuple(replace(c, chosen=before.get(c.id, c.chosen)) for c in account.calendars)
            self._account = replace(account, calendars=calendars)
            self._keep()
            self._use_account()
        self.changed.emit()

    def _revoke(self, token: str) -> None:
        from sys_stat_widgets.google import revoke

        def run() -> None:
            done = revoke(token, **self._servers)
            with contextlib.suppress(RuntimeError):
                self._revoked.emit(done)

        self._revoking = threading.Thread(target=run, name="revoke", daemon=True)
        self._revoking.start()

    def _told_google(self, done: bool) -> None:
        if not done:
            self._problem = (
                "sys-stat-widgets has forgotten the sign-in, but could not tell Google. You can remove its access "
                "yourself at myaccount.google.com/connections."
            )
            self.changed.emit()

    def close(self) -> None:
        if self._attempt is not None:
            self._attempt.cancel()
            self._attempt = None
        if self._unsaved:
            self._keep()
            self._save_again.stop()
        if self._revoking is not None:
            self._revoking.join(_LAST_REQUEST_S)


class CalendarLink(QObject):
    """The user's link to a published Outlook calendar: checking it, keeping it, and the source of its events.

    ``sys_stat_widgets.calendar_link`` is imported only by those who use it.
    """

    changed = Signal()
    _checked = Signal(object, str)  # from another thread

    def __init__(self, service: CalendarService, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._source: LinkEvents | None = None
        self._attempt: LinkEvents | None = None  # one that is being checked
        self._problem = ""
        self._checked.connect(self._check_ended, Qt.ConnectionType.QueuedConnection)
        service.changed.connect(self._events_changed)
        if paths.link_path().exists():
            from sys_stat_widgets import calendar_link

            try:
                kept = calendar_link.load()
            except (OSError, ValueError) as e:
                log.warning("The calendar link can't be read (%s)", type(e).__name__)
                self._problem = "The link that was kept can't be read. Add it again."
            else:
                if kept is not None:
                    self._use(calendar_link.LinkEvents(kept.address, kept.name))

    def status(self) -> LinkStatus:
        if self._attempt is not None:
            return LinkStatus(LinkState.CHECKING)
        source = self._source
        if source is None:
            return LinkStatus(problem=self._problem)
        problem = self._problem or source.problem
        if not problem and source.busy_only:
            from sys_stat_widgets.calendar_link import BUSY_ONLY

            problem = BUSY_ONLY
        return LinkStatus(LinkState.CONNECTED, source.name, problem, source.updated)

    def add(self, text: str) -> None:
        """Check the link that the user has pasted, and keep it if there is a calendar."""
        from sys_stat_widgets.calendar_link import LinkError, LinkEvents, ics_address

        self.cancel()
        try:
            attempt = LinkEvents(ics_address(text))
        except LinkError as e:
            self._problem = str(e)
            self.changed.emit()
            return

        def check() -> None:
            problem = ""
            try:
                attempt.refresh()
            except LinkError as e:
                problem = str(e)
            except Exception as e:
                log.warning("Checking the calendar link failed (%s)", type(e).__name__)  # its text could hold the link
                problem = "The link could not be checked."
            with contextlib.suppress(RuntimeError):  # sys-stat-widgets has ended meanwhile
                self._checked.emit(attempt, problem)

        self._attempt, self._problem = attempt, ""
        threading.Thread(target=check, name="check link", daemon=True).start()
        self.changed.emit()

    def cancel(self) -> None:
        if self._attempt is not None:
            self._attempt.close()
            self._attempt = None
            self.changed.emit()

    def remove(self) -> None:
        """Forget the link and its events."""
        from sys_stat_widgets import calendar_link

        self.cancel()
        try:
            calendar_link.delete()
        except OSError as e:
            log.warning("The calendar link can't be deleted (%s)", type(e).__name__)
            self._problem = "The link could not be deleted. Try again."
        else:
            self._problem = ""
            self._use(None)
        self.changed.emit()

    def _check_ended(self, attempt: LinkEvents, problem: str) -> None:
        if attempt is not self._attempt:  # canceled
            return
        from sys_stat_widgets import calendar_link

        self._attempt = None
        if not problem:
            try:
                calendar_link.save(attempt.kept)
            except OSError as e:
                log.warning("The calendar link can't be saved (%s)", type(e).__name__)
                problem = "The link could not be saved. Try again."
        self._problem = problem
        if not problem:
            self._use(attempt)
        self.changed.emit()

    def _use(self, source: LinkEvents | None) -> None:
        self._source = source
        self._service.use_link(source)

    def _events_changed(self) -> None:
        if self._source is not None:
            self.changed.emit()

    def close(self) -> None:
        self.cancel()


class Updates(QObject):
    """Looks for a new version and starts its installer, each only when the user asks. One thing at a time.

    The installer closes this app and starts the new one. If it ends while the app still runs, it did not get that far.
    """

    changed = Signal()
    _done = Signal(object, str)  # from another thread: what came of it, or the problem

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._installed = updates.is_installed()
        self._state, self._problem = UpdateState.IDLE, ""
        self._release: updates.Release | None = None
        self._installer: subprocess.Popen | None = None
        self._closed = False
        self._done.connect(self._answered, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(_LOOK_AT_INSTALLER_MS)
        self._timer.timeout.connect(self._look_at_installer)
        updates.remove_old()

    def status(self) -> UpdateStatus:
        version = self._release.version if self._release else ""
        return UpdateStatus(self._state, version, self._problem, self._installed)

    def check(self) -> None:
        if self._state not in (UpdateState.CHECKING, UpdateState.UPDATING):
            self._release = None
            self._work(UpdateState.CHECKING, updates.latest)

    def update(self) -> None:
        release = self._release
        if self._state is UpdateState.AVAILABLE and self._installed and release is not None:
            self._work(UpdateState.UPDATING, lambda: updates.download(release))

    def _work(self, state: UpdateState, action: Callable[[], object]) -> None:
        def run() -> None:
            result, problem = None, ""
            try:
                result = action()
            except updates.UpdateError as e:
                problem = str(e)
            except Exception:
                log.exception("Looking for an update or fetching it failed")
                problem = "Something went wrong. Try again."
            with contextlib.suppress(RuntimeError):  # sys-stat-widgets has ended meanwhile
                self._done.emit(result, problem)

        self._tell(state)
        threading.Thread(target=run, name="update", daemon=True).start()

    def _answered(self, result: object, problem: str) -> None:
        if self._closed:  # above all, no installer is started now
            return
        if problem:
            self._fail(problem)
        elif self._state is UpdateState.CHECKING:
            self._release = result if updates.is_newer(result.version) else None
            log.info("The latest version is %s", result.version)
            self._tell(UpdateState.AVAILABLE if self._release else UpdateState.UP_TO_DATE)
        else:
            self._install(result)

    def _install(self, script: Path) -> None:
        try:
            self._installer = updates.start(script)
        except OSError as e:
            log.warning("The installer can't be started (%s)", type(e).__name__)
            self._fail("The installer could not be started. Try again.")
            return
        log.info("Started the installer of %s", self._release.version)
        self._timer.start()

    def _look_at_installer(self) -> None:
        if self._installer.poll() is not None:
            self._timer.stop()
            self._installer = None
            log.warning("The installer ended and this sys-stat-widgets still runs")
            self._fail("The update did not finish. Try again.")

    def _fail(self, problem: str) -> None:
        """The next try begins with a new check."""
        self._release = None
        self._tell(UpdateState.FAILED, problem)

    def _tell(self, state: UpdateState, problem: str = "") -> None:
        self._state, self._problem = state, problem
        self.changed.emit()

    def close(self) -> None:
        """An installer that runs goes on: it is what ends this app."""
        self._closed = True
        self._timer.stop()


class FileWatch(QObject):
    """Tells when a file was changed, replaced, made or deleted, by looking at its folder's list once a second.

    Not ``QFileSystemWatcher``: after every change in the folder that opens the file for a moment, on a thread of its
    own, and Windows then refuses an editor that wants to replace the file.
    """

    changed = Signal()

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._last = _listed(path)
        self._timer = QTimer(self)
        self._timer.setInterval(_LOOK_AT_FILE_MS)
        self._timer.timeout.connect(self._look)
        self._timer.start()

    def _look(self) -> None:
        now = _listed(self._path)
        if now != self._last:
            self._last = now
            self.changed.emit()


def _listed(path: Path) -> tuple[int, int, int] | None:
    """Size and times of a file as its folder lists them, or ``None`` if it is not there. Does not open the file."""
    try:
        with os.scandir(path.parent) as entries:
            entry = next((e for e in entries if e.name.casefold() == path.name.casefold()), None)
            if entry is None:
                return None
            s = entry.stat(follow_symlinks=False)
            return s.st_size, s.st_mtime_ns, s.st_birthtime_ns
    except OSError:
        return None


class Settings(QObject):
    """The current settings. Applies edits made to the file by hand, and saves changes made in the app."""

    changed = Signal(object)  # a Config

    def __init__(self, file: ConfigFile | None = None, delay_ms: int = 300, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._file = file or ConfigFile()
        self.missing = not self._file.path.exists()  # nothing was ever saved here
        self.config = self._file.load()
        self._unsaved = False  # the last save failed, so the file lacks something
        # An editor can write in several steps. The delay lets it end.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(lambda: self._reload())
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(_SAVE_AFTER_MS)
        self._save_timer.timeout.connect(self.save)
        self._watch = FileWatch(self._file.path, self)
        self._watch.changed.connect(self._timer.start)
        self._retry_timer = QTimer(self)  # one, however often it is started
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(_RETRY_READING_MS)
        self._retry_timer.timeout.connect(lambda: self._reload(tries=1))
        self._retry_if_unread()

    def _retry_if_unread(self) -> None:
        if self._file.unread:
            self._retry_timer.start()
        else:
            self._retry_timer.stop()

    @property
    def path(self) -> str:
        return str(self._file.path)

    def _reload(self, tries: int = 5) -> None:
        if self._save_timer.isActive():
            self.save()  # which also takes over what was edited in the file
            return
        config = self._file.reload(self.config if self._unsaved else None, tries)
        self._retry_if_unread()
        if config is not None and self._unsaved:
            self._save_timer.start()
        self._apply(config)

    def _apply(self, config: Config | None) -> None:
        if config is not None and config != self.config:
            self.config = config
            self.changed.emit(config)

    def change_strip(self, strip: StripConfig, number: int = 0) -> None:
        self.save(replace(self.config, strips=groups.change_to(self.config.strips, number, strip)))

    def change(self, config: Config) -> None:
        """Apply at once and save a moment later, as a slider changes many times a second."""
        self._apply(config)
        self._save_timer.start()

    def keep_copy(self) -> bool:
        """Keep the settings as they are now in a file beside them."""
        self.flush()
        try:
            self._file.keep_copy()
        except OSError:
            log.exception("Could not keep a copy of the settings")
            return False
        return not self._unsaved

    def flush(self) -> None:
        """Save now what still waits for it."""
        if self._save_timer.isActive() or self._unsaved:
            self.save()

    def save(self, config: Config | None = None) -> None:
        """Save, or if that fails go on with the new settings until the app ends."""
        self._save_timer.stop()
        wanted = config or self.config
        try:
            wanted = self._file.save(wanted)
            self._unsaved = False
        except OSError:
            self._unsaved = True
            log.exception("Could not save the settings")
        self._retry_if_unread()
        self._apply(wanted)
