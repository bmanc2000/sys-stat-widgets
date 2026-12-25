"""The connected displays, as Qt sees them."""

from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication

from sys_stat_widgets.placement import Display, Rect, identify, unique
from sys_stat_widgets.win32 import monitors

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen


def current_displays() -> tuple[Display, ...]:
    """Empty while no display is connected, which happens for a moment when displays change."""
    primary = QGuiApplication.primaryScreen()
    found = []
    for s in QGuiApplication.screens():
        output = _output(s)
        identity = identify(s.manufacturer(), s.model(), s.serialNumber(), output)
        area, work = _rect(s.geometry()), _rect(s.availableGeometry())
        found.append((Display(identity, area, work, s is primary, s.devicePixelRatio(), s.model()), output))
    return unique(found)


def _output(screen: QScreen) -> str:
    """Not ``QScreen.name``, which can be the model: the same for two displays that are alike."""
    native = screen.nativeInterface()
    return (monitors.output_of(native.handle()) if native is not None else "") or screen.name()


def _rect(r: QRect) -> Rect:
    return Rect(r.x(), r.y(), r.width(), r.height())
