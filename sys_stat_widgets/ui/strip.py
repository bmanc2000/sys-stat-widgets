"""The strip itself: one window showing the gadgets, docked to an edge or floating, moved by dragging."""

import math
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal

from sys_stat_widgets import placement
from sys_stat_widgets.config import Edge, GadgetId, Layer, StripConfig
from sys_stat_widgets.month import Month
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Box, Browsing, Drawing, Layout, OpenIn, Pin, Place, Zone, paint
from sys_stat_widgets.ui.flyout import wheel_steps
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.ui.guide import Guide
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.ui.places import Content, Fit, Places
from sys_stat_widgets.win32.messages import Event

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent, QPaintEvent, QWheelEvent

    from sys_stat_widgets.placement import Display, Rect
    from sys_stat_widgets.view import View
    from sys_stat_widgets.win32.zorder import Front

DRAG_THRESHOLD = 5
_SPILL = 2  # graph lines and round ends reach slightly outside a gadget
_BROWSED_MS = 30_000  # how long another month stays after the pointer has left the calendar
_CORRECTIONS = 3
_LOOK_MS = 100  # how often to look whether the user has left a strip that a click brought to the front
# For ``GlassWindow.set_appearance``: above all others, behind them, or like any other window.
_ON_TOP = {Layer.TOP: True, Layer.RESERVE: True, Layer.NORMAL: None, Layer.BEHIND: False}


class Strip(GlassWindow):
    pointed_at = Signal(object)  # a GadgetId, or None between gadgets
    passed_over = Signal()  # the pointer is on a strip that is behind, which does not react to that
    came_forward = Signal()  # a click put it before other windows
    went_back = Signal()  # it is behind them again
    left = Signal()
    clicked = Signal(object)  # a GadgetId
    switch_clicked = Signal(str)  # the key of a zone that is a switch
    day_clicked = Signal(object)  # a date, in a calendar that is used in the strip itself
    event_clicked = Signal(object)  # an OpenIn
    pin_toggled = Signal(str)  # the name of a program
    wheel_turned = Signal(object, int)  # a GadgetId and the steps towards the user
    month_turned = Signal(object)  # the Month now shown in the strip's own calendar, by the user
    drag_started = Signal()
    dropped = Signal(object)  # the StripConfig with the new place
    drag_cancelled = Signal()
    moved = Signal()  # another place or size, not by dragging
    desktop_event = Signal(object)  # an Event that concerns more than this window

    watches_display = True

    def __init__(self, places: Places | None = None) -> None:
        super().__init__("sys-stat-widgets")
        self.places = places or Places()
        self.number = 0  # which group of the settings it shows
        self.takes_place = False  # the user has it shown, though a full-screen app may hide it now
        self.covered = False  # hidden because of a full-screen app; its place and reserved space are kept meanwhile
        self._config = StripConfig()
        self._content: Content | None = None  # drawn from the view and settings there are now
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
        self._landing: dict[bool, Content] = {}  # its drawings when upright and when flat, made once a second
        self._pressed_at: QPointF | None = None
        self._grab = QPointF()  # pointer position within the strip when the drag began
        self._dragging = False
        self._attached = False  # to its edge, along which it slides while it is dragged
        self._turned = 0
        self._second_click = False
        self._front: Front | None = None  # while a strip that is kept behind is in front
        self._front_timer = QTimer(self)
        self._front_timer.setInterval(_LOOK_MS)
        self._front_timer.timeout.connect(self._look_whether_left)
        self._only_raised = False  # by the last click, which does nothing else then
        self.browsing = Browsing()
        self.zone: Zone | None = None  # under the pointer
        self._zone_gadget: GadgetId | None = None  # the one it is in
        self._browsed_timer = QTimer(self)
        self._browsed_timer.setSingleShot(True)
        self._browsed_timer.setInterval(_BROWSED_MS)
        self._browsed_timer.timeout.connect(lambda: self.turn(0))
        self.places.add(self)

    # --- content ------------------------------------------------------------------------------

    @property
    def config(self) -> StripConfig:
        return self._config

    @property
    def ready(self) -> bool:
        """Whether there are readings to show."""
        return self._view is not None

    @property
    def reserves(self) -> bool:
        return self._config.effective_layer is Layer.RESERVE and (self.isVisible() or self.covered)

    def content(self) -> Content:
        if self._content is None:
            self._content = Content(self._config, self.draw(self._config))
        return self._content

    @property
    def vertical(self) -> bool:
        return self._config.upright

    @property
    def dragging(self) -> bool:
        return self._dragging

    def set_config(self, config: StripConfig) -> None:
        if config.design is not self._config.design:
            self.browsing = Browsing()
        self._config, self._content = config, None
        self._landing.clear()
        if config.effective_layer is not Layer.BEHIND:
            self._stop_looking()
        on_top = _ON_TOP[config.effective_layer] if self._front is None else None
        self.set_appearance(config.theme, config.opacity, config.blur, on_top)
        self.refit()

    def show_view(self, view: View) -> None:
        """Repaint only what looks different from before."""
        self._view, self._content = view, None
        self._landing.clear()
        if not self.takes_place or self.covered:  # it is drawn when it shows again
            return
        drawings = self.content().drawings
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

    def draw(self, config: StripConfig) -> dict[GadgetId, Drawing]:
        """The gadgets as they would be with these settings."""
        design, vertical = get_design(config.design), config.upright
        drawings = ((g, design.draw(g, vertical, self._view, self.browsing)) for g in config.shown)
        return {g: d for g, d in drawings if d is not None}

    # --- in front and behind ------------------------------------------------------------------

    @property
    def behind(self) -> bool:
        """Kept behind other windows, and not brought to the front now. It answers nothing but a click then."""
        return self._config.effective_layer is Layer.BEHIND and self._front is None

    def come_forward(self) -> None:
        """As a click does with any window. A strip that is always on top does not need it."""
        if self._config.stays_on_top:
            return
        if self.behind:
            self.backing.on_top = None
            self.follow()
            self._front = self.backing.come_forward()
            self._front_timer.start()
        else:
            self.backing.come_forward()
        self.came_forward.emit()

    def rise(self) -> None:
        """The user asked to see it, though not by a click on it: a normal window goes before the others."""
        if self._config.effective_layer is Layer.NORMAL:
            self.backing.rise()

    def go_back(self) -> None:
        """Behind all windows again, if that is where it is kept."""
        if self._front is None:
            return
        self._stop_looking()
        self._point_at(None)
        self.backing.on_top = False
        self.follow()
        self.went_back.emit()

    def _stop_looking(self) -> None:
        self._front = None
        self._front_timer.stop()

    def _look_whether_left(self) -> None:
        if self._front is not None and not self._dragging and self._front.left():
            self.go_back()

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
        hovered = place is not None and place.gadget is GadgetId.CALENDAR and self.answers_clicks(place.gadget)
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

    def refit(self) -> None:
        """Have all strips placed again. Needed when content, settings or displays change."""
        self.places.refit()

    def put(self, fit: Fit, rect: Rect) -> None:
        """Take this size and place. Only ``Places`` decides about them."""
        if self._dragging:
            return
        if not fit.layout.places:  # nothing to show, or no room for any of it: Windows lets the mouse through
            fit = replace(fit, layout=Layout(1, 1, (), ()))
            rect = replace(rect, width=1, height=1)
        placed = QRect(rect.x, rect.y, rect.width, rect.height)
        same = (fit.drawings, fit.layout, fit.scale) == (self._drawings, self.layout_, self.scale)
        self.left_out = fit.left_out
        if same and placed == self._placed == self.geometry():
            return
        # A copy, as ``show_view`` replaces drawings one by one.
        self._drawings, self.layout_, self.scale = dict(fit.drawings), fit.layout, fit.scale
        elsewhere = placed != self._placed
        self._placed = placed
        self.setGeometry(placed)
        self.set_panes(self.layout_.panes, self.scale)
        self.update()
        if elsewhere:
            self.moved.emit()

    def _check_place(self) -> None:
        """Put the strip back if Windows moved or resized it, as it does when the scaling under it changes."""
        if self._placed is None or self._dragging:
            return
        if self.geometry() == self._placed:
            self._corrections = 0
        elif self._corrections < _CORRECTIONS:  # a display smaller than Windows lets a window be must not cause a loop
            self._corrections += 1
            QTimer.singleShot(0, self, self.refit)

    def home(self) -> str:
        """The identity of the display the settings put it on, or of the main one while that is not connected."""
        displays = self.places.displays()
        return placement.find_display(displays, self._config.display).identity if displays else ""

    def display(self) -> Display | None:
        """The display the strip is on now."""
        displays = self.places.displays()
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
            self.come_forward()  # the toolbar's grip did not do that when it was pressed
            self._dragging = True
            self._point_at(None)
            self.drag_started.emit()
        displays = self.places.displays()
        if not displays:
            return
        self._target = self._aim(displays, pointer)
        if self._attached:
            self.drag_to(self._on_edge(pointer, self._target.display.work), self._grab)
        else:
            self.drag_to(pointer, self._grab)
        self.guide.mark(self._landing_place(self._target, pointer), self.backing)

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
        if target.edge is None:
            return target
        # Where it is now, which stays if there is no room to slide.
        target = replace(target, align=self._config.align, along=self._config.along)
        landing = self._landing_place(target, pointer)
        if landing is None:
            return target
        # The same part of the strip stays under the pointer, also when it turns.
        part = self._grab.y() / self.height() if self.vertical else self._grab.x() / self.width()
        if placement.is_vertical(target.edge):
            begin = pointer.y() - part * landing.height
        else:
            begin = pointer.x() - part * landing.width
        return self.places.land(self, target, self._landing_content(target.edge), begin)

    def _on_edge(self, pointer: QPointF, work: Rect) -> QPointF:
        """The pointer moved so that the strip only slides along its edge, and not past its ends."""
        x, y = pointer.toTuple()
        if self.vertical:
            top = min(max(y - self._grab.y(), work.y), max(work.bottom - self.height(), work.y))
            return QPointF(self._pressed_at.x(), top + self._grab.y())
        left = min(max(x - self._grab.x(), work.x), max(work.right - self.width(), work.x))
        return QPointF(left + self._grab.x(), self._pressed_at.y())

    def _landing_content(self, edge: Edge) -> Content:
        config = replace(self._config, edge=edge)
        if config.upright not in self._landing:
            self._landing[config.upright] = Content(config, self.draw(config))
        return self._landing[config.upright]

    def _landing_place(self, target: placement.Target, pointer: QPointF) -> Rect | None:
        """Exactly where a strip dropped now would be, at its size there. ``None`` if that is where it is dragged."""
        if self._view is None:
            return None
        if target.edge is None:
            return self._floating_place(target.display, pointer) if self._turns_when_floating else None
        return self.places.landing(self, target, self._landing_content(target.edge)).rect

    @property
    def _turns_when_floating(self) -> bool:
        return replace(self._config, edge=Edge.FLOAT).upright != self.vertical

    def floating_size(self, work: Rect) -> tuple[int, int]:
        """How large it would be if it floated on a display with this work area."""
        fit = self._landing_content(Edge.FLOAT).alone(work)
        return fit.width, fit.height

    def _floating_place(self, display: Display, pointer: QPointF) -> Rect:
        """Where it would float if it were dropped now."""
        width, height = self.floating_size(display.work)
        x, y = self.x(), self.y()
        if self._turns_when_floating:  # keep the same part of it under the pointer
            x = round(pointer.x() - self._grab.y() / self.height() * width)
            y = round(pointer.y() - self._grab.x() / self.width() * height)
        return placement.float_at(display, x - display.area.x, y - display.area.y, width, height)

    def release(self, pointer: QPointF) -> None:
        """Dock at the marked edge, or float where the strip was dropped."""
        displays = self.places.displays()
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
            at = self._floating_place(display, pointer)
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
            self.places.explorer_started()
        self.desktop_event.emit(event)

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
            self._only_raised = self.behind
            self.come_forward()
            self.press(e.globalPosition())

    @override
    def mouseDoubleClickEvent(self, e: QMouseEvent) -> None:
        raised = self._only_raised
        self.mousePressEvent(e)
        self._second_click = True
        self._only_raised = self._only_raised or raised  # a double-click on a strip that was behind only raises it too

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.drag(e.globalPosition())
            return
        if self._pressed_at is not None:
            self.cancel_drag()
        if self.behind:
            self.passed_over.emit()
            return
        self._point_at(e.position())
        self.pointed_at.emit(self.gadget_at(e.position()))

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self._pressed_at is None:
            return
        dragged = self._dragging
        self.release(e.globalPosition())
        if dragged or self.behind:  # it can have gone back while the button was held
            return
        self._point_at(e.position())
        if self._only_raised:
            self.pointed_at.emit(self.gadget_at(e.position()))  # what is under the pointer shows its pop-up now
            return
        if spot := self.browsing.under_pointer:
            if isinstance(spot.action, date | OpenIn | Pin):
                if not self._second_click:  # a double-click opens one page; on an arrow it turns two months
                    self._act(spot.action)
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

    def _act(self, action: date | OpenIn | Pin) -> None:
        if isinstance(action, Pin):
            self.pin_toggled.emit(action.name)
        else:
            (self.event_clicked if isinstance(action, OpenIn) else self.day_clicked).emit(action)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        if self.behind:
            e.accept()
            return
        steps, self._turned = wheel_steps(self._turned, e)
        gadget = self.gadget_at(e.position())
        if steps and gadget is not None:
            if gadget is GadgetId.CALENDAR and self.answers_clicks(gadget):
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
        self._end_drag()
        self.go_back()
        if not self.covered:
            self.takes_place = False
            self.refit()  # the others can have its place, and its reserved space is given back
        self._browsed_timer.stop()
        self.turn(0)
        super().hideEvent(e)

    @override
    def discard(self) -> None:
        self.guide.close()
        self.guide.deleteLater()
        super().discard()

    @override
    def closeEvent(self, e) -> None:
        self.takes_place = False
        self.places.remove(self)
        super().closeEvent(e)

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
