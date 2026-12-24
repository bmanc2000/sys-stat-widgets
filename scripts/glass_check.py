"""Show the glass of all three designs over a high-contrast backdrop, photograph it, and test clicks in the gaps.

Run on an unlocked, connected desktop:  uv run python scripts/glass_check.py [output folder]

Windows appear for about two seconds per scale and don't take the focus. Only the backdrop's own area is photographed,
and only if nothing else covers it. Columns, left to right: the method winfo uses (one window cut to shape, blurred),
one blurred window per pane, and no blur. Compare the edges of the circles and look for blur in the gaps.
"""

import ctypes
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # the scale is applied here, so any display can show 100% and 150%

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from winfo.win32.blur import Shape, set_glass

# Sizes from mockups/index.html: panes with a 6 px gap between them.
DIALS = [Shape(0, i * 110, 104, 104, 52) for i in range(3)]
PANELS = [Shape(0, 0, 136, 108, 8), Shape(0, 114, 136, 62, 8), Shape(0, 182, 136, 142, 8)]
SLIVER = [Shape(0, 0, 64, 324, 10)]
DESIGNS = (DIALS, PANELS, SLIVER)

FLAGS = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.Tool
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.NoDropShadowWindowHint
    | Qt.WindowType.WindowDoesNotAcceptFocus
)

user32 = ctypes.WinDLL("user32")
user32.WindowFromPoint.argtypes = (wintypes.POINT,)
user32.WindowFromPoint.restype = wintypes.HWND


class Backdrop(QWidget):
    def __init__(self) -> None:
        super().__init__(None, FLAGS)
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
            p.drawText(4, y, "winfo glass check " * 12)


class Glass(QWidget):
    def __init__(self, shapes: list[Shape], scale: float) -> None:
        super().__init__(None, FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.shapes = shapes
        self.scale = scale
        self.resize(
            round(max(s.x + s.width for s in shapes) * scale), round(max(s.y + s.height for s in shapes) * scale)
        )

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.scale, self.scale)
        tint = QColor("#0c1c26")
        tint.setAlphaF(0.62)
        for s in self.shapes:
            pane = QRectF(s.x, s.y, s.width, s.height)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(pane, s.radius, s.radius)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 0x2E), 1))
            p.drawRoundedRect(pane.adjusted(0.5, 0.5, -0.5, -0.5), s.radius - 0.5, s.radius - 0.5)
            if s.radius == s.width / 2:
                ring = pane.adjusted(9, 9, -9, -9)
                p.setPen(QPen(QColor(255, 255, 255, 0x2B), 6))
                p.drawEllipse(ring)
                p.setPen(QPen(QColor("white"), 6, c=Qt.PenCapStyle.RoundCap))
                p.drawArc(ring, 90 * 16, -150 * 16)
            font = QFont("Segoe UI")
            font.setPixelSize(19)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor("white"))
            p.drawText(pane, Qt.AlignmentFlag.AlignCenter, "42%")

    def show_glass(self, blur: bool) -> None:
        self.show()
        k = self.scale
        shapes = [Shape(s.x * k, s.y * k, s.width * k, s.height * k, s.radius * k) for s in self.shapes]
        print("  glass accepted:", set_glass(int(self.winId()), shapes, blur))


def check(app: QApplication, scale: float, target: Path) -> bool:
    screen = app.primaryScreen()
    area = screen.availableGeometry()
    backdrop = Backdrop()
    backdrop.move(area.x() + 40, area.y() + 40)
    glasses: list[Glass] = []
    gaps = []
    x = 16
    for method in ("shaped", "window per pane", "no blur"):
        for shapes in DESIGNS:
            place = (backdrop.x() + round(x * scale), backdrop.y() + round(16 * scale))
            parts = [shapes]
            if method == "window per pane":
                parts = [[Shape(0, 0, s.width, s.height, s.radius)] for s in shapes]
            for part, first in zip(parts, shapes, strict=False):
                glass = Glass(part, scale)
                glass.move(place[0], place[1] + (round(first.y * scale) if len(parts) > 1 else 0))
                glasses.append(glass)
            if len(shapes) > 1:
                below = shapes[0].y + shapes[0].height + 3
                gaps.append((method, place[0] + round(50 * scale), place[1] + round(below * scale)))
            x += shapes[0].width + 14
        x += 14
    backdrop.resize(round(x * scale), round(356 * scale))
    backdrop.show()
    for i, glass in enumerate(glasses):
        glass.show_glass(blur=i < len(glasses) - len(DESIGNS))
    ours = {int(w.winId()) for w in (backdrop, *glasses)}

    def uncovered() -> bool:
        r = backdrop.geometry()
        points = ((px, py) for px in range(r.left(), r.right(), 9) for py in range(r.top(), r.bottom(), 9))
        return all(user32.WindowFromPoint(wintypes.POINT(*point)) in ours for point in points)

    try:
        until = time.monotonic() + 1.5
        while time.monotonic() < until:
            app.processEvents()
            time.sleep(0.02)
        for method, px, py in gaps:
            through = user32.WindowFromPoint(wintypes.POINT(px, py)) == int(backdrop.winId())
            print(f"  click in a gap, {method}: {'passes through' if through else 'IS CAUGHT'}")
        if not uncovered():
            print("  not photographed: something else is in front")
            return False
        origin = screen.geometry().topLeft()
        photo = screen.grabWindow(
            0, backdrop.x() - origin.x(), backdrop.y() - origin.y(), backdrop.width(), backdrop.height()
        ).toImage()
        if not uncovered():
            print("  photo discarded: something else came in front")
            return False
        colors = {photo.pixel(px, py) for px in range(0, photo.width(), 11) for py in range(0, photo.height(), 11)}
        if len(colors) < 20:
            print("  photo discarded: it is blank. The session is locked or disconnected, so Windows draws nothing.")
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        return photo.save(str(target))
    finally:
        for window in (*glasses, backdrop):
            window.close()


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/glass")
    app = QApplication([])
    ok = True
    for percent in (100, 150):
        target = folder / f"glass-{percent}.png"
        print(f"{percent}%")
        saved = check(app, percent / 100, target)
        print("  saved" if saved else "  FAILED", target)
        ok = ok and saved
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
