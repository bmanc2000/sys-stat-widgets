"""The pop-out beside a gadget: its numbers in words, graphs, or a month to browse. ``#fly`` in the mockup."""

import math
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, Qt, Signal

from winfo.month import Month
from winfo.ui import theme as themes
from winfo.ui.designs.base import Box, Drawing, Shape, Span, Spot, Text, baseline, paint
from winfo.ui.glass import GlassWindow
from winfo.ui.painting import painting
from winfo.ui.tables import LEFT, SIZE, TOP, draw_details
from winfo.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent, QWheelEvent

    from winfo.view import Details

_RADIUS = 10
_MIN_SCALE = 0.4
_COLUMN = 30  # of a day in the month


class Flyout(GlassWindow):
    entered = Signal()
    left = Signal()
    day_clicked = Signal(object)  # a date
    minutes_chosen = Signal(int)  # for the graphs

    def __init__(self) -> None:
        super().__init__("winfo details", shadow=True)
        self.drawing = Drawing(1, 1, ())
        self.room: tuple[float, float] = (math.inf, math.inf)  # the largest size there is space for
        self.scale = 1.0
        self.month: Month | None = None  # set while a month is shown
        self._graphs: Callable[[Spot | None], Drawing] | None = None  # set while graphs are shown
        self._today = date.min
        self._under_pointer: Spot | None = None
        self._turned = 0
        self._second_click = False

    def show_details(self, details: Details) -> None:
        self.month = self._graphs = None
        # While it is open it only gets wider, so that it does not twitch with every number.
        least = self.drawing.width if self.isVisible() else 0
        self._set_drawing(draw_details(details, least))

    def show_graphs(self, draw: Callable[[Spot | None], Drawing]) -> None:
        """``draw`` is given the spot under the pointer, and called again when that changes."""
        self.month, self._graphs = None, draw
        self._draw_again()

    def show_month(self, month: Month, today: date) -> None:
        self.month, self._today, self._graphs = month, today, None
        self._draw_again()

    def clear(self) -> None:
        """Forget what was shown: nothing is worked out for a flyout that is closed."""
        self.month = self._graphs = None

    def turn(self, months: int) -> None:
        """Earlier or later; 0 goes back to the current month."""
        if self.month is not None:
            self.month = self.month.move(months) if months else Month.of(self._today)
            self._draw_again()

    def _draw_again(self) -> None:
        if self.month is not None:
            self._set_drawing(draw_month(self.month, self._today, self._under_pointer))
        elif self._graphs is not None:
            self._set_drawing(self._graphs(self._under_pointer))

    def _set_drawing(self, drawing: Drawing) -> None:
        if drawing == self.drawing:
            return
        self.drawing = drawing
        width, height = drawing.width, drawing.height
        self.scale = max(min(1.0, self.room[0] / width, self.room[1] / height), _MIN_SCALE)
        self.setFixedSize(round(width * self.scale), round(height * self.scale))
        self.set_panes((Pane(0, 0, self.width(), self.height(), _RADIUS * self.scale),))
        self.update()

    def _point_at(self, position: QPointF | None) -> None:
        spot = None
        if position is not None:
            x, y = position.x() / self.scale, position.y() / self.scale
            spot = next((s for s in self.drawing.spots if s.contains(x, y)), None)
        if spot != self._under_pointer:
            self._under_pointer = spot
            self.setCursor(Qt.CursorShape.PointingHandCursor if spot else Qt.CursorShape.ArrowCursor)
            self._draw_again()

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            self.paint_glass(p)
            p.scale(self.scale, self.scale)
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
    def mousePressEvent(self, _event: QMouseEvent) -> None:
        self._second_click = False

    @override
    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self._second_click = True

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        self._point_at(e.position())
        if e.button() != Qt.MouseButton.LeftButton or self._under_pointer is None:
            return
        action = self._under_pointer.action
        if isinstance(action, Span):
            self.minutes_chosen.emit(action.minutes)
        elif isinstance(action, date):
            if not self._second_click:  # a double-click opens one page; on an arrow it turns two months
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


def draw_month(month: Month, today: date, under_pointer: Spot | None = None) -> Drawing:
    shapes: list[Shape] = []
    spots: list[Spot] = []

    def cell(x: float, y: float, w: float, h: float, text: str, action: int | date, size=SIZE, marked=False) -> None:
        spot = Spot(x, y, w, h, action)
        spots.append(spot)
        if marked:
            shapes.append(Box(x, y, w, h, "mark", 1, 4))
        elif spot == under_pointer:
            shapes.append(Box(x, y, w, h, "track", 1, 4))
        color, weight = ("on_mark", 700) if marked else ("ink", 400)
        shapes.append(Text(x + w / 2, baseline(y + (h - 26) / 2, 26, size), text, color, size, weight, "center"))

    full = 7 * _COLUMN
    title = min(themes.text_width(month.title, 14) + 4, full - 4 * 26)
    gap = (full - 4 * 26 - title) / 4
    x = LEFT
    for text, move, width in (("«", -12, 26), ("‹", -1, 26), (month.title, 0, title), ("›", 1, 26), ("»", 12, 26)):  # noqa: RUF001
        cell(x, TOP, width, 28, text, move, SIZE if move else 14)
        x += width + gap
    y = TOP + 28 + 4
    for i, letter in enumerate("SMTWTFS"):
        base = baseline(y, 18, 12)
        shapes.append(Text(LEFT + (i + 0.5) * _COLUMN, base, letter, "dim", 12, align="center"))
    y += 18
    for day in range(1, month.days + 1):
        row, column = divmod(day + month.first_column - 1, 7)
        when = date(month.year, month.month, day)
        cell(LEFT + column * _COLUMN, y + row * 26, _COLUMN, 26, str(day), when, marked=when == today)
    return Drawing(full + 2 * LEFT, y + 6 * 26 + TOP, tuple(shapes), tuple(spots))
