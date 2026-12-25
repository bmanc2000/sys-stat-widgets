"""Which display is which, without a second one connected."""

import ctypes
from types import SimpleNamespace

from PySide6.QtCore import QRect

from sys_stat_widgets.ui import displays
from sys_stat_widgets.win32 import monitors


def screen(handle, left, serial=""):
    area = QRect(left, 0, 1000, 800)
    return SimpleNamespace(
        manufacturer=lambda: "Dell",
        model=lambda: "U38",
        serialNumber=lambda: serial,
        name=lambda: "U38",  # Qt gives the model here on Windows
        geometry=lambda: area,
        availableGeometry=lambda: area,
        devicePixelRatio=lambda: 1.0,
        nativeInterface=lambda: SimpleNamespace(handle=lambda: handle),
    )


def identities(monkeypatch, *screens):
    monkeypatch.setattr(displays.QGuiApplication, "screens", lambda: list(screens))
    monkeypatch.setattr(displays.QGuiApplication, "primaryScreen", lambda: screens[0])
    monkeypatch.setattr(monitors, "output_of", {1: "UID1", 2: "UID2", 3: ""}.get)
    return [d.identity for d in displays.current_displays()]


def test_displays_that_are_alike_differ_and_keep_their_names(monkeypatch):
    both = identities(monkeypatch, screen(1, 0), screen(2, 1000))
    assert both == ["Dell/U38 @ UID1", "Dell/U38 @ UID2"]
    assert identities(monkeypatch, screen(2, 0)) == both[1:]
    assert identities(monkeypatch, screen(1, 0, "S1"), screen(2, 1000, "S2")) == ["Dell/U38/S1", "Dell/U38/S2"]
    assert identities(monkeypatch, screen(3, 0)) == ["Dell/U38 @ U38"]


def test_output_of_the_main_display():
    point = ctypes.windll.user32.MonitorFromPoint
    point.argtypes, point.restype = (ctypes.wintypes.POINT, ctypes.c_uint32), ctypes.c_void_p
    output = monitors.output_of(point(ctypes.wintypes.POINT(0, 0), 1))
    assert output
    assert "{" not in output
    assert monitors.output_of(0) == ""
    assert monitors.output_of(0xFFFFFF0) == ""
