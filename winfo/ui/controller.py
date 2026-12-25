"""Ties the strip to its toolbar and flyout: what appears when, and what the user's actions change."""

from dataclasses import replace
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from winfo import placement
from winfo.claude.details import gadget_details
from winfo.config import CLAUDE_GADGETS, Edge, GadgetId, Layer, StripConfig
from winfo.month import Month
from winfo.placement import Rect
from winfo.ui import graphs, theme, toolbar
from winfo.ui.designs import claude
from winfo.ui.displays import current_displays
from winfo.ui.flyout import Flyout
from winfo.ui.strip import Strip
from winfo.ui.toolbar import Toolbar
from winfo.view import details

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date

    from PySide6.QtWidgets import QWidget

    from winfo.claude.details import Details as ClaudeDetails
    from winfo.events import Column, Kind
    from winfo.placement import Display
    from winfo.ui.designs.base import Drawing, Spot
    from winfo.view import View
    from winfo.win32.appbar import AppBar

# How long they stay after the pointer has left, so that it can be moved onto them.
FLYOUT_LINGER_MS = 260
TOOLBAR_LINGER_MS = 420
_UNDOCK_GAP = 24


class Calendar(Protocol):
    """What the controller needs of ``service.CalendarService``."""

    def open(self, day: date, whole_month: bool = False, kind: Kind | None = None) -> None: ...
    def want(self, first: date, after: date, opened: bool = False) -> tuple[Column, ...]: ...
    def rest(self) -> None: ...
    def look(self) -> None: ...


class StripController(QObject):
    config_changed = Signal(object)  # a StripConfig the user made with the mouse
    settings_requested = Signal()
    switched = Signal(object)  # settings of the whole app that a switch in the strip changes, by name
    refresh_requested = Signal()

    def __init__(
        self,
        calendar: Calendar,
        displays: Callable[[], tuple[Display, ...]] = current_displays,
        appbar: AppBar | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._displays = displays
        self._calendar = calendar
        self._config: StripConfig | None = None
        self._view: View | None = None
        self._gadget: GadgetId | None = None  # the one the flyout is about
        self._zone = ""  # and the part of it
        self.strip = Strip(displays, appbar)
        self.toolbar = Toolbar()
        self.flyout = Flyout()
        self._flyout_timer = self._timer(FLYOUT_LINGER_MS, self.hide_flyout)
        self._toolbar_timer = self._timer(TOOLBAR_LINGER_MS, self.toolbar.hide)

        self.strip.pointed_at.connect(self._pointed_at)
        self.strip.left.connect(self._left)
        self.strip.clicked.connect(self._gadget_clicked)
        self.strip.switch_clicked.connect(lambda key: self.switched.emit(claude.switched(key)))
        self.strip.day_clicked.connect(self._open_day)
        self.strip.month_turned.connect(self._month_turned_in_strip)
        self.strip.wheel_turned.connect(self._wheel_turned)
        self.strip.drag_started.connect(self._drag_started)
        self.strip.dropped.connect(self._change)
        self.strip.drag_cancelled.connect(self.hide_extras)
        self.toolbar.entered.connect(self._toolbar_timer.stop)
        self.toolbar.left.connect(self._left)
        self.toolbar.clicked.connect(self._button_clicked)
        self.toolbar.grip_pressed.connect(self.strip.press)
        self.toolbar.grip_moved.connect(self.strip.drag)
        self.toolbar.grip_released.connect(self._grip_released)
        self.toolbar.grip_lost.connect(self.strip.mouse_lost)
        self.flyout.entered.connect(self._flyout_timer.stop)
        self.flyout.left.connect(self._left)
        self.flyout.day_clicked.connect(self._open_day)
        self.flyout.event_clicked.connect(lambda e: self._calendar.open(e.day, kind=e.kind))
        self.flyout.month_turned.connect(self._month_turned_in_flyout)
        self.flyout.minutes_chosen.connect(self._choose_minutes)

    def _timer(self, delay: int, action: Callable[[], None]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(delay)
        timer.timeout.connect(action)
        return timer

    # --- from the app -------------------------------------------------------------------------

    def watch_displays(self) -> None:
        """Place the strip again whenever displays come, go or change."""
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._watch_screen)
        app.screenRemoved.connect(self._displays_changed)
        app.primaryScreenChanged.connect(self._displays_changed)
        for screen in app.screens():
            self._watch_screen(screen)

    def _watch_screen(self, screen) -> None:
        screen.geometryChanged.connect(self._displays_changed)
        screen.availableGeometryChanged.connect(self._displays_changed)
        screen.logicalDotsPerInchChanged.connect(self._displays_changed)
        self._displays_changed()

    def _displays_changed(self, *_) -> None:
        # Not at once: Windows reports one change in several steps, and Qt's list of displays is updated in between.
        QTimer.singleShot(0, self, self._place_again)

    def _place_again(self) -> None:
        before = self.strip.geometry()
        self.strip.refit()
        if self.strip.geometry() != before:
            self.hide_extras()  # they are beside the old place

    @property
    def view(self) -> View | None:
        return self._view

    @property
    def shows_claude(self) -> bool:
        return self._config is not None and any(g in CLAUDE_GADGETS for g in self._config.shown)

    def float_place(self) -> tuple[str, int, int]:
        """Where a docked strip goes when it is undocked in the settings: a little away from its edge."""
        display = self.strip.display()
        if display is None:
            return "", 0, 0
        place = placement.keep_inside(_rect(self.strip), display.work, _UNDOCK_GAP)
        return display.identity, place.x - display.area.x, place.y - display.area.y

    def set_config(self, config: StripConfig) -> None:
        if config == self._config:  # such as a change made here, on its way back from being saved
            return
        self._config = config
        self.strip.set_config(config)
        self.toolbar.set_appearance(config.theme, theme.TOOLBAR_OPACITY, config.blur)
        self.toolbar.set_refresh(self.shows_claude)
        self.toolbar.set_vertical(self.strip.vertical)
        self.toolbar.set_layer(config.effective_layer)
        self.flyout.set_appearance(config.theme, theme.FLYOUT_OPACITY, config.blur)

    def show_view(self, view: View) -> None:
        self._view = view
        self.strip.show_view(view)
        if self.flyout.isVisible() and self._gadget is not None:
            if self._gadget in CLAUDE_GADGETS and self._claude_details(self._gadget, self._zone) is None:
                self.hide_flyout()  # such as a limit that is gone
            else:
                self._fill_flyout()
                self._place_flyout()
        for window in (self.strip, self.toolbar, self.flyout):
            window.backing.refresh()

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.strip.refit()
            self.strip.show()
        else:
            self.hide_extras()
            self.strip.hide()

    def close(self) -> None:
        self.hide_extras()
        for window in (self.strip.guide, self.toolbar, self.flyout, self.strip):
            window.close()

    # --- toolbar and flyout -------------------------------------------------------------------

    def _pointed_at(self, gadget: GadgetId | None) -> None:
        self._toolbar_timer.stop()
        if not self.toolbar.isVisible():
            self.show_toolbar()
        if gadget is None:  # between two gadgets: leave the flyout as it is
            return
        zone = self.strip.zone
        if zone is not None and zone.switch:
            self.hide_flyout()
            return
        self._flyout_timer.stop()
        key = zone.key if zone else claude.default_zone(self._config.design, gadget)
        if gadget is not self._gadget:
            self.show_flyout(gadget, key)
        elif key != self._zone and self._claude_details(gadget, key) is not None:
            self._zone = key
            self._fill_flyout()
            self._place_flyout()

    def show_toolbar(self) -> None:
        if display := self.strip.display():
            _move(self.toolbar, self._toolbar_rect(display))
            self.toolbar.conceal(False)
            self.toolbar.show()

    def _toolbar_rect(self, display: Display) -> Rect:
        size = self.toolbar.size()
        strip = _rect(self.strip)
        return placement.place_toolbar(strip, size.width(), size.height(), display.work, self.strip.vertical)

    def show_flyout(self, gadget: GadgetId, zone: str = "") -> None:
        display = self.strip.display()
        place = self.strip.gadget_rect(gadget)
        if self._view is None or display is None or place is None:
            return
        self.hide_flyout()
        if gadget in CLAUDE_GADGETS and self._claude_details(gadget, zone) is None:
            return  # such as the heading above the limits
        self._gadget, self._zone = gadget, zone
        self.flyout.room = placement.flyout_room(_rect(self.strip), display.work, self.strip.vertical)
        self._fill_flyout(opened=True)
        self._place_flyout()
        self.flyout.show()

    def _place_flyout(self) -> None:
        """Beside its gadget. Also after its size changed, so that it never grows over the strip."""
        display = self.strip.display()
        place = self.strip.part_rect(self._gadget, self._zone)
        if display is None or place is None:
            return
        place.translate(self.strip.pos())
        anchor = Rect(place.x(), place.y(), place.width(), place.height())
        size = self.flyout.size()
        rect = placement.place_flyout(
            anchor, size.width(), size.height(), self._toolbar_rect(display), display.work, self.strip.vertical
        )
        if (rect.x, rect.y) != self.flyout.pos().toTuple():
            _move(self.flyout, rect)

    def _fill_flyout(self, opened: bool = False) -> None:
        if self._gadget is GadgetId.CALENDAR:
            today = self._view.now.date()
            self._show_months(self.flyout.month or Month.of(today), opened)
        elif self._gadget in graphs.GADGETS:
            self.flyout.show_graphs(self._draw_graphs)
        elif self._gadget in CLAUDE_GADGETS:
            self.flyout.show_details(self._claude_details(self._gadget, self._zone))
        else:
            self.flyout.show_details(details(self._gadget, self._view))

    def _claude_details(self, gadget: GadgetId, zone: str) -> ClaudeDetails | None:
        if self._view is None or self._view.claude is None:
            return None
        days = claude.chart_days(self._config.design, self._view.claude.chart_days)
        return gadget_details(gadget, zone, self._view.claude, days)

    def _show_months(self, month: Month, opened: bool = False) -> None:
        if opened:
            self._calendar.look()
        columns = self._calendar.want(*month.around(), opened)
        self.flyout.show_months(month, self._view.now.date(), columns)

    def events_changed(self) -> None:
        if self.flyout.month is not None:
            self._show_months(self.flyout.month)
            self._place_flyout()

    def _month_turned_in_flyout(self, month: Month) -> None:
        self._show_months(month)
        self._place_flyout()
        if self.strip.answers_clicks(GadgetId.CALENDAR):
            self.strip.show_month(month)

    def _month_turned_in_strip(self, month: Month) -> None:
        if self.flyout.month is not None:
            self._show_months(month)
            self._place_flyout()

    def _draw_graphs(self, under_pointer: Spot | None) -> Drawing:
        return graphs.draw_graphs(self._gadget, self._view, self._config.graph_minutes, self.flyout.room, under_pointer)

    def _choose_minutes(self, minutes: int) -> None:
        config = replace(self._config, graph_minutes=minutes)
        self.set_config(config)
        self._fill_flyout()
        self.config_changed.emit(config)

    def hide_flyout(self) -> None:
        self._flyout_timer.stop()
        self._gadget, self._zone = None, ""
        self.flyout.hide()
        self.flyout.clear()
        self._calendar.rest()

    def hide_extras(self) -> None:
        self._toolbar_timer.stop()
        self.toolbar.hide()
        self.hide_flyout()

    def _left(self) -> None:
        self._flyout_timer.start()
        self._toolbar_timer.start()

    # --- actions ------------------------------------------------------------------------------

    def _drag_started(self) -> None:
        self.hide_flyout()
        self._toolbar_timer.stop()
        # When the grip is dragged the toolbar has the mouse, and would lose it if it were hidden.
        self.toolbar.conceal(True)

    def _grip_released(self, pointer) -> None:
        self.strip.release(pointer)
        self.toolbar.hide()

    def _change(self, config: StripConfig) -> None:
        self.toolbar.hide()
        self.set_config(config)
        self.config_changed.emit(config)

    def set_on_top(self, on_top: bool) -> None:
        self._change(replace(self._config, layer=Layer.TOP if on_top else Layer.BEHIND))

    def _button_clicked(self, button: str) -> None:
        if button == toolbar.LAYER:
            layers = list(Layer)
            if self._config.edge is Edge.FLOAT:  # it has no edge to reserve space at
                layers.remove(Layer.RESERVE)
            after = layers.index(self._config.effective_layer) + 1
            self._change(replace(self._config, layer=layers[after % len(layers)]))
            self.show_toolbar()
        elif button == toolbar.REFRESH:
            self.refresh_requested.emit()
        elif button == toolbar.SETTINGS:
            self.settings_requested.emit()

    def _open_day(self, day: date) -> None:
        self._calendar.open(day)

    def _gadget_clicked(self, gadget: GadgetId) -> None:
        if gadget is GadgetId.CALENDAR and self._view is not None:
            today: date = self._view.now.date()
            self._calendar.open(today, whole_month=True)

    def _wheel_turned(self, gadget: GadgetId, steps: int) -> None:
        if gadget is GadgetId.CALENDAR and self.flyout.isVisible():
            self.flyout.turn(steps)


def _rect(window: QWidget) -> Rect:
    g = window.geometry()
    return Rect(g.x(), g.y(), g.width(), g.height())


def _move(window: QWidget, rect: Rect) -> None:
    window.move(rect.x, rect.y)
