"""Show the real glass over a backdrop of its own, photograph it, and test clicks and stacking.

Run on an unlocked, connected desktop:  uv run python scripts/glass_check.py [output folder]

Windows appear for a few seconds and don't take the focus. Only the backdrop's own area is photographed, and only if
nothing else covers it. First the panes of all three designs at 100% and 150%, with blur on the left and without on the
right; then whether blur follows what is behind; then the strip in each design with its toolbar and a flyout, showing
this PC's readings.
"""

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sys_stat_widgets.config import Config, Design, GadgetId, StripConfig, Theme
from sys_stat_widgets.groups import arranged
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.sensors.sampler import Sampler
from sys_stat_widgets.sensors.source import WindowsSource
from sys_stat_widgets.service import CalendarService, SamplerService
from sys_stat_widgets.ui.controller import StripController
from sys_stat_widgets.ui.designs.base import Text, paint
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.ui.settings import Facts, SettingsWindow
from sys_stat_widgets.win32.glass import Shape

if TYPE_CHECKING:
    from collections.abc import Iterable

# Sizes from mockups/index.html: panes with a 6 px gap between them.
DIALS = tuple(Shape(0, i * 110, 104, 104, 52) for i in range(3))
PANELS = (Shape(0, 0, 136, 108, 8), Shape(0, 114, 136, 62, 8), Shape(0, 182, 136, 142, 8))
SLIVER = (Shape(0, 0, 64, 324, 10),)
DESIGNS = (DIALS, PANELS, SLIVER)
GW_HWNDNEXT = 2

user32 = ctypes.WinDLL("user32")
user32.WindowFromPoint.argtypes = (wintypes.POINT,)
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetWindow.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = ()
user32.GetForegroundWindow.restype = wintypes.HWND


class Backdrop(QWidget):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        sky = QLinearGradient(0, 0, 0, self.height())
        for at, color in ((0, "#174a63"), (0.45, "#6ba2a8"), (0.8, "#f3cd93"), (1, "#1d5265")):
            sky.setColorAt(at, QColor(color))
        p.fillRect(self.rect(), sky)
        for y in range(0, self.height(), 60):
            p.fillRect(0, y, self.width(), 14, QColor("#ffffff" if y % 120 else "#101010"))
        p.setPen(QColor("#ffffff"))
        font = QFont("Segoe UI")
        font.setPixelSize(20)
        p.setFont(font)
        for y in range(42, self.height(), 60):
            p.drawText(4, y, "sys-stat-widgets glass check " * 12)


class Panes(GlassWindow):
    def __init__(self, panes: tuple[Shape, ...], scale: float, blur: bool) -> None:
        super().__init__("sys-stat-widgets glass check")
        self.set_appearance(Theme.DARK, 0.62, blur)
        self.set_panes(panes, scale)
        self.resize(round(panes[0].width * scale), round((panes[-1].y + panes[-1].height) * scale))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.scale(self.backing.scale, self.backing.scale)
        self.paint_glass(p)
        for pane in self.backing.panes:
            at = pane.x + pane.width / 2, pane.y + pane.height / 2 + 7
            paint(p, [Text(*at, "42%", size=19, weight=600, align="center")], self.theme)


def wait(app: QApplication, seconds: float) -> None:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        app.processEvents()
        time.sleep(0.01)


def window_at(window: QWidget, x: float, y: float) -> int:
    """The window that would get a click at a point of ``window``."""
    pixels = window.devicePixelRatioF()
    origin = window.screen().geometry().topLeft()
    at = window.pos() - origin
    return user32.WindowFromPoint(
        wintypes.POINT(origin.x() + round((at.x() + x) * pixels), origin.y() + round((at.y() + y) * pixels))
    )


def photograph(backdrop: QWidget, windows: Iterable[QWidget], target: Path) -> bool:
    ours = {int(w.winId()) for w in (backdrop, *windows)}

    def uncovered() -> bool:
        points = ((x, y) for x in range(0, backdrop.width(), 9) for y in range(0, backdrop.height(), 9))
        return all(window_at(backdrop, *point) in ours for point in points)

    screen = backdrop.screen()
    at = backdrop.pos() - screen.geometry().topLeft()
    if not uncovered():
        print("  not photographed: something else is in front")
        return False
    photo = screen.grabWindow(0, at.x(), at.y(), backdrop.width(), backdrop.height()).toImage()
    if not uncovered():
        print("  photo discarded: something else came in front")
        return False
    colors = {photo.pixel(x, y) for x in range(0, photo.width(), 11) for y in range(0, photo.height(), 11)}
    if len(colors) < 20:
        print("  photo discarded: it is blank. The session is locked or disconnected, so Windows draws nothing.")
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    print("  saved", target)
    return photo.save(str(target))


def report(what: str, good: bool) -> bool:
    print(f"  {what}: {'yes' if good else 'NO'}")
    return good


def show_backdrop(app: QApplication, width: int, height: int) -> Backdrop:
    area = app.primaryScreen().availableGeometry()
    backdrop = Backdrop()
    backdrop.setGeometry(area.x() + 40, area.y() + 40, width, height)
    backdrop.show()
    return backdrop


def check_panes(app: QApplication, scale: float, target: Path) -> bool:
    step = sum(d[0].width + 14 for d in DESIGNS) + 14
    backdrop = show_backdrop(app, round((step * 2 + 16) * scale), round(356 * scale))
    windows: list[Panes] = []
    try:
        for column, blur in enumerate((True, False)):
            x = 16 + column * step
            for panes in DESIGNS:
                window = Panes(panes, scale, blur)
                window.move(backdrop.x() + round(x * scale), backdrop.y() + round(16 * scale))
                window.show()
                windows.append(window)
                x += panes[0].width + 14
        wait(app, 1)
        ok = report("blur is on", all(w.backing.active for w in windows[:3]))
        gaps = [window_at(w, 50 * scale, 107 * scale if w.backing.panes[0].width == 104 else 111 * scale)
                for w in windows if len(w.backing.panes) > 1]  # fmt: skip
        ok &= report("clicks in the gaps pass through", all(hwnd == int(backdrop.winId()) for hwnd in gaps))
        ok &= report(
            "clicks on a pane are caught", all(window_at(w, 30 * scale, 50 * scale) == int(w.winId()) for w in windows)
        )
        return photograph(backdrop, windows, target) and ok
    finally:
        for window in (*windows, backdrop):
            window.close()


class Plain(Backdrop):
    """One colour, so that a photo of it tells whether blur is of what is there now."""

    def __init__(self, color: str) -> None:
        super().__init__()
        self._color = QColor(color)

    def paintEvent(self, _event) -> None:
        QPainter(self).fillRect(self.rect(), self._color)


def check_old_blur(app: QApplication) -> bool:
    """Slide a window away from behind the glass. Windows often keeps showing it until the next refresh."""
    below, sliding = Plain("#c03020"), Plain("#2040c0")
    window = Panes((SLIVER[0],), 1, True)
    window.set_appearance(Theme.DARK, 0.05, True)
    area = app.primaryScreen().availableGeometry()
    seen = []
    try:
        for w in (below, sliding):
            w.setGeometry(area.x() + 40, area.y() + 40, 260, 380)
        window.move(area.x() + 140, area.y() + 60)
        below.show()
        wait(app, 0.5)
        window.show()
        for slides in (False, True, True, True):
            if slides:
                sliding.move(below.pos())
                sliding.show()
                window.raise_()
                wait(app, 1)
                for step in range(20):
                    sliding.move(below.x() + step * 14, below.y())
                    wait(app, 0.01)
                sliding.hide()
            wait(app, 0.5)
            window.backing.refresh()
            wait(app, 0.3)
            if window_at(below, 5, 5) != int(below.winId()):
                print("  not checked: something else is in front")
                return False
            photo = below.screen().grabWindow(0, below.x() - area.x(), below.y() - area.y(), 260, 380).toImage()
            seen.append(photo.pixelColor(130, 60).name())
        return report("the blur shows what is there now", len(set(seen)) == 1)
    finally:
        for w in (window, sliding, below):
            w.close()


def check_strip(app: QApplication, service: SamplerService, design: Design, theme: Theme, target: Path) -> bool:
    backdrop = show_backdrop(app, 460, 800)
    area = Rect(backdrop.x(), backdrop.y(), backdrop.width(), backdrop.height())
    controller = StripController(CalendarService(lambda _url: None), lambda: (Display("backdrop", area, area, True),))
    controller.set_config(StripConfig(design=design, theme=theme))
    service.updated.connect(controller.show_view)
    strip = controller.strip
    try:
        wait(app, 1.2)  # for the next readings
        controller.set_visible(True)
        wait(app, 1)
        start = QPointF(strip.pos()) + QPointF(30, 300)
        strip.press(start)
        for i in range(1, 40):
            strip.drag(start - QPointF(i * 5, 0))
            wait(app, 0.01)
        followed = user32.GetWindow(int(strip.winId()), GW_HWNDNEXT) == strip.backing._glass.hwnd
        ok = report("the glass is right beneath the strip after a drag", followed)
        strip.cancel_drag()
        controller.show_toolbar()
        controller.show_flyout(GadgetId.CPU)
        wait(app, 1)
        fly, bar = controller.flyout, controller.toolbar
        ours = {int(w.winId()) for w in app.topLevelWidgets()}
        around = [window_at(w, w.width() + 1, w.height() + 6) for w in (fly, bar)]
        ok &= report("clicks on a shadow pass through", all(hwnd == int(backdrop.winId()) for hwnd in around))
        ok &= report("no window of ours took the focus", user32.GetForegroundWindow() not in ours)
        return photograph(backdrop, (strip, bar, fly), target) and ok
    finally:
        service.updated.disconnect(controller.show_view)
        controller.close()
        backdrop.close()


def check_settings(app: QApplication, theme: Theme, target: Path) -> bool:
    """The settings window, here kept from taking the focus and in front of the backdrop."""
    backdrop = show_backdrop(app, 940, 680)
    window = SettingsWindow(lambda _group: ("", 0, 0))
    window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    window.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    window.shadow.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    strips = arranged((StripConfig(design=Design.PANELS, theme=theme),), claude=False, spread=True)
    window.set_config(Config(strips=strips))
    window.set_facts(Facts(gpus=("Graphics card",), adapters=("Ethernet",), drives=("C", "D")))
    try:
        window.show()
        window.move(backdrop.pos() + QPoint(40, 30))
        wait(app, 1.2)
        ok = report("blur is on", window.backing.active)
        glass = window.backing._glass.hwnd
        ok &= report("the glass is right beneath", user32.GetWindow(int(window.winId()), GW_HWNDNEXT) == glass)
        ok &= report("it did not take the focus", user32.GetForegroundWindow() != int(window.winId()))
        return photograph(backdrop, (window,), target) and ok
    finally:
        window.close()
        backdrop.close()


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/glass")
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    ok = True
    for percent in (100, 150):
        print(f"Panes at {percent}%")
        ok &= check_panes(app, percent / 100, folder / f"glass-{percent}.png")
    for theme in Theme:
        print(f"Settings, {theme}")
        ok &= check_settings(app, theme, folder / f"settings-{theme}.png")
    print("Old blur")
    ok &= check_old_blur(app)
    print("Collecting readings for a minute, so that the graphs are full")
    service = SamplerService(Sampler(WindowsSource()))
    service.start()
    wait(app, 61)
    for design in Design:
        print(f"Strip, {design}")
        ok &= check_strip(app, service, design, Theme.DARK, folder / f"strip-{design}.png")
    print("Strip, light")
    ok &= check_strip(app, service, Design.SLIVER, Theme.LIGHT, folder / "strip-light.png")
    service.close()
    print("All good" if ok else "SOMETHING FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
