"""The settings window: frosted glass, with a page for each part of winfo. Every change applies at once and is saved.

The pages about groups, readings, calendars and winfo itself are made here. Parts that bring a card or a page of their
own hand it in with ``put``, at one of the places in ``Slot``.
"""

from dataclasses import replace
from enum import StrEnum
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from winfo import calendars
from winfo.config import GRAPH_MINUTES, CalendarApp, Config, Theme
from winfo.ui.form import Facts, columns, fill_names, heading
from winfo.ui.frosted import Button, CheckBox, Choices, ComboBox, FrostedWindow, Page, Tabs, note, page_title
from winfo.ui.google_card import GoogleCard
from winfo.ui.groups_page import GADGET_NAMES, GroupsPage
from winfo.version import __version__
from winfo.view import MAX_DRIVES

if TYPE_CHECKING:
    from collections.abc import Callable

    from winfo.config import Edge, StripConfig

__all__ = ["GADGET_NAMES", "Facts", "SettingsWindow", "Slot", "Tab"]

_SIZE = 860, 600
_TABS_WIDTH = 150
_CALENDAR_NAMES = {
    CalendarApp.AUTOMATIC: "Automatic",
    CalendarApp.GOOGLE: "Google Calendar",
    CalendarApp.OUTLOOK: "Outlook app",
    CalendarApp.OUTLOOK_WEB: "Outlook on the web",
}
_THEME_NAMES = {Theme.DARK: "Dark", Theme.LIGHT: "Light"}
_DRIVES_PER_ROW = 6


class Tab(StrEnum):
    GROUPS = "Groups"
    PERFORMANCE = "Performance"
    CALENDAR = "Calendar"
    CLAUDE = "Claude"
    GENERAL = "General"


class Slot(StrEnum):
    """Where other parts of winfo put their card or page."""

    PROCESSES = "processes"  # on the page Performance, above the sources: ui/performance_page.py
    CALENDAR_LINK = "calendar_link"  # on the page Calendar, above the rest: ui/link_card.py
    CLAUDE = "claude"  # the whole page Claude, which only shows when it has something: ui/claude_page.py


class SettingsWindow(FrostedWindow):
    changed = Signal(object)  # a Config
    file_requested = Signal()
    start_at_login_toggled = Signal(bool)
    arrange_requested = Signal()  # replace the groups, which the user has confirmed

    def __init__(
        self,
        float_place: Callable[[int], tuple[str, int, int]],
        drop: Callable[[int, str, Edge, float], StripConfig] | None = None,
    ) -> None:
        """What the two are for: see ``GroupsPage``."""
        super().__init__("winfo settings", *_SIZE)
        self._config = Config()
        self._facts = Facts()
        self._drive_boxes: dict[str, QCheckBox] = {}
        self._slots: dict[Slot, QVBoxLayout] = {}
        self.groups = GroupsPage(float_place, drop)
        self.groups.changed.connect(self._changed_by_page)
        self.groups.arrange_requested.connect(self.arrange_requested)

        self.pages: dict[Tab, Page] = {
            Tab.GROUPS: self.groups,
            Tab.PERFORMANCE: self._performance_page(),
            Tab.CALENDAR: self._calendar_page(),
            Tab.CLAUDE: _page(Tab.CLAUDE, self._slot(Slot.CLAUDE)),
            Tab.GENERAL: self._general_page(),
        }
        self.tabs = Tabs({tab: tab.value for tab in self.pages})
        self.tabs.setFixedWidth(_TABS_WIDTH)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.tabs.chosen.connect(lambda tab: self.stack.setCurrentWidget(self.pages[tab]))
        self.tabs.buttons[Tab.CLAUDE].hide()
        self.tabs.buttons[Tab.GROUPS].setChecked(True)
        line = QHBoxLayout(self.content)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        line.addWidget(self.tabs)
        line.addWidget(self.stack, 1)
        self._fill()

    @override
    def showEvent(self, e) -> None:
        self.tabs.buttons[self.tab].setFocus()
        super().showEvent(e)

    @property
    def tab(self) -> Tab:
        return next(tab for tab, page in self.pages.items() if page is self.stack.currentWidget())

    # --- from the app -------------------------------------------------------------------------

    def set_config(self, config: Config) -> None:
        if config != self._config:
            self._config = config
            self.groups.set_config(config)
            self._fill()

    def set_facts(self, facts: Facts) -> None:
        if facts != self._facts:
            self._facts = facts
            self.groups.set_facts(facts)
            self._fill()
        with QSignalBlocker(self.start_at_login):  # even if nothing changed: turning it on may have failed
            self.start_at_login.setChecked(facts.starts_at_login)
        self.google.set_status(facts.google)

    def put(self, slot: Slot, widget: QWidget) -> None:
        """Add a card or page of another part of winfo."""
        self._slots[slot].addWidget(widget)
        if slot is Slot.CLAUDE:
            self.tabs.buttons[Tab.CLAUDE].show()

    def show_tab(self, tab: Tab) -> None:
        self.tabs.buttons[tab].setChecked(True)

    def show_group(self, group: int) -> None:
        self.show_tab(Tab.GROUPS)
        self.groups.choose(group)

    def tell(self, text: str) -> None:
        """Say something about the groups."""
        self.show_tab(Tab.GROUPS)
        self.groups.notice.tell(text)

    # --- pages --------------------------------------------------------------------------------

    def _slot(self, slot: Slot) -> QWidget:
        """An empty place that takes no room until something is put there."""
        result = QWidget()
        column = self._slots[slot] = QVBoxLayout(result)
        column.setContentsMargins(0, 0, 0, 0)
        return result

    def _performance_page(self) -> Page:
        self.minutes = Choices({n: f"{n} minute{'s' if n > 1 else ''}" for n in GRAPH_MINUTES})
        self.minutes.chosen.connect(lambda minutes: self._change_all(graph_minutes=minutes))
        self.gpu, self.network = ComboBox(), ComboBox()
        for box, name in ((self.gpu, "Graphics card"), (self.network, "Network")):
            box.setAccessibleName(name)
            box.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(20)  # long names must not make the page wide
        self.gpu.activated.connect(lambda _: self._change(gpu=self.gpu.currentData()))
        self.network.activated.connect(lambda _: self._change(network=self.network.currentData()))
        self.usual_drives = CheckBox("The first six, also those added later")
        self.usual_drives.clicked.connect(self._usual_drives_clicked)
        boxes = QWidget()
        self._drive_grid = QGridLayout(boxes)
        self._drive_grid.setContentsMargins(0, 0, 0, 0)
        self._drive_grid.setColumnStretch(_DRIVES_PER_ROW, 1)
        left = (heading("Graphs in the pop-ups show"), self.minutes, heading("Drives"), self.usual_drives, boxes)
        right = (heading("Graphics card"), self.gpu, heading("Network"), self.network)
        return _page(Tab.PERFORMANCE, self._slot(Slot.PROCESSES), columns(left, right))

    def _calendar_page(self) -> Page:
        self.calendar = ComboBox()
        self.calendar.setAccessibleName("Open dates in")
        for app, name in _CALENDAR_NAMES.items():
            self.calendar.addItem(name, app)
        self.calendar.activated.connect(lambda _: self._change(calendar=CalendarApp(self.calendar.currentData())))
        self.events = CheckBox("Show events from Outlook")
        self.events.toggled.connect(lambda on: self._change(outlook_events=on))
        self.calendar_note = note("")
        self.second_hand = CheckBox("Second hand")
        self.second_hand.toggled.connect(lambda on: self._change_all(second_hand=on))
        self.google = GoogleCard()
        left = (heading("Open dates in"), self.calendar, self.events, self.calendar_note)
        right = (heading("Clock"), self.second_hand)
        return _page(Tab.CALENDAR, self._slot(Slot.CALENDAR_LINK), columns(left, right), self.google)

    def _general_page(self) -> Page:
        self.start_at_login = CheckBox("Start winfo at login")
        self.start_at_login.toggled.connect(self.start_at_login_toggled)
        self.tone = Choices(_THEME_NAMES)
        self.tone.chosen.connect(lambda theme: self._change_all(theme=theme))
        self.file_button = Button("Edit settings file")
        self.file_button.clicked.connect(self.file_requested)
        parts = (self.start_at_login, heading("Theme"), self.tone, heading("Settings file"), self.file_button)
        parts += (heading("About"), note(f"winfo {__version__}"))
        page = _page(Tab.GENERAL, *parts)
        for widget in (self.tone, self.file_button):
            page.body.layout().setAlignment(widget, Qt.AlignmentFlag.AlignLeft)
        return page

    # --- what the user does -------------------------------------------------------------------

    def _change(self, **values: object) -> None:
        config = replace(self._config, **values)
        if config != self._config:
            self._config = config
            self.groups.set_config(config)
            self._fill()
            self.changed.emit(config)

    def _change_all(self, **values: object) -> None:
        """In every group alike."""
        self._change(strips=tuple(replace(s, **values) for s in self._config.strips))

    def _changed_by_page(self, config: Config) -> None:
        """A page has its own copy of the settings, and only changes what it is about."""
        self._config = replace(self._config, strips=config.strips)
        self._fill()
        self.changed.emit(self._config)

    def _drive_toggled(self, letter: str, on: bool) -> None:
        before = self._chosen_drives()
        chosen = [d for d in before if d != letter]
        if on:
            chosen.append(letter)
            if list(before) == sorted(before):  # otherwise the order was written by hand
                chosen.sort()
        self._change(drives=tuple(chosen))

    def _usual_drives_clicked(self, on: bool) -> None:
        self._change(drives=() if on else self._chosen_drives())
        self._fill()  # without any drive to choose nothing has changed

    def _chosen_drives(self) -> tuple[str, ...]:
        """In the settings there may be more than six: those not connected leave room for others."""
        return self._config.drives or self._facts.drives[:MAX_DRIVES]

    # --- showing the settings -----------------------------------------------------------------

    def _fill(self) -> None:
        """Show the settings as they are, without taking that for a change by the user."""
        first, facts = self._config.strips[0], self._facts
        self.set_theme(first.theme)
        blockers = [QSignalBlocker(w) for w in (self.gpu, self.network, self.calendar, self.events, self.second_hand)]
        self.minutes.set_value(first.graph_minutes)
        self.tone.set_value(first.theme)
        self.second_hand.setChecked(any(s.second_hand for s in self._config.strips))
        fill_names(self.gpu, "The busiest", facts.gpus, self._config.gpu)
        fill_names(self.network, "All connected", facts.adapters, self._config.network)
        self._fill_drives()
        self._fill_calendar()
        del blockers

    def _fill_calendar(self) -> None:
        app, outlooks = self._config.calendar, self._facts.outlooks
        self.calendar.setCurrentIndex(list(_CALENDAR_NAMES).index(app))
        possible = calendars.events_possible(calendars.opens(app, outlooks), outlooks)
        self.events.setEnabled(possible)
        self.events.setChecked(possible and self._config.outlook_events)
        self.calendar_note.setText(
            calendars.explain(app, outlooks, self._config.outlook_events, self._facts.events_refused)
        )

    def _fill_drives(self) -> None:
        letters = sorted({*self._facts.drives, *self._config.drives})
        if letters != list(self._drive_boxes):
            for box in self._drive_boxes.values():
                box.hide()
                box.deleteLater()
            self._drive_boxes = {}
            for n, letter in enumerate(letters):
                box = CheckBox(letter)
                box.toggled.connect(lambda on, d=letter: self._drive_toggled(d, on))
                self._drive_grid.addWidget(box, *divmod(n, _DRIVES_PER_ROW))
                self._drive_boxes[letter] = box
        self.usual_drives.setChecked(not self._config.drives)
        chosen = self._chosen_drives()
        shown = sum(d in self._facts.drives for d in chosen)
        for letter, box in self._drive_boxes.items():
            with QSignalBlocker(box):
                box.setChecked(letter in chosen)
            # The last one can't be turned off; that is what turning off the gadget is for.
            box.setEnabled(len(chosen) > 1 if letter in chosen else shown < MAX_DRIVES)
            connected = letter in self._facts.drives
            box.setToolTip("" if connected else "Not connected now")


def _page(tab: Tab, *parts: QWidget) -> Page:
    """A page with its name on top and its parts below each other."""
    page = Page()
    column = QVBoxLayout(page.body)
    column.setContentsMargins(20, 4, 20, 16)
    column.setSpacing(10)
    column.addWidget(page_title(tab.value))
    for part in parts:
        column.addWidget(part)
    column.addStretch()
    return page
