"""Sliver: 64 px wide, everything on one long pane. Sizes and positions are those of ``G.sliver`` in the mockup.

The mockup shows one PC. Its geometry is kept exactly for that PC; the CPU and drives gadgets adapt to others.
"""

import calendar
import math
from typing import TYPE_CHECKING

from winfo.config import GadgetId
from winfo.month import Month
from winfo.ui.designs.base import (
    Box,
    Circle,
    Drawing,
    Layout,
    Line,
    Place,
    Shape,
    Text,
    area,
    bar,
    flow,
    load_color,
)
from winfo.view import (
    Series,
    View,
    download,
    gpu_load,
    gpu_memory_load,
    memory_load,
    number,
    percent,
    upload,
)
from winfo.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

_RADIUS = 10
_SIDE = 6  # between the gadgets and the long sides
_WIDTH = 52


class Sliver:
    thickness = 64

    def draw(self, gadget: GadgetId, vertical: bool, view: View) -> Drawing | None:
        return _GADGETS[gadget](view, vertical)

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout:
        end, gap = (8, 13) if vertical else (10, 18)
        at = end
        places = []
        for gadget, d in drawings:
            x, y = (_SIDE, at) if vertical else (at, _SIDE)
            places.append(Place(gadget, x, y, d.width, d.height))
            at += (d.height if vertical else d.width) + gap
        length = at - gap + end if places else 2 * end
        width, height = (self.thickness, length) if vertical else (length, self.thickness)
        return Layout(width, height, tuple(places), (Pane(0, 0, width, height, _RADIUS),))


def _head(width: float, label: str, value: str) -> list[Shape]:
    return [Text(0, 10, label, "dim"), Text(width, 10, value, weight=600, align="right")]


# --- clock and calendar -----------------------------------------------------------------------


def clock_face(now: datetime, center: float, radius: float, second_hand: bool) -> list[Shape]:
    def point(distance: float, degrees: float) -> tuple[float, float]:
        angle = math.radians(degrees - 90)
        return round(center + distance * math.cos(angle), 2), round(center + distance * math.sin(angle), 2)

    shapes: list[Shape] = [Circle(center, center, radius, "edge", 1)]
    for i in range(12):
        quarter = i % 3 == 0
        inner = radius - radius * (0.2 if quarter else 0.1)
        ends = (*point(radius - 1, i * 30), *point(inner, i * 30))
        shapes.append(Line(*ends, "ink", 2 if quarter else 1, 1 if quarter else 0.6))
    hour = now.hour % 12 + now.minute / 60
    hands = [(hour * 30, 0.5, radius * 0.085, "ink"), (now.minute * 6, 0.78, radius * 0.055, "ink")]
    if second_hand:
        hands.append((now.second * 6, 0.84, 1.2, "mark"))
    for degrees, length, width, color in hands:
        ends = (*point(radius * length * -0.16, degrees), *point(radius * length, degrees))
        shapes.append(Line(*ends, color, width, round=True))
    return [*shapes, Circle(center, center, radius * 0.06, "mark")]


def _clock(view: View, _vertical: bool) -> Drawing:
    return Drawing(52, 52, tuple(clock_face(view.now, 26, 25, view.second_hand)))


def _calendar(view: View, vertical: bool) -> Drawing:
    now = view.now
    weekday, month = calendar.day_abbr[now.weekday()], calendar.month_abbr[now.month]
    day = Text(0, 22, str(now.day), size=26, weight=600, spacing=-1)
    if vertical:
        words = [Text(52, 10, month, "dim", align="right"), Text(52, 22, weekday, align="right")]
        return Drawing(52, 76, (day, *words, *_month_dots(now, 0, 31, 7.4)))
    return Drawing(92, 52, (day, Text(0, 36, weekday), Text(0, 49, month, "dim"), *_month_dots(now, 38, 3, 7.7)))


def _month_dots(now: datetime, x: float, y: float, pitch: float) -> list[Shape]:
    month = Month.of(now)
    shapes: list[Shape] = []
    for day in range(1, month.days + 1):
        row, column = divmod(day + month.first_column - 1, 7)
        size, color, opacity = (6.5, "mark", 1) if day == now.day else (3.5, "ink", 0.38 if day < now.day else 0.8)
        inset = pitch / 2 - size / 2
        shapes.append(Box(x + column * pitch + inset, y + row * pitch + inset, size, size, color, opacity, size / 2))
    return shapes


# --- processors -------------------------------------------------------------------------------

# Columns, height of a performance core's mark and of an efficiency core's: the first that is not too tall is used.
_CPU_COLUMNS = ((4, 12, 7), (4, 7, 7), (8, 7, 7), (8, 4, 4), (16, 4, 4))
_CPU_TOP, _CPU_HEIGHT = 17, 95
# Most rows, then the distance between columns of performance and efficiency cores: the first that is not too wide.
_CPU_ROWS = ((4, 13.6, 9.2), (4, 9.2, 9.2), (8, 9.2, 9.2), (8, 4.6, 4.6), (16, 4.6, 4.6))
_CPU_WIDTH, _CPU_ROWS_HEIGHT = 94.8, 36.8


def _cell(x: float, y: float, width: float, height: float, load: float | None) -> list[Shape]:
    track = Box(x, y, width, height, "track", 1, 1.5)
    if load is None:
        return [track]
    opacity = 1 if load > 0.9 else round(0.05 + 0.9 * load, 2)
    return [track, Box(x, y, width, height, load_color(load), opacity, 1.5)]


def _cpu(view: View, vertical: bool) -> Drawing:
    fast, efficient = view.core_marks()
    # Which of the two sizes each group uses: 0 for performance cores, 1 for efficiency cores.
    groups = [(kind, marks) for kind, marks in enumerate((fast, efficient)) if marks]
    cells, size = _cpu_columns(groups) if vertical else _cpu_rows(groups)
    width, height = (_WIDTH, size) if vertical else (size, 52)
    return Drawing(width, height, (*_head(width, "CPU", percent(view.reading.cpu)), *cells))


def _cpu_columns(groups: list[tuple[int, Series]]) -> tuple[list[Shape], float]:
    """Groups below each other. Returns the marks and the gadget's height."""

    def total(columns: int, *heights: int) -> float:
        return sum(math.ceil(len(marks) / columns) * (heights[kind] + 2) + 3 for kind, marks in groups) - 3

    columns, *heights = next((c for c in _CPU_COLUMNS if total(*c) <= _CPU_HEIGHT), _CPU_COLUMNS[-1])
    pitch = 52.8 / columns
    width = round(pitch - {4: 1.8, 8: 1.2, 16: 0.9}[columns], 2)
    shapes: list[Shape] = []
    y = _CPU_TOP
    for kind, marks in groups:
        height = heights[kind]
        for n, load in enumerate(marks):
            row, column = divmod(n, columns)
            pair = 1.2 if columns == 4 and column > 1 else 0  # the two threads of a core sit closer together
            shapes += _cell(round(column * pitch + pair, 2), y + row * (height + 2), width, height, load)
        y += math.ceil(len(marks) / columns) * (height + 2) + 3
    return shapes, y - 4 if groups else 12


def _cpu_rows(groups: list[tuple[int, Series]]) -> tuple[list[Shape], float]:
    """Groups beside each other. Returns the marks and the gadget's width."""

    def columns(marks: Series, most_rows: int) -> int:
        return max(4, math.ceil(len(marks) / most_rows))

    def total(most_rows: int, *pitches: float) -> float:
        return sum(columns(marks, most_rows) * pitches[kind] + 3.6 for kind, marks in groups) - 3.6

    most_rows, *pitches = next((c for c in _CPU_ROWS if total(*c) <= _CPU_WIDTH + 0.01), _CPU_ROWS[-1])
    shapes: list[Shape] = []
    x = 0.0
    for kind, marks in groups:
        pitch = pitches[kind]
        width = round(pitch - {13.6: 2, 9.2: 1.8, 4.6: 1.2}[pitch], 2)
        across = columns(marks, most_rows)
        down = _CPU_ROWS_HEIGHT / math.ceil(len(marks) / across)  # fewer rows are taller, to fill the strip
        height = round(down - min(1.8, down / 4), 2)
        for n, load in enumerate(marks):
            row, column = divmod(n, across)
            shapes += _cell(round(x + column * pitch, 2), round(16 + row * down, 2), width, height, load)
        x += across * pitch + 3.6
    return shapes, max(_WIDTH, round(x - 4.4))


# --- memory and graphics ----------------------------------------------------------------------


def _memory(view: View, vertical: bool) -> Drawing:
    load = memory_load(view.reading)
    if vertical:
        return Drawing(52, 22, (*_head(52, "Mem", percent(load)), *bar(0, 16, 52, 5, load)))
    graph = area(view.series(memory_load), 0, 50, 64, 32, 1, "load")
    return Drawing(64, 52, (*_head(64, "Memory", percent(load)), *graph))


def _gpu(view: View, vertical: bool) -> Drawing | None:
    if not view.topology.gpus:
        return None
    load, memory = gpu_load(view.reading), gpu_memory_load(view.reading)
    if vertical:
        return Drawing(52, 31, (*_head(52, "GPU", percent(load)), *bar(0, 16, 52, 5, load), *bar(0, 25, 52, 3, memory)))
    graph = area(view.series(gpu_load), 0, 42, 64, 26, 1, "load")
    return Drawing(64, 52, (*_head(64, "GPU", percent(load)), *graph, *bar(0, 48, 64, 3, memory)))


# --- drives and network -----------------------------------------------------------------------


def _drives(view: View, vertical: bool) -> Drawing | None:
    drives = view.drives
    if not drives:
        return None
    read, write = view.disk_read(view.reading), view.disk_write(view.reading)
    speed = number(None if read is None or write is None else read + write)
    # Four drives as in the mockup. More are put closer together when upright, and make the gadget longer when flat.
    pitch, thick, tall = (14, 9, 30) if vertical else (13, 9, 22)
    if vertical and len(drives) > 4:
        thick = 8 if len(drives) == 5 else 7
        pitch = (_WIDTH - thick) / (len(drives) - 1)
    shapes: list[Shape] = []
    for i, d in enumerate(drives):
        x = round(i * pitch, 2)
        used = 1 - d.free / d.total
        filled = round(tall * used, 1)
        shapes += [
            Box(x, 17, thick, tall, "track", 1, 2),
            Box(x, 17 + tall - filled, thick, filled, load_color(used), 0.9, 2),
            Text(x + thick / 2, 58 if vertical else 51, d.letter, "dim", size=10, align="center"),
        ]
    reads, writes = view.series(view.disk_read), view.series(view.disk_write)
    if vertical:
        return Drawing(52, 86, (*_head(52, "Disk", speed), *shapes, *flow(reads, writes, 0, 74, 52, 11)))
    x = len(drives) * pitch + 10
    width = max(x + 56, 88)
    graph = flow(reads, writes, x, 34, width - x, 16)
    return Drawing(width, 52, (*_head(width, "Disk", f"{speed} MB/s"), *shapes, *graph))


def _network(view: View, vertical: bool) -> Drawing:
    down, up = number(download(view.reading)), number(upload(view.reading))
    downs, ups = view.series(download), view.series(upload)

    def speeds(first: float, second: float) -> list[Shape]:
        return [
            Text(0, first, f" {down}", lead="↓", lead_color="in"),
            Text(0, second, f" {up}", lead="↑", lead_color="out"),
        ]

    if vertical:
        label = Text(0, 10, "Mbps", "dim")
        return Drawing(52, 70, (label, *flow(downs, ups, 0, 29, 52, 13), *speeds(56, 69)))
    return Drawing(118, 52, (Text(0, 10, "Net", "dim"), *speeds(30, 46), *flow(downs, ups, 46, 28, 72, 20)))


_GADGETS = {
    GadgetId.CLOCK: _clock,
    GadgetId.CALENDAR: _calendar,
    GadgetId.CPU: _cpu,
    GadgetId.MEMORY: _memory,
    GadgetId.GPU: _gpu,
    GadgetId.DRIVES: _drives,
    GadgetId.NETWORK: _network,
}
