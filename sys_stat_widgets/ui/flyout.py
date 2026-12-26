"""The pop-out beside a gadget: its numbers in words, graphs, or months to browse. ``#fly`` in the mockup."""

import math
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, Qt, Signal

from sys_stat_widgets.claude.details import Details as ClaudeDetails
from sys_stat_widgets.month import Month
from sys_stat_widgets.ui.claude_tables import draw_claude_details
from sys_stat_widgets.ui.designs.base import Drawing, OpenDay, OpenIn, Pin, Rows, Span, Spot, paint
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.ui.months import draw_months
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.ui.tables import draw_details
from sys_stat_widgets.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent, QWheelEvent

    from sys_stat_widgets.events import Column
    from sys_stat_widgets.view import Details

_RADIUS = 10
_MIN_SCALE = 0.4


class Flyout(GlassWindow):
    entered = Signal()
    left = Signal()
    day_clicked = Signal(object)  # a date
    event_clicked = Signal(object)  # an OpenIn
    minutes_chosen = Signal(int)  # for the graphs
    pin_toggled = Signal(str)  # the name of a program
    month_turned = Signal(object)  # the Month now in the middle, by the user
    resized = Signal()  # by the user, so that it has to be placed again

    def __init__(self) -> None:
        super().__init__("sys-stat-widgets details", shadow=True)
        self.drawing = Drawing(1, 1, ())
        self.room: tuple[float, float] = (math.inf, math.inf)  # the largest size there is space for
        self.scale = 1.0
        self.month: Month | None = None  # set while a month is shown
        self._graphs: Callable[[Spot | None], Drawing] | None = None  # set while graphs are shown
        self._today = date.min
        self._day: date | None = None  # last under the pointer, or kept; None: today
        self._kept: date | None = None  # clicked, so that its events stay listed wherever the pointer goes
        self._clicked: date | None = None  # by the last click, if that kept a day or let go of it
        self._columns: tuple[Column, ...] = ()
        self._rows = 0  # events of each calendar asked for; 0: the usual few
        self._under_pointer: Spot | None = None
        self._turned = 0
        self._second_click = False

    def show_details(self, details: Details | ClaudeDetails) -> None:
        self.month = self._graphs = None
        # While it is open it only gets wider, so that it does not twitch with every number.
        least = self.drawing.width if self.isVisible() else 0
        draw = draw_claude_details if isinstance(details, ClaudeDetails) else draw_details
        self._set_drawing(draw(details, least))

    def show_graphs(self, draw: Callable[[Spot | None], Drawing]) -> None:
        """``draw`` is given the spot under the pointer, and called again when that changes."""
        self.month, self._graphs = None, draw
        self._draw_again()

    def show_months(self, month: Month, today: date, columns: tuple[Column, ...] = ()) -> None:
        """``month`` in the middle. The day under the pointer, or the one that is kept, stays chosen until the flyout
        closes.
        """
        self.month, self._today, self._columns, self._graphs = month, today, columns, None
        self._draw_again()
        # Where only one month fits, that is less than the months around it.
        if self._kept is not None and not (columns and any(s.action == self._kept for s in self.drawing.spots)):
            self._kept = None
            self._draw_again()

    def clear(self) -> None:
        """Forget what was shown: nothing is worked out for a flyout that is closed."""
        self.month = self._graphs = self._day = self._kept = self._clicked = None
        self._rows = 0
        self._columns = ()
        self.drawing = Drawing(1, 1, ())  # which could hold events

    def turn(self, months: int) -> None:
        """Earlier or later; 0 goes back to the current month."""
        if self.month is not None:
            self.month = self.month.move(months) if months else Month.of(self._today)
            self.month_turned.emit(self.month)  # answered by ``show_months`` with the events of those months

    def _draw_again(self) -> None:
        if self.month is not None:
            day, under = self._chosen_day(), self._under_pointer
            least = self.drawing.height if self._rows else 0  # once taller, it does not shrink under the pointer
            self._set_drawing(
                draw_months(
                    self.month, self._today, day, self._columns, self.room, under, self._rows, least, self._kept
                )
            )
        elif self._graphs is not None:
            self._set_drawing(self._graphs(self._under_pointer))

    def _chosen_day(self) -> date:
        """The day whose events are listed: always one of the months that are shown."""
        first, after = self.month.around()
        days = (self._day, self._today)
        return next((d for d in days if d and first <= d < after), date(self.month.year, self.month.month, 1))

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
            if spot is not None and isinstance(spot.action, date) and self._kept is None:
                self._day = spot.action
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
        before, self._clicked = self._clicked, None
        if isinstance(action, Span):
            self.minutes_chosen.emit(action.minutes)
        elif isinstance(action, Pin):
            if not self._second_click:  # after the first click there may be another program
                self.pin_toggled.emit(action.name)
        elif isinstance(action, date) and self._columns:
            twice = self._second_click and action == before
            self._keep(action if twice or action != self._kept else None, action)
            if twice:
                self.day_clicked.emit(action)
        elif isinstance(action, date | OpenDay | OpenIn):
            if self._second_click:  # a double-click opens one page; on an arrow it turns two months
                return
            if isinstance(action, OpenIn):
                self.event_clicked.emit(action)
            else:
                self.day_clicked.emit(action.day if isinstance(action, OpenDay) else action)
        elif isinstance(action, Rows):
            self._rows = max(self._rows, action.count)
            self._draw_again()
            self.resized.emit()
        else:
            self.turn(action)

    def _keep(self, kept: date | None, clicked: date) -> None:
        """Keep the day that was clicked, or let go of it: then it is listed until the pointer is on another one."""
        self._kept, self._day, self._clicked = kept, clicked, clicked
        self._draw_again()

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
