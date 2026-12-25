"""What runs in the background: taking a sample every second, and keeping the settings file and the app in step."""

import logging
import time
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from winfo.config import Config, ConfigFile
from winfo.history import Trace
from winfo.model import History, Reading
from winfo.view import View
from winfo.win32.localtime import local_now

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from winfo.config import StripConfig
    from winfo.sensors.sampler import Sampler
    from winfo.sensors.topology import NetworkAdapter

log = logging.getLogger(__name__)

_AFTER_THE_SECOND_MS = 60  # Qt's timers may be up to 5% early; this keeps every tick within its own second
_RETRY_READING_MS = 5000
_SAVE_AFTER_MS = 400


class SamplerService(QObject):
    """While started, emits a new ``View`` just after every full second."""

    updated = Signal(object)

    def __init__(
        self, sampler: Sampler, now: Callable[[], datetime] = local_now, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._sampler = sampler
        self._now = now
        self._config = Config()
        self._history = History()
        self._trace = Trace()
        self._failed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)

    def set_config(self, config: Config) -> None:
        self._config = config
        self._sampler.pinned_gpu = config.gpu
        self._sampler.pinned_network = config.network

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
        self.updated.emit(
            View(
                now=self._now(),
                topology=self._sampler.topology,
                history=self._history,
                drive_letters=self._config.drives,
                second_hand=self._config.strips[0].second_hand,
                trace=self._trace,
            )
        )

    def _sample(self) -> Reading:
        try:
            reading = self._sampler.sample()
        except Exception:
            if not self._failed:
                log.exception("Taking a sample failed")
            self._failed = True
            # Everything unknown, rather than the last values. The drives stay listed, so that the strip keeps its size.
            before = self._history.latest
            drives = tuple(replace(d, read=None, write=None) for d in before.drives) if before else ()
            return Reading(time=time.monotonic(), drives=drives)
        self._failed = False
        return reading


def _until_next_second(now: datetime) -> int:
    return 1000 - now.microsecond // 1000 + _AFTER_THE_SECOND_MS


class Settings(QObject):
    """The current settings. Applies edits made to the file by hand, and saves changes made in the app."""

    changed = Signal(object)  # a Config

    def __init__(self, file: ConfigFile | None = None, delay_ms: int = 300, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._file = file or ConfigFile()
        self.config = self._file.load()
        self._unsaved = False  # the last save failed, so the file lacks something
        # Editors often save by replacing the file, which shows up as a change to its folder. The delay lets them end.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(lambda: self._reload())
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(_SAVE_AFTER_MS)
        self._save_timer.timeout.connect(self.save)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._timer.start)
        self._watcher.directoryChanged.connect(self._timer.start)
        self._retry_timer = QTimer(self)  # one, however often it is started
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(_RETRY_READING_MS)
        self._retry_timer.timeout.connect(lambda: self._reload(tries=1))
        self._watch()
        self._retry_if_unread()

    def _retry_if_unread(self) -> None:
        if self._file.unread:
            self._retry_timer.start()
        else:
            self._retry_timer.stop()

    @property
    def path(self) -> str:
        return str(self._file.path)

    def _watch(self) -> None:
        for path, watched in (
            (self._file.path, self._watcher.files),
            (self._file.path.parent, self._watcher.directories),
        ):
            if path.exists() and path.as_posix() not in watched():
                self._watcher.addPath(path.as_posix())

    def _reload(self, tries: int = 5) -> None:
        self._watch()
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

    def change_strip(self, strip: StripConfig) -> None:
        self.save(replace(self.config, strips=(strip, *self.config.strips[1:])))

    def change(self, config: Config) -> None:
        """Apply at once and save a moment later, as a slider changes many times a second."""
        self._apply(config)
        self._save_timer.start()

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
        self._watch()
