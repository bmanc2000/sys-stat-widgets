"""Sliver: 64 px wide, everything on one long pane. Sizes and positions are those of ``G.sliver`` in the mockup.

The mockup shows one PC. Its geometry is kept exactly for that PC; the CPU and drives gadgets adapt to others.
"""

import calendar
import math
from typing import TYPE_CHECKING

from sys_stat_widgets.config import CLAUDE_GADGETS, GadgetId
from sys_stat_widgets.config import Design as DesignId
from sys_stat_widgets.month import Month
from sys_stat_widgets.ui.designs import claude
from sys_stat_widgets.ui.designs.base import (
    GUTTER,
    Box,
    Browsing,
    Drawing,
    Layout,
    Place,
    Shape,
    Text,
    area,
    arrow_colors,
    bar,
    clock_face,
    flow,
    flow_top,
    head,
    letters,
    load_color,
)
from sys_stat_widgets.view import (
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
from sys_stat_widgets.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from sys_stat_widgets.colors import Pair

_RADIUS = 10
_SIDE = 6  # between the gadgets and the long sides
_WIDTH = 52


class Sliver:
    thickness = 64

    def draw(self, gadget: GadgetId, vertical: bool, view: View, _browsing: Browsing = Browsing()) -> Drawing | None:
        if gadget in CLAUDE_GADGETS:
            return claude.draw(DesignId.SLIVER, gadget, vertical, view)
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


# --- clock and calendar -----------------------------------------------------------------------


def _clock(view: View, _vertical: bool) -> Drawing:
    return Drawing(52, 52, tuple(clock_face(view.now, 26, 26, 25, view.second_hand)))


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


def _cell(x: float, y: float, width: float, height: float, load: float | None, pair: Pair | None) -> list[Shape]:
    track = Box(x, y, width, height, "track", 1, 1.5)
    if load is None:
        return [track]
    opacity = 1 if load > 0.9 else round(0.05 + 0.9 * load, 2)
    if pair is not None:
        opacity = round(0.35 + 0.65 * load, 2)
    return [track, Box(x, y, width, height, load_color(load, pair), opacity, 1.5)]


def _cpu(view: View, vertical: bool) -> Drawing:
    fast, efficient = view.core_marks()
    # Which of the two sizes each group uses: 0 for performance cores, 1 for efficiency cores.
    groups = [(kind, marks) for kind, marks in enumerate((fast, efficient)) if marks]
    cells, size = (_cpu_columns if vertical else _cpu_rows)(groups, view.pair(GadgetId.CPU))
    width, height = (_WIDTH, size) if vertical else (size, 52)
    return Drawing(width, height, (*head(width, "CPU", percent(view.reading.cpu)), *cells))


def _cpu_columns(groups: list[tuple[int, Series]], colors: Pair | None) -> tuple[list[Shape], float]:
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
            shapes += _cell(round(column * pitch + pair, 2), y + row * (height + 2), width, height, load, colors)
        y += math.ceil(len(marks) / columns) * (height + 2) + 3
    return shapes, y - 4 if groups else 12


def _cpu_rows(groups: list[tuple[int, Series]], colors: Pair | None) -> tuple[list[Shape], float]:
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
            shapes += _cell(round(x + column * pitch, 2), round(16 + row * down, 2), width, height, load, colors)
        x += across * pitch + 3.6
    return shapes, max(_WIDTH, round(x - 4.4))


# --- memory and graphics ----------------------------------------------------------------------


def _memory(view: View, vertical: bool) -> Drawing:
    load = memory_load(view.reading)
    if vertical:
        return Drawing(52, 22, (*head(52, "Mem", percent(load)), *bar(0, 16, 52, 5, load, view.pair(GadgetId.MEMORY))))
    graph = area(view.series(memory_load), 0, 50, 64, 32, 1, view.paint(GadgetId.MEMORY))
    return Drawing(64, 52, (*head(64, "Memory", percent(load)), *graph))


def _gpu(view: View, vertical: bool) -> Drawing | None:
    if not view.topology.gpus:
        return None
    load, memory, pair = gpu_load(view.reading), gpu_memory_load(view.reading), view.pair(GadgetId.GPU)
    if vertical:
        bars = *bar(0, 16, 52, 5, load, pair), *bar(0, 25, 52, 3, memory, pair)
        return Drawing(52, 31, (*head(52, "GPU", percent(load)), *bars))
    graph = area(view.series(gpu_load), 0, 42, 64, 26, 1, view.paint(GadgetId.GPU))
    return Drawing(64, 52, (*head(64, "GPU", percent(load)), *graph, *bar(0, 48, 64, 3, memory, pair)))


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
    pair = view.pair(GadgetId.DRIVES)
    shapes: list[Shape] = []
    for i, d in enumerate(drives):
        x = round(i * pitch, 2)
        used = 1 - d.free / d.total
        filled = round(tall * used, 1)
        shapes += [
            Box(x, 17, thick, tall, "track", 1, 2),
            Box(x, 17 + tall - filled, thick, filled, load_color(used, pair), 0.9, 2),
            Text(x + thick / 2, 58 if vertical else 51, d.letter, "dim", size=10, align="center"),
        ]
    reads, writes = view.series(view.disk_read), view.series(view.disk_write)
    paints = ("load", "load") if pair else ("in", "out")  # what is in color shows how full they are, not a direction
    if vertical:
        return Drawing(52, 86, (*head(52, "Disk", speed), *shapes, *flow(reads, writes, 0, 74, 52, 11, paints)))
    x = len(drives) * pitch + 10
    width = max(x + 56, 88)
    graph = flow(reads, writes, x, 34, width - x, 16, paints)
    return Drawing(width, 52, (*head(width, "Disk", f"{speed} MB/s"), *shapes, *graph))


def _network(view: View, vertical: bool) -> Drawing:
    down, up = number(download(view.reading)), number(upload(view.reading))
    downs, ups = view.series(download), view.series(upload)
    top = flow_top(downs, ups)
    colors = arrow_colors(view, (downs[-1] or 0) / top, (ups[-1] or 0) / top)

    def speeds(first: float, second: float) -> list[Shape]:
        return [
            Text(0, first, f" {down}", lead="↓", lead_color=colors[0]),
            Text(0, second, f" {up}", lead="↑", lead_color=colors[1]),
        ]

    def graph(x: float, y: float, width: float, height: float) -> list[Shape]:
        halves = flow(downs, ups, x + GUTTER, y, width - GUTTER, height, view.directions)
        return [*letters(x, y, height, height), *halves]

    if vertical:
        return Drawing(52, 70, (Text(0, 10, "Mbps", "dim"), *graph(0, 29, 52, 13), *speeds(56, 69)))
    return Drawing(118, 52, (Text(0, 10, "Net", "dim"), *speeds(30, 46), *graph(46, 28, 72, 20)))


_GADGETS = {
    GadgetId.CLOCK: _clock,
    GadgetId.CALENDAR: _calendar,
    GadgetId.CPU: _cpu,
    GadgetId.MEMORY: _memory,
    GadgetId.GPU: _gpu,
    GadgetId.DRIVES: _drives,
    GadgetId.NETWORK: _network,
}
