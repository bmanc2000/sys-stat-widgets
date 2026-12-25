"""Draw the pictures of the README and the docs from made-up readings, without showing a window.

    uv run python scripts/render.py [name ...] [--out docs/images]

Each picture is twice the size, on the same plain background, with Windows' own fonts. Blur is left out: Windows adds
it on screen. Nothing is read from this PC: readings, events and accounts are made up, here and in compare_mockup.py.

A new design gets its own strip picture by itself. For a new gadget add its readings to ``sample_view`` and, if it is
not shown by default, name it in the ``StripConfig`` of a picture. Groups of strips go through ``side_by_side``.
"""

import argparse
import sys
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from compare_mockup import NOW, fixed_readings, made_up_columns, view_of
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from winfo.calendars import GoogleStatus, Link, Outlooks
from winfo.config import Config, Design, Edge, GadgetId, StripConfig, Theme
from winfo.google import Calendar
from winfo.placement import Display, Rect
from winfo.ui.controller import StripController
from winfo.ui.places import Places
from winfo.ui.settings import Facts, SettingsWindow, Tab
from winfo.ui.strip import Strip

if TYPE_CHECKING:
    from collections.abc import Callable

    from winfo.view import View

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
BACKGROUND = "#2f7480"
SCALE = 2
MARGIN = 24
_GAP = 16  # between strips that are side by side
_AREA = Rect(0, 0, 1000, 900)
_DISPLAY = Display("sample", _AREA, _AREA, primary=True, name="Display 1")


def sample_view() -> View:
    """Made-up readings of a PC with 32 threads, at a fixed time."""
    return view_of(fixed_readings())


class SampleCalendar:
    """Made-up events for the calendar pop-up. No calendar of this PC is opened or read."""

    def open(self, *_args, **_named) -> None:
        pass

    def want(self, *_args, **_named):
        return made_up_columns("both")

    def rest(self) -> None:
        pass

    def look(self) -> None:
        pass


def compose(parts: list[tuple[QWidget, QPoint]]) -> QImage:
    """The windows, each at its place, over the plain background. The first is at the bottom."""
    used = QRect()
    for window, at in parts:
        used |= QRect(at, window.size())
    size = (used.size() + QSize(2 * MARGIN, 2 * MARGIN)) * SCALE
    whole = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    whole.fill(BACKGROUND)
    p = QPainter(whole)
    for window, at in parts:
        layer = QImage(window.size() * SCALE, QImage.Format.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(SCALE)
        layer.fill(Qt.GlobalColor.transparent)
        window.render(layer, QPoint(), window.rect(), window.RenderFlag.DrawChildren)
        layer.setDevicePixelRatio(1)
        p.drawImage((at - used.topLeft() + QPoint(MARGIN, MARGIN)) * SCALE, layer)
    p.end()
    return whole


def side_by_side(*configs: StripConfig) -> QImage:
    """Strips next to each other, their tops in line: designs to compare, or the groups of one desktop."""
    view = sample_view()
    strips, parts, x = [], [], 0
    for config in configs:
        strip = Strip(Places(lambda: (_DISPLAY,)))
        strip.set_config(config)
        strip.takes_place = True
        strip.show_view(view)
        strips.append(strip)
        parts.append((strip, QPoint(x, 0)))
        x += strip.width() + _GAP
    picture = compose(parts)
    for strip in strips:
        strip.close()
    return picture


def popup(gadget: GadgetId, config: StripConfig) -> QImage:
    """The strip with the toolbar and the pop-up of one gadget, as when the pointer is on it."""
    controller = StripController(SampleCalendar(), lambda: (_DISPLAY,))
    controller.set_config(config)
    controller.show_view(sample_view())
    extras = (controller.toolbar, controller.flyout)
    for window in extras:
        window.show = lambda: None  # placed as on hover, but never shown
    controller.show_toolbar()
    controller.show_flyout(gadget)
    windows = [controller.strip]
    for window in extras:
        window.shadow.follow(window.geometry(), window.opacity)
        windows += [window.shadow, window]
    picture = compose([(w, w.pos()) for w in windows])
    controller.close()
    return picture


def settings_window(theme: Theme, google: GoogleStatus | None = None, tab: Tab = Tab.CALENDAR) -> SettingsWindow:
    """The settings window with made-up choices, high enough for the whole page."""
    window = SettingsWindow(lambda _group: ("", 0, 0))
    window.set_config(Config(strips=(StripConfig(theme=theme),)))
    window.set_facts(
        Facts(
            displays=(_DISPLAY,),
            gpus=("Graphics card",),
            adapters=("Ethernet",),
            drives=("C", "D", "E", "F"),
            outlooks=Outlooks(classic=True),
            google=google or GoogleStatus(),
        )
    )
    window.show_tab(tab)
    layout, margins = window.pages[tab].body.layout(), window.layout().contentsMargins()
    layout.activate()
    width = window.width() - window.tabs.width()
    wanted = layout.heightForWidth(width) if layout.hasHeightForWidth() else layout.sizeHint().height()
    window.resize(window.width(), max(wanted + window.title.height() + margins.top() + margins.bottom(), 600))
    window.grab()  # lays it out, so that it is known what still does not fit
    window.resize(window.width(), window.height() + window.pages[tab].verticalScrollBar().maximum())
    return window


def settings(theme: Theme, google: GoogleStatus | None = None) -> QImage:
    window = settings_window(theme, google)
    window.shadow.follow(window.geometry(), window.opacity)
    picture = compose([(window.shadow, window.shadow.pos()), (window, window.pos())])
    window.close()
    return picture


def connected() -> GoogleStatus:
    calendars = (Calendar("1", "Personal"), Calendar("2", "Family"), Calendar("3", "Holidays", chosen=False))
    return GoogleStatus(Link.CONNECTED, "sam@example.com", calendars)


def pictures() -> dict[str, Callable[[], QImage]]:
    """Every picture by its file name, without ``.png``."""
    sliver = StripConfig(design=Design.SLIVER, edge=Edge.RIGHT)
    found = {f"strip-{design}": partial(side_by_side, StripConfig(design=design)) for design in Design}
    found["strip-light"] = partial(side_by_side, *(StripConfig(design=d, theme=Theme.LIGHT) for d in Design))
    for gadget in (GadgetId.CALENDAR, GadgetId.CPU, GadgetId.NETWORK):
        found[f"popup-{gadget}"] = partial(popup, gadget, sliver)
    found["settings-dark"] = partial(settings, Theme.DARK)
    found["settings-light"] = partial(settings, Theme.LIGHT)
    found["settings-google"] = partial(settings, Theme.DARK, connected())
    return found


def main() -> int:
    known = pictures()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="name", help=f"of {', '.join(known)}; none: all")
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args()
    if unknown := [name for name in options.names if name not in known]:
        parser.error(f"no picture called {', '.join(unknown)}")
    app = QApplication(["render", "-platform", "windows"])  # for Windows' fonts
    options.out.mkdir(parents=True, exist_ok=True)
    for name in options.names or known:
        target = options.out / f"{name}.png"
        if not known[name]().save(str(target)):
            parser.error(f"could not write {target}")
        print(f"{target} ({NOW:%Y-%m-%d} sample data)")
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
