"""The soft shadow of the toolbar and the flyout: the mockup's ``drop-shadow(0 3px 8px #04101866)``.

It is a window of its own beneath the glass that lets every click through. Painted in the toolbar's own window it would
catch clicks around it.
"""

import math
from typing import override

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.win32 import zorder

_COLOR = "#041018"
_OPACITY = 0x66 / 255
_BLUR = 8  # standard deviation
_DOWN = 3
_REACH = 3 * _BLUR  # beyond that nothing is visible


class Shadow(QWidget):
    def __init__(self, on_top: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("sys-stat-widgets shadow")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._opacity = 1.0

    def follow(self, caster: QRect, opacity: float) -> None:
        """Take the place and strength for a window at ``caster`` whose glass has this opacity."""
        self.setGeometry(caster.adjusted(-_REACH, _DOWN - _REACH, _REACH, _DOWN + _REACH))
        if opacity != self._opacity:
            self._opacity = opacity
            self.update()

    def show_below(self, hwnd: int) -> None:
        """Show it directly beneath the window ``hwnd``."""
        if QGuiApplication.platformName() == "windows":
            zorder.place_below(int(self.winId()), hwnd)  # before it shows, so that it is never in front
        self.show()
        if QGuiApplication.platformName() == "windows":
            zorder.place_below(int(self.winId()), hwnd)

    @override
    def paintEvent(self, _event) -> None:
        # A blurred rectangle is one blurred across times one blurred down. The blur hides that its corners are square.
        with painting(self) as p:
            width, height = self.width(), self.height()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(self.rect(), _fade(QLinearGradient(0, 0, width, 0), width, 1))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            p.fillRect(self.rect(), _fade(QLinearGradient(0, 0, 0, height), height, _OPACITY * self._opacity))


def _fade(gradient: QLinearGradient, length: int, opacity: float) -> QLinearGradient:
    """From nothing to ``opacity`` and back, as a blurred edge does on both sides."""

    def covered(at: float) -> float:
        return math.erf(at / (_BLUR * math.sqrt(2)))

    steps = max(length // 2, 1)
    color = QColor(_COLOR)
    stops = []
    for i in range(steps + 1):
        at = i * length / steps
        color.setAlphaF(opacity * max(covered(at - _REACH) - covered(at - length + _REACH), 0) / 2)
        stops.append((i / steps, QColor(color)))
    gradient.setStops(stops)
    return gradient
