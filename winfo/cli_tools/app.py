"""The app: the strip, its tray icon and a single running instance."""

import atexit
import getpass
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, Qt, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from winfo import paths
from winfo.config import Layer
from winfo.log import configure_logging
from winfo.startup_error import TITLE, startup_message, win32_message_box

if TYPE_CHECKING:
    from collections.abc import Callable

    from winfo.ui.settings import SettingsWindow

_SHOW = b"show"
_CONNECT_MS = 500
_NOTIFY_WAIT_S = 3.0  # how long a later launch keeps trying while the first is still starting
_RETRY_S = 0.1
LOCK_NAME = "winfo.lock"

log = logging.getLogger(__name__)


def server_name() -> str:
    """The single-instance pipe name for this Windows user: pipe names are shared by all users of a PC."""
    try:
        user = getpass.getuser()
    except OSError:
        user = "unknown"
    return f"winfo-{re.sub(r'[^A-Za-z0-9_-]', '_', user)}"


class InstanceServer(QLocalServer):
    """Emits ``show_requested`` when a later launch asks for the strip. Holds the instance lock until ``close``."""

    show_requested = Signal()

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
        if sock.bytesAvailable() and _SHOW in bytes(sock.readAll().data()):
            self.show_requested.emit()


def _ask_first_to_show(name: str) -> bool:
    """Send ``show`` to the running instance, retrying while it may still be starting its server."""
    deadline = time.monotonic() + _NOTIFY_WAIT_S
    while True:
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(_CONNECT_MS):
            sock.write(_SHOW)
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
        if not _ask_first_to_show(name):
            log.warning("Another winfo holds the lock but did not answer")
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


class App(QObject):
    """Everything that is visible, connected to the readings and the settings."""

    def __init__(self, parent: QObject | None = None, opener: Callable[[str], object] = open_file) -> None:
        super().__init__(parent)
        # Imported after the single-instance check, so a launch that only asks the first to show skips them.
        from winfo.sensors.sampler import Sampler
        from winfo.sensors.source import WindowsSource
        from winfo.service import SamplerService, Settings
        from winfo.ui.controller import StripController
        from winfo.ui.tray import Tray
        from winfo.win32.appbar import AppBar

        self._opener = opener
        self.settings = Settings(parent=self)
        self.service = SamplerService(Sampler(WindowsSource()), parent=self)
        self.appbar = AppBar(paths.reserved_space_path())
        self.appbar.recover()
        atexit.register(self.appbar.release)  # in case the app ends without closing its windows
        self.controller = StripController(appbar=self.appbar, parent=self)
        self.shown = False
        self.settings_window: SettingsWindow | None = None  # made when it is first opened
        self.tray = Tray(lambda: self.shown, self._on_top)

        self.settings.changed.connect(self._apply)
        self.service.updated.connect(self.controller.show_view)
        self.service.updated.connect(lambda _view: self._inform_settings_window())
        self.controller.config_changed.connect(self.settings.change_strip)
        self.controller.settings_requested.connect(self.open_settings)
        self.controller.watch_displays()
        self.tray.toggle_requested.connect(lambda: self.set_shown(not self.shown))
        self.tray.on_top_toggled.connect(self.controller.set_on_top)
        self.tray.settings_requested.connect(self.open_settings)
        self._apply(self.settings.config)

    def _on_top(self) -> bool:
        return self.settings.config.strips[0].effective_layer is not Layer.BEHIND

    def _apply(self, config) -> None:
        self.service.set_config(config)
        self.controller.set_config(config.strips[0])
        if self.settings_window is not None:
            self.settings_window.set_config(config)
            self._inform_settings_window()

    def set_shown(self, shown: bool) -> None:
        """Nothing is sampled while the strip is hidden."""
        self.shown = shown
        if shown:
            self.service.start()
        else:
            self.service.stop()
        self.controller.set_visible(shown)
        self.tray.sync()

    def open_settings(self) -> None:
        if self.settings_window is None:
            from winfo.ui.settings import SettingsWindow
            from winfo.ui.tray import make_icon

            window = self.settings_window = SettingsWindow(self.controller.float_place)
            window.setWindowIcon(make_icon())
            window.changed.connect(self.settings.change)
            window.file_requested.connect(self.open_settings_file)
            window.set_config(self.settings.config)
        window = self.settings_window
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        self._inform_settings_window()
        window.raise_()
        window.activateWindow()

    def _inform_settings_window(self) -> None:
        """Tell it what there is to choose from now."""
        window = self.settings_window
        if window is None or not window.isVisible():
            return
        from winfo.config import GadgetId
        from winfo.ui.displays import current_displays
        from winfo.ui.settings import Facts

        view, strip = self.controller.view, self.controller.strip
        gpus = view.topology.gpus if view else ()
        drives = view.reading.drives if view else ()
        empty = {GadgetId.GPU: not gpus, GadgetId.DRIVES: not view.drives} if view else {}
        window.set_facts(
            Facts(
                displays=current_displays(),
                gpus=tuple(g.name for g in gpus),
                adapters=tuple(a.name for a in self.service.network_adapters),
                drives=tuple(d.letter for d in drives),
                left_out=strip.left_out,
                empty=tuple(g for g, nothing in empty.items() if nothing),
                blur_missing=strip.backing.missing,
            )
        )

    def open_settings_file(self) -> None:
        self.settings.flush()
        if not Path(self.settings.path).exists():
            self.settings.save()
        self._opener(self.settings.path)

    def close(self) -> None:
        self.settings.flush()
        if self.settings_window is not None:
            self.settings_window.close()
        self.service.close()
        self.controller.close()
        self.tray.hide()
        self.appbar.release()
        atexit.unregister(self.appbar.release)


def _log_uncaught(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.error("Unhandled exception", exc_info=(exc_type, exc, tb))


def _run() -> int:
    qt = QApplication.instance() or QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    server = ensure_single_instance(qt)
    if server is None:
        log.info("winfo is already running; asked it to show")
        return 0
    try:
        app = App(qt)
        app.tray.quit_requested.connect(qt.quit)
        server.show_requested.connect(lambda: app.set_shown(True))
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
        log.exception("winfo failed")
        try:
            notify(startup_message(error))
        except Exception:
            log.exception("Could not show the startup error")
        sys.exit(1)
    sys.exit(code)


if __name__ == "__main__":
    main()
