"""The connected displays, as Qt sees them."""

from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication

from winfo.placement import Display, Rect, identify, unique

if TYPE_CHECKING:
    from PySide6.QtCore import QRect


def current_displays() -> tuple[Display, ...]:
    """Empty while no display is connected, which happens for a moment when displays change."""
    primary = QGuiApplication.primaryScreen()
    found = []
    for s in QGuiApplication.screens():
        identity = identify(s.manufacturer(), s.model(), s.serialNumber(), s.name())
        area, work = _rect(s.geometry()), _rect(s.availableGeometry())
        found.append((Display(identity, area, work, s is primary, s.devicePixelRatio(), s.model()), s.name()))
    return unique(found)


def _rect(r: QRect) -> Rect:
    return Rect(r.x(), r.y(), r.width(), r.height())
