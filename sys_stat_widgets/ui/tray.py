"""The tray icon and its menu."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui import theme

if TYPE_CHECKING:
    from collections.abc import Callable


def make_icon(sizes: tuple[int, ...] = (16, 24, 32, 48, 64)) -> QIcon:
    """A small strip with three bars. scripts/make_icon.py makes sys-stat-widgets.ico, for shortcuts, from it."""
    icon = QIcon()
    for size in sizes:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.color(Theme.DARK, "tint")))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
        for i, (height, name) in enumerate(((0.38, "in"), (0.62, "ink"), (0.48, "mark"))):
            p.setBrush(theme.color(Theme.DARK, name))
            x = size * (0.19 + i * 0.23)
            p.drawRoundedRect(QRectF(x, size * (0.81 - height), size * 0.16, size * height), size * 0.05, size * 0.05)
        p.end()
        icon.addPixmap(pixmap)
    return icon


class Tray(QSystemTrayIcon):
    """A click shows or hides all groups; the menu has the rest."""

    toggle_requested = Signal()
    group_toggled = Signal(int, bool)  # a group by its number, and whether to show it
    on_top_toggled = Signal(bool)
    settings_requested = Signal()
    start_at_login_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(
        self,
        shown: Callable[[], bool],
        on_top: Callable[[], bool],
        starts_at_login: Callable[[], bool],
        parent: QObject | None = None,
        groups: Callable[[], list[tuple[str, bool]]] = list,
    ) -> None:
        """``groups`` gives the name of each, and whether it can be seen now."""
        super().__init__(make_icon(), parent)
        self._shown, self._on_top, self._starts_at_login = shown, on_top, starts_at_login
        self._groups = groups
        self.setToolTip("sys-stat-widgets")
        self.menu = QMenu()  # kept here: the tray icon does not own its menu
        self.show_action = self._add("Hide", self.toggle_requested.emit)
        self.groups_menu = self.menu.addMenu("Groups")
        self.on_top_action = self._add("On top of windows", self.on_top_toggled.emit)
        self.on_top_action.setCheckable(True)
        self.settings_action = self._add("Settings", self.settings_requested.emit)
        self.login_action = self._add("Start at login", self.start_at_login_toggled.emit)
        self.login_action.setCheckable(True)
        self.menu.addSeparator()
        self.quit_action = self._add("Quit", self.quit_requested.emit)
        self.menu.aboutToShow.connect(self.sync)
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        self.sync()

    def _add(self, text: str, action: Callable[..., None]) -> QAction:
        item = self.menu.addAction(text)
        item.triggered.connect(lambda checked=False: action(checked) if item.isCheckable() else action())
        return item

    def sync(self) -> None:
        self.show_action.setText("Hide" if self._shown() else "Show")
        self.on_top_action.setChecked(self._on_top())
        self.login_action.setChecked(self._starts_at_login())
        self._list_groups()

    def _list_groups(self) -> None:
        groups = self._groups()
        self.groups_menu.menuAction().setVisible(len(groups) > 1)
        actions = self.groups_menu.actions()
        if len(actions) != len(groups):
            self.groups_menu.clear()
            for number in range(len(groups)):
                action = self.groups_menu.addAction("")
                action.setCheckable(True)
                action.triggered.connect(lambda on, n=number: self.group_toggled.emit(n, on))
            actions = self.groups_menu.actions()
        for action, (name, shown) in zip(actions, groups, strict=True):
            action.setText(name.replace("&", "&&"))
            action.setChecked(shown)

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_requested.emit()
