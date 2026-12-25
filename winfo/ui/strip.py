"""The strip itself: one window showing the gadgets, docked to an edge or floating, moved by dragging."""

import math
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from winfo import placement
from winfo.config import Edge, GadgetId, Layer, StripConfig
from winfo.month import Month
from winfo.placement import Rect
from winfo.ui import theme as themes
from winfo.ui.designs import get_design
from winfo.ui.designs.base import Browsing, Drawing, Layout, paint
from winfo.ui.displays import current_displays
from winfo.ui.flyout import wheel_steps
from winfo.ui.glass import GlassWindow
from winfo.win32.appbar import AppBar

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent, QPaintEvent, QWheelEvent

    from winfo.placement import Display
    from winfo.view import View

DRAG_THRESHOLD = 5
_SPILL = 2  # graph lines and round ends reach slightly outside a gadget


class Strip(GlassWindow):
    pointed_at = Signal(object)  # a GadgetId, or None between gadgets
    left = Signal()
    clicked = Signal(object)  # a GadgetId
    day_clicked = Signal(object)  # a date, in a calendar that is used in the strip itself
    wheel_turned = Signal(object, int)  # a GadgetId and the steps towards the user
    drag_started = Signal()
    dropped = Signal(object)  # the StripConfig with the new place

    def __init__(
        self, displays: Callable[[], tuple[Display, ...]] = current_displays, appbar: AppBar | None = None
    ) -> None:
        super().__init__("winfo")
        self._all_displays = displays
        self.appbar = appbar or AppBar()
        self._reserved: tuple[str, Rect] | None = None  # display and place of the space reserved now
        self._config = StripConfig()
        self._drawings: dict[GadgetId, Drawing] = {}
        self._view: View | None = None
        self.layout_ = Layout(1, 1, (), ())
        self.scale = 1.0
        self.left_out: tuple[GadgetId, ...] = ()  # gadgets there is no room for
        self.guide = _Guide()
        self._pressed_at: QPointF | None = None
        self._grab = QPointF()  # pointer position within the strip when the drag began
        self._dragging = False
        self._turned = 0
        self.browsing = Browsing()

    # --- content ------------------------------------------------------------------------------

    @property
    def vertical(self) -> bool:
        return placement.is_vertical(self._config.edge)

    @property
    def dragging(self) -> bool:
        return self._dragging

    def set_config(self, config: StripConfig) -> None:
        self._config = config
        on_top = config.effective_layer is not Layer.BEHIND
        self.set_appearance(config.theme, config.opacity, config.blur, on_top)
        if self._view is not None:
            self._drawings = self._draw(self._view)
            self.refit()

    def show_view(self, view: View) -> None:
        """Repaint only what looks different from before."""
        self._view = view
        before, self._drawings = self._drawings, self._draw(view)
        if _sizes(before) != _sizes(self._drawings):
            self.refit()
            return
        for gadget, drawing in self._drawings.items():
            if drawing != before[gadget] and (rect := self.gadget_rect(gadget)) is not None:
                self.update(rect.adjusted(-_SPILL, -_SPILL, _SPILL, _SPILL))

    def _draw(self, view: View) -> dict[GadgetId, Drawing]:
        design = get_design(self._config.design)
        drawings = ((g, design.draw(g, self.vertical, view, self.browsing)) for g in self._config.shown)
        return {g: d for g, d in drawings if d is not None}

    # --- a calendar that is used in the strip itself ------------------------------------------

    def answers_clicks(self, gadget: GadgetId) -> bool:
        """Whether the gadget is used in place, so that it needs no flyout."""
        drawing = self._drawings.get(gadget)
        return drawing is not None and bool(drawing.spots)

    def turn(self, months: int) -> None:
        """Show an earlier or later month; 0 goes back to the current one."""
        if self._view is not None:
            today = Month.of(self._view.now.date())
            month = (self.browsing.month or today).move(months) if months else today
            self._browse(replace(self.browsing, month=None if month == today else month))

    def _browse(self, browsing: Browsing) -> None:
        if browsing != self.browsing:
            self.browsing = browsing
            if self._view is not None:
                self.show_view(self._view)

    def _point_at(self, position: QPointF | None) -> None:
        """Show the arrows, and mark what a click would do."""
        gadget = None if position is None else self.gadget_at(position)
        hovered = gadget is not None and self.answers_clicks(gadget)
        spot = None
        if hovered:
            place = next(p for p in self.layout_.places if p.gadget is gadget)
            x = position.x() / self.scale - place.x - place.inset
            y = position.y() / self.scale - place.y - place.inset
            spot = next((s for s in self._drawings[gadget].spots if s.contains(x, y)), None)
        if spot != self.browsing.under_pointer:
            self.setCursor(Qt.CursorShape.PointingHandCursor if spot else Qt.CursorShape.ArrowCursor)
        self._browse(replace(self.browsing, hovered=hovered, under_pointer=spot))

    # --- place --------------------------------------------------------------------------------

    def _displays(self) -> tuple[Display, ...]:
        """With the space reserved for this strip counted as free: that is where it goes."""
        displays = self._all_displays()
        if self._reserved is None:
            return displays
        identity, space = self._reserved
        return tuple(replace(d, work=d.work.union(space)) if d.identity == identity else d for d in displays)

    def _reserve(self, display: Display, width: int, height: int) -> Rect | None:
        """Reserve space for a strip of this size, or give it back, as the settings ask. Returns the reserved band."""
        self._reserved = None
        if self._config.effective_layer is not Layer.RESERVE or not self.isVisible():
            self.appbar.release()
            return None
        # Displays start at the same point in Qt's units and in pixels; within them everything is scaled.
        left, top, pixels = display.area.x, display.area.y, display.pixels
        thickness = math.ceil(round((width if self.vertical else height) * pixels, 3))
        area = self.appbar.reserve(self.backing.handle(), self._config.edge, left, top, thickness)
        if area is None:
            return None
        x, y = left + round((area.left - left) / pixels), top + round((area.top - top) / pixels)
        right, bottom = left + round((area.right - left) / pixels), top + round((area.bottom - top) / pixels)
        space = Rect(x, y, right - x, bottom - y)
        self._reserved = display.identity, space
        return space

    def refit(self) -> None:
        """Work out size, scale and place again. Needed when content, settings or displays change."""
        displays = self._displays()
        if self._view is None or self._dragging or not displays:
            return
        design, vertical = get_design(self._config.design), self.vertical
        items = list(self._drawings.items())
        display = placement.find_display(displays, self._config.display)
        work = display.work

        def length(count: int) -> float:
            layout = design.arrange(items[:count], vertical)
            return layout.height if vertical else layout.width

        count, self.scale = placement.fit(length, len(items), work.height if vertical else work.width)
        self.left_out = tuple(g for g, _ in items[count:])
        self.layout_ = design.arrange(items[:count], vertical)
        width, height = (math.ceil(round(v * self.scale, 3)) for v in (self.layout_.width, self.layout_.height))
        space = self._reserve(display, width, height)
        if self._config.edge is Edge.FLOAT:
            # A remembered position means nothing on another display.
            known = display.identity == self._config.display or not self._config.display
            x, y = (self._config.x, self._config.y) if known else (work.width - width - 24, 24)
            rect = placement.float_at(display, x, y, width, height)
        else:
            rect = placement.dock(space or work, self._config.edge, width, height)
        self.setGeometry(rect.x, rect.y, rect.width, rect.height)
        self.set_panes(self.layout_.panes, self.scale)
        self.update()

    def display(self) -> Display | None:
        """The display the strip is on now."""
        displays = self._displays()
        middle = self.geometry().center()
        return placement.display_at(displays, middle.x(), middle.y()) if displays else None

    def gadget_rect(self, gadget: GadgetId) -> QRect | None:
        """Within the window; ``None`` if the gadget is not shown."""
        place = next((p for p in self.layout_.places if p.gadget is gadget), None)
        if place is None:
            return None
        left, top = math.floor(place.x * self.scale), math.floor(place.y * self.scale)
        right = math.ceil((place.x + place.width) * self.scale)
        bottom = math.ceil((place.y + place.height) * self.scale)
        return QRect(left, top, right - left, bottom - top)

    def gadget_at(self, position: QPointF) -> GadgetId | None:
        x, y = position.x() / self.scale, position.y() / self.scale
        places = self.layout_.places
        return next(
            (p.gadget for p in places if p.x <= x < p.x + p.width and p.y <= y < p.y + p.height),
            None,
        )

    # --- dragging -----------------------------------------------------------------------------
    # Also called by the toolbar's grip, which has the mouse while it is dragged.

    def press(self, pointer: QPointF) -> None:
        self._pressed_at = pointer
        self._grab = pointer - QPointF(self.pos())

    def drag(self, pointer: QPointF) -> None:
        if self._pressed_at is None:
            return
        if not self._dragging:
            moved = pointer - self._pressed_at
            if math.hypot(moved.x(), moved.y()) < DRAG_THRESHOLD:
                return
            self._dragging = True
            self._point_at(None)
            self.drag_started.emit()
        self.drag_to(pointer, self._grab)
        if displays := self._displays():
            display, edge = placement.snap(displays, pointer.x(), pointer.y())
            self.guide.mark(placement.highlight(display.work, edge) if edge else None, self)

    def release(self, pointer: QPointF) -> None:
        """Dock at the marked edge, or float where the strip was dropped."""
        dragged, self._dragging, self._pressed_at = self._dragging, False, None
        self.guide.hide()
        displays = self._displays()
        if not dragged or not displays:
            return
        display, edge = placement.snap(displays, pointer.x(), pointer.y())
        config = replace(self._config, display=display.identity, edge=edge or Edge.FLOAT)
        if edge is None:
            at = placement.float_at(display, *self._relative(display), self.width(), self.height())
            config = replace(config, x=at.x - display.area.x, y=at.y - display.area.y)
        self.dropped.emit(config)

    def _relative(self, display: Display) -> tuple[int, int]:
        return self.x() - display.area.x, self.y() - display.area.y

    def cancel_drag(self) -> None:
        """The button was released where this window could not see it, such as on the lock screen: go back."""
        self._dragging, self._pressed_at = False, None
        self.guide.hide()
        self.refit()

    # --- events -------------------------------------------------------------------------------

    @override
    def paintEvent(self, e: QPaintEvent) -> None:
        p = QPainter(self)
        p.scale(self.scale, self.scale)
        self.paint_glass(p)
        for place in self.layout_.places:
            rect = self.gadget_rect(place.gadget).adjusted(-_SPILL, -_SPILL, _SPILL, _SPILL)
            if e.region().intersects(rect):
                p.save()
                p.translate(place.x + place.inset, place.y + place.inset)
                paint(p, self._drawings[place.gadget].shapes, self.theme)
                p.restore()

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.press(e.globalPosition())

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.drag(e.globalPosition())
            return
        if self._pressed_at is not None:
            self.cancel_drag()
        self._point_at(e.position())
        self.pointed_at.emit(self.gadget_at(e.position()))

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self._pressed_at is None:
            return
        dragged = self._dragging
        self.release(e.globalPosition())
        if dragged:
            return
        self._point_at(e.position())
        if spot := self.browsing.under_pointer:
            if isinstance(spot.action, date):
                self.day_clicked.emit(spot.action)
            else:
                self.turn(spot.action)
                self._point_at(e.position())  # there may be something else now
        elif (gadget := self.gadget_at(e.position())) is not None and not self.answers_clicks(gadget):
            self.clicked.emit(gadget)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        steps, self._turned = wheel_steps(self._turned, e)
        gadget = self.gadget_at(e.position())
        if steps and gadget is not None:
            if self.answers_clicks(gadget):
                self.turn(steps)
                self._point_at(e.position())
            else:
                self.wheel_turned.emit(gadget, steps)
        e.accept()

    @override
    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._config.effective_layer is Layer.RESERVE:
            self.refit()

    @override
    def hideEvent(self, e) -> None:
        self._give_space_back()
        super().hideEvent(e)

    @override
    def closeEvent(self, e) -> None:
        self._give_space_back()
        super().closeEvent(e)

    def _give_space_back(self) -> None:
        self._reserved = None
        self.appbar.release()

    @override
    def space_changed(self) -> None:
        # Not at once: Windows is waiting for an answer to its message.
        QTimer.singleShot(0, self, self.refit)

    @override
    def leaveEvent(self, _event: QEvent) -> None:
        if not self._dragging:
            self._point_at(None)
        self.left.emit()


class _Guide(QWidget):
    """The bar that lights up along the edge the strip would dock to."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._theme = StripConfig().theme

    def mark(self, rect: Rect | None, strip: Strip) -> None:
        self._theme = strip.theme
        self.setVisible(rect is not None)
        if rect is not None:
            self.setGeometry(rect.x, rect.y, rect.width, rect.height)

    @override
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(themes.color(self._theme, "mark"))
        p.drawRoundedRect(self.rect(), 3, 3)


def _sizes(drawings: dict[GadgetId, Drawing]) -> list[tuple[GadgetId, float, float]]:
    return [(g, d.width, d.height) for g, d in drawings.items()]
