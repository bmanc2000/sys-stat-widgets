"""The outline that shows where a dragged strip will land. As ``#guide`` in the mockup."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from winfo.config import Theme
from winfo.ui import theme as themes
from winfo.ui.painting import painting
from winfo.win32 import zorder

if TYPE_CHECKING:
    from winfo.placement import Rect
    from winfo.ui.glass import Backing

_LINE, _RADIUS, _FILL = 2, 10, 0x40 / 255


class Guide(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("winfo landing place")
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
