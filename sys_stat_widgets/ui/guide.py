"""The outline that shows where a dragged strip will land. As ``#guide`` in the mockup."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.win32 import zorder

if TYPE_CHECKING:
    from sys_stat_widgets.placement import Rect
    from sys_stat_widgets.ui.glass import Backing

_LINE, _RADIUS, _FILL = 2, 10, 0x40 / 255


class Guide(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("sys-stat-widgets landing place")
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

    def mark(self, rect: Rect | None, strip: Backing) -> None:
        """Show it at ``rect``, beneath the strip that is being dragged."""
        if rect is None:
            self.hide()
            return
        self.setGeometry(rect.x, rect.y, rect.width, rect.height)
        if self.isVisible():
            return
        self.show()
        # A strip that is kept behind other windows is not above this one either.
        if strip.on_top and QGuiApplication.platformName() == "windows":
            zorder.place_below(int(self.winId()), strip.bottom())

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            # The same colour in both themes: it lies on the desktop, not on glass.
            p.setBrush(themes.color(Theme.DARK, "mark", _FILL))
            p.drawRoundedRect(QRectF(self.rect()), _RADIUS, _RADIUS)
            p.setPen(QPen(themes.color(Theme.DARK, "mark"), _LINE))
            p.setBrush(Qt.BrushStyle.NoBrush)
            inner = _LINE / 2
            radius = _RADIUS - inner
            p.drawRoundedRect(QRectF(self.rect()).adjusted(inner, inner, -inner, -inner), radius, radius)
