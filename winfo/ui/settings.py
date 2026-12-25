"""The settings window: an ordinary window in Windows' own look. Every change applies at once and is saved."""

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from winfo import calendars, placement
from winfo.calendars import Outlooks
from winfo.config import OPACITY_RANGE, Align, CalendarApp, Config, Design, Edge, GadgetId, Layer, StripConfig, Theme
from winfo.ui.designs import get_design
from winfo.ui.painting import painting
from winfo.ui.toolbar import LAYER_NAMES
from winfo.view import MAX_DRIVES

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from PySide6.QtGui import QWheelEvent

    from winfo.placement import Display

GADGET_NAMES = {
    GadgetId.CLOCK: "Clock",
    GadgetId.CALENDAR: "Calendar",
    GadgetId.CPU: "CPU",
    GadgetId.MEMORY: "Memory",
    GadgetId.GPU: "GPU",
    GadgetId.DRIVES: "Drives",
    GadgetId.NETWORK: "Network",
}
_DESIGN_NAMES = {Design.SLIVER: "Sliver", Design.DIALS: "Dials", Design.PANELS: "Panels"}
_EDGE_NAMES = {
    Edge.LEFT: "Left",
    Edge.RIGHT: "Right",
    Edge.TOP: "Top",
    Edge.BOTTOM: "Bottom",
    Edge.FLOAT: "Float free",
}
_ALIGN_NAMES = {
    True: {Align.START: "Top", Align.MIDDLE: "Middle", Align.END: "Bottom"},  # upright
    False: {Align.START: "Left", Align.MIDDLE: "Middle", Align.END: "Right"},
}
_CALENDAR_NAMES = {
    CalendarApp.AUTOMATIC: "Automatic",
    CalendarApp.GOOGLE: "Google Calendar",
    CalendarApp.OUTLOOK: "Outlook app",
    CalendarApp.OUTLOOK_WEB: "Outlook on the web",
}
_THEME_NAMES = {Theme.DARK: "Dark", Theme.LIGHT: "Light"}
_NOTHING_TO_SHOW = {
    GadgetId.GPU: "GPU is hidden because Windows reports no graphics card.",
    GadgetId.DRIVES: "Drives is hidden because there is no drive to show.",
}
_WIDTH = 460
_LARGEST = 0.9  # of the display's height
_DRIVES_PER_ROW = 6


@dataclass(frozen=True, slots=True)
class Facts:
    """What this PC offers to choose from, and how the strip came out."""

    displays: tuple[Display, ...] = ()
    gpus: tuple[str, ...] = ()
    adapters: tuple[str, ...] = ()
    drives: tuple[str, ...] = ()
    left_out: tuple[GadgetId, ...] = ()  # for lack of room
    empty: tuple[GadgetId, ...] = ()  # this PC has nothing to show in them
    blur_missing: bool = False
    starts_at_login: bool = False
    outlooks: Outlooks = field(default_factory=Outlooks)
    events_refused: bool = False


class SettingsWindow(QWidget):
    changed = Signal(object)  # a Config
    file_requested = Signal()
    start_at_login_toggled = Signal(bool)

    def __init__(self, float_place: Callable[[], tuple[str, int, int]]) -> None:
        """``float_place`` gives the display and position for a strip that is undocked here."""
        super().__init__()
        self.setWindowTitle("winfo settings")
        self._float_place = float_place
        self._config = Config()
        self._facts = Facts()
        self._drive_boxes: dict[str, QCheckBox] = {}

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(20, 16, 20, 20)
        column.setSpacing(6)
        for title, section in (
            ("Design", self._design_section()),
            ("Dock to", self._place_section()),
            ("Layer", self._layer_section()),
            ("Glass", self._glass_section()),
            ("Gadgets", self._gadget_section()),
            ("Calendar", self._calendar_section()),
            ("Readings", self._reading_section()),
        ):
            label = QLabel(title)
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            column.addWidget(label)
            column.addWidget(section)
            column.addSpacing(8)
        self.start_at_login = QCheckBox("Start winfo at login")
        self.start_at_login.toggled.connect(self.start_at_login_toggled)
        column.addWidget(self.start_at_login)
        column.addSpacing(8)
        self.file_button = QPushButton("Edit settings file")
        self.file_button.clicked.connect(self.file_requested)
        column.addWidget(self.file_button, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(content)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(scroll)
        self._content = content
        self._fill()

    @override
    def sizeHint(self) -> QSize:
        wanted = self._content.sizeHint()
        room = self.screen().availableGeometry().height() * _LARGEST
        return QSize(max(_WIDTH, wanted.width() + 20), round(min(wanted.height() + 4, room)))

    # --- from the app -------------------------------------------------------------------------

    def set_config(self, config: Config) -> None:
        if config != self._config:
            self._config = config
            self._fill()

    def set_facts(self, facts: Facts) -> None:
        if facts != self._facts:
            self._facts = facts
            self._fill()
        with QSignalBlocker(self.start_at_login):  # even if nothing changed: turning it on may have failed
            self.start_at_login.setChecked(facts.starts_at_login)

    # --- sections -----------------------------------------------------------------------------

    def _design_section(self) -> QWidget:
        section = QWidget()
        grid = QGridLayout(section)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(1, 1)
        group = QButtonGroup(section)
        widest = max(get_design(d).thickness for d in Design)
        self.designs: dict[Design, QRadioButton] = {}
        for row, design in enumerate(sorted(Design, key=lambda d: get_design(d).thickness)):
            button = QRadioButton(_DESIGN_NAMES[design])
            button.toggled.connect(lambda on, d=design: on and self._change(design=d))
            group.addButton(button)
            thickness = get_design(design).thickness
            grid.addWidget(button, row, 0)
            grid.addWidget(_Bar(thickness / widest), row, 1)
            grid.addWidget(QLabel(f"{thickness} px wide"), row, 2)
            self.designs[design] = button
        return section

    def _place_section(self) -> QWidget:
        self.display = _ComboBox()
        self.display.setAccessibleName("Display")
        self.display.activated.connect(lambda _: self._change(display=self.display.currentData()))
        self.edge = _Choices(_EDGE_NAMES)
        self.edge.chosen.connect(self._choose_edge)
        self.align = _Choices(_ALIGN_NAMES[True])
        self.align.setAccessibleName("Where along the edge")
        self.align.chosen.connect(lambda align: self._change(align=align, along=0.5))
        self.along = _Slider(Qt.Orientation.Horizontal)
        self.along.setAccessibleName("Position along the edge")
        self.along.setRange(0, 100)
        self.along.setPageStep(10)
        self.along.valueChanged.connect(self._slide_along)
        return _stacked(self.display, self.edge, self.align, _row("Position", self.along))

    def _layer_section(self) -> QWidget:
        self.layer = _Choices({Layer.TOP: "On top", Layer.BEHIND: "Behind windows", Layer.RESERVE: "Reserve space"})
        for layer, button in self.layer.buttons.items():
            button.setToolTip(LAYER_NAMES[layer])
        self.layer.chosen.connect(lambda layer: self._change(layer=layer))
        self.layer_note = _note("Maximized windows stop beside the strip.")
        return _stacked(self.layer, self.layer_note)

    def _glass_section(self) -> QWidget:
        self.theme = _Choices(_THEME_NAMES)
        self.theme.chosen.connect(lambda theme: self._change(theme=theme))
        self.transparency = _Slider(Qt.Orientation.Horizontal)
        self.transparency.setAccessibleName("Transparency")
        self.transparency.setRange(*(round(100 - 100 * v) for v in reversed(OPACITY_RANGE)))
        self.transparency.setPageStep(5)
        self.transparency.valueChanged.connect(lambda v: self._change(opacity=round(1 - v / 100, 2)))
        self.blur = QCheckBox("Blur")
        self.blur.toggled.connect(lambda on: self._change(blur=on))
        self.blur_note = _note(
            "Windows does not show blur now. It needs Windows 11, with transparency effects turned on in "
            "Settings, Personalization, Colors."
        )
        return _stacked(self.theme, _row("Transparency", self.transparency, self.blur), self.blur_note)

    def _gadget_section(self) -> QWidget:
        self.gadgets = QListWidget()
        self.gadgets.setAccessibleName("Gadgets")
        self.gadgets.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.gadgets.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for gadget in GadgetId:
            item = QListWidgetItem(GADGET_NAMES[gadget])
            item.setData(Qt.ItemDataRole.UserRole, gadget)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            item.setCheckState(Qt.CheckState.Checked)
            self.gadgets.addItem(item)
        height = self.gadgets.sizeHintForRow(0) * self.gadgets.count() + 2 * self.gadgets.frameWidth()
        self.gadgets.setFixedHeight(height + 4)
        self.gadgets.itemChanged.connect(self._gadgets_changed)
        self.gadgets.model().rowsMoved.connect(self._gadgets_changed)
        self.gadgets.currentRowChanged.connect(self._sync_move_buttons)
        self.up, self.down = QPushButton("Move up"), QPushButton("Move down")
        self.up.clicked.connect(lambda: self._move_gadget(-1))
        self.down.clicked.connect(lambda: self._move_gadget(1))
        self.second_hand = QCheckBox("Second hand on clock")
        self.second_hand.toggled.connect(lambda on: self._change(second_hand=on))
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.up)
        line.addWidget(self.down)
        line.addStretch()
        line.addWidget(self.second_hand)
        self.gadget_note = _note("")
        return _stacked(self.gadgets, row, self.gadget_note)

    def _calendar_section(self) -> QWidget:
        self.calendar = _ComboBox()
        self.calendar.setAccessibleName("Open dates in")
        for app, name in _CALENDAR_NAMES.items():
            self.calendar.addItem(name, app)
        self.calendar.activated.connect(
            lambda _: self._change_config(calendar=CalendarApp(self.calendar.currentData()))
        )
        self.events = QCheckBox("Show events from Outlook")
        self.events.toggled.connect(lambda on: self._change_config(outlook_events=on))
        self.calendar_note = _note("")
        return _stacked(_row("Open dates in", self.calendar), self.events, self.calendar_note)

    def _reading_section(self) -> QWidget:
        section = QWidget()
        form = QFormLayout(section)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.gpu, self.network = _ComboBox(), _ComboBox()
        for box in (self.gpu, self.network, self.display):  # long names must not make the window wide
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(20)
        self.gpu.activated.connect(lambda _: self._change_config(gpu=self.gpu.currentData()))
        self.network.activated.connect(lambda _: self._change_config(network=self.network.currentData()))
        self.usual_drives = QCheckBox("The first six, also those added later")
        self.usual_drives.clicked.connect(self._usual_drives_clicked)
        boxes = QWidget()
        self._drive_grid = QGridLayout(boxes)
        self._drive_grid.setContentsMargins(0, 0, 0, 0)
        self._drive_grid.setColumnStretch(_DRIVES_PER_ROW, 1)
        form.addRow("GPU", self.gpu)
        form.addRow("Network", self.network)
        form.addRow("Drives", _stacked(self.usual_drives, boxes))
        return section

    # --- what the user does -------------------------------------------------------------------

    def _change(self, **values: object) -> None:
        self._change_config(strips=(replace(self._strip, **values), *self._config.strips[1:]))

    def _change_config(self, **values: object) -> None:
        config = replace(self._config, **values)
        if config != self._config:
            self._config = config
            self._fill()
            self.changed.emit(config)

    @property
    def _strip(self) -> StripConfig:
        return self._config.strips[0]

    def _choose_edge(self, edge: Edge) -> None:
        if edge is Edge.FLOAT and self._strip.edge is not Edge.FLOAT:
            display, x, y = self._float_place()
            self._change(edge=edge, display=display, x=x, y=y)
        else:
            self._change(edge=edge)

    def _slide_along(self, percent: int) -> None:
        align = {0: Align.START, 50: Align.MIDDLE, 100: Align.END}.get(percent, Align.FREE)
        self._change(align=align, along=percent / 100 if align is Align.FREE else 0.5)

    def _listed_gadgets(self) -> list[tuple[GadgetId, bool]]:
        items = (self.gadgets.item(row) for row in range(self.gadgets.count()))
        return [
            (GadgetId(item.data(Qt.ItemDataRole.UserRole)), item.checkState() == Qt.CheckState.Checked)
            for item in items
        ]

    def _gadgets_changed(self, *_: object) -> None:
        listed = self._listed_gadgets()
        self._change(order=tuple(g for g, _ in listed), hidden=tuple(g for g, on in listed if not on))

    def _move_gadget(self, by: int) -> None:
        row = self.gadgets.currentRow()
        if row < 0 or not 0 <= row + by < self.gadgets.count():
            return
        with QSignalBlocker(self.gadgets):
            self.gadgets.insertItem(row + by, self.gadgets.takeItem(row))
            self.gadgets.setCurrentRow(row + by)
        self._gadgets_changed()
        self._sync_move_buttons()

    def _sync_move_buttons(self, *_: object) -> None:
        row = self.gadgets.currentRow()
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.gadgets.count() - 1)

    def _drive_toggled(self, letter: str, on: bool) -> None:
        before = self._chosen_drives()
        chosen = [d for d in before if d != letter]
        if on:
            chosen.append(letter)
            if list(before) == sorted(before):  # otherwise the order was written by hand
                chosen.sort()
        self._change_config(drives=tuple(chosen))

    def _usual_drives_clicked(self, on: bool) -> None:
        self._change_config(drives=() if on else self._chosen_drives())
        self._fill()  # without any drive to choose nothing has changed

    def _chosen_drives(self) -> tuple[str, ...]:
        """In the settings there may be more than six: those not connected leave room for others."""
        return self._config.drives or self._facts.drives[:MAX_DRIVES]

    # --- showing the settings -----------------------------------------------------------------

    def _fill(self) -> None:
        """Show the settings as they are, without taking that for a change by the user."""
        strip, facts = self._strip, self._facts
        inputs = (
            *(*self.designs.values(), self.along, self.transparency, self.blur, self.second_hand),
            *(self.gadgets, self.display, self.gpu, self.network, self.calendar, self.events),
        )
        blockers = [QSignalBlocker(widget) for widget in inputs]
        self.designs[strip.design].setChecked(True)
        self._fill_displays()
        self.edge.set_value(strip.edge)
        self.layer.set_value(strip.effective_layer)
        docked = strip.edge is not Edge.FLOAT
        self.align.setEnabled(docked)
        self.align.rename(_ALIGN_NAMES[placement.is_vertical(strip.edge)])
        self.align.set_value(strip.align)
        self.along.setEnabled(docked)
        named = {Align.START: 0, Align.MIDDLE: 50, Align.END: 100}
        self.along.setValue(named.get(strip.align, round(100 * strip.along)))
        self.layer.buttons[Layer.RESERVE].setEnabled(docked)
        self.layer_note.setText(
            "Reserve space: maximized windows stop beside the strip."
            if docked
            else "Reserve space needs a strip that is docked to an edge."
        )
        self.theme.set_value(strip.theme)
        self.transparency.setValue(round(100 - 100 * strip.opacity))
        self.blur.setChecked(strip.blur)
        self.blur_note.setVisible(facts.blur_missing)
        self._fill_gadgets()
        self.second_hand.setChecked(strip.second_hand)
        _fill_names(self.gpu, "The busiest", facts.gpus, self._config.gpu)
        _fill_names(self.network, "All connected", facts.adapters, self._config.network)
        self._fill_drives()
        self._fill_calendar()
        del blockers

    def _fill_displays(self) -> None:
        displays = [
            (f"{n}: {d.name or d.identity}, {round(d.area.width * d.pixels)} x {round(d.area.height * d.pixels)}", d)
            for n, d in enumerate(self._facts.displays, 1)
        ]
        items = [("Main display", ""), *((text, d.identity) for text, d in displays)]
        found = placement.match_display(self._facts.displays, self._strip.display)
        chosen = found.identity if found else self._strip.display
        _fill_box(self.display, items, chosen, "Another display, not connected now")

    def _fill_gadgets(self) -> None:
        strip, facts = self._strip, self._facts
        if self._listed_gadgets() != [(g, g not in strip.hidden) for g in strip.order]:
            current = self.gadgets.currentItem()
            items = {g: self.gadgets.takeItem(0) for g, _ in self._listed_gadgets()}
            for gadget in strip.order:
                item = items[gadget]
                shown = gadget not in strip.hidden
                item.setCheckState(Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked)
                self.gadgets.addItem(item)
            self.gadgets.setCurrentItem(current)
        notes = [_NOTHING_TO_SHOW[g] for g in facts.empty if g in strip.shown and g in _NOTHING_TO_SHOW]
        if facts.left_out:
            names = ", ".join(GADGET_NAMES[g] for g in facts.left_out)
            where = "on this display" if strip.edge is Edge.FLOAT else "along this edge"
            notes.append(f"Left out because there is no room {where}: {names}.")
        self.gadget_note.setText("\n".join(notes))
        self.gadget_note.setVisible(bool(notes))
        self._sync_move_buttons()

    def _fill_calendar(self) -> None:
        app, outlooks = self._config.calendar, self._facts.outlooks
        self.calendar.setCurrentIndex(list(_CALENDAR_NAMES).index(app))
        possible = calendars.events_possible(calendars.opens(app, outlooks), outlooks)
        self.events.setEnabled(possible)
        self.events.setChecked(possible and self._config.outlook_events)
        self.calendar_note.setText(
            calendars.explain(app, outlooks, self._config.outlook_events, self._facts.events_refused)
        )

    def _fill_drives(self) -> None:
        letters = sorted({*self._facts.drives, *self._config.drives})
        if letters != list(self._drive_boxes):
            for box in self._drive_boxes.values():
                box.hide()
                box.deleteLater()
            self._drive_boxes = {}
            for n, letter in enumerate(letters):
                box = QCheckBox(letter)
                box.toggled.connect(lambda on, d=letter: self._drive_toggled(d, on))
                self._drive_grid.addWidget(box, *divmod(n, _DRIVES_PER_ROW))
                self._drive_boxes[letter] = box
        self.usual_drives.setChecked(not self._config.drives)
        chosen = self._chosen_drives()
        shown = sum(d in self._facts.drives for d in chosen)
        for letter, box in self._drive_boxes.items():
            with QSignalBlocker(box):
                box.setChecked(letter in chosen)
            # The last one can't be turned off; that is what turning off the gadget is for.
            box.setEnabled(len(chosen) > 1 if letter in chosen else shown < MAX_DRIVES)
            connected = letter in self._facts.drives
            box.setToolTip("" if connected else "Not connected now")


# --- parts ------------------------------------------------------------------------------------


class _ComboBox(QComboBox):
    """Leaves the wheel to the page, unless the user is working with it."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not by the wheel

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class _Slider(QSlider):
    """The same."""

    def __init__(self, orientation: Qt.Orientation) -> None:
        super().__init__(orientation)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class _Choices(QWidget):
    """Buttons beside each other, of which one is pressed."""

    chosen = Signal(object)

    def __init__(self, names: dict) -> None:
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self._group = QButtonGroup(self)
        self.buttons: dict[object, QPushButton] = {}
        for value, name in names.items():
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(lambda _on, v=value: self.chosen.emit(v))
            self._group.addButton(button)
            line.addWidget(button, 1)
            self.buttons[value] = button

    def rename(self, names: dict) -> None:
        for value, name in names.items():
            self.buttons[value].setText(name)

    def set_value(self, value: object) -> None:
        """A value without a button leaves none of them pressed."""
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == value)
        self._group.setExclusive(True)


class _Bar(QWidget):
    """How wide a design is, compared with the widest."""

    def __init__(self, part: float) -> None:
        super().__init__()
        self._part = part
        self.setMinimumSize(120, 10)

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.palette().color(QPalette.ColorRole.Accent))
            p.drawRoundedRect(QRectF(0, self.height() / 2 - 5, self.width() * self._part, 10), 3, 3)


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


def _row(label: str, widget: QWidget, *more: QWidget) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(QLabel(label))
    line.addWidget(widget, 1)
    for each in more:
        line.addSpacing(12)
        line.addWidget(each)
    return row


def _stacked(*widgets: QWidget) -> QWidget:
    section = QWidget()
    column = QVBoxLayout(section)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(6)
    for widget in widgets:
        column.addWidget(widget)
    return section


def _fill_names(box: QComboBox, automatic: str, names: Iterable[str], chosen: str) -> None:
    items = [(automatic, ""), *((name, name) for name in dict.fromkeys(names))]
    _fill_box(box, items, chosen, f"{chosen} (not found)")


def _fill_box(box: QComboBox, items: list[tuple[str, str]], chosen: str, unknown: str) -> None:
    """List the items and select the chosen one, which is added under the name ``unknown`` if it is not among them."""
    if chosen not in (value for _, value in items):
        items = [*items, (unknown, chosen)]
    if items != [(box.itemText(i), box.itemData(i)) for i in range(box.count())]:
        box.clear()
        for text, value in items:
            box.addItem(text, value)
    box.setCurrentIndex([value for _, value in items].index(chosen))
