"""Choosing the two colors between which a value is shown: one of the usual pairs, or two of the user's own."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, Signal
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
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.frosted import FONT_SIZE, heading
from sys_stat_widgets.ui.painting import painting

if TYPE_CHECKING:
    from collections.abc import Callable

_PRESETS_PER_ROW = 2
_DISABLED = 0.45


class PairChooser(QWidget):
    changed = Signal(object)  # settings by name in a dict
    tried = Signal(object)  # the same, to be shown but not saved; empty when that is over

    def __init__(self, low: str, high: str) -> None:
        """With the names of the two settings."""
        super().__init__()
        self._pair = Pair("#000000", "#000000")
        self.dialog: QColorDialog | None = None  # while a color is being chosen
        self.presets: dict[str, _Swatch] = {}
        self._group = QButtonGroup(self)
        swatches = QWidget()
        grid = QGridLayout(swatches)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        for n, (name, pair) in enumerate(PRESETS.items()):
            swatch = self.presets[name] = _Swatch(name, Pair(*pair))
            swatch.clicked.connect(lambda _on, p=pair: self.changed.emit({low: p[0], high: p[1]}))
            self._group.addButton(swatch)
            grid.addWidget(swatch, *divmod(n, _PRESETS_PER_ROW))

        self.low, self.high = _ColorButton("Low"), _ColorButton("High")
        own = QWidget()
        line = QHBoxLayout(own)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        for button, setting in ((self.low, low), (self.high, high)):
            button.clicked.connect(lambda _on, b=button, s=setting: self._ask(b, s))
            line.addWidget(button, 1)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for widget in (heading("Color pair, from low to high"), swatches, heading("Your own"), own):
            column.addWidget(widget)

    def set_pair(self, low: str, high: str) -> None:
        self._pair = Pair(low, high)
        self._fill()

    def _fill(self) -> None:
        self._group.setExclusive(False)
        for swatch in self.presets.values():
            swatch.setChecked(swatch.pair == self._pair)
        self._group.setExclusive(True)
        self.low.set_color(self._pair.low)
        self.high.set_color(self._pair.high)

    # --- choosing a color ---------------------------------------------------------------------

    def _ask(self, button: _ColorButton, setting: str) -> None:
        """The groups show the color while the user tries it. It becomes a setting only when they accept it."""

        def tried(color: str) -> None:
            button.set_color(color)
            self.tried.emit({setting: color})

        dialog = self.dialog = ask_for_color(self.window(), f"{button.text()} color", button.color, tried)

        def ended(accepted: int) -> None:
            self.dialog = None
            if accepted:
                self.changed.emit({setting: dialog.currentColor().name()})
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
        if self.dialog is not None and not e.spontaneous():  # closed, rather than minimized
            self.dialog.reject()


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
