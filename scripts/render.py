"""Draw the pictures of the README and the docs from made-up readings, without showing a window.

    uv run python scripts/render.py [name ...] [--out docs/images]

Each picture is twice the size, on the same plain background, with Windows' own fonts. Blur is left out: Windows adds
it on screen. Nothing is read from this PC: readings, processes, events, accounts and what is said about Claude are made
up, here and in compare_mockup.py.

A new design gets its own strip picture by itself, and a new tab of the settings its own as well. For a new gadget add
its readings to ``sample_view`` and name it in the ``StripConfig`` of a picture.
"""

import argparse
import math
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from compare_mockup import WideCalendar, fixed_readings, made_up_columns, view_of, wide_view
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sys_stat_widgets.calendars import GoogleStatus, Link, LinkState, LinkStatus, Outlooks
from sys_stat_widgets.claude.models import DayUsage, Split, Usage
from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.claude.view import ClaudeView, LimitRow, format_reset, window_label
from sys_stat_widgets.colors import Colors, of_limits
from sys_stat_widgets.config import (
    CLAUDE_GADGETS,
    COLOR_GADGETS,
    Align,
    ClockZone,
    Config,
    Design,
    Edge,
    GadgetId,
    StripConfig,
    Theme,
)
from sys_stat_widgets.google import Calendar
from sys_stat_widgets.groups import PERFORMANCE, TIME
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.ui.controller import StripController
from sys_stat_widgets.ui.places import Places
from sys_stat_widgets.ui.settings import Facts, SettingsWindow, Tab
from sys_stat_widgets.ui.strip import Strip
from sys_stat_widgets.zones import ZoneTime

if TYPE_CHECKING:
    from collections.abc import Callable

    from sys_stat_widgets.view import View

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
BACKGROUND = "#2f7480"
SCALE = 2
MARGIN = 24
_GAP = 16  # between strips that are side by side
_AREA = Rect(0, 0, 1600, 1200)
_DISPLAY = Display("sample", _AREA, _AREA, primary=True, name="Display 1")
# One for each part of sys-stat-widgets, each in another design.
GROUPS = (
    StripConfig(name="Performance", design=Design.WIDE, edge=Edge.LEFT, align=Align.START, order=PERFORMANCE),
    StripConfig(name="Time", design=Design.DIALS, edge=Edge.RIGHT, align=Align.START, order=TIME),
    StripConfig(name="Claude", design=Design.PANELS, edge=Edge.RIGHT, align=Align.END, order=CLAUDE_GADGETS),
)


def sample_view(wide: bool = False) -> View:
    """Made-up readings, programs with a pinned one, and Claude, at a fixed time. Only those for Wide have its extra
    figures; the others vary more, which the graphs of cores and drives show.
    """
    view = wide_view()
    if not wide:
        view = replace(view_of(fixed_readings()), programs=view.programs)
    zones = tuple(
        ZoneTime(name, view.now + timedelta(hours=ahead)) for name, ahead in (("London", 8), ("Mumbai", 13.5))
    )
    calendars = WideCalendar.follow(None, view.now.date())
    return replace(view, calendars=calendars, claude=sample_claude(view.now), zones=zones)


def sample_claude(local: datetime) -> ClaudeView:
    now = local.astimezone()

    def limit(key: str, percent: float, color: str, left: timedelta, used: Usage) -> LimitRow:
        reset = format_reset(now + left, now, None)
        about = percent, color, reset, "fresh", "statusline", now, now + left, used.by_model
        return LimitRow(key, *window_label(key), *about)

    def usage(back: int) -> Usage:
        weekend = (now - timedelta(days=back)).weekday() > 4
        size = (0.25 if weekend else 1) * (1.1 + 0.6 * math.sin(back * 1.3) + 0.3 * math.sin(back * 0.45))
        tokens = Split(round(0.2e6 * size), round(0.6e6 * size), round(2.2e6 * size), round(27e6 * size))
        cost = Split(1.0 * size, 9.0 * size, 11.0 * size, 9.5 * size)
        # Parts of the whole: Opus 5.6 took over from 5.5 some weeks ago, and Haiku works on some days only.
        new = min(max((45 - back) / 30, 0), 1)
        haiku = 0.1 if back % 3 == 0 else 0.04
        parts = {
            "Opus 5.6": (0.62 * new, 0.72 * new),
            "Opus 5.5": (0.62 * (1 - new), 0.72 * (1 - new)),
            "Sonnet 5.6": (0.38 - haiku, 0.28 - haiku / 5),
            "Haiku 5.5": (haiku, haiku / 5),
        }
        by_model = {
            name: (round(tokens.total * some), cost.total * dollars) for name, (some, dollars) in parts.items() if some
        }
        return Usage(tokens, cost, by_model=by_model)

    days = [usage(back) for back in reversed(range(90))]
    today, week, month = (sum(days[-n:], Usage()) for n in (1, 7, 30))
    return ClaudeView(
        plan="Max plan",
        limits=[
            limit("five_hour", 23, "ok", timedelta(hours=2, minutes=14), usage(0)),
            limit("seven_day", 64, "warn", timedelta(days=2, hours=11), sum(days[-5:], Usage())),
        ],
        today=today,
        week=week,
        month=month,
        usage_days=[DayUsage((now - timedelta(days=89 - i)).date(), u) for i, u in enumerate(days)],
        now=now,
        tokens_read_at=now,
        limit_colors=of_limits(Config()),
    )


class SampleCalendar:
    """Made-up events for the calendar pop-up. No calendar of this PC is opened or read."""

    def open(self, *_args, **_named) -> None:
        pass

    def want(self, *_args, **_named):
        return made_up_columns("both")

    def follow(self, today):
        return WideCalendar.follow(None, today)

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


def side_by_side(*configs: StripConfig, colors: Colors | None = None) -> QImage:
    """Strips next to each other, their tops in line: designs to compare, or the groups of one desktop."""
    view = replace(sample_view(any(c.design is Design.WIDE for c in configs)), colors=colors)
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


def popup(gadget: GadgetId, config: StripConfig, name: str = "", part: str = "") -> QImage:
    """The strip with the toolbar and the pop-up of one gadget, or of a part of it, as when the pointer is on it."""
    controller = StripController(SampleCalendar(), lambda: (_DISPLAY,))
    controller.set_group(0, name)
    controller.strip.takes_place = True
    controller.set_config(config)
    controller.show_view(sample_view())
    extras = (controller.toolbar, controller.flyout)
    for window in extras:
        window.show = lambda: None  # placed as on hover, but never shown
    controller.show_toolbar()
    controller.show_flyout(gadget, part)
    windows = [controller.strip]
    for window in extras:
        window.shadow.follow(window.geometry(), window.opacity)
        windows += [window.shadow, window]
    picture = compose([(w, w.pos()) for w in windows])
    controller.close()
    return picture


def settings_window(tab: Tab, theme: Theme = Theme.DARK) -> SettingsWindow:
    """The settings window with made-up choices, high enough for the whole page."""
    window = SettingsWindow(lambda _group: ("", 0, 0))
    strips = tuple(replace(s, theme=theme) for s in GROUPS)
    zones = ClockZone("Europe/London", "London"), ClockZone("Asia/Kolkata", "Mumbai")
    window.set_config(Config(strips=strips, pinned_processes=("blender",), clock_zones=zones))
    calendars = (Calendar("1", "Personal"), Calendar("2", "Family"), Calendar("3", "Holidays", chosen=False))
    window.set_facts(
        Facts(
            displays=(_DISPLAY,),
            gpus=("Graphics card",),
            adapters=("Ethernet",),
            drives=("C", "D", "F"),
            places=tuple((_DISPLAY.identity, r) for r in _PLACES),
            outlooks=Outlooks(classic=True),
            google=GoogleStatus(Link.CONNECTED, "sam@example.com", calendars),
            link=LinkStatus(LinkState.CONNECTED, "Work"),
            claude=ClaudeStatus(Line.OURS, running=True, checked="Dec 24, 2026, 3:07 PM"),
        )
    )
    window.show_tab(tab)
    window.grab()  # lays it out, so that it is known what does not fit
    window.resize(window.width(), window.height() + window.pages[tab].verticalScrollBar().maximum())
    QApplication.processEvents()  # Qt hides a scroll bar that is no longer needed only then
    window.grab()
    return window


_PLACES = (Rect(0, 0, 300, 640), Rect(1496, 0, 104, 300), Rect(1464, 760, 136, 440))  # of the groups in the map


def settings(tab: Tab, theme: Theme = Theme.DARK) -> QImage:
    window = settings_window(tab, theme)
    window.shadow.follow(window.geometry(), window.opacity)
    picture = compose([(window.shadow, window.shadow.pos()), (window, window.pos())])
    window.close()
    return picture


def pictures() -> dict[str, Callable[[], QImage]]:
    """Every picture by its file name, without ``.png``."""
    found: dict[str, Callable[[], QImage]] = {"groups": partial(side_by_side, *GROUPS)}
    found |= {f"strip-{design}": partial(side_by_side, StripConfig(design=design)) for design in Design}
    found["strip-light"] = partial(side_by_side, *(StripConfig(design=d, theme=Theme.LIGHT) for d in Design))
    colored = (StripConfig(design=d, order=COLOR_GADGETS) for d in Design)
    found["colors"] = partial(side_by_side, *colored, colors=Colors.chosen(Config(color_by_load=True)))
    found["claude"] = partial(side_by_side, *(StripConfig(design=d, order=CLAUDE_GADGETS) for d in Design))
    sliver = StripConfig(design=Design.SLIVER, edge=Edge.RIGHT)
    for gadget in (GadgetId.CALENDAR, GadgetId.CPU, GadgetId.NETWORK):
        found[f"popup-{gadget}"] = partial(popup, gadget, sliver)
    claude = replace(GROUPS[2], align=Align.START)
    found["popup-claude"] = partial(popup, GadgetId.CLAUDE_USAGE, claude, "Claude")
    found |= {f"settings-{tab.lower()}": partial(settings, tab) for tab in Tab}
    found["settings-light"] = partial(settings, Tab.GROUPS, Theme.LIGHT)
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
        print(target)
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
