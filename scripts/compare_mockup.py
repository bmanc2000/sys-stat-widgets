"""Draw the app and the approved mockup side by side, from the same readings, over the same picture.

    uv run python scripts/compare_mockup.py [design ...] [--scale 1]

Writes PNG files to build/compare: the mockup on the left, the app in the middle, their difference on the right. Shows
no window. Chrome draws a copy of mockups/index.html in which only the simulated readings, the time and the settings
panel are changed, and of layout A in mockups/google-events.html. Blur is off in both, because Windows adds it on screen
and it can't be drawn here. Wide is compared with mockups/groups.html, with the numbers of that page. Neither page has
the letters beside the network's graph, the newer figures of memory and graphics card and the larger clock of Wide, so
those show as differences.
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from array import array
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sys_stat_widgets.calendars import Outlooks
from sys_stat_widgets.config import CLAUDE_GADGETS, Design, Edge, GadgetId, StripConfig, Theme
from sys_stat_widgets.events import CalendarEvent, Column, Events, Kind, State
from sys_stat_widgets.history import SECONDS as LONG
from sys_stat_widgets.history import Trace
from sys_stat_widgets.model import (
    Core,
    CoreKind,
    Drive,
    Gpu,
    GpuAdapter,
    GpuFigures,
    History,
    Memory,
    MemoryModules,
    Network,
    Reading,
    Topology,
)
from sys_stat_widgets.month import Month
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.processes import KEPT, Program, Programs
from sys_stat_widgets.service import CalendarService
from sys_stat_widgets.ui.controller import StripController
from sys_stat_widgets.ui.designs.base import Browsing
from sys_stat_widgets.ui.flyout import Flyout
from sys_stat_widgets.ui.graphs import GADGETS as GRAPHS
from sys_stat_widgets.ui.theme import FLYOUT_OPACITY
from sys_stat_widgets.view import View

CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
ROOT = Path(__file__).parent.parent
OUT = ROOT / "build" / "compare"
WIDTH, HEIGHT = 1000, 800
MARGIN = 40
NOW = datetime(2026, 12, 24, 15, 7, 36)  # noqa: DTZ001 - local time, as on the clock
GB, MB = 1024**3, 1024**2
FLYOUT_NAMES = {GadgetId.CALENDAR: "cal", GadgetId.MEMORY: "mem", GadgetId.DRIVES: "disk", GadgetId.NETWORK: "net"}


# What the older mockups do not have: these are from mockups/colors.html.
_MEMORY = Memory(
    used=round(26.7 * GB),
    total=64 * GB,
    free=round(0.27 * 64 * GB),
    committed=round(31.2 * GB),
    commit_limit=round(67.7 * GB),
    modified=round(1.2 * GB),
    paging=0.9 * MB,
    kernel=round(2.2 * GB),
)
_FIGURES = GpuFigures(temperature=44, hottest=90, clock=1.15e9, memory_clock=10.5e9, power=0.25, fan=1075)


def fixed_readings() -> dict:
    """In the mockup's own units: fractions, MB/s and Mbps."""

    def wave(low: float, high: float, step: float, start: float) -> list[float]:
        values = [math.sin(start + i * step) * math.sin(start * 2 + i * step * 0.37) for i in range(60)]
        return [round(low + (high - low) * (v + 1) / 2, 4) for v in values]

    def long(last: list[float], low: float, high: float, step: float, start: float) -> list[float]:
        """Five minutes that end with the last one."""
        earlier = [round(low + (high - low) * (math.sin(start + i * step) + 1) / 2, 4) for i in range(LONG - 60)]
        return [*earlier, *last]

    core = [round(0.35 + 0.3 * math.sin(i * 1.7), 3) for i in range(16)]
    core += [round(0.12 + 0.1 * math.sin(i * 2.3), 3) for i in range(16)]
    core[3], core[19] = 0.95, 0.02
    used = [(999, 661), (2000, 1757), (500, 466), (1000, 61)]
    speeds = [(3.4, 12.0), (0, 0.4), (0, 0), (41.0, 0)]
    his = {
        "cpu": [*wave(0.1, 0.5, 0.35, 1)[:-1], sum(core) / 32],
        "mem": [*wave(0.35, 0.45, 0.1, 2)[:-1], 0.41],
        "gpu": [*wave(0.05, 0.6, 0.3, 3)[:-1], 0.27],
        "rd": [*wave(0, 90, 0.9, 4)[:-1], 44.4],
        "wr": [*wave(0, 40, 0.7, 5)[:-1], 12.4],
        "dn": [*wave(0, 210, 0.5, 6)[:-1], 87.3],
        "up": [*wave(0, 60, 0.6, 7)[:-1], 4.26],
    }
    cores = [(core[i * 2] + core[i * 2 + 1]) / 2 for i in range(8)] + core[16:]
    return {
        "far": {
            "cpu": long(his["cpu"], 0.1, 0.4, 0.13, 1),
            "gpu": long(his["gpu"], 0.1, 0.8, 0.05, 2),
            "vram": long([*wave(0.25, 0.4, 0.06, 3)[:-1], 0.31], 0.2, 0.3, 0.03, 3),
            "dn": long(his["dn"], 0, 330, 0.07, 4),
            "up": long(his["up"], 0, 90, 0.11, 5),
        },
        "coreFar": [
            long([*wave(0, 0.8, 0.3 + i / 40, i)[:-1], now], 0, 0.6, 0.1 + i / 100, i) for i, now in enumerate(cores)
        ],
        "core": core,
        "mem": 0.41,
        "gpu": 0.27,
        "vram": 0.31,
        "drives": [{"n": n, "size": s, "free": f, "used": 1 - f / s, "r": r, "w": w}
                   for n, (s, f), (r, w) in zip("CDEF", used, speeds, strict=True)],
        "his": his,
    }  # fmt: skip


# --- made-up events: those of mockups/google-events.html, by the same rules -------------------

_EVENTS = {
    Kind.GOOGLE: (
        (None, "Family visiting", "Family"),
        ((9, 0), "Farmers market", "Personal"),
        ((12, 30), "Lunch with Sam", "Personal"),
        ((16, 0), "Piano lesson", "Family"),
        ((18, 30), "Dinner with the Riveras", "Family"),
        ((20, 30), "Call Mom", "Personal"),
    ),
    Kind.OUTLOOK: (
        ((9, 30), "Team standup", ""),
        ((11, 0), "Budget review", ""),
        ((14, 30), "Design review", ""),
        ((16, 30), "One-on-one", ""),
    ),
}


def made_up_events(kind: Kind, first: date, after: date) -> Events:
    found = []
    for step in range((after - first).days):
        day = first + timedelta(days=step)
        today = day == NOW.date()
        n = day.day * 7 + (day.month - 1) * 5 + day.year
        for i, (at, title, calendar) in enumerate(_EVENTS[kind]):
            if today:
                chosen = i != 1
            elif kind is Kind.GOOGLE:
                chosen = n % 4 != 0 and (n + i * 3) % 5 < 2
            else:
                chosen = day.weekday() < 5 and n >> i & 1
            if chosen:
                start = datetime(day.year, day.month, day.day, *(at or (0, 0)))  # noqa: DTZ001
                length = timedelta(minutes=30) if at else timedelta(days=1)
                found.append(CalendarEvent(title, start, start + length, at is None, calendar))
    return Events(State.READY, first, after, tuple(found))


def made_up_columns(connected: str) -> tuple[Column, ...]:
    """``connected`` as in the mockup: both, google, outlook or late."""
    kinds = {"both": list(Kind), "google": [Kind.GOOGLE], "outlook": [Kind.OUTLOOK], "late": list(Kind)}[connected]
    late = {Kind.GOOGLE: "Offline, updated 2 hours ago"} if connected == "late" else {}
    months = Month.of(NOW.date()).around()
    return tuple(Column(kind, State.READY, made_up_events(kind, *months), late.get(kind, "")) for kind in kinds)


def events_page(theme: Theme, connected: str, hidden: bool) -> str:
    """Layout A of mockups/google-events.html by itself."""
    page = (ROOT / "mockups" / "google-events.html").read_text(encoding="utf-8")
    style = "#ctl,h2,.why,.note,section:not(:first-child){display:none!important}main{padding:0;margin:0}"
    style += (
        "*{-webkit-backdrop-filter:none!important;backdrop-filter:none!important}.scroll{padding:0;overflow:visible}"
    )
    style += (
        f".fly{{position:absolute;left:{MARGIN}px;top:{MARGIN}px;box-shadow:inset 0 0 0 1px var(--edge)!important}}"
    )
    # The pop-ups' glass in the first mockup is 2% stronger; all of them keep to that.
    style += f".glass{{background:color-mix(in srgb,var(--tint) {FLYOUT_OPACITY:.0%},transparent)}}"
    style += ".fly{visibility:hidden}" if hidden else ""
    for old, new in (
        ("</style></head>", f"{style}</style></head>"),
        ("<script>{", f"<script>{fixed_time()}</script><script>{{"),
        ("who:'both',tone:'dark'", f"who:'{connected}',tone:'{theme}'"),
    ):
        if page.count(old) != 1:
            raise SystemExit(f"The mockup has changed: {page.count(old)} times {old!r}")
        page = page.replace(old, new)
    return page


def events_picture(background: QImage, theme: Theme, connected: str, scale: int) -> tuple[QImage, QRect]:
    flyout = Flyout()
    flyout.set_appearance(theme, FLYOUT_OPACITY, blurred=False)
    flyout.show_months(Month.of(NOW.date()), NOW.date(), made_up_columns(connected))
    flyout.move(MARGIN, MARGIN)
    picture, used = drawn(background, [flyout], scale)
    flyout.close()
    return picture, used


def fixed_time() -> str:
    """Script that stops the page's clock."""
    parts = "NOW.getFullYear(),NOW.getMonth(),NOW.getDate(),NOW.getHours(),NOW.getMinutes(),NOW.getSeconds()"
    now = f"{NOW.year},{NOW.month - 1},{NOW.day},{NOW.hour},{NOW.minute},{NOW.second}"
    clock = f"const Real=Date,NOW=new Real({now});window.setInterval=()=>0;"
    return (
        clock + f"window.Date=class extends Real{{constructor(...a){{if(a.length)super(...a);else super({parts})}}}};"
    )


def view_of(raw: dict) -> View:
    """The same readings as the app would get them."""
    cores = [Core(CoreKind.PERFORMANCE, ((0, i), (0, i + 1))) for i in range(0, 16, 2)]
    cores += [Core(CoreKind.EFFICIENCY, ((0, i),)) for i in range(16, 32)]
    adapter = GpuAdapter(1, "GPU", 12 * GB)
    his = raw["his"]
    readings = []
    topology = Topology(tuple(cores), (adapter,))
    trace = Trace()
    far = raw["far"]
    for t in range(LONG):
        last, i = t == LONG - 1, max(t - LONG + 60, 0)
        both = [load for core in raw["coreFar"][:8] for load in (core[t], core[t])]
        threads = raw["core"] if last else [*both, *(core[t] for core in raw["coreFar"][8:])]
        # Speeds of earlier samples count only as their sum, so they are all put on the first drive.
        drives = tuple(
            Drive(
                d["n"],
                d["size"] * GB,
                d["free"] * GB,
                (d["r"] if last else his["rd"][i] * (n == 0)) * MB,
                (d["w"] if last else his["wr"][i] * (n == 0)) * MB,
            )
            for n, d in enumerate(raw["drives"])
        )
        readings.append(
            Reading(
                time=float(t),
                cpu=far["cpu"][t],
                threads=tuple(threads),
                memory=replace(_MEMORY, used=round(his["mem"][i] * 64 * GB)),
                gpu=Gpu(adapter, far["gpu"][t], round(far["vram"][t] * 12 * GB), figures=_FIGURES),
                gpus=(Gpu(adapter, far["gpu"][t], round(far["vram"][t] * 12 * GB)),),
                drives=drives,
                network=Network(far["dn"][t] * 1e6 / 8, far["up"][t] * 1e6 / 8),
            )
        )
        trace.add(readings[-1], topology)
    return View(NOW, topology, History(tuple(readings[-60:])), trace=trace)


# --- Wide, with the numbers of mockups/groups.html --------------------------------------------

WIDE_LEFT = (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU, GadgetId.DRIVES, GadgetId.NETWORK)
WIDE_RIGHT = (GadgetId.CLOCK, GadgetId.CALENDAR)
_CORE_LOADS = [50, 61, 54, 15, 54, 18, 96, 26, 12, 20, 2, 2, 14, 3, 21, 8, 8, 22, 4, 14, 18, 2, 19, 13]
_PROCESSES = [("chrome", 8.2, 3174), ("python", 5.4, 412), ("Code", 3.9, 1843), ("dwm", 1.6, 220), ("Teams", 1.2, 940)]


def mockup_wave(start: float, level: float, count: int) -> list[float]:
    """``wave`` of that page, which has 71 points."""
    at = (i * 70 / (count - 1) for i in range(count))
    return [min(max(level + 0.22 * math.sin(i / 5 + start) + 0.14 * math.sin(i / 2.1 + start * 3), 0), 1) for i in at]


def wide_view(pins: bool = True) -> View:
    cores = tuple(Core(CoreKind.PERFORMANCE if i < 8 else CoreKind.EFFICIENCY, ((0, i),)) for i in range(24))
    card = GpuAdapter(1, "NVIDIA GeForce RTX 4070 Ti", 12 * GB)
    topology, trace, readings = Topology(cores, (card,), MemoryModules("DDR5", 4800)), Trace(), []
    waves = [mockup_wave(s, a, 60) for s, a in ((1, 0.35), (4, 0.3), (2, 0.4), (5, 0.3))]
    drives = [("C", 661, 0.64, 3.6, 178), ("D", 1843, 0.08, 0, 0), ("F", 311, 0.68, 318, 18)]
    for t, (cpu, gpu, down, up) in enumerate(zip(*waves, strict=True)):
        last = t == 59
        engines = (("3D", 0.21), ("Decode", 0.04), ("Copy", 0.02))
        shown = Gpu(card, 0.21 if last else gpu, round(3.7 * GB), engines, round(0.4 * GB), _FIGURES)
        readings.append(
            Reading(
                time=float(t),
                cpu=0.26 if last else cpu,
                threads=tuple(load / 100 for load in _CORE_LOADS),
                memory=_MEMORY,
                gpu=shown,
                gpus=(shown,),
                drives=tuple(
                    Drive(n, round(f * GB / (1 - used)), f * GB, r * MB, w * MB) for n, f, used, r, w in drives
                ),
                network=Network(
                    (87 if last else down * 185) * 125_000,
                    (4.3 if last else up * 100) * 125_000,
                    ("Ethernet",),
                    10**9,
                    (185 * 125_000, 59 * 125_000),
                    (round(14.2 * GB), round(1.1 * GB)),
                ),
                clock=4.9e9,
                processes=312,
                up_time=(3 * 24 + 4) * 3600,
            )
        )
        trace.add(readings[-1], topology)

    def program(name: str, cpu: float, memory: int, start: int, pinned: bool = False) -> Program:
        values = array("f", [math.nan] * (KEPT - 30) + [v * cpu / 100 for v in mockup_wave(start, 0.45, 30)])
        return Program(name, cpu / 100, memory * MB, values, pinned)

    programs = Programs(
        5,
        tuple(program(*p, i * 2) for i, p in enumerate(_PROCESSES)),
        (program("blender", 0.4, 2253, 9, pinned=True),) if pins else (),
        tuple(program(*p, i) for i, p in enumerate(sorted(_PROCESSES, key=lambda p: -p[2]))),
    )
    now = datetime(2026, 12, 24, 22, 2)  # noqa: DTZ001
    return View(now, topology, History(tuple(readings)), trace=trace, programs=programs)


class WideCalendar(CalendarService):
    def follow(self, today: date) -> tuple[Column, ...]:
        after = today + timedelta(days=30)
        first, second = (datetime(2026, 12, 25, *at) for at in ((8, 30), (13, 0)))  # noqa: DTZ001
        return tuple(
            Column(
                kind,
                State.READY,
                Events(State.READY, today, after, (CalendarEvent(title, start, start + timedelta(hours=1)),)),
            )
            for kind, title, start in (
                (Kind.GOOGLE, "Family breakfast", first),
                (Kind.OUTLOOK, "Project review", second),
            )
        )


def groups_page(theme: Theme, hidden: bool) -> str:
    page = (ROOT / "mockups" / "groups.html").read_text(encoding="utf-8")
    style = "#bar,#win,#R .grp:nth-child(2){display:none!important}#desk{display:block;position:relative}"
    style += f"#L,#R{{position:absolute;top:{MARGIN}px;width:300px}}#L{{left:{MARGIN}px}}#R{{left:{MARGIN + 360}px}}"
    style += ".pane{visibility:hidden}" if hidden else ""
    for old, new in (
        ("</style></head>", f"{style}</style></head>"),
        ('<div id="desk">', f'<div id="desk" class="{"light" if theme is Theme.LIGHT else ""}">'),
    ):
        if page.count(old) != 1:
            raise SystemExit(f"The mockup has changed: {page.count(old)} times {old!r}")
        page = page.replace(old, new)
    return page


def wide_picture(background: QImage, view: View, theme: Theme, edge: Edge, scale: int) -> tuple[QImage, QRect]:
    """Two strips as on that page, or one that lies flat."""
    whole = Rect(0, 0, background.width() // scale, background.height() // scale)
    calendar, controllers = WideCalendar(lambda _url: None, Outlooks), []
    groups = [(WIDE_LEFT, MARGIN), (WIDE_RIGHT, MARGIN + 360)] if edge is Edge.FLOAT else [(tuple(GadgetId), 0)]
    for gadgets, x in groups:
        controller = StripController(calendar, lambda: (Display("mockup", whole, whole, True),))
        controller.strip.takes_place = True
        hidden = tuple(g for g in GadgetId if g not in gadgets)
        order = (*gadgets, *hidden)
        controller.set_config(
            StripConfig(
                design=Design.WIDE, edge=edge, x=x, y=MARGIN, theme=theme, blur=False, order=order, hidden=hidden
            )
        )
        controller.show_view(view)
        controllers.append(controller)
    result = drawn(background, [c.strip for c in controllers], scale)
    for controller in controllers:
        controller.close()
    calendar.close()
    return result


def compare_wide(folder: Path, scale: int) -> None:
    background = photograph(groups_page(Theme.DARK, hidden=True), folder, scale)
    for theme in Theme:
        theirs = photograph(groups_page(theme, hidden=False), folder, scale)
        ours, used = wide_picture(background, wide_view(), theme, Edge.FLOAT, scale)
        part = used.adjusted(-20, -20, 20, 20) & ours.rect()
        save_beside(theirs.copy(part), ours.copy(part), f"wide-{theme}", scale)
    # The mockup has none that lies flat, so that is a picture by itself.
    background = background.scaled(3000 * scale, 200 * scale)
    flat, used = wide_picture(background, wide_view(), Theme.DARK, Edge.TOP, scale)
    flat.copy(used).save(str(OUT / "wide-flat.png"))


# --- the mockup -------------------------------------------------------------------------------


def mockup_page(
    raw: dict, design: Design, side: Edge, theme: Theme, flyout: GadgetId | None, hidden: bool, minutes: int = 1
) -> str:
    page = (ROOT / "mockups" / "index.html").read_text(encoding="utf-8")

    def swap(old: str, new: str) -> None:
        nonlocal page
        if page.count(old) != 1:
            raise SystemExit(f"The mockup has changed: {page.count(old)} times {old!r}")
        page = page.replace(old, new)

    clock = fixed_time()
    style = f"#desk{{width:{WIDTH}px;height:{HEIGHT}px}}#win{{display:none!important}}"
    style += "*{-webkit-backdrop-filter:none!important;backdrop-filter:none!important}"
    style += "#evs{display:none}"  # the events have a mockup of their own by now
    if hidden:
        style += ".strip,#bar,#fly{visibility:hidden!important}"
    swap("</style></head>", f"{style}</style></head>")
    swap("<script>{", f"<script>{clock}</script><script>{{")
    swap(
        "for(let i=0;i<LONG;i++)step();",
        f"{{const F={json.dumps(raw)};F.core.forEach((v,i)=>core[i]=v);Object.assign(his,F.his);"
        "Object.assign(far,F.far);F.coreFar.forEach((a,i)=>coreFar[i]=a);"
        "mem=F.mem;gpu=F.gpu;vram=F.vram;F.drives.forEach((d,i)=>Object.assign(drv[i],d))}",
    )
    swap("design:'all',last:'sliver'", f"design:'{design}',last:'{design}'")
    swap("side:'right'", f"side:'{side}'")
    swap("tone:'dark'", f"tone:'{theme}'")
    swap("span:60,", f"span:{60 * minutes},")
    if flyout is GadgetId.CALENDAR and design is not Design.SLIVER:
        swap("</style></head>", ".strip .nav{opacity:1!important}</style></head>")  # as under the pointer
    if flyout:
        name = FLYOUT_NAMES.get(flyout, str(flyout))
        swap(
            "skin();build();\n}",
            f"skin();build();showBar(strips[0]);showFly(strips[0],strips[0].querySelector('[data-g={name}]'))\n}}",
        )
    return page


def photograph(page: str, folder: Path, scale: int) -> QImage:
    source, target = folder / "page.html", folder / "page.png"
    source.write_text(page, encoding="utf-8")
    target.unlink(missing_ok=True)
    subprocess.run(
        [
            str(CHROME),
            "--headless=new",
            f"--user-data-dir={folder / 'profile'}",
            "--no-first-run",
            "--disable-gpu",
            "--disable-lcd-text",  # on blurred glass Chrome smooths text in grey too
            "--hide-scrollbars",
            f"--force-device-scale-factor={scale}",
            f"--window-size={WIDTH},{HEIGHT + 200}",  # the browser's own bars take part of the height
            f"--screenshot={target}",
            source.as_uri(),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    image = QImage(str(target))
    if image.isNull():
        raise SystemExit("Chrome made no picture")
    return image.copy(0, 0, WIDTH * scale, HEIGHT * scale).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


# --- the app ----------------------------------------------------------------------------------


def app_picture(
    background: QImage,
    view: View,
    design: Design,
    side: Edge,
    theme: Theme,
    flyout: GadgetId | None,
    scale: int,
    minutes: int = 1,
) -> tuple[QImage, QRect, QRect]:
    """The app's windows drawn over the background, the part of the picture they are in, and that of the pop-up."""
    whole = Rect(0, 0, WIDTH, HEIGHT)
    displays = (Display("mockup", whole, whole, True),)
    calendar = CalendarService(lambda _url: None, Outlooks)
    controller = StripController(calendar, lambda: displays)
    controller.strip.takes_place = True
    controller.set_config(StripConfig(design=design, edge=side, theme=theme, blur=False, graph_minutes=minutes))
    controller.show_view(view)
    windows = [controller.strip]
    if flyout and controller.strip.answers_clicks(flyout):
        controller.strip.browsing = Browsing(hovered=True)
        controller.show_view(view)
    if flyout:
        # Placed as on hover, but never shown.
        for window in (controller.toolbar, controller.flyout):
            window.show = lambda: None
        controller.show_toolbar()
        controller.show_flyout(flyout)
        for window in (controller.toolbar, controller.flyout):
            window.shadow.follow(window.geometry(), window.opacity)
            windows += [window.shadow, window]
    picture, used = drawn(background, windows, scale)
    at = controller.flyout.geometry()
    controller.close()
    calendar.close()
    return picture, used, QRect(at.topLeft() * scale, at.size() * scale)


def drawn(background: QImage, windows: list[QWidget], scale: int) -> tuple[QImage, QRect]:
    """The windows over the background, and the part of the picture they are in."""
    picture = background.copy()
    used = QRect()
    p = QPainter(picture)
    for window in windows:
        layer = QImage(window.size() * scale, QImage.Format.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(scale)
        layer.fill(Qt.GlobalColor.transparent)
        window.render(layer, QPoint(), window.rect(), window.RenderFlag(0))
        p.drawImage(window.pos() * scale, _plain(layer))
        used |= QRect(window.pos() * scale, window.size() * scale)
    p.end()
    return picture, used


def _plain(image: QImage) -> QImage:
    image.setDevicePixelRatio(1)
    return image


def difference(a: QImage, b: QImage) -> tuple[QImage, float]:
    """Where the two differ, brighter for more, and the average difference per colour in percent."""
    result = a.convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(result)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, b.convertToFormat(QImage.Format.Format_RGB32))
    p.end()
    data = bytes(result.constBits())
    return result, 100 * (sum(data[0::4]) + sum(data[1::4]) + sum(data[2::4])) / (255 * 3 * len(data) / 4)


def save_beside(theirs: QImage, ours: QImage, name: str, scale: int) -> None:
    """The mockup, the app and their difference, one after the other."""
    diff, percent = difference(theirs, ours)
    upright = ours.height() > ours.width()
    step = QPoint(ours.width() + 20, 0) if upright else QPoint(0, ours.height() + 20)
    sheet = QImage(ours.size() + QSize(step.x() * 2, step.y() * 2), QImage.Format.Format_RGB32)
    sheet.fill(Qt.GlobalColor.white)
    p = QPainter(sheet)
    for i, image in enumerate((theirs, ours, diff)):
        p.drawImage(step * i, image)
    p.end()
    name += "" if scale == 2 else f"-{scale}x"
    sheet.save(str(OUT / f"{name}.png"))
    print(f"{name}: average difference {percent:.2f}%")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("designs", nargs="*", type=Design, default=[Design.SLIVER])
    parser.add_argument("--scale", type=int, default=2, help="1 for a display at 100%%")
    parser.add_argument("--popups", action="store_true", help="only the pop-ups, without the strip beside them")
    options = parser.parse_args()
    scale = options.scale
    app = QApplication([])
    raw = fixed_readings()
    view = view_of(raw)
    OUT.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=OUT))
    plain = [(side, theme, None, 1) for side in (Edge.RIGHT, Edge.BOTTOM) for theme in Theme]
    flyouts = [(Edge.RIGHT, Theme.DARK, gadget, 1) for gadget in GadgetId if gadget not in CLAUDE_GADGETS]
    flyouts += [(Edge.RIGHT, Theme.LIGHT, gadget, 5) for gadget in (*GRAPHS, GadgetId.CALENDAR)]
    flyouts += [(Edge.BOTTOM, Theme.DARK, GadgetId.CALENDAR, 1)]
    if options.popups:
        plain = []
    try:
        for design in options.designs:
            if design is Design.WIDE:
                compare_wide(folder, scale)
                continue
            background = photograph(mockup_page(raw, design, Edge.RIGHT, Theme.DARK, None, hidden=True), folder, scale)
            # The flyouts are the same in every design.
            hovered = [(Edge.RIGHT, Theme.DARK, GadgetId.CALENDAR, 1)]
            for side, theme, flyout, minutes in plain + (flyouts if design is Design.SLIVER else hovered):
                theirs = photograph(mockup_page(raw, design, side, theme, flyout, False, minutes), folder, scale)
                ours, used, popup = app_picture(background, view, design, side, theme, flyout, scale, minutes)
                part = (popup if options.popups else used).adjusted(-40, -40, 40, 40) & ours.rect()
                name = "-".join(str(x) for x in (design, side, theme, flyout, minutes if minutes > 1 else 0) if x)
                save_beside(theirs.copy(part), ours.copy(part), name, scale)
        if Design.SLIVER in options.designs:
            background = photograph(events_page(Theme.DARK, "both", hidden=True), folder, scale)
            for theme, connected in [(t, c) for t in Theme for c in ("both", "google", "outlook", "late")]:
                theirs = photograph(events_page(theme, connected, hidden=False), folder, scale)
                ours, part = events_picture(background, theme, connected, scale)
                save_beside(theirs.copy(part), ours.copy(part), f"events-{theme}-{connected}", scale)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
