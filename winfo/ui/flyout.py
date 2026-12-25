"""The pop-out beside a gadget: its numbers in words, or a month to browse. Laid out as ``#fly`` in the mockup."""

import math
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QPainter

from winfo.month import Month
from winfo.ui import theme as themes
from winfo.ui.designs.base import Box, Drawing, Shape, Text, paint
from winfo.ui.glass import GlassWindow
from winfo.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent, QWheelEvent

    from winfo.view import Details

_LEFT, _TOP, _RADIUS = 14, 12, 10
_SIZE = 13
_LINE = _SIZE * 1.45
_COLUMN = 30  # of a day in the month


@dataclass(frozen=True, slots=True)
class Spot:
    """A part of the month that can be clicked."""

    x: float
    y: float
    width: float
    height: float
    action: int | date  # months to move, 0 for the current month, or a day to open

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


class Flyout(GlassWindow):
    entered = Signal()
    left = Signal()
    day_clicked = Signal(object)  # a date

    def __init__(self) -> None:
        super().__init__("winfo details")
        self.drawing = Drawing(1, 1, ())
        self.spots: tuple[Spot, ...] = ()
        self.month: Month | None = None  # set while a month is shown
        self._today = date.min
        self._under_pointer: Spot | None = None
        self._turned = 0

    def show_details(self, details: Details) -> None:
        self.month = None
        self.spots = ()
        # While it is open it only gets wider, so that it does not twitch with every number.
        least = self.drawing.width if self.isVisible() else 0
        self._set_drawing(draw_details(details, least))

    def show_month(self, month: Month, today: date) -> None:
        self.month, self._today = month, today
        self._draw_month()

    def turn(self, months: int) -> None:
        """Earlier or later; 0 goes back to the current month."""
        if self.month is not None:
            self.month = self.month.move(months) if months else Month.of(self._today)
            self._draw_month()

    def _draw_month(self) -> None:
        drawing, self.spots = draw_month(self.month, self._today, self._under_pointer)
        self._set_drawing(drawing)

    def _set_drawing(self, drawing: Drawing) -> None:
        if drawing == self.drawing:
            return
        self.drawing = drawing
        self.setFixedSize(round(drawing.width), round(drawing.height))
        self.set_panes((Pane(0, 0, self.width(), self.height(), _RADIUS),))
        self.update()

    def _point_at(self, position: QPointF | None) -> None:
        spot = None
        if position is not None:
            spot = next((s for s in self.spots if s.contains(position.x(), position.y())), None)
        if spot != self._under_pointer:
            self._under_pointer = spot
            self.setCursor(Qt.CursorShape.PointingHandCursor if spot else Qt.CursorShape.ArrowCursor)
            if self.month is not None:
                self._draw_month()

    @override
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        self.paint_glass(p)
        paint(p, self.drawing.shapes, self.theme)

    @override
    def enterEvent(self, _event) -> None:
        self.entered.emit()

    @override
    def leaveEvent(self, _event: QEvent) -> None:
        self._point_at(None)
        self.left.emit()

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        self._point_at(e.position())

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        self._point_at(e.position())
        if e.button() != Qt.MouseButton.LeftButton or self._under_pointer is None:
            return
        action = self._under_pointer.action
        if isinstance(action, date):
            self.day_clicked.emit(action)
        else:
            self.turn(action)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        steps, self._turned = wheel_steps(self._turned, e)
        if steps:
            self.turn(steps)
        e.accept()


def wheel_steps(before: int, e: QWheelEvent) -> tuple[int, int]:
    """Whole wheel steps towards the user, and what is left over. Touchpads send many small movements."""
    total = before - e.angleDelta().y()
    steps = int(total / 120)
    return steps, total - steps * 120


# --- layout -----------------------------------------------------------------------------------


def _baseline(top: float, line: float, size: int) -> float:
    """Where a browser puts the baseline of a line of Segoe UI: the text's height is centred in the line."""
    # In half pixels, which is what the mockup was compared at.
    ascent, descent = round(size * 2 * 1.079), round(size * 2 * 0.251)
    return top + (math.floor((line * 2 - ascent - descent) / 2) + ascent) / 2


def draw_details(details: Details, least_width: float = 0) -> Drawing:
    def width(text: str, weight: int = 400) -> float:
        return themes.text_width(text, _SIZE, weight)

    shapes: list[Shape] = [Text(_LEFT, _baseline(_TOP, _LINE, _SIZE), details.title, size=_SIZE, weight=600)]
    inner = width(details.title, 600)
    y = _TOP + _LINE + 6
    if details.text:
        shapes.append(Text(_LEFT, _baseline(y, _LINE, _SIZE), details.text, size=_SIZE))
        inner = max(inner, width(details.text))
        y += _LINE
    if details.table:
        # The first column is on the left; the others line up on the right, 16 px apart.
        widths = [
            max(width(cell) for cell in column) + (16 if i else 0)
            for i, column in enumerate(zip(*details.table, strict=True))
        ]
        for row, cells in enumerate(details.table):
            base = _baseline(y + 2, _LINE, _SIZE)
            for column, cell in enumerate(cells):
                x, align = (_LEFT + sum(widths[: column + 1]), "right") if column else (_LEFT, "left")
                shapes.append(Text(x, base, cell, "ink" if row else "dim", _SIZE, align=align))
            y += _LINE + 4
        inner = max(inner, sum(widths))
    if details.columns:
        x = _LEFT
        for column in details.columns:
            wide = max(width(label) + 10 + width(value) for label, value in column)
            for row, (label, value) in enumerate(column):
                base = _baseline(y + row * (_LINE + 2), _LINE, _SIZE)
                shapes += [Text(x, base, label, "dim", _SIZE), Text(x + wide, base, value, size=_SIZE, align="right")]
            x += wide + 18
        inner = max(inner, x - 18 - _LEFT)
        y += max(map(len, details.columns)) * (_LINE + 2) - 2
    return Drawing(max(least_width, inner + 2 * _LEFT), y + _TOP, tuple(shapes))


def draw_month(month: Month, today: date, under_pointer: Spot | None = None) -> tuple[Drawing, tuple[Spot, ...]]:
    shapes: list[Shape] = []
    spots: list[Spot] = []

    def cell(x: float, y: float, w: float, h: float, text: str, action: int | date, size=_SIZE, marked=False) -> None:
        spot = Spot(x, y, w, h, action)
        spots.append(spot)
        if marked:
            shapes.append(Box(x, y, w, h, "mark", 1, 4))
        elif spot == under_pointer:
            shapes.append(Box(x, y, w, h, "track", 1, 4))
        color, weight = ("on_mark", 700) if marked else ("ink", 400)
        shapes.append(Text(x + w / 2, _baseline(y + (h - 26) / 2, 26, size), text, color, size, weight, "center"))

    full = 7 * _COLUMN
    title = min(themes.text_width(month.title, 14) + 4, full - 4 * 26)
    gap = (full - 4 * 26 - title) / 4
    x = _LEFT
    for text, move, width in (("«", -12, 26), ("‹", -1, 26), (month.title, 0, title), ("›", 1, 26), ("»", 12, 26)):  # noqa: RUF001
        cell(x, _TOP, width, 28, text, move, _SIZE if move else 14)
        x += width + gap
    y = _TOP + 28 + 4
    for i, letter in enumerate("SMTWTFS"):
        base = _baseline(y, 18, 12)
        shapes.append(Text(_LEFT + (i + 0.5) * _COLUMN, base, letter, "dim", 12, align="center"))
    y += 18
    for day in range(1, month.days + 1):
        row, column = divmod(day + month.first_column - 1, 7)
        when = date(month.year, month.month, day)
        cell(_LEFT + column * _COLUMN, y + row * 26, _COLUMN, 26, str(day), when, marked=when == today)
    return Drawing(full + 2 * _LEFT, y + 6 * 26 + _TOP, tuple(shapes)), tuple(spots)
