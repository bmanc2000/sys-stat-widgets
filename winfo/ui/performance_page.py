"""The page of the settings window about processes, drives, the graphics card and the network."""

from dataclasses import replace
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QPainter, QPolygonF
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from winfo.config import GRAPH_MINUTES, TOP_PROCESSES, Config
from winfo.processes import toggle_pin
from winfo.ui.designs.base import shortened
from winfo.ui.designs.process_list import star
from winfo.ui.frosted import FONT_SIZE, Button, CheckBox, Choices, ComboBox, heading, note
from winfo.ui.painting import painting
from winfo.ui.theme import font_for
from winfo.view import MAX_DRIVES

if TYPE_CHECKING:
    from collections.abc import Iterable

_DRIVES_PER_ROW = 3
_NAME_WIDTH = 190  # of a pinned program; more is cut


class PerformancePage(QWidget):
    changed = Signal(object)  # a Config

    def __init__(self) -> None:
        super().__init__()
        self._config = Config()
        self._letters: tuple[str, ...] = ()  # of the drives there are
        self._gpus: tuple[str, ...] = ()
        self._adapters: tuple[str, ...] = ()
        self.unpin_buttons: dict[str, Button] = {}
        self.drive_boxes: dict[str, CheckBox] = {}

        self.top = Choices({n: str(n) if n else "None" for n in TOP_PROCESSES})
        self.top.setAccessibleName("Processes to list")
        self.top.chosen.connect(lambda count: self._change(top_processes=count))
        self._pins = QVBoxLayout()
        self._pins.setSpacing(4)
        self.pin_note = note("Click a process in a list to pin it.")
        self.minutes = Choices({n: f"{n} minute{'s' if n > 1 else ''}" for n in GRAPH_MINUTES})
        self.minutes.setAccessibleName("Graphs show")
        self.minutes.chosen.connect(self._choose_minutes)

        self.usual_drives = CheckBox("The first six, also later ones")
        self.usual_drives.clicked.connect(self._usual_drives_clicked)
        self._drive_grid = QGridLayout()
        self._drive_grid.setColumnStretch(_DRIVES_PER_ROW, 1)
        self.gpu, self.network = ComboBox(), ComboBox()
        for box, name in ((self.gpu, "Graphics card"), (self.network, "Network")):
            box.setAccessibleName(name)
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(12)  # long names must not make the window wide
        self.gpu.activated.connect(lambda _: self._change(gpu=self.gpu.currentData()))
        self.network.activated.connect(lambda _: self._change(network=self.network.currentData()))

        left, right = _Column(), _Column()
        left.part("Processes to list", self.top)
        left.part("Pinned processes", self._pins, self.pin_note)
        left.part("Graphs show", self.minutes)
        right.part("Drives", self.usual_drives, self._drive_grid)
        right.part("Graphics card", self.gpu)
        right.part("Network", self.network)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(26)
        for column in (left, right):
            column.addStretch()
            line.addLayout(column, 1)
        self._fill()

    # --- from the app -------------------------------------------------------------------------

    def set_config(self, config: Config) -> None:
        if config != self._config:
            self._config = config
            self._fill()

    def set_choices(self, gpus: tuple[str, ...], adapters: tuple[str, ...], drives: tuple[str, ...]) -> None:
        """What this PC has now, by name."""
        if (gpus, adapters, drives) != (self._gpus, self._adapters, self._letters):
            self._gpus, self._adapters, self._letters = gpus, adapters, drives
            self._fill()

    # --- what the user does -------------------------------------------------------------------

    def _change(self, **values: object) -> None:
        self._apply(replace(self._config, **values))

    def _apply(self, config: Config) -> None:
        if config != self._config:
            self._config = config
            self._fill()
            self.changed.emit(config)

    def _choose_minutes(self, minutes: int) -> None:
        self._change(strips=tuple(replace(s, graph_minutes=minutes) for s in self._config.strips))

    def _drive_toggled(self, letter: str, on: bool) -> None:
        before = self._chosen_drives()
        chosen = [d for d in before if d != letter]
        if on:
            chosen.append(letter)
            if list(before) == sorted(before):  # otherwise the order was written by hand
                chosen.sort()
        self._change(drives=tuple(chosen))

    def _usual_drives_clicked(self, on: bool) -> None:
        self._change(drives=() if on else self._chosen_drives())
        self._fill()  # without any drive to choose nothing has changed

    def _chosen_drives(self) -> tuple[str, ...]:
        return self._config.drives or self._letters[:MAX_DRIVES]

    # --- showing the settings -----------------------------------------------------------------

    def _fill(self) -> None:
        config = self._config
        self.top.set_value(config.top_processes)
        minutes = {s.graph_minutes for s in config.strips}
        self.minutes.set_value(minutes.pop() if len(minutes) == 1 else None)
        self._fill_pins()
        self._fill_drives()
        _fill_names(self.gpu, "The busiest", self._gpus, config.gpu)
        _fill_names(self.network, "All connected", self._adapters, config.network)

    def _fill_pins(self) -> None:
        names = self._config.pinned_processes
        if names != tuple(self.unpin_buttons):
            while row := self._pins.takeAt(0):
                row.widget().hide()
                row.widget().deleteLater()
            self.unpin_buttons = {}
            for name in names:
                row = QWidget()
                line = QHBoxLayout(row)
                line.setContentsMargins(0, 0, 0, 0)
                label = QLabel(shortened(name, _NAME_WIDTH, FONT_SIZE))
                label.setTextFormat(Qt.TextFormat.PlainText)  # it can be anything
                label.setFont(font_for(name, FONT_SIZE))
                button = Button("Unpin")
                button.setAccessibleName(f"Unpin {name}")
                button.clicked.connect(lambda _on, n=name: self._apply(toggle_pin(self._config, n)))
                line.addWidget(_Star())
                line.addWidget(label, 1)
                line.addWidget(button)
                self._pins.addWidget(row)
                self.unpin_buttons[name] = button
        self.pin_note.setVisible(not names)

    def _fill_drives(self) -> None:
        letters = sorted({*self._letters, *self._config.drives})
        if letters != list(self.drive_boxes):
            for box in self.drive_boxes.values():
                box.hide()
                box.deleteLater()
            self.drive_boxes = {}
            for n, letter in enumerate(letters):
                box = CheckBox(letter)
                box.toggled.connect(lambda on, d=letter: self._drive_toggled(d, on))
                self._drive_grid.addWidget(box, *divmod(n, _DRIVES_PER_ROW))
                self.drive_boxes[letter] = box
        self.usual_drives.setChecked(not self._config.drives)
        chosen = self._chosen_drives()
        shown = sum(d in self._letters for d in chosen)
        for letter, box in self.drive_boxes.items():
            with QSignalBlocker(box):
                box.setChecked(letter in chosen)
            # The last one can't be turned off; that is what turning off the gadget is for.
            box.setEnabled(len(chosen) > 1 if letter in chosen else shown < MAX_DRIVES)
            box.setToolTip("" if letter in self._letters else "Not connected now")


class _Column(QVBoxLayout):
    def __init__(self) -> None:
        super().__init__()
        self.setSpacing(6)

    def part(self, title: str, *contents: QWidget | QVBoxLayout | QGridLayout) -> None:
        if self.count():
            self.addSpacing(8)
        self.addWidget(heading(title))
        for each in contents:
            if isinstance(each, QWidget):
                self.addWidget(each)
            else:
                self.addLayout(each)


class _Star(QWidget):
    """The same mark as in the lists."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(14, 14)

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.window().look.ink)
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in star(7, 7, 6.5).points]))


def _fill_names(box: QComboBox, automatic: str, names: Iterable[str], chosen: str) -> None:
    """A chosen name that is not among them is listed too, as it may be back tomorrow."""
    items = [(automatic, ""), *((name, name) for name in dict.fromkeys(names))]
    if chosen not in (value for _, value in items):
        items.append((f"{chosen} (not found)", chosen))
    if items != [(box.itemText(i), box.itemData(i)) for i in range(box.count())]:
        box.clear()
        for text, value in items:
            box.addItem(text, value)
        box.setFont(font_for("".join(text for text, _ in items), FONT_SIZE))  # Windows names things in its own language
    box.setCurrentIndex([value for _, value in items].index(chosen))
