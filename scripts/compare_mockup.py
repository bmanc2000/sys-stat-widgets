"""Draw the app and the approved mockup side by side, from the same readings, over the same picture.

    uv run python scripts/compare_mockup.py [design ...] [--scale 1]

Writes PNG files to build/compare: the mockup on the left, the app in the middle, their difference on the right. Shows
no window. Chrome draws a copy of mockups/index.html in which only the simulated readings, the time and the settings
panel are changed, and of layout A in mockups/google-events.html. Blur is off in both, because Windows adds it on screen
and it can't be drawn here.
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from winfo.calendars import Outlooks
from winfo.config import CLAUDE_GADGETS, Design, Edge, GadgetId, StripConfig, Theme
from winfo.events import CalendarEvent, Column, Events, Kind, State
from winfo.history import SECONDS as LONG
from winfo.history import Trace
from winfo.model import Core, CoreKind, Drive, Gpu, GpuAdapter, History, Memory, Network, Reading, Topology
from winfo.month import Month
from winfo.placement import Display, Rect
from winfo.service import CalendarService
from winfo.ui.controller import StripController
from winfo.ui.designs.base import Browsing
from winfo.ui.flyout import Flyout
from winfo.ui.graphs import GADGETS as GRAPHS
from winfo.ui.theme import FLYOUT_OPACITY
from winfo.view import View

CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
ROOT = Path(__file__).parent.parent
OUT = ROOT / "build" / "compare"
WIDTH, HEIGHT = 1000, 800
MARGIN = 40
NOW = datetime(2026, 12, 24, 15, 7, 36)  # noqa: DTZ001 - local time, as on the clock
GB, MB = 1024**3, 1024**2
FLYOUT_NAMES = {GadgetId.CALENDAR: "cal", GadgetId.MEMORY: "mem", GadgetId.DRIVES: "disk", GadgetId.NETWORK: "net"}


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
                memory=Memory(round(his["mem"][i] * 64 * GB), 64 * GB),
                gpu=Gpu(adapter, far["gpu"][t], round(far["vram"][t] * 12 * GB)),
                gpus=(Gpu(adapter, far["gpu"][t], round(far["vram"][t] * 12 * GB)),),
                drives=drives,
                network=Network(far["dn"][t] * 1e6 / 8, far["up"][t] * 1e6 / 8),
            )
        )
        trace.add(readings[-1], topology)
    return View(NOW, topology, History(tuple(readings[-60:])), trace=trace)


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
