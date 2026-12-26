"""The part of the settings about colors: whether graphs and meters have them, which, and where."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QEvent, QRect, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sys_stat_widgets.colors import PRESETS, Pair
from sys_stat_widgets.config import COLOR_GADGETS, Config, NetworkColors
from sys_stat_widgets.groups import GADGET_NAMES
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.form import columns, stacked
from sys_stat_widgets.ui.frosted import FONT_SIZE, CheckBox, Choices, heading, note
from sys_stat_widgets.ui.painting import painting

if TYPE_CHECKING:
    from collections.abc import Callable

_PRESETS_PER_ROW, _SWITCHES_PER_ROW = 2, 3
_DISABLED = 0.45
_NETWORK = {NetworkColors.DIRECTION: "One per direction", NetworkColors.SPEED: "By speed"}


class ColorSettings(QWidget):
    changed = Signal(object)  # settings by name in a dict; as a Signal(dict) Qt would turn choices into plain text
    tried = Signal(object)  # the same, to be shown but not saved; empty when that is over

    def __init__(self) -> None:
        super().__init__()
        self._config = Config()
        self._dialog: QColorDialog | None = None
        self.mode = Choices({False: "Plain", True: "By load"})
        self.mode.setAccessibleName("Color of graphs and meters")
        self.mode.chosen.connect(lambda on: self._change(color_by_load=on))

        self.presets: dict[str, _Swatch] = {}
        self._group = QButtonGroup(self)
        swatches = QWidget()
        grid = QGridLayout(swatches)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        for n, (name, pair) in enumerate(PRESETS.items()):
            swatch = self.presets[name] = _Swatch(name, Pair(*pair))
            swatch.clicked.connect(lambda _on, p=pair: self._change(color_low=p[0], color_high=p[1]))
            self._group.addButton(swatch)
            grid.addWidget(swatch, *divmod(n, _PRESETS_PER_ROW))

        self.low, self.high = _ColorButton("Low"), _ColorButton("High")
        own = QWidget()
        line = QHBoxLayout(own)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        for button, setting in ((self.low, "color_low"), (self.high, "color_high")):
            button.clicked.connect(lambda _on, b=button, s=setting: self._ask(b, s))
            line.addWidget(button, 1)

        self.gadgets: dict[object, CheckBox] = {}
        switches = QWidget()
        grid = QGridLayout(switches)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(_SWITCHES_PER_ROW, 1)
        for n, gadget in enumerate(COLOR_GADGETS):
            box = self.gadgets[gadget] = CheckBox(GADGET_NAMES[gadget])
            box.toggled.connect(self._gadgets_toggled)
            grid.addWidget(box, *divmod(n, _SWITCHES_PER_ROW))
        self.network = Choices(_NETWORK)
        self.network.setAccessibleName("Network colors")
        # Qt hands on the plain text.
        self.network.chosen.connect(lambda style: self._change(network_colors=NetworkColors(style)))

        left = (heading("Color pair, from low to high"), swatches, heading("Your own"), own)
        right = (
            heading("Use color for"),
            switches,
            heading("Network colors"),
            self.network,
            note("One per direction: downloads have the low color, uploads the high one."),
        )
        self.options = columns(left, right)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(6)
        whole.addWidget(stacked(heading("Color of graphs and meters"), self.mode))
        whole.setAlignment(Qt.AlignmentFlag.AlignTop)
        whole.addWidget(self.options)
        self._fill()

    def set_config(self, config: Config) -> None:
        self._config = config
        self._fill()

    def _change(self, **values: object) -> None:
        self.changed.emit(values)

    def _gadgets_toggled(self, _on: bool) -> None:
        self._change(color_gadgets=tuple(g for g, box in self.gadgets.items() if box.isChecked()))

    def _fill(self) -> None:
        config = self._config
        self.mode.set_value(config.color_by_load)
        self.options.setEnabled(config.color_by_load)
        self._group.setExclusive(False)
        for swatch in self.presets.values():
            swatch.setChecked(swatch.pair == (config.color_low, config.color_high))
        self._group.setExclusive(True)
        self.low.set_color(config.color_low)
        self.high.set_color(config.color_high)
        for gadget, box in self.gadgets.items():
            with QSignalBlocker(box):
                box.setChecked(gadget in config.color_gadgets)
        self.network.set_value(config.network_colors)
        self.network.setEnabled(COLOR_GADGETS[-1] in config.color_gadgets)

    # --- choosing a color ---------------------------------------------------------------------

    def _ask(self, button: _ColorButton, setting: str) -> None:
        """The groups show the color while the user tries it. It becomes a setting only when they accept it."""

        def tried(color: str) -> None:
            button.set_color(color)
            self.tried.emit({setting: color})

        dialog = self._dialog = ask_for_color(self.window(), f"{button.text()} color", button.color, tried)

        def ended(accepted: int) -> None:
            self._dialog = None
            if accepted:
                self._change(**{setting: dialog.currentColor().name()})
            self.tried.emit({})
            self._fill()
            if self.isVisible():
                self.window().activateWindow()
                button.setFocus()

        dialog.finished.connect(ended)
        dialog.show()
        dialog.activateWindow()

    @override
    def hideEvent(self, e: QEvent) -> None:
        super().hideEvent(e)
        if self._dialog is not None and not e.spontaneous():  # closed, rather than minimized
            self._dialog.reject()


def ask_for_color(window: QWidget, title: str, color: str, tried: Callable[[str], None]) -> QColorDialog:
    """Qt's own dialog, which the keyboard can use, not shown yet.

    It is no child of the settings window, whose style is for glass and would make it unreadable. It belongs to that
    window all the same, which waits for it. Groups that are always on top must not cover it, so it is on top too.
    """
    dialog = QColorDialog(QColor(color))
    dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
    dialog.setWindowTitle(title)
    dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.winId()  # makes its window, which can then be told whose it is
    dialog.windowHandle().setTransientParent(window.windowHandle())
    dialog.adjustSize()
    dialog.move(window.geometry().center() - dialog.rect().center())
    dialog.currentColorChanged.connect(lambda c: tried(c.name()))
    return dialog


class _Painted(QPushButton):
    """A button that draws itself in the look of the window."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setFont(themes.font(FONT_SIZE))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _begin(self, p: QPainter) -> None:
        look = self.window().look
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(1 if self.isEnabled() else _DISABLED)
        chosen = self.isChecked()
        p.setPen(QPen(look.mark if chosen else look.edge, 2 if chosen else 1))
        p.setBrush(look.track if self.underMouse() and self.isEnabled() else Qt.BrushStyle.NoBrush)
        inset = 1 if chosen else 0.5
        p.drawRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), 6, 6)

    def _write(self, p: QPainter, place: QRect) -> None:
        p.setPen(self.window().look.ink)
        p.setFont(self.font())
        text = p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, place.width())
        p.drawText(place, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class _Swatch(_Painted):
    """A pair of colors with everything between them."""

    def __init__(self, name: str, pair: Pair) -> None:
        super().__init__(name)
        self.pair = pair
        self.setCheckable(True)

    @override
    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 20, 46)

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            self._begin(p)
            at = QRectF(9, 9, self.width() - 18, 10)
            gradient = QLinearGradient(at.topLeft(), at.topRight())
            for place, color in self.pair.stops():
                gradient.setColorAt(place, QColor(color))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gradient)
            p.drawRoundedRect(at, 5, 5)
            self._write(p, QRect(9, 22, self.width() - 18, 19))


class _ColorButton(_Painted):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.color = "#000000"

    def set_color(self, color: str) -> None:
        self.color = color
        self.setAccessibleName(f"{self.text()} color, {color}")
        self.setToolTip(color)
        self.update()

    @override
    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 62, 32)

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            self._begin(p)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.color))
            p.drawRoundedRect(QRectF(8, 8, 30, self.height() - 16), 4, 4)
            self._write(p, self.rect().adjusted(46, 0, -8, 0))
