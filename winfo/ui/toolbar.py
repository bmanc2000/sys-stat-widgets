"""The small toolbar that appears beside the strip: move, layer, refresh where that does something, settings."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPolygonF

from winfo.config import Layer, Theme
from winfo.ui import theme as themes
from winfo.ui.glass import GlassWindow
from winfo.ui.painting import painting
from winfo.win32.glass import Shape

if TYPE_CHECKING:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent

_BUTTON, _PADDING, _RADIUS = 26, 3, 8
_ICON_INSET = 5
GRIP, LAYER, REFRESH, SETTINGS = "grip", "layer", "refresh", "settings"
LAYER_NAMES = {
    Layer.TOP: "On top of windows",
    Layer.BEHIND: "Behind windows",
    Layer.RESERVE: "Reserve screen space",
}


class Toolbar(GlassWindow):
    entered = Signal()
    left = Signal()
    clicked = Signal(str)
    # Dragging the grip moves the strip. The mouse belongs to this window until the button is released.
    grip_pressed = Signal(QPointF)
    grip_moved = Signal(QPointF)
    grip_released = Signal(QPointF)
    grip_lost = Signal()

    def __init__(self) -> None:
        super().__init__("winfo toolbar", shadow=True)
        self._vertical = True
        self._buttons = (GRIP, LAYER, SETTINGS)
        self._under_pointer = ""
        self._pressed = ""
        self._tips = {GRIP: "Drag to move", LAYER: "", REFRESH: "Read Claude's numbers now", SETTINGS: "Settings"}
        self.set_vertical(True)

    def set_vertical(self, vertical: bool) -> None:
        self._vertical = vertical
        long, short = len(self._buttons) * _BUTTON + 2 * _PADDING, _BUTTON + 2 * _PADDING
        width, height = (short, long) if vertical else (long, short)
        self.setFixedSize(width, height)
        self.set_panes((Shape(0, 0, width, height, _RADIUS),))

    def set_refresh(self, offered: bool) -> None:
        self._buttons = (GRIP, LAYER, REFRESH, SETTINGS) if offered else (GRIP, LAYER, SETTINGS)
        self.set_vertical(self._vertical)

    def set_layer(self, layer: Layer) -> None:
        self._tips[LAYER] = f"Layer: {LAYER_NAMES[layer]}"
        self._point_at(self._under_pointer)

    def button_rect(self, button: str) -> QRectF:
        at = _PADDING + self._buttons.index(button) * _BUTTON
        x, y = (_PADDING, at) if self._vertical else (at, _PADDING)
        return QRectF(x, y, _BUTTON, _BUTTON)

    def _button_at(self, position: QPointF) -> str:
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

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._pressed == GRIP:
            self.grip_moved.emit(e.globalPosition())
        elif (button := self._button_at(e.position())) != self._under_pointer:
            self._point_at(button)

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pressed, self._pressed = self._pressed, ""
        if pressed == GRIP:
            self.grip_released.emit(e.globalPosition())
        elif pressed and pressed == self._button_at(e.position()):
            self.clicked.emit(pressed)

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
    if button == LAYER:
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
