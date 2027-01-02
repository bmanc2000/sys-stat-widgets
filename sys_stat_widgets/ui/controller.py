"""Ties the strip to its toolbar and flyout: what appears when, and what the user's actions change."""

from dataclasses import replace
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from sys_stat_widgets import placement
from sys_stat_widgets.claude.details import gadget_details
from sys_stat_widgets.config import CLAUDE_GADGETS, Design, Edge, GadgetId, StripConfig
from sys_stat_widgets.groups import next_design
from sys_stat_widgets.month import Month
from sys_stat_widgets.placement import Rect
from sys_stat_widgets.ui import graphs, theme, toolbar
from sys_stat_widgets.ui.designs import claude
from sys_stat_widgets.ui.displays import current_displays
from sys_stat_widgets.ui.flyout import Flyout
from sys_stat_widgets.ui.places import Places
from sys_stat_widgets.ui.program_lists import add_programs
from sys_stat_widgets.ui.strip import Strip
from sys_stat_widgets.ui.tables import draw_details
from sys_stat_widgets.ui.toolbar import Toolbar
from sys_stat_widgets.view import details

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    from sys_stat_widgets.claude.details import Details as ClaudeDetails
    from sys_stat_widgets.events import Column, Kind
    from sys_stat_widgets.placement import Display
    from sys_stat_widgets.ui.designs.base import Drawing, OpenIn, Spot
    from sys_stat_widgets.ui.group_menu import GroupMenu
    from sys_stat_widgets.view import View
    from sys_stat_widgets.win32.appbar import AppBars

# How long they stay after the pointer has left, so that it can be moved onto them.
FLYOUT_LINGER_MS = 260
TOOLBAR_LINGER_MS = 420
_UNDOCK_GAP = 24


class Calendar(Protocol):
    """What the controller needs of ``service.CalendarService``."""

    def open(self, day: date, whole_month: bool = False, kind: Kind | None = None) -> None: ...
    def want(self, first: date, after: date, opened: bool = False) -> tuple[Column, ...]: ...
    def follow(self, today: date) -> tuple[Column, ...]: ...
    def rest(self) -> None: ...
    def look(self) -> None: ...


class StripController(QObject):
    config_changed = Signal(object)  # a StripConfig the user made with the mouse
    pin_toggled = Signal(str)  # the name of a program
    processes_wanted = Signal(bool)  # whether a list of processes can be seen here
    gpu_wanted = Signal(bool)  # the same for what a graphics card says about itself, such as its temperature
    settings_requested = Signal()
    hide_requested = Signal()  # this group only
    switched = Signal(object)  # settings of the whole app that a switch in the strip changes, by name
    refresh_requested = Signal()

    def __init__(
        self,
        calendar: Calendar,
        displays: Callable[[], tuple[Display, ...]] = current_displays,
        appbars: AppBars | None = None,
        parent: QObject | None = None,
        places: Places | None = None,
    ) -> None:
        """``places`` is shared by the strips that must not cover each other."""
        super().__init__(parent)
        self._calendar = calendar
        self._config: StripConfig | None = None
        self._view: View | None = None
        self._gadget: GadgetId | None = None  # the one the flyout is about
        self._zone = ""  # and the part of it
        self._flyout_gap: int | None = None  # of the calendar's flyout, from when it opened
        self._processes_wanted = self._gpu_wanted = False
        self._places = places or Places(displays, appbars, self)
        self.strip = Strip(self._places)
        self._toolbar_stays = False  # under the pointer, though the strip has changed its size
        self.toolbar = Toolbar()
        self.flyout = Flyout()
        self._menu: GroupMenu | None = None  # from the first right-click on
        self._flyout_timer = self._timer(FLYOUT_LINGER_MS, self.hide_flyout)
        self._toolbar_timer = self._timer(TOOLBAR_LINGER_MS, self._hide_toolbar)
        self._displays_timer = self._timer(0, self._place_again)

        self.strip.pointed_at.connect(self._pointed_at)
        self.strip.left.connect(self._left)
        self.strip.clicked.connect(self._gadget_clicked)
        self.strip.switch_clicked.connect(lambda key: self.switched.emit(claude.switched(key)))
        self.strip.day_clicked.connect(self._open_day)
        self.strip.event_clicked.connect(self._open_event)
        self.strip.pin_toggled.connect(self.pin_toggled)
        self.strip.month_turned.connect(self._month_turned_in_strip)
        self.strip.wheel_turned.connect(self._wheel_turned)
        self.strip.menu_requested.connect(self._open_menu)
        self.strip.drag_started.connect(self._drag_started)
        self.strip.dropped.connect(self._change)
        self.strip.drag_cancelled.connect(self.hide_extras)
        self.strip.moved.connect(self._strip_moved)
        self.toolbar.entered.connect(self._toolbar_timer.stop)
        self.toolbar.left.connect(self._toolbar_left)
        self.toolbar.clicked.connect(self._button_clicked)
        self.toolbar.clicked_back.connect(lambda button: self._button_clicked(button, back=True))
        self.toolbar.grip_pressed.connect(self.strip.press)
        self.toolbar.grip_moved.connect(self.strip.drag)
        self.toolbar.grip_released.connect(self._grip_released)
        self.toolbar.grip_lost.connect(self.strip.mouse_lost)
        self.flyout.entered.connect(self._flyout_timer.stop)
        self.flyout.left.connect(self._left)
        self.flyout.day_clicked.connect(self._open_day)
        self.flyout.event_clicked.connect(self._open_event)
        self.flyout.pin_toggled.connect(self.pin_toggled)
        self.flyout.month_turned.connect(self._month_turned_in_flyout)
        self.flyout.minutes_chosen.connect(self._choose_minutes)
        self.flyout.resized.connect(self._place_flyout)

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
        self._displays_timer.start()

    def _place_again(self) -> None:
        before = self.strip.geometry()
        self.strip.refit()
        if self.strip.geometry() != before:
            self.hide_extras()  # they are beside the old place

    def _strip_moved(self) -> None:
        """Such as to give way to a neighbour: what is open goes along."""
        if self.toolbar.isVisible() and not self._toolbar_stays:
            self._place_toolbar()
        if self.flyout.isVisible():
            if self.strip.gadget_rect(self._gadget) is None:
                self.hide_flyout()
            else:
                self._place_flyout()

    @property
    def view(self) -> View | None:
        return self._view

    @property
    def shows_claude(self) -> bool:
        return self._config is not None and any(g in CLAUDE_GADGETS for g in self._config.shown)

    @property
    def shows_gpu_figures(self) -> bool:
        config = self._config
        return config is not None and config.design in (Design.WIDE, Design.PANELS) and GadgetId.GPU in config.shown

    def float_place(self) -> tuple[str, int, int]:
        """Where a docked strip goes when it is undocked in the settings: a little away from its edge."""
        display = self.strip.display()
        if display is None:
            return "", 0, 0
        place = _rect(self.strip)
        if self.strip.ready:  # it may turn
            width, height = self.strip.floating_size(display.work)
            place = replace(place, width=width, height=height)
        place = placement.keep_inside(place, display.work, _UNDOCK_GAP)
        return display.identity, place.x - display.area.x, place.y - display.area.y

    @property
    def config(self) -> StripConfig | None:
        return self._config

    def set_group(self, number: int, name: str) -> None:
        """Which group of the settings this is, and what the toolbar calls it."""
        self.strip.number = number
        self.toolbar.set_name(name)

    def set_config(self, config: StripConfig) -> None:
        if config == self._config:  # such as a change made here, on its way back from being saved
            return
        self._config = config
        self.strip.set_config(config)
        self.toolbar.set_appearance(config.theme, theme.TOOLBAR_OPACITY, config.blur)
        self.toolbar.set_refresh(self.shows_claude)
        self.toolbar.set_turn(config.edge is Edge.FLOAT, config.upright)
        if not self._toolbar_stays:  # it turns when the pointer has left it
            self.toolbar.set_vertical(self.strip.vertical)
        self.toolbar.set_design(config.design)
        self.toolbar.set_layer(config.effective_layer)
        self.flyout.set_appearance(config.theme, theme.FLYOUT_OPACITY, config.blur)
        if self._view is not None and (config.design is Design.WIDE or self._view.second_hand != config.second_hand):
            self.show_view(self._view)
        self._ask_for_readings()

    def _complete(self, view: View) -> View:
        """With what only this strip shows."""
        config = self._config
        if config is None:
            return view
        view = replace(view, second_hand=config.second_hand)
        if config.design is not Design.WIDE:
            return view
        calendars = self._calendar.follow(view.now.date()) if GadgetId.CALENDAR in config.shown else ()
        return replace(view, minutes=config.graph_minutes, calendars=calendars)

    def _ask_for_readings(self) -> None:
        """Some are only made while somebody can see them. Reading processes costs more than all else together."""
        config = self._config
        in_strip = (
            config is not None
            and config.design is Design.WIDE
            and (GadgetId.CPU in config.shown or GadgetId.MEMORY in config.shown)
        )
        wanted = (in_strip and self.strip.isVisible()) or self._gadget in (GadgetId.CPU, GadgetId.MEMORY)
        if wanted != self._processes_wanted:
            self._processes_wanted = wanted
            self.processes_wanted.emit(wanted)
        wanted = self.shows_gpu_figures and self.strip.isVisible()
        if wanted != self._gpu_wanted:
            self._gpu_wanted = wanted
            self.gpu_wanted.emit(wanted)

    def show_view(self, view: View) -> None:
        self._view = view = self._complete(view)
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
            self.strip.takes_place, self.strip.covered = True, False
            self.strip.refit()
            self.strip.show()
        else:
            self.hide_extras()
            self.strip.hide()
        self._ask_for_readings()

    def show_as(self, wanted: bool, covered: bool) -> None:
        """Shown if the user wants it, unless a full-screen app covers its display: then it only keeps its place."""
        self.strip.covered = wanted and covered
        if (wanted and not covered) != self.strip.isVisible():
            self.set_visible(wanted and not covered)
        if wanted != self.strip.takes_place:  # it was or is hidden already
            self.strip.takes_place = wanted
            self.strip.refit()

    def close(self) -> None:
        self.hide_extras()
        for window in (self.strip.guide, self.toolbar, self.flyout, self.strip):
            window.close()
        self._ask_for_readings()  # not any more

    def discard(self) -> None:
        """For a group that is gone. Its windows have no parent, so deleting the controller alone would leave them."""
        self.close()
        for window in (self.toolbar, self.flyout, self.strip):
            window.discard()
        if self._menu is not None:
            self._menu.deleteLater()
        self.deleteLater()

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

    def _hide_toolbar(self) -> None:
        self._toolbar_stays = False
        self.toolbar.hide()

    def _toolbar_left(self) -> None:
        self._toolbar_stays = False
        self._strip_moved()  # now it can go where it belongs
        self._left()

    def show_toolbar(self) -> None:
        self._toolbar_stays = False
        if self._place_toolbar():
            self.toolbar.conceal(False)
            self.toolbar.show()

    def _place_toolbar(self) -> bool:
        """Beside the strip and in its direction. False while no display is connected."""
        display = self.strip.display()
        if display is None:
            return False
        self.toolbar.set_vertical(self.strip.vertical)
        _move(self.toolbar, self._toolbar_rect(display))
        return True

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
        self._ask_for_readings()

    def _place_flyout(self) -> None:
        """Beside its gadget. Also after its size changed, so that it never grows over the strip."""
        display = self.strip.display()
        place = self.strip.part_rect(self._gadget, self._zone)
        if display is None or place is None:
            return
        place.translate(self.strip.pos())
        anchor = Rect(place.x(), place.y(), place.width(), place.height())
        size = self.flyout.size()
        about = anchor, size.width(), size.height(), self._toolbar_rect(display), display.work, self.strip.vertical
        strip = None
        if self._gadget is GadgetId.CALENDAR:  # it grows when asked to, and must not move from under the pointer then
            strip = _rect(self.strip)
            if self._flyout_gap is None:
                self._flyout_gap = placement.flyout_gap(*about, strip=strip)
        rect = placement.place_flyout(*about, strip=strip, gap=self._flyout_gap)
        if (rect.x, rect.y) != self.flyout.pos().toTuple():
            _move(self.flyout, rect)

    def _fill_flyout(self, opened: bool = False) -> None:
        if self._gadget is GadgetId.CALENDAR:
            today = self._view.now.date()
            self._show_months(self.flyout.month or Month.of(today), opened)
        elif self._gadget in graphs.GADGETS:
            self.flyout.show_graphs(self._draw_graphs)
        elif self._gadget is GadgetId.MEMORY and self._view.programs is not None and self._view.programs.count:
            self.flyout.show_graphs(self._draw_memory)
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
        view, minutes, room = self._view, self._config.graph_minutes, self.flyout.room
        drawing = graphs.draw_graphs(self._gadget, view, minutes, room, under_pointer)
        # Wide has the list in the strip itself.
        if self._gadget is GadgetId.CPU and view.programs is not None and self._config.design is not Design.WIDE:
            drawing = add_programs(drawing, view.programs, room[1], minutes, under_pointer)
        return drawing

    def _draw_memory(self, under_pointer: Spot | None) -> Drawing:
        words = draw_details(details(GadgetId.MEMORY, self._view))
        room, minutes = self.flyout.room[1], self._config.graph_minutes
        return add_programs(words, self._view.programs, room, minutes, under_pointer, by_memory=True)

    def _choose_minutes(self, minutes: int) -> None:
        config = replace(self._config, graph_minutes=minutes)
        self.set_config(config)
        self._fill_flyout()
        self.config_changed.emit(config)

    def hide_flyout(self) -> None:
        self._flyout_timer.stop()
        if self._gadget is GadgetId.CALENDAR:  # another group's can be open
            self._calendar.rest()
        self._gadget, self._zone = None, ""
        self._flyout_gap = None
        self.flyout.hide()
        self.flyout.clear()
        self._ask_for_readings()

    def hide_extras(self) -> None:
        self._toolbar_timer.stop()
        self._hide_toolbar()
        self.hide_flyout()
        if self._menu is not None:
            self._menu.close()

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
        self._hide_toolbar()

    def _change(self, config: StripConfig) -> None:
        self._hide_toolbar()
        self.set_config(config)
        self.config_changed.emit(config)

    def _change_from_toolbar(self, config: StripConfig) -> None:
        """The toolbar stays where it is, so that its button can be clicked again."""
        self.hide_flyout()
        self._toolbar_stays = True
        self.set_config(config)
        self.toolbar.raise_()  # a wider strip can reach beneath it
        self.config_changed.emit(config)

    def _button_clicked(self, button: str, back: bool = False) -> None:
        if button == toolbar.DESIGN:
            if self.strip.reserves:
                self._places.more_to_come()
            self._change_from_toolbar(replace(self._config, design=next_design(self._config.design, back)))
        elif button == toolbar.LAYER:
            layers = self._config.layers
            after = layers.index(self._config.effective_layer) + (-1 if back else 1)
            self._change_from_toolbar(replace(self._config, layer=layers[after % len(layers)]))
        elif button == toolbar.TURN:
            self._change_from_toolbar(replace(self._config, flat=not self._config.flat))
        elif button == toolbar.REFRESH:
            self.refresh_requested.emit()
        elif button == toolbar.SETTINGS:
            self.settings_requested.emit()

    def _open_menu(self, at: QPoint) -> None:
        from sys_stat_widgets.ui.group_menu import GroupMenu  # most users of a strip never need it

        self.hide_extras()
        if self._menu is None:
            menu = self._menu = GroupMenu()
            menu.layer_chosen.connect(lambda layer: self._change(replace(self._config, layer=layer)))
            menu.design_chosen.connect(lambda design: self._change(replace(self._config, design=design)))
            menu.settings_requested.connect(self.settings_requested)
            menu.hide_requested.connect(self.hide_requested)
        self._menu.open(self._config, at)

    def _open_day(self, day: date) -> None:
        self._calendar.open(day)

    def _open_event(self, event: OpenIn) -> None:
        self._calendar.open(event.day, kind=event.kind)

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
