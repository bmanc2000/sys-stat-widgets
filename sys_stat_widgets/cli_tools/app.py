"""The app: the strips, the tray icon and a single running instance."""

import atexit
import getpass
import logging
import os
import re
import subprocess
import sys
import time
import zlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from sys_stat_widgets import autostart, groups, paths
from sys_stat_widgets.config import Edge, Layer
from sys_stat_widgets.log import configure_logging
from sys_stat_widgets.startup_error import TITLE, startup_message, win32_message_box

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtWidgets import QWidget

    from sys_stat_widgets.config import Config, StripConfig
    from sys_stat_widgets.ui.controller import StripController
    from sys_stat_widgets.ui.settings import SettingsWindow
    from sys_stat_widgets.view import View
    from sys_stat_widgets.win32.messages import Event
    from sys_stat_widgets.win32.zorder import FullScreen

_SHOW, _QUIT = b"show", b"quit"
_CONNECT_MS = 500
_NOTIFY_WAIT_S = 3.0  # how long a later launch keeps trying while the first is still starting
_RETRY_S = 0.1
_FIRST_READINGS_S = 10  # how long new groups wait at most for readings that decide how high they are
_COVERED_MS = 1000  # how often to look whether a full-screen app is still there
LOCK_NAME = "sys-stat-widgets.lock"
QUIT_OPTION = "--quit"  # ends a running sys-stat-widgets in an orderly way; used by the install script

log = logging.getLogger(__name__)


def server_name() -> str:
    """The single-instance pipe name for this Windows user: pipe names are shared by all users of a PC.

    One with a data folder of its own (``SYS_STAT_WIDGETS_HOME``) has a name of its own, as it does not share the lock
    either.
    """
    try:
        user = getpass.getuser()
    except OSError:
        user = "unknown"
    other = f"-{zlib.crc32(str(paths.data_dir()).encode()):08x}" if os.environ.get("SYS_STAT_WIDGETS_HOME") else ""
    return f"sys-stat-widgets-{re.sub(r'[^A-Za-z0-9_-]', '_', user)}{other}"


class InstanceServer(QLocalServer):
    """Emits what a later launch asks for. Holds the instance lock until ``close``."""

    show_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None, lock: QLockFile | None = None) -> None:
        super().__init__(parent)
        self._lock = lock
        self.newConnection.connect(self._accept)

    @override
    def close(self) -> None:
        super().close()
        if self._lock is not None:
            self._lock.unlock()
            self._lock = None

    def _accept(self) -> None:
        while self.hasPendingConnections():
            sock = self.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)
            self._read(sock)

    def _read(self, sock: QLocalSocket) -> None:
        asked = bytes(sock.readAll().data()) if sock.bytesAvailable() else b""
        if _SHOW in asked:
            self.show_requested.emit()
        if _QUIT in asked:
            self.quit_requested.emit()


def _ask_first(name: str, what: bytes, wait_s: float = _NOTIFY_WAIT_S) -> bool:
    """Send a request to the running instance, retrying while it may still be starting its server."""
    deadline = time.monotonic() + wait_s
    while True:
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(_CONNECT_MS):
            sock.write(what)
            # Closing waits for the bytes to go out; destroying a socket with unsent data would drop them.
            sock.disconnectFromServer()
            if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
                sock.waitForDisconnected(_CONNECT_MS)
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(_RETRY_S)


def ensure_single_instance(app: QCoreApplication, name: str | None = None) -> InstanceServer | None:
    """Return a listening server if this is the first instance; else tell the first to show and return None.

    A lock file in the data directory decides which launch is first: on Windows a second ``QLocalServer.listen`` on
    the same name also succeeds. The server only carries the "show" message.
    """
    name = name or server_name()
    lock = QLockFile(str(paths.data_dir() / LOCK_NAME))
    lock.setStaleLockTime(0)  # never by age; a lock left by a process that is gone is still taken over
    if not lock.tryLock(0):
        if not _ask_first(name, _SHOW):
            log.warning("Another sys-stat-widgets holds the lock but did not answer")
        return None
    QLocalServer.removeServer(name)
    server = InstanceServer(app, lock)
    if not server.listen(name):
        log.warning("Could not listen for other instances: %s", server.errorString())
    return server


def _open_in_notepad(path: str) -> None:
    notepad = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "notepad.exe"
    subprocess.Popen([str(notepad), path])


def open_file(
    path: str,
    opener: Callable[[str], object] | None = None,
    fallback: Callable[[str], object] = _open_in_notepad,
) -> None:
    """Open the settings file in the user's editor; Notepad when no app is associated with ``.toml``."""
    try:
        (opener or os.startfile)(path)
    except OSError:
        log.info("No app opened %s; trying Notepad", path)
        try:
            fallback(path)
        except OSError:
            log.exception("Could not open the settings file")


def open_url(url: str) -> bool:
    return QDesktopServices.openUrl(QUrl(url))


def show_setup_steps() -> None:
    """The steps for Google Calendar, as a page on this PC in the browser."""
    from sys_stat_widgets.ui.setup_steps import make_page

    try:
        open_url(make_page().as_uri())
    except OSError:
        log.exception("Could not write the page with the setup steps")


def ask_for_client_file(window: QWidget | None) -> str:
    """The file that Google gave the user. Empty if the user changed their mind."""
    downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return QFileDialog.getOpenFileName(window, "Choose the file from Google", downloads, "Client file (*.json)")[0]


@dataclass(slots=True)
class _Cover:
    """What is known about full-screen apps on one display."""

    covered: bool = False
    found: FullScreen | None = None  # the full-screen window last found
    overruled: FullScreen | None = None  # one the user asked to have the strips shown despite


class App(QObject):
    """Everything that is visible, connected to the readings and the settings."""

    def __init__(
        self,
        parent: QObject | None = None,
        opener: Callable[[str], object] = open_file,
        ask_for_file: Callable[[QWidget | None], str] = ask_for_client_file,
    ) -> None:
        super().__init__(parent)
        # Imported after the single-instance check, so a launch that only asks the first to show skips them.
        from sys_stat_widgets.claude_service import ClaudeService
        from sys_stat_widgets.sensors.sampler import Sampler
        from sys_stat_widgets.sensors.source import WindowsSource
        from sys_stat_widgets.service import (
            CalendarLink,
            CalendarService,
            GoogleAccount,
            SamplerService,
            Settings,
            Updates,
        )
        from sys_stat_widgets.ui.places import Places
        from sys_stat_widgets.ui.tray import Tray
        from sys_stat_widgets.win32 import zorder
        from sys_stat_widgets.win32.appbar import AppBars
        from sys_stat_widgets.win32.messages import Presence

        self._opener, self._ask_for_file = opener, ask_for_file
        self._full_screen_beside = zorder.full_screen_beside
        self._unchanged = zorder.unchanged
        self._covers: dict[str, _Cover] = {}  # by display
        self.presence = Presence()
        self._covered_timer = QTimer(self)
        self._covered_timer.setInterval(_COVERED_MS)
        self._covered_timer.timeout.connect(self._look_for_full_screen)
        self.settings = Settings(parent=self)
        self._view: View | None = None  # the last readings
        self.service = SamplerService(Sampler(WindowsSource()), parent=self)
        self.calendar = CalendarService(open_url, parent=self)
        self.google = GoogleAccount(self.calendar, open_url, parent=self)
        self.link = CalendarLink(self.calendar, parent=self)
        self.claude = ClaudeService(parent=self)
        self.updates = Updates(parent=self)
        self.appbars = AppBars(paths.reserved_space_path())
        self.appbars.recover()
        atexit.register(self.appbars.release)  # in case the app ends without closing its windows
        self.places = Places(appbars=self.appbars, parent=self)
        self.controllers: list[StripController] = []  # one for each group, in the order of the settings
        self.shown = False
        self.settings_window: SettingsWindow | None = None  # made when it is first opened
        self.tray = Tray(self._visible_to_user, self._on_top, autostart.is_enabled, groups=self._groups_for_tray)
        self._just_made: tuple[StripConfig, ...] = ()  # groups that may not fit one below another
        self._waits_until: float | None = None  # for the first readings, before that is found out

        self.settings.changed.connect(self._apply)
        self.service.updated.connect(self._show_view)
        self.service.updated.connect(lambda _view: self._inform_settings_window())
        self.service.updated.connect(lambda _view: self._look_for_full_screen())
        self.calendar.changed.connect(lambda: [c.events_changed() for c in self.controllers])
        self.google.changed.connect(self._inform_settings_window)
        self.link.changed.connect(self._inform_settings_window)
        self.updates.changed.connect(self._inform_settings_window)
        self.claude.updated.connect(self.service.set_claude)
        self.claude.status_changed.connect(self._inform_settings_window)
        self.tray.toggle_requested.connect(lambda: self.set_shown(not self._visible_to_user()))
        self.tray.group_toggled.connect(self._show_group)
        self.tray.on_top_toggled.connect(self._set_on_top)
        self.tray.settings_requested.connect(lambda: self.open_settings())
        self.tray.start_at_login_toggled.connect(self._set_start_at_login)
        if self.settings.missing:
            self._make_groups(groups.first_groups(_uses_claude()))
        else:
            self._apply(self.settings.config)

    @property
    def controller(self) -> StripController:
        """Of the first group."""
        return self.controllers[0]

    # --- the groups -----------------------------------------------------------------------------

    def _match_controllers(self, strips: tuple[StripConfig, ...]) -> None:
        """One controller for each group, kept by the group it had."""
        before = [c.config for c in self.controllers]
        found = groups.match(before, strips)
        for number in set(range(len(before))) - set(found):
            self.controllers[number].discard()
        self.controllers = [self._new_controller() if n is None else self.controllers[n] for n in found]
        for number, controller in enumerate(self.controllers):
            controller.set_group(number, groups.label(strips, number))

    def _new_controller(self) -> StripController:
        from sys_stat_widgets.ui.controller import StripController

        controller = StripController(self.calendar, parent=self, places=self.places)
        controller.config_changed.connect(
            lambda strip: self.settings.change_strip(strip, self.controllers.index(controller))
        )
        controller.settings_requested.connect(lambda: self.open_settings(self.controllers.index(controller)))
        controller.pin_toggled.connect(self._toggle_pin)
        controller.switched.connect(lambda values: self.settings.change(replace(self.settings.config, **values)))
        controller.refresh_requested.connect(self.claude.refresh)
        controller.processes_wanted.connect(lambda on: self.service.watch_processes(controller, on))
        controller.gpu_wanted.connect(lambda on: self.service.watch_gpu(controller, on))
        controller.strip.desktop_event.connect(self._desktop_event)
        controller.strip.pointed_at.connect(lambda _gadget: self._pointed_at(controller))
        controller.strip.passed_over.connect(self._user_seen)
        controller.strip.came_forward.connect(lambda: self._came_forward(controller))
        controller.watch_displays()
        if self._view is not None:
            controller.show_view(self._view)
        return controller

    def _show_view(self, view: View) -> None:
        self._view = view
        with self.places.held():
            for controller in self.controllers:
                controller.show_view(view)
        self._spread_groups()

    def _make_groups(self, strips: tuple[StripConfig, ...]) -> None:
        self._just_made, self._waits_until = strips, None
        self.settings.save(replace(self.settings.config, strips=strips))
        if not self.controllers:
            self._apply(self.settings.config)
        self._spread_groups()

    def _spread_groups(self) -> None:
        """New groups are one below another. If that is too tight, they go to both sides instead."""
        strips = [c.strip for c in self.controllers]
        if not self._just_made or not self._view:
            return
        gpu = self._view.reading.gpu
        if (self._view.claude is None and self.claude.available and any(c.shows_claude for c in self.controllers)) or (
            gpu is not None and gpu.figures is None and any(c.shows_gpu_figures for c in self.controllers)
        ):
            # How high these gadgets are is known in a moment. This is called again with every view.
            if self._waits_until is None:
                self._waits_until = time.monotonic() + _FIRST_READINGS_S
            if time.monotonic() < self._waits_until:
                return
        untouched, self._just_made = self._just_made == self.settings.config.strips, ()
        if untouched and self.places.tight(strips):
            log.info("The groups do not fit one below another")
            config = self.settings.config
            wide = groups.arranged(config.strips, _uses_claude(), spread=True)
            self.settings.save(replace(config, strips=wide))

    def _arrange_groups(self) -> None:
        """What the settings window asks for, after the user confirmed it."""
        if not self.settings.keep_copy():
            self.settings_window.tell("The old settings could not be copied, so nothing was changed.")
            return
        self._make_groups(groups.arranged(self.settings.config.strips, _uses_claude()))

    def _groups_for_tray(self) -> list[tuple[str, bool]]:
        strips = self.settings.config.strips
        return [(groups.title(strips, i), self._seen(c)) for i, c in enumerate(self.controllers)]

    def _show_group(self, number: int, show: bool) -> None:
        """Show or hide one group, as the user asks in the tray menu."""
        strips = self.settings.config.strips
        if show and not self.shown:  # all are hidden: only this one comes back
            strips = tuple(replace(s, visible=i == number) for i, s in enumerate(strips))
        self.settings.save(replace(self.settings.config, strips=groups.change(strips, number, visible=show)))
        if show:
            self._overrule(self._cover_of(self.controllers[number]))
            self.set_shown(True, overrule=False)
            self._raise(self.controllers[number])
        self.tray.sync()

    # --- the tray menu --------------------------------------------------------------------------

    def _wanted(self, controller: StripController) -> bool:
        """Whether the user has this group shown, though something may cover it."""
        return self.shown and controller.config.visible

    def _seen(self, controller: StripController) -> bool:
        return self._wanted(controller) and not self._cover_of(controller).covered

    def _visible_to_user(self) -> bool:
        """Whether the tray offers to hide the groups rather than to show them."""
        return any(self._seen(c) for c in self.controllers)

    def _on_top(self) -> bool:
        return all(s.stays_on_top for s in self.settings.config.strips)

    def _set_on_top(self, on_top: bool) -> None:
        """On: every group that is behind or a normal window. Off: all go behind, as all were on top."""
        config = self.settings.config
        strips = tuple(
            replace(s, layer=Layer.TOP if on_top else Layer.BEHIND) if on_top != s.stays_on_top else s
            for s in config.strips
        )
        self.settings.save(replace(config, strips=strips))

    def _set_start_at_login(self, on: bool) -> None:
        autostart.set_enabled(on)
        self.tray.sync()  # which show what came of it
        self._inform_settings_window()

    def _apply(self, config: Config) -> None:
        self.service.set_config(config)
        self.calendar.set_config(config)
        self.claude.set_config(config)
        with self.places.held():
            self._match_controllers(config.strips)
            for controller, strip in zip(self.controllers, config.strips, strict=True):
                controller.set_config(strip)
        self._update()
        if self.settings_window is not None:
            self.settings_window.set_config(config)
            self._inform_settings_window()

    def _toggle_pin(self, name: str) -> None:
        from sys_stat_widgets.processes import toggle_pin

        self.settings.change(toggle_pin(self.settings.config, name))

    def set_shown(self, shown: bool, overrule: bool = True) -> None:
        """Show or hide all groups, as the user asks. Those hidden one by one stay hidden, unless all are."""
        if shown:
            self.presence.seen()  # someone asks, whatever message was missed
            strips = self.settings.config.strips
            if not any(s.visible for s in strips):
                strips = tuple(replace(s, visible=True) for s in strips)
                self.settings.save(replace(self.settings.config, strips=strips))
            if self.shown and overrule:
                for cover in self._covers.values():
                    self._overrule(cover)
        self.shown = shown
        self._update()
        if shown and overrule:
            self._raise(*self.controllers)
        self.tray.sync()

    def _raise(self, *controllers: StripController) -> None:
        """Only as the user asks. A group that comes back by itself, as after a full-screen app, keeps its place."""
        for controller in controllers:
            if self._seen(controller):
                controller.strip.rise()

    @staticmethod
    def _overrule(cover: _Cover) -> None:
        if cover.covered:  # hidden by us, not by the user, who wants it back
            cover.overruled, cover.covered = cover.found, False

    def _update(self) -> None:
        """Nothing is sampled or drawn while no group is shown or can be seen."""
        away = self.presence.away
        if self._visible_to_user() and not away:
            self.service.start()  # which can find a full-screen app and call this again
        else:
            self.service.stop()
        claude_ran = self.claude.running
        self._follow_claude()
        wanted = any(self._wanted(c) for c in self.controllers)
        if wanted and not away and not self.service.running:
            self._covered_timer.start()
        else:
            self._covered_timer.stop()
        with self.places.held():
            for controller in self.controllers:
                controller.show_as(self._wanted(controller), self._cover_of(controller).covered)
        if self.claude.running != claude_ran:  # whether Anthropic can be asked now
            self._inform_settings_window()

    # --- full-screen apps -----------------------------------------------------------------------

    def _cover_of(self, controller: StripController) -> _Cover:
        return self._covers.setdefault(controller.strip.home(), _Cover())

    def _follow_claude(self) -> None:
        """Its logs and limits are read only while one of its gadgets can be seen."""
        if self.service.running and any(self._seen(c) and c.shows_claude for c in self.controllers):
            self.claude.start()
        else:
            self.claude.stop()

    def _look_for_full_screen(self) -> None:
        """On every display that has groups."""
        changed = False
        looked: list[_Cover] = []
        for controller in self.controllers:
            cover = self._cover_of(controller)
            if self._wanted(controller) and not any(cover is c for c in looked):
                looked.append(cover)
                changed |= self._look_at(cover, controller.strip.backing.handle())
        if changed:
            self._update()
            self.tray.sync()

    def _look_at(self, cover: _Cover, hwnd: int) -> bool:
        """Whether an app went to full screen or ended it on the display that a strip is on."""
        found = self._full_screen_beside(hwnd)
        if cover.overruled:
            if found == cover.overruled:
                found = None
            elif found or not self._unchanged(cover.overruled):
                cover.overruled = None
        cover.found = found
        if bool(found) == cover.covered:
            return False
        cover.covered = bool(found)
        if found:
            log.info("Hidden while an app is full screen (%s)", found)
        else:
            log.info("Back after an app was full screen")
        return True

    def _desktop_event(self, event: Event) -> None:
        before = self.presence.away
        self.presence.note(event)
        if self.presence.away != before:
            if not before:
                self.service.stop()
                self.claude.stop()
                for controller in self.controllers:
                    controller.strip.go_back()
                    controller.hide_extras()
            # Not at once: Windows waits for an answer to its message.
            QTimer.singleShot(0, self, self._update)

    def _pointed_at(self, controller: StripController) -> None:
        for other in self.controllers:
            if other is not controller and (other.toolbar.isVisible() or other.flyout.isVisible()):
                other.hide_extras()
        self._user_seen()

    def _came_forward(self, controller: StripController) -> None:
        """To a group that was in front, another one is another window."""
        for other in self.controllers:
            if other is not controller:
                other.strip.go_back()

    def _user_seen(self) -> None:
        if self.presence.away:
            self.presence.seen()
            self._update()

    def open_settings(self, group: int | None = None) -> None:
        """With ``group`` chosen, or else the one that was."""
        if self.settings_window is None:
            from sys_stat_widgets.ui.settings import SettingsWindow
            from sys_stat_widgets.ui.tray import make_icon

            window = self.settings_window = SettingsWindow(self._float_place, self._drop_in_map)
            window.setWindowIcon(make_icon())
            window.changed.connect(self.settings.change)
            window.colors_tried.connect(self.service.try_colors)  # not saved, so quitting now changes nothing
            window.file_requested.connect(self.open_settings_file)
            window.start_at_login_toggled.connect(self._set_start_at_login)
            window.arrange_requested.connect(self._arrange_groups)
            card = window.google
            card.file_wanted.connect(self._choose_google_client)
            card.steps_wanted.connect(show_setup_steps)
            card.sign_in.connect(self.google.sign_in)
            card.canceled.connect(self.google.cancel)
            card.disconnected.connect(self.google.sign_out)
            card.calendar_toggled.connect(self.google.choose_calendar)
            window.link.added.connect(self.link.add)
            window.link.canceled.connect(self.link.cancel)
            window.link.removed.connect(self.link.remove)
            window.updates.check_wanted.connect(self.updates.check)
            window.updates.update_wanted.connect(self.updates.update)
            window.claude.line_wanted.connect(self.claude.connect_line)
            window.claude.line_unwanted.connect(self.claude.disconnect_line)
            window.claude.check_wanted.connect(self.claude.refresh)
            window.set_config(self.settings.config)
        window = self.settings_window
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        if group is not None:
            window.show_group(group)
        window.show()
        self._inform_settings_window()
        window.raise_()
        window.activateWindow()

    def _float_place(self, group: int) -> tuple[str, int, int]:
        return self.controllers[group].float_place()

    def _drop_in_map(self, group: int, display: str, edge: Edge, part: float) -> StripConfig:
        return self.places.drop(self.controllers[group].strip, display, edge, part)

    def _inform_settings_window(self) -> None:
        """Tell it what there is to choose from now."""
        window = self.settings_window
        if window is None or not window.isVisible():
            return
        from sys_stat_widgets.config import GadgetId
        from sys_stat_widgets.ui.displays import current_displays
        from sys_stat_widgets.ui.settings import Facts

        view, strips = self._view, [c.strip for c in self.controllers]
        gpus = view.topology.gpus if view else ()
        drives = view.reading.drives if view else ()
        empty = {GadgetId.GPU: not gpus, GadgetId.DRIVES: not view.drives} if view else {}
        window.set_facts(
            Facts(
                displays=current_displays(),
                gpus=tuple(g.name for g in gpus),
                adapters=tuple(a.name for a in self.service.network_adapters),
                drives=tuple(d.letter for d in drives),
                left_out=tuple(g for s in strips if s.takes_place for g in s.left_out),
                empty=tuple(g for g, nothing in empty.items() if nothing),
                blur_missing=any(s.backing.missing for s in strips),
                places=tuple(self.places.place_of(s) for s in strips),
                starts_at_login=autostart.is_enabled(),
                outlooks=self.calendar.outlooks,
                events_refused=self.calendar.refused,
                google=self.google.status(),
                link=self.link.status(),
                claude=self.claude.status(),
                update=self.updates.status(),
            )
        )

    def _choose_google_client(self) -> None:
        path = self._ask_for_file(self.settings_window)
        if path:
            self.google.choose_client(Path(path))

    def open_settings_file(self) -> None:
        self.settings.flush()
        if not Path(self.settings.path).exists():
            self.settings.save()
        self._opener(self.settings.path)

    def close(self) -> None:
        self.settings.flush()
        if self.settings_window is not None:
            self.settings_window.close()
        self._covered_timer.stop()
        self.service.close()
        self.claude.close()
        for controller in self.controllers:
            controller.close()
        self.google.close()
        self.link.close()
        self.updates.close()
        self.calendar.close()
        self.tray.hide()
        self.appbars.release()
        atexit.unregister(self.appbars.release)


def _uses_claude() -> bool:
    from sys_stat_widgets.claude import paths as claude_paths

    return claude_paths.claude_dir().is_dir()


def _log_uncaught(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.error("Unhandled exception", exc_info=(exc_type, exc, tb))


def _run() -> int:
    if QUIT_OPTION in sys.argv[1:]:
        qt = QCoreApplication.instance() or QCoreApplication(sys.argv)
        _ask_first(server_name(), _QUIT, wait_s=0)
        return 0
    qt = QApplication.instance() or QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    server = ensure_single_instance(qt)
    if server is None:
        log.info("sys-stat-widgets is already running; asked it to show")
        return 0
    try:
        app = App(qt)
        app.tray.quit_requested.connect(qt.quit)
        server.show_requested.connect(lambda: app.set_shown(True))
        server.quit_requested.connect(qt.quit)
        app.tray.show()
        app.set_shown(True)
        try:
            return qt.exec()
        finally:
            app.close()
    finally:
        server.close()


def show_startup_error(text: str, win32_box: Callable[[str], object] = win32_message_box) -> None:
    """Show ``text`` in a Qt message box; fall back to a Windows one if Qt can't start."""
    try:
        app = QApplication.instance() or QApplication(sys.argv)
        if not isinstance(app, QApplication):
            raise TypeError("a QCoreApplication can't show message boxes")
        QMessageBox.critical(None, TITLE, text)
    except Exception:
        log.warning("Qt could not show the startup error; using a Windows message box", exc_info=True)
        win32_box(text)


def main(notify: Callable[[str], object] = show_startup_error) -> None:
    """Run the app. A startup failure is logged and shown in a message box, as there is no console."""
    try:
        configure_logging()
        sys.excepthook = _log_uncaught  # otherwise errors in Qt slots are lost; the app keeps running
        code = _run()
    except Exception as error:
        log.exception("sys-stat-widgets failed")
        try:
            notify(startup_message(error))
        except Exception:
            log.exception("Could not show the startup error")
        sys.exit(1)
    sys.exit(code)


if __name__ == "__main__":
    main()
