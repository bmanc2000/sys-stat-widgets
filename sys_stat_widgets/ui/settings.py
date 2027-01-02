"""The settings window: frosted glass, a page for each part of the app. Every change applies at once and is saved."""

from dataclasses import replace
from enum import StrEnum
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from sys_stat_widgets import calendars
from sys_stat_widgets.calendars import LinkState
from sys_stat_widgets.config import CalendarApp, Config, Theme
from sys_stat_widgets.ui.claude_page import ClaudePage
from sys_stat_widgets.ui.form import Facts, columns, heading
from sys_stat_widgets.ui.frosted import Button, CheckBox, Choices, ComboBox, FrostedWindow, Page, Tabs, note, page_title
from sys_stat_widgets.ui.google_card import GoogleCard
from sys_stat_widgets.ui.groups_page import GADGET_NAMES, GroupsPage
from sys_stat_widgets.ui.link_card import LinkCard
from sys_stat_widgets.ui.performance_page import PerformancePage
from sys_stat_widgets.ui.update_part import UpdatePart
from sys_stat_widgets.ui.zone_settings import ZoneSettings

if TYPE_CHECKING:
    from collections.abc import Callable

    from sys_stat_widgets.config import Edge, StripConfig

__all__ = ["GADGET_NAMES", "Facts", "SettingsWindow", "Tab"]

_SIZE = 860, 600
_TABS_WIDTH = 150
_CALENDAR_NAMES = {
    CalendarApp.AUTOMATIC: "Automatic",
    CalendarApp.GOOGLE: "Google Calendar",
    CalendarApp.OUTLOOK: "Outlook app",
    CalendarApp.OUTLOOK_WEB: "Outlook on the web",
}
_THEME_NAMES = {Theme.DARK: "Dark", Theme.LIGHT: "Light"}


class Tab(StrEnum):
    GROUPS = "Groups"
    PERFORMANCE = "Performance"
    CALENDAR = "Calendar"
    CLAUDE = "Claude"
    GENERAL = "General"


class SettingsWindow(FrostedWindow):
    changed = Signal(object)  # a Config
    colors_tried = Signal(object)  # settings by name that are shown while the user tries them, and not saved
    file_requested = Signal()
    start_at_login_toggled = Signal(bool)
    arrange_requested = Signal()  # replace the groups, which the user has confirmed

    def __init__(
        self,
        float_place: Callable[[int], tuple[str, int, int]],
        drop: Callable[[int, str, Edge, float], StripConfig] | None = None,
        steer: Callable[[int, Edge], dict[int, StripConfig]] | None = None,
    ) -> None:
        """What the three are for: see ``GroupsPage``."""
        super().__init__("sys-stat-widgets settings", *_SIZE)
        self._config = Config()
        self._facts = Facts()
        self.groups = GroupsPage(float_place, drop, steer)
        self.groups.changed.connect(self._apply)
        self.groups.arrange_requested.connect(self.arrange_requested)

        self.performance = PerformancePage()
        self.performance.changed.connect(self._apply)
        self.performance.colors_tried.connect(self.colors_tried)
        self.claude = ClaudePage()
        self.claude.changed.connect(lambda values: self._change(**values))
        self.claude.colors_tried.connect(self.colors_tried)
        self.pages: dict[Tab, Page] = {
            Tab.GROUPS: self.groups,
            Tab.PERFORMANCE: _page(Tab.PERFORMANCE, self.performance),
            Tab.CALENDAR: self._calendar_page(),
            Tab.CLAUDE: _page(Tab.CLAUDE, self.claude),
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
        self._show(self._config)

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
            self._show(config)

    def set_facts(self, facts: Facts) -> None:
        if facts != self._facts:
            self._facts = facts
            self.groups.set_facts(facts)
            self.performance.set_choices(facts.gpus, facts.adapters, facts.drives)
            self._fill()
        with QSignalBlocker(self.start_at_login):  # even if nothing changed: turning it on may have failed
            self.start_at_login.setChecked(facts.starts_at_login)
        self.google.set_status(facts.google)
        self.link.set_status(facts.link)
        self.claude.set_status(facts.claude)
        self.updates.set_status(facts.update)
        self.tabs.buttons[Tab.CLAUDE].setVisible(facts.uses_claude)
        if not facts.uses_claude and self.tabs.buttons[Tab.CLAUDE].isChecked():
            self.show_tab(Tab.GROUPS)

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
        self.google, self.link = GoogleCard(), LinkCard()
        left = (heading("Open dates in"), self.calendar, self.events, self.calendar_note)
        right = (heading("Clock"), self.second_hand)
        self.zones = ZoneSettings()
        self.zones.changed.connect(lambda chosen: self._change(clock_zones=chosen))
        return _page(Tab.CALENDAR, columns(left, right), self.zones, self.link, self.google)

    def _general_page(self) -> Page:
        self.start_at_login = CheckBox("Start sys-stat-widgets at login")
        self.start_at_login.toggled.connect(self.start_at_login_toggled)
        self.tone = Choices(_THEME_NAMES)
        self.tone.chosen.connect(lambda theme: self._change_all(theme=theme))
        self.file_button = Button("Edit settings file")
        self.file_button.clicked.connect(self.file_requested)
        parts = (self.start_at_login, heading("Theme"), self.tone, heading("Settings file"), self.file_button)
        self.updates = UpdatePart()
        parts += (heading("About"), self.updates)
        page = _page(Tab.GENERAL, *parts)
        for widget in (self.tone, self.file_button):
            page.body.layout().setAlignment(widget, Qt.AlignmentFlag.AlignLeft)
        return page

    # --- what the user does -------------------------------------------------------------------

    def _change(self, **values: object) -> None:
        self._apply(replace(self._config, **values))

    def _change_all(self, **values: object) -> None:
        """In every group alike."""
        self._change(strips=tuple(replace(s, **values) for s in self._config.strips))

    def _apply(self, config: Config) -> None:
        """A change made here or on one of the pages, which all have the same settings."""
        if config != self._config:
            self._show(config)
            self.changed.emit(config)

    def _show(self, config: Config) -> None:
        self._config = config
        for page in (self.groups, self.performance, self.claude):
            page.set_config(config)
        self._fill()

    # --- showing the settings -----------------------------------------------------------------

    def _fill(self) -> None:
        """Show the settings as they are, without taking that for a change by the user."""
        first = self._config.strips[0]
        self.set_theme(first.theme)
        blockers = [QSignalBlocker(w) for w in (self.calendar, self.events, self.second_hand)]
        self.tone.set_value(first.theme)
        self.second_hand.setChecked(any(s.second_hand for s in self._config.strips))
        self.zones.set_zones(self._config.clock_zones)
        self._fill_calendar()
        del blockers

    def _fill_calendar(self) -> None:
        app, outlooks = self._config.calendar, self._facts.outlooks
        self.calendar.setCurrentIndex(list(_CALENDAR_NAMES).index(app))
        linked = self._facts.link.state is LinkState.CONNECTED
        possible = not linked and calendars.events_possible(calendars.opens(app, outlooks), outlooks)
        self.events.setEnabled(possible)
        self.events.setChecked(possible and self._config.outlook_events)
        self.calendar_note.setText(
            calendars.explain(app, outlooks, self._config.outlook_events, self._facts.events_refused, linked)
        )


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
