"""The menu of a group, for a right-click on it: layer, design, settings and hide."""

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QMenu

from sys_stat_widgets.config import Design, Layer
from sys_stat_widgets.groups import design_name
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.frosted import FONT_SIZE, high_contrast_look, look_of
from sys_stat_widgets.ui.toolbar import LAYER_NAMES
from sys_stat_widgets.win32 import glass as native
from sys_stat_widgets.win32 import zorder

if TYPE_CHECKING:
    from collections.abc import Iterable

    from PySide6.QtCore import QPoint

    from sys_stat_widgets.config import StripConfig
    from sys_stat_widgets.ui.frosted import Look

_LOOK_MS = 150  # how often to look whether the user has gone on to another program


class GroupMenu(QMenu):
    """Kept until its group is gone, as Qt closes an open menu when another one is deleted."""

    layer_chosen = Signal(object)
    design_chosen = Signal(object)
    settings_requested = Signal()
    hide_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.layers, self.designs = self.addMenu("Layer"), self.addMenu("Design")
        self.layers.triggered.connect(lambda action: self.layer_chosen.emit(Layer(action.data())))
        self.designs.triggered.connect(lambda action: self.design_chosen.emit(Design(action.data())))
        self.addSeparator()
        self.settings = self.addAction("Settings")
        self.settings.triggered.connect(self.settings_requested)
        self.hide_group = self.addAction("Hide")
        self.hide_group.triggered.connect(self.hide_requested)
        for menu in (self, self.layers, self.designs):
            menu.setWindowFlags(
                Qt.WindowType.Popup
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.NoDropShadowWindowHint
                | Qt.WindowType.WindowStaysOnTopHint  # the group can be on top too
            )
            menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            menu.setFont(themes.font(FONT_SIZE))
        self._timer = QTimer(self)
        self._timer.setInterval(_LOOK_MS)
        self._timer.timeout.connect(self._look_whether_left)
        self.aboutToHide.connect(self._timer.stop)

    def open(self, config: StripConfig, at: QPoint) -> None:
        """Does not wait for an answer, so the gadgets go on."""
        _fill(self.layers, ((v, LAYER_NAMES[v]) for v in config.layers), config.effective_layer)
        _fill(self.designs, ((d, design_name(d)) for d in Design), config.design)
        style = _style_sheet(high_contrast_look() if native.high_contrast() else look_of(config.theme))
        for menu in (self, self.layers, self.designs):
            menu.setStyleSheet(style)
        self.popup(at)
        if not zorder.elsewhere():  # or it would close at once
            self._timer.start()

    def _look_whether_left(self) -> None:
        """Qt closes a menu on a click in this app. In another one it may not hear of it."""
        if zorder.elsewhere():
            self.close()


def _fill(menu: QMenu, names: Iterable[tuple[object, str]], chosen: object) -> None:
    menu.clear()
    for value, name in names:
        action = menu.addAction(name)
        action.setCheckable(True)
        action.setChecked(value == chosen)
        action.setData(value)


def _style_sheet(look: Look) -> str:
    ink, tint, edge, chosen, on_chosen, mark = (
        f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.3f})"
        for c in (look.ink, look.tint, look.edge, look.chosen, look.on_chosen, look.mark)
    )
    return f"""
        QMenu {{ color: {ink}; background: {tint}; border: 1px solid {edge}; border-radius: 8px; padding: 4px; }}
        QMenu::item {{ padding: 6px 28px 6px 26px; border-radius: 4px; }}
        QMenu::item:selected {{ color: {on_chosen}; background: {chosen}; }}
        QMenu::separator {{ height: 1px; margin: 4px 8px; background: {edge}; }}
        QMenu::indicator {{ width: 8px; height: 8px; left: 9px; border-radius: 4px; }}
        QMenu::indicator:checked {{ background: {mark}; }}
        QMenu::indicator:checked:selected {{ background: {on_chosen}; }}
    """
