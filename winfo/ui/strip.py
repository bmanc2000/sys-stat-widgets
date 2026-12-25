"""The strip itself: one window showing the gadgets, docked to an edge or floating, moved by dragging."""

import math
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal

from winfo import placement
from winfo.config import Edge, GadgetId, Layer, StripConfig
from winfo.month import Month
from winfo.placement import Rect
from winfo.ui.designs import get_design
from winfo.ui.designs.base import Box, Browsing, Drawing, Layout, Place, Zone, paint
from winfo.ui.displays import current_displays
from winfo.ui.flyout import wheel_steps
from winfo.ui.glass import GlassWindow
from winfo.ui.guide import Guide
from winfo.ui.painting import painting
from winfo.win32.appbar import AppBar
from winfo.win32.messages import Event

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtGui import QMouseEvent, QPaintEvent, QWheelEvent

    from winfo.placement import Display
    from winfo.view import View

DRAG_THRESHOLD = 5
_SPILL = 2  # graph lines and round ends reach slightly outside a gadget
_BROWSED_MS = 30_000  # how long another month stays after the pointer has left the calendar
_CORRECTIONS = 3


@dataclass(frozen=True, slots=True)
class _Fit:
    """What there is room for along an edge, and how large that is."""

    drawings: dict[GadgetId, Drawing]  # also those left out
    layout: Layout
    scale: float
    left_out: tuple[GadgetId, ...]
    width: int
    height: int


class Strip(GlassWindow):
    pointed_at = Signal(object)  # a GadgetId, or None between gadgets
    left = Signal()
    clicked = Signal(object)  # a GadgetId
    switch_clicked = Signal(str)  # the key of a zone that is a switch
    day_clicked = Signal(object)  # a date, in a calendar that is used in the strip itself
    wheel_turned = Signal(object, int)  # a GadgetId and the steps towards the user
    month_turned = Signal(object)  # the Month now shown in the strip's own calendar, by the user
    drag_started = Signal()
    dropped = Signal(object)  # the StripConfig with the new place
    drag_cancelled = Signal()
    desktop_event = Signal(object)  # an Event that concerns more than this window

    watches_display = True

    def __init__(
        self, displays: Callable[[], tuple[Display, ...]] = current_displays, appbar: AppBar | None = None
    ) -> None:
        super().__init__("winfo")
        self._all_displays = displays
        self.appbar = appbar or AppBar()
        self._reserved: tuple[str, Rect] | None = None  # display and place of the space reserved now
        self._config = StripConfig()
        self._freed: tuple[str, Rect, Rect] | None = None  # the same, given back, and the work area at that moment
        self.covered = False  # hidden because of a full-screen app; reserved space is kept meanwhile
        self._view: View | None = None
        # These two are one picture of the strip: every place has a drawing. Only ``refit`` replaces them.
        self._drawings: dict[GadgetId, Drawing] = {}
        self.layout_ = Layout(1, 1, (), ())
        self._placed: QRect | None = None
        self._corrections = 0
        self.scale = 1.0
        self.left_out: tuple[GadgetId, ...] = ()  # gadgets there is no room for
        self.guide = Guide()
        self._target: placement.Target | None = None  # while dragging: where the strip would go now
        self._landing: dict[tuple[str, Edge], _Fit] = {}  # how it would be there, worked out once a second
        self._pressed_at: QPointF | None = None
        self._grab = QPointF()  # pointer position within the strip when the drag began
        self._dragging = False
        self._attached = False  # to its edge, along which it slides while it is dragged
        self._turned = 0
        self._second_click = False
        self.browsing = Browsing()
        self.zone: Zone | None = None  # under the pointer
        self._zone_gadget: GadgetId | None = None  # the one it is in
        self._browsed_timer = QTimer(self)
        self._browsed_timer.setSingleShot(True)
        self._browsed_timer.setInterval(_BROWSED_MS)
        self._browsed_timer.timeout.connect(lambda: self.turn(0))

    # --- content ------------------------------------------------------------------------------

    @property
    def vertical(self) -> bool:
        return placement.is_vertical(self._config.edge)

    @property
    def dragging(self) -> bool:
        return self._dragging

    def set_config(self, config: StripConfig) -> None:
        if config.design is not self._config.design:
            self.browsing = Browsing()
        self._config = config
        on_top = config.effective_layer is not Layer.BEHIND
        self.set_appearance(config.theme, config.opacity, config.blur, on_top)
        self.refit()

    def show_view(self, view: View) -> None:
        """Repaint only what looks different from before."""
        self._view = view
        self._landing.clear()
        drawings = self._draw(view, self._config)
        if not self._dragging and _sizes(drawings) != _sizes(self._drawings):
            self.refit()
            return
        for gadget, before in self._drawings.items():
            drawing = drawings.get(gadget)
            # While dragging the layout stays as it is, so gadgets that came, went or changed size wait for the drop.
            if drawing is None or drawing == before or (drawing.width, drawing.height) != (before.width, before.height):
                continue
            self._drawings[gadget] = drawing
            if (rect := self.gadget_rect(gadget)) is not None:
                self.update(rect.adjusted(-_SPILL, -_SPILL, _SPILL, _SPILL))

    def _draw(self, view: View, config: StripConfig) -> dict[GadgetId, Drawing]:
        design, vertical = get_design(config.design), placement.is_vertical(config.edge)
        drawings = ((g, design.draw(g, vertical, view, self.browsing)) for g in config.shown)
        return {g: d for g, d in drawings if d is not None}

    # --- a calendar that is used in the strip itself ------------------------------------------

    def answers_clicks(self, gadget: GadgetId) -> bool:
        """Whether the gadget is used in place, by clicks and with the wheel."""
        drawing = self._drawings.get(gadget)
        return drawing is not None and bool(drawing.spots)

    def turn(self, months: int) -> None:
        """Show an earlier or later month; 0 goes back to the current one."""
        if self._view is not None:
            today = Month.of(self._view.now.date())
            self.show_month((self.browsing.month or today).move(months) if months else today)

    def _turn_by_hand(self, months: int) -> None:
        self.turn(months)
        self.month_turned.emit(self.browsing.month or Month.of(self._view.now.date()))

    def show_month(self, month: Month) -> None:
        """In the calendars that are used in the strip itself."""
        if self._view is not None:
            today = Month.of(self._view.now.date())
            self._browse(replace(self.browsing, month=None if month == today else month))
            if not self.browsing.hovered and self.browsing.month is not None:
                self._browsed_timer.start()

    def _browse(self, browsing: Browsing) -> None:
        if browsing != self.browsing:
            self.browsing = browsing
            if self._view is not None:
                self.show_view(self._view)

    def _point_at(self, position: QPointF | None) -> None:
        """Show the arrows, and mark what a click would do."""
        place = None if position is None else self._place_at(position)
        hovered = place is not None and self.answers_clicks(place.gadget)
        spot = zone = None
        if place is not None:
            drawing = self._drawings[place.gadget]
            x = position.x() / self.scale - place.x - place.inset
            y = position.y() / self.scale - place.y - place.inset
            spot = next((s for s in drawing.spots if s.contains(x, y)), None)
            zone = next((z for z in drawing.zones if z.contains(x, y)), None)
        if spot != self.browsing.under_pointer or zone != self.zone:
            click = spot is not None or (zone is not None and zone.switch)
            self.setCursor(Qt.CursorShape.PointingHandCursor if click else Qt.CursorShape.ArrowCursor)
        self._mark(zone, None if place is None else place.gadget)
        if hovered:
            self._browsed_timer.stop()
        elif self.browsing.month is not None and not self._browsed_timer.isActive():
            self._browsed_timer.start()
        self._browse(replace(self.browsing, hovered=hovered, under_pointer=spot))

    def _mark(self, zone: Zone | None, gadget: GadgetId | None) -> None:
        """Show which part of a gadget the pop-up is about, or a click would change."""
        if zone == self.zone and (zone is None or gadget is self._zone_gadget):
            return
        for each in {self._zone_gadget, gadget}:
            if each is not None and (rect := self.gadget_rect(each)) is not None:
                self.update(rect)
        self.zone, self._zone_gadget = zone, gadget if zone else None

    # --- place --------------------------------------------------------------------------------

    def _displays(self) -> tuple[Display, ...]:
        """With the space reserved for this strip counted as free: that is where it goes."""
        displays = self._all_displays()
        if self._reserved is not None:
            identity, space = self._reserved
        elif self._freed is not None:
            # Qt learns a little later that the space is free again. Until then its work area is the old one.
            identity, space, stale = self._freed
            if not any(d.identity == identity and d.work == stale for d in displays):
                self._freed = None
                return displays
        else:
            return displays
        return tuple(replace(d, work=d.work.union(space)) if d.identity == identity else d for d in displays)

    def _reserve(self, display: Display, fit: _Fit) -> Rect | None:
        """Reserve space for the strip, or give it back, as the settings ask. Returns the reserved band."""
        wanted = self._config.effective_layer is Layer.RESERVE and (self.isVisible() or self.covered)
        if not wanted or not fit.drawings:
            self._give_space_back()
            return None
        self._reserved = self._freed = None
        # Displays start at the same point in Qt's units and in pixels; within them everything is scaled.
        left, top, pixels = display.area.x, display.area.y, display.pixels
        thickness = math.ceil(round((fit.width if self.vertical else fit.height) * pixels, 3))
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
        display = placement.find_display(displays, self._config.display)
        work = display.work
        fit = self._fit(self._config, work)
        space = self._reserve(display, fit)
        if space is not None and (space.width, space.height)[self.vertical] != (work.width, work.height)[self.vertical]:
            # Something else, such as a moved taskbar, leaves less or more of the edge than was known.
            work = space
            fit = self._fit(self._config, work)
            space = self._reserve(display, fit)
        self._drawings, self.layout_, self.scale, self.left_out = fit.drawings, fit.layout, fit.scale, fit.left_out
        if self._config.edge is Edge.FLOAT:
            # A remembered position means nothing on another display.
            known = not self._config.display or placement.match_display((display,), self._config.display) is not None
            x, y = (self._config.x, self._config.y) if known else (work.width - fit.width - 24, 24)
            rect = placement.float_at(display, x, y, fit.width, fit.height)
        else:
            rect = placement.dock(
                space or work, self._config.edge, fit.width, fit.height, self._config.align, self._config.along
            )
        self._placed = QRect(rect.x, rect.y, rect.width, rect.height)
        self.setGeometry(self._placed)
        self.set_panes(self.layout_.panes, self.scale)
        self.update()

    def _fit(self, config: StripConfig, work: Rect) -> _Fit:
        """The strip as it would be with these settings in this work area."""
        design, vertical = get_design(config.design), placement.is_vertical(config.edge)
        drawings = self._draw(self._view, config)
        items = list(drawings.items())

        def length(count: int) -> float:
            layout = design.arrange(items[:count], vertical)
            return layout.height if vertical else layout.width

        count, scale = placement.fit(length, len(items), work.height if vertical else work.width)
        layout = design.arrange(items[:count], vertical)
        width, height = (math.ceil(round(v * scale, 3)) for v in (layout.width, layout.height))
        return _Fit(drawings, layout, scale, tuple(g for g, _ in items[count:]), width, height)

    def _check_place(self) -> None:
        """Put the strip back if Windows moved or resized it, as it does when the scaling under it changes."""
        if self._placed is None or self._dragging:
            return
        if self.geometry() == self._placed:
            self._corrections = 0
        elif self._corrections < _CORRECTIONS:  # a display smaller than Windows lets a window be must not cause a loop
            self._corrections += 1
            QTimer.singleShot(0, self, self.refit)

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

    def part_rect(self, gadget: GadgetId, key: str) -> QRect | None:
        """The same for a zone that is like a gadget of its own; otherwise the whole gadget's."""
        rect, drawing = self.gadget_rect(gadget), self._drawings.get(gadget)
        zone = next((z for z in drawing.zones if z.key == key and z.apart), None) if drawing else None
        if rect is None or zone is None:
            return rect
        place = next(p for p in self.layout_.places if p.gadget is gadget)
        left, top = (place.x + place.inset + zone.x) * self.scale, (place.y + place.inset + zone.y) * self.scale
        part = QRectF(left, top, zone.width * self.scale, zone.height * self.scale)
        return part.toAlignedRect().intersected(rect)

    def gadget_at(self, position: QPointF) -> GadgetId | None:
        place = self._place_at(position)
        return None if place is None else place.gadget

    def _place_at(self, position: QPointF) -> Place | None:
        x, y = position.x() / self.scale, position.y() / self.scale
        places = self.layout_.places
        return next((p for p in places if p.x <= x < p.x + p.width and p.y <= y < p.y + p.height), None)

    # --- dragging -----------------------------------------------------------------------------
    # Also called by the toolbar's grip, which has the mouse while it is dragged.

    def press(self, pointer: QPointF) -> None:
        self._pressed_at = pointer
        self._attached = self._config.edge is not Edge.FLOAT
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
        displays = self._displays()
        if not displays:
            return
        self._target = self._aim(displays, pointer)
        if self._attached:
            self.drag_to(self._on_edge(pointer, self._target.display.work), self._grab)
        else:
            self.drag_to(pointer, self._grab)
        self.guide.mark(self._landing_place(self._target), self.backing)

    def _aim(self, displays: tuple[Display, ...], pointer: QPointF) -> placement.Target:
        """Where the strip would go if it were dropped now."""
        edge = self._config.edge
        if self._attached:
            display = placement.display_at(displays, pointer.x(), pointer.y())
            at_home = display == placement.find_display(displays, self._config.display)
            moved = pointer - self._pressed_at
            self._attached = at_home and not placement.pulled_away(edge, moved.x(), moved.y())
        if self._attached:
            target = placement.Target(display, edge)
        else:
            target = placement.snap(displays, pointer.x(), pointer.y(), self._target)
        if target.edge is not None:  # where it is now, which stays if there is no room to slide
            target = replace(target, align=self._config.align, along=self._config.along)
        fit = self._landing_fit(target)
        if fit is None:
            return target
        # The same part of the strip stays under the pointer, also when it turns.
        part = self._grab.y() / self.height() if self.vertical else self._grab.x() / self.width()
        if placement.is_vertical(target.edge):
            return placement.settle(target, fit.height, pointer.y() - part * fit.height)
        return placement.settle(target, fit.width, pointer.x() - part * fit.width)

    def _on_edge(self, pointer: QPointF, work: Rect) -> QPointF:
        """The pointer moved so that the strip only slides along its edge, and not past its ends."""
        x, y = pointer.toTuple()
        if self.vertical:
            top = min(max(y - self._grab.y(), work.y), max(work.bottom - self.height(), work.y))
            return QPointF(self._pressed_at.x(), top + self._grab.y())
        left = min(max(x - self._grab.x(), work.x), max(work.right - self.width(), work.x))
        return QPointF(left + self._grab.x(), self._pressed_at.y())

    def _landing_fit(self, target: placement.Target) -> _Fit | None:
        display, edge = target.display, target.edge
        if edge is None or self._view is None:
            return None
        fit = self._landing.get((display.identity, edge))
        if fit is None:
            fit = self._landing[display.identity, edge] = self._fit(replace(self._config, edge=edge), display.work)
        return fit

    def _landing_place(self, target: placement.Target) -> Rect | None:
        """Exactly where a strip dropped now would dock, at its size there."""
        fit = self._landing_fit(target)
        if fit is None:
            return None
        return placement.dock(target.display.work, target.edge, fit.width, fit.height, target.align, target.along)

    def release(self, pointer: QPointF) -> None:
        """Dock at the marked edge, or float where the strip was dropped."""
        displays = self._displays()
        if not self._dragging or not displays:
            self._end_drag()
            return
        target, stayed = self._aim(displays, pointer), self._attached
        self._end_drag()
        display, edge = target.display, target.edge
        config = replace(self._config, edge=edge or Edge.FLOAT, align=target.align, along=target.along)
        if not stayed:  # one that only slid stays on "the main display", whichever that is
            config = replace(config, display=display.identity)
        if edge is None:
            fit = self._fit(config, display.work)
            x, y = self.x(), self.y()
            if not self.vertical:  # it turns upright: keep the same part of it under the pointer
                x = round(pointer.x() - self._grab.y() / self.height() * fit.width)
                y = round(pointer.y() - self._grab.x() / self.width() * fit.height)
            at = placement.float_at(display, x - display.area.x, y - display.area.y, fit.width, fit.height)
            config = replace(config, x=at.x - display.area.x, y=at.y - display.area.y)
        if config == self._config:
            self.refit()  # back to where it was
        self.dropped.emit(config)

    def _end_drag(self) -> None:
        self._dragging, self._pressed_at, self._target = False, None, None
        self._attached = False
        self._landing.clear()
        self.guide.hide()

    def cancel_drag(self) -> None:
        """The button was released where this window could not see it, such as on the lock screen: go back."""
        dragged = self._dragging
        self._end_drag()
        if dragged:
            self.refit()
            self.drag_cancelled.emit()

    @override
    def mouse_lost(self) -> None:
        if self._pressed_at is not None:
            self.cancel_drag()

    @override
    def noticed(self, event: Event) -> None:
        if event is Event.LOCKED:
            self.mouse_lost()
        elif event is Event.TASKBAR:
            QTimer.singleShot(0, self, self._reserve_again)
        self.desktop_event.emit(event)

    def _reserve_again(self) -> None:
        """Explorer started again, and it is Explorer that keeps the list of who reserves space."""
        self._give_space_back()
        self.refit()

    # --- events -------------------------------------------------------------------------------

    @override
    def paintEvent(self, e: QPaintEvent) -> None:
        with painting(self) as p:
            p.scale(self.scale, self.scale)
            self.paint_glass(p)
            for place in self.layout_.places:
                rect = self.gadget_rect(place.gadget).adjusted(-_SPILL, -_SPILL, _SPILL, _SPILL)
                if e.region().intersects(rect):
                    p.save()
                    p.translate(place.x + place.inset, place.y + place.inset)
                    drawing, z = self._drawings[place.gadget], self.zone
                    if z is not None and not z.apart and place.gadget is self._zone_gadget and z in drawing.zones:
                        paint(p, (Box(z.x, z.y, z.width, z.height, "track"),), self.theme)
                    paint(p, drawing.shapes, self.theme)
                    p.restore()

    @override
    def event(self, e: QEvent) -> bool:
        handled = super().event(e)
        if e.type() in _MOVED:
            self._check_place()
        elif e.type() in _WINDOW_CHANGED and self._placed is not None:
            QTimer.singleShot(0, self, self.refit)
        return handled

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._second_click = False
            self.press(e.globalPosition())

    @override
    def mouseDoubleClickEvent(self, e: QMouseEvent) -> None:
        self.mousePressEvent(e)
        self._second_click = True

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
                if not self._second_click:  # a double-click opens one page; on an arrow it turns two months
                    self.day_clicked.emit(spot.action)
            else:
                self._turn_by_hand(spot.action)
                self._point_at(e.position())  # there may be something else now
        elif self.zone is not None and self.zone.switch:
            self.switch_clicked.emit(self.zone.key)
            self._point_at(e.position())
        elif not self._second_click:
            gadget = self.gadget_at(e.position())
            if gadget is not None and not self.answers_clicks(gadget):
                self.clicked.emit(gadget)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        steps, self._turned = wheel_steps(self._turned, e)
        gadget = self.gadget_at(e.position())
        if steps and gadget is not None:
            if self.answers_clicks(gadget):
                self._turn_by_hand(steps)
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
        if not self.covered:
            self._give_space_back()
        self._end_drag()
        self._browsed_timer.stop()
        self.turn(0)
        super().hideEvent(e)

    @override
    def closeEvent(self, e) -> None:
        self._give_space_back()
        super().closeEvent(e)

    def _give_space_back(self) -> None:
        if self._reserved is not None:
            identity, space = self._reserved
            work = next((d.work for d in self._all_displays() if d.identity == identity), None)
            self._freed = None if work is None else (identity, space, work)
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


_MOVED = {QEvent.Type.Move, QEvent.Type.Resize}
_WINDOW_CHANGED = {QEvent.Type.DevicePixelRatioChange, QEvent.Type.WinIdChange}


def _sizes(drawings: dict[GadgetId, Drawing]) -> list[tuple[GadgetId, float, float]]:
    return [(g, d.width, d.height) for g, d in drawings.items()]
