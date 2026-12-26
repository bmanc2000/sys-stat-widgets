"""The small toolbar that appears beside the strip: the group's name, move, design, turn, layer, refresh, settings.

Two are only there where they do something: turn for a strip that floats, refresh with Claude's gadgets.
"""

import math
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPolygonF

from sys_stat_widgets.config import Design, Layer, Theme
from sys_stat_widgets.groups import design_name, next_design
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.win32.glass import Shape

if TYPE_CHECKING:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent

_BUTTON, _PADDING, _RADIUS = 26, 3, 8
_ICON_INSET = 5
_NAME_SIZE, _NAME_LONGEST, _NAME_MARGIN = 12, 110, 7
GRIP, DESIGN, TURN, LAYER, REFRESH, SETTINGS = "grip", "design", "turn", "layer", "refresh", "settings"
LAYER_NAMES = {
    Layer.TOP: "On top of windows",
    Layer.NORMAL: "Normal window",
    Layer.BEHIND: "Behind windows",
    Layer.RESERVE: "Reserve screen space",
}


class Toolbar(GlassWindow):
    entered = Signal()
    left = Signal()
    clicked = Signal(str)
    clicked_back = Signal(str)  # with the right button or Shift: go the other way round
    # Dragging the grip moves the strip. The mouse belongs to this window until the button is released.
    grip_pressed = Signal(QPointF)
    grip_moved = Signal(QPointF)
    grip_released = Signal(QPointF)
    grip_lost = Signal()

    def __init__(self) -> None:
        super().__init__("sys-stat-widgets toolbar", shadow=True)
        self._vertical = True
        self._buttons = (GRIP, DESIGN, LAYER, SETTINGS)
        self._under_pointer = ""
        self._pressed = self._pressed_right = ""
        self._tips = {GRIP: "Drag to move", DESIGN: "", TURN: "", LAYER: "", REFRESH: "Read Claude's numbers now"}
        self._tips[SETTINGS] = "Settings"
        self.name = ""
        self._name_length = 0  # along the toolbar, with the space around it
        self.set_vertical(True)

    def set_name(self, name: str) -> None:
        """What the group is called; empty if there is only one, without a name."""
        if name == self.name:
            return
        self.name = name
        width = math.ceil(themes.text_width(name, _NAME_SIZE, 600))
        self._name_length = min(width, _NAME_LONGEST) + 2 * _NAME_MARGIN if name else 0
        self._tips[GRIP] = f"Drag to move {name}" if name else "Drag to move"
        self.set_vertical(self._vertical)
        self.update()

    def set_vertical(self, vertical: bool) -> None:
        self._vertical = vertical
        long, short = len(self._buttons) * _BUTTON + self._name_length + 2 * _PADDING, _BUTTON + 2 * _PADDING
        width, height = (short, long) if vertical else (long, short)
        self.setFixedSize(width, height)
        self.set_panes((Shape(0, 0, width, height, _RADIUS),))

    def set_refresh(self, offered: bool) -> None:
        self._offer(REFRESH, offered)

    def set_turn(self, offered: bool, upright: bool) -> None:
        """Whether the strip can be turned, and how it is now."""
        now, then = ("upright", "flat") if upright else ("flat", "upright")
        self._tips[TURN] = f"Direction: {now}. Click for {then}"
        self._offer(TURN, offered)
        self._point_at(self._under_pointer)

    def _offer(self, button: str, offered: bool) -> None:
        there = {*self._buttons} - {button} | ({button} if offered else set())
        buttons = tuple(b for b in (GRIP, DESIGN, TURN, LAYER, REFRESH, SETTINGS) if b in there)
        if buttons != self._buttons:
            self._buttons = buttons
            self.set_vertical(self._vertical)
            self.update()

    def set_design(self, design: Design) -> None:
        self._tips[DESIGN] = f"Design: {design_name(design)}. Click for {design_name(next_design(design))}"
        self._point_at(self._under_pointer)

    def set_layer(self, layer: Layer) -> None:
        self._tips[LAYER] = f"Layer: {LAYER_NAMES[layer]}"
        self._point_at(self._under_pointer)

    def button_rect(self, button: str) -> QRectF:
        at = _PADDING + self._name_length + self._buttons.index(button) * _BUTTON
        x, y = (_PADDING, at) if self._vertical else (at, _PADDING)
        return QRectF(x, y, _BUTTON, _BUTTON)

    def _button_at(self, position: QPointF) -> str:
        along = position.y() if self._vertical else position.x()
        if self._name_length and _PADDING <= along < _PADDING + self._name_length:
            return GRIP  # the name can be dragged too
        return next((b for b in self._buttons if self.button_rect(b).contains(position)), "")

    def _point_at(self, button: str) -> None:
        self._under_pointer = button
        self.setToolTip(self._tips.get(button, ""))
        self.setCursor(Qt.CursorShape.OpenHandCursor if button == GRIP else Qt.CursorShape.PointingHandCursor)
        self.update()

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            self.paint_glass(p)
            self._paint_name(p)
            for button in self._buttons:
                rect = self.button_rect(button)
                if button == self._under_pointer:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(themes.color(self.theme, "track"))
                    p.drawRoundedRect(rect, 5, 5)
                p.save()
                p.translate(rect.x() + _ICON_INSET, rect.y() + _ICON_INSET)
                _paint_icon(p, button, self.theme)
                p.restore()

    def _paint_name(self, p: QPainter) -> None:
        """Along the toolbar: read upwards when it is upright."""
        if not self.name:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(themes.font_for(self.name, _NAME_SIZE, 600))
        p.setPen(themes.color(self.theme, "ink"))
        if self._vertical:
            p.translate(0, _PADDING + self._name_length)
            p.rotate(-90)
        else:
            p.translate(_PADDING, 0)
        place = QRectF(_NAME_MARGIN, 0, self._name_length - 2 * _NAME_MARGIN, _BUTTON + 2 * _PADDING)
        text = p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, math.ceil(place.width()))
        p.drawText(place, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.restore()

    @override
    def enterEvent(self, _event) -> None:
        self.entered.emit()

    @override
    def leaveEvent(self, _event: QEvent) -> None:
        self._point_at("")
        self.left.emit()

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = self._button_at(e.position())
            if self._pressed == GRIP:
                self.grip_pressed.emit(e.globalPosition())
        elif e.button() == Qt.MouseButton.RightButton and not self._pressed:
            self._pressed_right = self._button_at(e.position())

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._pressed == GRIP:
            self.grip_moved.emit(e.globalPosition())
        elif (button := self._button_at(e.position())) != self._under_pointer:
            self._point_at(button)

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        at = self._button_at(e.position())
        if e.button() == Qt.MouseButton.RightButton:
            pressed, self._pressed_right = self._pressed_right, ""
            if pressed and pressed == at:
                self.clicked_back.emit(pressed)
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pressed, self._pressed = self._pressed, ""
        if pressed == GRIP:
            self.grip_released.emit(e.globalPosition())
        elif pressed and pressed == at:
            back = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
            (self.clicked_back if back else self.clicked).emit(pressed)

    @override
    def mouse_lost(self) -> None:
        pressed, self._pressed = self._pressed, ""
        if pressed == GRIP:
            self.grip_lost.emit()


def _paint_icon(p: QPainter, button: str, theme: Theme) -> None:
    """The mockup's icons, on a 16 x 16 grid."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    solid, round_cap = Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
    miter = Qt.PenJoinStyle.SvgMiterJoin
    ink = themes.color(theme, "ink")
    p.setBrush(Qt.BrushStyle.NoBrush)
    if button == GRIP:
        p.setPen(QPen(ink, 2.4, solid, round_cap))
        p.drawPoints([QPointF(x, y) for x in (5, 11) for y in (3, 8, 13)])
        return
    p.setPen(QPen(ink, 1.5, solid, round_cap, miter))
    if button == DESIGN:  # a narrow strip and a wide one
        p.drawRoundedRect(QRectF(2, 2.5, 3, 11), 1, 1)
        p.drawRoundedRect(QRectF(8, 2.5, 6, 11), 1, 1)
    elif button == TURN:  # an upright strip and a flat one
        p.drawRoundedRect(QRectF(2, 2.5, 3, 11), 1, 1)
        p.drawRoundedRect(QRectF(8, 10.5, 6, 3), 1, 1)
        p.drawArc(QRectF(4.5, 3.5, 7, 7), 0, 90 * 16)
        p.drawPolyline(QPolygonF([QPointF(9.5, 6), QPointF(11.5, 8), QPointF(13.5, 6)]))
    elif button == LAYER:
        p.drawPolygon(QPolygonF([QPointF(8, 2), QPointF(2, 5.5), QPointF(8, 9), QPointF(14, 5.5)]))
        p.drawPolyline(QPolygonF([QPointF(2, 9.5), QPointF(8, 13), QPointF(14, 9.5)]))
    elif button == REFRESH:
        p.drawArc(QRectF(2.5, 2.5, 11, 11), 0, round(-313.5 * 16))
        p.drawPolyline(QPolygonF([QPointF(13.5, 1.8), QPointF(13.5, 4.8), QPointF(10.5, 4.8)]))
    else:
        for x1, x2, y in ((2, 8, 5), (12, 14, 5), (2, 4, 11), (8, 14, 11)):
            p.drawLine(QPointF(x1, y), QPointF(x2, y))
        p.drawEllipse(QPointF(10, 5), 1.8, 1.8)
        p.drawEllipse(QPointF(6, 11), 1.8, 1.8)
